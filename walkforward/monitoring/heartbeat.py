"""Heartbeat file for the runner, collector and retrainer (SPEC §8.2, §12.6).

Each loop iteration rewrites a small JSON file with the time and a status. Docker's healthcheck
(`health.py`) fails when the file is missing or older than the allowed age, which marks the container
unhealthy: a hung job shows, but Compose does not restart it (the runner's stall alert says what hangs).
A service's one worker also writes the beat, so a job of more than a few minutes must beat itself:
`JobBeat`, on real progress only. An external uptime ping is milestone 9.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

JOB_BEAT_SECONDS = 30.0  # progress comes per file, many times a second: a beat at most this often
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


class JobBeat:
    """The heartbeat of a long job. The job calls it after each step done (a file stored, a request answered):
    a job that hangs stops calling, so its service turns unhealthy. One that only goes round in circles beats
    until its time is up. Outside a job (commands by hand) it does nothing."""

    def __init__(self, beat: Callable[[], object], *, clock: Callable[[], float] = time.monotonic) -> None:
        self._beat = beat
        self._clock = clock
        self._ends: float | None = None  # None: no job is running
        self._last = 0.0

    @contextmanager
    def job(self, limit_seconds: float) -> Iterator[None]:
        self._last = self._clock()
        self._ends = self._last + limit_seconds
        try:
            yield
        finally:
            self._ends = None

    def __call__(self) -> None:
        if self._ends is None:
            return
        now = self._clock()
        if now > self._ends or now - self._last < JOB_BEAT_SECONDS:
            return
        self._last = now
        try:
            self._beat()
        except Exception:  # the job matters more: a missing beat shows by itself
            log.exception("heartbeat failed")
