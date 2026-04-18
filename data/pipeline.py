"""
Unified ingestion pipeline: pulls from all three APIs, resolves entities,
and writes to PostgreSQL. Run this script to populate the database.

Usage:
    cd data
    python pipeline.py [--full] [--congress-only] [--fec-only] [--lda-only]

Flags:
    --full          Run all sources (default)
    --congress-only  Pull only Congress.gov data
    --fec-only       Pull only FEC data
    --lda-only       Pull only LDA data
"""
import argparse
import asyncio
import json
import os
import sys
from datetime import datetime
from pathlib import Path

# Allow imports from backend
sys.path.insert(0, str(Path(__file__).parent.parent / "backend"))

from ingestion.congress_api import fetch_all_bills, fetch_members, fetch_member_votes
from ingestion.entity_resolution import EntityResolver
from ingestion.fec_api import fetch_committees, fetch_itemized_donations
from ingestion.lda_api import fetch_filings, fetch_registrations

CACHE_DIR = Path(__file__).parent / "cache"
CACHE_DIR.mkdir(exist_ok=True)


async def run_congress(resolver: EntityResolver) -> dict:
    print("[pipeline] Fetching Congress.gov members...")
    members = await fetch_members()
    print(f"  → {len(members)} members")

    print("[pipeline] Fetching bills (118th Congress)...")
    bills = await fetch_all_bills(congress=118, limit=100)
    print(f"  → {len(bills)} bills")

    # Resolve members into canonical entities
    for m in members:
        resolver.add(m)

    return {"members": members, "bills": bills}


async def run_fec(resolver: EntityResolver) -> dict:
    print("[pipeline] Fetching FEC committees (Super PACs)...")
    committees = await fetch_committees(committee_type="O", cycle=2024, limit=50)
    print(f"  → {len(committees)} committees")

    for c in committees:
        resolver.add(c)

    # Sample donations for the first 5 committees
    all_donations = []
    for c in committees[:5]:
        fec_id = c.get("fec_id", "")
        if not fec_id:
            continue
        donations = await fetch_itemized_donations(fec_id, cycle=2024, limit=50)
        all_donations.extend(donations)
        print(f"  → {len(donations)} donations for {c['name']}")

    return {"committees": committees, "donations": all_donations}


async def run_lda(resolver: EntityResolver) -> dict:
    print("[pipeline] Fetching LDA registrations...")
    registrations = await fetch_registrations(limit=100)
    print(f"  → {len(registrations)} registrations")

    print("[pipeline] Fetching LDA filings (2024)...")
    filings = await fetch_filings(filing_year=2024, limit=100)
    print(f"  → {len(filings)} filings")

    for r in registrations:
        resolver.add({"id": f"lda_{r['registrant_id']}", "name": r["registrant_name"], "source": "lda"})
        resolver.add({"id": f"lda_client_{r['client_id']}", "name": r["client_name"], "source": "lda"})

    return {"registrations": registrations, "filings": filings}


def save_cache(name: str, data: dict) -> None:
    path = CACHE_DIR / f"{name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    with open(path, "w") as f:
        json.dump(data, f, indent=2, default=str)
    print(f"[pipeline] Cached → {path}")


async def main():
    parser = argparse.ArgumentParser(description="LobbyTrace data ingestion pipeline")
    parser.add_argument("--congress-only", action="store_true")
    parser.add_argument("--fec-only", action="store_true")
    parser.add_argument("--lda-only", action="store_true")
    args = parser.parse_args()

    run_all = not any([args.congress_only, args.fec_only, args.lda_only])
    resolver = EntityResolver(similarity_threshold=0.85)
    results = {}

    if run_all or args.congress_only:
        results["congress"] = await run_congress(resolver)

    if run_all or args.fec_only:
        results["fec"] = await run_fec(resolver)

    if run_all or args.lda_only:
        results["lda"] = await run_lda(resolver)

    canonical = resolver.get_entities()
    print(f"\n[pipeline] Resolved {len(canonical)} canonical entities across all sources.")

    results["resolved_entities"] = canonical
    save_cache("pipeline_run", results)
    print("[pipeline] Done. Load cache files into PostgreSQL with your preferred ETL tool.")


if __name__ == "__main__":
    asyncio.run(main())
