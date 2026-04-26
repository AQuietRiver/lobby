"""
Unified ingestion pipeline: pulls from all data sources, resolves entities,
and writes cache JSON for build_graph.py to consume.

Usage:
    cd data
    python pipeline.py [--congress-only] [--fec-only] [--lda-only]
    python pipeline.py --congress=119 --fec-cycle=2026 --fec-committees=200
    python pipeline.py --sec-edgar-only
    python pipeline.py --irs527-only
"""
import argparse
import asyncio
import json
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

from ingestion.congress_api import fetch_bill, fetch_bills_by_type, fetch_members
from ingestion.entity_resolution import EntityResolver
from ingestion.fara import fetch_active_registrants, fetch_foreign_principals
from ingestion.fec_api import fetch_committees, fetch_itemized_donations, fetch_committee_to_candidate_transfers
from ingestion.govtrack_votes import fetch_all_member_votes
from ingestion.irs_990 import fetch_990_data
from ingestion.irs_527 import fetch_527_data
from ingestion.lda_api import fetch_filings_multi_year, fetch_registrations
from ingestion.sec_edgar import fetch_sec_company_data
from ingestion.usaspending import fetch_contracts, extract_known_ueis

CACHE_DIR = Path(__file__).parent / "cache"
CACHE_DIR.mkdir(exist_ok=True)

CURRENT_CONGRESS = 119
CURRENT_FEC_CYCLE = 2026
DEFAULT_LDA_YEARS = [2022, 2023, 2024, 2025]


async def run_congress(resolver: EntityResolver, congress: int = CURRENT_CONGRESS, votes_per_member: int = 50) -> dict:
    print(f"[pipeline] Fetching Congress.gov members (current session)...")
    members = await fetch_members()
    print(f"  -> {len(members)} members")

    print(f"[pipeline] Fetching bills ({congress}th Congress) by type...")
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

    print(f"[pipeline] Fetching recent votes via GovTrack for {len(members)} members ({votes_per_member} each)...")
    votes_by_member = await fetch_all_member_votes(members, congress=congress, votes_per_member=votes_per_member)
    total_votes = sum(len(v) for v in votes_by_member.values())
    print(f"  -> {total_votes} vote records across {len(votes_by_member)} members")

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


async def run_fec(
    resolver: EntityResolver,
    cycle: int = CURRENT_FEC_CYCLE,
    num_committees: int = 200,
    committees_for_donations: int = 50,
    committees_for_transfers: int = 100,
    min_donation_amount: float = 200.0,
    donation_pages: int = 3,
) -> dict:
    print(f"[pipeline] Fetching FEC Super PACs (cycle {cycle})...")
    # max_pages=2 to get more committees than before
    committees = await fetch_committees(committee_type="O", cycle=cycle, limit=100, max_pages=2)
    hybrid = await fetch_committees(committee_type="H", cycle=cycle, limit=100, max_pages=2)
    traditional = await fetch_committees(committee_type="N", cycle=cycle, limit=100, max_pages=2)
    party = await fetch_committees(committee_type="X", cycle=cycle, limit=100, max_pages=1)
    committees = _dedupe(committees + hybrid + traditional + party, key="fec_id")
    committees = committees[:num_committees]
    print(f"  -> {len(committees)} committees (Super PAC + Hybrid + Traditional + Party)")

    for c in committees:
        resolver.add(c)

    all_donations: list[dict] = []
    n_for_donations = min(committees_for_donations, len(committees))
    print(f"[pipeline] Fetching itemized donations for top {n_for_donations} committees (min ${min_donation_amount:.0f})...")
    for c in committees[:n_for_donations]:
        fec_id = c.get("fec_id", "")
        if not fec_id:
            continue
        try:
            donations = await fetch_itemized_donations(
                fec_id,
                cycle=cycle,
                min_amount=min_donation_amount,
                limit=100,
                max_pages=donation_pages,
            )
            all_donations.extend(donations)
        except Exception as exc:
            print(f"  x donations for {c['name']}: {exc}")
    print(f"  -> {len(all_donations)} itemized donation records")

    all_transfers: list[dict] = []
    n_for_transfers = min(committees_for_transfers, len(committees))
    print(f"[pipeline] Fetching PAC->candidate disbursements for top {n_for_transfers} committees...")
    for c in committees[:n_for_transfers]:
        fec_id = c.get("fec_id", "")
        if not fec_id:
            continue
        try:
            transfers = await fetch_committee_to_candidate_transfers(
                fec_id,
                cycle=cycle,
                limit=100,
                max_pages=3,
            )
            all_transfers.extend(transfers)
        except Exception as exc:
            print(f"  x transfers for {c['name']}: {exc}")
    print(f"  -> {len(all_transfers)} PAC->candidate disbursement records")

    return {"committees": committees, "donations": all_donations, "transfers": all_transfers}


async def run_lda(
    resolver: EntityResolver,
    years: list[int] | None = None,
    registrations_limit: int = 1000,
    filings_per_year: int = 2000,
) -> dict:
    if years is None:
        years = DEFAULT_LDA_YEARS

    print("[pipeline] Fetching LDA registrations...")
    registrations = await fetch_registrations(limit=250, max_pages=5, max_records=registrations_limit)
    print(f"  -> {len(registrations)} registrations")

    print(f"[pipeline] Fetching LDA filings for years {years}...")
    filings = await fetch_filings_multi_year(
        years=years,
        limit=250,
        max_pages_per_year=10,
        max_records_per_year=filings_per_year,
    )
    print(f"  -> {len(filings)} total unique filings across {len(years)} years")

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


async def run_irs990(
    lda_results: dict,
    fec_results: dict,
    limit_per_name: int = 5,
    min_match_score: float = 0.60,
) -> list[dict]:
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
    records = await fetch_990_data(
        org_names,
        limit_per_name=limit_per_name,
        min_match_score=min_match_score,
    )
    print(f"  -> {len(records)} nonprofit records")
    return records


async def run_usaspending(
    lda_results: dict,
    limit_per_org: int = 20,
    max_pages: int = 3,
    include_grants: bool = True,
    include_idvs: bool = True,
    start_date: str | None = None,
    end_date: str | None = None,
) -> list[dict]:
    org_names = list({
        str(filing.get("client_name") or "").strip()
        for filing in lda_results.get("filings", [])
        if filing.get("client_name")
    })
    org_names = [n for n in org_names if len(n) >= 4]

    # Load UEIs from prior cache run to improve identifier-based matching
    known_ueis: dict[str, str] = {}
    prior_cache = CACHE_DIR / "usaspending_latest.json"
    if prior_cache.exists():
        try:
            prior_records = json.loads(prior_cache.read_text(encoding="utf-8"))
            known_ueis = extract_known_ueis(prior_records if isinstance(prior_records, list) else [])
            if known_ueis:
                print(f"[pipeline] Using {len(known_ueis)} known UEIs from prior USASpending cache")
        except Exception:
            pass

    print(f"[pipeline] Querying USASpending for {len(org_names)} org names…")
    records = await fetch_contracts(
        org_names,
        limit_per_org=limit_per_org,
        max_pages=max_pages,
        include_grants=include_grants,
        include_idvs=include_idvs,
        start_date=start_date,
        end_date=end_date,
        known_ueis=known_ueis,
    )
    print(f"  -> {len(records)} contract/grant records")
    return records


async def run_sec_edgar(
    lda_results: dict,
    fec_results: dict,
    fetch_financials: bool = True,
    match_threshold: float = 0.82,
) -> list[dict]:
    """Fetch SEC EDGAR company data for orgs from LDA/FEC."""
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
    print(f"[pipeline] Querying SEC EDGAR for {len(org_names)} org names…")
    records = await fetch_sec_company_data(
        org_names,
        fetch_financials=fetch_financials,
        match_threshold=match_threshold,
    )
    print(f"  -> {len(records)} SEC company records")
    return records


async def run_irs527(
    lda_results: dict,
    fec_results: dict,
    years: list[int] | None = None,
    min_contribution_amount: float = 200.0,
) -> dict:
    """Fetch IRS 527 political org data (8871/8872)."""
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
    print(f"[pipeline] Fetching IRS 527 data (8871/8872)…")
    data = await fetch_527_data(
        years=years,
        org_names=org_names or None,
        min_contribution_amount=min_contribution_amount,
    )
    print(f"  -> {len(data['orgs'])} orgs, {len(data['contributions'])} contributions, "
          f"{len(data['expenditures'])} expenditures")
    return data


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
    parser.add_argument("--sec-edgar-only", action="store_true")
    parser.add_argument("--irs527-only", action="store_true")
    parser.add_argument("--no-enrichment", action="store_true", help="Skip FARA, IRS 990, USASpending, SEC, 527")
    parser.add_argument("--no-sec-edgar", action="store_true", help="Skip SEC EDGAR ingestion")
    parser.add_argument("--no-irs527", action="store_true", help="Skip IRS 527 ingestion")
    parser.add_argument("--no-sec-financials", action="store_true", help="Skip slow XBRL financial data in SEC pass")
    parser.add_argument("--congress", type=int, default=CURRENT_CONGRESS, help="Congress session number")
    parser.add_argument("--fec-cycle", type=int, default=CURRENT_FEC_CYCLE, help="FEC election cycle year")
    parser.add_argument("--fec-committees", type=int, default=200, help="Number of PAC committees to pull")
    parser.add_argument("--fec-committees-donations", type=int, default=50, help="Committees to pull itemized donations for")
    parser.add_argument("--fec-committees-transfers", type=int, default=100, help="Committees to pull transfers for")
    parser.add_argument("--fec-min-donation", type=float, default=200.0, help="Minimum itemized donation amount to include")
    parser.add_argument("--fec-donation-pages", type=int, default=3, help="Pagination depth for itemized donations")
    parser.add_argument("--votes-per-member", type=int, default=50, help="Recent votes to fetch per member")
    parser.add_argument("--fara-limit", type=int, default=500, help="Max FARA registrants to fetch")
    parser.add_argument("--lda-years", nargs="+", type=int, default=DEFAULT_LDA_YEARS, help="LDA filing years to fetch")
    parser.add_argument("--lda-filings-per-year", type=int, default=2000, help="Max LDA filings per year")
    parser.add_argument("--usaspending-limit", type=int, default=20, help="USASpending awards per org/category/page")
    parser.add_argument("--usaspending-pages", type=int, default=3, help="USASpending pages per org/category")
    parser.add_argument("--usaspending-no-grants", action="store_true", help="Skip grant awards")
    parser.add_argument("--usaspending-no-idvs", action="store_true", help="Skip IDV awards")
    parser.add_argument("--usaspending-start-date", help="Filter awards from YYYY-MM-DD")
    parser.add_argument("--usaspending-end-date", help="Filter awards through YYYY-MM-DD")
    parser.add_argument("--irs527-years", nargs="+", type=int, help="IRS 527 years to fetch (default: last 3 years)")
    parser.add_argument("--irs527-min-amount", type=float, default=200.0, help="Min 527 contribution to include")
    parser.add_argument("--sec-threshold", type=float, default=0.82, help="SEC name match threshold (0-1)")
    args = parser.parse_args()

    core_only_flags = [args.congress_only, args.fec_only, args.lda_only]
    enrichment_only_flags = [
        args.fara_only, args.irs990_only, args.usaspending_only,
        args.sec_edgar_only, args.irs527_only,
    ]
    run_all_core = not any(core_only_flags + enrichment_only_flags)

    resolver = EntityResolver(similarity_threshold=0.85)
    results: dict = {}

    if run_all_core or args.congress_only:
        results["congress"] = await run_congress(
            resolver, congress=args.congress, votes_per_member=args.votes_per_member
        )

    if run_all_core or args.fec_only:
        results["fec"] = await run_fec(
            resolver,
            cycle=args.fec_cycle,
            num_committees=args.fec_committees,
            committees_for_donations=args.fec_committees_donations,
            committees_for_transfers=args.fec_committees_transfers,
            min_donation_amount=args.fec_min_donation,
            donation_pages=args.fec_donation_pages,
        )

    if run_all_core or args.lda_only:
        results["lda"] = await run_lda(
            resolver,
            years=args.lda_years,
            filings_per_year=args.lda_filings_per_year,
        )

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
        usaspending = await run_usaspending(
            lda_results,
            limit_per_org=args.usaspending_limit,
            max_pages=args.usaspending_pages,
            include_grants=not args.usaspending_no_grants,
            include_idvs=not args.usaspending_no_idvs,
            start_date=args.usaspending_start_date,
            end_date=args.usaspending_end_date,
        )
        usaspending_path = CACHE_DIR / "usaspending_latest.json"
        usaspending_path.write_text(json.dumps(usaspending, indent=2, default=str), encoding="utf-8")
        print(f"[pipeline] Cached USASpending -> {usaspending_path}")

    if run_enrichment and not args.no_sec_edgar and lda_results and (run_all_core or args.sec_edgar_only):
        sec_edgar = await run_sec_edgar(
            lda_results,
            fec_results,
            fetch_financials=not args.no_sec_financials,
            match_threshold=args.sec_threshold,
        )
        sec_path = CACHE_DIR / "sec_edgar_latest.json"
        sec_path.write_text(json.dumps(sec_edgar, indent=2, default=str), encoding="utf-8")
        print(f"[pipeline] Cached SEC EDGAR -> {sec_path}")

    if run_enrichment and not args.no_irs527 and lda_results and (run_all_core or args.irs527_only):
        irs527 = await run_irs527(
            lda_results,
            fec_results,
            years=args.irs527_years,
            min_contribution_amount=args.irs527_min_amount,
        )
        irs527_path = CACHE_DIR / "irs527_latest.json"
        irs527_path.write_text(json.dumps(irs527, indent=2, default=str), encoding="utf-8")
        print(f"[pipeline] Cached IRS 527 -> {irs527_path}")

    print("[pipeline] Done.")


if __name__ == "__main__":
    asyncio.run(main())
