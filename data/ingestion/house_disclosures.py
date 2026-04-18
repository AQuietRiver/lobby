"""
Ingest House financial disclosure index metadata for the last five years and
link matched filings to representatives. Stores only metadata and PDF URLs.

Run cadence:
- Weekly during session, or immediately after the Clerk posts a new annual index.
- Safe to rerun: upserts by `filing_id`.
"""
from __future__ import annotations

import asyncio
import io
import json
import sys
import zipfile
from datetime import datetime
from pathlib import Path
from xml.etree import ElementTree as ET

import httpx
from dotenv import load_dotenv
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from utils import PROJECT_ROOT, retry_async, update_source_status

BACKEND_ROOT = PROJECT_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

load_dotenv(BACKEND_ROOT / ".env")

from database import AsyncSessionLocal, create_tables  # noqa: E402
from models.entities import HouseFinancialDisclosure, Representative  # noqa: E402
from models.relationships import RepresentativeDisclosureLink  # noqa: E402

BASE_URL = "https://disclosures-clerk.house.gov/public_disc/financial-pdfs"
CACHE_DIR = PROJECT_ROOT / "data" / "cache"
CACHE_DIR.mkdir(parents=True, exist_ok=True)
BATCH_SIZE = 250


async def fetch_zip(client: httpx.AsyncClient, year: int) -> bytes:
    async def _do_fetch():
        response = await client.get(f"{BASE_URL}/{year}FD.ZIP")
        response.raise_for_status()
        return response.content

    return await retry_async(_do_fetch, source="house_disclosures")


def parse_index_xml(zip_bytes: bytes) -> list[dict]:
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as archive:
        xml_name = next((name for name in archive.namelist() if name.lower().endswith(".xml")), None)
        if not xml_name:
            return []
        root = ET.fromstring(archive.read(xml_name))

    records = []
    seen = set()
    for filing in root.iter():
        normalized = _extract_disclosure_fields(filing)
        filing_id = normalized.get("filing_id")
        if filing_id and normalized.get("doc_id") and filing_id not in seen:
            seen.add(filing_id)
            records.append(normalized)
    return records


def _extract_disclosure_fields(element: ET.Element) -> dict:
    children = {child.tag.split("}")[-1].lower(): (child.text or "").strip() for child in list(element)}
    year = children.get("year")
    doc_id = children.get("docid")
    filing_id = children.get("filingid") or (f"{year}-{doc_id}" if year and doc_id else None)
    return {
        "filing_id": filing_id,
        "first_name": children.get("first"),
        "last_name": children.get("last"),
        "state_district_code": children.get("statedistrictcode") or children.get("statedst"),
        "filing_year": int(year) if year and year.isdigit() else None,
        "filing_type": children.get("filingtype"),
        "doc_id": doc_id,
        "pdf_url": f"{BASE_URL}/{year}/{doc_id}.pdf" if year and doc_id else None,
    }


async def load_rep_lookup(session) -> dict[tuple[str, str], Representative]:
    reps = await session.execute(select(Representative))
    lookup: dict[tuple[str, str], Representative] = {}
    for rep in reps.scalars():
        last = (rep.name or "").split()[-1].lower()
        state = (rep.state or "").lower()
        lookup[(last, state)] = rep
    return lookup


def match_representative(record: dict, rep_lookup: dict[tuple[str, str], Representative]) -> Representative | None:
    code = (record.get("state_district_code") or "").strip().upper()
    state = code[:2].lower() if len(code) >= 2 else ""
    last = (record.get("last_name") or "").replace(",", "").strip().lower()
    return rep_lookup.get((last, state))


async def upsert_disclosures(records: list[dict]) -> tuple[int, int]:
    await create_tables()
    async with AsyncSessionLocal() as session:
        rep_lookup = await load_rep_lookup(session)
        matched_records = []
        links = []
        for record in records:
            if not record.get("filing_id") or not record.get("doc_id") or not record.get("pdf_url"):
                continue
            rep = match_representative(record, rep_lookup)
            matched_records.append({
                **record,
                "representative_id": rep.id if rep else None,
                "bioguide_id": rep.bioguide_id if rep else None,
                "last_updated": datetime.utcnow(),
            })
            if rep and record.get("filing_id") and record.get("pdf_url"):
                links.append({
                    "id": f"disclosure_link_{rep.id}_{record['filing_id']}",
                    "representative_id": rep.id,
                    "filing_id": record["filing_id"],
                    "filing_year": record.get("filing_year") or 0,
                    "pdf_url": record["pdf_url"],
                    "last_updated": datetime.utcnow(),
                })

        existing = await session.execute(
            select(HouseFinancialDisclosure.filing_id).where(
                HouseFinancialDisclosure.filing_id.in_([record["filing_id"] for record in matched_records if record.get("filing_id")])
            )
        )
        existing_ids = set(existing.scalars().all())

        for index in range(0, len(matched_records), BATCH_SIZE):
            batch = matched_records[index:index + BATCH_SIZE]
            disclosures_stmt = insert(HouseFinancialDisclosure).values(batch)
            disclosures_upsert = disclosures_stmt.on_conflict_do_update(
                index_elements=[HouseFinancialDisclosure.filing_id],
                set_={
                    "representative_id": disclosures_stmt.excluded.representative_id,
                    "bioguide_id": disclosures_stmt.excluded.bioguide_id,
                    "first_name": disclosures_stmt.excluded.first_name,
                    "last_name": disclosures_stmt.excluded.last_name,
                    "state_district_code": disclosures_stmt.excluded.state_district_code,
                    "filing_year": disclosures_stmt.excluded.filing_year,
                    "filing_type": disclosures_stmt.excluded.filing_type,
                    "doc_id": disclosures_stmt.excluded.doc_id,
                    "pdf_url": disclosures_stmt.excluded.pdf_url,
                    "last_updated": disclosures_stmt.excluded.last_updated,
                },
            )
            await session.execute(disclosures_upsert)

        if links:
            for index in range(0, len(links), BATCH_SIZE):
                batch = links[index:index + BATCH_SIZE]
                links_stmt = insert(RepresentativeDisclosureLink).values(batch)
                links_upsert = links_stmt.on_conflict_do_update(
                    index_elements=[RepresentativeDisclosureLink.id],
                    set_={
                        "filing_year": links_stmt.excluded.filing_year,
                        "pdf_url": links_stmt.excluded.pdf_url,
                        "last_updated": links_stmt.excluded.last_updated,
                    },
                )
                await session.execute(links_upsert)

        await session.commit()

    inserted = sum(1 for record in matched_records if record["filing_id"] not in existing_ids)
    updated = len(matched_records) - inserted
    return inserted, updated


async def main() -> None:
    years = list(range(2020, 2025))
    async with httpx.AsyncClient(timeout=60) as client:
        zipped = await asyncio.gather(*(fetch_zip(client, year) for year in years))

    records = []
    for content in zipped:
        records.extend(parse_index_xml(content))

    inserted, updated = await upsert_disclosures(records)
    cache_path = CACHE_DIR / "house_disclosures_latest.json"
    cache_path.write_text(json.dumps(records, indent=2, default=str), encoding="utf-8")
    update_source_status(
        "house_disclosures",
        record_count=len(records),
        extra={"inserted": inserted, "updated": updated},
    )
    print(f"[house_disclosures] inserted={inserted} updated={updated} total={len(records)}")


if __name__ == "__main__":
    asyncio.run(main())
