"""
Ingest legislators, committee memberships, and social/contact metadata from
the unitedstates/congress-legislators raw YAML files. Optionally shells out to
`usc-run` if installed to refresh bills and vote data into `data/unitedstates/`.

Run cadence:
- Daily or after each upstream data refresh.
- Safe to rerun: upserts by `bioguide_id` and logs inserted vs updated counts.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import subprocess
import sys
from collections import defaultdict
from datetime import UTC, date, datetime
from pathlib import Path

import httpx
import yaml
from dotenv import load_dotenv
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from utils import PROJECT_ROOT, retry_async, update_source_status

BACKEND_ROOT = PROJECT_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

load_dotenv(BACKEND_ROOT / ".env")

from database import AsyncSessionLocal, create_tables  # noqa: E402
from models.entities import Representative  # noqa: E402

CURRENT_URL = "https://raw.githubusercontent.com/unitedstates/congress-legislators/main/legislators-current.yaml"
HISTORICAL_URL = "https://raw.githubusercontent.com/unitedstates/congress-legislators/main/legislators-historical.yaml"
COMMITTEES_URL = "https://raw.githubusercontent.com/unitedstates/congress-legislators/main/committees-current.yaml"
MEMBERSHIP_URL = "https://raw.githubusercontent.com/unitedstates/congress-legislators/main/committee-membership-current.yaml"
SOCIAL_URL = "https://raw.githubusercontent.com/unitedstates/congress-legislators/main/legislators-social-media.yaml"

CACHE_DIR = PROJECT_ROOT / "data" / "cache"
UNITEDSTATES_DIR = PROJECT_ROOT / "data" / "unitedstates"
CACHE_DIR.mkdir(parents=True, exist_ok=True)
UNITEDSTATES_DIR.mkdir(parents=True, exist_ok=True)
BATCH_SIZE = 250


async def fetch_yaml(client: httpx.AsyncClient, url: str) -> list | dict:
    async def _do_fetch():
        response = await client.get(url)
        response.raise_for_status()
        return yaml.safe_load(response.text) or []

    return await retry_async(_do_fetch, source="unitedstates_legislators")


async def pull_sources() -> dict[str, list | dict]:
    async with httpx.AsyncClient(timeout=60) as client:
        current, historical, committees, memberships, social = await asyncio.gather(
            fetch_yaml(client, CURRENT_URL),
            fetch_yaml(client, HISTORICAL_URL),
            fetch_yaml(client, COMMITTEES_URL),
            fetch_yaml(client, MEMBERSHIP_URL),
            fetch_yaml(client, SOCIAL_URL),
        )
    payload = {
        "current": current,
        "historical": historical,
        "committees": committees,
        "memberships": memberships,
        "social": social,
    }
    cache_path = CACHE_DIR / "unitedstates_legislators_latest.json"
    cache_path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    return payload


def build_committee_lookup(committees: list[dict]) -> dict[str, str]:
    lookup: dict[str, str] = {}
    for committee in committees:
        committee_id = committee.get("thomas_id") or committee.get("house_committee_id") or committee.get("senate_committee_id")
        if committee_id:
            lookup[str(committee_id)] = committee.get("name", str(committee_id))
        for subcommittee in committee.get("subcommittees", []) or []:
            sub_id = f"{committee_id}{subcommittee.get('thomas_id', '')}"
            lookup[sub_id] = f"{committee.get('name', '')}: {subcommittee.get('name', sub_id)}"
    return lookup


def build_membership_map(membership_data: dict, committee_lookup: dict[str, str]) -> dict[str, list[str]]:
    memberships: dict[str, list[str]] = defaultdict(list)
    if not isinstance(membership_data, dict):
        return memberships

    for committee_id, committee_members in membership_data.items():
        if not isinstance(committee_members, list):
            continue
        committee_name = committee_lookup.get(str(committee_id), str(committee_id))
        for member in committee_members:
            bioguide_id = member.get("bioguide")
            if not bioguide_id:
                continue
            label = committee_name
            if member.get("title"):
                label = f"{label} ({member['title']})"
            if label not in memberships[bioguide_id]:
                memberships[bioguide_id].append(label)
    return memberships


def build_social_map(social_entries: list[dict]) -> dict[str, dict]:
    social_map: dict[str, dict] = {}
    if not isinstance(social_entries, list):
        return social_map
    for entry in social_entries:
        bioguide_id = (entry.get("id") or {}).get("bioguide")
        if bioguide_id:
            social_map[bioguide_id] = entry.get("social", {}) or {}
    return social_map


def normalize_legislator(entry: dict, *, in_office: bool, memberships: dict[str, list[str]], social_map: dict[str, dict]) -> dict | None:
    bioguide_id = ((entry.get("id") or {}).get("bioguide") or "").strip()
    if not bioguide_id:
        return None

    terms = entry.get("terms") or []
    if not terms:
        return None
    latest_term = terms[-1]
    full_name = (
        (entry.get("name") or {}).get("official_full")
        or " ".join(part for part in [
            (entry.get("name") or {}).get("first"),
            (entry.get("name") or {}).get("middle"),
            (entry.get("name") or {}).get("last"),
        ] if part)
    ).strip()
    social = social_map.get(bioguide_id, {})

    chamber = "senate" if latest_term.get("type") == "sen" else "house"
    party = latest_term.get("party") or latest_term.get("caucus")
    district = latest_term.get("district")
    if district is not None:
        district = str(district)

    return {
        "id": f"rep_{bioguide_id.lower()}",
        "name": full_name,
        "party": party,
        "state": latest_term.get("state"),
        "chamber": chamber,
        "district": district,
        "bioguide_id": bioguide_id,
        "in_office": in_office,
        "start_date": _parse_date(terms[0].get("start")),
        "end_date": _parse_date(latest_term.get("end")),
        "website": latest_term.get("url"),
        "phone": latest_term.get("phone"),
        "twitter": social.get("twitter"),
        "facebook": social.get("facebook"),
        "youtube": social.get("youtube"),
        "committee_memberships": memberships.get(bioguide_id, []),
        "last_updated": datetime.now(UTC).replace(tzinfo=None),
    }


def merge_legislators(current: list[dict], historical: list[dict], memberships: dict[str, list[str]], social_map: dict[str, dict]) -> dict[str, dict]:
    merged: dict[str, dict] = {}
    for source, in_office in ((historical, False), (current, True)):
        for entry in source:
            record = normalize_legislator(entry, in_office=in_office, memberships=memberships, social_map=social_map)
            if not record:
                continue
            existing = merged.get(record["bioguide_id"])
            if existing is None:
                merged[record["bioguide_id"]] = record
                continue
            existing_end = existing.get("end_date") or date.min
            current_end = record.get("end_date") or date.max
            if current_end >= existing_end:
                merged[record["bioguide_id"]] = record
    return merged


async def upsert_legislators(records: list[dict]) -> tuple[int, int]:
    await create_tables()
    async with AsyncSessionLocal() as session:
        bioguide_ids = [record["bioguide_id"] for record in records]
        existing = await session.execute(
            select(Representative.bioguide_id).where(Representative.bioguide_id.in_(bioguide_ids))
        )
        existing_ids = set(existing.scalars().all())

        for index in range(0, len(records), BATCH_SIZE):
            batch = records[index:index + BATCH_SIZE]
            statement = insert(Representative).values(batch)
            upsert = statement.on_conflict_do_update(
                index_elements=[Representative.bioguide_id],
                set_={
                    "id": statement.excluded.id,
                    "name": statement.excluded.name,
                    "party": statement.excluded.party,
                    "state": statement.excluded.state,
                    "chamber": statement.excluded.chamber,
                    "district": statement.excluded.district,
                    "start_date": statement.excluded.start_date,
                    "end_date": statement.excluded.end_date,
                    "in_office": statement.excluded.in_office,
                    "website": statement.excluded.website,
                    "phone": statement.excluded.phone,
                    "twitter": statement.excluded.twitter,
                    "facebook": statement.excluded.facebook,
                    "youtube": statement.excluded.youtube,
                    "committee_memberships": statement.excluded.committee_memberships,
                    "last_updated": statement.excluded.last_updated,
                },
            )
            await session.execute(upsert)
        await session.commit()

    inserted = sum(1 for record in records if record["bioguide_id"] not in existing_ids)
    updated = len(records) - inserted
    return inserted, updated


def run_usc_scrapers() -> None:
    usc_run = shutil.which("usc-run")
    if not usc_run:
        return

    commands = [
        [usc_run, "govinfo", "--collections=BILLS"],
        [usc_run, "votes"],
    ]
    for command in commands:
        subprocess.run(command, cwd=UNITEDSTATES_DIR, check=False)


async def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest unitedstates legislator YAML and committee metadata")
    parser.add_argument("--skip-scrapers", action="store_true")
    args = parser.parse_args()

    payload = await pull_sources()
    committee_lookup = build_committee_lookup(payload["committees"])
    memberships = build_membership_map(payload["memberships"], committee_lookup)
    social_map = build_social_map(payload["social"])
    records = list(merge_legislators(payload["current"], payload["historical"], memberships, social_map).values())
    inserted, updated = await upsert_legislators(records)

    if not args.skip_scrapers:
        run_usc_scrapers()

    update_source_status(
        "unitedstates_legislators",
        record_count=len(records),
        extra={"inserted": inserted, "updated": updated},
    )
    print(f"[unitedstates_legislators] inserted={inserted} updated={updated} total={len(records)}")


def _parse_date(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


if __name__ == "__main__":
    asyncio.run(main())
