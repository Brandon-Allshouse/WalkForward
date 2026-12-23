"""Heartbeat file."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from walkforward.monitoring.heartbeat import (
    JobBeat,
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


class Ticks:
    now = 0.0

    def __call__(self) -> float:
        return self.now


def test_a_job_beats_on_progress_at_most_every_30_seconds() -> None:
    clock, beats = Ticks(), []
    progress = JobBeat(lambda: beats.append(clock.now), clock=clock)
    progress()  # no job is running: a command by hand doesn't pose as the service
    with progress.job(3600):
        for clock.now in (1.0, 29.0, 30.0, 31.0, 59.0, 60.0, 200.0):
            progress()
    clock.now = 500.0
    progress()
    assert beats == [30.0, 60.0, 200.0]


def test_a_hung_or_endless_job_stops_beating() -> None:
    """No progress, no beat. And a job that goes round in circles beats only until its time is up."""
    clock, beats = Ticks(), []
    progress = JobBeat(lambda: beats.append(clock.now), clock=clock)
    with progress.job(100):
        clock.now = 99.0  # nothing was reported meanwhile
        assert beats == []
        for clock.now in (100.0, 140.0, 5000.0):
            progress()
    assert beats == [100.0]
    clock.now = 6000.0
    with pytest.raises(ValueError, match="x"), progress.job(100):
        raise ValueError("x")
    clock.now = 6050.0
    progress()  # the failed job is over
    assert beats == [100.0]


def test_a_failing_beat_does_not_harm_the_job(caplog: pytest.LogCaptureFixture) -> None:
    clock = Ticks()

    def full() -> None:
        raise OSError("disk full")

    progress = JobBeat(full, clock=clock)
    with progress.job(100):
        clock.now = 30.0
        progress()
    assert "disk full" in caplog.text
