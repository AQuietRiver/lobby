"""
FARA (Foreign Agents Registration Act) ingestion.
Pulls lobbyists registered as foreign agents and the foreign principals
(governments, entities) they represent. Invisible in Senate LDA data.

API: https://efile.fara.gov/api/v1/
Bulk CSV: https://efile.fara.gov/bulk/
No API key required.
"""
from __future__ import annotations

import asyncio
import csv
import io
import json
import sys
from pathlib import Path

import httpx

_API_BASE = "https://efile.fara.gov/api/v1"
_BULK_BASE = "https://efile.fara.gov/bulk"

# Bulk CSV filenames as published by DOJ FARA
_REGISTRANT_CSV = "FARA_All_RegistrantsList.csv"
_PRINCIPAL_CSV = "FARA_All_ForeignPrincipals.csv"


async def _get_json(client: httpx.AsyncClient, url: str, params: dict | None = None) -> dict:
    resp = await client.get(url, params=params)
    resp.raise_for_status()
    return resp.json()


async def fetch_active_registrants(limit: int = 500) -> list[dict]:
    """
    Return active FARA registrants (US lobbyists/firms working for foreign principals).
    Tries the bulk CSV first; falls back to the JSON API.
    """
    registrants: list[dict] = []

    async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
        # ── Bulk CSV path ────────────────────────────────────────────────────
        try:
            resp = await client.get(f"{_BULK_BASE}/{_REGISTRANT_CSV}")
            if resp.status_code == 200 and resp.text.strip():
                reader = csv.DictReader(io.StringIO(resp.text))
                for row in reader:
                    reg_num = (
                        row.get("Registration Number")
                        or row.get("RegistrationNumber")
                        or row.get("REGISTRATION_NUMBER")
                        or ""
                    ).strip()
                    name = (
                        row.get("Name")
                        or row.get("RegistrantName")
                        or row.get("REGISTRANT_NAME")
                        or ""
                    ).strip()
                    if not reg_num or not name:
                        continue
                    registrants.append({
                        "id": f"fara_reg_{reg_num}",
                        "registration_number": reg_num,
                        "registrant_name": name,
                        "address": (row.get("Address") or row.get("ADDRESS") or "").strip(),
                        "registration_date": (
                            row.get("RegistrationDate")
                            or row.get("Date")
                            or row.get("REGISTRATION_DATE")
                            or ""
                        ).strip(),
                        "source": "fara_bulk",
                    })
                    if len(registrants) >= limit:
                        break
                if registrants:
                    return registrants
        except Exception as exc:
            print(f"[fara] Bulk CSV registrants failed ({exc}), trying JSON API…")

        # ── JSON API fallback ────────────────────────────────────────────────
        try:
            page = 1
            while len(registrants) < limit:
                data = await _get_json(
                    client,
                    f"{_API_BASE}/Registrants/json",
                    params={"page": page, "numrecords": min(100, limit - len(registrants))},
                )
                # Response shape varies; try common wrappers
                items = (
                    data.get("REGISTRANTLIST", {}).get("REGISTRANT")
                    or data.get("RegistrantList", {}).get("Registrant")
                    or (data if isinstance(data, list) else [])
                )
                if not items:
                    break
                for item in items:
                    reg_num = str(
                        item.get("RegistrationNumber")
                        or item.get("REGISTRATION_NUMBER")
                        or item.get("registrationNumber")
                        or ""
                    ).strip()
                    name = str(
                        item.get("Name")
                        or item.get("REGISTRANT_NAME")
                        or item.get("registrantName")
                        or ""
                    ).strip()
                    if not reg_num or not name:
                        continue
                    registrants.append({
                        "id": f"fara_reg_{reg_num}",
                        "registration_number": reg_num,
                        "registrant_name": name,
                        "address": str(item.get("Address") or item.get("ADDRESS") or "").strip(),
                        "registration_date": str(
                            item.get("RegistrationDate") or item.get("REGISTRATION_DATE") or ""
                        ).strip(),
                        "source": "fara_api",
                    })
                page += 1
                if len(items) < 100:
                    break
        except Exception as exc:
            print(f"[fara] JSON API registrants failed: {exc}")

    return registrants


async def fetch_foreign_principals(limit: int = 1000) -> list[dict]:
    """
    Return foreign principals — the foreign governments/entities behind each registrant.
    """
    principals: list[dict] = []

    async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
        # ── Bulk CSV path ────────────────────────────────────────────────────
        try:
            resp = await client.get(f"{_BULK_BASE}/{_PRINCIPAL_CSV}")
            if resp.status_code == 200 and resp.text.strip():
                reader = csv.DictReader(io.StringIO(resp.text))
                for row in reader:
                    reg_num = (
                        row.get("Registration Number")
                        or row.get("RegistrationNumber")
                        or ""
                    ).strip()
                    name = (
                        row.get("Foreign Principal")
                        or row.get("ForeignPrincipalName")
                        or row.get("FOREIGN_PRINCIPAL_NAME")
                        or ""
                    ).strip()
                    if not name:
                        continue
                    country = (
                        row.get("Country/Location Represented")
                        or row.get("Country")
                        or row.get("COUNTRY_OF_OPERATIONS")
                        or ""
                    ).strip()
                    principal_id = f"fp_{reg_num}_{name[:40].lower().replace(' ', '_')}"
                    principals.append({
                        "id": principal_id,
                        "registration_number": reg_num,
                        "name": name,
                        "country": country,
                        "entity_type": (
                            row.get("Foreign Principal Type")
                            or row.get("FOREIGN_PRINCIPAL_TYPE")
                            or ""
                        ).strip(),
                        "registration_date": (
                            row.get("Date Entered")
                            or row.get("RegistrationDate")
                            or ""
                        ).strip(),
                        "source": "fara_bulk",
                    })
                    if len(principals) >= limit:
                        break
                if principals:
                    return principals
        except Exception as exc:
            print(f"[fara] Bulk CSV principals failed ({exc}), trying JSON API…")

        # ── JSON API fallback ────────────────────────────────────────────────
        try:
            page = 1
            while len(principals) < limit:
                data = await _get_json(
                    client,
                    f"{_API_BASE}/ForeignPrincipals/json",
                    params={"page": page, "numrecords": min(100, limit - len(principals))},
                )
                items = (
                    data.get("FOREIGNPRINCIPALLIST", {}).get("FOREIGNPRINCIPAL")
                    or data.get("ForeignPrincipalList", {}).get("ForeignPrincipal")
                    or (data if isinstance(data, list) else [])
                )
                if not items:
                    break
                for item in items:
                    reg_num = str(
                        item.get("RegistrationNumber")
                        or item.get("REGISTRATION_NUMBER")
                        or ""
                    ).strip()
                    name = str(
                        item.get("ForeignPrincipalName")
                        or item.get("FOREIGN_PRINCIPAL_NAME")
                        or item.get("Name")
                        or ""
                    ).strip()
                    if not name:
                        continue
                    country = str(
                        item.get("CountryOfOperations")
                        or item.get("COUNTRY_OF_OPERATIONS")
                        or item.get("Country")
                        or ""
                    ).strip()
                    principal_id = f"fp_{reg_num}_{name[:40].lower().replace(' ', '_')}"
                    principals.append({
                        "id": principal_id,
                        "registration_number": reg_num,
                        "name": name,
                        "country": country,
                        "entity_type": str(
                            item.get("ForeignPrincipalType")
                            or item.get("FOREIGN_PRINCIPAL_TYPE")
                            or ""
                        ).strip(),
                        "registration_date": str(
                            item.get("RegistrationDate") or item.get("REGISTRATION_DATE") or ""
                        ).strip(),
                        "source": "fara_api",
                    })
                page += 1
                if len(items) < 100:
                    break
        except Exception as exc:
            print(f"[fara] JSON API principals failed: {exc}")

    return principals


# ── Standalone runner ──────────────────────────────────────────────────────────
if __name__ == "__main__":
    import argparse
    from datetime import datetime

    _PROJECT_ROOT = Path(__file__).resolve().parents[2]
    CACHE_DIR = _PROJECT_ROOT / "data" / "cache"
    CACHE_DIR.mkdir(exist_ok=True)

    parser = argparse.ArgumentParser(description="Fetch FARA registrant and foreign principal data")
    parser.add_argument("--limit", type=int, default=500)
    args = parser.parse_args()

    async def _main():
        print("[fara] Fetching active registrants…")
        registrants = await fetch_active_registrants(limit=args.limit)
        print(f"  -> {len(registrants)} registrants")

        print("[fara] Fetching foreign principals…")
        principals = await fetch_foreign_principals(limit=args.limit * 2)
        print(f"  -> {len(principals)} foreign principals")

        out = {
            "registrants": registrants,
            "foreign_principals": principals,
            "_meta": {"run_at": datetime.utcnow().isoformat()},
        }
        path = CACHE_DIR / "fara_latest.json"
        path.write_text(json.dumps(out, indent=2, default=str), encoding="utf-8")
        print(f"[fara] Saved -> {path}")

    asyncio.run(_main())
