"""
GovTrack.us API ingestion for member voting records.
No API key required. Rate-limit friendly (use batch delays).
Docs: https://www.govtrack.us/developers/api
"""
import asyncio
from typing import Any

import httpx

BASE_URL = "https://www.govtrack.us/api/v2"


async def fetch_person_id(bioguide_id: str, client: httpx.AsyncClient) -> int | None:
    """Resolve a Congress bioguide ID to GovTrack's internal person ID."""
    try:
        resp = await client.get(
            f"{BASE_URL}/person",
            params={"lastname": "", "limit": 500, "fields": "id,bioguideid,firstname,lastname"},
        )
        if resp.status_code != 200:
            return None
        for obj in resp.json().get("objects", []):
            if obj.get("bioguideid") == bioguide_id:
                return obj.get("id")
    except Exception:
        return None
    return None


async def build_bioguide_to_govtrack_map(bioguide_ids: list[str]) -> dict[str, int]:
    """
    Bulk-fetch all current Congress members from GovTrack via the /role endpoint
    and return a {bioguide_id: govtrack_person_id} mapping.
    The numeric person ID is embedded in the person.link URL.
    """
    target = set(bioguide_ids)
    mapping: dict[str, int] = {}

    async with httpx.AsyncClient(timeout=30) as client:
        offset = 0
        limit = 300
        while True:
            resp = await client.get(
                f"{BASE_URL}/role",
                params={"current": True, "limit": limit, "offset": offset},
            )
            if resp.status_code != 200:
                break
            data = resp.json()
            for role in data.get("objects", []):
                person = role.get("person") or {}
                bio = person.get("bioguideid")
                if not bio or bio not in target:
                    continue
                link = person.get("link", "")
                # Extract numeric ID from URL like /congress/members/name/123456
                try:
                    govtrack_id = int(link.rstrip("/").split("/")[-1])
                    mapping[bio] = govtrack_id
                except (ValueError, IndexError):
                    pass
            total = data.get("meta", {}).get("total_count", 0)
            offset += limit
            if offset >= total:
                break

    return mapping


_CONGRESS_START_DATES = {
    119: "2025-01-03",
    118: "2023-01-03",
    117: "2021-01-03",
}


async def fetch_member_votes_govtrack(
    govtrack_person_id: int,
    congress: int = 119,
    limit: int = 50,
    client: httpx.AsyncClient | None = None,
) -> list[dict]:
    """
    Fetch recent roll call vote positions for one member from GovTrack.
    Returns list of {bill_number, position, date, roll_call_number, question, passed}.
    """
    own_client = client is None
    if own_client:
        client = httpx.AsyncClient(timeout=30)

    start_date = _CONGRESS_START_DATES.get(congress, "2025-01-03")

    votes: list[dict] = []
    try:
        resp = await client.get(
            f"{BASE_URL}/vote_voter",
            params={
                "person": govtrack_person_id,
                "created__gte": start_date,
                "sort": "-created",
                "limit": limit,
            },
        )
        if resp.status_code != 200:
            return votes

        for record in resp.json().get("objects", []):
            vote_meta = record.get("vote") or {}
            option = record.get("option") or {}
            key = (option.get("key") or "").upper()

            if key in ("Y", "+", "YEA", "AYE"):
                position = "for"
            elif key in ("N", "-", "NAY", "NO"):
                position = "against"
            else:
                position = "abstain"

            question = vote_meta.get("question") or ""
            bill_number = _bill_number_from_question(question)

            votes.append({
                "bill_number": bill_number,
                "bill_title": question,
                "position": position,
                "date": (record.get("created") or "")[:10] or None,
                "roll_call_id": vote_meta.get("number"),
                "question": question,
                "passed": vote_meta.get("passed"),
                "source": "govtrack",
            })
    finally:
        if own_client:
            await client.aclose()

    return votes


async def fetch_all_member_votes(
    members: list[dict],
    congress: int = 119,
    votes_per_member: int = 50,
    concurrency: int = 5,
) -> dict[str, list[dict]]:
    """
    Fetch voting records for all members. Returns {member_id: [votes]}.
    Uses the bioguide_id from each member record.
    """
    bioguide_ids = [m["bioguide_id"] for m in members if m.get("bioguide_id")]
    print(f"[govtrack] Building bioguide -> GovTrack ID map for {len(bioguide_ids)} members...")
    bio_to_govtrack = await build_bioguide_to_govtrack_map(bioguide_ids)
    print(f"[govtrack] Resolved {len(bio_to_govtrack)}/{len(bioguide_ids)} members")

    # Map member_id -> bioguide_id for the return value
    member_id_to_bio = {m["id"]: m["bioguide_id"] for m in members if m.get("bioguide_id")}

    semaphore = asyncio.Semaphore(concurrency)
    results: dict[str, list[dict]] = {}

    async with httpx.AsyncClient(timeout=30) as client:
        async def _fetch_one(member_id: str, bioguide_id: str) -> None:
            govtrack_id = bio_to_govtrack.get(bioguide_id)
            if not govtrack_id:
                return
            async with semaphore:
                try:
                    votes = await fetch_member_votes_govtrack(
                        govtrack_id, congress=congress, limit=votes_per_member, client=client
                    )
                    results[member_id] = votes
                except Exception as exc:
                    print(f"[govtrack] x votes for {bioguide_id}: {exc}")

        tasks = [_fetch_one(mid, bio) for mid, bio in member_id_to_bio.items()]
        # Run in batches of 50 to avoid overwhelming GovTrack
        for i in range(0, len(tasks), 50):
            await asyncio.gather(*tasks[i:i + 50])
            if i + 50 < len(tasks):
                await asyncio.sleep(1)

    return results


def _bill_number_from_question(question: str) -> str | None:
    """
    Extract a normalized bill number from a GovTrack vote question string.
    Examples:
      'H.R. 42: ...'  -> 'HR42'
      'H.Res. 1175: ...' -> 'HRES1175'
      'S. 100: ...'  -> 'S100'
      'S.J.Res. 7: ...' -> 'SJRES7'
    """
    import re
    if not question:
        return None
    # Match patterns like "H.R. 42", "S. 100", "H.Res. 1175", "S.J.Res. 7"
    match = re.match(
        r"^(H\.R\.|S\.|H\.J\.Res\.|S\.J\.Res\.|H\.Res\.|S\.Res\.|H\.Con\.Res\.|S\.Con\.Res\.)\s*(\d+)",
        question.strip(),
        re.IGNORECASE,
    )
    if not match:
        return None
    type_raw = match.group(1).upper().replace(".", "").replace(" ", "")
    number = match.group(2)
    return f"{type_raw}{number}"
