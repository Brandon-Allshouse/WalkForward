"""Heartbeat file."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from walkforward.monitoring.heartbeat import (
    heartbeat_age_seconds,
    is_healthy,
    read_heartbeat,
    write_heartbeat,
)

T0 = datetime(2027, 1, 4, 15, 0, tzinfo=UTC)


def test_write_read_age(tmp_path: Path) -> None:
    path = tmp_path / "hb" / "runner.json"
    write_heartbeat(path, T0, status="ok", sleeves=2)
    assert read_heartbeat(path) == {"at": T0.isoformat(), "status": "ok", "sleeves": 2}
    assert heartbeat_age_seconds(path, T0 + timedelta(seconds=30)) == 30
    assert is_healthy(path, T0 + timedelta(seconds=30), 60)
    assert not is_healthy(path, T0 + timedelta(seconds=61), 60)
    assert is_healthy(path, T0 - timedelta(seconds=60), 60)
    assert not is_healthy(path, T0 - timedelta(seconds=61), 60)  # more than a minute in the future


def test_missing_or_corrupt(tmp_path: Path) -> None:
    path = tmp_path / "hb.json"
    assert heartbeat_age_seconds(path, T0) is None
    assert not is_healthy(path, T0, 60)
    path.write_text("not json")
    assert read_heartbeat(path) is None
    path.write_text("{}")
    assert heartbeat_age_seconds(path, T0) is None
