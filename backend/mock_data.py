"""
Realistic mock graph data used during development before real API ingestion.
Designed to exercise all node types, edge types, and shell corp chains.
"""
from datetime import datetime

MOCK_NODES = [
    # Lobbyists
    {"id": "l1", "type": "lobbyist", "label": "James Thornton", "name": "James Thornton",
     "firm": "PharmaTech Associates", "registration_id": "LD-2023-001", "active": True},
    {"id": "l2", "type": "lobbyist", "label": "Sarah Chen", "name": "Sarah Chen",
     "firm": "Energy Lobby Group", "registration_id": "LD-2023-042", "active": True},
    {"id": "l3", "type": "lobbyist", "label": "Michael Rodriguez", "name": "Michael Rodriguez",
     "firm": "Defense Contractors United", "registration_id": "LD-2022-187", "active": True},
    {"id": "l4", "type": "lobbyist", "label": "Diana Walsh", "name": "Diana Walsh",
     "firm": "FinTech Advocacy Group", "registration_id": "LD-2023-099", "active": True},

    # Organizations
    {"id": "o1", "type": "organization", "label": "PharmaCorp Inc.", "name": "PharmaCorp Inc.",
     "industry": "Pharmaceutical", "is_llc": False, "disclosure_score": 0.9},
    {"id": "o3", "type": "organization", "label": "DefenseFirst Corp", "name": "DefenseFirst Corp",
     "industry": "Defense", "is_llc": False, "disclosure_score": 0.85},

    # Shell corps / LLCs — low disclosure scores
    {"id": "o2", "type": "shell_corp", "label": "EnergyGiant LLC", "name": "EnergyGiant LLC",
     "industry": "Energy", "is_llc": True, "disclosure_score": 0.2},
    {"id": "o4", "type": "shell_corp", "label": "TechHoldings LLC", "name": "TechHoldings LLC",
     "industry": "Technology", "is_llc": True, "disclosure_score": 0.15},
    {"id": "o5", "type": "shell_corp", "label": "Global Energy Partners", "name": "Global Energy Partners",
     "industry": "Energy", "is_llc": True, "disclosure_score": 0.1},
    {"id": "o6", "type": "shell_corp", "label": "Meridian Capital LLC", "name": "Meridian Capital LLC",
     "industry": "Finance", "is_llc": True, "disclosure_score": 0.05},
    {"id": "o7", "type": "shell_corp", "label": "Summit Resources LLC", "name": "Summit Resources LLC",
     "industry": "Energy", "is_llc": True, "disclosure_score": 0.08},

    # Representatives
    {"id": "r1", "type": "representative", "label": "Sen. Robert Hayes", "name": "Sen. Robert Hayes",
     "party": "R", "state": "TX", "chamber": "Senate"},
    {"id": "r2", "type": "representative", "label": "Rep. Linda Morrison", "name": "Rep. Linda Morrison",
     "party": "D", "state": "CA", "chamber": "House"},
    {"id": "r3", "type": "representative", "label": "Sen. William Chen", "name": "Sen. William Chen",
     "party": "R", "state": "FL", "chamber": "Senate"},
    {"id": "r4", "type": "representative", "label": "Rep. Patricia Williams", "name": "Rep. Patricia Williams",
     "party": "D", "state": "NY", "chamber": "House"},
    {"id": "r5", "type": "representative", "label": "Rep. James Foster", "name": "Rep. James Foster",
     "party": "R", "state": "OH", "chamber": "House"},

    # PACs
    {"id": "p1", "type": "pac", "label": "Americans for Healthcare PAC", "name": "Americans for Healthcare PAC",
     "fec_id": "C00123456", "total_raised": 2_400_000, "total_spent": 1_900_000},
    {"id": "p2", "type": "pac", "label": "Energy Freedom PAC", "name": "Energy Freedom PAC",
     "fec_id": "C00234567", "total_raised": 5_800_000, "total_spent": 5_200_000},
    {"id": "p3", "type": "pac", "label": "Defense Excellence Committee", "name": "Defense Excellence Committee",
     "fec_id": "C00345678", "total_raised": 3_100_000, "total_spent": 2_800_000},

    # Bills
    {"id": "b1", "type": "bill", "label": "HR-1234", "name": "HR-1234",
     "title": "Pharmaceutical Pricing Reform Act", "status": "In Committee", "policy_area": "Healthcare"},
    {"id": "b2", "type": "bill", "label": "SB-567", "name": "SB-567",
     "title": "Clean Energy Investment Act", "status": "Passed Senate", "policy_area": "Energy"},
    {"id": "b3", "type": "bill", "label": "HR-890", "name": "HR-890",
     "title": "Defense Authorization Act", "status": "Signed into Law", "policy_area": "Defense"},
    {"id": "b4", "type": "bill", "label": "HR-2201", "name": "HR-2201",
     "title": "Financial Technology Regulation Act", "status": "Floor Vote", "policy_area": "Finance"},
]

MOCK_EDGES = [
    # DONATED_TO
    {"id": "e1", "source": "o1", "target": "r1", "type": "DONATED_TO", "amount": 50000,
     "date": "2023-06-15", "cycle": "2024"},
    {"id": "e2", "source": "p1", "target": "r1", "type": "DONATED_TO", "amount": 125000,
     "date": "2023-10-01", "cycle": "2024"},
    {"id": "e3", "source": "o2", "target": "r2", "type": "DONATED_TO", "amount": 75000,
     "date": "2023-04-20", "cycle": "2024"},
    {"id": "e4", "source": "p2", "target": "r2", "type": "DONATED_TO", "amount": 200000,
     "date": "2023-09-12", "cycle": "2024"},
    {"id": "e5", "source": "o3", "target": "r3", "type": "DONATED_TO", "amount": 90000,
     "date": "2023-07-08", "cycle": "2024"},
    {"id": "e6", "source": "p3", "target": "r3", "type": "DONATED_TO", "amount": 150000,
     "date": "2023-11-15", "cycle": "2024"},
    {"id": "e7", "source": "o4", "target": "r4", "type": "DONATED_TO", "amount": 45000,
     "date": "2023-05-30", "cycle": "2024"},
    {"id": "e8", "source": "o6", "target": "r5", "type": "DONATED_TO", "amount": 30000,
     "date": "2023-08-22", "cycle": "2024"},
    # Shell corp donation to representative (suspicious — 3-hop chain behind it)
    {"id": "e9", "source": "o7", "target": "r1", "type": "DONATED_TO", "amount": 85000,
     "date": "2024-01-10", "cycle": "2024"},

    # LOBBIED_FOR
    {"id": "e10", "source": "l1", "target": "o1", "type": "LOBBIED_FOR",
     "issue_area": "Healthcare", "amount": 480000, "filing_date": "2023-01-15"},
    {"id": "e11", "source": "l2", "target": "o2", "type": "LOBBIED_FOR",
     "issue_area": "Energy", "amount": 920000, "filing_date": "2023-02-20"},
    {"id": "e12", "source": "l2", "target": "o5", "type": "LOBBIED_FOR",
     "issue_area": "Energy", "amount": 340000, "filing_date": "2023-03-10"},
    {"id": "e13", "source": "l3", "target": "o3", "type": "LOBBIED_FOR",
     "issue_area": "Defense", "amount": 750000, "filing_date": "2023-01-30"},
    {"id": "e14", "source": "l4", "target": "o4", "type": "LOBBIED_FOR",
     "issue_area": "Finance", "amount": 210000, "filing_date": "2023-04-05"},

    # VOTED_ON
    {"id": "e15", "source": "r1", "target": "b1", "type": "VOTED_ON",
     "position": "against", "date": "2023-08-15"},
    {"id": "e16", "source": "r2", "target": "b2", "type": "VOTED_ON",
     "position": "for", "date": "2023-09-20"},
    {"id": "e17", "source": "r3", "target": "b3", "type": "VOTED_ON",
     "position": "for", "date": "2023-10-05"},
    {"id": "e18", "source": "r4", "target": "b1", "type": "VOTED_ON",
     "position": "for", "date": "2023-08-15"},
    {"id": "e19", "source": "r5", "target": "b4", "type": "VOTED_ON",
     "position": "for", "date": "2023-12-01"},
    {"id": "e20", "source": "r1", "target": "b3", "type": "VOTED_ON",
     "position": "for", "date": "2023-10-05"},

    # OWNS / AFFILIATED_WITH — shell corp chain: EnergyGiant → Global Energy → Meridian → Summit
    {"id": "e21", "source": "o2", "target": "o5", "type": "OWNS",
     "description": "wholly-owned subsidiary"},
    {"id": "e22", "source": "o5", "target": "o6", "type": "OWNS",
     "description": "majority stake"},
    {"id": "e23", "source": "o6", "target": "o7", "type": "OWNS",
     "description": "wholly-owned subsidiary"},
    {"id": "e24", "source": "o4", "target": "o6", "type": "AFFILIATED_WITH",
     "description": "shared registered agent"},

    # FILED_BY
    {"id": "e25", "source": "l1", "target": "p1", "type": "FILED_BY", "date": "2023-01-10"},
    {"id": "e26", "source": "l2", "target": "p2", "type": "FILED_BY", "date": "2023-02-15"},
    {"id": "e27", "source": "l3", "target": "p3", "type": "FILED_BY", "date": "2023-01-25"},
]
