"""The services' scheduler: grace periods, alerts for missed and failed jobs, durations, a clean stop."""

from __future__ import annotations

import logging
import threading
from datetime import UTC, datetime, time, timedelta
from pathlib import Path

import pytest
import yaml
from apscheduler.events import EVENT_JOB_MAX_INSTANCES
from apscheduler.executors.base import run_job
from apscheduler.triggers.date import DateTrigger
from apscheduler.triggers.interval import IntervalTrigger

from walkforward.live import jobs
from walkforward.live.jobs import ServiceScheduler, grace_until

REPO = Path(__file__).resolve().parents[2]
NEVER = DateTrigger(datetime(2100, 1, 1, tzinfo=UTC))


def test_grace_until() -> None:
    assert grace_until("submit", time(9, 20), time(9, 27)) == 420
    assert grace_until("decide", time(16, 20), time(20, 0)) == 13_200
    with pytest.raises(ValueError, match="submit is due at 09:27 but must not start after 09:27"):
        grace_until("submit", time(9, 27), time(9, 27))


def late(sched: ServiceScheduler, name: str, seconds: float) -> None:
    """What the worker does with a job that it reaches `seconds` after it was due."""
    due = datetime.now(UTC) - timedelta(seconds=seconds)
    sched._logger = logging.getLogger("apscheduler.test")
    for event in run_job(sched.get_job(name), "default", [due], "apscheduler.test"):
        sched._dispatch_event(event)


def test_late_jobs_run_within_their_grace_period_and_are_alerted_after_it(
    caplog: pytest.LogCaptureFixture,
) -> None:
    alerts: list[tuple[str, str]] = []
    ran: list[str] = []
    sched = ServiceScheduler(
        "paper", "America/New_York", lambda t, b: alerts.append((t, b)),
        matters=lambda name, due: name != "heartbeat", advice={"submit": "Nothing was sent."},
    )  # fmt: skip
    sched.add("submit", lambda: ran.append("submit"), NEVER, grace=420)
    sched.add("heartbeat", lambda: ran.append("heartbeat"), NEVER)
    late(sched, "submit", 410)
    assert (ran, alerts) == (["submit"], [])
    late(sched, "submit", 430)
    late(sched, "heartbeat", 430)
    assert ran == ["submit"]
    [(title, body)] = alerts
    assert title == "paper job submit missed"
    assert body.endswith("Nothing was sent.")
    assert 'job "submit (trigger' in caplog.text  # APScheduler's own warning names it too


def test_a_beat_due_during_a_long_job_is_not_logged(caplog: pytest.LogCaptureFixture) -> None:
    """One line a minute for hours would push the last job out of `docker logs --tail 20`."""
    release, twice = threading.Event(), threading.Event()
    skipped: list[object] = []
    sched = ServiceScheduler("retrainer", "America/New_York")

    def on_skip(event: object) -> None:
        skipped.append(event)
        if len(skipped) == 2:
            twice.set()

    sched.add_listener(on_skip, EVENT_JOB_MAX_INSTANCES)
    sched.add("long", lambda: release.wait(20), DateTrigger())
    sched.add("heartbeat", lambda: None, IntervalTrigger(seconds=0.05), frequent=True)
    thread = threading.Thread(target=sched.start)
    thread.start()
    try:
        assert twice.wait(20)  # it does come due and is skipped
    finally:
        release.set()
        sched.shutdown()
        thread.join(20)
    assert "maximum number of running instances" not in caplog.text


def test_failed_jobs_are_alerted_and_every_run_is_timed(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger=jobs.__name__)
    alerts: list[tuple[str, str]] = []

    def broken() -> None:
        raise OSError("disk full")

    sched = ServiceScheduler("retrainer", "America/New_York", lambda t, b: alerts.append((t, b)))
    sched.add("snapshot", broken, NEVER)
    sched.add("poll", lambda: None, NEVER, frequent=True)
    late(sched, "snapshot", 0)
    late(sched, "poll", 0)
    assert alerts == [("retrainer job snapshot failed", "OSError: disk full")]
    assert "retrainer job snapshot: 0.0 s" in caplog.text
    assert "job poll" not in caplog.text  # quick runs every minute would flood the log
    silent = ServiceScheduler("x", "UTC")  # without an alerter: the log only
    silent.add("snapshot", broken, NEVER)
    late(silent, "snapshot", 0)
    assert "x job snapshot failed: OSError: disk full" in caplog.text


@pytest.mark.parametrize("outlasts", [False, True])
def test_a_stop_waits_for_the_running_job_and_starts_no_other(
    monkeypatch: pytest.MonkeyPatch, outlasts: bool
) -> None:
    started, release = threading.Event(), threading.Event()
    ran: list[str] = []

    def running() -> None:
        started.set()
        release.wait(5)
        ran.append("running")

    def loop(self: ServiceScheduler) -> None:  # the main thread, interrupted by the signal
        assert started.wait(5)
        if not outlasts:
            threading.Timer(0.1, release.set).start()
        raise KeyboardInterrupt

    sched = ServiceScheduler("paper", "UTC", stop_wait=0.2 if outlasts else 5.0)
    now = datetime.now(UTC)
    sched.add("running", running, DateTrigger(now))
    sched.add("queued", lambda: ran.append("queued"), DateTrigger(now + timedelta(milliseconds=1)))
    worker = threading.Thread(target=lambda: sched.get_job("running").func())
    worker.start()
    monkeypatch.setattr("apscheduler.schedulers.blocking.BlockingScheduler.start", loop)
    with pytest.raises(KeyboardInterrupt):
        sched.start()
    assert sched.idle is not outlasts
    assert ran == ([] if outlasts else ["running"])
    release.set()
    worker.join(5)
    sched.get_job("queued").func()
    assert ran == ["running"]


def test_compose_stops_the_services_with_a_signal_python_handles() -> None:
    path = REPO / "docker-compose.yml"
    if not path.exists():
        pytest.skip("not in the image")
    services = yaml.safe_load(path.read_text(encoding="utf-8"))["services"]
    for name in ("collector", "runner", "runner-live", "retrainer", "agent"):
        assert services[name]["stop_signal"] == "SIGINT", name
    for name in ("collector", "runner", "retrainer"):  # the wait, and 10 s for the collector's stream
        assert int(services[name]["stop_grace_period"].removesuffix("s")) > jobs.STOP_WAIT_SECONDS + 10
    assert "WF_IN_CONTAINER=1" in (REPO / "Dockerfile").read_text(encoding="utf-8")
