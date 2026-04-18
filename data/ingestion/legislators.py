"""
Ingest legislators from the UnitedStates congress-legislators YAML sources and
cross-reference current members with Congress.gov before upserting into the
representatives table.

What it pulls:
- `legislators-current.yaml`
- `legislators-historical.yaml`
- Congress.gov current member summaries for mismatch checks

Run cadence:
- Daily during active development, or at minimum weekly while the product is live.
- Safe to rerun: rows are deduplicated by `bioguide_id` and upserted in place.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import date, datetime
from pathlib import Path

import httpx
import yaml
from dotenv import load_dotenv
from sqlalchemy.dialects.postgresql import insert

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = PROJECT_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

load_dotenv(BACKEND_ROOT / ".env")

from database import AsyncSessionLocal, create_tables  # noqa: E402
from ingestion.congress_api import fetch_members  # noqa: E402
from models.entities import Representative  # noqa: E402

CURRENT_URL = "https://raw.githubusercontent.com/unitedstates/congress-legislators/main/legislators-current.yaml"
HISTORICAL_URL = "https://raw.githubusercontent.com/unitedstates/congress-legislators/main/legislators-historical.yaml"
CACHE_DIR = PROJECT_ROOT / "data" / "cache"
CACHE_DIR.mkdir(exist_ok=True)


async def fetch_yaml(client: httpx.AsyncClient, url: str) -> list[dict]:
    response = await client.get(url)
    response.raise_for_status()
    payload = yaml.safe_load(response.text) or []
    return payload if isinstance(payload, list) else []


async def load_legislators() -> tuple[list[dict], list[dict]]:
    async with httpx.AsyncClient(timeout=60) as client:
        current, historical = await asyncio.gather(
            fetch_yaml(client, CURRENT_URL),
            fetch_yaml(client, HISTORICAL_URL),
        )
    return current, historical


def build_legislator_record(entry: dict, in_office_override: bool | None = None) -> dict | None:
    bioguide_id = ((entry.get("id") or {}).get("bioguide") or "").strip()
    if not bioguide_id:
        return None

    terms = entry.get("terms") or []
    if not terms:
        return None
    latest_term = terms[-1]

    social = entry.get("social") or {}
    extra = entry.get("extra") or {}
    name = entry.get("name") or {}
    start_date = _parse_date(terms[0].get("start"))
    end_date = _parse_date(latest_term.get("end"))
    full_name = (
        name.get("official_full")
        or " ".join(part for part in [name.get("first"), name.get("middle"), name.get("last")] if part)
    ).strip()

    chamber = latest_term.get("type", "")
    chamber = "senate" if chamber == "sen" else "house"
    district = latest_term.get("district")
    if district is not None:
        district = str(district)

    in_office = bool(in_office_override if in_office_override is not None else end_date is None or end_date >= date.today())
    return {
        "id": f"rep_{bioguide_id.lower()}",
        "name": full_name,
        "party": latest_term.get("party"),
        "state": latest_term.get("state"),
        "chamber": chamber,
        "district": district,
        "bioguide_id": bioguide_id,
        "start_date": start_date,
        "end_date": end_date,
        "in_office": in_office,
        "twitter": social.get("twitter"),
        "website": extra.get("official_url") or latest_term.get("url"),
        "phone": latest_term.get("phone"),
        "last_updated": datetime.utcnow(),
    }


def merge_legislator_records(current: list[dict], historical: list[dict]) -> dict[str, dict]:
    merged: dict[str, dict] = {}

    for source, in_office in ((historical, False), (current, True)):
        for entry in source:
            record = build_legislator_record(entry, in_office_override=in_office)
            if not record:
                continue
            existing = merged.get(record["bioguide_id"])
            if not existing:
                merged[record["bioguide_id"]] = record
                continue

            existing_end = existing.get("end_date") or date.min
            record_end = record.get("end_date") or date.max
            if record_end >= existing_end:
                merged[record["bioguide_id"]] = record

    return merged


def find_mismatches(records: dict[str, dict], congress_members: list[dict]) -> list[dict]:
    congress_by_bioguide = {member.get("bioguide_id"): member for member in congress_members if member.get("bioguide_id")}
    mismatches = []

    for bioguide_id, record in records.items():
        congress_member = congress_by_bioguide.get(bioguide_id)
        if record["in_office"] and not congress_member:
            mismatches.append({
                "bioguide_id": bioguide_id,
                "issue": "missing_from_congress_api",
                "record": record,
            })
            continue

        if not congress_member:
            continue

        for field in ("party", "state", "chamber"):
            record_value = (record.get(field) or "").lower()
            congress_value = (congress_member.get(field) or "").lower()
            if record_value and congress_value and record_value != congress_value:
                mismatches.append({
                    "bioguide_id": bioguide_id,
                    "issue": f"{field}_mismatch",
                    "unitedstates": record.get(field),
                    "congress": congress_member.get(field),
                })

    return mismatches


async def upsert_legislators(records: list[dict], dry_run: bool = False) -> int:
    if dry_run or not records:
        return len(records)

    await create_tables()
    async with AsyncSessionLocal() as session:
        statement = insert(Representative).values(records)
        upsert_statement = statement.on_conflict_do_update(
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
                "twitter": statement.excluded.twitter,
                "website": statement.excluded.website,
                "phone": statement.excluded.phone,
                "last_updated": statement.excluded.last_updated,
            },
        )
        await session.execute(upsert_statement)
        await session.commit()

    return len(records)


async def main() -> None:
    parser = argparse.ArgumentParser(description="Upsert legislators from unitedstates YAML + Congress.gov verification")
    parser.add_argument("--dry-run", action="store_true", help="Parse and compare data without writing to PostgreSQL")
    args = parser.parse_args()

    current, historical = await load_legislators()
    records = merge_legislator_records(current, historical)
    congress_members = await fetch_members()
    mismatches = find_mismatches(records, congress_members)

    payload = list(records.values())
    count = await upsert_legislators(payload, dry_run=args.dry_run)

    mismatch_path = CACHE_DIR / "legislator_mismatches_latest.json"
    mismatch_path.write_text(json.dumps(mismatches, indent=2, default=str), encoding="utf-8")

    print(f"[legislators] Parsed {len(current)} current and {len(historical)} historical entries.")
    print(f"[legislators] Prepared {len(payload)} unique legislators.")
    print(f"[legislators] {'Validated' if args.dry_run else 'Upserted'} {count} legislators.")
    print(f"[legislators] Wrote {len(mismatches)} mismatch records to {mismatch_path}.")


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    return date.fromisoformat(value)


if __name__ == "__main__":
    asyncio.run(main())
