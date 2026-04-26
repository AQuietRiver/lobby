"""
FARA (Foreign Agents Registration Act) ingestion.
Pulls foreign-agent registrants and the foreign principals they represent.

Bulk ZIP files and API endpoints are published by DOJ FARA and do not require
an API key.
"""
from __future__ import annotations

import asyncio
import csv
import io
import json
import sys
import zipfile
from pathlib import Path

import httpx

_API_BASE = "https://efile.fara.gov/api/v1"
_BULK_BASE = "https://efile.fara.gov/bulk/zip"

_REGISTRANT_ZIP = "FARA_All_Registrants.csv.zip"
_PRINCIPAL_ZIP = "FARA_All_ForeignPrincipals.csv.zip"


async def _get_json(client: httpx.AsyncClient, url: str, params: dict | None = None) -> dict:
    resp = await client.get(url, params=params)
    resp.raise_for_status()
    return resp.json()


def _first_value(row: dict, *keys: str) -> str:
    lowered = {str(key).lower().replace(" ", "_"): value for key, value in row.items()}
    for key in keys:
        value = row.get(key)
        if value:
            return str(value).strip()
        value = lowered.get(key.lower().replace(" ", "_"))
        if value:
            return str(value).strip()
    return ""


def _read_zip_csv(content: bytes) -> list[dict]:
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        csv_names = [name for name in archive.namelist() if name.lower().endswith(".csv")]
        if not csv_names:
            return []
        with archive.open(csv_names[0]) as csv_file:
            text = io.TextIOWrapper(csv_file, encoding="iso-8859-1", newline="")
            return list(csv.DictReader(text))


async def fetch_active_registrants(limit: int = 500) -> list[dict]:
    """
    Return active FARA registrants. Bulk data includes active and terminated
    records, so terminated rows are filtered out when a termination date exists.
    """
    registrants: list[dict] = []

    async with httpx.AsyncClient(timeout=60, follow_redirects=True) as client:
        try:
            resp = await client.get(f"{_BULK_BASE}/{_REGISTRANT_ZIP}")
            if resp.status_code == 200 and resp.content:
                for row in _read_zip_csv(resp.content):
                    reg_num = _first_value(row, "Registration_Number", "Registration Number", "RegistrationNumber")
                    name = _first_value(row, "Name", "RegistrantName", "REGISTRANT_NAME")
                    if not reg_num or not name:
                        continue
                    if _first_value(row, "Termination_Date", "Termination Date"):
                        continue
                    registrants.append({
                        "id": f"fara_reg_{reg_num}",
                        "registration_number": reg_num,
                        "registrant_name": name,
                        "address": " ".join(part for part in [
                            _first_value(row, "Address", "Address_1"),
                            _first_value(row, "Address_2"),
                            _first_value(row, "City"),
                            _first_value(row, "State"),
                            _first_value(row, "Zip"),
                        ] if part),
                        "registration_date": _first_value(row, "Registration_Date", "RegistrationDate", "Date"),
                        "source": "fara_bulk",
                    })
                    if len(registrants) >= limit:
                        break
                if registrants:
                    return registrants
        except Exception as exc:
            print(f"[fara] Bulk ZIP registrants failed ({exc}), trying JSON API...")

        try:
            data = await _get_json(client, f"{_API_BASE}/Registrants/json/Active")
            items = (
                data.get("REGISTRANTLIST", {}).get("REGISTRANT")
                or data.get("RegistrantList", {}).get("Registrant")
                or (data if isinstance(data, list) else [])
            )
            for item in items:
                if len(registrants) >= limit:
                    break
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
        except Exception as exc:
            print(f"[fara] JSON API registrants failed: {exc}")

    return registrants


async def fetch_foreign_principals(limit: int = 1000) -> list[dict]:
    """
    Return active foreign principals from DOJ FARA bulk data.
    """
    principals: list[dict] = []

    async with httpx.AsyncClient(timeout=60, follow_redirects=True) as client:
        try:
            resp = await client.get(f"{_BULK_BASE}/{_PRINCIPAL_ZIP}")
            if resp.status_code == 200 and resp.content:
                for row in _read_zip_csv(resp.content):
                    reg_num = _first_value(row, "Registration_Number", "Registration Number", "RegistrationNumber")
                    name = _first_value(row, "Foreign_Principal_Name", "Foreign Principal", "ForeignPrincipalName", "Name")
                    if not reg_num or not name:
                        continue
                    if _first_value(row, "Termination_Date", "Termination Date"):
                        continue
                    country = _first_value(
                        row,
                        "Country/Location Represented",
                        "Country",
                        "Country_Name",
                        "COUNTRY_OF_OPERATIONS",
                    )
                    principal_id = f"fp_{reg_num}_{name[:40].lower().replace(' ', '_')}"
                    principals.append({
                        "id": principal_id,
                        "registration_number": reg_num,
                        "name": name,
                        "country": country,
                        "entity_type": _first_value(row, "Foreign_Principal_Type", "Foreign Principal Type"),
                        "registration_date": _first_value(row, "Registration_Date", "Date Entered", "RegistrationDate"),
                        "source": "fara_bulk",
                    })
                    if len(principals) >= limit:
                        break
                if principals:
                    return principals
        except Exception as exc:
            print(f"[fara] Bulk ZIP principals failed: {exc}")

    return principals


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
        print("[fara] Fetching active registrants...")
        registrants = await fetch_active_registrants(limit=args.limit)
        print(f"  -> {len(registrants)} registrants")

        print("[fara] Fetching foreign principals...")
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
