# LobbyTrace

LobbyTrace is a graph-based application for analyzing relationships between organizations, lobbying firms, PACs, congressional representatives, and legislation.

The system ingests public political data, compiles it into a unified graph, and exposes that graph through a FastAPI backend and a React frontend.

## Architecture

- `backend/`: FastAPI application, graph services, API routes, and schemas
- `frontend/`: React and Vite client application
- `data/`: ingestion pipeline, graph build logic, and local cache artifacts

## Technology Stack

- Python
- FastAPI
- NetworkX
- React
- Vite

## Data Sources

LobbyTrace integrates data from the following sources:

- Congress.gov for member and bill data
- GovTrack for member voting records
- FEC for committee records, donations, and PAC transfers
- Senate LDA for registrations and lobbying filings
- OpenSecrets local exports for filing-level lobbying issues, named lobbyists, and exact bill references

## Repository Layout

```text
backend/
frontend/
data/
docs/
```

## Prerequisites

- Python 3.11 or later
- Node.js 18 or later
- npm

## Configuration

Set environment variables in `backend/.env`.

```env
CONGRESS_API_KEY=
FEC_API_KEY=
LDA_API_KEY=
GOVINFO_API_KEY=
```

## Installation

Backend:

```bash
cd backend
pip install -r requirements.txt
```

Frontend:

```bash
cd frontend
npm install
```

## Running The Application

Start the backend:

```bash
cd backend
uvicorn main:app --reload --port 8000
```

Start the frontend:

```bash
cd frontend
npm run dev
```

Default local endpoints:

- Frontend: `http://localhost:5173`
- Backend API: `http://localhost:8000`
- API documentation: `http://localhost:8000/docs`

## Data Pipeline

Run the ingestion pipeline:

```bash
cd data
python pipeline.py --congress=119 --fec-cycle=2026 --fec-committees=100 --votes-per-member=50
```

Compile the graph artifact:

```bash
python build_graph.py
```

The graph compiler writes the generated dataset to:

```text
backend/graph_data.json
```

This file is generated output and should not be treated as a source file.

## OpenSecrets Local Input

If the `Lobbyist info/` directory is present, `data/build_graph.py` will use the local OpenSecrets export to enrich the graph with additional lobbying metadata and exact filing-to-bill references.

Expected files include:

- `lob_lobbying.txt`
- `lob_issue.txt`
- `lob_bills.txt`
- `lob_lobbyist.txt`

These files are intentionally excluded from version control.

## API Endpoints

Primary graph endpoints:

- `GET /api/graph/full`
- `GET /api/graph/node/{node_id}`
- `GET /api/graph/recent-connections`
- `GET /api/graph/follow-money`
- `GET /api/graph/money-trail`
- `GET /api/graph/money-trail-details`
- `GET /api/graph/stats`

## Current Graph Model

The current graph build includes:

- donor to PAC contribution edges
- PAC transfer edges
- organization to lobbyist payment edges
- lobbyist to organization service edges
- representative to bill vote edges
- inferred and exact lobbying-to-bill edges
- historical bill nodes when referenced by source data outside the active live bill set

## Frontend Views

The frontend currently includes:

- category-based entry filtering
- flow overview for large graph inspection
- sphere overview as an alternate visualization
- focused neighborhood view for selected entities
- side-panel detail inspection for node relationships and source metadata

## Notes

- The frontend loads graph data in paged requests to stay within backend API limits.
- The OpenSecrets local export currently supplements live data with historical filing references where available.
- `backend/graph_data.json` is generated locally and is not committed.
