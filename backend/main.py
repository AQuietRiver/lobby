"""
LobbyTrace FastAPI application entry point.
Prefers rebuilding the in-memory graph from PostgreSQL, with legacy file/mock
fallbacks to keep local development resilient.
"""
import asyncio
import json
import os
import pathlib
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from sqlalchemy import text

from config import settings
from database import AsyncSessionLocal, engine
from logger import log
from mock_data import MOCK_EDGES, MOCK_NODES
from routers import analysis, graph, members, organizations, search
from routers.admin import router as admin_router, refresh_status, trigger_refresh
from services.graph_service import get_graph_stats, load_graph_from_data, load_graph_from_db

GRAPH_DATA_PATH = pathlib.Path(__file__).parent / "graph_data.json"
SOURCE_STATUS_PATH = pathlib.Path(__file__).parent.parent / "data" / "logs" / "source_status.json"

limiter = Limiter(key_func=get_remote_address, default_limits=["120/minute"])
_DB_STARTUP_RETRIES = int(os.environ.get("LOBBYTRACE_DB_STARTUP_RETRIES", "12"))
_DB_STARTUP_RETRY_DELAY_SECONDS = int(os.environ.get("LOBBYTRACE_DB_STARTUP_RETRY_DELAY_SECONDS", "5"))
_SKIP_DB_STARTUP = os.environ.get("LOBBYTRACE_SKIP_DB", "").lower() in {"1", "true", "yes"}


def _load_graph_file() -> dict | None:
    if not GRAPH_DATA_PATH.exists():
        return None
    with open(GRAPH_DATA_PATH, encoding="utf-8") as file_obj:
        return json.load(file_obj)


def _has_file_only_enrichment(graph_data: dict, db_stats: dict) -> bool:
    file_types = {node.get("type") for node in graph_data.get("nodes", [])}
    db_types = set((db_stats.get("node_types") or {}).keys())
    enrichment_types = {"contract", "foreign_principal"}
    return bool((file_types & enrichment_types) - db_types)


async def _try_load_graph_from_db_with_retries() -> tuple[dict[str, int] | None, Exception | None]:
    if _SKIP_DB_STARTUP:
        log.info("Skipping PostgreSQL graph load because LOBBYTRACE_SKIP_DB is enabled")
        return None, None

    last_exc: Exception | None = None
    for attempt in range(1, _DB_STARTUP_RETRIES + 1):
        try:
            counts = await load_graph_from_db(AsyncSessionLocal)
            return counts, None
        except Exception as exc:
            last_exc = exc
            if attempt < _DB_STARTUP_RETRIES:
                log.warning(
                    "DB graph load attempt %d/%d failed; retrying in %ss: %s",
                    attempt,
                    _DB_STARTUP_RETRIES,
                    _DB_STARTUP_RETRY_DELAY_SECONDS,
                    exc,
                )
                await asyncio.sleep(_DB_STARTUP_RETRY_DELAY_SECONDS)
    return None, last_exc


@asynccontextmanager
async def lifespan(app: FastAPI):
    loaded = False

    counts, db_exc = await _try_load_graph_from_db_with_retries()
    if counts is not None:
        if sum(counts.values()) > 0:
            db_stats = get_graph_stats()
            graph_data = _load_graph_file()
            if graph_data and _has_file_only_enrichment(graph_data, db_stats):
                load_graph_from_data(graph_data["nodes"], graph_data["edges"])
                log.info(
                    "Loaded enriched graph_data.json over DB graph: %d nodes, %d edges",
                    len(graph_data["nodes"]), len(graph_data["edges"]),
                )
            else:
                log.info("Loaded graph from PostgreSQL: %s", counts)
            loaded = True
    elif db_exc is not None:
        log.warning("DB graph load failed, falling back: %s", db_exc)

    if not loaded:
        graph_data = _load_graph_file()
        if graph_data:
            load_graph_from_data(graph_data["nodes"], graph_data["edges"])
            log.info(
                "Loaded graph from graph_data.json: %d nodes, %d edges",
                len(graph_data["nodes"]), len(graph_data["edges"]),
            )
            loaded = True

    if not loaded:
        load_graph_from_data(MOCK_NODES, MOCK_EDGES)
        log.warning("No graph data found — using mock data")

    # Schedule daily snapshot refresh for packaged installs.
    async def _daily_refresh_loop():
        from routers.admin import _download_snapshot_and_reload, _run_pipeline_and_rebuild
        while True:
            await asyncio.sleep(24 * 3600)
            if settings.lobbytrace_enable_local_ingestion:
                log.info("Starting scheduled local ingestion refresh")
                await _run_pipeline_and_rebuild(
                    congress=119, fec_cycle=2026, fec_committees=100, votes_per_member=50
                )
            elif settings.lobbytrace_auto_refresh_snapshot and settings.lobbytrace_snapshot_url:
                log.info("Starting scheduled snapshot refresh")
                await _download_snapshot_and_reload()

    refresh_task = None
    if settings.lobbytrace_enable_local_ingestion or (
        settings.lobbytrace_auto_refresh_snapshot and settings.lobbytrace_snapshot_url
    ):
        refresh_task = asyncio.create_task(_daily_refresh_loop())

    yield

    if refresh_task:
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

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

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

    # Graph data freshness: mtime of graph_data.json
    graph_updated_at = None
    if GRAPH_DATA_PATH.exists():
        import datetime
        mtime = GRAPH_DATA_PATH.stat().st_mtime
        graph_updated_at = datetime.datetime.utcfromtimestamp(mtime).strftime("%Y-%m-%dT%H:%M:%SZ")

    stats = get_graph_stats()

    app_ok = db_ok or stats.get("node_count", 0) > 0

    return {
        "status": "ok" if app_ok else "degraded",
        "version": "0.1.0",
        "database": {"connected": db_ok},
        "graph": {
            "updated_at": graph_updated_at,
            "nodes": stats.get("node_count", 0),
            "edges": stats.get("edge_count", 0),
        },
        "data": {
            "snapshot_configured": bool(settings.lobbytrace_snapshot_url),
            "local_ingestion_enabled": settings.lobbytrace_enable_local_ingestion,
        },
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
