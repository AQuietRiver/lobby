# LobbyTrace — Setup Guide

## Prerequisites

- Python 3.11+
- Node.js 18+
- PostgreSQL 15+ (optional for development — mock data works without it)

---

## Quick Start (Mock Data — No DB Required)

The frontend ships with full mock data so the visualization works immediately.

### 1. Backend

```bash
cd backend
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# Copy and configure environment
cp .env.example .env
# Edit .env — at minimum set DATABASE_URL if using PostgreSQL

uvicorn main:app --reload --port 8000
```

Backend is live at http://localhost:8000  
API docs at http://localhost:8000/docs

### 2. Frontend

```bash
cd frontend
npm install
npm run dev
```

Frontend is live at http://localhost:5173

The Vite dev server proxies `/api/*` to `localhost:8000`.

---

## Full Setup with PostgreSQL

### Create the database

```sql
CREATE DATABASE lobbytrace;
CREATE USER lobbytrace WITH PASSWORD 'yourpassword';
GRANT ALL PRIVILEGES ON DATABASE lobbytrace TO lobbytrace;
```

### Update .env

```
DATABASE_URL=postgresql+asyncpg://lobbytrace:yourpassword@localhost:5432/lobbytrace
```

### Create tables

```bash
cd backend
python -c "import asyncio; from database import create_tables; asyncio.run(create_tables())"
```

---

## API Keys

### Congress.gov

1. Register at https://api.congress.gov/sign-up/
2. Set `CONGRESS_API_KEY` in `backend/.env`

### FEC API

1. Register at https://api.open.fec.gov/developers/
2. Set `FEC_API_KEY` in `backend/.env`
3. Without a key, `DEMO_KEY` is used (40 req/hour, suitable for testing only)

### Senate LDA

No key required. Public API at https://lda.senate.gov/api/v1/

### GovInfo

1. Register at https://api.govinfo.gov/docs
2. Set `GOVINFO_API_KEY` in `backend/.env`

### SEC EDGAR

No key required. SEC policy requires a descriptive **User-Agent** header.

Set `SEC_USER_AGENT` in `backend/.env`:

```
SEC_USER_AGENT=YourApp/1.0 (your@email.com)
```

If unset, a default value is used. The SEC will block requests with generic User-Agents
(e.g. `python-httpx`), so setting this to something identifiable is strongly recommended.

Endpoints used:
- `https://www.sec.gov/files/company_tickers.json` — company name/CIK/ticker index
- `https://data.sec.gov/submissions/CIK{cik}.json` — company info and filing history
- `https://data.sec.gov/api/xbrl/companyconcept/...` — XBRL financial facts

### IRS Form 990 (ProPublica Nonprofit Explorer)

No key required. Public API at https://projects.propublica.org/nonprofits/api/v2/

### IRS Form 8871/8872 (527 Political Organizations)

No key required. Bulk data published at https://forms.irs.gov/app/pod/

### USASpending.gov

No key required. Public API at https://api.usaspending.gov/api/v2/

### FARA

No key required. Bulk ZIP files at https://efile.fara.gov/bulk/zip/

### OpenSecrets (optional, local export only)

Place export files in `opensecrets/Lobbyist info/`:
- `lob_bills.txt`
- `lob_issue.txt`
- `lob_lobbying.txt`
- `lob_lobbyist.txt`

Live API support (via `OPENSECRETS_API_KEY`) is not yet active but the code is
structured to support it in a future pass.

---

## Environment Variables Reference

Set these in `backend/.env`:

```env
# Required for full functionality
CONGRESS_API_KEY=your_congress_key
FEC_API_KEY=your_fec_key
GOVINFO_API_KEY=your_govinfo_key

# Recommended
SEC_USER_AGENT=LobbyTrace/1.0 (your@email.com)

# Optional
LDA_API_KEY=your_lda_key          # LDA works without a key; token gives higher rate limits
OPENSECRETS_API_KEY=               # reserved for future live API mode
DATABASE_URL=postgresql+asyncpg://user:pass@localhost/lobbytrace

# Development
DEBUG=true
CORS_ORIGINS=http://localhost:5173
```

---

## Data Sources

| Source | Data | Access | Key Required |
|---|---|---|---|
| FEC | PAC filings, donor contributions, committee transfers | Public API | Optional (DEMO_KEY otherwise) |
| Senate LDA | Lobbying registrations, issues, spending, bill targets | Public API | No |
| Congress.gov | Members, bills, committee memberships | Public API | Yes (free) |
| GovTrack | Member voting records | Public API | No |
| GovInfo | Congressional reports | Public API | Yes (free) |
| House.gov | Financial disclosures (PDF-linked) | Public scrape | No |
| **SEC EDGAR** | Company financials, CIK, SIC, tickers, 10-K/10-Q metadata | Public API | No (User-Agent required) |
| **IRS 8871/8872** | 527 political org registrations, contributions, expenditures | Public bulk CSV | No |
| IRS Form 990 | Nonprofit financials (via ProPublica) | Public API | No |
| FARA | Foreign agent registrations | Bulk CSV | No |
| USASpending.gov | Federal contracts and grant awards | Public API | No |
| OpenSecrets | Named lobbyists, exact bill references | Local export | N/A |

---

## Data Ingestion

Run the pipeline to populate the cache with real data:

```bash
cd data

# Full pipeline (all sources)
python pipeline.py

# Full pipeline with expanded settings
python pipeline.py \
  --congress=119 \
  --fec-cycle=2026 \
  --fec-committees=200 \
  --fec-committees-donations=50 \
  --fec-min-donation=200 \
  --votes-per-member=50 \
  --lda-years 2022 2023 2024 2025

# Core sources only
python pipeline.py --congress-only
python pipeline.py --fec-only
python pipeline.py --lda-only

# Enrichment sources (standalone, load LDA/FEC from latest cache)
python pipeline.py --fara-only
python pipeline.py --irs990-only
python pipeline.py --usaspending-only
python pipeline.py --sec-edgar-only
python pipeline.py --irs527-only

# Skip slow enrichment sources
python pipeline.py --no-enrichment
python pipeline.py --no-sec-edgar --no-irs527

# Skip XBRL financial data in SEC pass (faster, still gets CIK/SIC/tickers)
python pipeline.py --sec-edgar-only --no-sec-financials
```

### Pipeline flags reference

| Flag | Default | Description |
|---|---|---|
| `--congress` | 119 | Congress session number |
| `--fec-cycle` | 2026 | FEC election cycle year |
| `--fec-committees` | 200 | Total PAC committees to fetch |
| `--fec-committees-donations` | 50 | Committees to pull itemized donations for |
| `--fec-committees-transfers` | 100 | Committees to pull transfer records for |
| `--fec-min-donation` | 200 | Minimum itemized FEC donation amount |
| `--fec-donation-pages` | 3 | Pagination depth for FEC Schedule A |
| `--votes-per-member` | 50 | GovTrack votes to pull per member |
| `--lda-years` | 2022–2025 | Calendar years to pull LDA filings for |
| `--lda-filings-per-year` | 2000 | Max LDA filings per year |
| `--fara-limit` | 500 | Max FARA registrants |
| `--usaspending-limit` | 20 | USASpending awards per org/category/page |
| `--usaspending-pages` | 3 | USASpending pages per query |
| `--usaspending-start-date` | — | Filter USASpending awards from YYYY-MM-DD |
| `--irs527-years` | last 3 years | IRS 527 calendar years to fetch |
| `--irs527-min-amount` | 200 | Minimum 527 contribution/expenditure amount |
| `--sec-threshold` | 0.82 | SEC EDGAR name match confidence threshold (0–1) |
| `--no-enrichment` | — | Skip all enrichment sources |
| `--no-sec-edgar` | — | Skip SEC EDGAR pass |
| `--no-irs527` | — | Skip IRS 527 pass |
| `--no-sec-financials` | — | Skip XBRL financial data in SEC pass |

### Build the graph artifact

After ingestion:

```bash
cd data
python build_graph.py
```

Output is written to `backend/graph_data.json`. The backend loads this into memory on startup.

---

## Switching from Mock to Live Data

In `frontend/.env.local`:

```
VITE_USE_MOCK=false
```

This switches all API calls from mock data to the FastAPI backend.

---

## Project Structure

```
lobby/
├── backend/
│   ├── main.py              FastAPI app entry
│   ├── config.py            Settings (reads .env)
│   ├── database.py          SQLAlchemy async engine
│   ├── mock_data.py         Development mock graph
│   ├── models/
│   │   ├── entities.py      SQLAlchemy ORM models
│   │   ├── relationships.py SQLAlchemy ORM models
│   │   └── schemas.py       Pydantic API schemas
│   ├── routers/             FastAPI route handlers
│   └── services/
│       ├── graph_service.py NetworkX operations
│       └── analysis_service.py Statistical analysis
├── data/
│   ├── pipeline.py          Master ingestion orchestrator
│   ├── build_graph.py       Compiles cache into backend/graph_data.json
│   └── ingestion/
│       ├── congress_api.py      Congress.gov v3 client
│       ├── fec_api.py           FEC API — PACs, donations, transfers (paginated)
│       ├── lda_api.py           Senate LDA — lobbying filings (multi-year, paginated)
│       ├── govtrack_votes.py    GovTrack member votes
│       ├── fara.py              FARA foreign agent registrations (bulk CSV)
│       ├── irs_990.py           ProPublica 990 nonprofit explorer (confidence-scored)
│       ├── irs_527.py           IRS 8871/8872 527 political org data (NEW)
│       ├── sec_edgar.py         SEC EDGAR company financials (NEW)
│       ├── usaspending.py       USASpending contracts/grants (UEI-aware)
│       └── entity_resolution.py Cross-source entity deduplication
├── opensecrets/             Local OpenSecrets export (not in repo)
└── frontend/
    └── src/
        ├── App.jsx
        └── components/
```

---

## Graph Data Model

### Node fields added by new sources

**SEC EDGAR enrichment** (applied to `organization` and `pac` nodes):
- `cik` — SEC CIK number
- `ticker` — primary exchange ticker symbol
- `tickers` — all tickers
- `sic_code` / `sic_description` — industry classification
- `total_assets`, `revenues`, `net_income` — latest annual XBRL facts
- `recent_sec_filings` — list of recent 10-K/10-Q metadata
- `source_sec_edgar: true`

**IRS 527 enrichment** (applied to `organization` nodes):
- `is_527: true`
- `irs_type: "527"`
- `dark_money: true`
- `disclosure_score` — lowered to 0.25 (527s do not disclose donors)
- `source_irs527: true`

### Edge provenance field

All edges now carry a `provenance` field classifying the reliability of the connection:

| Value | Meaning |
|---|---|
| `direct_disclosure` | Amount/party/date directly from an official filing |
| `probable_match` | Entity resolved with high name-similarity confidence |
| `connected_org` | Org affiliation from FEC connected-org field |
| `inferred_influence` | Lobbyist→rep inferred via committee/issue matching |
| `sec_filing` | Derived from SEC EDGAR structured data |

---

## Notes on New Sources

### SEC EDGAR

The pipeline downloads the SEC's full company/ticker/CIK index (~600 KB) once per run,
then matches LDA client and FEC committee names against it using normalized fuzzy scoring.
Matches at or above `--sec-threshold` (default 0.82) are fetched for full detail:
SIC code, tickers, recent 10-K/10-Q metadata, and optionally XBRL financial facts.

XBRL financial data (Assets, Revenues, NetIncomeLoss, StockholdersEquity) requires
~4 additional API calls per matched company and respects the SEC's 10 req/sec limit.
Skip with `--no-sec-financials` if you only need identifiers.

### IRS 8871/8872 (527 Political Orgs)

Attempts annual bulk CSV downloads from the IRS POD system for each requested year.
If bulk downloads are unavailable (the IRS POD system sometimes updates URLs), the
pipeline falls back to targeted search for known org names from LDA/FEC data.

Contribution and expenditure records with amounts ≥ `--irs527-min-amount` (default $200)
become DONATED_TO edges in the graph. 527 org nodes are flagged `dark_money: true` and
`disclosure_score: 0.25` because 527s are not required to disclose all donors.

### IRS Form 990 (improved)

The ProPublica search now returns up to 5 matches per org name (was 2), applies a
minimum name-similarity score, and stores `match_score` and `match_method` on each
record so the graph can distinguish high-confidence matches from fuzzy ones.

### FEC (expanded)

- `min_amount` lowered from $1,000 to $200 — captures more meaningful individual donors.
- Schedule A and B pagination enabled (up to 3 pages per committee by default).
- Committee pull expanded: now fetches Super PAC + Hybrid + Traditional + Party types.
- A new `fetch_independent_expenditures()` function is available for Schedule E data.

### LDA (expanded)

- Default year range: 2022–2025 (configurable with `--lda-years`).
- Pagination enabled: up to 10 pages per year (2,000 filings/year by default).
- `specific_bills` field now populated from filing activity records where bills are
  explicitly named — these yield higher-confidence bill edges than issue-area inference.

### USASpending (improved)

- Default awards per org increased from 10 to 20, pages from 1 to 3.
- When a prior run cache exists, known UEIs are extracted and used for identifier-based
  lookup (much more precise than name search).
- `extract_known_ueis()` helper available for downstream UEI-enriched queries.
