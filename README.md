# LobbyTrace

LobbyTrace is a graph-based political influence tracker for tracing relationships between organizations, lobbying firms, PACs, representatives, and bills.

The project combines live data from Congress.gov, the FEC, Senate LDA, GovTrack, and a local OpenSecrets lobbying export. The backend builds a unified graph artifact, and the frontend provides multiple ways to inspect that graph at overview and node-detail levels.

## Stack

- Backend: FastAPI, NetworkX
- Frontend: React, Vite
- Data build: Python pipeline plus graph compiler

## Core Capabilities

- Flow and network views for large-scale graph exploration
- Money tracing across donations, PAC transfers, and lobbying payments
- Representative to bill vote links
- Lobbyist and organization to bill links
- Side-panel inspection of node relationships and source metadata
- Search and focused neighborhood exploration

## Data Sources

| Source | Coverage |
|---|---|
| Congress.gov | Members and bills |
| GovTrack | Member vote records |
| FEC | Committee records, itemized donations, PAC transfers |
| Senate LDA | Registrations and lobbying filings |
| OpenSecrets local export | Filing-level lobbying issues, named lobbyists, and exact bill references |

## OpenSecrets Local Dataset

The graph builder can enrich lobbying records from a local OpenSecrets export stored in `Lobbyist info/`.

Expected files:

- `lob_lobbying.txt`
- `lob_issue.txt`
- `lob_bills.txt`
- `lob_lobbyist.txt`

This dataset is intentionally not committed to the repository. It is large, local-only input used during graph compilation.

## Running The App

Backend:

```bash
cd backend
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

Frontend:

```bash
cd frontend
npm install
npm run dev
```

Frontend default URL:

```text
http://localhost:5173
```

Backend API docs:

```text
http://localhost:8000/docs
```

## Building Data

Run the ingestion pipeline:

```bash
cd data
python pipeline.py --congress=119 --fec-cycle=2026 --fec-committees=100 --votes-per-member=50
```

Compile the graph artifact:

```bash
python build_graph.py
```

This writes:

```text
backend/graph_data.json
```

The current graph build includes:

- FEC Schedule A donor to PAC money edges
- PAC transfer edges from Schedule B data
- Organization to lobbyist payment flow edges
- Lobbyist and organization to bill links from both inferred and exact filing sources
- Historical bill nodes when OpenSecrets references bills outside the live Congress bill set

## Key Endpoints

- `GET /api/graph/full`
- `GET /api/graph/node/{node_id}`
- `GET /api/graph/recent-connections`
- `GET /api/graph/follow-money`
- `GET /api/graph/money-trail`
- `GET /api/graph/money-trail-details`
- `GET /api/graph/stats`

## Frontend Views

- Filter screen for category entry points
- Flow overview for lane-based large-scale graph reading
- Optional sphere view for 3D inspection
- Focused network view for node neighborhoods
- Side detail panel for connections, bills, OpenSecrets issue metadata, and named lobbyists

## Notes

- The frontend loads the graph in paged requests to stay within backend API limits.
- The OpenSecrets export currently contributes exact filing and bill evidence for historical lobbying records, especially from the 118th Congress data present in the local dump.
- `backend/graph_data.json` is generated output and is not committed.
