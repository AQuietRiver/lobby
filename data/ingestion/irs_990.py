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
import re
from difflib import SequenceMatcher
from pathlib import Path

import httpx

_BASE = "https://projects.propublica.org/nonprofits/api/v2"

# 501(c)(4) = social welfare (dark money), 501(c)(6) = trade assoc, 501(c)(3) = public charity
_DARK_MONEY_SUBSECTIONS = {"4", "6"}
_NOTABLE_SUBSECTIONS = {"3", "4", "5", "6", "7", "8", "19"}


def _norm(name: str) -> str:
    text = re.sub(r"[^a-z0-9 ]", " ", str(name or "").lower())
    stops = {"inc", "corp", "co", "company", "the", "of", "and", "llc", "ltd",
             "association", "assoc", "foundation", "institute", "fund", "org"}
    return " ".join(t for t in text.split() if t and t not in stops)


def _name_match_score(query: str, result_name: str) -> float:
    """Score name similarity for 990 search results."""
    q_n = _norm(query)
    r_n = _norm(result_name)
    if not q_n or not r_n:
        return 0.0
    if q_n == r_n:
        return 1.0
    q_tok = set(q_n.split())
    r_tok = set(r_n.split())
    # Exact containment
    if q_tok and q_tok.issubset(r_tok):
        return 0.95
    if r_tok and r_tok.issubset(q_tok):
        return 0.92
    jaccard = len(q_tok & r_tok) / len(q_tok | r_tok) if (q_tok | r_tok) else 0.0
    seq = SequenceMatcher(None, q_n, r_n).ratio()
    return round(seq * 0.45 + jaccard * 0.55, 3)


async def _search(name: str, client: httpx.AsyncClient) -> list[dict]:
    try:
        resp = await client.get(f"{_BASE}/search.json", params={"q": name})
        if resp.status_code != 200:
            return []
        return resp.json().get("organizations", [])
    except Exception:
        return []


async def _fetch_org_detail(ein: str, client: httpx.AsyncClient) -> dict | None:
    """Fetch full org record including recent filing details."""
    try:
        resp = await client.get(f"{_BASE}/organizations/{ein}.json")
        if resp.status_code == 200:
            return resp.json().get("organization")
    except Exception:
        pass
    return None


async def fetch_990_data(
    org_names: list[str],
    limit_per_name: int = 5,
    min_match_score: float = 0.60,
    fetch_details: bool = False,
) -> list[dict]:
    """
    Search ProPublica Nonprofit Explorer for each org name and return
    enriched 990 records. Prioritizes 501(c)(4) and 501(c)(6) orgs.

    org_names: list of organization names to search (from LDA/FEC clients)
    limit_per_name: max results per query (was 2, now 5 for broader coverage)
    min_match_score: minimum name similarity to accept a result (0–1)
    fetch_details: if True, fetch the detail page for each matched org (slower)
    """
    results: list[dict] = []
    seen_eins: set[str] = set()

    async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
        for name in org_names:
            if not name or len(name) < 4:
                continue
            hits = await _search(name, client)

            # Score and filter all hits by name similarity before applying limit
            scored_hits: list[tuple[float, dict]] = []
            for org in hits:
                ein = str(org.get("ein") or "").strip()
                if not ein:
                    continue
                result_name = str(org.get("name") or "").strip()
                score = _name_match_score(name, result_name)
                if score >= min_match_score:
                    scored_hits.append((score, org))

            # Sort by: 501(c)(4/6) first, then by match score
            def rank_key(item: tuple[float, dict]) -> tuple[int, float]:
                subsect = str(item[1].get("subsection_code") or "").strip()
                is_dark = subsect in _DARK_MONEY_SUBSECTIONS
                return (0 if is_dark else 1, -item[0])

            scored_hits.sort(key=rank_key)

            added = 0
            for score, org in scored_hits:
                if added >= limit_per_name:
                    break
                ein = str(org.get("ein") or "").strip()
                if ein in seen_eins:
                    continue
                seen_eins.add(ein)

                subsection = str(org.get("subsection_code") or "").strip()
                ntee_code = str(org.get("ntee_code") or "").strip()
                is_dark_money = subsection in _DARK_MONEY_SUBSECTIONS

                disclosure_score = 0.15 if is_dark_money else 0.45
                if subsection == "3":
                    disclosure_score = 0.70  # public charities must disclose most data

                # Determine match method label for provenance tracking
                match_method = "exact" if score >= 0.98 else ("high_confidence" if score >= 0.85 else "fuzzy")

                detail = None
                if fetch_details and score >= 0.80:
                    detail = await _fetch_org_detail(ein, client)
                    await asyncio.sleep(0.1)

                record: dict = {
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
                    "match_score": score,
                    "match_method": match_method,
                    "source": "irs_990_propublica",
                }

                if detail:
                    # Enrich with filing-level data if we fetched it
                    record["website"] = detail.get("website", "")
                    record["address"] = detail.get("address", "")
                    record["ruling_date"] = detail.get("ruling_date", "")
                    record["classification_codes"] = detail.get("classification_codes", [])

                results.append(record)
                added += 1

            # Polite rate-limiting — ProPublica is free, don't hammer it
            await asyncio.sleep(0.1)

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
    parser.add_argument("--limit", type=int, default=5, help="Max results per org name")
    parser.add_argument("--min-score", type=float, default=0.60, help="Minimum name match score (0-1)")
    parser.add_argument("--fetch-details", action="store_true", help="Fetch full org detail pages")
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

        print(f"[irs_990] Searching ProPublica for {len(org_names)} org names (limit={args.limit})…")
        records = await fetch_990_data(
            org_names,
            limit_per_name=args.limit,
            min_match_score=args.min_score,
            fetch_details=args.fetch_details,
        )
        print(f"  -> {len(records)} nonprofit records found")

        path = CACHE_DIR / "irs990_latest.json"
        path.write_text(json.dumps(records, indent=2, default=str), encoding="utf-8")
        print(f"[irs_990] Saved -> {path}")

    asyncio.run(_main())
