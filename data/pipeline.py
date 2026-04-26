"""
Unified ingestion pipeline: pulls from all three APIs, resolves entities,
and writes cache JSON for build_graph.py to consume.

Usage:
    cd data
    python pipeline.py [--congress-only] [--fec-only] [--lda-only]
    python pipeline.py --congress=119 --fec-cycle=2026 --fec-committees=100 --votes-per-member=50
"""
import argparse
import asyncio
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
_BACKEND_ROOT = _PROJECT_ROOT / "backend"
sys.path.insert(0, str(_BACKEND_ROOT))

# Load API keys from backend/.env before importing ingestion modules
try:
    from dotenv import load_dotenv
    load_dotenv(_BACKEND_ROOT / ".env")
except ImportError:
    pass

from ingestion.congress_api import fetch_all_bills, fetch_bill, fetch_bills_by_type, fetch_members
from ingestion.entity_resolution import EntityResolver
from ingestion.fara import fetch_active_registrants, fetch_foreign_principals
from ingestion.fec_api import fetch_committees, fetch_itemized_donations, fetch_committee_to_candidate_transfers
from ingestion.govtrack_votes import fetch_all_member_votes
from ingestion.irs_990 import fetch_990_data
from ingestion.lda_api import fetch_filings, fetch_registrations
from ingestion.usaspending import fetch_contracts

CACHE_DIR = Path(__file__).parent / "cache"
CACHE_DIR.mkdir(exist_ok=True)

CURRENT_CONGRESS = 119
CURRENT_FEC_CYCLE = 2026


async def run_congress(resolver: EntityResolver, congress: int = CURRENT_CONGRESS, votes_per_member: int = 50) -> dict:
    print(f"[pipeline] Fetching Congress.gov members (current session)...")
    members = await fetch_members()
    print(f"  -> {len(members)} members")

    print(f"[pipeline] Fetching bills ({congress}th Congress) by type...")
    # Fetch the key bill types that get voted on most frequently
    bill_types = ["hr", "s", "hres", "sres", "hjres", "sjres", "hconres", "sconres"]
    bill_tasks = [fetch_bills_by_type(congress, bt, limit=100) for bt in bill_types]
    bill_results = await asyncio.gather(*bill_tasks, return_exceptions=True)
    bills: list[dict] = []
    seen_bill_ids: set[str] = set()
    for bt, result in zip(bill_types, bill_results):
        if isinstance(result, Exception):
            print(f"  x bills/{bt}: {result}")
        else:
            for b in result:
                if b["id"] not in seen_bill_ids:
                    seen_bill_ids.add(b["id"])
                    bills.append(b)
    type_counts = {bt: sum(1 for b in bills if b["number"].lower().startswith(bt)) for bt in bill_types}
    print(f"  -> {len(bills)} bills total ({type_counts})")

    for m in members:
        resolver.add(m)

    # Fetch voting records via GovTrack (Congress.gov v3 has no member votes endpoint)
    print(f"[pipeline] Fetching recent votes via GovTrack for {len(members)} members ({votes_per_member} each)...")
    votes_by_member = await fetch_all_member_votes(members, congress=congress, votes_per_member=votes_per_member)
    total_votes = sum(len(v) for v in votes_by_member.values())
    print(f"  -> {total_votes} vote records across {len(votes_by_member)} members")

    # Fetch any bills that were voted on but aren't in our bulk-fetched set
    existing_bill_numbers = {b["number"] for b in bills}
    voted_bill_numbers: set[str] = set()
    for vlist in votes_by_member.values():
        for v in vlist:
            if v.get("bill_number"):
                voted_bill_numbers.add(v["bill_number"])
    missing = voted_bill_numbers - existing_bill_numbers
    if missing:
        import re
        print(f"[pipeline] Fetching {len(missing)} bills referenced in votes but not in bulk set...")
        extra_tasks = []
        for bill_num in missing:
            m = re.match(r"^([A-Z]+)(\d+)$", bill_num)
            if m:
                btype = m.group(1).lower()
                bnum = m.group(2)
                extra_tasks.append(fetch_bill(congress, btype, bnum))
        extra_results = await asyncio.gather(*extra_tasks, return_exceptions=True)
        added = 0
        for result in extra_results:
            if isinstance(result, dict):
                bills.append(result)
                added += 1
        print(f"  -> added {added} bills")

    return {"members": members, "bills": bills, "votes_by_member": votes_by_member}


async def run_fec(resolver: EntityResolver, cycle: int = CURRENT_FEC_CYCLE, num_committees: int = 100) -> dict:
    print(f"[pipeline] Fetching FEC Super PACs (cycle {cycle})...")
    committees = await fetch_committees(committee_type="O", cycle=cycle, limit=num_committees)
    # Also pull hybrid PACs (type H) and traditional PACs (type N)
    hybrid = await fetch_committees(committee_type="H", cycle=cycle, limit=50)
    traditional = await fetch_committees(committee_type="N", cycle=cycle, limit=50)
    committees = _dedupe(committees + hybrid + traditional, key="fec_id")
    print(f"  -> {len(committees)} committees (Super PAC + Hybrid + Traditional)")

    for c in committees:
        resolver.add(c)

    # Donations received (Schedule A — itemized individual contributions)
    all_donations: list[dict] = []
    print(f"[pipeline] Fetching itemized donations for top {min(25, len(committees))} committees...")
    for c in committees[:25]:
        fec_id = c.get("fec_id", "")
        if not fec_id:
            continue
        try:
            donations = await fetch_itemized_donations(fec_id, cycle=cycle, limit=100)
            all_donations.extend(donations)
        except Exception as exc:
            print(f"  x donations for {c['name']}: {exc}")
    print(f"  -> {len(all_donations)} itemized donation records")

    # Disbursements to candidates (Schedule B — money out)
    all_transfers: list[dict] = []
    print(f"[pipeline] Fetching PAC->candidate disbursements for top {min(50, len(committees))} committees...")
    for c in committees[:50]:
        fec_id = c.get("fec_id", "")
        if not fec_id:
            continue
        try:
            transfers = await fetch_committee_to_candidate_transfers(fec_id, cycle=cycle, limit=100)
            all_transfers.extend(transfers)
        except Exception as exc:
            print(f"  x transfers for {c['name']}: {exc}")
    print(f"  -> {len(all_transfers)} PAC->candidate disbursement records")

    return {"committees": committees, "donations": all_donations, "transfers": all_transfers}


async def run_lda(resolver: EntityResolver) -> dict:
    print("[pipeline] Fetching LDA registrations...")
    registrations = await fetch_registrations(limit=250)
    print(f"  -> {len(registrations)} registrations")

    print("[pipeline] Fetching LDA filings (2025)...")
    filings_2025 = await fetch_filings(filing_year=2025, limit=250)
    print(f"  -> {len(filings_2025)} filings (2025)")

    print("[pipeline] Fetching LDA filings (2024)...")
    filings_2024 = await fetch_filings(filing_year=2024, limit=250)
    print(f"  -> {len(filings_2024)} filings (2024)")

    filings = _dedupe(filings_2025 + filings_2024, key="lda_filing_id")
    print(f"  -> {len(filings)} total unique filings")

    for r in registrations:
        resolver.add({"id": r["id"], "name": r["registrant_name"], "source": "lda"})

    return {"registrations": registrations, "filings": filings}


def _dedupe(records: list[dict], key: str) -> list[dict]:
    seen: set = set()
    out: list[dict] = []
    for r in records:
        k = r.get(key)
        if k and k not in seen:
            seen.add(k)
            out.append(r)
        elif not k:
            out.append(r)
    return out


async def run_fara(limit: int = 500) -> dict:
    print("[pipeline] Fetching FARA active registrants…")
    registrants = await fetch_active_registrants(limit=limit)
    print(f"  -> {len(registrants)} registrants")

    print("[pipeline] Fetching FARA foreign principals…")
    principals = await fetch_foreign_principals(limit=limit * 2)
    print(f"  -> {len(principals)} foreign principals")

    return {"registrants": registrants, "foreign_principals": principals}


async def run_irs990(lda_results: dict, fec_results: dict, limit_per_name: int = 2) -> list[dict]:
    org_names = list({
        str(filing.get("client_name") or "").strip()
        for filing in lda_results.get("filings", [])
        if filing.get("client_name")
    } | {
        str(c.get("name") or "").strip()
        for c in fec_results.get("committees", [])
        if c.get("name")
    })
    org_names = [n for n in org_names if len(n) >= 4]
    print(f"[pipeline] Querying IRS 990 (ProPublica) for {len(org_names)} org names…")
    records = await fetch_990_data(org_names, limit_per_name=limit_per_name)
    print(f"  -> {len(records)} nonprofit records")
    return records


async def run_usaspending(lda_results: dict, limit_per_org: int = 10) -> list[dict]:
    org_names = list({
        str(filing.get("client_name") or "").strip()
        for filing in lda_results.get("filings", [])
        if filing.get("client_name")
    })
    org_names = [n for n in org_names if len(n) >= 4]
    print(f"[pipeline] Querying USASpending for {len(org_names)} org names…")
    records = await fetch_contracts(org_names, limit_per_org=limit_per_org)
    print(f"  -> {len(records)} contract/grant records")
    return records


def save_cache(name: str, data: dict) -> Path:
    path = CACHE_DIR / f"{name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, default=str)
    print(f"[pipeline] Cached -> {path}")
    return path


async def main():
    parser = argparse.ArgumentParser(description="LobbyTrace data ingestion pipeline")
    parser.add_argument("--congress-only", action="store_true")
    parser.add_argument("--fec-only", action="store_true")
    parser.add_argument("--lda-only", action="store_true")
    parser.add_argument("--fara-only", action="store_true")
    parser.add_argument("--irs990-only", action="store_true")
    parser.add_argument("--usaspending-only", action="store_true")
    parser.add_argument("--no-enrichment", action="store_true", help="Skip FARA, IRS 990, USASpending")
    parser.add_argument("--congress", type=int, default=CURRENT_CONGRESS, help="Congress session number")
    parser.add_argument("--fec-cycle", type=int, default=CURRENT_FEC_CYCLE, help="FEC election cycle year")
    parser.add_argument("--fec-committees", type=int, default=100, help="Number of PAC committees to pull")
    parser.add_argument("--votes-per-member", type=int, default=50, help="Recent votes to fetch per member")
    parser.add_argument("--fara-limit", type=int, default=500, help="Max FARA registrants to fetch")
    parser.add_argument("--usaspending-limit", type=int, default=10, help="USASpending contracts per org name")
    args = parser.parse_args()

    core_only_flags = [args.congress_only, args.fec_only, args.lda_only]
    enrichment_only_flags = [args.fara_only, args.irs990_only, args.usaspending_only]
    run_all_core = not any(core_only_flags + enrichment_only_flags)

    resolver = EntityResolver(similarity_threshold=0.85)
    results: dict = {}

    if run_all_core or args.congress_only:
        results["congress"] = await run_congress(
            resolver, congress=args.congress, votes_per_member=args.votes_per_member
        )

    if run_all_core or args.fec_only:
        results["fec"] = await run_fec(
            resolver, cycle=args.fec_cycle, num_committees=args.fec_committees
        )

    if run_all_core or args.lda_only:
        results["lda"] = await run_lda(resolver)

    if results:
        canonical = resolver.get_entities()
        print(f"\n[pipeline] Resolved {len(canonical)} canonical entities across all sources.")
        results["resolved_entities"] = canonical
        results["_meta"] = {
            "run_at": datetime.now(timezone.utc).isoformat(),
            "congress": args.congress,
            "fec_cycle": args.fec_cycle,
        }
        save_cache("pipeline_run", results)

    # ── Enrichment sources (can run standalone or after core) ─────────────────
    lda_results = results.get("lda", {})
    fec_results = results.get("fec", {})

    # If enrichment-only flags set but no core data in memory, try loading from cache
    if any(enrichment_only_flags) and not lda_results:
        import glob
        cache_files = sorted(glob.glob(str(CACHE_DIR / "pipeline_run_*.json")))
        if cache_files:
            with open(cache_files[-1], encoding="utf-8") as f:
                cached = json.load(f)
            lda_results = cached.get("lda", {})
            fec_results = cached.get("fec", {})
            print(f"[pipeline] Loaded lda/fec from cache: {Path(cache_files[-1]).name}")

    run_enrichment = not args.no_enrichment

    if run_enrichment and (run_all_core or args.fara_only):
        fara = await run_fara(limit=args.fara_limit)
        fara_path = CACHE_DIR / "fara_latest.json"
        fara_path.write_text(json.dumps(fara, indent=2, default=str), encoding="utf-8")
        print(f"[pipeline] Cached FARA -> {fara_path}")

    if run_enrichment and lda_results and (run_all_core or args.irs990_only):
        irs990 = await run_irs990(lda_results, fec_results)
        irs990_path = CACHE_DIR / "irs990_latest.json"
        irs990_path.write_text(json.dumps(irs990, indent=2, default=str), encoding="utf-8")
        print(f"[pipeline] Cached IRS 990 -> {irs990_path}")

    if run_enrichment and lda_results and (run_all_core or args.usaspending_only):
        usaspending = await run_usaspending(lda_results, limit_per_org=args.usaspending_limit)
        usaspending_path = CACHE_DIR / "usaspending_latest.json"
        usaspending_path.write_text(json.dumps(usaspending, indent=2, default=str), encoding="utf-8")
        print(f"[pipeline] Cached USASpending -> {usaspending_path}")

    print("[pipeline] Done.")


if __name__ == "__main__":
    asyncio.run(main())
