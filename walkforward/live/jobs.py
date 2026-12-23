"""The services' job scheduler: named and timed jobs, alerts for missed ones, a clean stop.

APScheduler alone drops a job without telling anybody when the one worker was busy past the job's grace
period, and logs jobs by their function's name. `ServiceScheduler` adds, for the runner, collector and
retrainer:

- a grace period per job (`grace_until` turns "start at the latest at 09:27" into one);
- an alert when a job was missed or raised. Nothing is caught up automatically;
- one log line per job run with its duration;
- a stop (Ctrl+C, or SIGINT from `docker stop`: `stop_signal` in docker-compose.yml) that starts no further
  job and gives the running one time to finish, so the caller knows if it may close the databases (`idle`).
"""

from __future__ import annotations

import logging
import threading
import time as clock
from collections.abc import Callable
from datetime import datetime, time
from typing import Any

from apscheduler.events import EVENT_JOB_ERROR, EVENT_JOB_MISSED
from apscheduler.executors.pool import ThreadPoolExecutor
from apscheduler.schedulers.blocking import BlockingScheduler

log = logging.getLogger(__name__)

GRACE_SECONDS = 120  # a job without its own grace period
STOP_WAIT_SECONDS = 20.0  # together with closing a service, below stop_grace_period in docker-compose.yml
QUIET_SECONDS = 1.0  # a frequent job is logged only when it took longer

Alert = Callable[[str, str], object]


def grace_until(name: str, due: time, last_start: time) -> int:
    """Seconds after `due` in which a job may still start, so that it never starts after `last_start` (same
    day)."""
    seconds = (last_start.hour - due.hour) * 3600 + (last_start.minute - due.minute) * 60
    if seconds <= 0:
        raise ValueError(f"job {name} is due at {due:%H:%M} but must not start after {last_start:%H:%M}")
    return seconds


class ServiceScheduler(BlockingScheduler):  # type: ignore[misc]
    """One worker: a service's jobs never overlap; a run that comes due twice while waiting runs once."""

    def __init__(
        self,
        service: str,
        timezone: str,
        alert: Alert | None = None,
        *,
        matters: Callable[[str, datetime], bool] = lambda _name, _due: True,
        advice: dict[str, str] | None = None,
        stop_wait: float = STOP_WAIT_SECONDS,
    ) -> None:
        """`matters(job, due)`: is a missed run worth an alert (not on a holiday, say)? `advice`: what a
        missed job means, by name."""
        super().__init__(timezone=timezone, executors={"default": ThreadPoolExecutor(max_workers=1)})
        self.service = service
        self.alert = alert
        self.matters = matters
        self.advice = advice or {}
        self.stop_wait = stop_wait
        self.idle = True  # False after a stop that a job outlasted
        self._stopping = threading.Event()
        self._running = threading.Lock()
        self.add_listener(self._report, EVENT_JOB_MISSED | EVENT_JOB_ERROR)

    def add(
        self,
        name: str,
        fn: Callable[[], object],
        trigger: object,
        *,
        grace: int = GRACE_SECONDS,
        frequent: bool = False,
    ) -> None:
        def job() -> None:
            with self._running:
                if self._stopping.is_set():
                    return
                started = clock.perf_counter()
                try:
                    fn()
                finally:
                    seconds = clock.perf_counter() - started
                    level = logging.DEBUG if frequent and seconds < QUIET_SECONDS else logging.INFO
                    log.log(level, "%s job %s: %.1f s", self.service, name, seconds)

        job.__name__ = f"job_{name}"
        self.add_job(
            job, trigger, id=name, name=name, max_instances=1, coalesce=True, misfire_grace_time=grace
        )

    def _report(self, event: Any) -> None:
        name, due = event.job_id, event.scheduled_run_time.astimezone(self.timezone)
        if event.code == EVENT_JOB_ERROR:
            title = f"{self.service} job {name} failed"
            body = f"{type(event.exception).__name__}: {event.exception}"
        elif self.matters(name, due):
            title = f"{self.service} job {name} missed"
            body = f"due {due:%Y-%m-%d %H:%M}, not run: earlier jobs took too long, or the computer slept."
            if name in self.advice:
                body += f" {self.advice[name]}"
        else:
            return
        log.warning("%s: %s", title, body)
        if self.alert is not None:
            self.alert(title, body)

    def start(self, *args: Any, **kwargs: Any) -> None:
        """Run until stopped; the interrupt is raised again once the running job is done or has had its
        time."""
        # A heartbeat that comes due behind a long job would be logged as skipped every time, for hours. A
        # job that was dropped or failed is still reported by `_report`
        logging.getLogger("apscheduler.scheduler").setLevel(logging.ERROR)
        try:
            super().start(*args, **kwargs)
        except (KeyboardInterrupt, SystemExit):
            self._stopping.set()
            self.idle = self._running.acquire(timeout=self.stop_wait)
            if self.idle:
                self._running.release()  # jobs still queued get it, see the stop and return
            else:
                log.warning("%s: stopping while a job is still running", self.service)
            raise
