"""
Ingest GovInfo Congressional Report metadata for the current Congress and
link reports to bills already present in the database.

Run cadence:
- Daily while Congress is in session.
- Safe to rerun: upserts by `package_id`.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
from dotenv import load_dotenv
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from utils import PROJECT_ROOT, retry_async, update_source_status

BACKEND_ROOT = PROJECT_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

load_dotenv(BACKEND_ROOT / ".env")

from database import AsyncSessionLocal, create_tables  # noqa: E402
from models.entities import Bill, CongressionalReport  # noqa: E402
from models.relationships import BillReportLink  # noqa: E402

API_KEY = os.getenv("GOVINFO_API_KEY", "")
BASE_URL = "https://api.govinfo.gov/collections/CRPT"
CACHE_DIR = PROJECT_ROOT / "data" / "cache"
CACHE_DIR.mkdir(parents=True, exist_ok=True)
BATCH_SIZE = 250


async def fetch_reports_page(client: httpx.AsyncClient, start_date: str, offset_mark: str = "*") -> dict:
    async def _do_fetch():
        params = {"pageSize": 100, "offsetMark": offset_mark, "api_key": API_KEY}
        response = await client.get(f"{BASE_URL}/{start_date}", params=params)
        response.raise_for_status()
        return response.json()

    return await retry_async(_do_fetch, source="govinfo_reports")


def normalize_report(raw: dict) -> dict:
    related_bill = None
    related_bills = raw.get("bill") or raw.get("relatedBills") or raw.get("relatedBillsList") or []
    if isinstance(related_bills, list) and related_bills:
        first = related_bills[0]
        if isinstance(first, dict):
            related_bill = first.get("number") or first.get("billNumber")
        else:
            related_bill = str(first)

    summary = raw.get("summary") or raw.get("summaryText")
    package_id = raw.get("packageId")
    return {
        "package_id": package_id,
        "report_number": raw.get("reportNumber") or raw.get("number"),
        "title": raw.get("title") or raw.get("packageTitle") or package_id,
        "congress_number": int(raw.get("congress", 119) or 119),
        "chamber": raw.get("chamber"),
        "published_at": _parse_dt(raw.get("dateIssued") or raw.get("lastModified")),
        "related_bill_number": related_bill,
        "summary_text": summary,
        "details_url": raw.get("detailsLink") or raw.get("packageLink"),
        "last_updated": datetime.now(UTC).replace(tzinfo=None),
    }


async def pull_reports() -> list[dict]:
    if not API_KEY:
        raise RuntimeError("GOVINFO_API_KEY is not set")

    reports = []
    async with httpx.AsyncClient(timeout=60) as client:
        offset_mark = "*"
        while True:
            data = await fetch_reports_page(client, "2025-01-01T00:00:00Z", offset_mark=offset_mark)
            page_reports = [normalize_report(item) for item in data.get("packages", []) or data.get("results", [])]
            reports.extend([report for report in page_reports if report["congress_number"] == 119])
            next_page = data.get("nextPage")
            if next_page and "offsetMark=" in next_page:
                offset_mark = parse_qs(urlparse(next_page).query).get("offsetMark", [None])[0]
            else:
                offset_mark = next_page
            if not offset_mark:
                break
    return reports


async def upsert_reports(reports: list[dict]) -> tuple[int, int]:
    await create_tables()
    async with AsyncSessionLocal() as session:
        existing = await session.execute(
            select(CongressionalReport.package_id).where(
                CongressionalReport.package_id.in_([report["package_id"] for report in reports if report.get("package_id")])
            )
        )
        existing_ids = set(existing.scalars().all())

        bills = await session.execute(select(Bill.id, Bill.number))
        bill_lookup = {bill_number.lower(): bill_id for bill_id, bill_number in bills.all()}

        enriched_reports = []
        links = []
        for report in reports:
            related_bill = (report.get("related_bill_number") or "").replace(".", "").replace(" ", "").lower()
            bill_id = bill_lookup.get(related_bill)
            enriched_reports.append({**report, "bill_id": bill_id})
            if bill_id and report.get("package_id"):
                links.append({
                    "id": f"bill_report_{bill_id}_{report['package_id']}",
                    "bill_id": bill_id,
                    "package_id": report["package_id"],
                    "report_number": report.get("report_number"),
                    "last_updated": datetime.now(UTC).replace(tzinfo=None),
                })

        for index in range(0, len(enriched_reports), BATCH_SIZE):
            batch = enriched_reports[index:index + BATCH_SIZE]
            reports_stmt = insert(CongressionalReport).values(batch)
            reports_upsert = reports_stmt.on_conflict_do_update(
                index_elements=[CongressionalReport.package_id],
                set_={
                    "bill_id": reports_stmt.excluded.bill_id,
                    "report_number": reports_stmt.excluded.report_number,
                    "title": reports_stmt.excluded.title,
                    "congress_number": reports_stmt.excluded.congress_number,
                    "chamber": reports_stmt.excluded.chamber,
                    "published_at": reports_stmt.excluded.published_at,
                    "related_bill_number": reports_stmt.excluded.related_bill_number,
                    "summary_text": reports_stmt.excluded.summary_text,
                    "details_url": reports_stmt.excluded.details_url,
                    "last_updated": reports_stmt.excluded.last_updated,
                },
            )
            await session.execute(reports_upsert)

        if links:
            for index in range(0, len(links), BATCH_SIZE):
                batch = links[index:index + BATCH_SIZE]
                links_stmt = insert(BillReportLink).values(batch)
                links_upsert = links_stmt.on_conflict_do_update(
                    index_elements=[BillReportLink.id],
                    set_={
                        "report_number": links_stmt.excluded.report_number,
                        "last_updated": links_stmt.excluded.last_updated,
                    },
                )
                await session.execute(links_upsert)

        await session.commit()

    inserted = sum(1 for report in reports if report["package_id"] not in existing_ids)
    updated = len(reports) - inserted
    return inserted, updated


async def main() -> None:
    reports = await pull_reports()
    inserted, updated = await upsert_reports(reports)
    cache_path = CACHE_DIR / "govinfo_reports_latest.json"
    cache_path.write_text(json.dumps(reports, indent=2, default=str), encoding="utf-8")
    update_source_status(
        "govinfo_reports",
        record_count=len(reports),
        extra={"inserted": inserted, "updated": updated},
    )
    print(f"[govinfo_reports] inserted={inserted} updated={updated} total={len(reports)}")


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


if __name__ == "__main__":
    asyncio.run(main())
