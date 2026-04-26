"""
USASpending.gov federal contract and grant ingestion.
Closes the lobbying ROI loop: org pays lobbyist -> lobbies for bill -> wins contract.

API: https://api.usaspending.gov/api/v2/
No API key required.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import httpx

_BASE = "https://api.usaspending.gov/api/v2"

# Contract award type codes: A=BPA call, B=purchase order, C=delivery order, D=definitive contract.
_CONTRACT_TYPES = ["A", "B", "C", "D"]
_IDV_TYPES = ["IDV_A", "IDV_B", "IDV_B_A", "IDV_B_B", "IDV_B_C", "IDV_C", "IDV_D", "IDV_E"]
_GRANT_TYPES = ["02", "03", "04", "05"]

_BASE_FIELDS = [
    "Award ID",
    "Recipient Name",
    "Recipient DUNS Number",
    "Recipient UEI",
    "recipient_id",
    "Awarding Agency",
    "Awarding Agency Code",
    "Awarding Sub Agency",
    "Awarding Sub Agency Code",
    "Funding Agency",
    "Funding Agency Code",
    "Funding Sub Agency",
    "Funding Sub Agency Code",
    "Base Obligation Date",
    "Last Modified Date",
    "Description",
    "Place of Performance City Code",
    "Place of Performance State Code",
    "Place of Performance Country Code",
    "Place of Performance Zip5",
    "Recipient Location",
    "Primary Place of Performance",
    "generated_internal_id",
]

_CONTRACT_FIELDS = _BASE_FIELDS + [
    "Award Amount",
    "Total Outlays",
    "Contract Award Type",
    "Start Date",
    "End Date",
    "NAICS",
    "PSC",
]

_IDV_FIELDS = _BASE_FIELDS + [
    "Award Amount",
    "Total Outlays",
    "Contract Award Type",
    "Start Date",
    "Last Date to Order",
    "NAICS",
    "PSC",
]

_GRANT_FIELDS = _BASE_FIELDS + [
    "Award Amount",
    "Total Outlays",
    "Award Type",
    "Start Date",
    "End Date",
    "CFDA Number",
    "Assistance Listings",
]

_FIELDS_BY_CATEGORY = {
    "contract": _CONTRACT_FIELDS,
    "idv": _IDV_FIELDS,
    "grant": _GRANT_FIELDS,
}


async def _search_awards(
    recipient_name: str,
    client: httpx.AsyncClient,
    award_types: list[str],
    limit: int,
    award_category: str,
    max_pages: int,
    start_date: str | None = None,
    end_date: str | None = None,
    recipient_uei: str | None = None,
    recipient_duns: str | None = None,
) -> list[dict]:
    """
    Search USASpending for awards by recipient name and/or identifier.
    When a UEI or DUNS is provided, adds an identifier filter for precision.
    """
    filters: dict = {
        "award_type_codes": award_types,
    }

    # Prefer identifier-based lookup when available (much more precise)
    if recipient_uei:
        filters["recipient_search_text"] = [recipient_uei]
    elif recipient_duns:
        filters["recipient_search_text"] = [recipient_duns]
    else:
        filters["recipient_search_text"] = [recipient_name]

    if start_date or end_date:
        filters["time_period"] = [{
            "start_date": start_date or "2007-10-01",
            "end_date": end_date or "2100-01-01",
        }]

    payload = {
        "filters": filters,
        "fields": _FIELDS_BY_CATEGORY.get(award_category, _CONTRACT_FIELDS),
        "limit": limit,
        "page": 1,
        "sort": "Award Amount",
        "order": "desc",
    }

    results: list[dict] = []
    for page in range(1, max(1, max_pages) + 1):
        payload["page"] = page
        try:
            resp = await client.post(f"{_BASE}/search/spending_by_award/", json=payload)
            if resp.status_code != 200:
                return results
            body = resp.json()
            rows = body.get("results", [])
            for row in rows:
                row["_award_category"] = award_category
                row["_query_name"] = recipient_name
            results.extend(rows)
            metadata = body.get("page_metadata") or {}
            if not metadata.get("hasNext") or len(rows) < limit:
                break
        except Exception:
            return results
    return results


async def _lookup_by_uei(
    uei: str,
    client: httpx.AsyncClient,
    limit: int = 20,
) -> dict | None:
    """
    Use the USASpending recipient lookup endpoint to get canonical recipient
    metadata (name, DUNS, parent UEI) for a UEI. Helps resolve org identity.
    """
    try:
        payload = {"search_text": uei, "limit": 5}
        resp = await client.post(f"{_BASE}/recipient/", json=payload)
        if resp.status_code == 200:
            results = resp.json().get("results", [])
            for r in results:
                if str(r.get("uei", "") or "").strip().upper() == uei.strip().upper():
                    return r
    except Exception:
        pass
    return None


def _text(value: object) -> str:
    return str(value or "").strip()


def _money(value: object) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _code_and_description(value: object) -> tuple[str, str]:
    if isinstance(value, dict):
        code = _text(value.get("code") or value.get("id") or value.get("naics") or value.get("psc"))
        desc = _text(value.get("description") or value.get("name"))
        return code, desc

    text = _text(value)
    if not text:
        return "", ""
    if " - " in text:
        code, desc = text.split(" - ", 1)
        return _text(code), _text(desc)
    return text, ""


def _location(value: object) -> str:
    if isinstance(value, dict):
        parts = [
            value.get("city_name") or value.get("city"),
            value.get("state_code") or value.get("state"),
            value.get("country_code") or value.get("country"),
            value.get("zip5") or value.get("zip"),
        ]
        return ", ".join(_text(part) for part in parts if _text(part))
    return _text(value)


def _normalize_award(raw: dict, query_name: str, award_category: str) -> dict | None:
    award_id = _text(raw.get("Award ID") or raw.get("generated_internal_id"))
    if not award_id:
        return None

    amount = _money(raw.get("Award Amount"))
    if amount <= 0:
        return None

    generated_internal_id = _text(raw.get("generated_internal_id"))
    naics_code, naics_description = _code_and_description(raw.get("NAICS"))
    psc_code, psc_description = _code_and_description(raw.get("PSC"))
    category = _text(raw.get("_award_category") or award_category)
    award_url = f"https://www.usaspending.gov/award/{generated_internal_id}" if generated_internal_id else ""

    uei = _text(raw.get("Recipient UEI"))
    duns = _text(raw.get("Recipient DUNS Number"))

    return {
        "id": f"contract_{award_id.replace(':', '_').replace('/', '_')}",
        "award_id": award_id,
        "generated_internal_id": generated_internal_id,
        "recipient_name": _text(raw.get("Recipient Name") or query_name),
        "recipient_query_name": _text(raw.get("_query_name") or query_name),
        "recipient_id": _text(raw.get("recipient_id")),
        "recipient_uei": uei,
        "recipient_duns": duns,
        "amount": amount,
        "total_outlays": _money(raw.get("Total Outlays")),
        "agency": _text(raw.get("Awarding Agency")),
        "agency_code": _text(raw.get("Awarding Agency Code")),
        "sub_agency": _text(raw.get("Awarding Sub Agency")),
        "sub_agency_code": _text(raw.get("Awarding Sub Agency Code")),
        "funding_agency": _text(raw.get("Funding Agency")),
        "funding_agency_code": _text(raw.get("Funding Agency Code")),
        "funding_sub_agency": _text(raw.get("Funding Sub Agency")),
        "funding_sub_agency_code": _text(raw.get("Funding Sub Agency Code")),
        "award_type": _text(raw.get("Contract Award Type") or raw.get("Award Type") or category),
        "award_category": category,
        "start_date": raw.get("Start Date"),
        "end_date": raw.get("End Date") or raw.get("Last Date to Order"),
        "obligation_date": raw.get("Base Obligation Date"),
        "last_modified_date": raw.get("Last Modified Date"),
        "description": _text(raw.get("Description"))[:400],
        "naics_code": naics_code,
        "naics_description": naics_description,
        "psc_code": psc_code,
        "psc_description": psc_description,
        "recipient_location": _location(raw.get("Recipient Location")),
        "place_of_performance": _location(raw.get("Primary Place of Performance")),
        "place_of_performance_city_code": _text(raw.get("Place of Performance City Code")),
        "place_of_performance_state_code": _text(raw.get("Place of Performance State Code")),
        "place_of_performance_country_code": _text(raw.get("Place of Performance Country Code")),
        "place_of_performance_zip5": _text(raw.get("Place of Performance Zip5")),
        "award_url": award_url,
        "source": "usaspending",
    }


async def fetch_contracts(
    org_names: list[str],
    limit_per_org: int = 20,
    include_grants: bool = True,
    include_idvs: bool = True,
    max_pages: int = 3,
    start_date: str | None = None,
    end_date: str | None = None,
    known_ueis: dict[str, str] | None = None,
    known_duns: dict[str, str] | None = None,
) -> list[dict]:
    """
    Search USASpending.gov for federal contracts, IDVs, and optionally grants
    awarded to each named organization. Returns de-duplicated award records.

    org_names: list of organization names from LDA clients or FEC connected orgs.
    known_ueis: dict of {org_name: uei} — when available, UEI lookup is much more precise.
    known_duns: dict of {org_name: duns} — fallback identifier lookup.
    """
    results: list[dict] = []
    seen_ids: set[str] = set()
    ueis = known_ueis or {}
    duns_map = known_duns or {}

    async with httpx.AsyncClient(timeout=45, follow_redirects=True) as client:
        for name in org_names:
            if not name or len(name) < 4:
                continue

            uei = ueis.get(name)
            duns = duns_map.get(name)

            searches = [("contract", _CONTRACT_TYPES)]
            if include_idvs:
                searches.append(("idv", _IDV_TYPES))
            if include_grants:
                searches.append(("grant", _GRANT_TYPES))

            for category, award_types in searches:
                raw_awards = await _search_awards(
                    name,
                    client,
                    award_types,
                    limit_per_org,
                    category,
                    max_pages,
                    start_date=start_date,
                    end_date=end_date,
                    recipient_uei=uei,
                    recipient_duns=duns,
                )
                for raw in raw_awards:
                    rec = _normalize_award(raw, name, category)
                    if rec and rec["id"] not in seen_ids:
                        seen_ids.add(rec["id"])
                        results.append(rec)

            await asyncio.sleep(0.15)

    return results


def extract_known_ueis(cache_records: list[dict]) -> dict[str, str]:
    """
    Build an org_name→UEI map from previously fetched USASpending records.
    Used to upgrade subsequent runs from name-search to UEI-based lookup.
    """
    uei_map: dict[str, str] = {}
    for rec in cache_records:
        uei = str(rec.get("recipient_uei") or "").strip()
        query_name = str(rec.get("recipient_query_name") or "").strip()
        recipient_name = str(rec.get("recipient_name") or "").strip()
        if uei and query_name:
            uei_map[query_name] = uei
        if uei and recipient_name and recipient_name not in uei_map:
            uei_map[recipient_name] = uei
    return uei_map


if __name__ == "__main__":
    import argparse
    import glob

    _PROJECT_ROOT = Path(__file__).resolve().parents[2]
    CACHE_DIR = _PROJECT_ROOT / "data" / "cache"
    CACHE_DIR.mkdir(exist_ok=True)

    parser = argparse.ArgumentParser(description="Fetch USASpending contract data for known orgs")
    parser.add_argument("--names", nargs="+", help="Org names to search")
    parser.add_argument("--limit", type=int, default=20, help="Awards per org/category/page")
    parser.add_argument("--pages", type=int, default=3, help="Pages per award category/org")
    parser.add_argument("--no-grants", action="store_true")
    parser.add_argument("--no-idvs", action="store_true")
    parser.add_argument("--start-date", help="Filter awards from YYYY-MM-DD")
    parser.add_argument("--end-date", help="Filter awards through YYYY-MM-DD")
    args = parser.parse_args()

    async def _main():
        org_names: list[str] = args.names or []
        known_ueis: dict[str, str] = {}

        if not org_names:
            cache_files = sorted(glob.glob(str(CACHE_DIR / "pipeline_run_*.json")))
            if cache_files:
                with open(cache_files[-1], encoding="utf-8") as f:
                    pipeline = json.load(f)
                lda = pipeline.get("lda", {})
                org_names = list({
                    _text(filing.get("client_name"))
                    for filing in lda.get("filings", [])
                    if filing.get("client_name")
                })
                print(f"[usaspending] Extracted {len(org_names)} org names from pipeline cache")
            else:
                print("[usaspending] No pipeline cache found; pass --names or run pipeline.py first")
                return

        # Check if we have a prior USASpending cache with UEIs
        prior_cache = sorted(glob.glob(str(CACHE_DIR / "usaspending_latest.json")))
        if prior_cache:
            try:
                with open(prior_cache[-1], encoding="utf-8") as f:
                    prior_records = json.load(f)
                known_ueis = extract_known_ueis(prior_records if isinstance(prior_records, list) else [])
                if known_ueis:
                    print(f"[usaspending] Loaded {len(known_ueis)} known UEIs from prior cache")
            except Exception:
                pass

        print(f"[usaspending] Searching {len(org_names)} org names (limit={args.limit}, pages={args.pages})...")
        records = await fetch_contracts(
            org_names,
            limit_per_org=args.limit,
            include_grants=not args.no_grants,
            include_idvs=not args.no_idvs,
            max_pages=args.pages,
            start_date=args.start_date,
            end_date=args.end_date,
            known_ueis=known_ueis,
        )
        print(f"  -> {len(records)} award records found")

        path = CACHE_DIR / "usaspending_latest.json"
        path.write_text(json.dumps(records, indent=2, default=str), encoding="utf-8")
        print(f"[usaspending] Saved -> {path}")

    asyncio.run(_main())
