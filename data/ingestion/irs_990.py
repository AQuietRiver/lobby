"""
IRS Form 990 ingestion via ProPublica Nonprofit Explorer API.
Targets 501(c)(4) social welfare orgs and 501(c)(6) trade associations —
the primary dark-money vehicles not visible in FEC data.

API: https://projects.propublica.org/nonprofits/api/v2/
No API key required.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import httpx

_BASE = "https://projects.propublica.org/nonprofits/api/v2"

# 501(c)(4) = "4", 501(c)(6) = "6" — these are dark-money vehicles
_DARK_MONEY_SUBSECTIONS = {"4", "6"}


async def _search(name: str, client: httpx.AsyncClient) -> list[dict]:
    try:
        resp = await client.get(f"{_BASE}/search.json", params={"q": name})
        if resp.status_code != 200:
            return []
        return resp.json().get("organizations", [])
    except Exception:
        return []


async def fetch_990_data(org_names: list[str], limit_per_name: int = 2) -> list[dict]:
    """
    Search ProPublica Nonprofit Explorer for each org name and return
    enriched 990 records. Prioritizes 501(c)(4) and 501(c)(6) orgs.

    org_names: list of organization names to search (from LDA/FEC clients)
    """
    results: list[dict] = []
    seen_eins: set[str] = set()

    async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
        for name in org_names:
            if not name or len(name) < 4:
                continue
            hits = await _search(name, client)
            added = 0
            for org in hits:
                if added >= limit_per_name:
                    break
                ein = str(org.get("ein") or "").strip()
                if not ein or ein in seen_eins:
                    continue
                seen_eins.add(ein)

                subsection = str(org.get("subsection_code") or "").strip()
                ntee_code = str(org.get("ntee_code") or "").strip()
                is_dark_money = subsection in _DARK_MONEY_SUBSECTIONS

                # Score disclosure opacity: 501(c)(4/6) never disclose donors
                disclosure_score = 0.15 if is_dark_money else 0.45

                results.append({
                    "id": f"nonprofit_{ein}",
                    "ein": ein,
                    "name": str(org.get("name") or name).strip(),
                    "city": str(org.get("city") or "").strip(),
                    "state": str(org.get("state") or "").strip(),
                    "ntee_code": ntee_code,
                    "subsection_code": subsection,
                    "total_revenue": org.get("income_amount") or org.get("revenue_amount"),
                    "total_assets": org.get("asset_amount"),
                    "is_dark_money": is_dark_money,
                    "disclosure_score": disclosure_score,
                    "source_name_query": name,
                    "source": "irs_990_propublica",
                })
                added += 1

            # Polite rate-limiting — ProPublica is free, don't hammer it
            await asyncio.sleep(0.08)

    return results


# ── Standalone runner ──────────────────────────────────────────────────────────
if __name__ == "__main__":
    import argparse
    from datetime import datetime

    _PROJECT_ROOT = Path(__file__).resolve().parents[2]
    CACHE_DIR = _PROJECT_ROOT / "data" / "cache"
    CACHE_DIR.mkdir(exist_ok=True)

    parser = argparse.ArgumentParser(description="Query IRS 990 data for known org names")
    parser.add_argument("--names", nargs="+", help="Org names to search (space-separated)")
    parser.add_argument("--from-cache", action="store_true", help="Extract names from latest pipeline cache")
    args = parser.parse_args()

    async def _main():
        import glob

        org_names: list[str] = args.names or []

        if args.from_cache or not org_names:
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
                print(f"[irs_990] Extracted {len(org_names)} org names from pipeline cache")
            else:
                print("[irs_990] No pipeline cache found; pass --names or run pipeline.py first")
                return

        print(f"[irs_990] Searching ProPublica for {len(org_names)} org names…")
        records = await fetch_990_data(org_names)
        print(f"  -> {len(records)} nonprofit records found")

        path = CACHE_DIR / "irs990_latest.json"
        path.write_text(json.dumps(records, indent=2, default=str), encoding="utf-8")
        print(f"[irs_990] Saved -> {path}")

    asyncio.run(_main())
