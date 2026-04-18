# LobbyTrace

Political influence tracker mapping financial relationships between lobbyists, shell companies, donations, and congressional voting records.

## Quick Start

```bash
# Backend (mock data, no DB needed)
cd backend && pip install -r requirements.txt
uvicorn main:app --reload --port 8000

# Frontend
cd frontend && npm install && npm run dev
```

Open http://localhost:5173

## Features

- **Force-directed graph** — D3.js network of lobbyists, orgs, PACs, representatives, and bills
- **Shell corp chains** — detect and trace multi-hop LLC ownership up to 5 degrees
- **Money trail** — follow donations through intermediary entities to final recipients
- **Trend analysis** — donation timeline, voting correlations, anomaly detection
- **Influence scores** — weighted composite of donations, vote alignment, and lobbying spend
- **Three data sources** — Congress.gov, FEC, Senate LDA (with unified entity resolution)

## See Also

- [docs/setup.md](docs/setup.md) — Full setup, DB config, API key registration
- [docs/api.md](docs/api.md) — API reference
- Backend runs at http://localhost:8000/docs (interactive Swagger UI)
