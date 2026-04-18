"""
Admin endpoints for triggering data refresh without restarting the server.
POST /admin/refresh — runs the ingestion pipeline + graph rebuild and hot-reloads the in-memory graph.
GET  /admin/status  — shows last refresh time and graph stats.
"""
import asyncio
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from fastapi import APIRouter, HTTPException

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
}


def _python() -> str:
    return sys.executable


async def _run_pipeline_and_rebuild(
    congress: int,
    fec_cycle: int,
    fec_committees: int,
    votes_per_member: int,
) -> None:
    _refresh_state["running"] = True
    _refresh_state["last_error"] = None
    start = time.time()

    try:
        env = {**os.environ}

        # Step 1: pipeline.py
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
        print("[admin/refresh] pipeline.py done")

        # Step 2: build_graph.py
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
        print("[admin/refresh] build_graph.py done")

        # Step 3: hot-reload graph from updated graph_data.json
        if GRAPH_DATA_PATH.exists():
            with open(GRAPH_DATA_PATH, encoding="utf-8") as f:
                data = json.load(f)
            graph_service.load_graph_from_data(data["nodes"], data["edges"])
            g = graph_service.get_graph()
            stats = {
                "nodes": g.number_of_nodes(),
                "edges": g.number_of_edges(),
            }
            print(f"[admin/refresh] Graph hot-reloaded: {stats}")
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
        print(f"[admin/refresh] ERROR: {exc}")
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
    Trigger a full data refresh. By default runs in the background and returns immediately.
    Set ?wait=true to block until complete (may take several minutes).
    """
    if _refresh_state["running"]:
        raise HTTPException(status_code=409, detail="A refresh is already in progress.")

    coro = _run_pipeline_and_rebuild(congress, fec_cycle, fec_committees, votes_per_member)

    if wait:
        await coro
        return {"status": "done", **_refresh_state}

    asyncio.get_event_loop().create_task(coro)
    return {"status": "started", "message": "Refresh running in background. Poll /admin/status for progress."}


@router.get("/status")
async def refresh_status():
    """Current refresh state and graph stats."""
    g = graph_service.get_graph()
    live_stats = {
        "nodes": g.number_of_nodes(),
        "edges": g.number_of_edges(),
    }
    return {**_refresh_state, "live_graph": live_stats}
