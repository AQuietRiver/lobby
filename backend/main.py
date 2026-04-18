"""
LobbyTrace FastAPI application entry point.
Loads the in-memory NetworkX graph from mock data on startup;
swap load_graph_from_data() for a DB-backed loader once ingestion is wired.
"""
import json
import pathlib
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from config import settings
from database import engine
from mock_data import MOCK_EDGES, MOCK_NODES
from routers import analysis, graph, members, organizations, search
from services.graph_service import load_graph_from_data

GRAPH_DATA_PATH = pathlib.Path(__file__).parent / "graph_data.json"


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Use real graph data if the pipeline has been run, otherwise fall back to mock
    if GRAPH_DATA_PATH.exists():
        with open(GRAPH_DATA_PATH) as f:
            gd = json.load(f)
        load_graph_from_data(gd["nodes"], gd["edges"])
        print(f"[startup] Loaded real graph: {len(gd['nodes'])} nodes, {len(gd['edges'])} edges")
    else:
        load_graph_from_data(MOCK_NODES, MOCK_EDGES)
        print("[startup] Using mock data (run data/build_graph.py to load real data)")
    yield
    # Cleanup (close DB pool, etc.) would go here


app = FastAPI(
    title="LobbyTrace API",
    description="Political influence tracker: lobbyists, shell companies, donations, and voting records.",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(graph.router)
app.include_router(members.router)
app.include_router(organizations.router)
app.include_router(analysis.router)
app.include_router(search.router)


@app.get("/health")
async def health():
    db_ok = False
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False

    cache_dir = pathlib.Path(__file__).parent.parent / "data" / "cache"
    latest_cache = max(cache_dir.glob("*.json"), key=lambda path: path.stat().st_mtime, default=None)
    latest_log = max(cache_dir.glob("*.log"), key=lambda path: path.stat().st_mtime, default=None)

    return {
        "status": "ok" if db_ok else "degraded",
        "version": "0.1.0",
        "database": {"connected": db_ok},
        "ingestion": {
            "latest_cache": latest_cache.name if latest_cache else None,
            "latest_cache_mtime": latest_cache.stat().st_mtime if latest_cache else None,
            "latest_log": latest_log.name if latest_log else None,
            "latest_log_mtime": latest_log.stat().st_mtime if latest_log else None,
        },
    }
