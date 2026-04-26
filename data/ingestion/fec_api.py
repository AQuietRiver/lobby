"""
FEC (Federal Election Commission) API ingestion.
Pulls PAC data, committee contributions, and itemized donor records.
Docs: https://api.open.fec.gov/developers
Auth: ?api_key= query param (set FEC_API_KEY in .env)
"""
import asyncio
import os
from typing import Any

import httpx

BASE_URL = "https://api.open.fec.gov/v1"
API_KEY = os.getenv("FEC_API_KEY", "DEMO_KEY")  # DEMO_KEY is FEC's public rate-limited key

if API_KEY == "DEMO_KEY":
    print("[fec_api] Using FEC DEMO_KEY — rate limited to 40 req/hour. Set FEC_API_KEY for production.")

# Conservative delay between paginated requests (DEMO_KEY is strict)
_PAGE_DELAY = 0.25 if API_KEY != "DEMO_KEY" else 1.5


async def fetch_committees(
    committee_type: str | None = None,
    cycle: int = 2024,
    limit: int = 100,
    max_pages: int = 1,
) -> list[dict]:
    """
    Pull PAC and committee registrations.
    committee_type: 'O' = Super PAC, 'Q' = Qualified party, 'N' = Non-party,
                   'H' = Hybrid PAC, 'X' = Party non-qualified
    max_pages: number of result pages to fetch (each page = limit records).
    """
    results: list[dict] = []
    seen_ids: set[str] = set()

    async with httpx.AsyncClient(timeout=30) as client:
        for page in range(1, max_pages + 1):
            params: dict = {
                "api_key": API_KEY,
                "per_page": min(limit, 100),
                "cycle": cycle,
                "page": page,
                "sort": "-receipts",  # largest committees first
            }
            if committee_type:
                params["committee_type"] = committee_type
            try:
                resp = await client.get(f"{BASE_URL}/committees/", params=params)
                resp.raise_for_status()
                data = resp.json()
            except Exception as exc:
                print(f"[fec_api] committees page {page}: {exc}")
                break

            page_results = data.get("results", [])
            for c in page_results:
                cid = c.get("committee_id")
                if cid and cid not in seen_ids:
                    seen_ids.add(cid)
                    results.append({
                        "id": f"pac_{cid}",
                        "fec_id": cid,
                        "name": c.get("name", ""),
                        "committee_type": c.get("committee_type"),
                        "party": c.get("party", ""),
                        "treasurer": c.get("treasurer_name", ""),
                        "total_raised": float(c.get("receipts") or 0),
                        "total_spent": float(c.get("disbursements") or 0),
                        "source": "fec",
                    })

            pagination = data.get("pagination", {})
            if not pagination.get("pages") or page >= pagination.get("pages", 1):
                break
            if len(page_results) < params["per_page"]:
                break

            await asyncio.sleep(_PAGE_DELAY)

    return results


async def fetch_candidate_fundraising(
    candidate_id: str,
    cycle: int = 2024,
) -> dict | None:
    """Pull fundraising summary totals for a candidate by FEC candidate ID."""
    async with httpx.AsyncClient(timeout=30) as client:
        params = {"api_key": API_KEY, "cycle": cycle}
        resp = await client.get(
            f"{BASE_URL}/candidate/{candidate_id}/totals/", params=params
        )
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        results = resp.json().get("results", [])

    if not results:
        return None

    totals = results[0]
    return {
        "candidate_id": candidate_id,
        "cycle": cycle,
        "total_receipts": totals.get("receipts", 0),
        "total_disbursements": totals.get("disbursements", 0),
        "individual_contributions": totals.get("individual_contributions", 0),
        "pac_contributions": totals.get("other_political_committee_contributions", 0),
        "source": "fec",
    }


async def fetch_itemized_donations(
    committee_id: str,
    cycle: int = 2024,
    min_amount: float = 200.0,
    limit: int = 100,
    max_pages: int = 3,
) -> list[dict]:
    """
    Pull itemized Schedule A (receipts) for a committee — the individual donor records.
    This is the key data for tracing money flows to candidates.

    min_amount: minimum contribution to include (default lowered to 200 to capture
                more meaningful donors; was 1000 but that silently excluded a lot).
    max_pages: pagination depth per committee (each page = limit records).
    """
    donations: list[dict] = []
    seen_ids: set[str] = set()
    last_index: str | None = None

    async with httpx.AsyncClient(timeout=30) as client:
        for page in range(1, max_pages + 1):
            params: dict = {
                "api_key": API_KEY,
                "committee_id": committee_id,
                "two_year_transaction_period": cycle,
                "min_amount": min_amount,
                "sort": "-contribution_receipt_amount",
                "per_page": min(limit, 100),
            }
            # Use last_indexes cursor pagination when available (more reliable than page=)
            if last_index:
                params["last_index"] = last_index

            try:
                resp = await client.get(f"{BASE_URL}/schedules/schedule_a/", params=params)
                resp.raise_for_status()
                data = resp.json()
            except Exception as exc:
                print(f"[fec_api] Schedule A page {page} for {committee_id}: {exc}")
                break

            page_results = data.get("results", [])
            for d in page_results:
                sub_id = d.get("sub_id") or d.get("transaction_id") or ""
                if sub_id and sub_id in seen_ids:
                    continue
                if sub_id:
                    seen_ids.add(sub_id)
                donations.append({
                    "id": f"fec_donation_{sub_id}",
                    "donor_name": d.get("contributor_name", ""),
                    "donor_employer": d.get("contributor_employer", ""),
                    "donor_occupation": d.get("contributor_occupation", ""),
                    "donor_city": d.get("contributor_city", ""),
                    "donor_state": d.get("contributor_state", ""),
                    "donor_zip": d.get("contributor_zip", ""),
                    "recipient_committee_id": committee_id,
                    "recipient_name": d.get("committee", {}).get("name", "") if isinstance(d.get("committee"), dict) else "",
                    "amount": float(d.get("contribution_receipt_amount", 0)),
                    "date": d.get("contribution_receipt_date"),
                    "transaction_id": d.get("transaction_id"),
                    "source": "fec",
                })

            pagination = data.get("pagination", {})
            last_index = pagination.get("last_indexes", {}).get("last_index")
            if not last_index:
                break
            if len(page_results) < params["per_page"]:
                break

            await asyncio.sleep(_PAGE_DELAY)

    return donations


async def fetch_committee_to_candidate_transfers(
    committee_id: str,
    cycle: int = 2024,
    limit: int = 100,
    max_pages: int = 3,
) -> list[dict]:
    """
    Pull Schedule B (disbursements) — money flowing OUT from a PAC/committee.
    Captures direct contributions to candidate committees.

    max_pages: pagination depth per committee.
    """
    transfers: list[dict] = []
    seen_ids: set[str] = set()
    last_index: str | None = None

    async with httpx.AsyncClient(timeout=30) as client:
        for page in range(1, max_pages + 1):
            params: dict = {
                "api_key": API_KEY,
                "committee_id": committee_id,
                "two_year_transaction_period": cycle,
                "per_page": min(limit, 100),
                "sort": "-disbursement_amount",
            }
            if last_index:
                params["last_index"] = last_index

            try:
                resp = await client.get(f"{BASE_URL}/schedules/schedule_b/", params=params)
                resp.raise_for_status()
                data = resp.json()
            except Exception as exc:
                print(f"[fec_api] Schedule B page {page} for {committee_id}: {exc}")
                break

            page_results = data.get("results", [])
            for t in page_results:
                sub_id = t.get("sub_id") or ""
                if sub_id and sub_id in seen_ids:
                    continue
                if sub_id:
                    seen_ids.add(sub_id)
                transfers.append({
                    "id": f"fec_transfer_{sub_id}",
                    "donor_committee_id": committee_id,
                    "recipient_name": t.get("recipient_name", ""),
                    "recipient_committee_id": t.get("recipient_committee_id"),
                    "amount": float(t.get("disbursement_amount", 0)),
                    "date": t.get("disbursement_date"),
                    "purpose": t.get("disbursement_description", ""),
                    "source": "fec",
                })

            pagination = data.get("pagination", {})
            last_index = pagination.get("last_indexes", {}).get("last_index")
            if not last_index:
                break
            if len(page_results) < params["per_page"]:
                break

            await asyncio.sleep(_PAGE_DELAY)

    return transfers


async def fetch_independent_expenditures(
    committee_id: str,
    cycle: int = 2024,
    limit: int = 100,
) -> list[dict]:
    """
    Pull Schedule E (independent expenditures) — PAC spending for/against candidates
    that is NOT coordinated. This is the primary Super PAC spending channel.
    """
    async with httpx.AsyncClient(timeout=30) as client:
        params = {
            "api_key": API_KEY,
            "committee_id": committee_id,
            "two_year_transaction_period": cycle,
            "per_page": min(limit, 100),
            "sort": "-expenditure_amount",
        }
        try:
            resp = await client.get(f"{BASE_URL}/schedules/schedule_e/", params=params)
            resp.raise_for_status()
            data = resp.json()
        except Exception:
            return []

    results = []
    for e in data.get("results", []):
        results.append({
            "id": f"fec_ie_{e.get('file_number', '')}_{e.get('transaction_id', '')}",
            "committee_id": committee_id,
            "candidate_id": e.get("candidate_id", ""),
            "candidate_name": e.get("candidate_name", ""),
            "support_oppose": e.get("support_oppose_indicator", ""),
            "amount": float(e.get("expenditure_amount", 0)),
            "date": e.get("expenditure_date"),
            "purpose": e.get("expenditure_description", ""),
            "payee_name": e.get("payee_name", ""),
            "source": "fec_schedule_e",
        })
    return results
