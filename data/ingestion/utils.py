"""
Shared helpers for ingestion scripts: retries, timestamped error logging,
and source status bookkeeping for `/health`.
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable, TypeVar

import httpx

T = TypeVar("T")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
LOG_DIR = PROJECT_ROOT / "data" / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)
STATUS_PATH = LOG_DIR / "source_status.json"


def iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def log_error(source: str, message: str, exc: Exception | None = None) -> None:
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    path = LOG_DIR / f"{source}_{timestamp}.log"
    parts = [f"[{iso_now()}] {message}"]
    if exc is not None:
        parts.append(f"{type(exc).__name__}: {exc}")
    path.write_text("\n".join(parts) + "\n", encoding="utf-8")


def update_source_status(source: str, *, record_count: int, extra: dict[str, Any] | None = None) -> None:
    status = {}
    if STATUS_PATH.exists():
        try:
            status = json.loads(STATUS_PATH.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            status = {}

    status[source] = {
        "last_run": iso_now(),
        "record_count": record_count,
        **(extra or {}),
    }
    STATUS_PATH.write_text(json.dumps(status, indent=2, default=str), encoding="utf-8")


async def retry_async(
    func: Callable[[], Awaitable[T]],
    *,
    source: str,
    retries: int = 3,
    delay_seconds: float = 1.5,
) -> T:
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            return await func()
        except (httpx.HTTPError, asyncio.TimeoutError) as exc:
            last_error = exc
            if attempt == retries:
                log_error(source, f"request failed after {retries} attempts", exc)
                raise
            await asyncio.sleep(delay_seconds * attempt)

    assert last_error is not None
    raise last_error
