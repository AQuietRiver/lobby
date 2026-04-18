"""
Converts live API cache data into graph nodes + edges for LobbyTrace.
Fetches FEC donation flows on top of cached data, then saves a
graph.json that the backend loads on startup.

Run:  python build_graph.py
Output: ../backend/graph_data.json
"""
import asyncio, glob, json, os, sys, uuid
sys.path.insert(0, "../backend")

from dotenv import load_dotenv
load_dotenv("../backend/.env")

import httpx

FEC_KEY = os.getenv("FEC_API_KEY", "")
LDA_KEY = os.getenv("LDA_API_KEY", "")


# ── Helpers ───────────────────────────────────────────────────────────────────

def nid(prefix, raw_id):
    return f"{prefix}_{str(raw_id).replace(' ', '_')}"

def edge_id():
    return str(uuid.uuid4())[:8]


# ── Node builders ─────────────────────────────────────────────────────────────

def member_to_node(m):
    return {
        "id":     m["id"],
        "type":   "representative",
        "label":  m["name"],
        "name":   m["name"],
        "party":  m.get("party", ""),
        "state":  m.get("state", ""),
        "chamber": "Senate" if "Senate" in m.get("chamber", "") else "House",
        "bioguide_id": m.get("bioguide_id", ""),
    }

def bill_to_node(b):
    return {
        "id":          b["id"],
        "type":        "bill",
        "label":       b["number"],
        "name":        b["number"],
        "title":       b.get("title", ""),
        "status":      b.get("status", ""),
        "policy_area": b.get("policy_area", ""),
        "congress_session": b.get("congress_session", ""),
    }

def committee_to_node(c):
    return {
        "id":             c["id"],
        "type":           "pac",
        "label":          c["name"],
        "name":           c["name"],
        "fec_id":         c.get("fec_id", ""),
        "committee_type": c.get("committee_type", ""),
        "party":          c.get("party", ""),
        "is_llc":         False,
        "disclosure_score": 0.8,
    }

def registrant_to_node(r):
    name = r["registrant_name"]
    return {
        "id":             r["id"],
        "type":           "lobbyist",
        "label":          name,
        "name":           name,
        "firm":           name,
        "registration_id": r["registrant_id"],
        "address":        r.get("address", ""),
        "active":         True,
    }

def client_to_node(client_id, client_name):
    is_llc = any(x in client_name.upper() for x in ("LLC", "L.L.C", "LP", "L.P"))
    return {
        "id":             nid("org", client_id),
        "type":           "shell_corp" if is_llc else "organization",
        "label":          client_name,
        "name":           client_name,
        "industry":       None,
        "is_llc":         is_llc,
        "disclosure_score": 0.3 if is_llc else 0.75,
    }


# ── Edge builders ─────────────────────────────────────────────────────────────

async def fetch_pac_to_candidate_donations(fec_ids, limit=200):
    """Pull Schedule B disbursements from PACs to candidates."""
    edges = []
    nodes = {}

    async with httpx.AsyncClient(timeout=30) as client:
        for fec_id in fec_ids[:10]:  # top 10 committees to stay within rate limits
            params = {
                "api_key": FEC_KEY,
                "committee_id": fec_id,
                "per_page": 20,
                "disbursement_purpose_category": "CONTRIBUTIONS",
                "two_year_transaction_period": 2024,
            }
            r = await client.get("https://api.open.fec.gov/v1/schedules/schedule_b/", params=params)
            if r.status_code != 200:
                continue
            for d in r.json().get("results", []):
                cand_id = d.get("candidate_id")
                cand_name = d.get("candidate_name", "")
                amount = float(d.get("disbursement_amount", 0) or 0)
                date = d.get("disbursement_date", "")
                if not cand_id or amount <= 0:
                    continue

                recipient_id = nid("congress", cand_id)
                # Create a stub representative node if not in DB (will be merged later)
                if recipient_id not in nodes:
                    nodes[recipient_id] = {
                        "id":     recipient_id,
                        "type":   "representative",
                        "label":  cand_name.title(),
                        "name":   cand_name.title(),
                        "party":  "",
                        "state":  d.get("candidate_office_state", ""),
                        "chamber": "Senate" if d.get("candidate_office") == "S" else "House",
                    }

                edges.append({
                    "id":     edge_id(),
                    "source": nid("pac", fec_id),
                    "target": recipient_id,
                    "type":   "DONATED_TO",
                    "amount": amount,
                    "date":   date,
                    "cycle":  "2024",
                })

    return list(nodes.values()), edges


async def fetch_lda_filing_edges(filings):
    """Create LOBBIED_FOR edges from LDA filings (registrant → client)."""
    edges = []
    client_nodes = {}

    for f in filings:
        reg_id = nid("lda_registrant", f["registrant_id"])
        client_id = f.get("client_id", "")
        client_name = f.get("client_name", "").strip()
        if not client_name:
            continue

        org_id = nid("org", client_id or client_name)
        if org_id not in client_nodes:
            client_nodes[org_id] = client_to_node(
                client_id or client_name, client_name
            )

        issue_areas = f.get("issue_areas", [])
        amount = f.get("income_amount", 0) or f.get("expenses_amount", 0) or 0

        edges.append({
            "id":          edge_id(),
            "source":      reg_id,
            "target":      org_id,
            "type":        "LOBBIED_FOR",
            "issue_area":  issue_areas[0] if issue_areas else "",
            "amount":      float(amount),
            "filing_date": f.get("filing_date", ""),
        })

    return list(client_nodes.values()), edges


# ── Main ──────────────────────────────────────────────────────────────────────

async def build():
    # Load most recent cache
    cache_files = sorted(glob.glob("cache/pipeline_*.json"))
    if not cache_files:
        print("ERROR: No cache found. Run the pipeline first.")
        return
    cache_file = cache_files[-1]
    print(f"Loading cache: {cache_file}")
    with open(cache_file) as f:
        cache = json.load(f)

    nodes = {}
    edges = []

    # ── 1. Core nodes from cache ───────────────────────────────────────
    for m in cache["members"]:
        n = member_to_node(m)
        nodes[n["id"]] = n

    for b in cache["bills"]:
        n = bill_to_node(b)
        nodes[n["id"]] = n

    for c in cache["committees"]:
        n = committee_to_node(c)
        nodes[n["id"]] = n

    for r in cache["registrations"]:
        n = registrant_to_node(r)
        nodes[n["id"]] = n

    print(f"  Base nodes: {len(nodes)}")

    # ── 2. LDA filing edges (LOBBIED_FOR) ─────────────────────────────
    print("Building LDA lobbying edges...")
    client_nodes, lda_edges = await fetch_lda_filing_edges(cache["filings"])
    for n in client_nodes:
        nodes[n["id"]] = n
    edges.extend(lda_edges)
    print(f"  +{len(client_nodes)} client orgs, +{len(lda_edges)} LOBBIED_FOR edges")

    # ── 3. FEC donation edges (DONATED_TO) ────────────────────────────
    print("Fetching FEC donation flows...")
    fec_ids = [c["fec_id"] for c in cache["committees"] if c.get("fec_id")]
    cand_nodes, donation_edges = await fetch_pac_to_candidate_donations(fec_ids)
    # Only add candidate nodes that aren't already in the graph
    for n in cand_nodes:
        if n["id"] not in nodes:
            nodes[n["id"]] = n
    edges.extend(donation_edges)
    print(f"  +{len(cand_nodes)} candidate nodes, +{len(donation_edges)} DONATED_TO edges")

    # ── 4. FILED_BY: link registrants to PACs by name similarity ──────
    # Simple heuristic: if registrant name appears in committee name, link them
    for reg_id, reg_node in list(nodes.items()):
        if reg_node["type"] != "lobbyist":
            continue
        reg_name = reg_node["name"].lower()
        for pac_id, pac_node in list(nodes.items()):
            if pac_node["type"] != "pac":
                continue
            pac_name = pac_node["name"].lower()
            if reg_name[:6] in pac_name or pac_name[:6] in reg_name:
                edges.append({
                    "id": edge_id(), "source": reg_id, "target": pac_id,
                    "type": "FILED_BY",
                })

    # ── Summary ───────────────────────────────────────────────────────
    node_list = list(nodes.values())
    print()
    print(f"Final graph: {len(node_list)} nodes, {len(edges)} edges")

    breakdown = {}
    for n in node_list:
        breakdown[n["type"]] = breakdown.get(n["type"], 0) + 1
    for t, count in sorted(breakdown.items()):
        print(f"  {t:20s} {count}")

    edge_breakdown = {}
    for e in edges:
        edge_breakdown[e["type"]] = edge_breakdown.get(e["type"], 0) + 1
    print()
    for t, count in sorted(edge_breakdown.items()):
        print(f"  {t:20s} {count} edges")

    # ── Save ──────────────────────────────────────────────────────────
    out_path = "../backend/graph_data.json"
    with open(out_path, "w") as f:
        json.dump({"nodes": node_list, "edges": edges}, f, indent=2, default=str)
    print(f"\nSaved -> {out_path}")


if __name__ == "__main__":
    asyncio.run(build())
