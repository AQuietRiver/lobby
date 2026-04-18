"""
Senate LDA (Lobbying Disclosure Act) API ingestion.
Docs: https://lda.senate.gov/api/v1/
"""
import os
from typing import Any

import httpx

BASE_URL = "https://lda.senate.gov/api/v1"
API_KEY = os.getenv("LDA_API_KEY", "")

def _headers() -> dict:
    return {"Authorization": f"Token {API_KEY}"} if API_KEY else {}


async def fetch_registrations(
    registrant_name: str | None = None,
    client_name: str | None = None,
    limit: int = 100,
    page: int = 1,
) -> list[dict]:
    """
    Pull lobbyist/firm registrations from LDA.
    A registration ties a lobbying firm to a client organization.
    """
    async with httpx.AsyncClient(timeout=30) as client:
        params: dict[str, Any] = {"page_size": limit, "page": page}
        if registrant_name:
            params["registrant_name"] = registrant_name
        if client_name:
            params["client_name"] = client_name

        resp = await client.get(f"{BASE_URL}/registrants/", params=params, headers=_headers())
        resp.raise_for_status()
        data = resp.json()

    registrations = []
    for r in data.get("results", []):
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
        page: int = 1,
) -> list[dict]:
    """
    Pull lobbying activity filings — the quarterly reports that disclose
    issue areas lobbied on and income/expense estimates.
    """
    async with httpx.AsyncClient(timeout=30) as client:
        params: dict[str, Any] = {"page_size": limit, "page": page}
        if registrant_id:
            params["registrant_id"] = registrant_id
        if client_id:
            params["client_id"] = client_id
        if filing_year:
            params["filing_year"] = filing_year

        resp = await client.get(f"{BASE_URL}/filings/", params=params, headers=_headers())
        resp.raise_for_status()
        data = resp.json()

    filings = []
    for f in data.get("results", []):
        # Each filing has a list of lobbying activity records with issue areas
        activities = f.get("lobbying_activities", [])
        issue_areas = list({a.get("general_issue_code_display", "") for a in activities})

        filings.append({
            "id": f"lda_filing_{f.get('filing_uuid')}",
            "lda_filing_id": f.get("filing_uuid"),
            "registrant_id": str(f.get("registrant", {}).get("id", "")),
            "registrant_name": f.get("registrant", {}).get("name", ""),
            "client_id": str(f.get("client", {}).get("id", "")),
            "client_name": f.get("client", {}).get("name", ""),
            "filing_year": f.get("filing_year"),
            "filing_period": f.get("filing_period_display"),
            # income and expenses are string estimates in LDA — parse carefully
            "income_amount": _parse_lda_amount(f.get("income")),
            "expenses_amount": _parse_lda_amount(f.get("expenses")),
            "issue_areas": issue_areas,
            "source": "lda",
        })

    return filings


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
