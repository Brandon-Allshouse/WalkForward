"""Heartbeat file for the runner and collector (SPEC §8.2, §12.6).

Each loop iteration rewrites a small JSON file with the time and a status. Docker's healthcheck
(`health.py`) fails when the file is missing or older than the allowed age, which marks the container
unhealthy: a hung job shows, but Compose does not restart it (the runner's stall alert says what hangs).
An external uptime ping is milestone 9.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

MAX_FUTURE_SECONDS = 60.0  # a beat further ahead of the clock would look fresh for that long: not trusted


def write_heartbeat(path: Path, now: datetime, **status: Any) -> None:
    """Atomically replace the heartbeat file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps({"at": now.isoformat(), **status}, default=str), encoding="utf-8")
    tmp.replace(path)


def read_heartbeat(path: Path) -> dict[str, Any] | None:
    try:
        data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data


def heartbeat_age_seconds(path: Path, now: datetime) -> float | None:
    """Seconds since the last beat, or None if there is no readable heartbeat."""
    data = read_heartbeat(path)
    if data is None or "at" not in data:
        return None
    return (now - datetime.fromisoformat(str(data["at"]))).total_seconds()


def is_healthy(path: Path, now: datetime, max_age_seconds: float) -> bool:
    age = heartbeat_age_seconds(path, now)
    return age is not None and -MAX_FUTURE_SECONDS <= age <= max_age_seconds
