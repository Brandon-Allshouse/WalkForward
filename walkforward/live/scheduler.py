"""The paper trading service and its market-hours schedule (SPEC §8, §11, §12.2).

`PaperService` holds one `SleeveRunner` per enabled sleeve with keys (each sleeve its own Alpaca
paper account), the shadows, and the alerter. `build_scheduler` runs it with APScheduler, times in
New York time, every job checking the trading calendar itself (holidays, half-days):

    decision_time  (16:20)  daily sleeves decide on today's final bars
    submit_time    (09:20)  daily sleeves send opening-auction orders; without an answer from the broker again
                            every minute before 09:27 (`submit_again`), then one alert
    fill_check     (09:45)  daily sleeves sync fills and reconcile
    every minute   (:08)    intraday sleeves trade; daily sleeves reconcile every few minutes
    eod_time       (16:30)  reconcile, shadows, paper-vs-simulated tracking, parity, daily summary;
                            on a month's last session also the stock universe for the next month
    backup.check_time (20:30)  every day, if backups are switched on: is the newest good one recent?
    clock_check_times (07:30, 19:00)  every day: is the computer's clock drifting towards the halt limit?
    every 30 s              heartbeat file (Docker healthcheck); during a job after its steps (`JobBeat`);
                            once per session, from 20:00 or at waking: was it missed?

A job that raises is caught and alerted, one sleeve at a time: the other sleeves still get their turn, and the
scheduler keeps running. One worker runs every job, so a job can come up late: until when it may still start
is `LAST_START`, and a job dropped because of that is alerted (`live/jobs.py`). So is, at startup, what
today's session should have had by now: decision, orders, fill check, end of day (`check_missed_today`).
A session whose decision or end of day can no longer start is judged once, by the stored state, whether the
service was up, asleep or off (`check_missed_sessions`). Only a daily sleeve's decision is made up, by the
next evening's job.
"""

from __future__ import annotations

import faulthandler
import json
import logging
import os
import sys
import threading
import time as clock
import traceback
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from functools import partial
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
from apscheduler.triggers.combining import OrTrigger
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from walkforward.backup.state import switched_on, too_old
from walkforward.config import (
    ModelShadowConfig,
    RunConfig,
    ShadowConfig,
    SleeveConfig,
    SystemConfig,
    ignored_cost_table,
    load_run_config,
)
from walkforward.costs.calibration import worse_than_model
from walkforward.costs.service import compare_now
from walkforward.costs.service import end_of_day as costs_end_of_day
from walkforward.data.added_actions import ADDED_BROKEN
from walkforward.data.bars import Feed, Timeframe
from walkforward.data.live_bars import LiveBars
from walkforward.data.lost_files import LOST_FILES
from walkforward.data.service import DataContext, build_universe_pipeline
from walkforward.data.sources.alpaca import AlpacaBarSource
from walkforward.engine.orders import Side
from walkforward.features.ablation import journal
from walkforward.live import champion_seen
from walkforward.live.brokers.alpaca_paper import AlpacaPaperBroker
from walkforward.live.brokers.base import Broker, BrokerError, OrderState
from walkforward.live.champion import ChampionDesk, unfit_champion
from walkforward.live.ex_dates import dividend_lines, held_into, note_splits, read_splits
from walkforward.live.fits import misfit
from walkforward.live.guards import check_paper_environment
from walkforward.live.inputs import EXTRA_SESSIONS, CacheData
from walkforward.live.jobs import GRACE_SECONDS, ServiceScheduler, grace_until
from walkforward.live.oms import REFUSED_KEY
from walkforward.live.promotion import ChampionState
from walkforward.live.reconcile import clock_drift_seconds
from walkforward.live.runner import EQUITY_START_KEY, LAST_SUBMIT, LAST_TICK_KEY, SleeveRunner
from walkforward.live.shadow import (
    check_parity,
    compare,
    historical_features,
    order_changes,
    replay,
    save_result,
    split_early,
    summarize,
)
from walkforward.live.state_owner import aside
from walkforward.models.forward import ForwardModel
from walkforward.monitoring.alerts import Alerter
from walkforward.monitoring.digest import WeeklyDigest
from walkforward.monitoring.heartbeat import JobBeat, write_heartbeat
from walkforward.monitoring.review import DailyReview, retrainer_silent
from walkforward.research.registry import Registry
from walkforward.secrets import Secrets

log = logging.getLogger(__name__)

BrokerFactory = Callable[[str, str], Broker]

# When a delayed job may still start (New York time, same day). Orders: before Alpaca's 09:28 cutoff for the
# opening auction. The evening jobs work on "today", so they must be done well before midnight.
LAST_START = {"submit": LAST_SUBMIT, "decide": time(20, 0), "eod": time(20, 0), "review": time(20, 0)}
LAST_TOLD = time(20, 0)  # after a sleep: until then `submit_again` still says that nothing was sent
RETRAINER_WAIT_SECONDS = 90.0  # it beats every 60 s; after a sleep the review may start before its first beat
RETRAINER_POLL_SECONDS = 5.0
DIGEST_GRACE_SECONDS = 3600  # Saturday morning, nothing depends on the minute
BACKUP_CHECK_GRACE_SECONDS = 10_800  # the evening, and still the same day
START_CHECK = "start check"  # the kind of clock warning that isn't named after its time
CLOCK_CHECK_GRACE_SECONDS = 5_400  # after a sleep: from 07:30 to 09:00, well before the orders at 09:20
MISSED = {
    "decide": "No new orders for the next open. From 16:30 to 20:00 the same day it can be done by hand: "
    "`docker compose run --rm cli paper decide`.",
    "warm_up": "The intraday sleeves load their history at the first poll instead, which blocks the others.",
    "submit": "The daily sleeves' orders were not sent for today's open.",
    "fill_check": "Orders that did not fill at the open were not cancelled and may still fill.",
    "eod": "Run it by hand: `docker compose run --rm cli paper eod --date <session>`.",
    "review": "Run it by hand: `docker compose run --rm cli review daily --date <session>`.",
    "intraday": "The intraday sleeves skipped at least one poll.",
}

BLIND_KEY = "ex_dates_unknown_since"  # the first session whose ex-dates could not be checked
NO_ENTRIES_WHY = "the approved cost table is broken: no new positions"


def alpaca_paper(key: str, secret: str) -> Broker:
    return AlpacaPaperBroker(key, secret)


@dataclass
class MorningTry:
    """How far a daily sleeve got with this session's orders."""

    session: date
    tries: int = 0
    problem: str | None = None  # why it needs another try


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
        self.backups = switched_on(secrets)
        self.paper = system.paper
        self.ctx = ctx
        self.alerter = alerter
        self.now = now
        self.progress = JobBeat(self.heartbeat)  # during a job, when the scheduled beat can't run
        ctx.on_progress(self.progress)
        ctx.actions.alert = alerter.warn
        self.sleep: Callable[[float], object] = clock.sleep
        self.calendar = ctx.calendar
        self.tz = ZoneInfo(self.paper.timezone)
        if data is None:
            live = None
            if ctx.alpaca_http is not None:
                live = LiveBars(AlpacaBarSource(ctx.alpaca_http, Feed.IEX, now=now), self.calendar)
            data = CacheData(ctx, system, live)
        self.data = data
        self.cost_problem: str | None = None  # see `refuse_entries`
        self._sessions_checked: date | None = None  # see `check_missed_sessions`
        self._clock_warned: set[tuple[date, str]] = set()  # see `_warn_clock`
        self._mornings: dict[str, MorningTry] = {}  # by sleeve, see `submit_again`
        self.sleeves: list[SleeveRunner] = []
        self.shadow_only: list[SleeveConfig] = []
        self.unfit: dict[str, str] = {}  # the champion's sleeve, if it can't run the saved champion: why
        self.desk = ChampionDesk(system, Registry(system.research.registry))
        self.broker_factory = broker_factory
        for cfg in self.paper.sleeves:
            config = cfg.strategy_config
            if cfg.name == self.paper.promotion.champion_sleeve:
                config = self.desk.champion_config(
                    config
                )  # a promotion/demotion overrides the sleeve's config
            keys = secrets.alpaca_keys(cfg.keys)
            if not cfg.enabled or keys is None:
                load_run_config(cfg.strategy_config)  # what its shadow runs: a mistake shows now
                self.shadow_only.append(cfg)
                continue
            if (unfit := unfit_champion(cfg, system)) is not None:  # the other sleeves must start
                self.unfit[cfg.name], cash_fits = unfit
                if not cash_fits:
                    continue
                config = self.paper.promotion.cash_config  # stands in, halted: see `_keep_halted`
            run = load_run_config(config)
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
            sleeves=dict.fromkeys(self.unfit, "not started")
            | {
                s.cfg.name: ("halted" if s.halted() else "ready" if s.ready else "not ready")
                for s in self.sleeves
            },
        )

    def _keep_halted(self, s: SleeveRunner) -> None:
        """The champion's sleeve that can't run the saved champion has `cash` instead, only to be looked
        after: reconciled, its loss limit, STOP, `flatten`. It must not decide, or cash would sell everything:
        halted before every job, also after a `paper resume` that came before the correction."""
        if self.unfit and s.cfg.name in self.unfit and not s.halted():
            s.halt(f"the saved champion can't run in it ({self.unfit[s.cfg.name]})")

    def _each(self, job: str, sleeves: list[SleeveRunner], act: Callable[[SleeveRunner], object]) -> None:
        """`act` on every sleeve that is up; one sleeve's error is alerted and the others still run."""
        for s in sleeves:
            try:
                self._keep_halted(s)
                s.recover()
                act(s)
            except Exception as exc:
                log.exception("%s failed for %s", job, s.cfg.name)
                tb = traceback.format_exc(limit=5)
                self.alerter.critical(
                    f"{s.cfg.name}: paper job {job} failed", f"{type(exc).__name__}: {exc}\n{tb[-1500:]}"
                )
        self._look_at_start_checks()

    def _look_at_start_checks(self) -> None:
        """A start check that passed may have seen the clock close to the limit. After all sleeves had their
        turn, as an alert can take half a minute; it must not stop the job either. Alpaca isn't asked again,
        as that could hold up the next checks: after a slow answer this warning can be a false alarm."""
        seen = [s.clock_drift for s in self.sleeves if s.clock_drift is not None]
        for s in self.sleeves:
            s.clock_drift = None
        if seen:
            try:
                self._warn_clock(START_CHECK, max(seen, key=abs))
            except Exception:
                log.exception("clock warning failed")

    def refuse_entries(self, problem: str, *, alert: bool = True) -> None:
        """The approved cost table is broken: the sleeves only close positions until a restart without it."""
        self.cost_problem = problem
        for s in self.sleeves:
            s.risk.no_entries = NO_ENTRIES_WHY
        if alert:
            self.alerter.critical(
                "cost table broken: no new positions",
                f"{problem}\nExits, stops and the kill switch work. Entries that Alpaca has already accepted "
                "stay working: `paper halt` cancels them. Sleeves that rotate "
                "drift into cash. No challenger is "
                "judged; shadows and replays use the default costs. Correct or remove the file, then restart "
                "the runner.",
            )

    # ---------------------------------------------------------------- jobs
    def startup(self) -> None:
        lines = []
        for s in self.sleeves:
            try:
                self._keep_halted(s)
                ok = s.startup()
            except Exception as exc:  # it tries again before its next job
                ok = False
                log.exception("startup failed for %s", s.cfg.name)
                self.alerter.critical(f"{s.cfg.name}: startup failed", f"{type(exc).__name__}: {exc}")
            lines.append(f"{s.cfg.name} ({s.version}): {'ready' if ok else 'NOT ready'}")
        running = {s.cfg.name for s in self.sleeves}
        for name, why in self.unfit.items():
            text = (
                "The sleeve is halted: purchases are cancelled, its positions stay. The account is still "
                "checked, and the loss limit, STOP and `paper flatten` work. An intraday champion's "
                "positions aren't closed before the close: "
                f"`docker compose run --rm cli paper flatten {name}` does it"
            )
            if name not in running:
                lines.append(f"{name}: NOT started ({why})")
                text = (
                    "NOT started, as cash can't run in it either: nothing is checked, sent or cancelled "
                    "there. For its orders and positions use Alpaca's website"
                )
            self.alerter.critical(
                f"{name}: the saved champion can't run in this sleeve",
                f"{why}\n{text}. The other sleeves run. Correct the sleeve's options, that strategy config "
                f"or {self.paper.promotion.state_file.as_posix()}, restart the runner, and only then "
                f"`docker compose run --rm cli paper resume {name}`.",
            )
        for cfg in self.shadow_only:
            why = "disabled" if not cfg.enabled else f"no {cfg.keys}_API_KEY/{cfg.keys}_SECRET_KEY in .env"
            lines.append(f"{cfg.name}: shadow only ({why})")
        for sh in self.paper.shadows:
            lines.append(f"{sh.name}: shadow")
        self.alerter.info("paper runner started", "\n".join(lines))
        if self.cost_problem is None and (ignored := ignored_cost_table(self.system.costs)):
            self.alerter.warn("cost table ignored", f"{self.system.costs.calibration_file}: {ignored}")
        if self.ctx.added_problem:
            self.alerter.warn(ADDED_BROKEN, self.ctx.added_problem)
        if self.ctx.lost_problem:
            self.alerter.critical(LOST_FILES, self.ctx.lost_problem)
        self._look_at_champion()
        self._look_at_start_checks()
        self.heartbeat()

    def _look_at_champion(self) -> None:
        """Alert if the champion isn't the one of the last start. Never stops the start; an alert that
        Discord takes slowly delays it, like the others above."""
        try:
            sleeve = self.desk.champion_sleeve()
            if sleeve is None:
                return
            state = self.desk.state()
            source = self.paper.promotion.state_file.as_posix()
            if state is None:
                name = load_run_config(sleeve.strategy_config).name
                state = ChampionState(name, sleeve.strategy_config, sleeve.start)
                source = f"the sleeve {sleeve.name} in configs/system.yaml"
            new = champion_seen.seen_now(state, self.now())
            # critical: the record makes it a single one, and only these are sent again if they don't arrive
            champion_seen.check(self._champion_file(), new, source, self.alerter.critical)
        except Exception:
            log.exception("the champion was not compared with the last start's")

    def _champion_file(self) -> Path:
        return self.paper.state_dir / champion_seen.FILE

    def _eod_file(self) -> Path:
        return self.paper.state_dir / "end_of_day.json"

    def _checked_file(self) -> Path:
        return self.paper.state_dir / "sessions_checked.json"

    @staticmethod
    def _saved_session(path: Path) -> date | None:
        """None: no record yet, or one damaged by a crash."""
        try:
            return date.fromisoformat(json.loads(path.read_text(encoding="utf-8"))["session"])
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def _save_session(self, path: Path, session: date) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps({"session": session.isoformat(), "at": self.now().isoformat()}), encoding="utf-8"
        )
        tmp.replace(path)

    def _eod_done(self, session: date) -> bool:
        if (done := self._saved_session(self._eod_file())) is not None:
            return done >= session
        return all(  # no record: ask the sleeves' own logs
            any(detail["session"] == session.isoformat() for _, _, detail in s.oms.events("eod"))
            for s in self.sleeves
            if s.cfg.start <= session
        )

    def _undecided(self, session: date) -> list[str]:
        """Daily sleeves without a decision for `session` (halted and stopped ones don't decide, and one
        that starts later has nothing to miss)."""
        out = []
        for s in self.daily():
            if s.cfg.start > session or s.halted() or s.stop_file() is not None:
                continue
            if not self._decided(s, session):
                out.append(s.cfg.name)
        return out

    def _decided(self, sleeve: SleeveRunner, session: date) -> bool:
        last = sleeve.oms.get_value(LAST_TICK_KEY)
        return last is not None and pd.Timestamp(last).tz_convert(self.tz).date() >= session

    def _left_over(self, session: date, *, sent: bool) -> list[str]:
        """Daily sleeves with orders of an earlier session that were never sent, or (`sent`) that were sent
        and still work."""
        out = []
        for s in self.daily():
            if s.halted() or s.stop_file() is not None:
                continue
            waiting = {o.client_order_id for o in s.waiting()}  # sent, or cancelled and named, by `watch`
            orders = [
                o
                for o in s.oms.orders(open_only=True)
                if o.session < session
                and (o.state is not OrderState.NEW) is sent
                and o.client_order_id not in waiting
                and s.oms.get_value(REFUSED_KEY + o.client_order_id) is None  # never sent again, or cancelled
            ]
            if orders:
                out.append(f"{s.cfg.name} ({len(orders)})")
        return out

    def check_missed_today(self) -> None:
        """At startup: alert if one of today's jobs, or an earlier session's, should have run by now and
        didn't (the service was down)."""
        self._checked(self._check_missed_today)
        self._checked(self.check_missed_sessions)

    def _checked(self, check: Callable[[], object]) -> None:
        """Only an alert, and a check that fails is one too: it must not stop the service."""
        try:
            check()
        except Exception as exc:
            log.exception("check for missed jobs failed")
            self.alerter.critical("check for missed jobs failed", f"{type(exc).__name__}: {exc}")

    def beat(self) -> None:
        """The heartbeat job. It also sees that a session is over, or was slept through."""
        self.heartbeat()
        self._checked(self.check_missed_sessions)

    def _last_finished(self) -> date:
        """The latest session whose decision and end of day can no longer start."""
        today, now = self.today(), self.now().astimezone(self.tz).time()
        over = self.is_session() and now >= max(LAST_START["decide"], LAST_START["eod"])
        return today if over else self.calendar.previous_session(today)

    def check_missed_sessions(self) -> None:
        """One alert for the finished sessions since the last check that lack a decision or an end of day.

        Each session is judged once and noted in a file, also if nothing was missed: a sleeve that was halted
        then and resumed later missed nothing. Without a file only the last session is looked at."""
        last = self._last_finished()
        if self._sessions_checked == last:
            return
        self._sessions_checked = last  # first, so that a failing check is alerted once, not at every beat
        done = self._saved_session(self._checked_file())
        sessions = [last] if done is None else [d for d in self.calendar.sessions(done, last) if d > done]
        undecided: dict[date, list[str]] = {d: names for d in sessions if (names := self._undecided(d))}
        no_eod: dict[date, list[str]] = {
            d: names
            for d in sessions
            if (names := [s.cfg.name for s in self.sleeves if s.cfg.start <= d]) and not self._eod_done(d)
        }
        if missed := sorted({*undecided, *no_eod}):
            title = "missed session" + ("s" if len(missed) > 1 else "")
            text = self._missed_text(undecided, no_eod, last)
            self.alerter.critical(f"{title}: {', '.join(map(str, missed))}", text)
        self._save_session(self._checked_file(), last)

    def _missed_text(
        self, undecided: dict[date, list[str]], no_eod: dict[date, list[str]], last: date
    ) -> str:
        def names(by_day: dict[date, list[str]]) -> str:
            return ", ".join(dict.fromkeys(n for found in by_day.values() for n in found))

        parts = []
        if undecided:
            today, now = self.today(), self.now().astimezone(self.tz).time()
            due = self.paper.decision_time
            next_job = f"the job of {self.calendar.next_session(today)} {due:%H:%M}"
            if self.is_session() and now < due:
                text = f"Nothing to do: the job of {today} {due:%H:%M} makes it up"
            elif self.is_session() and now < LAST_START["decide"]:  # it may be waiting behind this check
                text = (
                    f"Today's decision makes it up if it is still made before {LAST_START['decide']:%H:%M} "
                    f"(by itself, or by hand from {self.paper.eod_time:%H:%M}: `docker compose run --rm cli "
                    f"paper decide`), else {next_job}"
                )
            else:
                text = f"Nothing to do: {next_job} makes it up"
            parts.append(
                f"No decision: {names(undecided)}. {text}. The orders go out at the open after that decision."
            )
        if no_eod:
            text = "Its summary stays missing; the next evening's job doesn't make it up."
            open_ = self.calendar.open_close(self.calendar.next_session(last))[0]
            if last in no_eod and self.now() < open_:
                until = f"{open_.tz_convert(self.tz):%Y-%m-%d %H:%M} ET"
                text = (
                    f"By hand, only before {until} (it records the account as it is then): `docker compose "
                    f"run --rm cli paper eod --date {last}`."
                )
            parts.append(f"No end of day: {names(no_eod)}. {text}")
        for s in self.intraday_sleeves():
            if held := sorted(symbol for symbol, day in s.opened_sessions().items() if day <= last):
                parts.append(
                    f"Held over the close: {s.cfg.name} ({', '.join(held)}). The sleeve sells it as soon as "
                    "the market is open, unless it is halted or stopped."
                )
        return "\n".join(parts)

    def _check_missed_today(self) -> None:
        if not self.is_session():
            return
        session, now = self.today(), self.now().astimezone(self.tz).time()
        if self.paper.submit_time <= now < LAST_SUBMIT:
            for s in self.daily():
                if s.unsent(session) and not s.halted() and s.stop_file() is None:
                    self._mornings[s.cfg.name] = MorningTry(session, problem="not sent after a restart")
        elif now >= LAST_SUBMIT and (names := self._left_over(session, sent=False)):
            self.alerter.critical(f"orders not sent for {session}", f"{', '.join(names)}. {MISSED['submit']}")
        if now >= self.paper.fill_check_time and (names := self._left_over(session, sent=True)):
            self.alerter.critical(
                f"no fill check for {session}", f"{', '.join(names)}. {MISSED['fill_check']}"
            )
        if session == self._last_finished():
            return  # too late to do anything today: `check_missed_sessions` tells it
        if now >= self.paper.decision_time and (names := self._undecided(session)):
            self.alerter.critical(
                f"no decision for {session}",
                f"{', '.join(names)}: the {self.paper.decision_time:%H:%M} job did not run or did not "
                f"finish. {MISSED['decide']}",
            )
        if now >= self.paper.eod_time and not self._eod_done(session):
            self.alerter.critical(
                f"no end of day for {session}",
                f"the {self.paper.eod_time:%H:%M} job did not run or did not finish. {MISSED['eod']}",
            )

    def missed_matters(self, job: str, due: datetime) -> bool:
        """Is a missed run worth an alert? The heartbeat has the health check, a decision or end of day is
        missed only once it can't start any more (`check_missed_sessions` tells it), the clock is looked at
        again at the next time or start, and on a day without a session (or, for the polls, outside its
        hours) the jobs do nothing anyway."""
        if job in ("heartbeat", "decide", "eod", "submit_again", "clock_check"):
            return False
        if job in ("digest", "backup_check"):
            return True
        day = due.astimezone(self.tz).date()
        if not self.calendar.is_session(day):
            return False
        open_, close = self.calendar.open_close(day)
        return job != "intraday" or bool(open_ <= pd.Timestamp(due) < close)

    def backup_check(self) -> None:
        """Is the newest good backup recent? The retrainer makes them; a service that is down can't say so."""
        if problem := too_old(self.system, self.now()):
            self.alerter.critical(
                "no recent backup", f'{problem}. See docs/runbook.md, "No recent backup, or a backup failed".'
            )

    def _clock_file(self) -> Path:
        return self.paper.state_dir / "clock_warned.json"

    def _clock_warnings(self, today: date) -> set[str]:
        """The kinds of check that have warned today; none if the file is missing, damaged or old."""
        noted = {kind for day, kind in self._clock_warned if day == today}
        try:
            saved = json.loads(self._clock_file().read_text(encoding="utf-8"))
            if saved["session"] == today.isoformat():
                noted |= {str(kind) for kind in saved["kinds"]}
        except (OSError, ValueError, KeyError, TypeError):
            pass
        return noted

    def _read_clock_drift(self) -> float | None:
        """From the first sleeve's broker only: all ask the same Alpaca, and a silent one must not hold up the
        other jobs once per sleeve. A slow answer looks like a clock that is behind, so a large difference is
        read twice and the smaller one counts."""
        if not self.sleeves:
            return None
        s = self.sleeves[0]
        try:
            drift = clock_drift_seconds(s.broker, self.now())
            if abs(drift) > self.paper.warn_clock_drift_seconds:
                drift = min(drift, clock_drift_seconds(s.broker, self.now()), key=abs)
        except Exception as exc:  # no answer, or none that makes sense: the next check asks again
            log.warning("%s: clock not checked: %s: %s", s.cfg.name, type(exc).__name__, exc)
            return None
        return drift

    def clock_check(self) -> None:
        """The scheduled look at the clock, named after the time it was due (it can start late)."""
        now = self.now().astimezone(self.tz).time()
        times = sorted(self.paper.clock_check_times)
        due = max((t for t in times if t <= now), default=times[0])
        kind = f"{due:%H:%M}"
        if kind in self._clock_warnings(self.today()):
            return
        if (drift := self._read_clock_drift()) is not None:
            self._warn_clock(kind, drift)

    def _warn_clock(self, kind: str, drift: float) -> None:
        """Only a warning, before the clock is so far off that a sleeve halts at its start check
        (`SleeveRunner.startup`). Once a day for each kind of check, also over restarts: an early warning must
        not silence a later check, when the clock may be worse. It changes nothing in the sleeves."""
        p, today = self.paper, self.today()
        if abs(drift) <= p.warn_clock_drift_seconds:
            return
        noted = self._clock_warnings(today)
        if kind in noted:
            return
        noted.add(kind)
        self._clock_warned = {(today, k) for k in noted}
        self.alerter.warn(
            "the computer's clock is off",
            f"It is {abs(drift):.1f} s {'ahead of' if drift > 0 else 'behind'} Alpaca's clock. Beyond "
            f"{p.max_clock_drift_seconds:g} s a sleeve halts at its next start check (a restart or `paper "
            "resume`) and trades again only after you resume it.\n"
            f"Do this before {p.submit_time:%H:%M} New York time: Windows Settings > Time & language > "
            'Date & time > Sync now. How to check it: docs/runbook.md, "The computer\'s clock is off".',
        )
        path = self._clock_file()
        tmp = path.with_suffix(".tmp")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text(
                json.dumps({"session": today.isoformat(), "kinds": sorted(noted)}), encoding="utf-8"
            )
            tmp.replace(path)
        except OSError as exc:  # then a restart may warn again
            log.warning("clock warning not noted: %s", exc)

    def decide(self) -> None:
        if self.is_session():
            session = self.today()  # one session for all sleeves
            self._each("decide", self.daily(), lambda s: s.decide(session))

    def decide_late(self) -> dict[str, bool]:
        """Today's decision by hand, for the daily sleeves that missed it: name -> has it decided now?

        Only from the end-of-day time, when the scheduled decision is over, to the job's own last start: a
        decision needs its own session's close. A sleeve that has decided is left alone."""
        session, now = self.today(), self.now().astimezone(self.tz).time()
        first, last = self.paper.eod_time, LAST_START["decide"]
        if not self.is_session() or not first <= now < last:
            raise ValueError(
                f"a late decision is possible on a trading day from {first:%H:%M} to {last:%H:%M} (New York)"
            )
        names = self._undecided(session)
        missed = [s for s in self.daily() if s.cfg.name in names]
        self._each("decide", missed, lambda s: s.decide(session))
        return {s.cfg.name: self._decided(s, session) for s in missed}  # one may have been halted just now

    def warm_up(self) -> None:
        """Before the open: load each intraday sleeve's warm-up history, so the first poll is fast."""
        if self.is_session():
            self._each(
                "warm_up", self.intraday_sleeves(), lambda s: self.data.warm(s.run, s.cfg.feed, self.today())
            )

    def submit(self) -> None:
        if self.is_session():
            self._submit(self.daily())

    def _submit(self, sleeves: list[SleeveRunner], *, again: bool = False) -> list[str]:
        """One try. Returns what a later one has managed. A broker without an answer is no alert yet."""
        after = iter(range(len(sleeves) - 1, -1, -1))  # how many sleeves still wait for their turn
        session, managed = self.today(), []

        def act(s: SleeveRunner) -> None:
            waiting = next(after)
            before = self._mornings.get(s.cfg.name)
            morning = MorningTry(session, before.tries + 1 if again and before is not None else 1)
            self._mornings[s.cfg.name] = morning
            sent = 0
            try:
                if not s.ready and not s.halted() and s.stop_file() is None:
                    morning.problem = "the startup checks have not passed: is the broker unreachable?"
                elif again and self.now().astimezone(self.tz).time() >= LAST_SUBMIT:
                    morning.problem = "no time left after the sleeves before it"
                elif again:
                    sent = s.submit_pending(sleeves_after=waiting, again=True)
                    morning.problem = s.unfinished
                else:
                    s.submit_pending(sleeves_after=waiting)
                    morning.problem = s.unfinished
            except BrokerError as exc:
                morning.problem = f"{type(exc).__name__}: {exc}"
            if morning.problem is not None:
                log.warning("%s: orders not sent, try %d: %s", s.cfg.name, morning.tries, morning.problem)
            elif before is not None and again and not s.halted() and s.stop_file() is None:
                at = self.now().astimezone(self.tz)
                tries = f"{before.tries} tries: " if before.tries else ""
                managed.append(f"{s.cfg.name}: {sent} sent at {at:%H:%M}, after {tries}{before.problem}")

        self._each("submit", sleeves, act)
        return managed

    def submit_again(self) -> None:
        """Every minute after `submit_time`: the sleeves whose orders did not get out for want of the broker
        try again. From `LAST_SUBMIT` nothing is sent: one alert names them.

        In runs of its own, so that the other jobs get their turn in between."""
        session = self.today()
        if not self.is_session():
            return
        mornings = self._mornings
        waiting = [
            s
            for s in self.daily()
            if (m := mornings.get(s.cfg.name)) is not None and m.session == session and m.problem is not None
        ]
        if not waiting:
            return
        if self.now().astimezone(self.tz).time() < LAST_SUBMIT:
            if managed := self._submit(waiting, again=True):
                self.alerter.info("orders sent at a later try", "\n".join(managed))
            return
        texts = []
        for s in waiting:
            m = mornings.pop(s.cfg.name)
            orders = s.unsent(session)
            silent = sum(o.state is OrderState.SUBMITTED for o in orders)
            count = str(len(orders)) if orders else "none waiting, but its morning checks did not run"
            if silent:
                count += (
                    f", of which {silent} without an answer: looked for after the open, and sent until "
                    f"{self.paper.fill_check_time:%H:%M} if missing"
                )
            texts.append(f"{s.cfg.name} ({count}) after {m.tries} tries: {m.problem}")
        self.alerter.critical(f"orders not sent for {session}", "\n".join([*texts, MISSED["submit"]]))

    def fill_check(self) -> None:
        if self.is_session():
            # Not for `cash` as a stand-in: an intraday champion's stop is a day order too, and must stay
            sleeves = [s for s in self.daily() if not (self.unfit and s.cfg.name in self.unfit)]
            self._each("fill_check", sleeves, SleeveRunner.check_fills)

    def intraday(self) -> None:
        if not self.is_session():
            return
        self._each("intraday", self.intraday_sleeves(), SleeveRunner.cycle)
        now = self.now()
        open_, close = self.calendar.open_close(self.today())
        if now >= close or now.astimezone(self.tz).time() < self.paper.submit_time:
            return
        every = timedelta(minutes=self.paper.reconcile_minutes)
        due = [
            s
            for s in self.daily()
            if now >= open_ and ((last := s._last_reconcile) is None or now - last >= every)
        ]
        self._each("reconcile", due, lambda s: s.check(now))
        self._each("watch", [s for s in self.daily() if s not in due], lambda s: s.watch(now))

    def _shadow(
        self,
        name: str,
        run: RunConfig,
        feed: Feed,
        start: date,
        session: date,
        sleeve: SleeveConfig | None = None,  # a paper sleeve without keys, tracked as a shadow
    ) -> str:
        if start > session:
            return f"{name} (shadow): starts {start}"
        self.data.refresh(run, feed, start, session)
        like = self.desk.rule_sleeve() if sleeve is None else None  # a challenger may buy like the champion
        result = replay(self.ctx, self.system, run, feed, start, session, sleeve=sleeve, buys_like=like)
        save_result(self.paper.state_dir / "shadows" / name, result)
        return summarize(name, result).line()

    def _model_shadow(self, cfg: ModelShadowConfig, session: date) -> str:
        if cfg.start > session:
            return f"{cfg.name} (model shadow): starts {cfg.start}"
        warn = partial(self.alerter.warn, f"{cfg.name}: record of the predictions")
        forward = ForwardModel(self.ctx, self.system, cfg, warn=warn, now=self.now)
        forward.refresh(session)
        forward.update(session)
        summary = forward.summary()
        forward.dir.mkdir(parents=True, exist_ok=True)
        summary.daily.rename("return").to_csv(forward.dir / "daily.csv", index_label="session")
        info = {"sessions": summary.sessions, "trades": summary.trades, "ic": summary.ic}
        (forward.dir / "summary.json").write_text(json.dumps(info), encoding="utf-8")
        return summary.line()

    # ---------------------------------------------------------------- champion and challengers
    def _champion_runner(self) -> SleeveRunner | None:
        name = self.paper.promotion.champion_sleeve
        return next((s for s in self.sleeves if s.cfg.name == name), None)

    def _promotion(self, session: date) -> str:
        """§8.3 each evening: judge the champion, and a challenger whose one look is due. Its verdict is
        recorded; the best that passes is promoted. On an evening with a demotion nobody is judged: the look
        is taken at the next review, on the same fixed sessions."""
        if unfit := self.unfit.get(self.paper.promotion.champion_sleeve):  # cash only stands in for it
            return f"promotion: nobody is judged, the saved champion can't run ({unfit})"
        runner = self._champion_runner()
        if runner is None:
            return "promotion: champion sleeve not running"
        equity = pd.Series(dtype=float)
        path = runner.dir / "equity.jsonl"
        if path.exists():
            rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
            equity = pd.Series({r["session"]: float(r["equity"]) for r in rows})
        sales = [f for f in runner.oms.fills() if f.side is Side.SELL and not f.by_hand]
        sold = [f.at.astimezone(self.tz).date() for f in sales]
        config = self.desk.champion_config(runner.cfg.strategy_config)
        champion = self.desk.champion_track(runner.cfg.name, config, equity, sold)
        clocks = self._safe(lambda: self._start_clocks(session), "challenger clocks")
        # At the default costs, not the approved ones, nobody is judged: a look can't be repeated.
        blind = self._blind(runner, session)
        review = self.desk.review(champion, judge=self.cost_problem is None and not blind)
        state = self.desk.state() or ChampionState(runner.run.name, config, runner.cfg.start)
        lines = [*review.lines(), *([clocks] if clocks else [])]
        if self.cost_problem is not None:
            lines.append("no challenger is judged while the cost table is broken")
        if blind:
            days = self.paper.split_stop_sessions
            lines.append(f"nobody is judged or demoted: ex-dates not known (for {days} sessions at most)")
        if review.demote and not blind:
            reason = "; ".join(review.champion.reasons)
            return "\n".join([*lines, *self._demote(runner, state, session, champion.run_id, reason)])
        registry, w = self.desk.registry, review.winner
        theirs = w.strategy_config if w is not None else None
        # Checked again before anything is recorded: a look can't be repeated. The next review judges anew.
        if w and theirs and (why := misfit(runner.cfg, theirs, self.system, retry=True)):
            return "\n".join([*lines, f"NOT promoted, {w.name} can't run in this sleeve: {why}"])
        for track, verdict in review.looks:
            if track is w:
                continue  # after its promotion is recorded, so that a crash can't lose it
            why = "; ".join(verdict.reasons) or f"passed every gate, but {w.name if w else ''} did better"
            registry.record_look(track.name, track.clock_key, str(track.forward.index[-1]), verdict.ok, why)
            self.alerter.info(f"{track.name}: judged", verdict.line())
        if w is not None and w.strategy_config is not None:
            new = state.promoted(w.name, w.strategy_config, session)
            verdict = next(v for t, v in review.looks if t is w)
            reason = (
                f"beats {state.name}: P&L {verdict.metrics['p_pnl']:.0%}, "
                f"Sharpe {verdict.metrics['p_sharpe']:.0%} confidence "
                f"over {int(verdict.metrics['sessions'])} sessions"
            )
            registry.record_promotion("promote", w.run_id, champion.run_id, reason)
            registry.record_look(w.name, w.clock_key, str(w.forward.index[-1]), True, reason)
            changed = self._change_champion(runner, new, f"promoted {w.name} over {state.name}: {reason}")
            self._look_at_start_checks()  # now: by the next job the clock may have been corrected
            lines.append(f"{'PROMOTED' if changed else 'NOT promoted (see the alert):'} {w.name}")
        return "\n".join(lines)

    def _demote(
        self, runner: SleeveRunner, state: ChampionState, session: date, run_id: str, reason: str
    ) -> list[str]:
        """To the previous champion, or to cash. `run_id`: the demoted strategy's reference run."""
        lines: list[str] = []
        new = state.demoted(session, self.paper.promotion.cash_config)
        cash = self.paper.promotion.cash_config
        # `retry`: a file that can't be read now sends nobody to cash; the next review tries again
        if why := misfit(runner.cfg, new.strategy_config, self.system, retry=True):
            lines.append(f"{new.name} can't take over: {why}")
            new = ChampionState("cash", cash, session)
        if why := misfit(runner.cfg, new.strategy_config, self.system, retry=True):
            runner.halt(f"{state.name} is demoted, but cash can't take over: {why}")
            return [*lines, f"{state.name} HALTED instead of demoted: {why}"]
        fallback = self.desk.demotion_reference(load_run_config(new.strategy_config))[0]
        if not self._change_champion(runner, new, f"demoted {state.name} -> {new.name}: {reason}"):
            return [*lines, f"NOT demoted (see the alert): {state.name}"]
        try:
            self.desk.registry.record_promotion("demote", run_id, fallback, reason)
        except Exception as exc:  # the demotion holds; the registry lacks its entry
            log.exception("demotion of %s", state.name)
            missing = f"demoted, but not in the registry: {state.name} -> {new.name}"
            self.alerter.critical(
                missing,
                f"The demotion holds: the sleeve has {new.name} now and trades it from its next decision, "
                "unless another alert says that it is halted. Only the entry in the research registry is "
                "missing, so it still names the old champion. Nothing to do on Alpaca. Ask Claude to add the "
                f"entry (docs/runbook.md).\n{type(exc).__name__}: {exc}",
            )
        self._look_at_start_checks()  # after the record, as an alert can take half a minute
        return [*lines, f"DEMOTED {state.name} -> {new.name}"]

    def _start_clocks(self, session: date) -> str:
        self.desk.start_clocks(max(session, self.today()))  # an old session rerun by hand can't backdate one
        return ""

    def _change_champion(self, runner: SleeveRunner, state: ChampionState, why: str) -> bool:
        """Swap the champion sleeve's strategy now (jobs run one at a time); positions carry over and the
        new strategy's targets rebalance them at its next decision. False, with nothing changed or saved, if
        the sleeve can't run it: a saved champion that doesn't fit would stop the sleeve at every start."""
        if problem := misfit(runner.cfg, state.strategy_config, self.system):
            self.alerter.critical("champion not changed", f"{why}\nThe sleeve can't run it: {problem}")
            return False
        state.save(self.paper.promotion.state_file)
        journal(why, self.paper.state_dir / "journal.md", self.now())
        self.alerter.warn("champion changed", why)
        try:  # after the alert: a crash in between reports twice, never not at all
            champion_seen.write(self._champion_file(), champion_seen.seen_now(state, self.now()))
        except Exception:
            log.exception("the new champion was not recorded: the next start reports it again")
        runner.close()
        saved = runner.dir / "strategy_state.pkl"
        if saved.exists():  # the old strategy's variables mean nothing to the new one
            saved.replace(aside(saved, runner.version))
        new = SleeveRunner(
            runner.cfg, load_run_config(state.strategy_config), self.system, runner.broker, self.data,
            self.alerter, self.calendar, now=self.now,
        )  # fmt: skip
        new.risk.no_entries = runner.risk.no_entries
        new.startup()
        self.sleeves[self.sleeves.index(runner)] = new
        return True

    def _ex_dates(self, s: SleeveRunner, session: date) -> str:
        """Dividends and unbooked splits of a daily sleeve's stocks (`ex_dates.py`), from the stored actions:
        no request. A split is told every evening until a person confirms its amount. While this fails, or a
        held stock's actions aren't stored, `_blind` holds demotions back."""
        s.oms.set_value(BLIND_KEY, s.oms.get_value(BLIND_KEY) or session.isoformat())
        store, paper, there = self.ctx.actions, "live" not in s.broker.name, s.broker.positions()
        actions = store.read({x.symbol for f in s.oms.fills() for x in (f, f.as_traded())})
        unknown = sorted(store.missing(list(there), session, session))
        lines = [f"ex-dates not known yet: {', '.join(unknown)}"] if unknown else []
        events = held_into(s.oms, actions, session)
        lines += dividend_lines(events, session, paper)
        note_splits(s.oms, there, events, s.dir, self._opens, self.now())
        champion = s.cfg.name == self.paper.promotion.champion_sleeve
        for split in read_splits(s.dir).values():
            if not split.confirmed:
                lines.append(f"split not booked: {split.text()}")
                body = split.alert(s.cfg.name, paper=paper, champion=champion)
                self.alerter.critical(f"{s.cfg.name}: split not booked by Alpaca", body)
        if not unknown:
            s.oms.set_value(BLIND_KEY, "")
        return "\n  ".join(lines)

    def _blind(self, s: SleeveRunner, session: date) -> bool:
        """A split may be unknown since a few sessions. Not longer: a lasting fault must protect nobody."""
        since = s.oms.get_value(BLIND_KEY)
        first = date.fromisoformat(since) if since else None
        limit = self.paper.split_stop_sessions
        return first is not None and len(self.calendar.sessions(first, session)) <= limit

    def _tracking(self, s: SleeveRunner, session: date) -> str:
        cfg = s.cfg
        if cfg.start > session:
            return f"tracking: starts {cfg.start}"
        broker, at_close = self._equity(s)
        equity = {**broker, **at_close}
        # Both start with the account's equity at the last close before the start (a sleeve may have traded
        # earlier); the first equity on record if there is no such close.
        earlier = [d for d in equity if d < cfg.start]
        first = s.oms.get_value(EQUITY_START_KEY)
        start_equity = equity[max(earlier)] if earlier else float(first) if first else None
        self.data.refresh(s.run, cfg.feed, cfg.start, session)
        sim = replay(
            self.ctx, self.system, s.run, cfg.feed, cfg.start, session,
            starting_cash=start_equity, sleeve=cfg,
            gross_counts_pending=self.paper.replay_gross_counts_pending,
        )  # fmt: skip
        fills, orders = s.oms.fills(), s.oms.orders()
        kept, early = split_early(fills, orders, cfg.start)
        tracking = compare(sim, [f.as_traded() for f in kept], broker, early, at_close)
        folder = s.dir / "tracking"
        folder.mkdir(parents=True, exist_ok=True)
        tracking.sessions.to_csv(folder / "sessions.csv", index=False)
        tracking.fills.to_csv(folder / "fills.csv", index=False)
        decided = self._decided_bars(s, session)
        if not decided:
            stop, halted = s.stop_file(), s.halted()
            why = f"halted: {halted}" if halted else f"{stop} exists" if stop else "missed, or not made yet"
            return (
                f"{tracking.line()}\n  orders not compared with the replay: no decision on {session} ({why})"
            )
        lines = [tracking.line()]
        result = order_changes(sim, orders, fills, session, decided, intraday=s.intraday)
        if result.changed:
            lines.append(f"orders differ from the replay on final bars: {', '.join(result.changed)}")
            self.alerter.warn(f"{cfg.name}: order parity mismatch", lines[-1])
        if result.skipped:
            lines.append(
                f"{result.skipped} purchases of the replay not compared: the sleeve made no decision in time "
                "on their bars"
            )
        return "\n  ".join(lines)

    def _decided_bars(self, s: SleeveRunner, session: date) -> set[pd.Timestamp]:
        """The session's bars the sleeve has decided on by now. Not those it saw too late to buy (after an
        outage); a daily decision made after this evening's job isn't there yet."""
        bars = {pd.Timestamp(d["at"]) for _, _, d in s.oms.events("decision")}
        late = {pd.Timestamp(d["bar"]) for _, _, d in s.oms.events("stale_bar")}
        return {b for b in bars - late if b.tz_convert(self.tz).date() == session}

    @staticmethod
    def _equity(s: SleeveRunner) -> tuple[dict[date, float], dict[date, float]]:
        """The paper account at each session's end: by the broker, and at the official close where that was
        recorded (since 2026-12-23). The last record of a session counts."""
        path = s.dir / "equity.jsonl"
        if not path.exists():
            return {}, {}
        lines = path.read_text(encoding="utf-8").splitlines()
        last = {date.fromisoformat(r["session"]): r for r in (json.loads(line) for line in lines if line)}
        broker = {d: float(r["equity"]) for d, r in last.items()}
        return broker, {d: float(r["equity_at_close"]) for d, r in last.items() if "equity_at_close" in r}

    def _official(self, symbols: list[str], session: date, column: str) -> dict[str, float]:
        """The session's official prices (SIP daily bars). A report must not fail for want of them."""
        try:
            bars = self.ctx.cache.get_bars(symbols, session, session, Timeframe.DAY1, feed=Feed.SIP)
        except Exception as exc:
            log.warning("no %s prices for %s: %s: %s", column, session, type(exc).__name__, exc)
            return {}
        names = bars.index.get_level_values("symbol")
        return {str(n): float(p) for n, p in zip(names, bars[column], strict=True)}

    def _opens(self, symbols: list[str], session: date) -> dict[str, float]:
        """To tell the overnight move from the cost of a fill (else the summary uses the last close)."""
        return self._official(symbols, session, "open")

    def _closes(self, symbols: list[str], session: date) -> dict[str, float]:
        """To value the paper account as its replay is valued."""
        return self._official(symbols, session, "close")

    def _parity(self, s: SleeveRunner, session: date) -> str:
        path = s.dir / "signals" / f"{session.isoformat()}.parquet"
        if not path.exists():
            return "parity: no live decisions today"
        live = pd.read_parquet(path)
        start = self.calendar.offset_sessions(session, -(s.run.warmup_sessions + EXTRA_SESSIONS))
        self.data.refresh(s.run, s.cfg.feed, start, session)  # the day's bars may not be cached yet
        hist = historical_features(self.ctx, self.system, s.run, s.cfg.feed, start, session)
        result = check_parity(
            live,
            hist,
            self.paper.parity_tolerance,
            alert_bps=self.paper.parity_alert_bps,
            alert_sd=self.paper.parity_alert_sd,
        )
        if result.alerts:
            self.alerter.warn(f"{s.cfg.name}: feature parity mismatch", result.line())
        return result.line()

    def end_of_day(self, session: date | None = None) -> str:
        """Reconcile, replay shadows, compare paper with simulation, check parity; send the summary."""
        session = session or self.today()
        if not self.calendar.is_session(session):
            return ""
        lines: list[str] = []
        for s in self.sleeves:
            report = partial(s.end_of_day, session, self._opens, self._closes)
            lines.append(self._safe(lambda r=report: r().line(), f"{s.cfg.name} end of day"))  # type: ignore[misc]
            if not s.intraday and (text := self._safe(partial(self._ex_dates, s, session), "ex-dates")):
                lines.append(f"  {text}")
            if s.cfg.name in self.unfit:
                lines.append("  not compared with a replay: the saved champion can't run")
                continue
            lines.append("  " + self._safe(partial(self._tracking, s, session), f"{s.cfg.name} tracking"))
            lines.append("  " + self._safe(partial(self._parity, s, session), f"{s.cfg.name} parity"))
        shadows: list[tuple[SleeveConfig | ShadowConfig, SleeveConfig | None]] = [
            *((c, c) for c in self.shadow_only),
            *((h, None) for h in self.paper.shadows),
        ]
        for cfg, sleeve in shadows:
            name, run = cfg.name, load_run_config(cfg.strategy_config)
            shadow = partial(self._shadow, name, run, cfg.feed, cfg.start, session, sleeve)
            lines.append(self._safe(shadow, name))
        for m in self.paper.model_shadows:
            lines.append(self._safe(partial(self._model_shadow, m, session), m.name))
        lines.append(self._safe(partial(self._promotion, session), "promotion", critical=True))
        lines.append(
            self._safe(partial(costs_end_of_day, self.system, self.calendar, session, self.now()), "costs")
        )
        summary = "\n".join(lines)
        self.alerter.info(f"Daily summary {session}", summary)
        if self.calendar.next_session(session).month != session.month:
            self._safe(partial(self._refresh_universe, session), "universe refresh")
            self._safe(partial(self._compare_costs, session), "cost comparison")
        self._record_eod(session)
        return summary

    def _record_eod(self, session: date) -> None:
        """The latest finished end of day, for `check_missed_today` (an older one run by hand keeps it)."""
        path = self._eod_file()
        if path.exists() and self._eod_done(session):
            return
        self._save_session(path, session)

    def _compare_costs(self, session: date) -> str:
        """Monthly (§3.3): what the paper fills cost against the model. It changes no cost; an alert if they
        are worse."""
        result = compare_now(self.system, session)
        if result is None:
            return "cost comparison: not enough fills yet"
        text = f"{result.fills} fills, pooled {result.pooled_bps:+.2f} bps per side; the costs in use stay"
        worse = worse_than_model(result, self.system.costs)
        if worse:
            self.alerter.warn("paper fills worse than the cost model", "\n".join([text, *worse]))
        else:
            self.alerter.info("paper fills compared with the cost model", text)
        return f"cost comparison: {text}"

    def review(self, session: date | None = None) -> str:
        """The deterministic daily review (§9.1): report, alert, journal line."""
        session = session or self.today()
        if not self.calendar.is_session(session):
            return ""
        if session == self.today():
            self.wait_for_retrainer()
        daily = DailyReview(self.system, registry=self.desk.registry, now=self.now)
        result = daily.run(session)
        daily.write(result)
        journal(result.journal_line(), self.paper.state_dir / "journal.md", self.now())
        send = {"critical": self.alerter.critical, "warn": self.alerter.warn}.get(
            result.level, self.alerter.info
        )
        send(f"Daily review {session}", result.summary())
        return result.summary()

    def wait_for_retrainer(self) -> None:
        """After the computer slept, its last beat is old until it beats again: give it the time to."""
        waited, limit = 0.0, self.system.review.retrainer_silent_minutes
        while waited < RETRAINER_WAIT_SECONDS and retrainer_silent(self.paper.logs_dir, self.now(), limit):
            self.sleep(RETRAINER_POLL_SECONDS)
            waited += RETRAINER_POLL_SECONDS
            self.progress()  # the wait has an end, so the runner may beat

    def digest(self) -> str:
        """The weekly digest for the research agent (§9.2), up to the latest session."""
        today = self.today()
        end = today if self.calendar.is_session(today) else self.calendar.previous_session(today)
        digest = WeeklyDigest(self.system, self.desk.registry, self.calendar)
        return str(digest.write(end, self.system.review.digest_path))

    def _refresh_universe(self, session: date) -> str:
        result = build_universe_pipeline(self.ctx, end=session)
        self.alerter.info("stock universe refreshed", f"{len(result.universe)} rows through {session}")
        return "universe refreshed"

    def _safe(self, fn: Callable[[], str], what: str, critical: bool = False) -> str:
        """`critical`: without `what` no demotion works that evening."""
        self.progress()  # the evening reports take longer than the heartbeat may be old
        started = clock.perf_counter()
        try:
            return fn()
        except Exception as exc:  # one failing report must not stop the others
            tell = self.alerter.critical if critical else self.alerter.warn
            tell(f"{what} failed", f"{type(exc).__name__}: {exc}")
            log.exception("%s failed", what)
            return f"{what}: failed ({type(exc).__name__})"
        finally:
            log.info("end of day, %s: %.1f s", what, clock.perf_counter() - started)

    def close(self) -> None:
        for s in self.sleeves:
            s.close()


def _thread_stacks() -> str:
    names = {t.ident: t.name for t in threading.enumerate()}
    return "\n".join(
        f"Thread {names.get(ident, ident)}:\n{''.join(traceback.format_stack(frame))}"
        for ident, frame in sys._current_frames().items()
    )


def _stalled(service: PaperService, name: str, seconds: float, worker: int) -> None:
    """The watchdog: every thread's stack to stalls.log, the stuck job's own stack in the alert."""
    faulthandler.cancel_dump_traceback_later()  # Python can run: the unlocked fallback is not needed
    frame = sys._current_frames().get(worker)
    stack = "".join(traceback.format_stack(frame)[-12:]) if frame is not None else "(thread gone)"
    path = service.paper.logs_dir / "stalls.log"
    with path.open("a", encoding="utf-8") as f:
        f.write(f"--- paper job {name} still running after {seconds:g} s ({service.now().isoformat()})\n")
        f.write(_thread_stacks() + "\n")
    log.error("paper job %s still running after %g s:\n%s", name, seconds, stack)
    service.alerter.critical(
        f"paper job {name} stalled",
        f"still running after {seconds:g} s; every thread's stack is in {path}\n{stack[-1500:]}",
    )


def guarded(service: PaperService, name: str, fn: Callable[[], object]) -> Callable[[], None]:
    """A job wrapper: any exception is alerted, never propagated into the scheduler; a job that runs
    past its stall limit is reported while it is still stuck (one worker: it blocks every other job).

    The watchdog is a timer thread. If it cannot run (stuck code holding the GIL), faulthandler's C
    thread writes the stacks a little later instead: it reads frames without the GIL, which is only
    safe when no thread can run Python, so it is armed as a fallback and cancelled otherwise."""
    p = service.paper
    seconds = p.stall_seconds.get(name, p.default_stall_seconds)

    def job() -> None:
        path = p.logs_dir / "stalls.log"
        path.parent.mkdir(parents=True, exist_ok=True)
        timer = threading.Timer(seconds, _stalled, (service, name, seconds, threading.get_ident()))
        timer.daemon = True
        with path.open("a", encoding="utf-8") as fallback:
            faulthandler.dump_traceback_later(seconds + p.stall_fallback_seconds, file=fallback)
            timer.start()
            try:
                with service.progress.job(seconds):
                    fn()
            except Exception as exc:  # a job must never take the scheduler down
                tb = traceback.format_exc(limit=5)
                service.alerter.critical(
                    f"paper job {name} failed", f"{type(exc).__name__}: {exc}\n{tb[-1500:]}"
                )
            finally:
                timer.cancel()
                faulthandler.cancel_dump_traceback_later()

    job.__name__ = f"job_{name}"
    return job


def build_scheduler(service: PaperService) -> ServiceScheduler:
    p = service.paper
    tz = p.timezone
    # One worker: jobs never overlap (each sleeve's order database and broker state are used by one job
    # at a time); a missed run is coalesced into the next.
    sched = ServiceScheduler(
        "paper", tz, service.alerter.critical, matters=service.missed_matters, advice=MISSED
    )

    def cron(t: time) -> CronTrigger:
        return CronTrigger(day_of_week="mon-fri", hour=t.hour, minute=t.minute, timezone=tz)

    review = service.system.review
    due = {"decide": p.decision_time, "submit": p.submit_time, "eod": p.eod_time, "review": review.run_at}
    grace = {name: grace_until(name, due[name], last) for name, last in LAST_START.items()}
    grace["digest"] = DIGEST_GRACE_SECONDS
    first = datetime.combine(date.min, p.submit_time)
    last = datetime.combine(date.min, LAST_SUBMIT) + timedelta(minutes=1)  # if 09:27 was just missed
    again = [first + timedelta(minutes=m) for m in range(1, int((last - first).total_seconds()) // 60 + 1)]
    grace["submit_again"] = grace_until("submit_again", last.time(), LAST_TOLD)
    digest = CronTrigger(day_of_week=review.digest_weekday, hour=review.digest_hour, timezone=tz)
    clock_times = OrTrigger(
        [CronTrigger(hour=t.hour, minute=t.minute, timezone=tz) for t in p.clock_check_times]
    )
    jobs: list[tuple[str, Callable[[], object], object]] = [
        ("decide", service.decide, cron(p.decision_time)),
        ("warm_up", service.warm_up, cron(p.warmup_time)),
        ("submit", service.submit, cron(p.submit_time)),
        ("submit_again", service.submit_again, OrTrigger([cron(t.time()) for t in again])),
        ("fill_check", service.fill_check, cron(p.fill_check_time)),
        ("eod", service.end_of_day, cron(p.eod_time)),
        ("review", service.review, cron(review.run_at)),
        ("digest", service.digest, digest),
        ("intraday", service.intraday, CronTrigger(second=p.poll_second, timezone=tz)),
        ("heartbeat", service.beat, IntervalTrigger(seconds=30, timezone=tz)),
        ("clock_check", service.clock_check, clock_times),
    ]
    grace["clock_check"] = CLOCK_CHECK_GRACE_SECONDS
    if service.backups:
        check = service.system.backup.check_time
        daily = CronTrigger(hour=check.hour, minute=check.minute, timezone=tz)
        jobs.append(("backup_check", service.backup_check, daily))
        grace["backup_check"] = BACKUP_CHECK_GRACE_SECONDS
    for name, fn, trigger in jobs:
        sched.add(
            name,
            guarded(service, name, fn),
            trigger,
            grace=grace.get(name, GRACE_SECONDS),
            frequent=name in ("intraday", "heartbeat"),
        )
    return sched
