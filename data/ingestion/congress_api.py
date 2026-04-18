"""
Congress.gov API v3 ingestion.
Pulls members, voting records, and bill details.
Docs: https://api.congress.gov/v3
Auth: ?api_key= query param (set CONGRESS_API_KEY in .env)
"""
import asyncio
import os
from typing import Any

import httpx

BASE_URL = "https://api.congress.gov/v3"
API_KEY = os.getenv("CONGRESS_API_KEY", "")

if not API_KEY:
    print("[congress_api] WARNING: CONGRESS_API_KEY not set — API calls will fail.")


async def fetch_members(chamber: str = "both", limit: int = 250) -> list[dict]:
    """
    Pull current members of Congress.
    chamber: 'House' | 'Senate' | 'both'
    Returns a list of member dicts normalized for entity resolution.
    """
    async with httpx.AsyncClient(timeout=30) as client:
        params = {"api_key": API_KEY, "limit": limit, "currentMember": "true"}
        resp = await client.get(f"{BASE_URL}/member", params=params)
        resp.raise_for_status()
        data = resp.json()

    members = []
    for m in data.get("members", []):
        members.append({
            "id": f"congress_{m.get('bioguideId')}",
            "bioguide_id": m.get("bioguideId"),
            "name": m.get("name", ""),
            "party": _normalize_party(m.get("partyName", "")),
            "state": m.get("state", ""),
            "chamber": (m.get("terms") or {}).get("item", [{}])[-1].get("chamber", ""),
            "source": "congress.gov",
        })

    if chamber != "both":
        members = [m for m in members if m["chamber"].lower() == chamber.lower()]

    return members


async def fetch_member_votes(bioguide_id: str, limit: int = 100) -> list[dict]:
    """Pull voting records for a single member by bioguide ID."""
    async with httpx.AsyncClient(timeout=30) as client:
        params = {"api_key": API_KEY, "limit": limit}
        resp = await client.get(
            f"{BASE_URL}/member/{bioguide_id}/votes", params=params
        )
        resp.raise_for_status()
        data = resp.json()

    votes = []
    for v in data.get("votes", []):
        votes.append({
            "bill_number": v.get("bill", {}).get("number"),
            "bill_title": v.get("bill", {}).get("title"),
            "position": _normalize_vote_position(v.get("memberVote", {}).get("vote")),
            "date": v.get("actionDate"),
            "roll_call_id": v.get("rollNumber"),
            "source": "congress.gov",
        })

    return votes


async def fetch_bill(congress: int, bill_type: str, bill_number: str) -> dict | None:
    """Fetch detailed bill metadata including status and policy area."""
    async with httpx.AsyncClient(timeout=30) as client:
        params = {"api_key": API_KEY}
        resp = await client.get(
            f"{BASE_URL}/bill/{congress}/{bill_type}/{bill_number}", params=params
        )
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        data = resp.json().get("bill", {})

    return {
        "id": f"bill_{congress}_{bill_type}_{bill_number}",
        "number": f"{bill_type.upper()}{bill_number}",
        "title": data.get("title", ""),
        "status": data.get("latestAction", {}).get("text", ""),
        "introduced_date": data.get("introducedDate"),
        "policy_area": data.get("policyArea", {}).get("name"),
        "congress_session": str(congress),
        "congress_api_id": data.get("number"),
        "source": "congress.gov",
    }


async def fetch_bills_by_type(congress: int, bill_type: str, limit: int = 100) -> list[dict]:
    """Fetch recently-active bills of a specific type sorted by latest action date."""
    async with httpx.AsyncClient(timeout=30) as client:
        params = {"api_key": API_KEY, "limit": limit, "sort": "latestAction.actionDate", "direction": "desc"}
        resp = await client.get(f"{BASE_URL}/bill/{congress}/{bill_type}", params=params)
        if resp.status_code == 404:
            return []
        resp.raise_for_status()
        bills = resp.json().get("bills", [])
    return [
        {
            "id": f"bill_{congress}_{b.get('type', bill_type)}_{b.get('number')}",
            "number": f"{b.get('type', bill_type).upper()}{b.get('number', '')}",
            "title": b.get("title", ""),
            "status": b.get("latestAction", {}).get("text", ""),
            "introduced_date": b.get("introducedDate"),
            "policy_area": b.get("policyArea", {}).get("name"),
            "congress_session": str(congress),
            "source": "congress.gov",
        }
        for b in bills
    ]


async def fetch_all_bills(congress: int = 118, limit: int = 100) -> list[dict]:
    """Fetch recent bills with basic metadata for bulk ingestion."""
    async with httpx.AsyncClient(timeout=30) as client:
        params = {"api_key": API_KEY, "limit": limit, "congress": congress}
        resp = await client.get(f"{BASE_URL}/bill", params=params)
        resp.raise_for_status()
        bills = resp.json().get("bills", [])

    return [
        {
            "id": f"bill_{b.get('congress')}_{b.get('type')}_{b.get('number')}",
            "number": f"{b.get('type', '')}{b.get('number', '')}",
            "title": b.get("title", ""),
            "status": b.get("latestAction", {}).get("text", ""),
            "introduced_date": b.get("introducedDate"),
            "policy_area": b.get("policyArea", {}).get("name"),
            "congress_session": str(b.get("congress")),
            "source": "congress.gov",
        }
        for b in bills
    ]


def _normalize_party(raw: str) -> str:
    mapping = {
        "Republican": "R",
        "Democrat": "D",
        "Democratic": "D",
        "Independent": "I",
    }
    return mapping.get(raw, raw[:1].upper() if raw else "?")


def _normalize_vote_position(raw: str | None) -> str:
    if not raw:
        return "abstain"
    raw = raw.lower()
    if raw in ("yea", "yes", "aye"):
        return "for"
    if raw in ("nay", "no"):
        return "against"
    return "abstain"
