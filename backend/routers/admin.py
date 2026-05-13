"""
Admin endpoints for refreshing graph data without restarting the server.

Normal installs refresh by downloading a published graph_data.json snapshot.
Local ingestion is still available for admin/developer machines, but only when
explicitly enabled with LOBBYTRACE_ENABLE_LOCAL_INGESTION=true.
"""
import asyncio
import json
import os
import sys
import time
from pathlib import Path

import httpx
from fastapi import APIRouter, HTTPException

from config import settings
from logger import log
from services import graph_service

router = APIRouter(prefix="/admin", tags=["admin"])

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
BACKEND_DIR = Path(__file__).resolve().parent.parent
GRAPH_DATA_PATH = BACKEND_DIR / "graph_data.json"

_refresh_state: dict = {
    "running": False,
    "last_run_at": None,
    "last_run_status": None,
    "last_error": None,
    "graph_stats": {},
    "mode": "snapshot",
}


def _python() -> str:
    return sys.executable


def _load_graph_file() -> dict:
    with open(GRAPH_DATA_PATH, encoding="utf-8") as file_obj:
        return json.load(file_obj)


def _validate_graph_data(data: dict) -> None:
    if not isinstance(data, dict):
        raise ValueError("snapshot must be a JSON object")
    if not isinstance(data.get("nodes"), list) or not isinstance(data.get("edges"), list):
        raise ValueError("snapshot must contain nodes and edges arrays")


def _hot_reload_graph(data: dict) -> dict[str, int]:
    graph_service.load_graph_from_data(data["nodes"], data["edges"])
    g = graph_service.get_graph()
    stats = {
        "nodes": g.number_of_nodes(),
        "edges": g.number_of_edges(),
    }
    log.info("Graph hot-reloaded: %s", stats)
    return stats


async def _download_snapshot_and_reload() -> None:
    _refresh_state["running"] = True
    _refresh_state["last_error"] = None
    _refresh_state["mode"] = "snapshot"
    start = time.time()

    try:
        if not settings.lobbytrace_snapshot_url:
            raise RuntimeError(
                "LOBBYTRACE_SNAPSHOT_URL is not configured. Ship backend/graph_data.json "
                "with the app or set LOBBYTRACE_SNAPSHOT_URL to a published snapshot."
            )

        async with httpx.AsyncClient(timeout=120, follow_redirects=True) as client:
            response = await client.get(settings.lobbytrace_snapshot_url)
            response.raise_for_status()
            data = response.json()

        _validate_graph_data(data)
        tmp_path = GRAPH_DATA_PATH.with_suffix(".json.tmp")
        tmp_path.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
        tmp_path.replace(GRAPH_DATA_PATH)
        stats = _hot_reload_graph(data)

        elapsed = round(time.time() - start, 1)
        _refresh_state.update({
            "last_run_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "last_run_status": "ok",
            "graph_stats": stats,
            "elapsed_seconds": elapsed,
        })

    except Exception as exc:
        _refresh_state["last_error"] = str(exc)
        _refresh_state["last_run_status"] = "error"
        log.error("Snapshot refresh failed: %s", exc)
    finally:
        _refresh_state["running"] = False


async def _run_pipeline_and_rebuild(
    congress: int,
    fec_cycle: int,
    fec_committees: int,
    votes_per_member: int,
) -> None:
    _refresh_state["running"] = True
    _refresh_state["last_error"] = None
    _refresh_state["mode"] = "local_ingestion"
    start = time.time()

    try:
        if not settings.lobbytrace_enable_local_ingestion:
            raise RuntimeError(
                "Local ingestion is disabled. Set LOBBYTRACE_ENABLE_LOCAL_INGESTION=true "
                "only on an admin/developer machine with API keys."
            )

        env = {**os.environ}

        pipeline_cmd = [
            _python(), str(DATA_DIR / "pipeline.py"),
            f"--congress={congress}",
            f"--fec-cycle={fec_cycle}",
            f"--fec-committees={fec_committees}",
            f"--votes-per-member={votes_per_member}",
        ]
        proc = await asyncio.create_subprocess_exec(
            *pipeline_cmd,
            cwd=str(DATA_DIR),
            env=env,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        stdout, _ = await proc.communicate()
        output = stdout.decode(errors="replace")
        if proc.returncode != 0:
            raise RuntimeError(f"pipeline.py failed (exit {proc.returncode}):\n{output[-2000:]}")
        log.info("pipeline.py completed")

        build_cmd = [_python(), str(DATA_DIR / "build_graph.py")]
        proc2 = await asyncio.create_subprocess_exec(
            *build_cmd,
            cwd=str(DATA_DIR),
            env=env,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        stdout2, _ = await proc2.communicate()
        output2 = stdout2.decode(errors="replace")
        if proc2.returncode != 0:
            raise RuntimeError(f"build_graph.py failed (exit {proc2.returncode}):\n{output2[-2000:]}")
        log.info("build_graph.py completed")

        if GRAPH_DATA_PATH.exists():
            data = _load_graph_file()
            _validate_graph_data(data)
            stats = _hot_reload_graph(data)
        else:
            stats = {}

        elapsed = round(time.time() - start, 1)
        _refresh_state.update({
            "last_run_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "last_run_status": "ok",
            "graph_stats": stats,
            "elapsed_seconds": elapsed,
        })

    except Exception as exc:
        _refresh_state["last_error"] = str(exc)
        _refresh_state["last_run_status"] = "error"
        log.error("Refresh failed: %s", exc)
    finally:
        _refresh_state["running"] = False


@router.post("/refresh")
async def trigger_refresh(
    congress: int = 119,
    fec_cycle: int = 2026,
    fec_committees: int = 100,
    votes_per_member: int = 50,
    wait: bool = False,
):
    """
    Trigger a data refresh. Normal installs download the latest published
    graph snapshot. Developer/admin installs can opt into local ingestion.
    """
    if _refresh_state["running"]:
        raise HTTPException(status_code=409, detail="A refresh is already in progress.")

    if settings.lobbytrace_enable_local_ingestion:
        coro = _run_pipeline_and_rebuild(congress, fec_cycle, fec_committees, votes_per_member)
    else:
        coro = _download_snapshot_and_reload()

    if wait:
        await coro
        return {"status": "done", **_refresh_state}

    asyncio.get_event_loop().create_task(coro)
    return {"status": "started", "message": "Refresh running in background. Poll /admin/status for progress."}


@router.post("/refresh-local")
async def trigger_local_ingestion_refresh(
    congress: int = 119,
    fec_cycle: int = 2026,
    fec_committees: int = 100,
    votes_per_member: int = 50,
    wait: bool = False,
):
    """Run the API-key ingestion pipeline when explicitly enabled."""
    if _refresh_state["running"]:
        raise HTTPException(status_code=409, detail="A refresh is already in progress.")
    if not settings.lobbytrace_enable_local_ingestion:
        raise HTTPException(
            status_code=403,
            detail="Local ingestion is disabled. Set LOBBYTRACE_ENABLE_LOCAL_INGESTION=true on an admin machine.",
        )

    coro = _run_pipeline_and_rebuild(congress, fec_cycle, fec_committees, votes_per_member)
    if wait:
        await coro
        return {"status": "done", **_refresh_state}

    asyncio.get_event_loop().create_task(coro)
    return {"status": "started", "message": "Local ingestion refresh running in background."}


@router.get("/status")
async def refresh_status():
    """Current refresh state and graph stats."""
    g = graph_service.get_graph()
    live_stats = {
        "nodes": g.number_of_nodes(),
        "edges": g.number_of_edges(),
    }
    return {
        **_refresh_state,
        "snapshot_configured": bool(settings.lobbytrace_snapshot_url),
        "local_ingestion_enabled": settings.lobbytrace_enable_local_ingestion,
        "live_graph": live_stats,
    }
