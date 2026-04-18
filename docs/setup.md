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
3. Without a key, `DEMO_KEY` is used (40 req/hour)

### Senate LDA

No key required. Public API at https://lda.senate.gov/api/v1/

---

## Data Ingestion

Run the pipeline to populate the database with real data:

```bash
cd data
python pipeline.py --congress-only   # Pull members + bills only
python pipeline.py --fec-only        # Pull PACs + donations only
python pipeline.py --lda-only        # Pull lobbyist registrations only
python pipeline.py                   # Pull everything (slow on first run)
```

Cache files are written to `data/cache/` as JSON. Review before loading.

After ingestion, restart the backend so the NetworkX graph reloads from the DB.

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
│   │   ├── entities.py      SQLAlchemy ORM models (5 node types)
│   │   ├── relationships.py SQLAlchemy ORM models (5 edge types)
│   │   └── schemas.py       Pydantic API schemas
│   ├── routers/             FastAPI route handlers
│   └── services/
│       ├── graph_service.py NetworkX operations
│       └── analysis_service.py Statistical analysis
├── data/
│   ├── ingestion/
│   │   ├── congress_api.py  Congress.gov v3 client
│   │   ├── fec_api.py       FEC API client
│   │   ├── lda_api.py       Senate LDA client
│   │   └── entity_resolution.py Cross-source deduplication
│   └── pipeline.py          Unified ingestion runner
├── frontend/
│   ├── src/
│   │   ├── App.jsx          Root layout + view routing
│   │   ├── components/
│   │   │   ├── NetworkGraph.jsx  D3 force graph
│   │   │   ├── Sidebar.jsx       Entity detail panel
│   │   │   ├── FilterPanel.jsx   Left filter controls
│   │   │   ├── SearchPanel.jsx   Header search
│   │   │   ├── Dashboard.jsx     Trend analysis view
│   │   │   ├── TrendCharts.jsx   Recharts components
│   │   │   └── ShellCorpTrace.jsx Shell corp chain view
│   │   ├── data/mockData.js  Development mock data
│   │   └── hooks/
│   │       └── useGraphData.js  Data fetching hooks
│   └── vite.config.js
└── docs/
    ├── setup.md  (this file)
    └── api.md
```
