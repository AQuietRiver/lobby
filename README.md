# LobbyTrace

Political influence tracker mapping financial relationships between lobbyists, shell companies, PAC donations, and congressional voting records — powered by live data from Congress.gov, FEC, Senate LDA, and GovTrack.

## Quick Start

**Double-click `start.bat`** — the launcher GUI opens, kills any stale localhost processes, starts backend + frontend, and opens the browser automatically.

Or manually:

```bash
# Backend
cd backend && pip install -r requirements.txt
uvicorn main:app --reload --port 8000

# Frontend
cd frontend && npm install && npm run dev
```

Open http://localhost:5173

## Launcher GUI

`launcher.pyw` is a Tkinter desktop app that manages the full stack:

- **Status dots** — live backend / frontend health indicators
- **Open Browser** — opens http://localhost:5173
- **Restart** — kills ports 8000 & 5173, restarts both services cleanly
- **Refresh Data** — triggers a full live data pipeline run and hot-reloads the graph without restarting the server; polls `/admin/status` and shows node/edge counts when done

## Features

- **Force-directed graph** — D3.js network of lobbyists, orgs, PACs, representatives, and bills
- **Shell corp chains** — detect and trace multi-hop LLC ownership up to 5 degrees
- **Money trail** — follow donations through intermediary entities to final recipients
- **Vote edges** — representatives linked to bills they voted for/against (live 2025–2026 data)
- **PAC disbursements** — Schedule B transfers from PACs to candidates and other committees
- **Trend analysis** — donation timeline, voting correlations, anomaly detection
- **Influence scores** — weighted composite of donations, vote alignment, and lobbying spend
- **Live data refresh** — `POST /admin/refresh` re-runs the full pipeline and hot-reloads in-memory graph

## Data Sources

| Source | Data | API |
|---|---|---|
| Congress.gov | Members, bills by type (HR/S/HRes/SRes/HJRes/SJRes) | `CONGRESS_API_KEY` |
| FEC | Super PACs, hybrid PACs, itemized donations (Sched A), disbursements to candidates (Sched B) | `FEC_API_KEY` |
| Senate LDA | Lobbyist registrations, quarterly lobbying filings (2024–2025) | `LDA_API_KEY` |
| GovTrack | Per-member voting records for the 119th Congress (2025–2026) | free, no key |

## Graph Stats (after a full pipeline run)

| | Count |
|---|---|
| Nodes | ~1,745 |
| Edges | ~3,441 |
| Vote edges (VOTED_FOR / VOTED_AGAINST) | ~2,864 |
| PAC transfer edges (DONATED_TO) | ~577 |
| Representatives | 250 (current members) |
| Bills | 700+ across all types |
| PAC committees | 150 |

## Data Pipeline

```bash
# Full refresh (119th Congress, 2026 FEC cycle)
cd data
python pipeline.py --congress=119 --fec-cycle=2026 --fec-committees=100 --votes-per-member=50

# Then rebuild graph_data.json
python build_graph.py
```

Or via the API (hot-reloads without server restart):

```bash
curl -X POST http://localhost:8000/admin/refresh
curl http://localhost:8000/admin/status   # poll for progress
```

The backend auto-refreshes data every 24 hours when running.

### Pipeline flags

| Flag | Default | Description |
|---|---|---|
| `--congress` | 119 | Congress session number |
| `--fec-cycle` | 2026 | FEC election cycle year |
| `--fec-committees` | 100 | Number of PAC committees to pull |
| `--votes-per-member` | 50 | Recent votes to fetch per member |
| `--congress-only` | — | Skip FEC and LDA |
| `--fec-only` | — | Skip Congress and LDA |
| `--lda-only` | — | Skip Congress and FEC |

## API Keys

Set these in `backend/.env`:

```env
CONGRESS_API_KEY=...   # https://api.congress.gov/sign-up/
FEC_API_KEY=...        # https://api.open.fec.gov/developers/
LDA_API_KEY=...        # https://lda.senate.gov/api/v1/
GOVINFO_API_KEY=...    # https://api.govinfo.gov/ (optional)
```

GovTrack requires no API key.

## See Also

- [docs/setup.md](docs/setup.md) — Full setup, DB config, API key registration
- [docs/api.md](docs/api.md) — API reference
- Backend Swagger UI: http://localhost:8000/docs
