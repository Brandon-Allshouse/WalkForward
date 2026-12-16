"""The paper trading service and its market-hours schedule (SPEC §8, §11, §12.2).

`PaperService` holds one `SleeveRunner` per enabled sleeve with keys (each sleeve its own Alpaca
paper account), the shadows, and the alerter. `build_scheduler` runs it with APScheduler, times in
New York time, every job checking the trading calendar itself (holidays, half-days):

    decision_time  (16:20)  daily sleeves decide on today's final bars
    submit_time    (09:20)  daily sleeves send opening-auction orders
    fill_check     (09:45)  daily sleeves sync fills and reconcile
    every poll     (60 s)   intraday sleeves trade; daily sleeves reconcile every few minutes
    eod_time       (16:30)  reconcile, shadows, paper-vs-simulated tracking, parity, daily summary;
                            on a month's last session also the stock universe for the next month
    every 30 s              heartbeat file (Docker healthcheck)

A job that raises is caught and alerted; the scheduler keeps running.
"""

from __future__ import annotations

import json
import logging
import os
import traceback
from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime, time, timedelta
from functools import partial
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
from apscheduler.executors.pool import ThreadPoolExecutor
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from walkforward.config import RunConfig, SleeveConfig, SystemConfig, load_run_config
from walkforward.data.bars import Feed
from walkforward.data.live_bars import LiveBars
from walkforward.data.service import DataContext, build_universe_pipeline
from walkforward.data.sources.alpaca import AlpacaBarSource
from walkforward.live.brokers.alpaca_paper import AlpacaPaperBroker
from walkforward.live.brokers.base import Broker
from walkforward.live.guards import check_paper_environment
from walkforward.live.inputs import EXTRA_SESSIONS, CacheData
from walkforward.live.runner import EQUITY_START_KEY, SleeveRunner
from walkforward.live.shadow import check_parity, compare, historical_features, replay, save_result, summarize
from walkforward.monitoring.alerts import Alerter
from walkforward.monitoring.heartbeat import write_heartbeat
from walkforward.secrets import Secrets

log = logging.getLogger(__name__)

BrokerFactory = Callable[[str, str], Broker]


def alpaca_paper(key: str, secret: str) -> Broker:
    return AlpacaPaperBroker(key, secret)


class PaperService:
    def __init__(
        self,
        system: SystemConfig,
        secrets: Secrets,
        ctx: DataContext,
        alerter: Alerter,
        *,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        broker_factory: BrokerFactory = alpaca_paper,
        environ: Mapping[str, str] | None = None,
        root: Path = Path(),
        data: CacheData | None = None,
    ) -> None:
        check_paper_environment(os.environ if environ is None else environ, root)
        self.system = system
        self.paper = system.paper
        self.ctx = ctx
        self.alerter = alerter
        self.now = now
        self.calendar = ctx.calendar
        self.tz = ZoneInfo(self.paper.timezone)
        if data is None:
            live = None
            if ctx.alpaca_http is not None:
                live = LiveBars(AlpacaBarSource(ctx.alpaca_http, Feed.IEX, now=now), self.calendar)
            data = CacheData(ctx, system, live)
        self.data = data
        self.sleeves: list[SleeveRunner] = []
        self.shadow_only: list[SleeveConfig] = []
        for cfg in self.paper.sleeves:
            run = load_run_config(cfg.strategy_config)
            keys = secrets.alpaca_keys(cfg.keys)
            if not cfg.enabled or keys is None:
                self.shadow_only.append(cfg)
                continue
            broker = broker_factory(*keys)
            self.sleeves.append(
                SleeveRunner(cfg, run, system, broker, self.data, alerter, self.calendar, now=now)
            )

    # ---------------------------------------------------------------- helpers
    def today(self) -> date:
        return self.now().astimezone(self.tz).date()

    def is_session(self) -> bool:
        return self.calendar.is_session(self.today())

    def daily(self) -> list[SleeveRunner]:
        return [s for s in self.sleeves if not s.intraday]

    def intraday_sleeves(self) -> list[SleeveRunner]:
        return [s for s in self.sleeves if s.intraday]

    def heartbeat(self) -> None:
        write_heartbeat(
            self.paper.logs_dir / "heartbeat" / "runner.json",
            self.now(),
            sleeves={
                s.cfg.name: ("halted" if s.halted() else "ready" if s.ready else "not ready")
                for s in self.sleeves
            },
        )

    # ---------------------------------------------------------------- jobs
    def startup(self) -> None:
        lines = []
        for s in self.sleeves:
            ok = s.startup()
            lines.append(f"{s.cfg.name} ({s.version}): {'ready' if ok else 'NOT ready'}")
        for cfg in self.shadow_only:
            why = "disabled" if not cfg.enabled else f"no {cfg.keys}_API_KEY/{cfg.keys}_SECRET_KEY in .env"
            lines.append(f"{cfg.name}: shadow only ({why})")
        for sh in self.paper.shadows:
            lines.append(f"{sh.name}: shadow")
        self.alerter.info("paper runner started", "\n".join(lines))
        self.heartbeat()

    def decide(self) -> None:
        if self.is_session():
            for s in self.daily():
                s.decide(self.today())

    def submit(self) -> None:
        if self.is_session():
            for s in self.daily():
                s.submit_pending()

    def fill_check(self) -> None:
        if self.is_session():
            for s in self.daily():
                s.check_fills()

    def intraday(self) -> None:
        if not self.is_session():
            return
        for s in self.intraday_sleeves():
            s.cycle()
        now = self.now()
        open_, close = self.calendar.open_close(self.today())
        if open_ <= now < close:
            for s in self.daily():
                last = s._last_reconcile
                if last is None or now - last >= timedelta(minutes=self.paper.reconcile_minutes):
                    s.reconcile(now)

    def _shadow(self, name: str, run: RunConfig, feed: Feed, start: date, session: date) -> str:
        if start > session:
            return f"{name} (shadow): starts {start}"
        self.data.refresh(run, feed, start, session)
        result = replay(self.ctx, self.system, run, feed, start, session)
        save_result(self.paper.state_dir / "shadows" / name, result)
        return summarize(name, result).line()

    def _tracking(self, s: SleeveRunner, session: date) -> str:
        cfg = s.cfg
        if cfg.start > session:
            return f"tracking: starts {cfg.start}"
        start_equity = s.oms.get_value(EQUITY_START_KEY)
        self.data.refresh(s.run, cfg.feed, cfg.start, session)
        sim = replay(
            self.ctx, self.system, s.run, cfg.feed, cfg.start, session,
            starting_cash=float(start_equity) if start_equity else None,
        )  # fmt: skip
        equity: dict[date, float] = {}
        path = s.dir / "equity.jsonl"
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                rec = json.loads(line)
                equity[date.fromisoformat(rec["session"])] = float(rec["equity"])
        tracking = compare(sim, s.oms.fills(), equity)
        folder = s.dir / "tracking"
        folder.mkdir(parents=True, exist_ok=True)
        tracking.sessions.to_csv(folder / "sessions.csv", index=False)
        tracking.fills.to_csv(folder / "fills.csv", index=False)
        return tracking.line()

    def _parity(self, s: SleeveRunner, session: date) -> str:
        path = s.dir / "signals" / f"{session.isoformat()}.parquet"
        if not path.exists():
            return "parity: no live decisions today"
        live = pd.read_parquet(path)
        start = self.calendar.offset_sessions(session, -(s.run.warmup_sessions + EXTRA_SESSIONS))
        hist = historical_features(self.ctx, self.system, s.run, s.cfg.feed, start, session)
        result = check_parity(live, hist, self.paper.parity_tolerance)
        if not result.ok:
            self.alerter.warn(f"{s.cfg.name}: feature parity mismatch", result.line())
        return result.line()

    def end_of_day(self, session: date | None = None) -> str:
        """Reconcile, replay shadows, compare paper with simulation, check parity; send the summary."""
        session = session or self.today()
        if not self.calendar.is_session(session):
            return ""
        lines: list[str] = []
        for s in self.sleeves:
            lines.append(s.end_of_day(session).line())
            lines.append("  " + self._safe(partial(self._tracking, s, session), f"{s.cfg.name} tracking"))
            lines.append("  " + self._safe(partial(self._parity, s, session), f"{s.cfg.name} parity"))
        shadows = [(c.name, c.strategy_config, c.feed, c.start) for c in self.shadow_only]
        shadows += [(h.name, h.strategy_config, h.feed, h.start) for h in self.paper.shadows]
        for name, config, feed, start in shadows:
            shadow = partial(self._shadow, name, load_run_config(config), feed, start, session)
            lines.append(self._safe(shadow, name))
        summary = "\n".join(lines)
        self.alerter.info(f"Daily summary {session}", summary)
        if self.calendar.next_session(session).month != session.month:
            self._safe(partial(self._refresh_universe, session), "universe refresh")
        return summary

    def _refresh_universe(self, session: date) -> str:
        result = build_universe_pipeline(self.ctx, end=session)
        self.alerter.info("stock universe refreshed", f"{len(result.universe)} rows through {session}")
        return "universe refreshed"

    def _safe(self, fn: Callable[[], str], what: str) -> str:
        try:
            return fn()
        except Exception as exc:  # one failing report must not stop the others
            self.alerter.warn(f"{what} failed", f"{type(exc).__name__}: {exc}")
            log.exception("%s failed", what)
            return f"{what}: failed ({type(exc).__name__})"

    def close(self) -> None:
        for s in self.sleeves:
            s.close()


def guarded(service: PaperService, name: str, fn: Callable[[], object]) -> Callable[[], None]:
    """A job wrapper: any exception is alerted, never propagated into the scheduler."""

    def job() -> None:
        try:
            fn()
        except Exception as exc:  # a job must never take the scheduler down
            tb = traceback.format_exc(limit=5)
            service.alerter.critical(f"paper job {name} failed", f"{type(exc).__name__}: {exc}\n{tb[-1500:]}")

    job.__name__ = f"job_{name}"
    return job


def build_scheduler(service: PaperService) -> BlockingScheduler:
    p = service.paper
    tz = p.timezone
    # One worker: jobs never overlap (each sleeve's order database and broker state are used by one job
    # at a time); a missed run is coalesced into the next.
    sched = BlockingScheduler(timezone=tz, executors={"default": ThreadPoolExecutor(max_workers=1)})

    def cron(t: time) -> CronTrigger:
        return CronTrigger(day_of_week="mon-fri", hour=t.hour, minute=t.minute, timezone=tz)

    jobs: list[tuple[str, Callable[[], object], object]] = [
        ("decide", service.decide, cron(p.decision_time)),
        ("submit", service.submit, cron(p.submit_time)),
        ("fill_check", service.fill_check, cron(p.fill_check_time)),
        ("eod", service.end_of_day, cron(p.eod_time)),
        ("intraday", service.intraday, IntervalTrigger(seconds=p.poll_seconds, timezone=tz)),
        ("heartbeat", service.heartbeat, IntervalTrigger(seconds=30, timezone=tz)),
    ]
    for name, fn, trigger in jobs:
        sched.add_job(
            guarded(service, name, fn),
            trigger,
            id=name,
            max_instances=1,
            coalesce=True,
            misfire_grace_time=120,
        )
    return sched
