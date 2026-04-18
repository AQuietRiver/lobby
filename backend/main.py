"""
LobbyTrace FastAPI application entry point.
Prefers rebuilding the in-memory graph from PostgreSQL, with legacy file/mock
fallbacks to keep local development resilient.
"""
import asyncio
import json
import pathlib
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from config import settings
from database import AsyncSessionLocal, engine
from mock_data import MOCK_EDGES, MOCK_NODES
from routers import analysis, graph, members, organizations, search
from routers.admin import router as admin_router, refresh_status, trigger_refresh
from services.graph_service import load_graph_from_data, load_graph_from_db

GRAPH_DATA_PATH = pathlib.Path(__file__).parent / "graph_data.json"
SOURCE_STATUS_PATH = pathlib.Path(__file__).parent.parent / "data" / "logs" / "source_status.json"


@asynccontextmanager
async def lifespan(app: FastAPI):
    loaded = False

    try:
        counts = await load_graph_from_db(AsyncSessionLocal)
        if sum(counts.values()) > 0:
            print(f"[startup] Loaded graph from PostgreSQL: {counts}")
            loaded = True
    except Exception as exc:
        print(f"[startup] DB graph load failed, falling back: {exc}")

    if not loaded and GRAPH_DATA_PATH.exists():
        with open(GRAPH_DATA_PATH, encoding="utf-8") as file_obj:
            graph_data = json.load(file_obj)
        load_graph_from_data(graph_data["nodes"], graph_data["edges"])
        print(f"[startup] Loaded graph from graph_data.json: {len(graph_data['nodes'])} nodes, {len(graph_data['edges'])} edges")
        loaded = True

    if not loaded:
        load_graph_from_data(MOCK_NODES, MOCK_EDGES)
        print("[startup] Using mock data")

    # Schedule daily auto-refresh (runs 24 h after startup, then every 24 h)
    async def _daily_refresh_loop():
        from routers.admin import _run_pipeline_and_rebuild
        while True:
            await asyncio.sleep(24 * 3600)
            print("[scheduler] Starting daily data refresh...")
            await _run_pipeline_and_rebuild(
                congress=119, fec_cycle=2026, fec_committees=100, votes_per_member=50
            )

    refresh_task = asyncio.create_task(_daily_refresh_loop())

    yield

    refresh_task.cancel()
    try:
        await refresh_task
    except asyncio.CancelledError:
        pass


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
app.include_router(admin_router)


@app.get("/health")
async def health():
    db_ok = False
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False

    source_status = {}
    if SOURCE_STATUS_PATH.exists():
        try:
            source_status = json.loads(SOURCE_STATUS_PATH.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            source_status = {}

    return {
        "status": "ok" if db_ok else "degraded",
        "version": "0.1.0",
        "database": {"connected": db_ok},
        "sources": {
            "unitedstates_legislators": source_status.get("unitedstates_legislators"),
            "house_disclosures": source_status.get("house_disclosures"),
            "govinfo_reports": source_status.get("govinfo_reports"),
        },
    }


@app.post("/refresh")
async def refresh_compat_post(
    congress: int = 119,
    fec_cycle: int = 2026,
    fec_committees: int = 100,
    votes_per_member: int = 50,
    wait: bool = False,
):
    return await trigger_refresh(
        congress=congress,
        fec_cycle=fec_cycle,
        fec_committees=fec_committees,
        votes_per_member=votes_per_member,
        wait=wait,
    )


@app.get("/refresh")
async def refresh_compat_get():
    return await refresh_status()


@app.post("/refresh-data")
async def refresh_data_compat(
    congress: int = 119,
    fec_cycle: int = 2026,
    fec_committees: int = 100,
    votes_per_member: int = 50,
    wait: bool = False,
):
    return await trigger_refresh(
        congress=congress,
        fec_cycle=fec_cycle,
        fec_committees=fec_committees,
        votes_per_member=votes_per_member,
        wait=wait,
    )


@app.get("/refresh-data")
async def refresh_data_status_compat():
    return await refresh_status()
