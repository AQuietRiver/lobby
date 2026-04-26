"""
IRS Political Organization Disclosure ingestion — Forms 8871 and 8872.

Form 8871: Organization notices (527 org registration/creation).
Form 8872: Periodic reports of contributions received and expenditures made.

Data source: IRS Political Organization Disclosures (POD) system
  https://forms.irs.gov/app/pod/

Bulk data is published by the IRS as CSV downloads without authentication.
The pipeline attempts year-by-year downloads with graceful fallback to search.

No API key required. Rate limit: be polite — IRS infrastructure is public.
"""
from __future__ import annotations

import asyncio
import csv
import io
import re
from datetime import datetime
from difflib import SequenceMatcher
from typing import Any

import httpx

# IRS POD bulk download endpoints (may change across IRS system updates)
_IRS_POD_BASE = "https://forms.irs.gov/app/pod"
_BULK_ORG_URL = f"{_IRS_POD_BASE}/dataDownload/fullData"
_BULK_CONTRIB_URL = f"{_IRS_POD_BASE}/dataDownload/contributionDownload"
_BULK_EXPEND_URL = f"{_IRS_POD_BASE}/dataDownload/expenditureDownload"

# Search endpoint for targeted lookups
_SEARCH_URL = f"{_IRS_POD_BASE}/POD01/basicSearch/formSearch"

_HEADERS = {
    "User-Agent": "LobbyTrace/1.0 (admin@example.com)",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

_RATE_DELAY = 0.3  # IRS servers are not to be hammered


def _norm(name: str) -> str:
    text = re.sub(r"[^a-z0-9 ]", " ", str(name or "").lower())
    stops = {"inc", "corp", "co", "company", "the", "of", "and", "llc", "ltd",
             "pac", "committee", "for", "fund"}
    return " ".join(t for t in text.split() if t and t not in stops)


def _match_score(a: str, b: str) -> float:
    a_n, b_n = _norm(a), _norm(b)
    if not a_n or not b_n:
        return 0.0
    if a_n == b_n:
        return 1.0
    a_tok = set(a_n.split())
    b_tok = set(b_n.split())
    jaccard = len(a_tok & b_tok) / len(a_tok | b_tok) if (a_tok | b_tok) else 0.0
    seq = SequenceMatcher(None, a_n, b_n).ratio()
    return round(seq * 0.45 + jaccard * 0.55, 3)


def _parse_amount(value: Any) -> float:
    if value is None:
        return 0.0
    try:
        cleaned = str(value).replace("$", "").replace(",", "").strip()
        return float(cleaned) if cleaned else 0.0
    except ValueError:
        return 0.0


def _parse_csv_bytes(raw: bytes, encoding: str = "utf-8") -> list[dict]:
    """Parse a CSV from raw bytes, trying multiple encodings."""
    for enc in (encoding, "latin-1", "cp1252"):
        try:
            text = raw.decode(enc, errors="replace")
            reader = csv.DictReader(io.StringIO(text))
            return list(reader)
        except Exception:
            continue
    return []


def _normalize_org_row(row: dict, year: str) -> dict | None:
    """Normalize an 8871 org row to a standard record."""
    ein = str(row.get("EIN") or row.get("ein") or "").strip().replace("-", "")
    name = str(row.get("ORGANIZATION_NAME") or row.get("OrganizationName") or
                row.get("organization_name") or row.get("Name") or "").strip()
    if not ein or not name or len(name) < 3:
        return None

    state = str(row.get("STATE") or row.get("State") or row.get("state") or "").strip()[:2].upper()
    address = str(row.get("MAILING_ADDRESS_1") or row.get("Address1") or row.get("address") or "").strip()
    city = str(row.get("MAILING_CITY") or row.get("City") or row.get("city") or "").strip()
    exempt_status = str(row.get("TAX_PERIOD_ENDING") or row.get("ExemptStatus") or
                        row.get("exempt_status") or "527").strip()
    purpose_code = str(row.get("PURPOSE_CODE") or row.get("PurposeCode") or
                       row.get("purpose_code") or "").strip()
    filing_date = str(row.get("FILING_DATE") or row.get("FilingDate") or
                      row.get("filing_date") or row.get("date_filed") or "").strip()

    return {
        "id": f"irs527_org_{ein}",
        "ein": ein,
        "name": name,
        "state": state,
        "city": city,
        "address": address,
        "purpose_code": purpose_code,
        "exempt_status": exempt_status,
        "filing_date": filing_date,
        "source_year": year,
        "source": "irs_8871",
        "is_527": True,
    }


def _normalize_contrib_row(row: dict, year: str) -> dict | None:
    """Normalize an 8872 contribution row."""
    recipient_ein = str(row.get("EIN") or row.get("ein") or row.get("RECIPIENT_EIN") or "").strip().replace("-", "")
    org_name = str(row.get("ORGANIZATION_NAME") or row.get("OrganizationName") or
                   row.get("organization_name") or "").strip()
    contributor_name = str(row.get("CONTRIBUTOR_NAME") or row.get("ContributorName") or
                           row.get("contributor_name") or row.get("Contributor") or "").strip()
    amount = _parse_amount(row.get("CONTRIBUTION_AMOUNT") or row.get("ContributionAmount") or
                           row.get("amount") or row.get("Amount"))
    date = str(row.get("CONTRIBUTION_DATE") or row.get("ContributionDate") or
               row.get("date") or row.get("Date") or "").strip()
    contributor_ein = str(row.get("CONTRIBUTOR_EIN") or row.get("ContributorEIN") or
                          row.get("contributor_ein") or "").strip().replace("-", "")
    contributor_employer = str(row.get("CONTRIBUTOR_EMPLOYER") or row.get("ContributorEmployer") or
                                row.get("employer") or "").strip()
    contributor_occupation = str(row.get("CONTRIBUTOR_OCCUPATION") or row.get("ContributorOccupation") or
                                  row.get("occupation") or "").strip()

    if not org_name or not contributor_name or amount <= 0:
        return None

    return {
        "recipient_ein": recipient_ein,
        "recipient_org_name": org_name,
        "contributor_name": contributor_name,
        "contributor_ein": contributor_ein,
        "contributor_employer": contributor_employer,
        "contributor_occupation": contributor_occupation,
        "amount": amount,
        "date": date,
        "source_year": year,
        "source": "irs_8872_contribution",
    }


def _normalize_expend_row(row: dict, year: str) -> dict | None:
    """Normalize an 8872 expenditure row."""
    org_ein = str(row.get("EIN") or row.get("ein") or "").strip().replace("-", "")
    org_name = str(row.get("ORGANIZATION_NAME") or row.get("OrganizationName") or
                   row.get("organization_name") or "").strip()
    recipient_name = str(row.get("RECIPIENT_NAME") or row.get("RecipientName") or
                         row.get("recipient_name") or row.get("Payee") or "").strip()
    amount = _parse_amount(row.get("EXPENDITURE_AMOUNT") or row.get("ExpenditureAmount") or
                           row.get("amount") or row.get("Amount"))
    date = str(row.get("EXPENDITURE_DATE") or row.get("ExpenditureDate") or
               row.get("date") or row.get("Date") or "").strip()
    purpose = str(row.get("EXPENDITURE_PURPOSE") or row.get("ExpenditurePurpose") or
                  row.get("purpose") or row.get("Purpose") or "").strip()

    if not org_name or not recipient_name or amount <= 0:
        return None

    return {
        "org_ein": org_ein,
        "org_name": org_name,
        "recipient_name": recipient_name,
        "purpose": purpose,
        "amount": amount,
        "date": date,
        "source_year": year,
        "source": "irs_8872_expenditure",
    }


async def _try_bulk_download(
    client: httpx.AsyncClient,
    url: str,
    params: dict,
) -> bytes | None:
    """Attempt a bulk CSV download from the IRS POD system."""
    try:
        resp = await client.post(url, data=params, headers=_HEADERS, timeout=60)
        if resp.status_code == 200 and len(resp.content) > 1000:
            # Verify it looks like CSV (not an HTML error page)
            sample = resp.content[:200].decode("utf-8", errors="replace").lower()
            if "<html" not in sample and "<body" not in sample:
                return resp.content
    except Exception:
        pass
    # Try GET fallback
    try:
        resp = await client.get(url, params=params, headers=_HEADERS, timeout=60)
        if resp.status_code == 200 and len(resp.content) > 1000:
            sample = resp.content[:200].decode("utf-8", errors="replace").lower()
            if "<html" not in sample and "<body" not in sample:
                return resp.content
    except Exception:
        pass
    return None


async def _search_org(
    org_name: str,
    client: httpx.AsyncClient,
    year: int | None = None,
) -> list[dict]:
    """
    Search for a specific org on the IRS POD search system.
    Returns a list of matching org records with basic metadata.
    The IRS search returns HTML — we extract org names/EINs from the response.
    """
    params: dict = {"orgName": org_name, "pageNumber": 1}
    if year:
        params["year"] = year

    try:
        resp = await client.get(_SEARCH_URL, params=params, headers=_HEADERS, timeout=30)
        if resp.status_code != 200:
            return []
        html = resp.text
        # Extract org name/EIN pairs from the HTML table (fragile but IRS has no JSON API)
        # Pattern: EIN appears as 9-digit or XX-XXXXXXX format
        ein_pattern = re.compile(r'\b(\d{2}-?\d{7})\b')
        name_pattern = re.compile(
            r'<td[^>]*>([^<]{4,100})</td>\s*<td[^>]*>\s*(\d{2}-\d{7})',
            re.IGNORECASE | re.DOTALL,
        )
        results = []
        for match in name_pattern.finditer(html):
            name = match.group(1).strip()
            ein = match.group(2).strip().replace("-", "")
            if name and ein:
                score = _match_score(org_name, name)
                if score >= 0.60:
                    results.append({
                        "id": f"irs527_org_{ein}",
                        "ein": ein,
                        "name": name,
                        "match_score": score,
                        "query_name": org_name,
                        "is_527": True,
                        "source": "irs_8871_search",
                    })
        return sorted(results, key=lambda r: -r["match_score"])[:3]
    except Exception:
        return []


async def fetch_527_data(
    years: list[int] | None = None,
    org_names: list[str] | None = None,
    max_orgs_per_year: int = 5000,
    min_contribution_amount: float = 200.0,
) -> dict:
    """
    Fetch IRS 527 political organization data.

    Tries bulk CSV downloads first (fastest), falls back to targeted search
    for specific org names from LDA/FEC when bulk data is unavailable.

    Returns:
      {
        "orgs": [...],              # 8871 organization records
        "contributions": [...],     # 8872 donor→org records
        "expenditures": [...],      # 8872 org→recipient records
      }
    """
    if years is None:
        current_year = datetime.now().year
        years = [current_year, current_year - 1, current_year - 2]

    orgs: list[dict] = []
    contributions: list[dict] = []
    expenditures: list[dict] = []
    seen_org_eins: set[str] = set()
    seen_contrib_keys: set[str] = set()

    async with httpx.AsyncClient(follow_redirects=True, timeout=60) as client:
        bulk_succeeded = False

        for year in years:
            year_str = str(year)
            print(f"[irs_527] Attempting bulk download for {year}...")

            # Try organization bulk (8871 data)
            org_params = {"downLoadYear": year_str, "DownLoadType": "1", "Submit": "Download"}
            org_bytes = await _try_bulk_download(client, _BULK_ORG_URL, org_params)
            await asyncio.sleep(_RATE_DELAY)

            if org_bytes:
                rows = _parse_csv_bytes(org_bytes)
                count_before = len(orgs)
                for row in rows[:max_orgs_per_year]:
                    rec = _normalize_org_row(row, year_str)
                    if rec and rec["ein"] not in seen_org_eins:
                        seen_org_eins.add(rec["ein"])
                        orgs.append(rec)
                print(f"  -> {len(orgs) - count_before} org records from {year} bulk download")
                bulk_succeeded = True
            else:
                print(f"  -> bulk org download unavailable for {year}")

            # Try contribution bulk (8872 data)
            contrib_params = {"downLoadYear": year_str, "DownLoadType": "2", "Submit": "Download"}
            contrib_bytes = await _try_bulk_download(client, _BULK_CONTRIB_URL, contrib_params)
            await asyncio.sleep(_RATE_DELAY)

            if contrib_bytes:
                rows = _parse_csv_bytes(contrib_bytes)
                count_before = len(contributions)
                for row in rows:
                    rec = _normalize_contrib_row(row, year_str)
                    if rec and rec["amount"] >= min_contribution_amount:
                        key = f"{rec['recipient_ein']}_{rec['contributor_name']}_{rec['date']}"
                        if key not in seen_contrib_keys:
                            seen_contrib_keys.add(key)
                            contributions.append(rec)
                print(f"  -> {len(contributions) - count_before} contribution records from {year} bulk download")

            # Try expenditure bulk
            expend_params = {"downLoadYear": year_str, "DownLoadType": "3", "Submit": "Download"}
            expend_bytes = await _try_bulk_download(client, _BULK_EXPEND_URL, expend_params)
            await asyncio.sleep(_RATE_DELAY)

            if expend_bytes:
                rows = _parse_csv_bytes(expend_bytes)
                count_before = len(expenditures)
                for row in rows:
                    rec = _normalize_expend_row(row, year_str)
                    if rec and rec["amount"] >= min_contribution_amount:
                        expenditures.append(rec)
                print(f"  -> {len(expenditures) - count_before} expenditure records from {year} bulk download")

        # Fall back to search if bulk failed and we have org names to look up
        if not bulk_succeeded and org_names:
            print(f"[irs_527] Bulk unavailable — falling back to search for {len(org_names)} orgs...")
            for name in org_names:
                if not name or len(name) < 4:
                    continue
                hits = await _search_org(name, client)
                for hit in hits:
                    if hit["ein"] not in seen_org_eins:
                        seen_org_eins.add(hit["ein"])
                        orgs.append(hit)
                await asyncio.sleep(_RATE_DELAY)
            print(f"  -> {len(orgs)} 527 orgs found via search fallback")

    return {
        "orgs": orgs,
        "contributions": contributions,
        "expenditures": expenditures,
    }


# ── Standalone runner ──────────────────────────────────────────────────────────
if __name__ == "__main__":
    import argparse
    import json
    import glob
    from pathlib import Path

    _PROJECT_ROOT = Path(__file__).resolve().parents[2]
    CACHE_DIR = _PROJECT_ROOT / "data" / "cache"
    CACHE_DIR.mkdir(exist_ok=True)

    parser = argparse.ArgumentParser(description="Fetch IRS 527 political organization data")
    parser.add_argument("--years", nargs="+", type=int, help="Calendar years to fetch")
    parser.add_argument("--min-amount", type=float, default=200.0)
    parser.add_argument("--from-cache", action="store_true", help="Load org names from latest pipeline cache")
    args = parser.parse_args()

    async def _main():
        org_names: list[str] = []
        if args.from_cache:
            cache_files = sorted(glob.glob(str(CACHE_DIR / "pipeline_run_*.json")))
            if cache_files:
                with open(cache_files[-1], encoding="utf-8") as f:
                    pipeline = json.load(f)
                lda = pipeline.get("lda", {})
                fec = pipeline.get("fec", {})
                org_names = list({
                    str(filing.get("client_name") or "").strip()
                    for filing in lda.get("filings", [])
                    if filing.get("client_name")
                } | {
                    str(c.get("name") or "").strip()
                    for c in fec.get("committees", [])
                    if c.get("name")
                })
                org_names = [n for n in org_names if len(n) >= 4]
                print(f"[irs_527] Loaded {len(org_names)} org names from cache")

        data = await fetch_527_data(
            years=args.years,
            org_names=org_names or None,
            min_contribution_amount=args.min_amount,
        )
        print(f"  -> {len(data['orgs'])} orgs, {len(data['contributions'])} contributions, "
              f"{len(data['expenditures'])} expenditures")

        path = CACHE_DIR / "irs527_latest.json"
        path.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
        print(f"[irs_527] Saved -> {path}")

    asyncio.run(_main())
