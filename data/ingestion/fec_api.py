"""
FEC (Federal Election Commission) API ingestion.
Pulls PAC data, committee contributions, and itemized donor records.
Docs: https://api.open.fec.gov/developers
Auth: ?api_key= query param (set FEC_API_KEY in .env)
"""
import os
from typing import Any

import httpx

BASE_URL = "https://api.open.fec.gov/v1"
API_KEY = os.getenv("FEC_API_KEY", "DEMO_KEY")  # DEMO_KEY is FEC's public rate-limited key

if API_KEY == "DEMO_KEY":
    print("[fec_api] Using FEC DEMO_KEY — rate limited to 40 req/hour. Set FEC_API_KEY for production.")


async def fetch_committees(
    committee_type: str | None = None,
    cycle: int = 2024,
    limit: int = 100,
) -> list[dict]:
    """
    Pull PAC and committee registrations.
    committee_type: 'O' = Super PAC, 'Q' = Qualified party, 'N' = Non-party etc.
    """
    async with httpx.AsyncClient(timeout=30) as client:
        params = {
            "api_key": API_KEY,
            "per_page": limit,
            "cycle": cycle,
        }
        if committee_type:
            params["committee_type"] = committee_type
        resp = await client.get(f"{BASE_URL}/committees/", params=params)
        resp.raise_for_status()
        data = resp.json()

    results = []
    for c in data.get("results", []):
        results.append({
            "id": f"pac_{c.get('committee_id')}",
            "fec_id": c.get("committee_id"),
            "name": c.get("name", ""),
            "committee_type": c.get("committee_type"),
            "party": c.get("party", ""),
            "treasurer": c.get("treasurer_name", ""),
            "source": "fec",
        })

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
    min_amount: float = 1000.0,
    limit: int = 100,
) -> list[dict]:
    """
    Pull itemized Schedule A (receipts) for a committee — the individual donor records.
    This is the key data for tracing money flows to candidates.
    """
    async with httpx.AsyncClient(timeout=30) as client:
        params = {
            "api_key": API_KEY,
            "committee_id": committee_id,
            "two_year_transaction_period": cycle,
            "min_amount": min_amount,
            "sort": "-contribution_receipt_amount",
            "per_page": limit,
        }
        resp = await client.get(f"{BASE_URL}/schedules/schedule_a/", params=params)
        resp.raise_for_status()
        data = resp.json()

    donations = []
    for d in data.get("results", []):
        donations.append({
            "id": f"fec_donation_{d.get('sub_id', d.get('transaction_id', ''))}",
            "donor_name": d.get("contributor_name", ""),
            "donor_employer": d.get("contributor_employer", ""),
            "donor_occupation": d.get("contributor_occupation", ""),
            "recipient_committee_id": committee_id,
            "amount": float(d.get("contribution_receipt_amount", 0)),
            "date": d.get("contribution_receipt_date"),
            "transaction_id": d.get("transaction_id"),
            "source": "fec",
        })

    return donations


async def fetch_committee_to_candidate_transfers(
    committee_id: str,
    cycle: int = 2024,
    limit: int = 100,
) -> list[dict]:
    """
    Pull Schedule B (disbursements) — money flowing OUT from a PAC/committee.
    Captures direct contributions to candidate committees.
    """
    async with httpx.AsyncClient(timeout=30) as client:
        params = {
            "api_key": API_KEY,
            "committee_id": committee_id,
            "two_year_transaction_period": cycle,
            "per_page": limit,
            "sort": "-disbursement_amount",
        }
        resp = await client.get(f"{BASE_URL}/schedules/schedule_b/", params=params)
        resp.raise_for_status()
        data = resp.json()

    transfers = []
    for t in data.get("results", []):
        transfers.append({
            "id": f"fec_transfer_{t.get('sub_id', '')}",
            "donor_committee_id": committee_id,
            "recipient_name": t.get("recipient_name", ""),
            "recipient_committee_id": t.get("recipient_committee_id"),
            "amount": float(t.get("disbursement_amount", 0)),
            "date": t.get("disbursement_date"),
            "purpose": t.get("disbursement_description", ""),
            "source": "fec",
        })

    return transfers
