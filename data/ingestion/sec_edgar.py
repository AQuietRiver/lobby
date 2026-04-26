"""
SEC EDGAR company financial ingestion.
Uses structured SEC APIs — no API key required, but User-Agent header is mandatory per SEC policy.

Endpoints used:
  https://www.sec.gov/files/company_tickers.json       company name/CIK/ticker index (bulk)
  https://data.sec.gov/submissions/CIK{cik}.json       company info + filing history
  https://data.sec.gov/api/xbrl/companyconcept/...     specific XBRL financial facts

Set SEC_USER_AGENT in .env (format: "AppName/1.0 (contact@example.com)").
The SEC will block requests that omit or send a generic User-Agent.
"""
from __future__ import annotations

import asyncio
import os
import re
from difflib import SequenceMatcher

import httpx

_SUBMISSIONS_BASE = "https://data.sec.gov/submissions"
_XBRL_BASE = "https://data.sec.gov/api/xbrl"
_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
_TICKERS_EXCHANGE_URL = "https://www.sec.gov/files/company_tickers_exchange.json"

_USER_AGENT = (
    os.getenv("SEC_USER_AGENT")
    or os.getenv("sec_user_agent")
    or "LobbyTrace/1.0 (admin@example.com)"
)

# Financial concepts to pull per company (us-gaap taxonomy)
_XBRL_CONCEPTS = [
    "Assets",
    "Revenues",
    "NetIncomeLoss",
    "StockholdersEquity",
]

# Rate limit: SEC allows 10 req/sec; stay conservative
_RATE_LIMIT_DELAY = 0.12


def _headers() -> dict:
    return {"User-Agent": _USER_AGENT, "Accept-Encoding": "gzip, deflate"}


def _pad_cik(cik: int | str) -> str:
    return str(cik).zfill(10)


def _norm(name: str) -> str:
    text = re.sub(r"[^a-z0-9 ]", " ", str(name).lower())
    stopwords = {"inc", "corp", "co", "company", "corporation", "the", "of", "and",
                 "llc", "ltd", "lp", "llp", "plc", "group", "holdings", "international"}
    tokens = [t for t in text.split() if t and t not in stopwords]
    return " ".join(tokens)


def _match_score(a: str, b: str) -> float:
    a_n, b_n = _norm(a), _norm(b)
    if not a_n or not b_n:
        return 0.0
    if a_n == b_n:
        return 1.0
    # token containment
    a_tok = set(a_n.split())
    b_tok = set(b_n.split())
    if a_tok and a_tok.issubset(b_tok):
        return 0.94
    if b_tok and b_tok.issubset(a_tok):
        return 0.94
    seq = SequenceMatcher(None, a_n, b_n).ratio()
    jaccard = len(a_tok & b_tok) / len(a_tok | b_tok) if (a_tok | b_tok) else 0.0
    return round(seq * 0.5 + jaccard * 0.5, 3)


async def _load_company_index(client: httpx.AsyncClient) -> list[dict]:
    """
    Download the SEC's full company/ticker/CIK list (~600 KB).
    Returns list of {cik, title, ticker} dicts.
    """
    try:
        resp = await client.get(_TICKERS_URL, headers=_headers())
        if resp.status_code == 200:
            raw = resp.json()
            return [
                {
                    "cik": str(entry.get("cik_str", "")),
                    "title": str(entry.get("title", "")),
                    "ticker": str(entry.get("ticker", "")),
                }
                for entry in raw.values()
                if entry.get("cik_str")
            ]
    except Exception as exc:
        print(f"[sec_edgar] Failed to load company tickers: {exc}")
    return []


async def _fetch_submissions(cik: str, client: httpx.AsyncClient) -> dict | None:
    """Fetch the company submissions JSON for a CIK."""
    url = f"{_SUBMISSIONS_BASE}/CIK{_pad_cik(cik)}.json"
    try:
        resp = await client.get(url, headers=_headers())
        if resp.status_code == 200:
            return resp.json()
        if resp.status_code == 404:
            return None
    except Exception:
        pass
    return None


async def _fetch_xbrl_concept(
    cik: str, concept: str, client: httpx.AsyncClient
) -> float | None:
    """Fetch the most recent annual value for a XBRL concept (e.g. Assets)."""
    url = f"{_XBRL_BASE}/companyconcept/CIK{_pad_cik(cik)}/us-gaap/{concept}.json"
    try:
        resp = await client.get(url, headers=_headers())
        if resp.status_code != 200:
            return None
        data = resp.json()
        units = data.get("units", {})
        values = units.get("USD") or units.get("shares") or []
        # Filter to 10-K annual filings, take most recent
        annual = [v for v in values if v.get("form") == "10-K" and v.get("val") is not None]
        if not annual:
            return None
        annual.sort(key=lambda v: v.get("end", ""), reverse=True)
        return float(annual[0]["val"])
    except Exception:
        return None


def _extract_recent_filings(submissions: dict, limit: int = 5) -> list[dict]:
    """Extract recent 10-K/10-Q metadata from a submissions record."""
    filings_data = submissions.get("filings", {}).get("recent", {})
    forms = filings_data.get("form", [])
    dates = filings_data.get("filingDate", [])
    accessions = filings_data.get("accessionNumber", [])
    descriptions = filings_data.get("primaryDocument", [])

    out = []
    for form, date, accession, doc in zip(forms, dates, accessions, descriptions):
        if form not in ("10-K", "10-Q", "DEF 14A"):
            continue
        clean_accession = accession.replace("-", "")
        cik_str = str(submissions.get("cik", "")).zfill(10)
        url = f"https://www.sec.gov/Archives/edgar/data/{int(submissions.get('cik', 0))}/{clean_accession}/{doc}"
        out.append({
            "form": form,
            "filing_date": date,
            "accession": accession,
            "primary_document": doc,
            "filing_url": url,
        })
        if len(out) >= limit:
            break
    return out


def _find_best_cik_match(
    org_name: str,
    company_index: list[dict],
    threshold: float = 0.80,
) -> dict | None:
    """Return the best-matching company from the SEC index, or None."""
    best: dict | None = None
    best_score = 0.0
    for entry in company_index:
        score = _match_score(org_name, entry["title"])
        if score > best_score:
            best_score = score
            best = entry
    if best_score >= threshold:
        return {**best, "match_score": round(best_score, 3), "query_name": org_name}
    return None


async def fetch_sec_company_data(
    org_names: list[str],
    fetch_financials: bool = True,
    match_threshold: float = 0.82,
) -> list[dict]:
    """
    For each org name, try to find the matching SEC-registered company and enrich
    with CIK, ticker, SIC code, recent filing metadata, and optional key financials.

    org_names: list of organization names from LDA clients or FEC connected orgs.
    fetch_financials: if True, also pull Assets/Revenues/NetIncome from XBRL API.
    match_threshold: minimum name match score (0–1) to accept a company match.
    """
    results: list[dict] = []
    seen_ciks: set[str] = set()

    async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
        # Load the full company/ticker index once
        print("[sec_edgar] Loading SEC company/ticker index...")
        company_index = await _load_company_index(client)
        print(f"[sec_edgar] Loaded {len(company_index)} SEC-registered companies")

        if not company_index:
            return []

        for org_name in org_names:
            if not org_name or len(org_name) < 4:
                continue

            match = _find_best_cik_match(org_name, company_index, match_threshold)
            if not match:
                continue

            cik = match["cik"]
            if cik in seen_ciks:
                # Still record the org→CIK link even if we already have the company data
                results.append({
                    "query_name": org_name,
                    "cik": cik,
                    "match_score": match["match_score"],
                    "match_method": "index_name_fuzzy",
                    "_duplicate_cik": True,
                })
                continue
            seen_ciks.add(cik)

            await asyncio.sleep(_RATE_LIMIT_DELAY)

            submissions = await _fetch_submissions(cik, client)
            if not submissions:
                continue

            await asyncio.sleep(_RATE_LIMIT_DELAY)

            tickers = submissions.get("tickers", []) or []
            exchanges = submissions.get("exchanges", []) or []
            sic = str(submissions.get("sic", "") or "").strip()
            sic_description = str(submissions.get("sicDescription", "") or "").strip()
            entity_type = str(submissions.get("entityType", "") or "").strip()
            category = str(submissions.get("category", "") or "").strip()
            ein = str(submissions.get("ein", "") or "").strip()
            fiscal_year_end = str(submissions.get("fiscalYearEnd", "") or "").strip()
            legal_name = str(submissions.get("name", "") or match["title"]).strip()
            state_of_incorporation = str(submissions.get("stateOfIncorporation", "") or "").strip()
            state_of_incorporation_description = str(submissions.get("stateOfIncorporationDescription", "") or "").strip()
            phone = str(submissions.get("phone", "") or "").strip()
            business_address = submissions.get("addresses", {}).get("business", {}) or {}
            mailing_address = submissions.get("addresses", {}).get("mailing", {}) or {}

            recent_filings = _extract_recent_filings(submissions)

            record: dict = {
                "id": f"sec_{cik}",
                "query_name": org_name,
                "cik": cik,
                "legal_name": legal_name,
                "tickers": tickers,
                "exchanges": exchanges,
                "sic_code": sic,
                "sic_description": sic_description,
                "entity_type": entity_type,
                "category": category,
                "ein": ein,
                "fiscal_year_end": fiscal_year_end,
                "state_of_incorporation": state_of_incorporation,
                "state_of_incorporation_description": state_of_incorporation_description,
                "phone": phone,
                "business_city": str(business_address.get("city", "") or "").strip(),
                "business_state": str(business_address.get("stateOrCountry", "") or "").strip(),
                "recent_filings": recent_filings,
                "match_score": match["match_score"],
                "match_method": "index_name_fuzzy",
                "source": "sec_edgar",
            }

            if fetch_financials:
                await asyncio.sleep(_RATE_LIMIT_DELAY)
                for concept in _XBRL_CONCEPTS:
                    value = await _fetch_xbrl_concept(cik, concept, client)
                    if value is not None:
                        record[f"xbrl_{concept.lower()}"] = value
                    await asyncio.sleep(_RATE_LIMIT_DELAY)

            results.append(record)
            print(f"  [sec_edgar] {legal_name} (CIK {cik}, ticker {','.join(tickers) or 'none'}, score {match['match_score']:.2f})")

    return results


# ── Standalone runner ──────────────────────────────────────────────────────────
if __name__ == "__main__":
    import argparse
    import json
    from datetime import datetime
    from pathlib import Path

    _PROJECT_ROOT = Path(__file__).resolve().parents[2]
    CACHE_DIR = _PROJECT_ROOT / "data" / "cache"
    CACHE_DIR.mkdir(exist_ok=True)

    parser = argparse.ArgumentParser(description="Fetch SEC EDGAR company data for known org names")
    parser.add_argument("--names", nargs="+", help="Org names to search")
    parser.add_argument("--no-financials", action="store_true", help="Skip XBRL financial data")
    parser.add_argument("--threshold", type=float, default=0.82, help="Name match threshold")
    parser.add_argument("--from-cache", action="store_true", help="Load names from latest pipeline cache")
    args = parser.parse_args()

    async def _main():
        import glob
        org_names: list[str] = args.names or []
        if args.from_cache or not org_names:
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
                print(f"[sec_edgar] Loaded {len(org_names)} org names from pipeline cache")

        if not org_names:
            print("[sec_edgar] No org names provided; pass --names or --from-cache")
            return

        print(f"[sec_edgar] Querying SEC EDGAR for {len(org_names)} org names...")
        records = await fetch_sec_company_data(
            org_names,
            fetch_financials=not args.no_financials,
            match_threshold=args.threshold,
        )
        print(f"  -> {len(records)} SEC company records found")
        path = CACHE_DIR / "sec_edgar_latest.json"
        path.write_text(json.dumps(records, indent=2, default=str), encoding="utf-8")
        print(f"[sec_edgar] Saved -> {path}")

    asyncio.run(_main())
