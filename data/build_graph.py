"""
Build `backend/graph_data.json` from the latest ingestion cache artifacts.
This keeps the current app runtime working while the broader DB-backed graph
pipeline is still being phased in.
"""
from __future__ import annotations

import asyncio
import glob
import json
import os
import re
import sys
import uuid
from collections import defaultdict
from difflib import SequenceMatcher
from pathlib import Path

import httpx
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = PROJECT_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

load_dotenv(BACKEND_ROOT / ".env")

CACHE_DIR = PROJECT_ROOT / "data" / "cache"
OPENSECRETS_DIR = PROJECT_ROOT / "opensecrets"
OUT_PATH = BACKEND_ROOT / "graph_data.json"
FEC_API_KEY = os.getenv("FEC_API_KEY", "")


def latest_json(pattern: str | list[str]) -> dict | list | None:
    patterns = [pattern] if isinstance(pattern, str) else pattern
    matches: list[str] = []
    for item in patterns:
        matches.extend(glob.glob(str(CACHE_DIR / item)))
    matches = sorted(set(matches))
    if not matches:
        return None
    with open(matches[-1], encoding="utf-8") as file_obj:
        return json.load(file_obj)


def edge_id() -> str:
    return str(uuid.uuid4())[:8]


def slugify(value: str | None) -> str:
    text = re.sub(r"[^a-z0-9]+", "_", (value or "").strip().lower())
    return text.strip("_") or "unknown"


def normalize_entity_name(value: str | None) -> str:
    text = str(value or "").upper().strip()
    if not text:
        return ""
    text = re.sub(r"\([^)]*\)", " ", text)
    text = text.replace("&", " AND ")
    text = re.sub(r"[^A-Z0-9]+", " ", text)
    suffixes = {
        "INC", "INCORPORATED", "CORP", "CORPORATION", "CO", "COMPANY", "LLC", "L", "LC",
        "LP", "LLP", "LTD", "PLC", "PAC", "THE", "COMMITTEE", "FUND", "FOR", "AND",
    }
    parts = [part for part in text.split() if part and part not in suffixes]
    return " ".join(parts)


def entity_match_score(left: str | None, right: str | None) -> float:
    left_norm = normalize_entity_name(left)
    right_norm = normalize_entity_name(right)
    if not left_norm or not right_norm:
        return 0.0
    if left_norm == right_norm:
        return 1.0
    if left_norm in right_norm or right_norm in left_norm:
        return 0.92
    return round(SequenceMatcher(None, left_norm, right_norm).ratio(), 3)


def normalize_person_name(value: str | None) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    text = re.sub(r"\([^)]*\)", "", text).strip()
    if "," in text:
        last, first = [part.strip() for part in text.split(",", 1)]
        text = f"{first} {last}".strip()
    text = re.sub(r'[^A-Za-z0-9 ]+', ' ', text)
    suffixes = {"JR", "SR", "II", "III", "IV", "V"}
    parts = [part.upper() for part in text.split() if part]
    if parts and parts[-1] in suffixes:
        parts = parts[:-1]
    return " ".join(parts)


def donor_identity_key(
    donor_name: str | None,
    donor_employer: str | None = None,
    donor_occupation: str | None = None,
    city: str | None = None,
    state: str | None = None,
    zip_code: str | None = None,
) -> str:
    tokens = [
        normalize_person_name(donor_name) or normalize_entity_name(donor_name),
        normalize_entity_name(donor_employer),
        normalize_entity_name(donor_occupation),
        normalize_entity_name(city),
        normalize_entity_name(state),
        re.sub(r"[^0-9]", "", str(zip_code or ""))[:5],
    ]
    return slugify("__".join(token for token in tokens if token))


def normalize_bill_number(value: str | None) -> str:
    return str(value or "").replace(".", "").replace(" ", "").upper()


def build_bill_url(value: str | None, congress_session: str | int | None) -> str | None:
    normalized = normalize_bill_number(value)
    congress = str(congress_session or "").strip()
    if not normalized or not congress:
        return None

    prefixes = [
        ("HCONRES", "house-concurrent-resolution"),
        ("SCONRES", "senate-concurrent-resolution"),
        ("HJRES", "house-joint-resolution"),
        ("SJRES", "senate-joint-resolution"),
        ("HRES", "house-resolution"),
        ("SRES", "senate-resolution"),
        ("HR", "house-bill"),
        ("S", "senate-bill"),
    ]
    for prefix, slug in prefixes:
        if normalized.startswith(prefix):
            number = normalized[len(prefix):]
            if number.isdigit():
                return f"https://www.congress.gov/bill/{congress}th-congress/{slug}/{int(number)}"
    return None


def safe_amount(value) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def build_rep_node(record: dict) -> dict:
    label = record.get("name") or record.get("full_name") or record.get("label")
    disclosures = record.get("financial_disclosures", [])
    return {
        "id": record["id"],
        "type": "representative",
        "label": label,
        "name": label,
        "party": record.get("party"),
        "state": record.get("state"),
        "chamber": "Senate" if str(record.get("chamber", "")).lower().startswith("sen") else "House",
        "district": record.get("district"),
        "bioguide_id": record.get("bioguide_id"),
        "website": record.get("website"),
        "phone": record.get("phone"),
        "twitter": record.get("twitter"),
        "facebook": record.get("facebook"),
        "youtube": record.get("youtube"),
        "committee_memberships": record.get("committee_memberships", []),
        "has_financial_disclosures": bool(disclosures),
        "financial_disclosures": disclosures,
    }


def build_bill_node(bill: dict) -> dict:
    number = bill.get("number", bill["id"])
    return {
        "id": bill["id"],
        "type": "bill",
        "label": number,
        "name": number,
        "title": bill.get("title", ""),
        "status": bill.get("status", ""),
        "policy_area": bill.get("policy_area", ""),
        "congress_session": bill.get("congress_session", ""),
        "summary": bill.get("summary") or bill.get("latest_action") or "",
        "bill_url": bill.get("url") or build_bill_url(number, bill.get("congress_session")),
    }


def build_historical_bill_node(bill_number: str, congress_session: str | int) -> dict:
    label = bill_number.strip() or f"{congress_session} bill"
    return {
        "id": f"bill_hist_{slugify(f'{label}_{congress_session}')}",
        "type": "bill",
        "label": label,
        "name": label,
        "title": f"Historical bill from {congress_session}th Congress",
        "status": "historical",
        "policy_area": "OpenSecrets exact bill reference",
        "congress_session": str(congress_session or ""),
        "historical": True,
        "bill_url": build_bill_url(label, congress_session),
    }


def build_pac_node(committee: dict) -> dict:
    return {
        "id": committee["id"],
        "type": "pac",
        "label": committee["name"],
        "name": committee["name"],
        "fec_id": committee.get("fec_id"),
        "committee_type": committee.get("committee_type"),
        "party": committee.get("party"),
        "treasurer": committee.get("treasurer"),
        "is_llc": False,
        "disclosure_score": 0.8,
        "total_raised": safe_amount(committee.get("total_raised")),
        "total_spent": safe_amount(committee.get("total_spent")),
    }


def build_lobbyist_node(registration: dict) -> dict:
    name = registration.get("registrant_name") or registration.get("name")
    return {
        "id": registration["id"],
        "type": "lobbyist",
        "label": name,
        "name": name,
        "firm": name,
        "registration_id": registration.get("registrant_id"),
        "address": registration.get("address", ""),
        "active": True,
    }


def build_org_node(client_id: str, client_name: str) -> dict:
    is_llc = any(token in client_name.upper() for token in ("LLC", "L.L.C", "LP", "L.P"))
    return {
        "id": f"org_{str(client_id or client_name).replace(' ', '_')}",
        "type": "shell_corp" if is_llc else "organization",
        "label": client_name,
        "name": client_name,
        "industry": None,
        "is_llc": is_llc,
        "dark_money": is_llc,
        "disclosure_score": 0.3 if is_llc else 0.75,
    }


def build_donor_node(donor_id: str, donor_name: str, donor_employer: str | None = None, donor_occupation: str | None = None) -> dict:
    label = donor_name.strip() or donor_employer or donor_id
    donor_type = "organization" if donor_employer and donor_employer.strip().lower() == donor_name.strip().lower() else "donor"
    return {
        "id": donor_id,
        "type": donor_type,
        "label": label,
        "name": label,
        "employer": donor_employer or "",
        "occupation": donor_occupation or "",
        "is_llc": any(token in label.upper() for token in ("LLC", "L.L.C", "LP", "L.P")),
        "disclosure_score": 0.6,
    }


def build_stub_pac_node(fec_id: str, name: str) -> dict:
    return {
        "id": f"pac_{fec_id}",
        "type": "pac",
        "label": name or fec_id,
        "name": name or fec_id,
        "fec_id": fec_id,
        "committee_type": None,
        "party": None,
        "is_llc": False,
        "disclosure_score": 0.7,
    }


def _state_code(value: str | None) -> str:
    if not value:
        return ""
    normalized = str(value).strip().upper()
    if len(normalized) == 2:
        return normalized

    state_lookup = {
        "ALABAMA": "AL", "ALASKA": "AK", "ARIZONA": "AZ", "ARKANSAS": "AR",
        "CALIFORNIA": "CA", "COLORADO": "CO", "CONNECTICUT": "CT", "DELAWARE": "DE",
        "FLORIDA": "FL", "GEORGIA": "GA", "HAWAII": "HI", "IDAHO": "ID", "ILLINOIS": "IL",
        "INDIANA": "IN", "IOWA": "IA", "KANSAS": "KS", "KENTUCKY": "KY", "LOUISIANA": "LA",
        "MAINE": "ME", "MARYLAND": "MD", "MASSACHUSETTS": "MA", "MICHIGAN": "MI",
        "MINNESOTA": "MN", "MISSISSIPPI": "MS", "MISSOURI": "MO", "MONTANA": "MT",
        "NEBRASKA": "NE", "NEVADA": "NV", "NEW HAMPSHIRE": "NH", "NEW JERSEY": "NJ",
        "NEW MEXICO": "NM", "NEW YORK": "NY", "NORTH CAROLINA": "NC", "NORTH DAKOTA": "ND",
        "OHIO": "OH", "OKLAHOMA": "OK", "OREGON": "OR", "PENNSYLVANIA": "PA",
        "RHODE ISLAND": "RI", "SOUTH CAROLINA": "SC", "SOUTH DAKOTA": "SD", "TENNESSEE": "TN",
        "TEXAS": "TX", "UTAH": "UT", "VERMONT": "VT", "VIRGINIA": "VA", "WASHINGTON": "WA",
        "WEST VIRGINIA": "WV", "WISCONSIN": "WI", "WYOMING": "WY", "DISTRICT OF COLUMBIA": "DC",
    }
    return state_lookup.get(normalized, normalized[:2])


def build_disclosure_node(disclosure: dict) -> dict:
    label = f"{disclosure.get('filing_year')} Disclosure"
    return {
        "id": f"disclosure_{disclosure['filing_id']}",
        "type": "disclosure",
        "label": label,
        "name": label,
        "filing_id": disclosure.get("filing_id"),
        "filing_year": disclosure.get("filing_year"),
        "filing_type": disclosure.get("filing_type"),
        "pdf_url": disclosure.get("pdf_url"),
    }


def build_report_node(report: dict) -> dict:
    label = report.get("report_number") or report.get("package_id")
    return {
        "id": f"report_{report['package_id']}",
        "type": "report",
        "label": label,
        "name": label,
        "title": report.get("title"),
        "report_number": report.get("report_number"),
        "published_at": report.get("published_at"),
        "summary_text": report.get("summary_text"),
        "details_url": report.get("details_url"),
        "related_bill_number": report.get("related_bill_number"),
        "chamber": report.get("chamber"),
    }


def tokenize_text(*values: str | None) -> set[str]:
    text = " ".join(str(value or "") for value in values).lower()
    return {
        token for token in re.findall(r"[a-z]{4,}", text)
        if token not in {
            "bill", "act", "resolution", "house", "senate", "report",
            "fiscal", "congress", "federal", "government", "committee",
        }
    }


def parse_opensecrets_line(line: str) -> list[str]:
    fields: list[str] = []
    current: list[str] = []
    in_wrapped_field = False
    for char in line.rstrip("\r\n"):
        if char == "|":
            in_wrapped_field = not in_wrapped_field
            continue
        if char == "," and not in_wrapped_field:
            fields.append("".join(current).strip())
            current = []
            continue
        current.append(char)
    fields.append("".join(current).strip())
    return fields


def load_opensecrets_data(min_congress: int = 118) -> dict[str, dict]:
    if not OPENSECRETS_DIR.exists():
        return {}

    lobbying_dir = OPENSECRETS_DIR / "Lobbyist info"
    if not lobbying_dir.exists():
        lobbying_dir = OPENSECRETS_DIR

    bills_path = lobbying_dir / "lob_bills.txt"
    issue_path = lobbying_dir / "lob_issue.txt"
    lobbying_path = lobbying_dir / "lob_lobbying.txt"
    lobbyist_path = lobbying_dir / "lob_lobbyist.txt"
    if not all(path.exists() for path in (bills_path, issue_path, lobbying_path, lobbyist_path)):
        return {}

    issue_bills: dict[str, list[dict]] = {}
    with bills_path.open(encoding="latin-1", errors="ignore") as file_obj:
        for raw_line in file_obj:
            fields = parse_opensecrets_line(raw_line)
            if len(fields) < 4:
                continue
            issue_key = fields[1].strip()
            congress_session = fields[2].strip()
            bill_number = fields[3].strip()
            if not issue_key or not bill_number:
                continue
            try:
                congress_value = int(congress_session or 0)
            except ValueError:
                continue
            if congress_value < min_congress:
                continue
            bill_list = issue_bills.setdefault(issue_key, [])
            normalized_bill = normalize_bill_number(bill_number)
            if not any(item["normalized"] == normalized_bill for item in bill_list):
                bill_list.append({
                    "bill_number": bill_number,
                    "normalized": normalized_bill,
                    "congress_session": str(congress_value),
                })

    filings: dict[str, dict] = {}
    with issue_path.open(encoding="latin-1", errors="ignore") as file_obj:
        for raw_line in file_obj:
            fields = parse_opensecrets_line(raw_line)
            if len(fields) < 6:
                continue
            issue_key = fields[0].strip()
            filing_uuid = fields[1].strip().lower()
            if not filing_uuid or issue_key not in issue_bills:
                continue
            filing = filings.setdefault(filing_uuid, {
                "filing_uuid": filing_uuid,
                "issues": [],
                "bills": [],
                "individual_lobbyists": set(),
            })
            issue_label = fields[3].strip()
            issue_description = fields[4].strip()
            issue_code = fields[2].strip()
            if issue_label and not any(item["label"] == issue_label for item in filing["issues"]):
                filing["issues"].append({
                    "code": issue_code,
                    "label": issue_label,
                    "description": issue_description,
                })
            for bill in issue_bills[issue_key]:
                if not any(item["normalized"] == bill["normalized"] for item in filing["bills"]):
                    filing["bills"].append(bill.copy())

    if not filings:
        return {}

    with lobbying_path.open(encoding="latin-1", errors="ignore") as file_obj:
        for raw_line in file_obj:
            fields = parse_opensecrets_line(raw_line)
            if len(fields) < 17:
                continue
            filing_uuid = fields[0].strip().lower()
            filing = filings.get(filing_uuid)
            if not filing:
                continue
            filing.update({
                "registrant_name": fields[2].strip() or fields[1].strip(),
                "client_name": fields[5].strip() or fields[4].strip(),
                "parent_org": fields[6].strip(),
                "amount": safe_amount(fields[7]),
                "industry_code": fields[8].strip(),
                "source_code": fields[9].strip(),
                "year": fields[14].strip(),
                "report_code": fields[15].strip(),
                "report_label": fields[16].strip(),
            })

    with lobbyist_path.open(encoding="latin-1", errors="ignore") as file_obj:
        for raw_line in file_obj:
            fields = parse_opensecrets_line(raw_line)
            if len(fields) < 3:
                continue
            filing_uuid = fields[0].strip().lower()
            filing = filings.get(filing_uuid)
            if not filing:
                continue
            display_name = fields[2].strip() or fields[1].strip()
            if display_name:
                filing["individual_lobbyists"].add(display_name)

    return {
        filing_uuid: {
            **filing,
            "individual_lobbyists": sorted(filing["individual_lobbyists"]),
        }
        for filing_uuid, filing in filings.items()
        if filing.get("client_name") and filing.get("bills")
    }


def load_current_fec_reference_data() -> tuple[dict[str, dict], dict[str, dict], dict[str, str]]:
    fec_dir = OPENSECRETS_DIR / "FEC"
    candidate_path = fec_dir / "cn26" / "cn.txt"
    committee_path = fec_dir / "cm26" / "cm.txt"
    candidate_committee_path = fec_dir / "ccl26" / "ccl.txt"

    candidates: dict[str, dict] = {}
    committees: dict[str, dict] = {}
    committee_to_candidate: dict[str, str] = {}

    if candidate_path.exists():
        with candidate_path.open(encoding="latin-1", errors="ignore") as file_obj:
            for raw_line in file_obj:
                fields = raw_line.rstrip("\r\n").split("|")
                if len(fields) < 10:
                    continue
                candidate_id = fields[0].strip()
                if not candidate_id:
                    continue
                candidates[candidate_id] = {
                    "candidate_id": candidate_id,
                    "name": fields[1].strip(),
                    "party": fields[2].strip(),
                    "state": fields[4].strip(),
                    "chamber": fields[5].strip(),
                    "district": fields[6].strip(),
                    "committee_id": fields[9].strip(),
                }
                if fields[9].strip():
                    committee_to_candidate[fields[9].strip()] = candidate_id

    if committee_path.exists():
        with committee_path.open(encoding="latin-1", errors="ignore") as file_obj:
            for raw_line in file_obj:
                fields = raw_line.rstrip("\r\n").split("|")
                if len(fields) < 14:
                    continue
                committee_id = fields[0].strip()
                if not committee_id:
                    continue
                committees[committee_id] = {
                    "committee_id": committee_id,
                    "name": fields[1].strip(),
                    "treasurer": fields[2].strip(),
                    "city": fields[5].strip(),
                    "state": fields[6].strip(),
                    "committee_type": fields[9].strip(),
                    "party": fields[10].strip(),
                    "designation": fields[11].strip(),
                    "connected_org": fields[13].strip() if len(fields) > 13 else "",
                }

    if candidate_committee_path.exists():
        with candidate_committee_path.open(encoding="latin-1", errors="ignore") as file_obj:
            for raw_line in file_obj:
                fields = raw_line.rstrip("\r\n").split("|")
                if len(fields) < 4:
                    continue
                candidate_id = fields[0].strip()
                committee_id = fields[3].strip()
                if candidate_id and committee_id:
                    committee_to_candidate[committee_id] = candidate_id

    return candidates, committees, committee_to_candidate


def match_fec_candidates_to_representatives(
    representative_records: dict[str, dict],
    fec_candidates: dict[str, dict],
) -> dict[str, str]:
    rep_by_full: dict[tuple[str, str, str], str] = {}
    rep_by_last: dict[tuple[str, str, str, str], list[str]] = defaultdict(list)

    for rep_id, record in representative_records.items():
        state = _state_code(record.get("state"))
        chamber = "H" if str(record.get("chamber", "")).lower().startswith("h") else "S"
        district = str(record.get("district") or "").zfill(2)
        normalized = normalize_person_name(record.get("name"))
        last_name = normalized.split()[-1] if normalized else ""
        if normalized and state:
            rep_by_full[(normalized, state, chamber)] = rep_id
        if last_name and state:
            rep_by_last[(last_name, state, chamber, district)].append(rep_id)

    matched: dict[str, str] = {}
    for candidate_id, candidate in fec_candidates.items():
        state = _state_code(candidate.get("state"))
        chamber = candidate.get("chamber") or ""
        district = str(candidate.get("district") or "").zfill(2)
        normalized = normalize_person_name(candidate.get("name"))
        if normalized and (normalized, state, chamber) in rep_by_full:
            matched[candidate_id] = rep_by_full[(normalized, state, chamber)]
            continue
        last_name = normalized.split()[-1] if normalized else ""
        choices = rep_by_last.get((last_name, state, chamber, district), [])
        if len(choices) == 1:
            matched[candidate_id] = choices[0]

    return matched


def aggregate_current_fec_pac_disbursements(
    committee_to_candidate: dict[str, str],
    candidate_to_rep: dict[str, str],
) -> list[dict]:
    pas_path = OPENSECRETS_DIR / "FEC" / "pas226" / "itpas2.txt"
    if not pas_path.exists():
        return []

    aggregates: dict[tuple[str, str], dict] = {}
    with pas_path.open(encoding="latin-1", errors="ignore") as file_obj:
        for raw_line in file_obj:
            fields = raw_line.rstrip("\r\n").split("|")
            if len(fields) < 17:
                continue
            source_committee_id = fields[0].strip()
            recipient_committee_id = fields[15].strip()
            candidate_id = fields[16].strip() or committee_to_candidate.get(recipient_committee_id, "")
            representative_id = candidate_to_rep.get(candidate_id)
            if not source_committee_id or not representative_id:
                continue

            amount = safe_amount(fields[14])
            if amount == 0:
                continue

            key = (source_committee_id, representative_id)
            aggregate = aggregates.setdefault(key, {
                "source_committee_id": source_committee_id,
                "representative_id": representative_id,
                "amount": 0.0,
                "dates": set(),
                "purposes": set(),
                "record_ids": set(),
            })
            aggregate["amount"] += amount
            if fields[13].strip():
                aggregate["dates"].add(fields[13].strip())
            if len(fields) > 17 and fields[17].strip():
                aggregate["purposes"].add(fields[17].strip())
            if fields[4].strip():
                aggregate["record_ids"].add(fields[4].strip())

    return list(aggregates.values())


async def fetch_pac_to_candidate_donations(committees: list[dict], representative_records: dict[str, dict]) -> tuple[dict[str, dict], list[dict]]:
    candidate_nodes: dict[str, dict] = {}
    edges: list[dict] = []
    if not FEC_API_KEY:
        return candidate_nodes, edges

    rep_lookup = {
      ((record.get("name") or "").split()[-1].lower(), (record.get("state") or "").lower()): record["id"]
      for record in representative_records.values()
      if record.get("name") and record.get("state")
    }

    async with httpx.AsyncClient(timeout=30) as client:
        for committee in committees[:10]:
            fec_id = committee.get("fec_id")
            if not fec_id:
                continue
            params = {
                "api_key": FEC_API_KEY,
                "committee_id": fec_id,
                "per_page": 20,
                "disbursement_purpose_category": "CONTRIBUTIONS",
                "two_year_transaction_period": 2024,
            }
            try:
                response = await client.get("https://api.open.fec.gov/v1/schedules/schedule_b/", params=params)
                if response.status_code != 200:
                    continue
                for item in response.json().get("results", []):
                    amount = float(item.get("disbursement_amount", 0) or 0)
                    candidate_name = (item.get("candidate_name") or "").title()
                    if not candidate_name or amount <= 0:
                        continue
                    state = item.get("candidate_office_state", "")
                    rep_key = (candidate_name.split()[-1].lower(), state.lower())
                    representative_id = rep_lookup.get(rep_key)
                    if not representative_id:
                        representative_id = f"candidate_{item.get('candidate_id') or candidate_name.replace(' ', '_')}"
                        candidate_nodes[representative_id] = {
                            "id": representative_id,
                            "type": "representative",
                            "label": candidate_name,
                            "name": candidate_name,
                            "party": "",
                            "state": state,
                            "chamber": "Senate" if item.get("candidate_office") == "S" else "House",
                            "has_financial_disclosures": False,
                            "financial_disclosures": [],
                        }
                    edges.append({
                        "id": f"fec_transfer_{item.get('sub_id', edge_id())}",
                        "source": committee["id"],
                        "target": representative_id,
                        "type": "DONATED_TO",
                        "amount": amount,
                        "date": item.get("disbursement_date"),
                        "purpose": item.get("disbursement_description"),
                        "source_dataset": "fec_schedule_b_live",
                        "source_record_id": item.get("sub_id") or item.get("transaction_id"),
                        "traceable": True,
                    })
            except httpx.HTTPError as exc:
                print(f"[build_graph] Skipping live PAC->candidate fetch for {fec_id}: {exc}")
    return candidate_nodes, edges


def build_foreign_principal_node(fp: dict) -> dict:
    label = fp.get("name") or fp["id"]
    return {
        "id": fp["id"],
        "type": "foreign_principal",
        "label": label,
        "name": label,
        "country": fp.get("country", ""),
        "entity_type": fp.get("entity_type", ""),
        "registration_number": fp.get("registration_number", ""),
        "registration_date": fp.get("registration_date", ""),
        "disclosure_score": 0.1,
        "dark_money": True,
    }


def build_sec_company_node(record: dict) -> dict:
    """Build an organization/company node enriched with SEC EDGAR data."""
    cik = str(record.get("cik") or "").strip()
    legal_name = str(record.get("legal_name") or record.get("query_name") or "").strip()
    tickers = record.get("tickers") or []
    return {
        "id": f"sec_{cik}" if cik else f"org_{slugify(legal_name)}",
        "type": "organization",
        "label": legal_name,
        "name": legal_name,
        "cik": cik,
        "ticker": tickers[0] if tickers else "",
        "tickers": tickers,
        "exchanges": record.get("exchanges") or [],
        "sic_code": record.get("sic_code", ""),
        "sic_description": record.get("sic_description", ""),
        "entity_type": record.get("entity_type", ""),
        "category": record.get("category", ""),
        "ein": record.get("ein", ""),
        "fiscal_year_end": record.get("fiscal_year_end", ""),
        "state_of_incorporation": record.get("state_of_incorporation", ""),
        "business_city": record.get("business_city", ""),
        "business_state": record.get("business_state", ""),
        "total_assets": record.get("xbrl_assets"),
        "revenues": record.get("xbrl_revenues"),
        "net_income": record.get("xbrl_netincomeloss"),
        "recent_filings": record.get("recent_filings") or [],
        "sec_match_score": record.get("match_score"),
        "sec_match_method": record.get("match_method", ""),
        "source_dataset": "sec_edgar",
        "disclosure_score": 0.85,  # publicly traded companies have high disclosure
        "is_llc": False,
        "dark_money": False,
    }


def build_527_org_node(record: dict) -> dict:
    """Build an organization node for an IRS 527 political org."""
    ein = str(record.get("ein") or "").strip()
    name = str(record.get("name") or "").strip()
    return {
        "id": f"irs527_org_{ein}" if ein else f"org_{slugify(name)}",
        "type": "organization",
        "label": name,
        "name": name,
        "ein": ein,
        "state": record.get("state", ""),
        "city": record.get("city", ""),
        "is_527": True,
        "irs_type": "527",
        "purpose_code": record.get("purpose_code", ""),
        "filing_date": record.get("filing_date", ""),
        "source_year": record.get("source_year", ""),
        "source_dataset": "irs_8871",
        "dark_money": True,  # 527s do not fully disclose donors
        "disclosure_score": 0.25,
        "is_llc": False,
    }


def build_contract_node(contract: dict) -> dict:
    label = f"{contract.get('agency', 'Agency')} contract — {contract.get('recipient_name', '')}"
    return {
        "id": contract["id"],
        "type": "contract",
        "label": label[:120],
        "name": label[:120],
        "award_id": contract.get("award_id", ""),
        "generated_internal_id": contract.get("generated_internal_id", ""),
        "recipient_name": contract.get("recipient_name", ""),
        "recipient_query_name": contract.get("recipient_query_name", ""),
        "recipient_id": contract.get("recipient_id", ""),
        "recipient_uei": contract.get("recipient_uei", ""),
        "recipient_duns": contract.get("recipient_duns", ""),
        "amount": contract.get("amount", 0),
        "total_outlays": contract.get("total_outlays", 0),
        "agency": contract.get("agency", ""),
        "agency_code": contract.get("agency_code", ""),
        "sub_agency": contract.get("sub_agency", ""),
        "sub_agency_code": contract.get("sub_agency_code", ""),
        "funding_agency": contract.get("funding_agency", ""),
        "funding_agency_code": contract.get("funding_agency_code", ""),
        "funding_sub_agency": contract.get("funding_sub_agency", ""),
        "funding_sub_agency_code": contract.get("funding_sub_agency_code", ""),
        "award_type": contract.get("award_type", ""),
        "award_category": contract.get("award_category", "contract"),
        "start_date": contract.get("start_date"),
        "end_date": contract.get("end_date"),
        "obligation_date": contract.get("obligation_date"),
        "last_modified_date": contract.get("last_modified_date"),
        "description": contract.get("description", ""),
        "naics_code": contract.get("naics_code", ""),
        "naics_description": contract.get("naics_description", ""),
        "psc_code": contract.get("psc_code", ""),
        "psc_description": contract.get("psc_description", ""),
        "recipient_location": contract.get("recipient_location", ""),
        "place_of_performance": contract.get("place_of_performance", ""),
        "award_url": contract.get("award_url", ""),
        "source_dataset": "usaspending",
    }


async def build() -> None:
    pipeline_cache = latest_json(["pipeline_run_*.json", "pipeline_*.json"]) or {}
    unitedstates_cache = latest_json("unitedstates_legislators_latest.json") or {}
    disclosures_cache = latest_json("house_disclosures_latest.json") or []
    reports_cache = latest_json("govinfo_reports_latest.json") or []
    fara_cache = latest_json("fara_latest.json") or {}
    irs990_cache = latest_json("irs990_latest.json") or []
    usaspending_cache = latest_json("usaspending_latest.json") or []
    sec_edgar_cache = latest_json("sec_edgar_latest.json") or []
    irs527_cache = latest_json("irs527_latest.json") or {}
    opensecrets_filings = load_opensecrets_data()
    fec_candidates, fec_committees_current, committee_to_candidate = load_current_fec_reference_data()

    congress = pipeline_cache.get("congress", pipeline_cache)
    fec = pipeline_cache.get("fec", pipeline_cache)
    lda = pipeline_cache.get("lda", pipeline_cache)
    votes_by_member: dict[str, list[dict]] = congress.get("votes_by_member", {})

    nodes: dict[str, dict] = {}
    edges: list[dict] = []

    representative_records = {}
    for member in congress.get("members", []):
        representative_records[member["id"]] = {
            "id": member["id"],
            "name": member.get("name"),
            "party": member.get("party"),
            "state": member.get("state"),
            "chamber": member.get("chamber"),
            "bioguide_id": member.get("bioguide_id"),
            "financial_disclosures": [],
        }

    for entry in (unitedstates_cache.get("current") or []):
        bioguide_id = ((entry.get("id") or {}).get("bioguide") or "").strip()
        if not bioguide_id:
            continue
        latest_term = (entry.get("terms") or [{}])[-1]
        rep_id = f"rep_{bioguide_id.lower()}"
        representative_records[rep_id] = {
            "id": rep_id,
            "name": (entry.get("name") or {}).get("official_full") or representative_records.get(rep_id, {}).get("name"),
            "party": latest_term.get("party") or latest_term.get("caucus"),
            "state": latest_term.get("state"),
            "chamber": "senate" if latest_term.get("type") == "sen" else "house",
            "district": str(latest_term.get("district")) if latest_term.get("district") is not None else None,
            "bioguide_id": bioguide_id,
            "website": latest_term.get("url"),
            "phone": latest_term.get("phone"),
            "financial_disclosures": representative_records.get(rep_id, {}).get("financial_disclosures", []),
        }

    social_entries = unitedstates_cache.get("social") or []
    social_map = {}
    for entry in social_entries if isinstance(social_entries, list) else []:
        bioguide_id = (entry.get("id") or {}).get("bioguide")
        if bioguide_id:
            social_map[bioguide_id] = entry.get("social", {})

    membership_map = {}
    membership_raw = unitedstates_cache.get("memberships") or {}
    committees = unitedstates_cache.get("committees") or []
    committee_lookup = {}
    for committee in committees if isinstance(committees, list) else []:
        committee_id = committee.get("thomas_id") or committee.get("house_committee_id") or committee.get("senate_committee_id")
        if committee_id:
            committee_lookup[str(committee_id)] = committee.get("name", str(committee_id))
    for committee_id, members in membership_raw.items() if isinstance(membership_raw, dict) else []:
        for member in members or []:
            bioguide_id = member.get("bioguide")
            if not bioguide_id:
                continue
            membership_map.setdefault(bioguide_id, []).append(committee_lookup.get(str(committee_id), str(committee_id)))

    rep_by_bioguide = {record.get("bioguide_id"): record for record in representative_records.values()}
    rep_by_last_state: dict[tuple[str, str], dict] = {}
    for record in representative_records.values():
        last_name = str(record.get("name") or "").split(",")[0].strip().lower()
        state_code = _state_code(record.get("state"))
        if last_name and state_code:
            rep_by_last_state[(last_name, state_code)] = record
    for disclosure in disclosures_cache if isinstance(disclosures_cache, list) else []:
        bioguide_id = disclosure.get("bioguide_id")
        rep = rep_by_bioguide.get(bioguide_id)
        if not rep:
            last_name = str(disclosure.get("last_name") or "").strip().lower()
            state_code = _state_code(str(disclosure.get("state_district_code") or "")[:2])
            rep = rep_by_last_state.get((last_name, state_code))
        if not rep:
            continue
        disclosure["representative_id"] = rep["id"]
        disclosure["bioguide_id"] = rep.get("bioguide_id")
        rep.setdefault("financial_disclosures", []).append({
            "year": disclosure.get("filing_year"),
            "url": disclosure.get("pdf_url"),
            "filing_type": disclosure.get("filing_type"),
        })

    for record in representative_records.values():
        social = social_map.get(record.get("bioguide_id"), {})
        record["twitter"] = record.get("twitter") or social.get("twitter")
        record["facebook"] = social.get("facebook")
        record["youtube"] = social.get("youtube")
        record["committee_memberships"] = membership_map.get(record.get("bioguide_id"), [])
        nodes[record["id"]] = build_rep_node(record)

    candidate_to_rep = match_fec_candidates_to_representatives(representative_records, fec_candidates)

    for bill in congress.get("bills", []):
        nodes[bill["id"]] = build_bill_node(bill)

    for committee in fec.get("committees", []):
        nodes[committee["id"]] = build_pac_node(committee)

    committee_totals: dict[str, dict[str, float]] = {
        committee["id"]: {"raised": 0.0, "spent": 0.0}
        for committee in fec.get("committees", [])
        if committee.get("id")
    }

    donor_rep_aggregates: dict[tuple[str, str, str], dict] = {}

    for donation in fec.get("donations", []):
        committee_id = donation.get("recipient_committee_id")
        if not committee_id:
            continue

        pac_node_id = pac_id = next(
            (committee["id"] for committee in fec.get("committees", []) if committee.get("fec_id") == committee_id),
            None,
        )
        if not pac_node_id:
            pac_node_id = f"pac_{committee_id}"
            nodes.setdefault(pac_node_id, build_stub_pac_node(committee_id, donation.get("recipient_name", committee_id)))

        donor_name = (donation.get("donor_name") or "").strip()
        donor_employer = (donation.get("donor_employer") or "").strip()
        if not donor_name:
            continue

        donor_key = donor_identity_key(
            donor_name,
            donor_employer=donor_employer,
            donor_occupation=donation.get("donor_occupation"),
            city=donation.get("donor_city"),
            state=donation.get("donor_state"),
            zip_code=donation.get("donor_zip"),
        )
        donor_node_id = f"donor_{donor_key}"
        nodes.setdefault(
            donor_node_id,
            build_donor_node(
                donor_node_id,
                donor_name=donor_name,
                donor_employer=donor_employer,
                donor_occupation=donation.get("donor_occupation"),
            ),
        )

        amount = safe_amount(donation.get("amount"))
        edges.append({
            "id": donation.get("id") or f"donation_{edge_id()}",
            "source": donor_node_id,
            "target": pac_node_id,
            "type": "DONATED_TO",
            "amount": amount,
            "date": donation.get("date"),
            "cycle": str(pipeline_cache.get("_meta", {}).get("fec_cycle") or ""),
            "source_dataset": "fec_schedule_a",
            "source_record_id": donation.get("transaction_id"),
            "traceable": amount > 0,
            "donor_name": donor_name,
            "donor_employer": donor_employer,
            "donor_occupation": donation.get("donor_occupation"),
        })
        committee_totals.setdefault(pac_node_id, {"raised": 0.0, "spent": 0.0})
        committee_totals[pac_node_id]["raised"] += amount

        mapped_candidate_id = committee_to_candidate.get(committee_id)
        mapped_rep_id = candidate_to_rep.get(mapped_candidate_id)
        if mapped_rep_id:
            aggregate_key = (donor_node_id, mapped_rep_id, committee_id)
            aggregate = donor_rep_aggregates.setdefault(aggregate_key, {
                "source": donor_node_id,
                "target": mapped_rep_id,
                "committee_id": committee_id,
                "committee_node_id": pac_node_id,
                "committee_name": nodes.get(pac_node_id, {}).get("name"),
                "amount": 0.0,
                "dates": set(),
                "record_ids": set(),
            })
            aggregate["amount"] += amount
            if donation.get("date"):
                aggregate["dates"].add(str(donation.get("date")))
            if donation.get("transaction_id"):
                aggregate["record_ids"].add(str(donation.get("transaction_id")))

    candidate_nodes, donation_edges = await fetch_pac_to_candidate_donations(fec.get("committees", []), representative_records)
    nodes.update(candidate_nodes)
    edges.extend(donation_edges)

    lobbyist_id_by_registrant_id: dict[str, str] = {}
    lobbyist_id_by_name: dict[str, str] = {}
    filing_source_by_id: dict[str, str] = {}
    filing_org_by_id: dict[str, str] = {}
    self_represented_org_ids: set[str] = set()
    for registration in lda.get("registrations", []):
        if registration.get("id"):
            lobbyist_node = build_lobbyist_node(registration)
            nodes[registration["id"]] = lobbyist_node
            if registration.get("registrant_id"):
                lobbyist_id_by_registrant_id[str(registration["registrant_id"])] = lobbyist_node["id"]
            if registration.get("registrant_name"):
                lobbyist_id_by_name[str(registration["registrant_name"]).strip().lower()] = lobbyist_node["id"]

    for filing in lda.get("filings", []):
        client_name = (filing.get("client_name") or "").strip()
        if not client_name:
            continue
        org_node = build_org_node(filing.get("client_id"), client_name)
        nodes[org_node["id"]] = org_node
        registrant_name = str(filing.get("registrant_name") or "").strip()
        self_represented = registrant_name and registrant_name.lower() == client_name.lower()
        source_id = (
            lobbyist_id_by_registrant_id.get(str(filing.get("registrant_id") or ""))
            or lobbyist_id_by_name.get(registrant_name.lower())
        )
        if not source_id and registrant_name and not self_represented:
            source_id = f"lobbyist_{registrant_name.lower().replace(' ', '_')}"
            if source_id not in nodes:
                nodes[source_id] = {
                    "id": source_id,
                    "type": "lobbyist",
                    "label": registrant_name,
                    "name": registrant_name,
                    "firm": registrant_name,
                    "active": True,
                }
        filing_id = str(filing.get("lda_filing_id") or "")
        if self_represented:
            self_represented_org_ids.add(org_node["id"])
        if filing_id and source_id:
            filing_source_by_id[filing_id] = source_id
        if filing_id:
            filing_org_by_id[filing_id] = org_node["id"]
        if source_id:
            edges.append({
                "id": edge_id(),
                "source": source_id,
                "target": org_node["id"],
                "type": "LOBBIED_FOR",
                "issue_area": (filing.get("issue_areas") or [""])[0],
                "amount": safe_amount(filing.get("income_amount", 0) or filing.get("expenses_amount", 0) or 0),
                "filing_date": filing.get("filing_date") or filing.get("filing_period"),
                "source_dataset": "lda_filings",
                "source_record_id": filing.get("lda_filing_id"),
                "traceable": True,
            })
            edges.append({
                "id": f"paid_lobbyist_{filing.get('lda_filing_id') or edge_id()}",
                "source": org_node["id"],
                "target": source_id,
                "type": "PAID_TO_LOBBY",
                "issue_area": (filing.get("issue_areas") or [""])[0],
                "amount": safe_amount(filing.get("income_amount", 0) or filing.get("expenses_amount", 0) or 0),
                "filing_date": filing.get("filing_date") or filing.get("filing_period"),
                "source_dataset": "lda_filings",
                "source_record_id": filing.get("lda_filing_id"),
                "traceable": True,
            })

    # ── Lobbyist → Representative inference via committee/issue-area matching ──
    # The LDA API only records lobbyist→client_org. We infer lobbyist→rep edges
    # by matching each filing's issue areas to the committees that oversee those
    # issues. Representatives who sit on a matching committee are considered
    # targets of that lobbying effort.
    ISSUE_TO_COMMITTEE: dict[str, list[str]] = {
        "defense":                    ["armed services", "intelligence"],
        "aerospace":                  ["armed services", "science", "transportation"],
        "health issues":              ["health", "energy and commerce", "labor"],
        "financial institutions/investments/securities": ["financial services", "banking", "ways and means", "finance"],
        "taxation/internal revenue code": ["ways and means", "finance", "budget"],
        "energy/nuclear":             ["energy", "natural resources"],
        "environment/superfund":      ["environment", "natural resources"],
        "agriculture":                ["agriculture"],
        "foreign relations":          ["foreign affairs", "foreign relations"],
        "trade (domestic/foreign)":   ["ways and means", "finance"],
        "telecommunications":         ["energy and commerce", "commerce"],
        "transportation":             ["transportation", "infrastructure"],
        "education":                  ["education", "labor"],
        "science/technology":         ["science", "technology"],
        "budget/appropriations":      ["appropriations", "budget"],
        "intelligence":               ["intelligence"],
        "law enforcement/crime/criminal justice": ["judiciary"],
        "food industry (safety, labeling, etc.)": ["agriculture", "energy and commerce"],
        "fuel/gas/oil":               ["energy", "natural resources"],
        "natural resources":          ["natural resources", "environment"],
        "small business":             ["small business"],
        "government issues":          ["oversight", "government operations"],
        "copyright/patent/trademark": ["judiciary"],
        "computer industry":          ["science", "energy and commerce"],
        "manufacturing":              ["ways and means", "energy and commerce"],
        "aviation/airlines/airports": ["transportation"],
        "disaster planning/emergencies": ["homeland security", "transportation"],
        "economics/economic development": ["ways and means", "budget"],
    }

    # Build rep lookup: rep_id -> lowercased committee membership text
    rep_committee_text: dict[str, str] = {}
    for _nid, _node in nodes.items():
        if _node.get("type") != "representative":
            continue
        memberships = (
            _node.get("committee_memberships")
            or _node.get("data", {}).get("committee_memberships")
            or []
        )
        rep_committee_text[_nid] = " ".join(memberships).lower()

    seen_targets: set[str] = set()
    targets_edge_count = 0
    for filing in lda.get("filings", []):
        filing_id = str(filing.get("lda_filing_id") or "")
        _src = filing_source_by_id.get(filing_id)
        if _src not in nodes:
            continue
        issue_areas = [str(a).lower() for a in (filing.get("issue_areas") or []) if a]
        match_kws: set[str] = set()
        for ia in issue_areas:
            for kw in ISSUE_TO_COMMITTEE.get(ia, []):
                match_kws.add(kw)
        if not match_kws:
            continue
        for _rid, _ctext in rep_committee_text.items():
            if any(kw in _ctext for kw in match_kws):
                _ekey = f"{_src}||{_rid}"
                if _ekey in seen_targets:
                    continue
                seen_targets.add(_ekey)
                edges.append({
                    "id": f"targets_{edge_id()}",
                    "source": _src,
                    "target": _rid,
                    "type": "TARGETS",
                    "issue_area": issue_areas[0] if issue_areas else "",
                    "amount": safe_amount(filing.get("income_amount", 0) or filing.get("expenses_amount", 0) or 0),
                    "filing_date": filing.get("filing_date") or filing.get("filing_period"),
                    "source_dataset": "lda_filings_inferred",
                    "source_record_id": filing.get("lda_filing_id"),
                    "traceable": False,
                })
                targets_edge_count += 1

    print(f"[build_graph] Lobbyist->Rep TARGETS edges: {targets_edge_count}")
    # ─────────────────────────────────────────────────────────────────────────

    for disclosure in disclosures_cache if isinstance(disclosures_cache, list) else []:
        rep_id = disclosure.get("representative_id")
        if not rep_id or rep_id not in nodes or not disclosure.get("filing_id"):
            continue
        disclosure_node = build_disclosure_node(disclosure)
        nodes[disclosure_node["id"]] = disclosure_node
        edges.append({
            "id": f"has_disclosure_{rep_id}_{disclosure['filing_id']}",
            "source": rep_id,
            "target": disclosure_node["id"],
            "type": "HAS_DISCLOSURE",
            "date": str(disclosure.get("filing_year") or ""),
            "url": disclosure.get("pdf_url"),
        })

    lobbying_issues = {
        str(issue).lower()
        for filing in lda.get("filings", [])
        for issue in filing.get("issue_areas", []) or []
        if issue
    }
    for report in reports_cache if isinstance(reports_cache, list) else []:
        related_bill = (report.get("related_bill_number") or "").replace(".", "").replace(" ", "").upper()
        bill_id = next(
            (
                bill_id for bill_id, bill in nodes.items()
                if bill.get("type") == "bill" and str(bill.get("name", "")).replace(".", "").replace(" ", "").upper() == related_bill
            ),
            None,
        )
        if not bill_id:
            continue
        text = f"{report.get('title', '')} {report.get('summary_text', '')}".lower()
        linked_issue = next((issue for issue in lobbying_issues if issue in text), None)
        report_node = build_report_node(report)
        if linked_issue:
            report_node["issue_area"] = linked_issue
        nodes[report_node["id"]] = report_node
        bill_node = nodes.get(bill_id)
        if bill_node is not None:
            bill_node["report_title"] = report.get("title") or bill_node.get("report_title")
            bill_node["report_url"] = report.get("details_url") or bill_node.get("report_url")
            if report.get("summary_text"):
                bill_node["summary"] = report.get("summary_text")
            elif not bill_node.get("summary"):
                summary_bits = [
                    report.get("title"),
                    f"Status: {bill_node.get('status')}" if bill_node.get("status") else "",
                    f"Policy area: {bill_node.get('policy_area')}" if bill_node.get("policy_area") else "",
                ]
                bill_node["summary"] = ". ".join(bit for bit in summary_bits if bit)
        edges.append({
            "id": f"has_report_{bill_id}_{report['package_id']}",
            "source": bill_id,
            "target": report_node["id"],
            "type": "HAS_REPORT",
            "date": report.get("published_at"),
            "issue_area": linked_issue,
            "description": report.get("title"),
        })

    report_tokens_by_bill: dict[str, set[str]] = {}
    for report in reports_cache if isinstance(reports_cache, list) else []:
        related_bill = (report.get("related_bill_number") or "").replace(".", "").replace(" ", "").upper()
        if not related_bill:
            continue
        bill_id = next(
            (
                bid for bid, bill in nodes.items()
                if bill.get("type") == "bill" and str(bill.get("name", "")).replace(".", "").replace(" ", "").upper() == related_bill
            ),
            None,
        )
        if bill_id:
            report_tokens_by_bill.setdefault(bill_id, set()).update(
                tokenize_text(report.get("title"), report.get("summary_text"))
            )

    voted_bill_ids: set[str] = set()
    for member_votes in votes_by_member.values():
        for vote in member_votes:
            bill_num = str(vote.get("bill_number") or "").replace(".", "").replace(" ", "").upper()
            bill_id = next(
                (
                    bid for bid, bill in nodes.items()
                    if bill.get("type") == "bill" and str(bill.get("name", "")).replace(".", "").replace(" ", "").upper() == bill_num
                ),
                None,
            )
            if bill_id:
                voted_bill_ids.add(bill_id)

    recent_bill_records: list[dict] = []
    for node_id, node in nodes.items():
        if node.get("type") != "bill":
            continue
        if voted_bill_ids and node_id not in voted_bill_ids and node_id not in report_tokens_by_bill:
            continue
        bill_tokens = tokenize_text(
            node.get("name"),
            node.get("title"),
            node.get("policy_area"),
        ) | report_tokens_by_bill.get(node_id, set())
        if not bill_tokens:
            continue
        recent_bill_records.append({
            "id": node_id,
            "tokens": bill_tokens,
            "policy_area": str(node.get("policy_area") or "").lower(),
            "title": str(node.get("title") or node.get("name") or ""),
        })

    inferred_bill_edges: list[dict] = []
    seen_influence_edges: set[tuple[str, str, str]] = set()
    for filing in lda.get("filings", []):
        filing_id = str(filing.get("lda_filing_id") or "")
        lobbyist_id = filing_source_by_id.get(filing_id)
        org_id = filing_org_by_id.get(filing_id)
        if not org_id:
            continue

        issue_areas = [str(issue).strip().lower() for issue in filing.get("issue_areas", []) if issue]
        issue_tokens = tokenize_text(" ".join(issue_areas), filing.get("client_name"), filing.get("registrant_name"))
        if not issue_tokens:
            continue

        bill_matches: list[tuple[float, dict]] = []
        for bill in recent_bill_records:
            overlap = issue_tokens & bill["tokens"]
            if not overlap:
                issue_phrase_match = any(issue and issue in f"{bill['policy_area']} {bill['title'].lower()}" for issue in issue_areas)
                if not issue_phrase_match:
                    continue
            score = len(overlap) + (2 if any(issue and issue in f"{bill['policy_area']} {bill['title'].lower()}" for issue in issue_areas) else 0)
            if score <= 0:
                continue
            bill_matches.append((score, bill))

        bill_matches.sort(key=lambda item: (-item[0], item[1]["title"]))
        amount = safe_amount(filing.get("income_amount", 0) or filing.get("expenses_amount", 0) or 0)
        for score, bill in bill_matches[:3]:
            confidence = round(min(0.95, 0.35 + score * 0.12), 2)
            primary_issue = next((issue for issue in issue_areas if issue and issue in f"{bill['policy_area']} {bill['title'].lower()}"), issue_areas[0] if issue_areas else "")
            source_pairs = [(org_id, "BACKS_BILL")]
            if lobbyist_id:
                source_pairs.insert(0, (lobbyist_id, "INFLUENCES_BILL"))
            for source_id, edge_type in source_pairs:
                key = (source_id, bill["id"], edge_type)
                if key in seen_influence_edges:
                    continue
                seen_influence_edges.add(key)
                inferred_bill_edges.append({
                    "id": f"{edge_type.lower()}_{source_id}_{bill['id']}_{filing_id or edge_id()}",
                    "source": source_id,
                    "target": bill["id"],
                    "type": edge_type,
                    "amount": amount,
                    "filing_date": filing.get("filing_date") or filing.get("filing_period"),
                    "issue_area": primary_issue,
                    "confidence": confidence,
                    "source_dataset": "lda_bill_inference",
                    "source_record_id": filing_id,
                    "traceable": False,
                })
    edges.extend(inferred_bill_edges)
    print(f"[build_graph] Lobbying->Bill inferred edges: {len(inferred_bill_edges)}")

    if self_represented_org_ids:
        self_represented_lobbyist_ids = {
            node_id
            for node_id, node in nodes.items()
            if node.get("type") == "lobbyist"
            and any(
                org_id in nodes
                and str(nodes[org_id].get("name", "")).strip().lower() == str(node.get("name", "")).strip().lower()
                for org_id in self_represented_org_ids
            )
        }
        for node_id in self_represented_lobbyist_ids:
            nodes.pop(node_id, None)
        if self_represented_lobbyist_ids:
            edges = [
                edge for edge in edges
                if edge.get("source") not in self_represented_lobbyist_ids
                and edge.get("target") not in self_represented_lobbyist_ids
            ]

    pac_ids_by_fec_id = {
        node.get("fec_id"): node_id
        for node_id, node in nodes.items()
        if node.get("type") == "pac" and node.get("fec_id")
    }
    existing_affiliation_edges = {
        (edge.get("source"), edge.get("target"), edge.get("type"))
        for edge in edges
    }

    for committee_id, committee in fec_committees_current.items():
        pac_node_id = pac_ids_by_fec_id.get(committee_id)
        if not pac_node_id:
            pac_node_id = f"pac_{committee_id}"
            nodes.setdefault(pac_node_id, build_stub_pac_node(committee_id, committee.get("name") or committee_id))
            pac_ids_by_fec_id[committee_id] = pac_node_id

        pac_node = nodes[pac_node_id]
        pac_node["label"] = pac_node.get("label") or committee.get("name") or committee_id
        pac_node["name"] = pac_node.get("name") or committee.get("name") or committee_id
        pac_node["treasurer"] = pac_node.get("treasurer") or committee.get("treasurer")
        pac_node["party"] = pac_node.get("party") or committee.get("party")
        pac_node["committee_type"] = pac_node.get("committee_type") or committee.get("committee_type")
        pac_node["designation"] = pac_node.get("designation") or committee.get("designation")

        candidate_id = committee_to_candidate.get(committee_id)
        representative_id = candidate_to_rep.get(candidate_id)
        if representative_id:
            pac_node["candidate_rep_id"] = representative_id

        connected_org = str(committee.get("connected_org") or "").strip()
        if not connected_org:
            continue
        org_node = build_org_node(f"connected_{slugify(connected_org)}", connected_org)
        nodes.setdefault(org_node["id"], org_node)
        pac_node["connected_org_id"] = org_node["id"]
        pac_node["connected_org_name"] = connected_org
        edge_key = (org_node["id"], pac_node_id, "AFFILIATED_WITH")
        if edge_key not in existing_affiliation_edges:
            existing_affiliation_edges.add(edge_key)
            affiliation_slug = slugify(f"{org_node['id']}_{pac_node_id}")
            edges.append({
                "id": f"connected_org_{affiliation_slug}",
                "source": org_node["id"],
                "target": pac_node_id,
                "type": "AFFILIATED_WITH",
                "description": "Connected organization reported by FEC/OpenSecrets",
                "source_dataset": "opensecrets_fec_committee",
                "source_record_id": committee_id,
                "traceable": False,
            })

    current_pac_disbursements = aggregate_current_fec_pac_disbursements(committee_to_candidate, candidate_to_rep)
    for transfer in current_pac_disbursements:
        source_committee_id = transfer["source_committee_id"]
        source_id = pac_ids_by_fec_id.get(source_committee_id)
        if not source_id:
            committee_meta = fec_committees_current.get(source_committee_id, {})
            source_id = f"pac_{source_committee_id}"
            nodes.setdefault(source_id, build_stub_pac_node(source_committee_id, committee_meta.get("name") or source_committee_id))
            pac_ids_by_fec_id[source_committee_id] = source_id
        transfer_slug = slugify(f"{source_committee_id}_{transfer['representative_id']}")
        edges.append({
            "id": f"opensecrets_pac_to_rep_{transfer_slug}",
            "source": source_id,
            "target": transfer["representative_id"],
            "type": "DONATED_TO",
            "amount": round(transfer["amount"], 2),
            "date": max(transfer["dates"]) if transfer["dates"] else None,
            "purpose": ", ".join(sorted(transfer["purposes"]))[:220] if transfer["purposes"] else "",
            "source_dataset": "opensecrets_fec_pas2",
            "source_record_id": ",".join(sorted(transfer["record_ids"])[:5]) if transfer["record_ids"] else None,
            "traceable": True,
        })
        committee_totals.setdefault(source_id, {"raised": 0.0, "spent": 0.0})
        committee_totals[source_id]["spent"] += transfer["amount"]

    for aggregate in donor_rep_aggregates.values():
        donor_rep_slug = slugify(f"{aggregate['source']}_{aggregate['target']}_{aggregate['committee_id']}")
        edges.append({
            "id": f"donor_to_rep_{donor_rep_slug}",
            "source": aggregate["source"],
            "target": aggregate["target"],
            "type": "DONATED_TO",
            "amount": round(aggregate["amount"], 2),
            "date": max(aggregate["dates"]) if aggregate["dates"] else None,
            "via_committee_id": aggregate["committee_id"],
            "via_committee_node_id": aggregate["committee_node_id"],
            "via_committee_name": aggregate["committee_name"],
            "source_dataset": "derived_candidate_committee_receipts",
            "source_record_id": ",".join(sorted(aggregate["record_ids"])[:5]) if aggregate["record_ids"] else None,
            "traceable": True,
        })

    donor_affiliation_edges: set[tuple[str, str]] = set()
    org_ids_by_normalized_name: dict[str, str] = {
        normalize_entity_name(node.get("name")): node_id
        for node_id, node in nodes.items()
        if node.get("type") in {"organization", "shell_corp"}
    }
    for node_id, node in list(nodes.items()):
        if node.get("type") != "donor":
            continue
        employer = normalize_entity_name(node.get("employer"))
        if not employer:
            continue
        org_id = org_ids_by_normalized_name.get(employer)
        if not org_id:
            continue
        if (node_id, org_id) in donor_affiliation_edges:
            continue
        donor_affiliation_edges.add((node_id, org_id))
        edges.append({
            "id": f"donor_affiliation_{slugify(f'{node_id}_{org_id}')}",
            "source": node_id,
            "target": org_id,
            "type": "AFFILIATED_WITH",
            "description": "Employer/name match to tracked organization",
            "source_dataset": "derived_donor_affiliation",
            "traceable": False,
        })

    org_id_by_name = {
        str(node.get("name", "")).strip().lower(): node_id
        for node_id, node in nodes.items()
        if node.get("type") in {"organization", "shell_corp"}
    }

    # Build bill lookup: normalized bill number → node id
    bill_lookup: dict[str, str] = {}
    for node_id, node in nodes.items():
        if node.get("type") == "bill":
            normalized = normalize_bill_number(node.get("name"))
            if normalized:
                bill_lookup[normalized] = node_id

    exact_bill_edges: list[dict] = []
    exact_edge_keys: set[tuple[str, str, str, str]] = set()
    exact_relationship_keys: set[tuple[str, str, str, str]] = {
        (
            edge.get("source"),
            edge.get("target"),
            edge.get("type"),
            str(edge.get("source_record_id") or ""),
        )
        for edge in edges
        if edge.get("type") in {"LOBBIED_FOR", "PAID_TO_LOBBY", "INFLUENCES_BILL", "BACKS_BILL"}
    }
    for filing_uuid, filing in opensecrets_filings.items():
        client_name = str(filing.get("client_name") or "").strip()
        if not client_name:
            continue

        org_id = org_id_by_name.get(client_name.lower())
        if not org_id:
            org_node = build_org_node(f"opensecrets_{slugify(client_name)}", client_name)
            nodes[org_node["id"]] = org_node
            org_id = org_node["id"]
            org_id_by_name[client_name.lower()] = org_id

        org_node = nodes[org_id]
        org_node["opensecrets_source"] = True
        org_node["parent_org"] = filing.get("parent_org") or org_node.get("parent_org")
        org_node["industry_code"] = filing.get("industry_code") or org_node.get("industry_code")
        org_node["individual_lobbyists"] = sorted(set((org_node.get("individual_lobbyists") or []) + filing.get("individual_lobbyists", [])))
        org_node["opensecrets_issue_labels"] = sorted(set((org_node.get("opensecrets_issue_labels") or []) + [issue["label"] for issue in filing.get("issues", []) if issue.get("label")]))
        org_node["opensecrets_years"] = sorted(set((org_node.get("opensecrets_years") or []) + ([str(filing.get("year"))] if filing.get("year") else [])))

        registrant_name = str(filing.get("registrant_name") or "").strip()
        self_represented = registrant_name and registrant_name.lower() == client_name.lower()
        source_id = None
        if registrant_name and not self_represented:
            source_id = lobbyist_id_by_name.get(registrant_name.lower())
            if not source_id:
                source_id = f"lobbyist_{slugify(registrant_name)}"
                if source_id not in nodes:
                    nodes[source_id] = {
                        "id": source_id,
                        "type": "lobbyist",
                        "label": registrant_name,
                        "name": registrant_name,
                        "firm": registrant_name,
                        "active": True,
                    }
                lobbyist_id_by_name[registrant_name.lower()] = source_id

        if source_id and source_id in nodes:
            lobbyist_node = nodes[source_id]
            lobbyist_node["opensecrets_source"] = True
            lobbyist_node["individual_lobbyists"] = sorted(set((lobbyist_node.get("individual_lobbyists") or []) + filing.get("individual_lobbyists", [])))
            lobbyist_node["opensecrets_issue_labels"] = sorted(set((lobbyist_node.get("opensecrets_issue_labels") or []) + [issue["label"] for issue in filing.get("issues", []) if issue.get("label")]))
            lobbyist_node["opensecrets_years"] = sorted(set((lobbyist_node.get("opensecrets_years") or []) + ([str(filing.get("year"))] if filing.get("year") else [])))
            lobbyist_node["parent_org"] = filing.get("parent_org") or lobbyist_node.get("parent_org")
            for edge_type, source_node, target_node in (
                ("LOBBIED_FOR", source_id, org_id),
                ("PAID_TO_LOBBY", org_id, source_id),
            ):
                relationship_key = (source_node, target_node, edge_type, filing_uuid)
                if relationship_key not in exact_relationship_keys:
                    exact_relationship_keys.add(relationship_key)
                    edges.append({
                        "id": f"opensecrets_{edge_type.lower()}_{slugify(f'{source_node}_{target_node}_{filing_uuid}')}",
                        "source": source_node,
                        "target": target_node,
                        "type": edge_type,
                        "amount": safe_amount(filing.get("amount")),
                        "filing_date": filing.get("year"),
                        "issue_area": (filing.get("issues") or [{}])[0].get("label", ""),
                        "source_dataset": "opensecrets_lobbying",
                        "source_record_id": filing_uuid,
                        "report_type": filing.get("report_label"),
                        "traceable": safe_amount(filing.get("amount")) > 0,
                    })

        for bill_ref in filing.get("bills", []):
            normalized_bill = bill_ref.get("normalized")
            if not normalized_bill:
                continue
            bill_id = bill_lookup.get(normalized_bill)
            if not bill_id:
                bill_node = build_historical_bill_node(
                    bill_ref.get("bill_number", normalized_bill),
                    bill_ref.get("congress_session", ""),
                )
                nodes[bill_node["id"]] = bill_node
                bill_id = bill_node["id"]
                bill_lookup[normalized_bill] = bill_id
            if bill_id in nodes:
                bill_node = nodes[bill_id]
                bill_node["opensecrets_source"] = True
                bill_node["historical"] = bill_node.get("historical", False) or bill_id.startswith("bill_hist_")

            source_pairs = [(org_id, "BACKS_BILL", 0.99)]
            if source_id:
                source_pairs.insert(0, (source_id, "INFLUENCES_BILL", 0.99))
            issue_label = (filing.get("issues") or [{}])[0].get("label", "")
            issue_detail = "; ".join(issue.get("description", "") for issue in filing.get("issues", []) if issue.get("description"))
            for source_node, edge_type, confidence in source_pairs:
                edge_key = (source_node, bill_id, edge_type, filing_uuid)
                if edge_key in exact_edge_keys:
                    continue
                exact_edge_keys.add(edge_key)
                exact_bill_edges.append({
                    "id": f"opensecrets_{edge_type.lower()}_{slugify(f'{source_node}_{bill_id}_{filing_uuid}')}",
                    "source": source_node,
                    "target": bill_id,
                    "type": edge_type,
                    "amount": safe_amount(filing.get("amount")),
                    "filing_date": filing.get("year"),
                    "issue_area": issue_label,
                    "details": issue_detail[:500] if issue_detail else "",
                    "confidence": confidence,
                    "source_dataset": "opensecrets_exact_bill",
                    "source_record_id": filing_uuid,
                    "report_type": filing.get("report_label"),
                    "traceable": False,
                    "exact_bill_match": True,
                })
    edges.extend(exact_bill_edges)
    print(f"[build_graph] OpenSecrets exact bill edges: {len(exact_bill_edges)}")

    # Vote edges: representative → bill (VOTED_FOR / VOTED_AGAINST / ABSTAINED)
    vote_edge_count = 0
    for member_id, vote_list in votes_by_member.items():
        if member_id not in nodes:
            continue
        for vote in vote_list:
            bill_num = normalize_bill_number(vote.get("bill_number"))
            if not bill_num:
                continue
            bill_id = bill_lookup.get(bill_num)
            if not bill_id:
                continue
            position = vote.get("position", "abstain")
            edge_type = "VOTED_FOR" if position == "for" else ("VOTED_AGAINST" if position == "against" else "ABSTAINED")
            edges.append({
                "id": f"vote_{member_id}_{bill_id}_{vote.get('roll_call_id', edge_id())}",
                "source": member_id,
                "target": bill_id,
                "type": edge_type,
                "position": position,
                "date": vote.get("date"),
                "roll_call_id": vote.get("roll_call_id"),
                "bill_title": vote.get("bill_title"),
            })
            vote_edge_count += 1
    print(f"[build_graph] Vote edges: {vote_edge_count}")

    # PAC transfer edges from pipeline (Schedule B disbursements)
    transfer_edge_count = 0
    pac_id_map = {c.get("fec_id"): c["id"] for c in fec.get("committees", []) if c.get("fec_id") and c.get("id")}
    for transfer in fec.get("transfers", []):
        donor_fec_id = transfer.get("donor_committee_id")
        source_id = pac_id_map.get(donor_fec_id)
        if not source_id or source_id not in nodes:
            continue
        recipient_committee_id = transfer.get("recipient_committee_id")
        # Try to match recipient to a known PAC or representative node
        target_id = pac_id_map.get(recipient_committee_id)
        if not target_id:
            # Resolve by name against representatives
            recipient_name = (transfer.get("recipient_name") or "").strip().lower()
            target_id = next(
                (nid for nid, n in nodes.items()
                 if n.get("type") == "representative" and (n.get("name") or "").lower() in recipient_name),
                None,
            )
        if not target_id:
            # Create a stub PAC node for unknown recipients
            if recipient_committee_id:
                target_id = f"pac_{recipient_committee_id}"
                if target_id not in nodes:
                    nodes[target_id] = {
                        "id": target_id,
                        "type": "pac",
                        "label": transfer.get("recipient_name", recipient_committee_id),
                        "name": transfer.get("recipient_name", recipient_committee_id),
                        "fec_id": recipient_committee_id,
                    }
        if not target_id:
            continue
        edges.append({
            "id": transfer.get("id", edge_id()),
            "source": source_id,
            "target": target_id,
            "type": "DONATED_TO",
            "amount": safe_amount(transfer.get("amount", 0)),
            "date": transfer.get("date"),
            "purpose": transfer.get("purpose"),
            "source_dataset": "fec_schedule_b",
            "source_record_id": transfer.get("id"),
            "traceable": safe_amount(transfer.get("amount", 0)) > 0,
        })
        committee_totals.setdefault(source_id, {"raised": 0.0, "spent": 0.0})
        committee_totals[source_id]["spent"] += safe_amount(transfer.get("amount", 0))
        transfer_edge_count += 1
    print(f"[build_graph] PAC transfer edges: {transfer_edge_count}")

    for node_id, totals in committee_totals.items():
        if node_id in nodes and nodes[node_id].get("type") == "pac":
            nodes[node_id]["total_raised"] = round(totals["raised"], 2)
            nodes[node_id]["total_spent"] = round(max(nodes[node_id].get("total_spent", 0) or 0, totals["spent"]), 2)

    for node in nodes.values():
        if node.get("type") != "bill":
            continue
        if not node.get("summary"):
            summary_parts = [
                node.get("title"),
                f"Status: {node.get('status')}" if node.get("status") else "",
                f"Policy area: {node.get('policy_area')}" if node.get("policy_area") else "",
            ]
            node["summary"] = ". ".join(part for part in summary_parts if part)
        if not node.get("bill_url"):
            node["bill_url"] = build_bill_url(node.get("name"), node.get("congress_session"))

    # ── FARA: foreign principals and their US lobbyist agents ─────────────────
    fara_registrant_by_reg_number: dict[str, str] = {}  # reg_number -> node_id
    fara_count = 0
    for reg in (fara_cache.get("registrants") or []):
        reg_name = str(reg.get("registrant_name") or "").strip()
        reg_num = str(reg.get("registration_number") or "").strip()
        if not reg_name or not reg_num:
            continue
        # Try to match to an existing lobbyist node by normalized name
        matched_id = lobbyist_id_by_name.get(reg_name.lower())
        if not matched_id:
            # Create a new lobbyist node for this FARA registrant
            matched_id = f"fara_lobbyist_{slugify(reg_name)}"
            if matched_id not in nodes:
                nodes[matched_id] = {
                    "id": matched_id,
                    "type": "lobbyist",
                    "label": reg_name,
                    "name": reg_name,
                    "firm": reg_name,
                    "fara_registration": reg_num,
                    "registration_date": reg.get("registration_date", ""),
                    "active": True,
                    "source_dataset": "fara",
                }
            lobbyist_id_by_name[reg_name.lower()] = matched_id
        else:
            nodes[matched_id]["fara_registration"] = reg_num
        fara_registrant_by_reg_number[reg_num] = matched_id

    for fp in (fara_cache.get("foreign_principals") or []):
        fp_name = str(fp.get("name") or "").strip()
        reg_num = str(fp.get("registration_number") or "").strip()
        if not fp_name:
            continue
        fp_node = build_foreign_principal_node(fp)
        nodes[fp_node["id"]] = fp_node
        # REPRESENTS edge: lobbyist → foreign principal
        lobbyist_id = fara_registrant_by_reg_number.get(reg_num)
        if lobbyist_id:
            represents_edge_id = slugify(f"{lobbyist_id}_{fp_node['id']}")
            edges.append({
                "id": f"fara_represents_{represents_edge_id}",
                "source": lobbyist_id,
                "target": fp_node["id"],
                "type": "REPRESENTS",
                "registration_date": fp.get("registration_date", ""),
                "country": fp.get("country", ""),
                "source_dataset": "fara",
                "source_record_id": reg_num,
                "traceable": True,
            })
            fara_count += 1
    print(f"[build_graph] FARA edges: {fara_count} (REPRESENTS)")

    # ── IRS 990: enrich existing org nodes; flag dark money ───────────────────
    irs990_enriched = 0
    for record in (irs990_cache if isinstance(irs990_cache, list) else []):
        ein = str(record.get("ein") or "").strip()
        np_name = str(record.get("name") or "").strip()
        if not np_name:
            continue
        # Try to match to an existing org node by name
        existing_id = org_id_by_name.get(np_name.lower())
        if existing_id and existing_id in nodes:
            node = nodes[existing_id]
            node["ein"] = ein
            node["ntee_code"] = record.get("ntee_code", "")
            node["subsection_code"] = record.get("subsection_code", "")
            node["total_revenue"] = record.get("total_revenue")
            node["total_assets"] = record.get("total_assets")
            if record.get("is_dark_money"):
                node["dark_money"] = True
                node["disclosure_score"] = min(
                    node.get("disclosure_score") or 1.0,
                    record.get("disclosure_score", 0.15),
                )
            node["source_990"] = True
            irs990_enriched += 1
        else:
            # Create a new nonprofit node
            node_id = record.get("id") or f"nonprofit_{slugify(np_name)}"
            is_dark = record.get("is_dark_money", False)
            nodes[node_id] = {
                "id": node_id,
                "type": "shell_corp" if is_dark else "organization",
                "label": np_name,
                "name": np_name,
                "ein": ein,
                "ntee_code": record.get("ntee_code", ""),
                "subsection_code": record.get("subsection_code", ""),
                "total_revenue": record.get("total_revenue"),
                "total_assets": record.get("total_assets"),
                "is_dark_money": is_dark,
                "dark_money": is_dark,
                "disclosure_score": record.get("disclosure_score", 0.45),
                "source_990": True,
                "source_dataset": "irs_990_propublica",
            }
            org_id_by_name[np_name.lower()] = node_id
            irs990_enriched += 1
    print(f"[build_graph] IRS 990 records applied: {irs990_enriched}")

    # ── USASpending: contract nodes + WON_CONTRACT edges ─────────────────────
    contract_count = 0
    for contract in (usaspending_cache if isinstance(usaspending_cache, list) else []):
        query_name = str(contract.get("recipient_query_name") or "").strip()
        if not query_name:
            continue
        recipient_name = str(contract.get("recipient_name") or "").strip()
        match_name = recipient_name or query_name
        org_id = org_id_by_name.get(query_name.lower())
        if not org_id:
            org_id = org_id_by_name.get(recipient_name.lower())
        if not org_id:
            # Try normalized match
            candidates = [
                (entity_match_score(match_name, n.get("name")), nid)
                for nid, n in nodes.items()
                if n.get("type") in {"organization", "shell_corp", "lobbyist"}
            ]
            score, best_id = max(candidates, default=(0.0, None))
            org_id = best_id if score >= 0.88 else None
        if not org_id:
            continue
        contract_match_score = max(
            entity_match_score(query_name, nodes[org_id].get("name")),
            entity_match_score(recipient_name, nodes[org_id].get("name")),
        )
        if contract_match_score < 0.72:
            continue
        contract_node = build_contract_node(contract)
        nodes[contract_node["id"]] = contract_node
        contract_edge_id = slugify(f"{org_id}_{contract['id']}")
        edges.append({
            "id": f"won_contract_{contract_edge_id}",
            "source": org_id,
            "target": contract_node["id"],
            "type": "WON_CONTRACT",
            "amount": contract.get("amount", 0),
            "total_outlays": contract.get("total_outlays", 0),
            "date": contract.get("start_date") or contract.get("obligation_date"),
            "end_date": contract.get("end_date"),
            "agency": contract.get("agency", ""),
            "agency_code": contract.get("agency_code", ""),
            "sub_agency": contract.get("sub_agency", ""),
            "funding_agency": contract.get("funding_agency", ""),
            "funding_sub_agency": contract.get("funding_sub_agency", ""),
            "award_category": contract.get("award_category", "contract"),
            "award_type": contract.get("award_type", ""),
            "naics_code": contract.get("naics_code", ""),
            "naics_description": contract.get("naics_description", ""),
            "psc_code": contract.get("psc_code", ""),
            "psc_description": contract.get("psc_description", ""),
            "place_of_performance": contract.get("place_of_performance", ""),
            "award_url": contract.get("award_url", ""),
            "recipient_uei": contract.get("recipient_uei", ""),
            "match_confidence": contract_match_score,
            "source_dataset": "usaspending",
            "source_record_id": contract.get("award_id", ""),
            "traceable": True,
        })
        contract_count += 1
    print(f"[build_graph] USASpending WON_CONTRACT edges: {contract_count}")
    # ─────────────────────────────────────────────────────────────────────────

    # ── SEC EDGAR: enrich org nodes with company financial data ──────────────
    sec_edgar_enriched = 0
    sec_edgar_created = 0
    for record in (sec_edgar_cache if isinstance(sec_edgar_cache, list) else []):
        if record.get("_duplicate_cik"):
            continue
        legal_name = str(record.get("legal_name") or record.get("query_name") or "").strip()
        query_name = str(record.get("query_name") or "").strip()
        cik = str(record.get("cik") or "").strip()
        if not legal_name or not cik:
            continue

        # Try exact match against existing org nodes first
        existing_id = org_id_by_name.get(legal_name.lower()) or org_id_by_name.get(query_name.lower())

        # Try fuzzy match if no exact hit
        if not existing_id:
            best_score, best_id = max(
                ((entity_match_score(legal_name, n.get("name")), nid)
                 for nid, n in nodes.items()
                 if n.get("type") in {"organization", "shell_corp", "pac", "lobbyist"}),
                default=(0.0, None),
            )
            if best_score >= 0.85 and best_id:
                existing_id = best_id

        node_id = f"sec_{cik}"
        if existing_id and existing_id in nodes:
            # Enrich the existing node with SEC data
            node = nodes[existing_id]
            node["cik"] = node.get("cik") or cik
            node["ticker"] = node.get("ticker") or (record.get("tickers") or [""])[0]
            node["tickers"] = node.get("tickers") or record.get("tickers") or []
            node["sic_code"] = node.get("sic_code") or record.get("sic_code", "")
            node["sic_description"] = node.get("sic_description") or record.get("sic_description", "")
            node["entity_type"] = node.get("entity_type") or record.get("entity_type", "")
            if record.get("xbrl_assets") is not None:
                node["total_assets"] = record.get("xbrl_assets")
            if record.get("xbrl_revenues") is not None:
                node["revenues"] = record.get("xbrl_revenues")
            if record.get("xbrl_netincomeloss") is not None:
                node["net_income"] = record.get("xbrl_netincomeloss")
            node["recent_sec_filings"] = record.get("recent_filings") or []
            node["sec_match_score"] = record.get("match_score")
            node["source_sec_edgar"] = True
            node["disclosure_score"] = max(node.get("disclosure_score") or 0.0, 0.80)
            node["dark_money"] = False  # publicly registered SEC company
            org_id_by_name.setdefault(legal_name.lower(), existing_id)
            sec_edgar_enriched += 1
        else:
            # Create a new company node
            company_node = build_sec_company_node(record)
            nodes[company_node["id"]] = company_node
            org_id_by_name[legal_name.lower()] = company_node["id"]
            org_id_by_name[query_name.lower()] = company_node["id"]
            sec_edgar_created += 1

    print(f"[build_graph] SEC EDGAR: {sec_edgar_enriched} nodes enriched, {sec_edgar_created} new company nodes")
    # ─────────────────────────────────────────────────────────────────────────

    # ── IRS 527: political org nodes, donor→org edges, org→recipient edges ──
    irs527_orgs = irs527_cache.get("orgs", []) if isinstance(irs527_cache, dict) else []
    irs527_contributions = irs527_cache.get("contributions", []) if isinstance(irs527_cache, dict) else []
    irs527_expenditures = irs527_cache.get("expenditures", []) if isinstance(irs527_cache, dict) else []

    org_527_id_by_ein: dict[str, str] = {}
    org_527_id_by_name: dict[str, str] = {}

    irs527_org_count = 0
    for org_rec in irs527_orgs:
        org_name = str(org_rec.get("name") or "").strip()
        ein = str(org_rec.get("ein") or "").strip()
        if not org_name:
            continue

        # Try to match to an existing org node
        existing_id = (
            org_id_by_name.get(org_name.lower())
            or (f"irs527_org_{ein}" if ein and f"irs527_org_{ein}" in nodes else None)
        )
        if not existing_id:
            best_score, best_id = max(
                ((entity_match_score(org_name, n.get("name")), nid)
                 for nid, n in nodes.items()
                 if n.get("type") in {"organization", "shell_corp"}),
                default=(0.0, None),
            )
            if best_score >= 0.88 and best_id:
                existing_id = best_id

        if existing_id and existing_id in nodes:
            node = nodes[existing_id]
            node["is_527"] = True
            node["irs_type"] = "527"
            node["ein"] = node.get("ein") or ein
            node["dark_money"] = True
            node["source_irs527"] = True
            node["disclosure_score"] = min(node.get("disclosure_score") or 1.0, 0.25)
            if ein:
                org_527_id_by_ein[ein] = existing_id
            org_527_id_by_name[org_name.lower()] = existing_id
        else:
            org_node = build_527_org_node(org_rec)
            nodes[org_node["id"]] = org_node
            if ein:
                org_527_id_by_ein[ein] = org_node["id"]
            org_527_id_by_name[org_name.lower()] = org_node["id"]
            org_id_by_name[org_name.lower()] = org_node["id"]
            irs527_org_count += 1

    irs527_contrib_count = 0
    irs527_expend_count = 0

    for contrib in irs527_contributions:
        recipient_ein = str(contrib.get("recipient_ein") or "").strip()
        recipient_name = str(contrib.get("recipient_org_name") or "").strip()
        contributor_name = str(contrib.get("contributor_name") or "").strip()
        amount = safe_amount(contrib.get("amount"))
        if not contributor_name or amount <= 0:
            continue

        # Find the 527 recipient org node
        recipient_id = (
            org_527_id_by_ein.get(recipient_ein)
            or org_527_id_by_name.get(recipient_name.lower())
            or org_id_by_name.get(recipient_name.lower())
        )
        if not recipient_id:
            if recipient_name:
                org_node = build_org_node(f"irs527_rcpt_{slugify(recipient_name)}", recipient_name)
                org_node["is_527"] = True
                org_node["dark_money"] = True
                org_node["disclosure_score"] = 0.25
                nodes[org_node["id"]] = org_node
                recipient_id = org_node["id"]
                org_id_by_name[recipient_name.lower()] = recipient_id
            else:
                continue

        # Build the donor node
        donor_key = donor_identity_key(
            contributor_name,
            donor_employer=contrib.get("contributor_employer"),
            donor_occupation=contrib.get("contributor_occupation"),
        )
        donor_id = f"donor_{donor_key}"
        nodes.setdefault(
            donor_id,
            build_donor_node(
                donor_id,
                donor_name=contributor_name,
                donor_employer=contrib.get("contributor_employer"),
                donor_occupation=contrib.get("contributor_occupation"),
            ),
        )
        # Enrich donor with contributor EIN if known
        contributor_ein = str(contrib.get("contributor_ein") or "").strip()
        if contributor_ein:
            nodes[donor_id]["ein"] = contributor_ein

        edges.append({
            "id": f"irs527_contrib_{donor_key}_{recipient_id}_{slugify(str(contrib.get('date', '')))}",
            "source": donor_id,
            "target": recipient_id,
            "type": "DONATED_TO",
            "amount": amount,
            "date": contrib.get("date"),
            "source_dataset": "irs_8872_contribution",
            "source_year": contrib.get("source_year"),
            "provenance": "direct_disclosure",
            "traceable": True,
        })
        irs527_contrib_count += 1

    for expend in irs527_expenditures:
        org_ein = str(expend.get("org_ein") or "").strip()
        org_name = str(expend.get("org_name") or "").strip()
        recipient_name = str(expend.get("recipient_name") or "").strip()
        amount = safe_amount(expend.get("amount"))
        if not org_name or not recipient_name or amount <= 0:
            continue

        org_id = (
            org_527_id_by_ein.get(org_ein)
            or org_527_id_by_name.get(org_name.lower())
            or org_id_by_name.get(org_name.lower())
        )
        if not org_id:
            continue

        # Create or find the expenditure recipient node
        rcpt_id = org_id_by_name.get(recipient_name.lower())
        if not rcpt_id:
            rcpt_node = build_org_node(f"irs527_expend_{slugify(recipient_name)}", recipient_name)
            nodes[rcpt_node["id"]] = rcpt_node
            rcpt_id = rcpt_node["id"]
            org_id_by_name[recipient_name.lower()] = rcpt_id

        edges.append({
            "id": f"irs527_expend_{org_id}_{rcpt_id}_{slugify(str(expend.get('date', '')))}_{edge_id()}",
            "source": org_id,
            "target": rcpt_id,
            "type": "DONATED_TO",
            "amount": amount,
            "date": expend.get("date"),
            "purpose": expend.get("purpose", ""),
            "source_dataset": "irs_8872_expenditure",
            "source_year": expend.get("source_year"),
            "provenance": "direct_disclosure",
            "traceable": True,
        })
        irs527_expend_count += 1

    print(f"[build_graph] IRS 527: {irs527_org_count} new org nodes, {irs527_contrib_count} contribution edges, "
          f"{irs527_expend_count} expenditure edges")
    # ─────────────────────────────────────────────────────────────────────────

    # ── Provenance pass: assign provenance to all edges that lack it ─────────
    # Maps source_dataset values to provenance labels for consistency
    _PROVENANCE_MAP = {
        "fec_schedule_a":             "direct_disclosure",
        "fec_schedule_b":             "direct_disclosure",
        "fec_schedule_b_live":        "direct_disclosure",
        "opensecrets_fec_pas2":       "direct_disclosure",
        "opensecrets_exact_bill":     "direct_disclosure",
        "opensecrets_lobbying":       "direct_disclosure",
        "lda_filings":                "direct_disclosure",
        "fara":                       "direct_disclosure",
        "usaspending":                "direct_disclosure",
        "irs_8872_contribution":      "direct_disclosure",
        "irs_8872_expenditure":       "direct_disclosure",
        "derived_candidate_committee_receipts": "probable_match",
        "derived_donor_affiliation":  "probable_match",
        "opensecrets_fec_committee":  "connected_org",
        "lda_filings_inferred":       "inferred_influence",
        "lda_bill_inference":         "inferred_influence",
        "sec_edgar":                  "sec_filing",
    }
    for edge in edges:
        if not edge.get("provenance"):
            edge["provenance"] = _PROVENANCE_MAP.get(
                str(edge.get("source_dataset") or ""), "direct_disclosure"
            )
    # ─────────────────────────────────────────────────────────────────────────

    filtered_edges = [edge for edge in edges if edge.get("source") in nodes and edge.get("target") in nodes]

    node_list = list(nodes.values())
    with open(OUT_PATH, "w", encoding="utf-8") as file_obj:
        json.dump({"nodes": node_list, "edges": filtered_edges}, file_obj, indent=2, default=str)
    print(f"Saved -> {OUT_PATH} ({len(node_list)} nodes, {len(filtered_edges)} edges)")


if __name__ == "__main__":
    asyncio.run(build())
