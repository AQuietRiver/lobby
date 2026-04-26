"""
Senate LDA (Lobbying Disclosure Act) API ingestion.
Docs: https://lda.senate.gov/api/v1/
"""
import asyncio
import os
from typing import Any

import httpx

BASE_URL = "https://lda.senate.gov/api/v1"
API_KEY = os.getenv("LDA_API_KEY", "")

_PAGE_DELAY = 0.2  # polite rate limiting between paginated requests


def _headers() -> dict:
    return {"Authorization": f"Token {API_KEY}"} if API_KEY else {}


async def _paginate(
    url: str,
    params: dict,
    max_pages: int = 10,
    max_records: int | None = None,
) -> list[dict]:
    """Generic paginated fetcher for the LDA REST API."""
    results: list[dict] = []
    page = params.get("page", 1)

    async with httpx.AsyncClient(timeout=30) as client:
        while True:
            params["page"] = page
            try:
                resp = await client.get(url, params=params, headers=_headers())
                resp.raise_for_status()
                data = resp.json()
            except Exception as exc:
                print(f"[lda_api] page {page} error: {exc}")
                break

            page_results = data.get("results", [])
            results.extend(page_results)

            if max_records and len(results) >= max_records:
                results = results[:max_records]
                break

            next_url = data.get("next")
            if not next_url or len(page_results) < params.get("page_size", 100):
                break
            if page >= max_pages:
                break

            page += 1
            await asyncio.sleep(_PAGE_DELAY)

    return results


async def fetch_registrations(
    registrant_name: str | None = None,
    client_name: str | None = None,
    limit: int = 100,
    max_pages: int = 5,
    max_records: int = 1000,
) -> list[dict]:
    """
    Pull lobbyist/firm registrations from LDA.
    A registration ties a lobbying firm to a client organization.

    max_pages: how many result pages to fetch.
    max_records: hard cap on total records (prevents runaway ingestion).
    """
    params: dict[str, Any] = {"page_size": min(limit, 250)}
    if registrant_name:
        params["registrant_name"] = registrant_name
    if client_name:
        params["client_name"] = client_name

    raw = await _paginate(f"{BASE_URL}/registrants/", params, max_pages=max_pages, max_records=max_records)

    registrations = []
    for r in raw:
        registrations.append({
            "id": f"lda_registrant_{r.get('id')}",
            "registrant_id": str(r.get("id", "")),
            "registrant_name": r.get("name", ""),
            "client_id": "",
            "client_name": "",
            "client_country": r.get("country", ""),
            "registration_date": r.get("dt_updated"),
            "address": f"{r.get('city', '')}, {r.get('state_display', '')}",
            "source": "lda",
        })

    return registrations


async def fetch_filings(
    registrant_id: str | None = None,
    client_id: str | None = None,
    filing_year: int | None = None,
    limit: int = 100,
    max_pages: int = 10,
    max_records: int = 2000,
) -> list[dict]:
    """
    Pull lobbying activity filings — the quarterly reports that disclose
    issue areas lobbied on and income/expense estimates.

    max_pages: pages to fetch per year.
    max_records: hard cap on total records.
    """
    params: dict[str, Any] = {"page_size": min(limit, 250)}
    if registrant_id:
        params["registrant_id"] = registrant_id
    if client_id:
        params["client_id"] = client_id
    if filing_year:
        params["filing_year"] = filing_year

    raw = await _paginate(f"{BASE_URL}/filings/", params, max_pages=max_pages, max_records=max_records)

    filings = []
    for f in raw:
        activities = f.get("lobbying_activities", [])
        issue_areas = list({a.get("general_issue_code_display", "") for a in activities if a.get("general_issue_code_display")})
        # Collect specific bills mentioned in lobbying activities
        specific_bills: list[str] = []
        for activity in activities:
            for bill in (activity.get("bills") or []):
                bill_number = str(bill.get("bill_number") or bill.get("congress_bill_number") or "").strip()
                if bill_number and bill_number not in specific_bills:
                    specific_bills.append(bill_number)

        filings.append({
            "id": f"lda_filing_{f.get('filing_uuid')}",
            "lda_filing_id": f.get("filing_uuid"),
            "registrant_id": str(f.get("registrant", {}).get("id", "")),
            "registrant_name": f.get("registrant", {}).get("name", ""),
            "client_id": str(f.get("client", {}).get("id", "")),
            "client_name": f.get("client", {}).get("name", ""),
            "filing_year": f.get("filing_year"),
            "filing_period": f.get("filing_period_display"),
            "filing_date": f.get("dt_posted") or f.get("period_end_date"),
            # income and expenses are string estimates in LDA — parse carefully
            "income_amount": _parse_lda_amount(f.get("income")),
            "expenses_amount": _parse_lda_amount(f.get("expenses")),
            "issue_areas": issue_areas,
            "specific_bills": specific_bills,  # explicitly named bills in the filing
            "source": "lda",
        })

    return filings


async def fetch_filings_multi_year(
    years: list[int],
    limit: int = 250,
    max_pages_per_year: int = 10,
    max_records_per_year: int = 2000,
) -> list[dict]:
    """
    Pull filings across multiple years and deduplicate by filing UUID.

    years: list of calendar years to fetch, e.g. [2022, 2023, 2024, 2025]
    """
    all_filings: dict[str, dict] = {}

    for year in years:
        print(f"[lda_api] Fetching filings for {year}...")
        year_filings = await fetch_filings(
            filing_year=year,
            limit=limit,
            max_pages=max_pages_per_year,
            max_records=max_records_per_year,
        )
        for filing in year_filings:
            fid = str(filing.get("lda_filing_id") or filing.get("id") or "")
            if fid and fid not in all_filings:
                all_filings[fid] = filing
        print(f"  -> {len(year_filings)} filings for {year} (total unique: {len(all_filings)})")

    return list(all_filings.values())


async def fetch_lobbyists_for_filing(filing_uuid: str) -> list[dict]:
    """Pull the individual lobbyists listed on a specific filing."""
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.get(f"{BASE_URL}/filings/{filing_uuid}/", headers=_headers())
        resp.raise_for_status()
        data = resp.json()

    lobbyists = []
    for activity in data.get("lobbying_activities", []):
        for lob in activity.get("lobbyists", []):
            lobbyists.append({
                "id": f"lda_lobbyist_{lob.get('lobbyist', {}).get('id')}",
                "lda_id": str(lob.get("lobbyist", {}).get("id", "")),
                "name": _build_name(lob.get("lobbyist", {})),
                "covered_official_position": lob.get("covered_official_position", ""),
                "filing_uuid": filing_uuid,
                "source": "lda",
            })

    return lobbyists


def _parse_lda_amount(value: Any) -> float:
    """LDA income/expenses are sometimes None, '$1,000', or numeric strings."""
    if value is None:
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    cleaned = str(value).replace("$", "").replace(",", "").strip()
    try:
        return float(cleaned)
    except ValueError:
        return 0.0


def _build_name(person: dict) -> str:
    first = person.get("first_name", "")
    last = person.get("last_name", "")
    return f"{first} {last}".strip() or person.get("id", "unknown")
