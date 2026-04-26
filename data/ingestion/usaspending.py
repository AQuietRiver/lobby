"""
USASpending.gov federal contract and grant ingestion.
Closes the lobbying ROI loop: org pays lobbyist → lobbies for bill → wins contract.

API: https://api.usaspending.gov/api/v2/
No API key required.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import httpx

_BASE = "https://api.usaspending.gov/api/v2"

# Contract award type codes: A=BPA call, B=purchase order, C=delivery order, D=definitive contract
_CONTRACT_TYPES = ["A", "B", "C", "D"]
_GRANT_TYPES = ["02", "03", "04", "05"]

_FIELDS = [
    "Award ID",
    "Recipient Name",
    "Award Amount",
    "Awarding Agency",
    "Awarding Sub Agency",
    "Award Type",
    "Start Date",
    "End Date",
    "Description",
    "NAICS Code",
    "NAICS Description",
    "generated_unique_award_id",
]


async def _search_awards(
    recipient_name: str,
    client: httpx.AsyncClient,
    award_types: list[str],
    limit: int,
) -> list[dict]:
    payload = {
        "filters": {
            "recipient_search_text": [recipient_name],
            "award_type_codes": award_types,
        },
        "fields": _FIELDS,
        "limit": limit,
        "page": 1,
        "sort": "Award Amount",
        "order": "desc",
    }
    try:
        resp = await client.post(f"{_BASE}/search/spending_by_award/", json=payload)
        if resp.status_code != 200:
            return []
        return resp.json().get("results", [])
    except Exception:
        return []


def _normalize_award(raw: dict, query_name: str, award_category: str) -> dict | None:
    award_id = (
        raw.get("generated_unique_award_id")
        or raw.get("Award ID")
        or ""
    ).strip()
    if not award_id:
        return None
    amount = float(raw.get("Award Amount") or 0)
    if amount <= 0:
        return None
    return {
        "id": f"contract_{award_id.replace(':', '_').replace('/', '_')}",
        "award_id": award_id,
        "recipient_name": str(raw.get("Recipient Name") or query_name).strip(),
        "recipient_query_name": query_name,
        "amount": amount,
        "agency": str(raw.get("Awarding Agency") or "").strip(),
        "sub_agency": str(raw.get("Awarding Sub Agency") or "").strip(),
        "award_type": str(raw.get("Award Type") or award_category).strip(),
        "award_category": award_category,
        "start_date": raw.get("Start Date"),
        "end_date": raw.get("End Date"),
        "description": str(raw.get("Description") or "")[:400].strip(),
        "naics_code": str(raw.get("NAICS Code") or "").strip(),
        "naics_description": str(raw.get("NAICS Description") or "").strip(),
        "source": "usaspending",
    }


async def fetch_contracts(
    org_names: list[str],
    limit_per_org: int = 10,
    include_grants: bool = True,
) -> list[dict]:
    """
    Search USASpending.gov for federal contracts (and optionally grants) awarded
    to each named organization. Returns de-duplicated award records.

    org_names: list of organization names (from LDA clients / FEC connected orgs)
    """
    results: list[dict] = []
    seen_ids: set[str] = set()

    async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
        for name in org_names:
            if not name or len(name) < 4:
                continue

            # Contracts
            raw_contracts = await _search_awards(name, client, _CONTRACT_TYPES, limit_per_org)
            for raw in raw_contracts:
                rec = _normalize_award(raw, name, "contract")
                if rec and rec["id"] not in seen_ids:
                    seen_ids.add(rec["id"])
                    results.append(rec)

            # Grants
            if include_grants:
                raw_grants = await _search_awards(name, client, _GRANT_TYPES, limit_per_org)
                for raw in raw_grants:
                    rec = _normalize_award(raw, name, "grant")
                    if rec and rec["id"] not in seen_ids:
                        seen_ids.add(rec["id"])
                        results.append(rec)

            await asyncio.sleep(0.15)  # USASpending has rate limits

    return results


# ── Standalone runner ──────────────────────────────────────────────────────────
if __name__ == "__main__":
    import argparse
    import glob
    from datetime import datetime

    _PROJECT_ROOT = Path(__file__).resolve().parents[2]
    CACHE_DIR = _PROJECT_ROOT / "data" / "cache"
    CACHE_DIR.mkdir(exist_ok=True)

    parser = argparse.ArgumentParser(description="Fetch USASpending contract data for known orgs")
    parser.add_argument("--names", nargs="+", help="Org names to search")
    parser.add_argument("--limit", type=int, default=10, help="Contracts per org name")
    parser.add_argument("--no-grants", action="store_true")
    args = parser.parse_args()

    async def _main():
        org_names: list[str] = args.names or []

        if not org_names:
            cache_files = sorted(glob.glob(str(CACHE_DIR / "pipeline_run_*.json")))
            if cache_files:
                with open(cache_files[-1], encoding="utf-8") as f:
                    pipeline = json.load(f)
                lda = pipeline.get("lda", {})
                org_names = list({
                    str(filing.get("client_name") or "").strip()
                    for filing in lda.get("filings", [])
                    if filing.get("client_name")
                })
                print(f"[usaspending] Extracted {len(org_names)} org names from pipeline cache")
            else:
                print("[usaspending] No pipeline cache found; pass --names or run pipeline.py first")
                return

        print(f"[usaspending] Searching {len(org_names)} org names (limit={args.limit} each)…")
        records = await fetch_contracts(
            org_names,
            limit_per_org=args.limit,
            include_grants=not args.no_grants,
        )
        print(f"  -> {len(records)} award records found")

        path = CACHE_DIR / "usaspending_latest.json"
        path.write_text(json.dumps(records, indent=2, default=str), encoding="utf-8")
        print(f"[usaspending] Saved -> {path}")

    asyncio.run(_main())
