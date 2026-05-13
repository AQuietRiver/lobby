# LobbyTrace

A graph-based political influence tracker that maps the money, lobbying, and voting relationships connecting donors, PACs, shell corporations, lobbying firms, congressional representatives, and legislation — and makes those relationships navigable in a browser.

The current graph loads **30,390 nodes** and **111,848 edges** from public data sources including FEC filings, Senate LDA lobbying disclosures, Congress.gov, GovTrack, House financial disclosures, FARA registrations, and USASpending.gov federal contracts.

---

## What It Does

Most political data tools show one thing at a time — a donor's contributions, a representative's votes, a PAC's disbursements. LobbyTrace treats all of it as a single directed graph and lets you follow any path through it.

A few things it can surface that are hard to find otherwise:

- A PAC sends money to a rep → the rep votes for a bill the PAC's parent organization lobbied for
- A shell corporation donates through a chain of LLCs to obscure its origin
- A foreign agent registered under FARA lobbies for a bill with defense committee members receiving donations from defense contractors
- An organization spends on lobbying and wins federal contracts at a measurable ROI

None of those connections require manual digging — they're in the graph.

---

## Architecture

```
┌─────────────────────────────────────────────────────────┐
│  Data Layer                                             │
│  data/pipeline.py  →  data/build_graph.py               │
│  Per-source fetch modules (8 sources)                   │
│  Outputs: backend/graph_data.json                       │
└─────────────────────────┬───────────────────────────────┘
                          │
┌─────────────────────────▼───────────────────────────────┐
│  Backend  (FastAPI + NetworkX)                          │
│  In-memory graph loaded from JSON or PostgreSQL         │
│  Graph traversal, path-finding, anomaly detection       │
│  REST API on :8000                                      │
└─────────────────────────┬───────────────────────────────┘
                          │
┌─────────────────────────▼───────────────────────────────┐
│  Frontend  (React + Vite + D3 + Three.js)               │
│  Three-phase UI: Filter → Overview → Focus              │
│  Force-directed graph, 3D globe, story timeline         │
│  Served on :5173 (dev) or as static build               │
└─────────────────────────────────────────────────────────┘
```

---

## Tech Stack

| Layer | Technologies |
|---|---|
| Backend | Python 3.11, FastAPI, NetworkX, SQLAlchemy (async), PostgreSQL |
| Data pipeline | aiohttp, pandas, asyncio — async multi-source ingestion |
| Frontend | React 18, Vite, D3.js (force simulation), Three.js (globe), Recharts |
| Graph storage | In-memory NetworkX graph, serialized to JSON; PostgreSQL optional |

---

## Data Sources

| Source | Data | Access |
|---|---|---|
| FEC | PAC filings, donor contributions, committee transfers, disbursements | Public API |
| Senate LDA | Lobbying registrations, issues, spending, bill targets | Public API |
| Congress.gov | Members, bills, committee memberships, bill status | API key required |
| GovTrack | Member voting records, roll calls | Public API |
| GovInfo | Congressional reports | API key required |
| House.gov | Financial disclosures (PDF-linked) | Public scrape |
| OpenSecrets | Named lobbyists, exact bill references, issue-area labels | Local export |
| FARA (DOJ) | Foreign agent registrations, foreign principals | Bulk CSV |
| USASpending.gov | Federal contract and grant awards | Public API |
| ProPublica 990 | IRS Form 990 dark-money nonprofits | Public API |
| **SEC EDGAR** | Company CIK, SIC code, tickers, 10-K/10-Q metadata, XBRL financials | Public API |
| **IRS 8871/8872** | 527 political organization registrations, contributions, expenditures | Public bulk CSV |

OpenSecrets data is loaded from a local export (`opensecrets/`) and is not included in the repository.

SEC EDGAR requires a `SEC_USER_AGENT` header (format: `AppName/1.0 (contact@email.com)`), set in `backend/.env`.  
IRS 8871/8872 bulk data requires no authentication.

---

## Graph Model

### Node types

| Type | Key fields |
|---|---|
| `pac` | fec_id, committee_type, total_raised, total_spent |
| `organization` | industry, disclosure_score, dark_money, is_llc, cik, ticker, sic_code, is_527 |
| `bill` | number, title, status, policy_area, congress session |
| `disclosure` | year, filing type, PDF link |
| `representative` | party, state, chamber, committee memberships |
| `lobbyist` | firm, LDA registration, FARA registration, active status |
| `shell_corp` | ownership chain depth, LLC density score |
| `donor` | employer, occupation, contribution metadata |
| `foreign_principal` | country, entity_type, registration_number |
| `contract` | recipient_name, amount, agency, NAICS code, award_id, recipient_uei |

Organization nodes are now enriched from multiple sources: LDA client name, FEC connected org,
IRS 990 (EIN, NTEE code, revenue), SEC EDGAR (CIK, ticker, SIC, financials), and IRS 527 (is_527 flag).

### Edge types

| Edge | Carries |
|---|---|
| `DONATED_TO` | amount, date, cycle, FEC/IRS transaction ID, **provenance** |
| `AFFILIATED_WITH` | relationship type, connected org name, **provenance** |
| `BACKS_BILL` | issue area, confidence score, **provenance** |
| `TARGETS` | issue area, filing date, **provenance** |
| `VOTED_FOR` | date, roll call ID |
| `INFLUENCES_BILL` | confidence score, issue area, **provenance** |
| `VOTED_AGAINST` | date, roll call ID |
| `HAS_DISCLOSURE` | year, URL |
| `LOBBIED_FOR` | amount, issue area, filing date, **provenance** |
| `PAID_TO_LOBBY` | amount, filing date, traceability flag, **provenance** |
| `WON_CONTRACT` | amount, agency, NAICS code, award ID, recipient_uei, match_confidence |
| `REPRESENTS` | FARA registration date, foreign principal country |

All edges carry a `provenance` field: `direct_disclosure` | `probable_match` | `connected_org` | `inferred_influence` | `sec_filing`.

---

## Repository Layout

```
backend/
  main.py              FastAPI entry point, startup, daily refresh scheduler
  config.py            Environment settings (.env)
  database.py          Async SQLAlchemy engine and session factory
  models/              ORM entities, relationship tables, Pydantic schemas
  routers/             Route handlers: graph, analysis, members, orgs, search, admin
  services/
    graph_service.py   NetworkX graph loader, ego graph, path-finding, shell corp scoring
    analysis_service.py  Influence scores, anomaly detection, voting correlation

data/
  pipeline.py          Master ingestion orchestrator (async, per-source flags)
  build_graph.py       Compiles all cache files into backend/graph_data.json
  ingestion/           Per-source fetch modules
    congress_api.py    Members, bills, committees
    fec_api.py         PAC filings, donors, disbursements
    lda_api.py         Lobbying registrations and filings
    govtrack_votes.py  Member voting records
    fara.py            FARA foreign agent registrations
    irs_990.py         ProPublica nonprofit explorer (dark money)
    usaspending.py     Federal contract awards
    ...
  cache/               Raw API response cache (gitignored)

frontend/src/
  App.jsx              Phase state machine, graph loading, ranking, trace logic
  components/
    FilterScreen.jsx   Phase 1 — entity/industry filters and spotlight cards
    SpotlightBar.jsx   Home screen pre-ranked entry points (7 spotlight cards)
    FlowOverview.jsx   Phase 2 — columnar flow layout
    Globe3D.jsx        Phase 2 — 3D sphere mode (Three.js)
    NetworkGraph.jsx   Phase 3 — D3 force-directed ego graph
    RepDetail.jsx      Phase 3 — right panel: stats, timeline, sections
    StoryTimeline.jsx  Chronological event feed with narrative connectors
    TraceBar.jsx       Money path trace overlay
    SearchPanel.jsx    Global entity search
  hooks/
    useGraphData.js    Search and graph query hooks

launcher.pyw           Windows GUI launcher (starts both processes, streams logs)
```

---

## Prerequisites

- Python 3.11+
- Node.js 18+
- PostgreSQL *(optional — falls back to `graph_data.json`, then mock data)*

---

## Setup

Normal user installs do not need API keys. The backend loads `backend/graph_data.json` on startup and can update it from a hosted snapshot.

For a packaged/user runtime, configure:

```env
LOBBYTRACE_SNAPSHOT_URL=https://your-domain.example/graph_data.json
LOBBYTRACE_AUTO_REFRESH_SNAPSHOT=true
LOBBYTRACE_ENABLE_LOCAL_INGESTION=false
```

For an admin/developer machine that runs ingestion locally, set `LOBBYTRACE_ENABLE_LOCAL_INGESTION=true` and add API keys in `backend/.env`.

**Backend**

```bash
cd backend
pip install -r requirements.txt
```

Create `backend/.env`:

```env
CONGRESS_API_KEY=your_key
FEC_API_KEY=your_key
LDA_API_KEY=your_key
GOVINFO_API_KEY=your_key
DATABASE_URL=postgresql+asyncpg://user:pass@localhost/lobbydb
```

Congress.gov, FEC, and GovInfo API keys are free. LDA filings are public without a key.

**Frontend**

```bash
cd frontend
npm install
```

---

## Running

```bash
# Backend
cd backend && uvicorn main:app --reload --port 8000

# Frontend (separate terminal)
cd frontend && npm run dev
```

| Endpoint | URL |
|---|---|
| Frontend | http://localhost:5173 |
| Backend API | http://localhost:8000 |
| Swagger docs | http://localhost:8000/docs |

On Windows, `launcher.pyw` starts both processes in a single GUI with a log viewer and one-click pipeline refresh.

---

## Data Pipeline

Normal user refreshes do not run this pipeline. They download a prebuilt
`graph_data.json` snapshot from `LOBBYTRACE_SNAPSHOT_URL`. Run the pipeline only
on your private admin/build machine, then publish the generated
`backend/graph_data.json` to your update host.

Run ingestion (takes 15–45 minutes depending on scope and network):

```bash
cd data

# Full run
python pipeline.py --congress=119 --fec-cycle=2026 --fec-committees=200 --votes-per-member=50

# Full run, skip slow XBRL financial data in SEC pass
python pipeline.py --no-sec-financials

# Individual sources (run standalone after a full core pass)
python pipeline.py --fara-only
python pipeline.py --usaspending-only
python pipeline.py --irs990-only
python pipeline.py --sec-edgar-only
python pipeline.py --irs527-only

# Skip heavy enrichment entirely
python pipeline.py --no-enrichment
```

Build the graph artifact:

```bash
python build_graph.py
```

Output is written to `backend/graph_data.json`. The backend loads this into memory on startup. A daily auto-refresh runs 24 hours after startup via a FastAPI background task, or can be triggered manually via `POST /admin/refresh`.

---

## API Reference

```
GET  /graph/full                     Paginated full graph (nodes + edges)
GET  /graph/node/{id}                Ego graph around a node (configurable hops)
GET  /graph/recent-connections       Most recently filed edges with full context
GET  /graph/follow-money             Top monetary edges ranked by amount
GET  /graph/stats                    Node and edge type counts
GET  /graph/shell-corps              Detected ownership chains with suspicion scores
GET  /graph/money-trail              Paths between two nodes (summary)
GET  /graph/money-trail-details      Paths with per-hop amounts, dates, weakest link

GET  /analysis/anomalies             Z-score donation spike detection (>2.5σ)
GET  /analysis/influence-scores      Composite influence scores (0–100)
GET  /analysis/voting-correlations   Pearson correlation: donations vs. vote alignment

GET  /members/                       Filter representatives by chamber, party, state
GET  /organizations/                 Filter organizations by industry or LLC flag
GET  /search/                        Full-text search across all active graph nodes

POST /admin/refresh                  Download latest snapshot, or local ingestion if enabled
POST /admin/refresh-local            Developer/admin pipeline refresh when explicitly enabled
GET  /admin/status                   Refresh state and live graph statistics
GET  /health                         App, graph, and source freshness check
```

---

## Frontend

The UI is a three-phase flow. Each phase is independently navigable — clicking any spotlight card on the home screen jumps directly to the focus view for that entity.

**Phase 1 — Filter**

Select entity categories (representatives, PACs, lobbyists, organizations, shell corps, bills, foreign principals, federal contracts) and optional industry/issue areas. The home screen includes a **Spotlight Bar** with seven pre-ranked entry points computed in a single pass over all edges: biggest influencer, top PAC-money recipient, most-lobbied representative, dark money trail, top active bills, lobbying ROI chain, and top foreign influence entity.

**Phase 2 — Overview**

The filtered graph rendered as a columnar flow layout or a Three.js 3D sphere. Displays up to 60 nodes ranked by a composite score (50% total money moved log-scaled, 30% weighted connection activity, 20% recency). A live search input narrows results within the ranked set. Selecting a node automatically shows only the relevant edge types for that entity type — no manual filter buttons.

**Phase 3 — Focus**

A D3 force-directed web centered on the selected node with all direct neighbors. The right panel shows:

- **Timeline** — all connections (donations, votes, lobbying, disclosures, contracts, foreign ties) in a single chronological feed. Votes are grouped by party/stance. PAC donors expand to show per-transaction breakdown. Narrative connectors surface when a donation precedes a bill vote from the same donor chain.
- **Sections** — the same data split into categorized sections (voting record, donors, bills, lobbying, contracts, FARA) as an alternative view.
- **Money path tracer** — click "Trace money path from this node", then click any second node to draw the multi-hop trail with per-hop amounts, total flow, and weakest link.

---

## Statistical Analysis

The backend runs three analyses over the in-memory graph:

**Influence scoring** — weighted composite per entity: 50% donation volume (log-scaled to compress outliers), 30% voting alignment with donor industries, 20% lobbying spend. Scores normalized 0–100.

**Anomaly detection** — z-score analysis per entity baseline. Flags donation spikes more than 2.5 standard deviations above an entity's own historical average, and sudden appearance patterns concentrated in election years.

**Voting correlation** — Pearson correlation between quarterly donation inflows by industry and subsequent vote alignment shifts. Surfaces cases where voting behavior statistically tracks funding sources.

---

## Roadmap

**Data**
- OpenSecrets live API (replace local file export with direct API calls)
- State-level lobbying — extend pipeline to state legislatures, governors, state PACs
- Multi-cycle comparison — structural graph diffs across election cycles

**Investigation tools**
- Timeline scrubber — filter the entire graph to a selected date window
- Advanced path finder — "find all paths from organization X to bill Y" ranked by total money
- Saved investigations — bookmark subgraphs, annotate nodes, shareable URLs

**Infrastructure**
- Production containerization (Docker) with automated pipeline scheduling
- Webhook alerts when new filings appear for tracked entities
- Nightly anomaly scan with surfaced findings
