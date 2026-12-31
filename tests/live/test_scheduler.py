"""The paper service end to end on mocked data and a simulated broker; the job schedule."""

from __future__ import annotations

import json
import shutil
import sqlite3
import threading
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
import yaml

from tests.data.mock_api import MockApi, config_for, make_context
from tests.live.conftest import Clock, utc
from walkforward.backup.state import LastBackup, save_last
from walkforward.config import (
    CostCalibrationConfig,
    LiveOrderType,
    ModelShadowConfig,
    PaperConfig,
    PromotionConfig,
    RunConfig,
    ShadowConfig,
    SleeveConfig,
    SystemConfig,
)
from walkforward.costs.calibration import CostFit
from walkforward.data.bars import Feed
from walkforward.data.lost_files import LOST_FILES
from walkforward.engine.orders import Side
from walkforward.live import champion_seen, fits, scheduler
from walkforward.live.brokers.base import BrokerUnavailableError, LiveOrderKind, LiveTif, OrderState
from walkforward.live.brokers.sim import Failure, SimLiveBroker
from walkforward.live.champion import Review
from walkforward.live.driver import StrategyDriver
from walkforward.live.ex_dates import confirm, read_splits, write_split
from walkforward.live.guards import ModeGuardError
from walkforward.live.jobs import ServiceScheduler
from walkforward.live.oms import FillRecord, OrderIntent
from walkforward.live.promotion import SWING, ChampionState, Track, Verdict
from walkforward.live.runner import EQUITY_START_KEY, LAST_TICK_KEY, WAITING_KEY
from walkforward.live.scheduler import PaperService, build_scheduler, guarded
from walkforward.live.shadow import compare, replay
from walkforward.live.state_owner import Owner, marked
from walkforward.monitoring import heartbeat
from walkforward.monitoring.alerts import Alert, Alerter, FileSink, NotDeliveredError
from walkforward.monitoring.heartbeat import heartbeat_age_seconds, write_heartbeat
from walkforward.secrets import Secrets
from walkforward.strategies.buy_hold import BuyAndHold

KEYS = Secrets.model_validate({"alpaca_api_key": "k", "alpaca_secret_key": "s"})


def write_config(tmp_path: Path, name: str = "bh", strategy: str = "buy_hold") -> Path:
    path = tmp_path / f"{name}.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "name": name,
                "strategy": strategy,
                "params": {"weight": 0.1} if strategy == "buy_hold" else {},
                "symbols": "SPY",
                "timeframe": "1Day",
                "feed": "sip",
                "start": "2016-03-01",
            }
        )
    )
    return path


def system_with(tmp_path: Path, **paper_kw: object) -> SystemConfig:
    cfg = config_for(tmp_path / "data")
    strategy = write_config(tmp_path)
    sleeve = SleeveConfig(
        name="bh", strategy_config=strategy, feed=Feed.SIP, start=date(2016, 6, 1),
        order_type=LiveOrderType.LIMIT_ON_OPEN, limit_offset_bps=300,
    )  # fmt: skip
    shadow = ShadowConfig(name="bh_shadow", strategy_config=strategy, feed=Feed.SIP, start=date(2016, 6, 1))
    paper = PaperConfig.model_validate(
        {"state_dir": tmp_path / "live", "logs_dir": tmp_path / "logs", "sleeves": [sleeve.model_dump()],
         "shadows": [shadow.model_dump()], **paper_kw}
    )  # fmt: skip
    cc = CostCalibrationConfig(
        spreads_dir=tmp_path / "costs" / "spreads", sip_spreads_dir=tmp_path / "costs" / "spreads_sip",
        reports_dir=tmp_path / "reports",
    )  # fmt: skip
    research = cfg.research.model_copy(
        update={"registry": tmp_path / "registry.db", "runs_dir": tmp_path / "runs"}  # never the real one
    )
    return cfg.model_copy(update={"paper": paper, "cost_calibration": cc, "research": research})


@pytest.fixture
def svc(tmp_path: Path):  # type: ignore[no-untyped-def]
    clock = Clock(utc(date(2016, 6, 28), 9, 0))
    system = system_with(tmp_path)
    ctx = make_context(tmp_path / "data", MockApi(), now=clock)
    broker = SimLiveBroker(cash=100_000, now=clock.now)
    alerter = Alerter(FileSink(tmp_path / "logs" / "alerts.log"), dedupe_minutes=0, now=clock)
    service = PaperService(
        system, KEYS, ctx, alerter, now=clock, broker_factory=lambda k, s: broker, environ={}, root=tmp_path
    )
    yield service, clock, broker
    service.close()
    ctx.close()


def at(clock: Clock, broker: SimLiveBroker, when) -> None:  # type: ignore[no-untyped-def]
    clock.now = when
    broker.now = when


def alerts(svc: PaperService) -> str:
    return (svc.paper.logs_dir / "alerts.log").read_text(encoding="utf-8")


def test_the_start_reports_incomplete_added_actions_once(svc) -> None:  # type: ignore[no-untyped-def]
    service, _, _ = svc
    service.startup()
    assert "added corporate actions" not in alerts(service)
    service.ctx.added_problem = "x.yaml is missing"
    service.startup()
    assert alerts(service).count("added corporate actions incomplete") == 1
    assert "x.yaml is missing" in alerts(service)
    assert all(s.ready and s.risk.no_entries is None for s in service.sleeves)


def test_lost_prices_alert_and_stop_the_decision_but_not_the_service(  # type: ignore[no-untyped-def]
    svc, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, clock, broker = svc
    monkeypatch.setattr("walkforward.data.lost_files.time.sleep", lambda _s: None)
    at(clock, broker, utc(date(2016, 6, 28), 16, 20))
    service.startup()
    assert LOST_FILES not in alerts(service)
    service.decide()
    before = {o.client_order_id for o in service.sleeves[0].oms.orders()}
    assert before
    shutil.rmtree(tmp_path / "data" / "bars")
    ctx = make_context(tmp_path / "data", MockApi(), now=clock, whatever_lost=True)
    service.ctx = service.data.ctx = ctx
    at(clock, broker, utc(date(2016, 6, 29), 16, 20))
    service.startup()
    assert alerts(service).count(LOST_FILES) == 1
    assert "data forget-lost" in alerts(service)
    assert all(s.ready for s in service.sleeves)  # stops, loss limits and `flatten` go on
    service.sleeves[0].sleep = lambda _: None
    service.decide()
    assert "LostFilesError" in alerts(service)
    assert {o.client_order_id for o in service.sleeves[0].oms.orders()} == before
    ctx.close()


def test_a_failed_repeat_for_corporate_actions_reaches_the_alerts(svc) -> None:  # type: ignore[no-untyped-def]
    service, _, _ = svc
    service.ctx.actions._not_repeated(OSError("down"))
    assert "corporate actions not asked again" in alerts(service)


def test_the_start_reports_an_ignored_cost_table(svc, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    service, _, _ = svc
    file = tmp_path / "calibrated.yaml"
    costs = service.system.costs.model_copy(update={"calibration_file": file})
    service.system = service.system.model_copy(update={"costs": costs})
    service.startup()
    assert "cost table ignored" not in alerts(service)
    file.write_text("half_spread_by_symbol: {SPY: 1.0}\n", encoding="utf-8")
    service.startup()
    assert alerts(service).count("cost table ignored") == 1
    assert "calibrated.yaml" in alerts(service)


def test_a_daily_sleeve_meets_its_loss_limit_in_the_afternoon(svc) -> None:  # type: ignore[no-untyped-def]
    service, clock, broker = svc
    service.startup()
    day1, day2 = date(2016, 6, 28), date(2016, 6, 29)
    at(clock, broker, utc(day1, 16, 20))
    service.decide()
    at(clock, broker, utc(day2, 9, 20))
    service.submit()
    broker.process({"SPY": 200.0})
    at(clock, broker, utc(day2, 14, 0))
    service.intraday()
    [sleeve] = service.sleeves
    assert not sleeve.halted()
    broker.last_equity = 200_000
    at(clock, broker, utc(day2, 14, 14))
    service.intraday()  # between two checks
    assert not sleeve.halted()
    at(clock, broker, utc(day2, 14, 15))
    service.intraday()  # seen
    assert not sleeve.halted()
    at(clock, broker, utc(day2, 14, 16))
    service.intraday()  # confirmed a minute later
    assert "daily loss limit" in (sleeve.halted() or "")
    [exit_] = broker.open_orders()
    assert (exit_.symbol, exit_.side) == ("SPY", Side.SELL)


@pytest.mark.parametrize("minute", [21, 31])
def test_a_stop_file_is_noticed_within_a_minute_by_a_daily_sleeve(svc, minute: int) -> None:  # type: ignore[no-untyped-def]
    service, clock, broker = svc
    service.startup()
    at(clock, broker, utc(date(2016, 6, 28), 16, 20))
    service.decide()
    at(clock, broker, utc(date(2016, 6, 29), 9, 20))
    service.submit()
    service.sleeves[0].reconcile(clock.now)
    assert len(broker.open_orders()) == 1
    (service.paper.state_dir / "STOP").touch()
    at(clock, broker, utc(date(2016, 6, 29), 9, 19))
    service.intraday()  # before the orders' time nobody looks
    assert len(broker.open_orders()) == 1
    at(clock, broker, utc(date(2016, 6, 29), 9, minute))
    service.intraday()
    assert broker.open_orders() == []


def test_full_day(svc) -> None:  # type: ignore[no-untyped-def]
    service, clock, broker = svc
    service.startup()
    assert "bh (bh@" in alerts(service)
    assert "bh_shadow: shadow" in alerts(service)
    day1, day2 = date(2016, 6, 28), date(2016, 6, 29)
    at(clock, broker, utc(day1, 16, 20))
    service.decide()
    sleeve = service.sleeves[0]
    [order] = sleeve.oms.orders(open_only=True)
    assert order.quantity == 50  # 10% of 100k at $200
    at(clock, broker, utc(day2, 9, 20))
    service.submit()
    broker.process({"SPY": 200.0})
    at(clock, broker, utc(day2, 9, 45))
    service.fill_check()
    at(clock, broker, utc(day2, 10, 0))
    service.intraday()  # daily sleeves reconcile during the session
    assert sleeve._last_reconcile == clock.now
    at(clock, broker, utc(day2, 16, 20))
    service.decide()
    at(clock, broker, utc(day2, 16, 30))
    summary = service.end_of_day()
    assert "bh: equity 100,000" in summary
    assert "tracking: paper 100,000 at the official close (broker at the day's end: 100,000)" in summary
    assert "parity:" in summary
    assert "bh_shadow (shadow): equity" in summary
    assert (service.paper.state_dir / "shadows" / "bh_shadow" / "equity.csv").exists()
    assert (sleeve.dir / "tracking" / "sessions.csv").exists()
    assert "Daily summary 2016-06-29" in alerts(service)
    assert "costs: 0/200 marketable fills for the comparison; default costs in use" in summary
    assert (tmp_path_of(service) / "reports" / "2016-06-29.md").exists()
    service.heartbeat()
    assert (service.paper.logs_dir / "heartbeat" / "runner.json").exists()


def test_month_end_refreshes_universe_and_failures_are_reported(svc, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    service, clock, broker = svc
    service.startup()
    calls: list[date] = []

    def refresh(session: date) -> str:
        calls.append(session)
        return "ok"

    monkeypatch.setattr(service, "_refresh_universe", refresh)
    fits: list[date] = []

    def calibrate(session: date) -> str:
        fits.append(session)
        return "ok"

    monkeypatch.setattr(service, "_compare_costs", calibrate)

    def boom(*a: object) -> str:
        raise RuntimeError("replay broke")

    monkeypatch.setattr(service, "_shadow", boom)
    at(clock, broker, utc(date(2016, 6, 30), 16, 30))
    summary = service.end_of_day()
    assert calls == [date(2016, 6, 30)]
    assert fits == [date(2016, 6, 30)]
    assert "bh_shadow: failed (RuntimeError)" in summary
    assert "bh_shadow failed" in alerts(service)


def test_non_sessions_do_nothing(svc) -> None:  # type: ignore[no-untyped-def]
    service, clock, broker = svc
    service.startup()
    at(clock, broker, utc(date(2016, 7, 4), 16, 30))  # Independence Day
    service.decide()
    service.submit()
    service.fill_check()
    service.intraday()
    assert service.end_of_day() == ""
    assert service.sleeves[0].oms.orders() == []


def test_shadow_before_start_and_parity_without_decisions(svc) -> None:  # type: ignore[no-untyped-def]
    service, *_ = svc
    service.startup()
    s = service.sleeves[0]
    assert service._parity(s, date(2016, 6, 27)) == "parity: no live decisions today"
    assert "starts 2016-06-01" in service._tracking(s, date(2016, 5, 31))
    assert "starts 2016-06-01" in service._shadow("x", s.run, s.cfg.feed, date(2016, 6, 1), date(2016, 5, 31))


def test_missing_keys_make_sleeves_shadow_only(tmp_path: Path) -> None:
    system = system_with(tmp_path)
    ctx = make_context(tmp_path / "data", MockApi(), offline=True)
    alerter = Alerter(FileSink(tmp_path / "a.log"))
    service = PaperService(system, Secrets(), ctx, alerter, environ={}, root=tmp_path)
    assert service.sleeves == []
    assert [c.name for c in service.shadow_only] == ["bh"]
    service.startup()
    assert "shadow only (no ALPACA_API_KEY" in (tmp_path / "a.log").read_text(encoding="utf-8")
    with pytest.raises(ModeGuardError):
        PaperService(system, Secrets(), ctx, alerter, environ={"LIVE_TRADING_ENABLED": "true"}, root=tmp_path)
    ctx.close()


def test_schedule_and_guarded_jobs(svc) -> None:  # type: ignore[no-untyped-def]
    service, *_ = svc
    sched = build_scheduler(service)
    assert {j.id for j in sched.get_jobs()} == {
        "decide",
        "warm_up",
        "submit",
        "submit_again",
        "fill_check",
        "eod",
        "review",
        "digest",
        "intraday",
        "heartbeat",
        "clock_check",
    }
    decide = sched.get_job("decide").trigger
    assert "hour='16'" in str(decide)
    assert "minute='20'" in str(decide)
    grace = {j.id: j.misfire_grace_time for j in sched.get_jobs()}
    assert grace == {
        "submit": 7 * 60,  # 09:20 to 09:27, never later
        "submit_again": 632 * 60,  # late runs only tell what was not sent
        "decide": 220 * 60,  # the evening jobs: to 20:00
        "eod": 210 * 60,
        "review": 150 * 60,
        "digest": 3600,
        "clock_check": 90 * 60,  # 07:30 to 09:00
        **dict.fromkeys(("warm_up", "fill_check", "intraday", "heartbeat"), 120),
    }

    def broken() -> None:
        raise ValueError("bad")

    job = guarded(service, "x", broken)
    job()  # never raises
    assert "paper job x failed" in alerts(service)
    assert job.__name__ == "job_x"


def test_the_polls_come_at_a_fixed_second_whenever_the_runner_starts(svc) -> None:  # type: ignore[no-untyped-def]
    service, *_ = svc
    service.paper = service.paper.model_copy(update={"poll_second": 9})
    trigger = build_scheduler(service).get_job("intraday").trigger

    def after(previous: datetime | None, now: datetime) -> datetime:
        due: datetime = trigger.get_next_fire_time(previous, now)
        return due.astimezone(UTC)

    first = utc(date(2026, 12, 23), 9, 59, 9)
    for second in (0, 8, 9):
        assert after(None, first.replace(second=second)) == first
    assert after(None, first.replace(second=34)) == first + timedelta(minutes=1)
    # A poll of 18 s: the next one still comes a minute after it was due. One of 70 s: the scheduler drops
    # the poll that came due meanwhile (`max_instances` 1); the next one is back on its second.
    assert after(first, first + timedelta(seconds=18)) == first + timedelta(minutes=1)
    assert after(first + timedelta(minutes=1), first + timedelta(seconds=70)) == first + timedelta(minutes=2)


def test_polls_are_logged_only_when_slow(svc, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    service, *_ = svc
    quiet: dict[str, bool] = {}
    add = ServiceScheduler.add

    def watch(self, name, fn, trigger, **kw) -> None:  # type: ignore[no-untyped-def]
        quiet[name] = kw["frequent"]
        add(self, name, fn, trigger, **kw)

    monkeypatch.setattr(ServiceScheduler, "add", watch)
    build_scheduler(service)
    assert {name for name, frequent in quiet.items() if frequent} == {"intraday", "heartbeat"}


def test_a_stalled_job_is_reported_while_it_is_stuck(svc) -> None:  # type: ignore[no-untyped-def]
    # 2026-12-17: the model sleeve's first poll hung the single worker silently for minutes
    service, *_ = svc
    service.paper = service.paper.model_copy(update={"stall_seconds": {"slow": 0.2}})
    release = threading.Event()
    reported = threading.Event()
    critical = service.alerter.critical

    def watch(title: str, body: str = "") -> None:
        critical(title, body)
        reported.set()

    service.alerter.critical = watch
    job = guarded(service, "slow", lambda: release.wait(5))
    worker = threading.Thread(target=job)
    worker.start()
    assert reported.wait(5)  # alerted while the job is still running
    assert worker.is_alive()
    release.set()
    worker.join(5)
    assert "paper job slow stalled" in alerts(service)
    stalls = (service.paper.logs_dir / "stalls.log").read_text(encoding="utf-8")
    assert "paper job slow still running" in stalls
    assert "release.wait" in stalls  # every thread's stack, the stuck one included

    quick = guarded(service, "quick", lambda: None)  # default limit: no report, no dump
    quick()
    assert alerts(service).count("paper job") == 1


def test_warm_up_job_loads_intraday_history_on_sessions(svc, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    service, clock, _ = svc
    warmed: list[tuple[str, date]] = []
    monkeypatch.setattr(service.data, "warm", lambda r, feed, session: warmed.append((r.name, session)))
    sleeve = SimpleNamespace(
        run=SimpleNamespace(name="model"), cfg=SimpleNamespace(feed="iex"), recover=lambda: True
    )
    monkeypatch.setattr(service, "intraday_sleeves", lambda: [sleeve])
    service.warm_up()
    assert warmed == [("model", date(2016, 6, 28))]
    clock.now = utc(date(2016, 7, 2), 9, 0)  # a Saturday
    service.warm_up()
    assert len(warmed) == 1


def tmp_path_of(service: PaperService) -> Path:
    return service.paper.state_dir.parent


def test_paper_fills_are_compared_monthly_and_change_no_cost(svc, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    service, *_ = svc
    before = service.system
    assert service._compare_costs(date(2016, 6, 30)) == "cost comparison: not enough fills yet"
    result = CostFit(datetime(2016, 6, 30, tzinfo=UTC), 250, 1.5, {"SPY": 1.25}, {"SPY": 250})
    monkeypatch.setattr(scheduler, "compare_now", lambda system, session: result)
    assert "250 fills" in service._compare_costs(date(2016, 6, 30))
    assert "paper fills worse than the cost model" not in alerts(service)
    worse = CostFit(datetime(2016, 6, 30, tzinfo=UTC), 250, 6.5, {"SPY": 6.5}, {"SPY": 250})
    monkeypatch.setattr(scheduler, "compare_now", lambda system, session: worse)
    service._compare_costs(date(2016, 6, 30))
    assert "paper fills worse than the cost model" in alerts(service)
    assert "SPY: +6.50 bps" in alerts(service)
    assert service.system is before


def test_model_shadow_in_the_daily_summary(svc, monkeypatch, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    service, clock, broker = svc
    service.startup()
    calls: list[str] = []

    class Forward:
        def __init__(
            self,
            ctx: object,
            system: object,
            cfg: ModelShadowConfig,
            *,
            warn: Callable[[str], object],
            now: Callable[[], datetime],
        ) -> None:
            self.dir = tmp_path / "live" / "models" / cfg.name
            self.warn, self.now = warn, now

        def refresh(self, session: date) -> None:
            calls.append("refresh")

        def update(self, session: date) -> int:
            calls.append("update")
            self.warn(f"written by another version, {self.now():%H:%M}")
            return 3

        def summary(self) -> SimpleNamespace:
            daily = pd.Series([0.001], index=[session_day], name="r")
            return SimpleNamespace(
                daily=daily, sessions=1, trades=2, ic=0.01, line=lambda: "ms (model shadow): 1 sessions"
            )

    session_day = date(2016, 6, 29)
    monkeypatch.setattr(scheduler, "ForwardModel", Forward)
    later = ModelShadowConfig(name="later", model_version="v", start=date(2017, 1, 3))
    now = ModelShadowConfig(name="ms", model_version="v", start=date(2016, 6, 1))
    paper = service.paper.model_copy(update={"model_shadows": [now, later]})
    service.paper = paper
    at(clock, broker, utc(session_day, 16, 30))
    summary = service.end_of_day()
    assert "ms (model shadow): 1 sessions" in summary
    assert "later (model shadow): starts 2017-01-03" in summary
    assert calls == ["refresh", "update"]
    assert (tmp_path / "live" / "models" / "ms" / "daily.csv").exists()
    assert json.loads((tmp_path / "live" / "models" / "ms" / "summary.json").read_text())["trades"] == 2
    assert "ms: record of the predictions" in alerts(service)
    assert "written by another version, 20:30" in alerts(service)  # 16:30 ET


def test_challenger_cap(tmp_path: Path) -> None:
    shadows = [ModelShadowConfig(name=f"m{i}", model_version="v", start=date(2027, 1, 4)) for i in range(2)]
    with pytest.raises(ValueError, match="3 challengers"):
        system_with(tmp_path, model_shadows=[s.model_dump() for s in shadows], max_challengers=2)


def promoting(tmp_path: Path, **kw: object) -> PromotionConfig:
    return PromotionConfig(
        champion_sleeve="bh", state_file=tmp_path / "live" / "champion.yaml",
        cash_config=write_config(tmp_path, "cash_cfg", "cash"), **kw,
    )  # fmt: skip


def test_promotion_swaps_the_champion_and_demotion_falls_back(svc, monkeypatch, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    service, clock, broker = svc
    service.paper = service.paper.model_copy(update={"promotion": promoting(tmp_path)})
    service.desk.cfg = service.paper.promotion
    service.startup()
    at(clock, broker, utc(date(2016, 6, 29), 16, 30))
    old = service.sleeves[0]
    (old.dir / "strategy_state.pkl").write_bytes(b"old")
    challenger = write_config(tmp_path, "bh2")
    track = Track(
        "bh2_shadow", SWING, pd.Series(dtype=float), 0, pd.Series(dtype=float), challenger, None, "r-2"
    )
    passed = Verdict("bh2_shadow", True, [], {"p_pnl": 0.95, "p_sharpe": 0.93, "sessions": 45.0})
    keep = Verdict("bh", True, [], {}, champion=True)
    weak = Verdict("weak", False, ["3 of 100 trades"], {})
    also = Verdict("also", True, [], {})
    looks = [
        (replace(track, name=v.name, clock_key=f"key {v.name}", forward=pd.Series({"2016-06-28": 0.01})), v)
        for v in (weak, passed, also)
    ]
    review = Review(keep, [weak, passed, also], looks, looks[1][0])
    monkeypatch.setattr(service.desk, "review", lambda champion, judge: review)
    registry = service.desk.registry
    started = []

    def start_clocks(on: date) -> None:
        started.append(on)
        for name in ("weak", "bh2_shadow", "also"):
            registry.start_clock(name, f"key {name}", "r", on)

    monkeypatch.setattr(service.desk, "start_clocks", start_clocks)
    out = service._promotion(date(2016, 6, 20))  # an old session, run by hand
    assert started == [date(2016, 6, 29)]  # its clock starts today all the same
    assert "PROMOTED bh2_shadow" in out
    clocks = {name: registry.clock(name) for name in ("weak", "bh2_shadow", "also")}
    assert {n: (c.passed, c.look_session, bool(c.judged_at)) for n, c in clocks.items()} == {
        "weak": (False, "2016-06-28", True),
        "bh2_shadow": (True, "2016-06-28", True),
        "also": (True, "2016-06-28", True),
    }
    assert clocks["also"].reason == "passed every gate, but bh2_shadow did better"
    assert "weak: judged" in alerts(service)
    new = service.sleeves[0]
    assert new is not old
    assert new.run.name == "bh2"
    assert not (old.dir / "strategy_state.pkl").exists()  # set aside for the old strategy
    state = ChampionState.load(tmp_path / "live" / "champion.yaml")
    assert state is not None
    assert (state.name, state.strategy_config, state.since) == ("bh2_shadow", challenger, date(2016, 6, 20))
    assert "champion changed" in alerts(service)
    assert "promoted bh2_shadow over bh" in (tmp_path / "live" / "journal.md").read_text(encoding="utf-8")
    assert service.desk.registry.champion() == "r-2"

    # a bad run: demoted back to the previous champion, then to cash
    demote = Review(Verdict("bh", False, ["drawdown -20% beyond -15%"], {}, champion=True))
    monkeypatch.setattr(service.desk, "review", lambda champion, judge: demote)

    def locked(on: date) -> None:
        raise OSError("database is locked")

    monkeypatch.setattr(service.desk, "start_clocks", locked)  # must not stop a demotion
    out = service._promotion(date(2016, 6, 30))
    assert "DEMOTED bh2_shadow -> bh" in out
    assert service.sleeves[0].run.name == "bh"
    out = service._promotion(date(2016, 7, 1))
    assert "DEMOTED bh -> cash" in out
    assert service.sleeves[0].run.strategy == "cash"


def test_a_demotion_records_the_pinned_run_of_the_next_champion(svc, monkeypatch, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    service, clock, broker = svc
    service.paper = service.paper.model_copy(update={"promotion": promoting(tmp_path)})
    service.desk.cfg = service.paper.promotion
    service.startup()
    at(clock, broker, utc(date(2016, 6, 29), 16, 30))
    demote = Review(Verdict("bh", False, ["drawdown -20% beyond -15%"], {}, champion=True))
    monkeypatch.setattr(service.desk, "review", lambda champion, judge: demote)
    none = pd.Series(dtype=float)
    monkeypatch.setattr(service.desk, "demotion_reference", lambda run: (f"pinned-{run.name}", none, ""))
    service._promotion(date(2016, 6, 30))
    assert service.desk.registry.champion() == f"pinned-{service.sleeves[0].run.name}"


def test_the_start_says_once_if_the_champion_was_edited(svc, monkeypatch, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    service, clock, broker = svc
    service.paper = service.paper.model_copy(update={"promotion": promoting(tmp_path)})
    service.desk.cfg, service.desk.paper = service.paper.promotion, service.paper
    record = tmp_path / "live" / champion_seen.FILE
    service.startup()  # the first one ever
    first = champion_seen.read(record)
    assert first is not None
    assert (first.name, first.since) == ("bh", "2016-06-01")
    service.startup()
    assert champion_seen.TITLE not in alerts(service)

    # a file written by hand
    edited = write_config(tmp_path, "bh2")
    ChampionState("bh2", edited, date(2016, 6, 28)).save(service.desk.cfg.state_file)
    service.startup()
    service.startup()
    assert alerts(service).count(champion_seen.TITLE) == 1
    assert "champion.yaml" in alerts(service)

    # the same name with another content
    edited.write_text(edited.read_text().replace("0.1", "0.2"))
    service.startup()
    assert alerts(service).count(champion_seen.TITLE) == 2
    assert "Different: version." in alerts(service)

    # a demotion alerts by itself and is recorded, so the next start is silent
    at(clock, broker, utc(date(2016, 6, 29), 16, 30))
    monkeypatch.setattr(service.desk, "review", lambda champion, judge: DEMOTED)
    assert "DEMOTED bh2 -> cash" in service._promotion(date(2016, 6, 29))
    service.startup()
    assert alerts(service).count("champion changed") == 1
    assert alerts(service).count(champion_seen.TITLE) == 2

    # a crash after the new champion was saved and before its alert
    ChampionState("bh", tmp_path / "bh.yaml", date(2016, 6, 30)).save(service.desk.cfg.state_file)
    service.startup()
    assert alerts(service).count(champion_seen.TITLE) == 3


def test_a_changed_champion_is_said_after_the_start_and_again_if_it_did_not_arrive(  # type: ignore[no-untyped-def]
    svc, tmp_path: Path
) -> None:
    service, _, _ = svc
    service.paper = service.paper.model_copy(update={"promotion": promoting(tmp_path)})
    service.desk.cfg, service.desk.paper = service.paper.promotion, service.paper
    state_file = service.desk.cfg.state_file
    ChampionState("bh2", write_config(tmp_path, "bh2"), date(2016, 6, 28)).save(state_file)
    service.startup()
    state_file.unlink()  # back to the sleeve's own config
    for s in service.sleeves:
        s.ready = False  # a new process

    class Discord:
        name = "discord"
        up = False

        def __init__(self) -> None:
            self.got: list[str] = []

        def send(self, alert: Alert) -> None:
            assert all(s.ready for s in service.sleeves)  # the sleeves come first
            if not self.up:
                raise NotDeliveredError("no internet yet")
            self.got.append(alert.title)

    discord = Discord()
    service.alerter.remote = [discord]
    service.alerter.keep_unsent(tmp_path / "unsent.json")
    service.startup()
    assert "set by the sleeve bh in configs/system.yaml" in alerts(service)
    discord.up = True
    service.alerter.resend()
    assert discord.got == [champion_seen.TITLE]
    service.startup()
    assert discord.got.count(champion_seen.TITLE) == 1


def test_a_failed_look_at_the_champion_stops_neither_start_nor_change(  # type: ignore[no-untyped-def]
    svc, monkeypatch, tmp_path: Path
) -> None:
    service, clock, broker = svc
    service.paper = service.paper.model_copy(update={"promotion": promoting(tmp_path)})
    service.desk.cfg, service.desk.paper = service.paper.promotion, service.paper

    def fail(*args: object) -> None:
        raise PermissionError("in use")

    monkeypatch.setattr(champion_seen, "read", fail)
    service.startup()
    assert all(s.ready for s in service.sleeves)
    monkeypatch.setattr(champion_seen, "write", fail)
    at(clock, broker, utc(date(2016, 6, 29), 16, 30))
    monkeypatch.setattr(service.desk, "review", lambda champion, judge: DEMOTED)
    assert "DEMOTED bh -> cash" in service._promotion(date(2016, 6, 29))
    assert service.sleeves[0].run.strategy == "cash"
    assert "in use" not in alerts(service)
    service.desk.cfg.state_file.write_text("name: [", encoding="utf-8")
    service._look_at_champion()
    service.paper = service.desk.paper = service.paper.model_copy(update={"sleeves": []})
    service._look_at_champion()  # no champion's sleeve: nothing to compare
    assert not (tmp_path / "live" / champion_seen.FILE).exists()


@pytest.mark.parametrize("tick_saved", [True, False])
@pytest.mark.parametrize("told", [True, False])
def test_a_champion_changed_by_a_crash_or_by_hand_does_not_get_the_old_state(  # type: ignore[no-untyped-def]
    svc, monkeypatch, tmp_path: Path, tick_saved: bool, told: bool
) -> None:
    """The champion file names another strategy, and the change's other steps never ran."""
    service, clock, broker = svc
    service.paper = service.paper.model_copy(update={"promotion": promoting(tmp_path)})
    service.system = service.system.model_copy(update={"paper": service.paper})
    seen: list[tuple[date, int]] = []
    on_bar = BuyAndHold.on_bar

    def counting(self, ctx, data):  # type: ignore[no-untyped-def]
        self.decisions = getattr(self, "decisions", 0) + 1
        seen.append((ctx.session, self.decisions))
        return on_bar(self, ctx, data)

    monkeypatch.setattr(BuyAndHold, "on_bar", counting)
    first, second = date(2016, 6, 28), date(2016, 6, 29)
    at(clock, broker, utc(first, 16, 20))
    service.startup()
    before = service.sleeves[0].oms.get_value(LAST_TICK_KEY)
    service.decide()
    if not tick_saved:  # the crash came between the old strategy's state and its last tick
        service.sleeves[0].oms.set_value(LAST_TICK_KEY, before or "")
    orders = {o.client_order_id for o in service.sleeves[0].oms.orders()}
    assert orders
    config = write_config(tmp_path, "bh2")
    config.write_text(config.read_text().replace("0.1", "0.2"))
    ChampionState("bh2", config, first).save(service.paper.promotion.state_file)
    service.close()

    if not told:

        def fail(*_: object) -> None:
            raise OSError("no alert")

        monkeypatch.setattr(service.alerter, "critical", fail)
    new = PaperService(
        service.system, KEYS, service.ctx, service.alerter, now=clock, broker_factory=lambda k, s: broker,
        environ={}, root=tmp_path,
    )  # fmt: skip
    sleeve = new.sleeves[0]
    assert sleeve.run.name == "bh2"
    monkeypatch.setattr(new, "_look_at_champion", lambda: None)  # it alerts too
    new.startup()
    if not tick_saved:  # the same evening again: that bar is decided, its orders stay as they are
        sleeve.decide(first)
        assert {o.client_order_id for o in sleeve.oms.orders()} == orders
    at(clock, broker, utc(second, 16, 20))
    sleeve.decide(second)
    assert seen == [(first, 1), (second, 1)]
    title = "saved state of another strategy not used"
    assert alerts(new).count(title) == (1 if told else 0)
    assert len(list(sleeve.dir.glob("strategy_state.bh-*.pkl"))) == 1
    new.close()


@pytest.mark.parametrize("fails", ["", "before the save", "after the save"])
def test_state_not_used_is_said_after_the_orders_and_again_if_it_did_not_arrive(  # type: ignore[no-untyped-def]
    svc, monkeypatch, tmp_path: Path, fails: str
) -> None:
    service, clock, broker = svc
    sleeve = service.sleeves[0]
    sleeve.dir.mkdir(parents=True, exist_ok=True)
    state = sleeve.dir / "strategy_state.pkl"
    state.write_bytes(marked(b"never unpickled", Owner("other", "cash", "other@1", "h")))
    day = date(2016, 6, 28)
    at(clock, broker, utc(day, 16, 20))
    service.startup()

    class Discord:
        name = "discord"
        up = False

        def __init__(self) -> None:
            self.got: list[str] = []

        def send(self, alert: Alert) -> None:
            assert sleeve.oms.orders()  # they come first
            if not self.up:
                raise NotDeliveredError("no internet")
            self.got.append(alert.title)

    discord = Discord()
    service.alerter.remote = [discord]
    service.alerter.keep_unsent(tmp_path / "unsent.json")
    title = "bh: saved state of another strategy not used"
    if fails:
        set_value = sleeve.oms.set_value

        def broken(*args: object) -> None:
            if fails == "before the save" or args[0] == LAST_TICK_KEY:
                raise OSError("disk full")
            set_value(*args)

        with monkeypatch.context() as m:
            if fails == "before the save":
                m.setattr(StrategyDriver, "save_state", broken)
            else:
                m.setattr(sleeve.oms, "set_value", broken)
            with pytest.raises(OSError, match="disk full"):
                sleeve.decide(day)
        assert alerts(service).count(title) == (1 if fails == "after the save" else 0)
    sleeve.decide(day)
    assert alerts(service).count(title) == 1
    discord.up = True
    service.alerter.resend()
    assert discord.got == [title]
    assert (sleeve.dir / "strategy_state.other-1.pkl").read_bytes().startswith(b"never unpickled")
    assert len(sleeve.oms.orders()) == 1


DEMOTED = Review(Verdict("bh", False, ["drawdown -20% beyond -15%"], {}, champion=True))


def test_a_demotion_goes_to_cash_if_the_previous_one_does_not_fit(svc, monkeypatch, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    service, clock, broker = svc
    service.paper = service.paper.model_copy(update={"promotion": promoting(tmp_path)})
    service.desk.cfg = service.paper.promotion
    service.startup()
    at(clock, broker, utc(date(2016, 6, 29), 16, 30))
    before = [{"name": "older", "strategy_config": (tmp_path / "gone.yaml").as_posix()}]
    ChampionState("bh", tmp_path / "bh.yaml", date(2016, 6, 1), before).save(service.desk.cfg.state_file)
    monkeypatch.setattr(service.desk, "review", lambda champion, judge: DEMOTED)
    out = service._promotion(date(2016, 6, 30))
    assert "older can't take over" in out
    assert "DEMOTED bh -> cash" in out
    assert service.sleeves[0].run.strategy == "cash"
    state = ChampionState.load(service.desk.cfg.state_file)
    assert state is not None
    assert (state.name, state.previous) == ("cash", [])


def test_a_demotion_without_even_cash_halts_the_sleeve(svc, monkeypatch, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    service, clock, broker = svc
    service.paper = service.paper.model_copy(update={"promotion": promoting(tmp_path)})
    service.desk.cfg = service.paper.promotion
    service.startup()
    at(clock, broker, utc(date(2016, 6, 29), 16, 30))
    service.paper.promotion.cash_config.unlink()
    monkeypatch.setattr(service.desk, "review", lambda champion, judge: DEMOTED)
    out = service._promotion(date(2016, 6, 30))
    assert "HALTED instead of demoted" in out
    assert "demoted, but cash can't take over" in str(service.sleeves[0].halted())
    assert not service.desk.cfg.state_file.exists()
    assert service.desk.registry.champion() is None


def test_a_demotion_that_did_not_work_is_not_recorded(svc, monkeypatch, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    service, *_ = svc
    service.paper = service.paper.model_copy(update={"promotion": promoting(tmp_path)})
    service.desk.cfg = service.paper.promotion
    service.startup()
    monkeypatch.setattr(service.desk, "review", lambda champion, judge: DEMOTED)

    def recorded() -> int:
        return len(service.desk.registry._rows("SELECT id FROM promotions", ()))

    with monkeypatch.context() as m:
        m.setattr(service, "_change_champion", lambda runner, state, why: False)
        out = service._promotion(date(2016, 6, 30))
    assert "NOT demoted (see the alert): bh" in out
    assert service.desk.registry.champion() is None
    assert recorded() == 0
    assert "DEMOTED bh -> cash" in service._promotion(date(2016, 7, 1))  # the next evening
    assert recorded() == 1


def test_a_failed_promotion_job_is_critical(svc) -> None:  # type: ignore[no-untyped-def]
    service, *_ = svc
    seen: list[str] = []
    service.alerter.critical = lambda title, text="": seen.append(title)

    def broken() -> str:
        raise ValueError("a damaged file")

    assert service._safe(broken, "promotion", critical=True) == "promotion: failed (ValueError)"
    service._safe(broken, "digest")
    assert seen == ["promotion failed"]


def test_a_demotion_missing_in_the_registry_is_reported(svc, monkeypatch, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    service, *_ = svc
    service.paper = service.paper.model_copy(update={"promotion": promoting(tmp_path)})
    service.desk.cfg = service.paper.promotion
    service.startup()
    monkeypatch.setattr(service.desk, "review", lambda champion, judge: DEMOTED)

    def locked(*args: object) -> None:
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(service.desk.registry, "record_promotion", locked)
    out = service._promotion(date(2016, 6, 30))
    assert "DEMOTED bh -> cash" in out  # it holds: the account already trades cash
    state = ChampionState.load(tmp_path / "live" / "champion.yaml")
    assert state is not None
    assert state.name == "cash"
    assert "demoted, but not in the registry: bh -> cash" in alerts(service)
    assert "database is locked" in alerts(service)
    assert (
        "the sleeve has cash now and trades it from its next decision, unless another alert says"
        in alerts(service)
    )
    assert "Ask Claude to add the entry" in alerts(service)
    assert "[critical]" in alerts(service).lower() or '"critical"' in alerts(service)


def test_a_winner_that_no_longer_fits_keeps_its_look(svc, monkeypatch, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    """Its config can change or be in use between the review and the promotion."""
    service, *_ = svc
    service.paper = service.paper.model_copy(update={"promotion": promoting(tmp_path)})
    service.desk.cfg = service.paper.promotion
    service.startup()
    challenger = write_config(tmp_path, "bh2")
    empty = pd.Series(dtype=float)
    won = Track("bh2_shadow", SWING, pd.Series({"2016-06-28": 0.01}), 0, empty, challenger, None, "r-2")
    won, other = replace(won, clock_key="key won"), replace(won, name="other", clock_key="key other")
    verdicts = [
        Verdict(t.name, True, [], {"p_pnl": 0.95, "p_sharpe": 0.93, "sessions": 45.0}) for t in (won, other)
    ]
    review = Review(
        Verdict("bh", True, [], {}, champion=True), verdicts, [(other, verdicts[1]), (won, verdicts[0])], won
    )
    monkeypatch.setattr(service.desk, "review", lambda champion, judge: review)
    monkeypatch.setattr(service.desk, "start_clocks", lambda on: None)
    registry = service.desk.registry
    for track in (won, other):
        registry.start_clock(track.name, track.clock_key, "r", date(2016, 6, 1))

    def untouched() -> bool:
        clocks = [registry.clock(t.name) for t in (won, other)]
        return registry.champion() is None and not any(c is None or c.judged_at for c in clocks)

    def busy(*args: object, **kw: object) -> str | None:
        assert kw == {"retry": True}
        raise PermissionError("in use")

    with monkeypatch.context() as m:
        m.setattr(scheduler, "misfit", busy)
        with pytest.raises(PermissionError):  # the next review tries again
            service._promotion(date(2016, 6, 30))
    assert untouched()
    with monkeypatch.context() as m:
        m.setattr(scheduler, "misfit", lambda *args, **kw: "ValueError: no")
        out = service._promotion(date(2016, 6, 30))
    assert "NOT promoted, bh2_shadow can't run in this sleeve: ValueError: no" in out
    assert untouched()
    assert not service.paper.promotion.state_file.exists()
    assert "PROMOTED bh2_shadow" in service._promotion(date(2016, 7, 1))
    assert not untouched()


def test_a_champion_that_does_not_fit_changes_nothing(svc, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    service, *_ = svc
    service.paper = service.paper.model_copy(update={"promotion": promoting(tmp_path)})
    service.startup()
    old = service.sleeves[0]
    state = ChampionState("gone", tmp_path / "gone.yaml", date(2016, 6, 29))
    assert not service._change_champion(old, state, "promoted gone")
    assert service.sleeves == [old]
    assert old.startup()  # still in use
    assert not service.paper.promotion.state_file.exists()
    assert "[critical]" in alerts(service).lower() or '"critical"' in alerts(service)
    assert "champion not changed" in alerts(service)


def test_a_broken_cost_table_stops_promotions_but_not_a_demotion(svc, monkeypatch, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    service, clock, broker = svc
    service.paper = service.paper.model_copy(update={"promotion": promoting(tmp_path)})
    service.desk.cfg = service.paper.promotion
    service.refuse_entries("calibrated.yaml: wrong")
    service.startup()
    at(clock, broker, utc(date(2016, 6, 29), 16, 30))
    asked: list[bool] = []
    ok = Review(Verdict("bh", True, [], {}, champion=True))

    def review(champion: Track, judge: bool) -> Review:
        asked.append(judge)
        return ok

    monkeypatch.setattr(service.desk, "review", review)
    out = service._promotion(date(2016, 6, 29))
    assert asked == [False]  # nobody is judged, so nobody is promoted and no look is used up
    assert "no challenger is judged while the cost table is broken" in out

    ok = Review(Verdict("bh", False, ["drawdown -20% beyond -15%"], {}, champion=True))
    old = service.sleeves[0]
    out = service._promotion(date(2016, 6, 30))
    assert "DEMOTED bh -> cash" in out
    assert service.sleeves[0] is not old
    assert service.sleeves[0].risk.no_entries  # the new runner has the ban too


def test_service_starts_with_the_saved_champion(tmp_path: Path) -> None:
    system = system_with(tmp_path)
    paper = system.paper.model_copy(update={"promotion": promoting(tmp_path)})
    ChampionState("bh2", write_config(tmp_path, "bh2"), date(2016, 6, 1)).save(
        tmp_path / "live" / "champion.yaml"
    )
    system = system.model_copy(update={"paper": paper})
    ctx = make_context(tmp_path / "data", MockApi())
    alerter = Alerter(FileSink(tmp_path / "logs" / "alerts.log"), dedupe_minutes=0)
    service = PaperService(
        system, KEYS, ctx, alerter, broker_factory=lambda k, s: SimLiveBroker(), environ={}, root=tmp_path
    )
    assert service.sleeves[0].run.name == "bh2"


@pytest.fixture
def unfit(tmp_path: Path):  # type: ignore[no-untyped-def]
    """Two sleeves; `start(broker)` starts the service while the saved champion's config is missing."""
    system = system_with(tmp_path)
    [first] = system.paper.sleeves
    second = first.model_copy(update={"name": "other", "keys": "ALPACA_INTRADAY"})
    paper = system.paper.model_copy(update={"promotion": promoting(tmp_path), "sleeves": [first, second]})
    system = system.model_copy(update={"paper": paper})
    clock = Clock(utc(date(2016, 6, 29), 9, 0))
    ctx = make_context(tmp_path / "data", MockApi(), now=clock)
    names = [f"{k}_{n}" for k in ("alpaca", "alpaca_intraday") for n in ("api_key", "secret_key")]

    def start(broker: SimLiveBroker | None = None, system: SystemConfig = system) -> PaperService:
        accounts = {"alpaca": broker or SimLiveBroker(now=clock.now)}
        alerter = Alerter(FileSink(tmp_path / "logs" / "alerts.log"), dedupe_minutes=0, now=clock)
        return PaperService(
            system, Secrets.model_validate({n: n.rsplit("_", 2)[0] for n in names}), ctx, alerter, now=clock,
            environ={}, root=tmp_path,
            broker_factory=lambda k, s: accounts.get(k) or SimLiveBroker(now=clock.now),
        )  # fmt: skip

    ChampionState("gone", tmp_path / "gone.yaml", date(2016, 6, 1)).save(paper.promotion.state_file)
    yield start, system, clock
    ctx.close()


def test_an_unfit_saved_champion_halts_only_its_own_sleeve(unfit, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    start, system, clock = unfit
    saved = system.paper.promotion.state_file.read_bytes()
    broker = SimLiveBroker(now=clock.now)
    service = start(broker)
    bh, other = service.sleeves
    service.startup()
    assert "the saved champion can't run in it" in str(bh.halted())
    assert not other.halted()
    assert "bh: the saved champion can't run in this sleeve" in alerts(service)
    beat = json.loads((tmp_path / "logs" / "heartbeat" / "runner.json").read_text(encoding="utf-8"))
    assert beat["sleeves"] == {"bh": "halted", "other": "ready"}

    state = bh.dir / "strategy_state.pkl"  # of the saved champion, which comes back after the correction
    state.write_bytes(marked(b"its variables", Owner("gone", "buy_hold", "gone@1", "h")))
    kept = state.read_bytes()

    bh.resume()  # by hand, before the correction: cash would sell everything this evening
    at(clock, broker, utc(date(2016, 6, 29), 16, 20))
    service.decide()
    assert bh.halted()
    assert bh.oms.get_value(LAST_TICK_KEY) is None
    assert state.read_bytes() == kept  # cash doesn't set it aside
    state.unlink()
    assert other.oms.get_value(LAST_TICK_KEY) is not None
    at(clock, broker, utc(date(2016, 6, 29), 16, 30))
    out = service.end_of_day()
    assert "not compared with a replay: the saved champion can't run" in out
    assert "promotion: nobody is judged, the saved champion can't run" in out
    # cash only stands in: it is neither saved nor recorded as the champion
    assert system.paper.promotion.state_file.read_bytes() == saved
    assert service.desk.registry.champion() is None
    assert not (system.paper.state_dir / "journal.md").exists()
    service.close()

    write_config(tmp_path, "gone")  # corrected: the saved champion is back, halted until `paper resume`
    service = start(broker)
    service.startup()
    [bh, _] = service.sleeves
    assert (service.unfit, bh.run.name, bool(bh.halted())) == ({}, "gone", True)
    bh.resume()
    at(clock, broker, utc(date(2016, 6, 30), 9, 0))
    service.submit()
    assert bh.ready
    service.close()


def test_an_unfit_sleeve_is_still_looked_after(unfit) -> None:  # type: ignore[no-untyped-def]
    """An open purchase is cancelled, the loss limit still sells, and `flatten` works."""
    start, _, clock = unfit
    broker = SimLiveBroker(now=clock.now)
    service = start(broker)
    [bh, _] = service.sleeves

    def buy(symbol: str) -> None:
        now = clock.now
        bh.oms.submit(
            OrderIntent(now.date(), now, symbol, Side.BUY, 5, LiveOrderKind.LIMIT, LiveTif.DAY, 200.0, 201.0)
        )

    at(clock, broker, utc(date(2016, 6, 29), 9, 31))
    buy("SPY")
    broker.process({"SPY": 200.0})  # held; the next one is still open at the start
    buy("QQQ")
    assert [o.symbol for o in broker.open_orders()] == ["QQQ"]
    service.startup()
    assert broker.open_orders() == []
    broker.last_equity = 1e9
    for minute in (0, 15, 16):
        at(clock, broker, utc(date(2016, 6, 29), 14, minute))
        service.intraday()
    [exit_] = broker.open_orders()
    assert (exit_.symbol, exit_.side) == ("SPY", Side.SELL)
    assert "can't run" in str(bh.halted())
    service.close()


def test_the_fill_check_leaves_an_unfit_sleeves_exits_alone(unfit) -> None:  # type: ignore[no-untyped-def]
    """Cash makes the sleeve a daily one, whose day orders end at 09:45: also an intraday champion's stop."""
    start, system, clock = unfit
    sleeves = [
        s.model_copy(update={"order_type": LiveOrderType.MARKETABLE_LIMIT}) for s in system.paper.sleeves
    ]
    paper = system.paper.model_copy(update={"sleeves": sleeves})
    broker = SimLiveBroker(now=clock.now)
    service = start(broker, system.model_copy(update={"paper": paper}))
    [bh, _] = service.sleeves

    def send(side: Side, limit: float) -> None:
        now = clock.now
        bh.oms.submit(
            OrderIntent(now.date(), now, "SPY", side, 5, LiveOrderKind.LIMIT, LiveTif.DAY, 200.0, limit)
        )

    at(clock, broker, utc(date(2016, 6, 29), 9, 31))
    send(Side.BUY, 201.0)
    broker.process({"SPY": 200.0})
    send(Side.SELL, 250.0)
    service.startup()
    assert "aren't closed before the close" in alerts(service)
    at(clock, broker, utc(date(2016, 6, 29), 9, 45))
    service.fill_check()
    assert [o.side for o in broker.open_orders()] == [Side.SELL]
    service.unfit = {}
    service.fill_check()  # as for any daily sleeve
    assert broker.open_orders() == []
    service.close()


def test_without_even_cash_the_unfit_sleeve_is_left_out(unfit, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    start, system, _ = unfit
    system.paper.promotion.cash_config.unlink()
    service = start()
    service.startup()
    assert [s.cfg.name for s in service.sleeves] == ["other"]
    assert "bh: NOT started" in alerts(service)
    assert "Alpaca's website" in alerts(service)
    beat = json.loads((tmp_path / "logs" / "heartbeat" / "runner.json").read_text(encoding="utf-8"))
    assert beat["sleeves"] == {"other": "ready", "bh": "not started"}
    assert "promotion: nobody is judged" in service._promotion(date(2016, 6, 29))
    service.close()


def test_a_disabled_sleeve_says_nothing_about_an_unfit_champion(unfit, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    start, system, _ = unfit
    first, second = system.paper.sleeves
    sleeves = [first.model_copy(update={"enabled": False}), second]
    paper = system.paper.model_copy(update={"sleeves": sleeves})
    service = start(system=system.model_copy(update={"paper": paper}))
    service.startup()
    assert (service.unfit, [c.name for c in service.shadow_only]) == ({}, ["bh"])
    assert "can't run" not in alerts(service)
    service.close()
    system.paper.promotion.state_file.unlink()  # a sleeve's own config that can't be read stops the start
    (tmp_path / "bh.yaml").unlink()
    with pytest.raises(FileNotFoundError):
        start()


def test_a_file_unreadable_for_a_moment_sends_nobody_to_cash(svc, monkeypatch, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    service, *_ = svc
    service.paper = service.paper.model_copy(update={"promotion": promoting(tmp_path)})
    service.desk.cfg = service.paper.promotion
    service.startup()
    before = [{"name": "older", "strategy_config": write_config(tmp_path, "older").as_posix()}]
    ChampionState("bh", tmp_path / "bh.yaml", date(2016, 6, 1), before).save(service.desk.cfg.state_file)
    monkeypatch.setattr(service.desk, "review", lambda champion, judge: DEMOTED)

    def busy(path: Path) -> RunConfig:
        raise PermissionError("in use")

    with monkeypatch.context() as m:
        m.setattr(fits, "load_run_config", busy)
        with pytest.raises(PermissionError):
            service._promotion(date(2016, 6, 30))
    assert (service.sleeves[0].run.name, service.sleeves[0].halted()) == ("bh", None)
    assert service.desk.registry.champion() is None
    assert "DEMOTED bh -> older" in service._promotion(date(2016, 7, 1))  # the next evening


def test_parity_refreshes_the_cache_first(svc, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    service, *_ = svc
    s = service.sleeves[0]
    session = date(2016, 6, 29)
    folder = s.dir / "signals"
    folder.mkdir(parents=True)
    pd.DataFrame({"timestamp": [pd.Timestamp("2016-06-29 20:00", tz="UTC")], "symbol": ["SPY"]}).to_parquet(
        folder / f"{session.isoformat()}.parquet"
    )
    calls: list[str] = []
    monkeypatch.setattr(service.data, "refresh", lambda run, feed, start, end: calls.append("refresh"))

    def hist(*a: object) -> pd.DataFrame:
        calls.append("historical")
        return pd.DataFrame()

    monkeypatch.setattr(scheduler, "historical_features", hist)
    monkeypatch.setattr(
        scheduler, "check_parity", lambda live, h, tol, **kw: SimpleNamespace(alerts=[], line=lambda: "ok")
    )
    assert service._parity(s, session) == "ok"
    assert calls == ["refresh", "historical"]


def test_daily_review_job(svc, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    service, clock, broker = svc
    service.system = service.system.model_copy(
        update={"review": service.system.review.model_copy(update={"reports_dir": tmp_path / "review"})}
    )
    service.startup()
    at(clock, broker, utc(date(2016, 6, 29), 17, 30))
    summary = service.review()
    assert summary.startswith("0 anomalies")
    assert "bh: equity" in summary
    assert (tmp_path / "review" / "2016-06-29.md").exists()
    assert "Daily review 2016-06-29" in alerts(service)
    assert "daily review 2016-06-29" in (tmp_path / "live" / "journal.md").read_text(encoding="utf-8")
    at(clock, broker, utc(date(2016, 7, 4), 17, 30))
    assert service.review() == ""  # a holiday
    assert "review" in {job.id for job in build_scheduler(service).get_jobs()}


def test_weekly_digest_job(svc, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    service, clock, broker = svc
    review = service.system.review.model_copy(update={"digest_path": tmp_path / "context" / "digest.md"})
    service.system = service.system.model_copy(update={"review": review})
    at(clock, broker, utc(date(2016, 7, 2), 6, 0))  # a Saturday: the week ends with Friday's session
    path = Path(service.digest())
    assert path == tmp_path / "context" / "digest.md"
    assert path.read_text(encoding="utf-8").startswith("# Weekly digest 2016-06-27 to 2016-07-01")
    trigger = str(build_scheduler(service).get_job("digest").trigger)
    assert "day_of_week='sat'" in trigger
    assert "hour='6'" in trigger


def test_one_sleeves_error_does_not_cost_the_others_their_turn(svc, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    service, clock, broker = svc
    service.startup()
    good = service.sleeves[0]
    turns: list[str] = []

    def broken(*_: object) -> None:
        raise RuntimeError("bad sleeve")

    names = ("decide", "submit_pending", "check_fills", "reconcile", "end_of_day", "recover")
    bad = SimpleNamespace(
        cfg=SimpleNamespace(name="bad", feed=Feed.SIP, start=date(2016, 6, 1)), run=good.run, intraday=False, clock_drift=None,
        ready=True, halted=lambda: None, _last_reconcile=None, dir=good.dir, oms=good.oms, version="v",
        close=lambda: None, startup=broken, **dict.fromkeys(names, broken),
    )  # fmt: skip
    service.sleeves.insert(0, bad)
    monkeypatch.setattr(type(good), "submit_pending", lambda s, sleeves_after=0: turns.append("submit"))
    monkeypatch.setattr(type(good), "check_fills", lambda s: turns.append("fills"))
    monkeypatch.setattr(type(good), "decide", lambda s, day: turns.append("decide"))
    at(clock, broker, utc(date(2016, 6, 29), 10, 0))
    service.startup()
    for job in (service.submit, service.fill_check, service.decide, service.intraday):
        job()
    assert turns == ["submit", "fills", "decide"]
    assert good._last_reconcile == clock.now
    text = alerts(service)
    for title in ("startup failed", "job submit failed", "job fill_check failed", "job reconcile failed"):
        assert title in text
    assert "bad end of day: failed" in service.end_of_day()
    service.sleeves.remove(bad)


def test_which_missed_jobs_matter(svc) -> None:  # type: ignore[no-untyped-def]
    service, *_ = svc
    day, holiday, saturday = date(2016, 6, 29), date(2016, 7, 4), date(2016, 7, 2)
    assert service.missed_matters("submit", utc(day, 9, 20))
    assert not service.missed_matters("submit", utc(holiday, 9, 20))
    assert service.missed_matters("intraday", utc(day, 9, 30))
    assert not service.missed_matters("intraday", utc(day, 16, 0))  # polls behind the evening jobs
    assert not service.missed_matters("heartbeat", utc(day, 10, 0))
    assert not service.missed_matters("decide", utc(day, 16, 20))  # `check_missed_sessions` tells it
    assert not service.missed_matters("eod", utc(day, 16, 30))
    assert service.missed_matters("digest", utc(saturday, 6, 0))


def test_a_missed_decision_and_end_of_day_are_alerted_at_startup(svc) -> None:  # type: ignore[no-untyped-def]
    service, clock, broker = svc
    service.startup()
    day = date(2016, 6, 29)

    def titles() -> list[str]:
        service.check_missed_today()
        found = [json.loads(line)["title"] for line in alerts(service).splitlines()]
        (service.paper.logs_dir / "alerts.log").write_text("", encoding="utf-8")
        return [t for t in found if t.startswith("no ")]

    at(clock, broker, utc(day, 16, 19))
    assert titles() == []  # not due yet
    at(clock, broker, utc(day, 16, 25))
    assert titles() == ["no decision for 2016-06-29"]
    at(clock, broker, utc(day, 18, 0))
    assert titles() == ["no decision for 2016-06-29", "no end of day for 2016-06-29"]
    sleeve = service.sleeves[0]
    sleeve.cfg = sleeve.cfg.model_copy(update={"start": date(2016, 6, 30)})
    assert titles() == []  # the only sleeve starts tomorrow and missed nothing
    sleeve.cfg = sleeve.cfg.model_copy(update={"start": date(2016, 6, 1)})
    service.decide()
    assert titles() == ["no end of day for 2016-06-29"]
    service.sleeves[0].end_of_day(day)  # no record file yet, as right after this change: the sleeve's log
    assert titles() == []
    service.end_of_day(date(2016, 6, 28))
    assert titles() == ["no end of day for 2016-06-29"]
    service.end_of_day()
    service.end_of_day(date(2016, 6, 27))  # an older one run by hand doesn't undo that
    assert titles() == []
    at(clock, broker, utc(date(2016, 6, 30), 18, 0))
    service.sleeves[0].halt("test")  # a halted sleeve doesn't decide; that was alerted already
    assert titles() == ["no end of day for 2016-06-30"]
    at(clock, broker, utc(date(2016, 7, 4), 18, 0))
    assert titles() == []  # a holiday


def test_end_of_day_steps_are_timed(svc, caplog) -> None:  # type: ignore[no-untyped-def]
    service, clock, broker = svc
    caplog.set_level("INFO", logger="walkforward.live.scheduler")
    service.startup()
    at(clock, broker, utc(date(2016, 6, 29), 16, 30))
    service.end_of_day()
    for step in ("bh end of day", "bh tracking", "bh parity", "bh_shadow", "promotion", "costs"):
        assert f"end of day, {step}: " in caplog.text


MORNING = date(2016, 6, 30)


@pytest.fixture
def outage(svc, monkeypatch):  # type: ignore[no-untyped-def]
    """The evening's order is stored; `net(False)` cuts the broker off, and its jobs run by the clock."""
    service, clock, broker = svc
    service.startup()
    at(clock, broker, utc(date(2016, 6, 29), 16, 20))
    service.decide()
    at(clock, broker, utc(MORNING, 9, 19))
    calls = ("submit", "get_order", "open_orders", "cancel", "positions", "account", "clock", "asset")

    def down(*_: object) -> None:
        raise BrokerUnavailableError("no network")

    def net(up: bool) -> None:
        for name in calls:
            if up:
                vars(broker).pop(name, None)
            else:
                setattr(broker, name, down)

    def run(minute: int, second: int = 0) -> list[str]:
        """The jobs due at 09:`minute`; the alerts' titles since the last call."""
        at(clock, broker, utc(MORNING, 9, minute, second))
        log = service.paper.logs_dir / "alerts.log"
        log.write_text("", encoding="utf-8")
        (service.submit if minute == 20 else service.submit_again)()
        return _titles(service)

    yield service, broker, net, run
    net(True)


def _body(service, title: str) -> str:  # type: ignore[no-untyped-def]
    rows = [json.loads(line) for line in alerts(service).splitlines()]
    [body] = [r["body"] for r in rows if r["title"] == title]
    return str(body)


def test_the_orders_are_tried_again_until_the_broker_answers(outage) -> None:  # type: ignore[no-untyped-def]
    service, broker, net, run = outage
    net(False)
    assert [run(m) for m in (20, 21, 22)] == [[], [], []]  # logged, no alert yet
    net(True)
    assert run(23) == ["orders sent at a later try"]
    assert '"level": "info"' in alerts(service)
    body = _body(service, "orders sent at a later try")
    assert "bh: 1 sent at 09:23, after 3 tries" in body
    assert "no network" in body
    assert broker.submit_calls == 1
    assert [run(m) for m in (24, 25, 26, 27, 28)] == [[]] * 5
    assert broker.submit_calls == 1


def test_an_outage_until_0927_is_one_alert_and_nothing_goes_out(outage) -> None:  # type: ignore[no-untyped-def]
    service, broker, net, run = outage
    net(False)
    assert [run(m) for m in range(20, 27)] == [[]] * 7
    net(True)
    assert run(27) == [f"orders not sent for {MORNING}"]
    assert '"level": "critical"' in alerts(service)
    body = _body(service, f"orders not sent for {MORNING}")
    assert "bh (1)" in body
    assert "7 tries" in body
    assert "no network" in body
    assert "Nothing" not in body
    assert run(28) == []
    assert broker.submit_calls == 0
    service.fill_check()
    service.intraday()
    assert broker.submit_calls == 0


def test_no_second_try_after_a_good_first_one(outage, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    service, broker, _, run = outage
    assert run(20) == []
    monkeypatch.setattr(service.daily()[0], "submit_pending", lambda *_, **__: pytest.fail("tried again"))
    assert [run(m) for m in range(21, 29)] == [[]] * 8
    assert broker.submit_calls == 1


def test_a_restart_between_two_tries_goes_on(outage) -> None:  # type: ignore[no-untyped-def]
    """The new process knows nothing of the first try, but the order is stored."""
    service, broker, _, run = outage
    service.check_missed_today()  # 09:19: the job is still to come
    assert run(21) == []
    assert broker.submit_calls == 0
    service.check_missed_today()  # 09:21
    assert _titles(service) == []
    assert run(22) == ["orders sent at a later try"]
    assert "after a restart" in _body(service, "orders sent at a later try")
    assert broker.submit_calls == 1


@pytest.mark.parametrize("what", ["sent", "stop", "halt"])
def test_a_restart_with_nothing_to_send_starts_no_later_try(outage, what: str) -> None:  # type: ignore[no-untyped-def]
    service, broker, _, run = outage
    if what == "sent":
        run(20)
    elif what == "stop":
        (service.paper.state_dir / "STOP").write_text("")
    else:
        service.sleeves[0].oms.set_value("halted", "test")
    calls = broker.submit_calls
    run(21)
    service._mornings.clear()  # a new process
    service.check_missed_today()
    assert service._mornings == {}
    assert [run(m) for m in range(22, 29)] == [[]] * 7
    assert broker.submit_calls == calls


def test_a_restart_just_before_the_end_is_alerted(outage) -> None:  # type: ignore[no-untyped-def]
    service, broker, _, run = outage
    run(26, 50)
    service.check_missed_today()
    assert run(27) == [f"orders not sent for {MORNING}"]
    assert broker.submit_calls == 0


def test_a_sleeve_that_could_not_start_is_tried_again_too(outage) -> None:  # type: ignore[no-untyped-def]
    service, broker, net, run = outage
    service.sleeves[0].ready = False
    net(False)
    assert "orders sent at a later try" not in run(20) + run(21)
    net(True)
    assert run(22) == ["bh: ready again", "orders sent at a later try"]
    assert broker.submit_calls == 1


@pytest.mark.parametrize("what", ["stop", "halt"])
def test_a_stopped_sleeve_gets_no_later_try(outage, what: str) -> None:  # type: ignore[no-untyped-def]
    service, broker, net, run = outage
    net(False)
    run(20)
    net(True)
    sleeve = service.sleeves[0]
    if what == "stop":
        (service.paper.state_dir / "STOP").write_text("")
    else:
        sleeve.oms.set_value("halted", "test")
    titles = [t for m in range(21, 29) for t in run(m)]
    assert not any("orders" in t for t in titles)
    assert broker.submit_calls == 0
    assert all(o.state.is_terminal for o in sleeve.oms.orders())


def test_an_error_that_is_not_the_brokers_is_alerted_at_once(outage, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    service, _, _, run = outage

    def broken(*_: object, **__: object) -> int:
        raise RuntimeError("a bug")

    monkeypatch.setattr(service.sleeves[0], "submit_pending", broken)
    assert run(20) == ["bh: paper job submit failed"]
    assert [run(m) for m in range(21, 29)] == [[]] * 8


def test_a_sleeve_without_orders_is_named_too(outage) -> None:  # type: ignore[no-untyped-def]
    """Its loss check did not run."""
    service, _, net, run = outage
    [order] = service.sleeves[0].oms.orders()
    service.sleeves[0].oms.cancel(order.client_order_id)
    net(False)
    for m in range(20, 27):
        run(m)
    assert run(27) == [f"orders not sent for {MORNING}"]
    assert "bh (none waiting, but its morning checks did not run)" in _body(
        service, f"orders not sent for {MORNING}"
    )


def test_an_order_without_an_answer_is_named_as_uncertain(outage, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    service, broker, _, run = outage
    broker.fail_next = [Failure.TIMEOUT_BEFORE] * 7
    for m in range(20, 27):
        run(m)
    assert run(27) == [f"orders not sent for {MORNING}"]
    body = _body(service, f"orders not sent for {MORNING}")
    assert "bh (1, of which 1 without an answer" in body


def test_an_order_without_an_answer_is_looked_for_right_after_the_open(outage) -> None:  # type: ignore[no-untyped-def]
    service, broker, _, run = outage
    broker.fail_next = [Failure.TIMEOUT_BEFORE] * 7
    for m in range(20, 28):
        run(m)
    calls = broker.submit_calls
    at(service.now, broker, utc(MORNING, 9, 29))
    service.intraday()
    assert broker.submit_calls == calls
    at(service.now, broker, utc(MORNING, 9, 30, 8))
    service.intraday()
    assert broker.submit_calls == calls + 1
    assert len(broker.open_orders()) == 1


def test_a_refused_order_is_not_counted_as_waiting(outage) -> None:  # type: ignore[no-untyped-def]
    service, broker, net, run = outage
    broker.fail_next = [Failure.TIMEOUT_BEFORE]
    run(20)
    sleeve = service.sleeves[0]
    [order] = sleeve.unsent(MORNING)
    sleeve._refuse(order)
    assert sleeve.unsent(MORNING) == []
    net(False)
    for m in range(21, 27):
        run(m)
    assert run(27) == [f"orders not sent for {MORNING}"]
    assert "looked for" not in _body(service, f"orders not sent for {MORNING}")


def test_one_sleeves_outage_is_not_the_others(outage, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    service, *_, run = outage
    good, turns = service.sleeves[0], []
    bad = SimpleNamespace(
        cfg=SimpleNamespace(name="bad"), intraday=False, clock_drift=None, ready=True, halted=lambda: None,
        stop_file=lambda: None, recover=lambda: True, unfinished=None, unsent=lambda day: [],
        close=lambda: None,
    )  # fmt: skip

    def refuse(sleeves_after: int = 0, again: bool = False) -> int:
        turns.append(sleeves_after)
        raise BrokerUnavailableError("503")

    bad.submit_pending = refuse
    service.sleeves[:] = [bad, good]
    assert run(20) == []
    assert run(21) == []
    assert turns == [1, 0]
    assert all(o.state is not OrderState.NEW for o in good.oms.orders())
    assert "bad" in "".join(run(27)) + _body(service, f"orders not sent for {MORNING}")
    service.sleeves[:] = [good]


def test_a_try_that_takes_too_long_leaves_the_next_sleeve_out(outage, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    service, broker, net, run = outage
    net(False)
    run(20)
    net(True)
    good = service.sleeves[0]
    slow = SimpleNamespace(
        cfg=SimpleNamespace(name="slow"), intraday=False, clock_drift=None, ready=True, halted=lambda: None,
        stop_file=lambda: None, unfinished="x", unsent=lambda day: [], close=lambda: None,
        recover=lambda: at(service.now, broker, utc(MORNING, 9, 27, 40)), submit_pending=lambda **_: 0,
    )  # fmt: skip
    service._mornings["slow"] = replace(service._mornings["bh"])
    service.sleeves[:] = [slow, good]
    assert run(26) == []
    assert broker.submit_calls == 0
    assert run(28) == [f"orders not sent for {MORNING}"]
    assert "no time left" in _body(service, f"orders not sent for {MORNING}")
    service.sleeves[:] = [good]


def test_no_try_on_a_holiday_and_the_times_of_the_tries(svc) -> None:  # type: ignore[no-untyped-def]
    service, clock, broker = svc
    at(clock, broker, utc(date(2016, 7, 4), 9, 21))
    service.submit_again()
    assert not service.missed_matters("submit_again", utc(MORNING, 9, 28))
    trigger = build_scheduler(service).get_job("submit_again").trigger
    fires, t = [], trigger.get_next_fire_time(None, utc(MORNING, 9, 0))
    while t.astimezone(service.tz).date() == MORNING:
        fires.append(f"{t.astimezone(service.tz):%H:%M}")
        t = trigger.get_next_fire_time(t, t + timedelta(seconds=1))
    assert fires == [f"09:{m}" for m in range(21, 29)]


def _titles(service) -> list[str]:  # type: ignore[no-untyped-def]
    return [json.loads(line)["title"] for line in alerts(service).splitlines()]


def test_orders_left_by_an_outage_are_alerted_at_startup(svc) -> None:  # type: ignore[no-untyped-def]
    service, clock, broker = svc
    service.startup()
    at(clock, broker, utc(date(2016, 6, 29), 16, 20))
    service.decide()
    day = date(2016, 6, 30)
    at(clock, broker, utc(day, 9, 10))  # before the orders are due
    service.check_missed_today()
    assert f"orders not sent for {day}" not in _titles(service)
    at(clock, broker, utc(day, 9, 40))
    service.check_missed_today()
    assert _titles(service).count(f"orders not sent for {day}") == 1
    assert f"no fill check for {day}" not in _titles(service)  # nothing was sent, so nothing is working
    sleeve = service.daily()[0]
    order = next(o for o in sleeve.oms.orders(open_only=True))
    with sleeve.oms._tx() as con:
        con.execute("UPDATE orders SET state='submitted' WHERE client_order_id=?", (order.client_order_id,))
    at(clock, broker, utc(day, 10, 0))
    service.check_missed_today()
    assert f"no fill check for {day}" in _titles(service)
    before = len(_titles(service))
    for s in service.daily():
        s.stop_file = lambda: Path("STOP")
    service.check_missed_today()
    assert len(_titles(service)) == before  # stopped sleeves send nothing by design


def test_a_sleeve_that_starts_later_misses_no_end_of_day(svc) -> None:  # type: ignore[no-untyped-def]
    service, clock, broker = svc
    service.startup()
    day = date(2016, 6, 29)
    for s in service.sleeves:
        s.cfg = s.cfg.model_copy(update={"start": date(2016, 6, 30)})
    at(clock, broker, utc(day, 19, 45))
    service.check_missed_today()
    assert f"no end of day for {day}" not in _titles(service)


@pytest.mark.parametrize("content", ["", "\0" * 60, "{}", "[]"])
def test_a_damaged_end_of_day_record_is_replaced(svc, content) -> None:  # type: ignore[no-untyped-def]
    service, clock, broker = svc
    day = date(2016, 6, 29)
    at(clock, broker, utc(day, 18, 0))
    path = service._eod_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    service.check_missed_today()
    assert f"no end of day for {day}" in _titles(service)
    service._record_eod(day)
    assert json.loads(path.read_text(encoding="utf-8"))["session"] == day.isoformat()


def test_a_failing_check_does_not_stop_the_service(svc, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    service, *_ = svc
    monkeypatch.setattr(service, "is_session", lambda: 1 / 0)
    service.check_missed_today()
    assert "check for missed jobs failed" in _titles(service)


def _session_alerts(service) -> list[tuple[str, str]]:  # type: ignore[no-untyped-def]
    rows = [json.loads(line) for line in alerts(service).splitlines()]
    assert all(r["level"] == "critical" for r in rows if r["title"].startswith("missed session"))
    return [(r["title"], r["body"]) for r in rows if r["title"].startswith("missed session")]


def _restarted(service, clock, broker) -> PaperService:  # type: ignore[no-untyped-def]
    return PaperService(
        service.system, KEYS, service.ctx, service.alerter, now=clock,
        broker_factory=lambda k, s: broker, environ={}, root=service.paper.state_dir,
    )  # fmt: skip


FRIDAY, TUESDAY = date(2016, 7, 1), date(2016, 7, 5)  # Monday 07-04 is a holiday


def test_a_missed_session_is_alerted_once_over_a_long_weekend(svc) -> None:  # type: ignore[no-untyped-def]
    service, clock, broker = svc
    service.startup()
    at(clock, broker, utc(FRIDAY, 19, 59))
    service.beat()  # Thursday, never decided either
    [(title, _)] = _session_alerts(service)
    assert title == "missed session: 2016-06-30"
    at(clock, broker, utc(TUESDAY, 8, 0))  # off since Friday evening
    for _ in range(2):  # and not again after the next restart
        again = _restarted(service, clock, broker)
        again.check_missed_today()
        again.beat()
        again.close()
    [_, (title, body)] = _session_alerts(service)
    assert title == "missed session: 2016-07-01"
    assert "No decision: bh. " in body
    assert "2016-07-05 16:20" in body  # made up this evening
    assert "No end of day: bh. " in body
    assert "only before 2016-07-05 09:30 ET" in body
    assert "paper eod --date 2016-07-01`" in body


@pytest.mark.parametrize(("day", "offered"), [(date(2016, 7, 4), True), (TUESDAY, False)])
def test_an_end_of_day_by_hand_is_offered_only_before_the_next_open(svc, day: date, offered: bool) -> None:  # type: ignore[no-untyped-def]
    """Woken at 10:00, on the holiday or in the next session: from its open on it would record that day's
    account under Friday's date."""
    service, clock, broker = svc
    service.startup()
    at(clock, broker, utc(day, 10, 0))
    service.beat()
    [(title, body)] = _session_alerts(service)
    assert title == "missed session: 2016-07-01"
    assert ("only before 2016-07-05 09:30 ET" in body) is offered
    assert ("paper eod" in body) is offered
    assert ("Its summary stays missing" in body) is not offered


@pytest.mark.parametrize(
    ("hour", "minute", "today"), [(16, 19, "sure"), (16, 21, "maybe"), (19, 59, "maybe"), (20, 0, "no")]
)
def test_which_evening_makes_a_missed_decision_up(svc, hour: int, minute: int, today: str) -> None:  # type: ignore[no-untyped-def]
    """Woken between 16:20 and 20:00, the evening's own job may still be waiting behind this check."""
    service, clock, broker = svc
    service.startup()
    day = date(2016, 6, 29)
    at(clock, broker, utc(day, hour, minute))
    service.beat()
    [(_, body)] = _session_alerts(service)
    assert ("the job of 2016-06-29 16:20 makes it up" in body) is (today == "sure")
    assert ("Today's decision makes it up if it is still made before 20:00" in body) is (today == "maybe")
    assert ("2016-06-30 16:20" in body) is (today != "sure")


def test_a_running_service_checks_the_session_when_its_jobs_can_no_longer_start(svc) -> None:  # type: ignore[no-untyped-def]
    service, clock, broker = svc
    service.startup()
    wednesday, thursday = date(2016, 6, 29), date(2016, 6, 30)
    at(clock, broker, utc(wednesday, 16, 20))
    service.decide()
    at(clock, broker, utc(wednesday, 16, 30))
    service.end_of_day()
    at(clock, broker, utc(wednesday, 20, 0))
    service.beat()
    assert _session_alerts(service) == []
    at(clock, broker, utc(thursday, 16, 20))
    service.decide()  # but no end of day
    at(clock, broker, utc(thursday, 19, 59))
    service.beat()
    assert _session_alerts(service) == []  # it may still run
    at(clock, broker, utc(thursday, 20, 0))
    service.beat()
    service.check_missed_today()  # a restart that evening: said once, by one check
    [(title, body)] = _session_alerts(service)
    assert title == "missed session: 2016-06-30"
    assert "No decision" not in body
    assert not any(t.startswith("no end of day") for t in _titles(service))


def test_the_check_for_splits_shares_the_time_among_the_sleeves(svc, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    service, clock, broker = svc
    one = service.sleeves[0]
    monkeypatch.setattr(service, "daily", lambda: [one, one, one])
    after: list[int] = []
    monkeypatch.setattr(type(one), "submit_pending", lambda s, sleeves_after=0: after.append(sleeves_after))
    at(clock, broker, utc(date(2016, 6, 29), 9, 20))
    service.submit()
    assert after == [2, 1, 0]


def test_several_missed_sessions_make_one_alert(svc) -> None:  # type: ignore[no-untyped-def]
    service, clock, broker = svc
    service.startup()
    day = date(2016, 6, 28)
    at(clock, broker, utc(day, 16, 20))
    service.decide()
    service.end_of_day()
    at(clock, broker, utc(day, 20, 0))
    service.beat()
    at(clock, broker, utc(date(2016, 7, 2), 10, 0))  # woken on Saturday
    service.beat()
    [(title, body)] = _session_alerts(service)
    assert title == "missed sessions: 2016-06-29, 2016-06-30, 2016-07-01"
    assert "2016-07-05 16:20" in body


def test_new_and_halted_sleeves_missed_no_session(svc) -> None:  # type: ignore[no-untyped-def]
    service, clock, broker = svc
    service.startup()
    sleeve = service.sleeves[0]
    sleeve.cfg = sleeve.cfg.model_copy(update={"start": TUESDAY})
    at(clock, broker, utc(TUESDAY, 8, 0))
    service.beat()
    assert _session_alerts(service) == []  # Friday was before its start
    sleeve.cfg = sleeve.cfg.model_copy(update={"start": date(2016, 6, 1)})
    sleeve.halt("test")
    at(clock, broker, utc(TUESDAY, 20, 0))
    service.beat()
    [(_, body)] = _session_alerts(service)
    assert "No decision" not in body  # a halted sleeve doesn't decide, but has an end of day


def test_a_missed_session_names_what_an_intraday_sleeve_still_holds(svc, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    service, clock, broker = svc
    service.startup()
    sleeve = service.sleeves[0]
    sleeve.intraday = True
    opened = {"SPY": FRIDAY, "QQQ": TUESDAY}  # QQQ was bought today
    monkeypatch.setattr(sleeve, "opened_sessions", lambda: opened)
    at(clock, broker, utc(TUESDAY, 10, 0))
    service.beat()
    [(_, body)] = _session_alerts(service)
    assert "Held over the close: bh (SPY). " in body


def test_a_failing_session_check_is_alerted_once(svc, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    service, clock, broker = svc
    at(clock, broker, utc(TUESDAY, 8, 0))
    monkeypatch.setattr(service, "_eod_done", lambda _: 1 / 0)
    service.beat()
    service.beat()
    assert _titles(service).count("check for missed jobs failed") == 1


def _by_hand(service, clock, broker) -> dict[str, bool]:  # type: ignore[no-untyped-def]
    """`wf paper decide`: its own service on the same order database."""
    other = PaperService(
        service.system, KEYS, service.ctx, service.alerter, now=clock,
        broker_factory=lambda k, s: broker, environ={}, root=service.paper.state_dir,
    )  # fmt: skip
    try:
        return other.decide_late()
    finally:
        other.close()


def _orders(service) -> list[tuple[str, str, str]]:  # type: ignore[no-untyped-def]
    return [(o.client_order_id, o.symbol, o.state.value) for o in service.sleeves[0].oms.orders()]


def test_a_second_try_keeps_the_orders_of_a_decision_that_broke_off(svc, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    service, clock, broker = svc
    service.startup()
    day = date(2016, 6, 29)
    at(clock, broker, utc(day, 16, 20))
    oms = type(service.sleeves[0].oms)
    set_value = oms.set_value

    def broken(self, key: str, value: object) -> None:  # type: ignore[no-untyped-def]
        if key == LAST_TICK_KEY:
            raise OSError("disk I/O error")
        set_value(self, key, value)

    with monkeypatch.context() as patch:
        patch.setattr(oms, "set_value", broken)
        service.decide()
    before = _orders(service)
    assert [(s, state) for _, s, state in before] == [("SPY", "new")]
    assert service._undecided(day) == ["bh"]
    at(clock, broker, utc(day, 17, 0))
    assert _by_hand(service, clock, broker) == {"bh": True}
    assert _orders(service) == before  # not cancelled, not doubled


def test_a_decision_by_hand_during_the_scheduled_one_keeps_the_orders(svc, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    service, clock, broker = svc
    service.startup()
    day = date(2016, 6, 29)
    at(clock, broker, utc(day, 16, 31))
    sleeve = service.sleeves[0]
    view = sleeve.account_view
    meanwhile = []

    def slow():  # type: ignore[no-untyped-def]
        monkeypatch.setattr(sleeve, "account_view", view)
        meanwhile.append(_by_hand(service, clock, broker))
        return view()

    monkeypatch.setattr(sleeve, "account_view", slow)
    service.decide()
    assert meanwhile == [{"bh": True}]
    assert [(s, state) for _, s, state in _orders(service)] == [("SPY", "new")]


# ---------------------------------------------------------------- tracking and the day's opening prices
def test_tracking_starts_from_the_equity_before_the_start(svc, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """The sleeve earned 500 before its start: the replay starts with 100,500, so that is no gap."""
    service, *_ = svc
    s = service.sleeves[0]
    s.oms.set_value(EQUITY_START_KEY, "100000.0")
    seen: list[float | None] = []

    def recorded(*a, starting_cash=None, **kw):  # type: ignore[no-untyped-def]
        seen.append(starting_cash)
        return replay(*a, starting_cash=starting_cash, **kw)

    monkeypatch.setattr(scheduler, "replay", recorded)
    service._tracking(s, date(2016, 6, 2))
    rows = [("2016-05-27", 100_200.0), ("2016-05-31", 100_500.0), ("2016-06-01", 100_490.0)]
    s.dir.mkdir(parents=True, exist_ok=True)
    (s.dir / "equity.jsonl").write_text(
        "".join(json.dumps({"session": d, "equity": e, "cash": e}) + "\n" for d, e in rows), encoding="utf-8"
    )
    line = service._tracking(s, date(2016, 6, 1))
    assert seen == [100_000.0, 100_500.0]
    assert "(gap -10)" in line


def test_the_replay_counts_purchases_as_configured(svc, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    service, *_ = svc
    seen: list[bool] = []

    def recorded(*a, gross_counts_pending, **kw):  # type: ignore[no-untyped-def]
        seen.append(gross_counts_pending)
        return replay(*a, gross_counts_pending=gross_counts_pending, **kw)

    monkeypatch.setattr(scheduler, "replay", recorded)
    service._tracking(service.sleeves[0], date(2016, 6, 2))
    assert not service.paper.replay_gross_counts_pending  # off by default
    monkeypatch.setattr(
        service, "paper", service.paper.model_copy(update={"replay_gross_counts_pending": True})
    )
    service._tracking(service.sleeves[0], date(2016, 6, 2))
    assert seen == [False, True]


def test_challengers_can_buy_like_the_champion(svc, monkeypatch, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    service, *_ = svc
    s = service.sleeves[0]
    seen: list[object] = []

    def recorded(*a, buys_like=None, **kw):  # type: ignore[no-untyped-def]
        seen.append(buys_like)
        return replay(*a, buys_like=buys_like, **kw)

    monkeypatch.setattr(scheduler, "replay", recorded)
    day = date(2016, 6, 2)
    service._shadow("x", s.run, s.cfg.feed, day, day)  # off by default
    service.desk.cfg = promoting(tmp_path, same_purchase_rule=True)
    service._shadow("x", s.run, s.cfg.feed, day, day)
    service._shadow("x", s.run, s.cfg.feed, day, day, s.cfg)  # a sleeve without keys is no challenger
    assert seen == [None, s.cfg, None]


def _decision(service: PaperService, day: str, kind: str = "decision") -> None:
    """A decision without orders (or, `stale_bar`, one made too late to buy) on a daily bar."""
    bar = pd.Timestamp(day, tz="America/New_York")
    service.sleeves[0].oms.log_event(kind, **({"at": bar} if kind == "decision" else {"bar": bar}))


def test_an_order_only_on_final_bars_is_alerted(svc) -> None:  # type: ignore[no-untyped-def]
    service, *_ = svc  # the paper sleeve decided to buy nothing, its replay buys SPY on its first session
    _decision(service, "2016-06-01")
    line = service._tracking(service.sleeves[0], date(2016, 6, 1))
    assert "buy SPY: only on final bars" in line
    assert "bh: order parity mismatch" in alerts(service)


@pytest.mark.parametrize("cause", ["halt", "stop", "missed"])
def test_no_decision_is_no_order_mismatch(svc, cause: str) -> None:  # type: ignore[no-untyped-def]
    service, *_ = svc
    service.startup()
    s = service.sleeves[0]
    _decision(service, "2016-05-31")  # another session's doesn't count
    if cause == "halt":
        s.halt("daily loss")
    elif cause == "stop":
        s.dir.mkdir(parents=True, exist_ok=True)
        (s.dir / "STOP").touch()
    line = service._tracking(s, date(2016, 6, 1))
    assert "orders not compared with the replay: no decision on 2016-06-01" in line
    assert {"halt": "halted: daily loss", "stop": "STOP exists", "missed": "missed, or not made yet"}[
        cause
    ] in line
    assert "order parity mismatch" not in alerts(service)


def test_a_decision_after_the_evening_job_is_no_order_mismatch(svc) -> None:  # type: ignore[no-untyped-def]
    """As on 2026-12-22: the summary at 16:30, the decision at 16:42. The next evening compares its own
    session only, when both sides hold SPY or have just ordered it."""
    service, clock, broker = svc
    service.startup()
    s, day = service.sleeves[0], date(2016, 6, 1)
    at(clock, broker, utc(day, 16, 30))
    assert "no decision on 2016-06-01 (missed, or not made yet)" in service._tracking(s, day)
    at(clock, broker, utc(day, 16, 42))
    assert s.decide(day) == 1
    assert "not compared" not in service._tracking(s, day)
    assert "order parity mismatch" not in alerts(service)


def test_a_bar_seen_too_late_to_buy_is_not_compared(svc) -> None:  # type: ignore[no-untyped-def]
    service, *_ = svc
    service.startup()
    for day in ("2016-05-31", "2016-06-01"):
        _decision(service, day)
    s = service.sleeves[0]
    assert len(service._decided_bars(s, date(2016, 6, 1))) == 1
    _decision(service, "2016-06-01", "stale_bar")
    assert service._decided_bars(s, date(2016, 6, 1)) == set()


def test_purchases_on_bars_without_a_decision_are_counted(svc, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """An intraday sleeve halted at noon: its replay's later purchases are named in the summary, no alert."""
    service, *_ = svc
    service.startup()
    monkeypatch.setattr(service, "_decided_bars", lambda s, d: {pd.Timestamp("2016-06-01 10:00", tz="UTC")})
    line = service._tracking(service.sleeves[0], date(2016, 6, 1))
    assert "1 purchases of the replay not compared: the sleeve made no decision in time" in line
    assert "order parity mismatch" not in alerts(service)


def test_opening_prices_in_the_summary(svc, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    service, clock, broker = svc
    service.startup()
    at(clock, broker, utc(date(2016, 6, 28), 16, 20))
    service.decide()
    at(clock, broker, utc(date(2016, 6, 29), 9, 20))
    service.submit()
    broker.process({"SPY": 200.1})  # decided and opened at 200: 5 bps against the open
    at(clock, broker, utc(date(2016, 6, 29), 16, 30))
    assert "1 order: overnight move +0.0 bps (the market, not a cost), filled +5.0 bps against the open" in (
        service.end_of_day()
    )

    def broken(*a: object, **kw: object) -> None:
        raise OSError("disk")

    monkeypatch.setattr(service.ctx.cache, "get_bars", broken)
    assert service._opens(["SPY"], date(2016, 6, 29)) == {}
    assert service._closes(["SPY"], date(2016, 6, 29)) == {}


def test_equity_prefers_the_close_and_keeps_the_brokers_figure(svc) -> None:  # type: ignore[no-untyped-def]
    service, *_ = svc
    [sleeve] = service.sleeves
    rows = [
        {"session": "2016-06-27", "equity": 100.0, "cash": 1.0},  # from before the change
        {"session": "2016-06-28", "equity": 101.0, "cash": 1.0, "equity_at_close": 102.0},
    ]
    sleeve.dir.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps(r) + "\n" for r in rows)
    (sleeve.dir / "equity.jsonl").write_text(text, encoding="utf-8")
    broker, close = service._equity(sleeve)
    assert broker == {date(2016, 6, 27): 100.0, date(2016, 6, 28): 101.0}
    assert close == {date(2016, 6, 28): 102.0}


def test_the_runner_watches_the_backups_age(svc) -> None:  # type: ignore[no-untyped-def]
    """Another service than the one that makes them; without backups there is no job at all."""
    service, clock, _ = svc
    assert build_scheduler(service).get_job("backup_check") is None
    service.backups = True
    backup = service.system.backup.model_copy(update={"state_file": str(tmp_path_of(service) / "state.json")})
    service.system = service.system.model_copy(update={"backup": backup})
    job = build_scheduler(service).get_job("backup_check")
    assert "hour='20', minute='30'" in str(job.trigger)
    assert job.misfire_grace_time == 3 * 3600
    assert service.missed_matters("backup_check", clock.now)
    save_last(backup, LastBackup("n", clock.now, "daily", 1))
    log_file = service.paper.logs_dir / "alerts.log"
    before = alerts(service) if log_file.exists() else ""
    service.backup_check()
    assert (alerts(service) if log_file.exists() else "") == before
    clock.now += timedelta(days=5)
    service.backup_check()
    assert "no recent backup" in alerts(service)
    assert "the newest good backup is 120 hours old (n)" in alerts(service)


def test_a_long_job_beats_on_progress_until_its_stall_limit(svc, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """The month's universe refresh rewrites some 6,800 files without a report in between."""
    service, clock, _ = svc
    ticks = SimpleNamespace(now=0.0)
    monkeypatch.setattr(service.progress, "_clock", lambda: ticks.now)
    path = service.paper.logs_dir / "heartbeat" / "runner.json"
    ages: list[float | None] = []

    def work(minutes: int) -> None:
        for _ in range(minutes):
            ticks.now += 60
            clock.now += timedelta(seconds=60)
            service.ctx.cache.progress()
            ages.append(heartbeat.heartbeat_age_seconds(path, clock.now))

    service.heartbeat()
    work(1)
    assert ages == [60.0]  # no job is running
    ages.clear()
    service.paper = service.paper.model_copy(update={"stall_seconds": {"eod": 600.0}})
    guarded(service, "eod", lambda: work(12))()
    assert ages == [0.0] * 10 + [60.0, 120.0]


def test_an_evening_report_beats_only_in_the_job_and_survives_a_failed_beat(svc, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """`paper eod` by hand must not pose as the runner, and a full disk must not end the evening job."""
    service, _, _ = svc
    ticks = SimpleNamespace(now=0.0)
    monkeypatch.setattr(service.progress, "_clock", lambda: ticks.now)
    beats: list[str] = []
    monkeypatch.setattr(service.progress, "_beat", lambda: beats.append("beat"))
    assert service._safe(lambda: "done", "by hand") == "done"
    assert beats == []

    def report() -> None:
        ticks.now += 60
        beats.append(service._safe(lambda: "done", "report"))

    guarded(service, "eod", report)()
    assert beats == ["beat", "done"]

    def full_disk() -> None:
        raise OSError("disk full")

    monkeypatch.setattr(service.progress, "_beat", full_disk)
    beats.clear()
    guarded(service, "eod", report)()
    assert beats == ["done"]


def test_the_review_gives_the_retrainer_time_to_beat_after_a_sleep(svc, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    """The computer slept across 17:30: the review may start before the retrainer's first new beat."""
    service, clock, broker = svc
    review = service.system.review.model_copy(update={"reports_dir": tmp_path / "review"})
    service.system = service.system.model_copy(update={"review": review})
    service.startup()
    evening = utc(date(2016, 6, 29), 18, 40)
    folder = service.paper.logs_dir / "heartbeat"
    slept: list[float] = []
    back_after = 0.0

    def sleep(seconds: float) -> None:
        slept.append(seconds)
        at(clock, broker, clock.now + timedelta(seconds=seconds))
        if sum(slept) >= back_after:
            write_heartbeat(folder / "retrainer.json", clock.now)

    service.sleep = sleep

    def run(beat: datetime) -> str:
        slept.clear()
        at(clock, broker, evening)
        write_heartbeat(folder / "retrainer.json", beat)
        return str(service.review())

    assert run(evening - timedelta(minutes=10)).startswith("0 anomalies")
    assert slept == []  # fresh enough: no wait
    back_after = 55
    assert run(evening - timedelta(hours=2)).startswith("0 anomalies")
    assert 55 <= sum(slept) < 65  # no longer than needed
    back_after = 1e9
    assert "the retrainer has shown no progress for 2.0 hours" in run(evening - timedelta(hours=2))
    assert sum(slept) == scheduler.RETRAINER_WAIT_SECONDS
    # An earlier session's review doesn't look at the retrainer, so it doesn't wait either
    slept.clear()
    service.review(date(2016, 6, 28))
    assert slept == []


def test_the_runner_beats_while_it_waits_for_the_retrainer(svc) -> None:  # type: ignore[no-untyped-def]
    service, clock, broker = svc
    evening = utc(date(2016, 6, 29), 18, 40)
    at(clock, broker, evening)
    folder = service.paper.logs_dir / "heartbeat"
    write_heartbeat(folder / "retrainer.json", evening - timedelta(hours=2))

    def seconds_now() -> float:
        return float(clock.now.timestamp())

    service.progress = heartbeat.JobBeat(service.heartbeat, clock=seconds_now)
    service.heartbeat()
    ages: list[float] = []

    def sleep(seconds: float) -> None:
        at(clock, broker, clock.now + timedelta(seconds=seconds))
        ages.append(heartbeat_age_seconds(folder / "runner.json", clock.now) or 0.0)

    service.sleep = sleep
    guarded(service, "review", service.wait_for_retrainer)()
    assert clock.now - evening == timedelta(seconds=scheduler.RETRAINER_WAIT_SECONDS)
    assert 0 < max(ages) <= 40


def test_tracking_compares_fills_as_they_were_traded(svc, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """The replay has the shares and the price of the day; so must the paper fill, whatever has split since."""
    service, *_ = svc
    traded = FillRecord("c", "SPY", Side.BUY, 10, 200.0, 199.0, utc(date(2016, 6, 2), 9, 30))
    now = replace(traded, quantity=20, price=100.0, decision_price=99.5, ratio=2.0, traded_as="SPY")
    by_hand = replace(now, side=Side.SELL, by_hand=True)
    seen = []
    monkeypatch.setattr(service.sleeves[0].oms, "fills", lambda: [now])

    def recorded(sim, fills, *a):  # type: ignore[no-untyped-def]
        seen.append(fills)
        return compare(sim, fills, *a)

    monkeypatch.setattr(scheduler, "compare", recorded)
    service._tracking(service.sleeves[0], date(2016, 6, 2))
    assert seen == [[traded]]
    # A sale made by hand is no trade of the champion's.
    sold = []
    monkeypatch.setattr(service, "_champion_runner", lambda: service.sleeves[0])
    monkeypatch.setattr(service.sleeves[0].oms, "fills", lambda: [replace(now, side=Side.SELL), by_hand])

    def track(name, config, equity, sales):  # type: ignore[no-untyped-def]
        sold.extend(sales)
        raise RuntimeError("enough")

    monkeypatch.setattr(service.desk, "champion_config", lambda c: c)
    monkeypatch.setattr(service.desk, "champion_track", track)
    with pytest.raises(RuntimeError, match="enough"):
        service._promotion(date(2016, 6, 2))
    assert sold == [date(2016, 6, 2)]


@pytest.mark.parametrize("minute", [22, 32])
def test_a_restart_does_not_report_purchases_that_wait_for_the_sales(svc, minute: int) -> None:  # type: ignore[no-untyped-def]
    service, clock, broker = svc
    service.startup()
    [sleeve] = service.sleeves
    at(clock, broker, utc(date(2016, 6, 28), 16, 20))
    service.decide()
    [order] = sleeve.oms.orders(open_only=True)
    at(clock, broker, utc(date(2016, 6, 29), 9, minute))
    service._mornings.clear()
    mark = json.dumps({"day": "2016-06-29", "rule": "gross", "detail": "no room"})
    sleeve.oms.set_value(WAITING_KEY + order.client_order_id, mark)
    service.check_missed_today()
    assert service._mornings == {}
    assert "orders not sent" not in alerts(service)
    sleeve.oms._db.execute("DELETE FROM kv WHERE key = ?", (WAITING_KEY + order.client_order_id,))
    service.check_missed_today()  # as before without the mark
    assert ("orders not sent" in alerts(service)) is (minute == 32)
    assert (service._mornings != {}) is (minute == 22)


def test_a_restart_does_not_ask_for_a_fill_check_of_an_order_given_up(svc) -> None:  # type: ignore[no-untyped-def]
    service, clock, broker = svc
    service.startup()
    [sleeve] = service.sleeves
    sleeve.cfg = sleeve.cfg.model_copy(update={"order_type": LiveOrderType.MARKETABLE_LIMIT})
    at(clock, broker, utc(date(2016, 6, 28), 16, 20))
    service.decide()
    at(clock, broker, utc(date(2016, 6, 29), 9, 20))
    broker.fail_next = [Failure.UNAVAILABLE]
    service.submit()
    at(clock, broker, utc(date(2016, 6, 29), 10, 0))
    service.startup()
    service.check_missed_today()
    assert "without an answer" in alerts(service)
    assert "no fill check" not in alerts(service)
    assert sleeve.halted() is None


def held_spy(svc, monkeypatch, *actions: tuple[str, date, float]):  # type: ignore[no-untyped-def]
    """bh bought 10 SPY on 06-28; it is the evening of 06-29."""
    service, clock, broker = svc
    service.startup()
    at(clock, broker, utc(date(2016, 6, 28), 10, 0))
    [sleeve] = service.sleeves
    order = sleeve.oms.submit(
        OrderIntent(
            clock.now.date(), clock.now, "SPY", Side.BUY, 10, LiveOrderKind.LIMIT, LiveTif.DAY, 200, 201
        )
    )
    broker.fill(order.client_order_id, 10, 200.0)
    sleeve.oms.sync()
    at(clock, broker, utc(date(2016, 6, 29), 16, 30))
    rows = [{"symbol": "SPY", "ex_date": d, "kind": k, "ratio": v, "amount": v} for k, d, v in actions]
    store = service.ctx.actions
    monkeypatch.setattr(store, "read", lambda symbols: pd.DataFrame(rows))
    monkeypatch.setattr(store, "missing", lambda *a: {})
    monkeypatch.setattr(store, "ensure", lambda *a: pytest.fail("no request"))
    return service, sleeve, broker


def test_the_evening_names_a_dividend_paper_does_not_book(svc, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    day = date(2016, 6, 29)
    service, sleeve, broker = held_spy(svc, monkeypatch, ("dividend", day, 0.15))
    line = service._ex_dates(sleeve, day)
    assert line == "ex-dividend: 10 SPY x 0.15 = $1.50 (not booked by paper, $1.50 since the start)"
    monkeypatch.setattr(broker, "name", "alpaca_live")
    assert "due on the pay date" in service._ex_dates(sleeve, day)
    assert service._ex_dates(sleeve, date(2016, 6, 30)) == ""
    monkeypatch.setattr(service.ctx.actions, "missing", lambda *a: {"SPY": []})
    assert "ex-dates not known yet: SPY" in service._ex_dates(sleeve, date(2016, 6, 30))


def test_the_evening_repeats_a_split_until_confirmed(svc, monkeypatch, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    day = date(2016, 6, 29)
    service, sleeve, broker = held_spy(svc, monkeypatch, ("split", day, 4.0))
    opens: dict[str, float] = {}
    monkeypatch.setattr(service, "_opens", lambda symbols, session: opens)
    assert "(estimated)" in service._ex_dates(sleeve, day)
    opens["SPY"] = 50.5
    assert "a false loss of $1,515.00" in service._ex_dates(sleeve, day)
    service.paper = service.paper.model_copy(update={"promotion": promoting(tmp_path)})
    monkeypatch.setattr(broker, "name", "alpaca_live")
    service._ex_dates(sleeve, day)
    told = [json.loads(line) for line in alerts(service).splitlines()]
    told = [a for a in told if a["title"] == "bh: split not booked by Alpaca"]
    assert [a["level"] for a in told] == ["critical"] * 3
    assert "paper correct equity bh SPY --ex-date 2016-06-29" in told[1]["body"]
    assert "paper accounts don't book splits" in told[1]["body"]
    assert "no challenger is judged" not in told[1]["body"]  # not the champion's sleeve
    assert "no challenger is judged" in told[2]["body"]
    assert "should have booked it" in told[2]["body"]
    path = sleeve.dir / "splits.jsonl"
    assert len(path.read_text(encoding="utf-8").splitlines()) == 2  # the estimate, then the amount; no third
    [split] = read_splits(sleeve.dir).values()
    write_split(sleeve.dir, confirm(split, None, "seen"), service.now())
    assert service._ex_dates(sleeve, day) == ""


def test_a_split_that_alpaca_booked_is_not_reported(svc, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    day = date(2016, 6, 29)
    service, sleeve, broker = held_spy(svc, monkeypatch, ("split", day, 4.0))
    broker.quantities["SPY"] = 40
    assert service._ex_dates(sleeve, day) == ""
    assert not (sleeve.dir / "splits.jsonl").exists()


def test_the_summary_has_the_ex_dates(svc, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    service, *_ = svc
    service.startup()
    monkeypatch.setattr(service, "_ex_dates", lambda s, session: "ex-dividend: a line")
    monkeypatch.setattr(service, "_safe", lambda fn, what, **_: fn() if what == "ex-dates" else "")
    assert "\n  ex-dividend: a line\n" in service.end_of_day(date(2016, 6, 28))


def test_unknown_ex_dates_hold_a_demotion_only_for_a_while(svc, monkeypatch, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    days = [date(2016, 6, 28), date(2016, 6, 29), date(2016, 6, 30), date(2016, 7, 1)]
    service, _, broker = svc
    service.paper = service.paper.model_copy(update={"promotion": promoting(tmp_path)})
    service.desk.cfg = service.paper.promotion
    service.startup()
    [sleeve] = service.sleeves
    asked: list[bool] = []

    def review(champion: Track, judge: bool) -> Review:
        asked.append(judge)
        return DEMOTED

    monkeypatch.setattr(service.desk, "review", review)

    def down() -> None:
        raise BrokerUnavailableError("silent")

    with monkeypatch.context() as m:
        m.setattr(broker, "positions", down)
        with pytest.raises(BrokerUnavailableError):
            service._ex_dates(sleeve, days[0])
        assert "nobody is judged or demoted: ex-dates not known" in service._promotion(days[0])
        for day in days[1:]:
            with pytest.raises(BrokerUnavailableError):
                service._ex_dates(sleeve, day)
        assert service._blind(sleeve, days[2])
        assert not service._blind(sleeve, days[3])  # the fourth evening: the figures count as they are
    service._ex_dates(sleeve, days[1])
    assert not service._blind(sleeve, days[1])
    with monkeypatch.context() as m:
        m.setattr(service.ctx.actions, "missing", lambda *a: {"SPY": []})
        service._ex_dates(sleeve, days[1])
        assert service._blind(sleeve, days[1])
    service._ex_dates(sleeve, days[1])
    assert asked == [False]
    assert "DEMOTED bh -> cash" in service._promotion(days[1])


CLOCK_TITLE = "the computer's clock is off"


def clock_warnings(service: PaperService) -> list[dict[str, str]]:
    path = service.paper.logs_dir / "alerts.log"
    rows = [json.loads(r) for r in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []
    return [r for r in rows if r["title"] == CLOCK_TITLE]


@pytest.mark.parametrize(
    ("ahead", "text"),
    [(3.0, None), (-3.0, None), (3.4, "3.4 s ahead of"), (-3.4, "3.4 s behind"), (7.0, "7.0 s ahead of")],
)
def test_a_drifting_clock_warns_and_never_halts(svc, ahead: float, text: str | None) -> None:  # type: ignore[no-untyped-def]
    service, clock, broker = svc
    service.startup()
    broker.now = clock.now - timedelta(seconds=ahead)
    service.clock_check()
    [sleeve] = service.sleeves
    assert sleeve.ready
    assert sleeve.halted() is None  # also beyond the halt limit: only a start check halts
    found = clock_warnings(service)
    if text is None:
        assert found == []
        return
    [row] = found
    assert row["level"] == "warn"
    assert text in row["body"]
    assert "Beyond 5 s" in row["body"]
    assert "before 09:20" in row["body"]
    assert "Settings > Time & language > Date & time > Sync now" in row["body"]


def test_each_kind_of_clock_check_warns_once_a_day(svc) -> None:  # type: ignore[no-untyped-def]
    """An early warning must not silence a later check: the clock gets worse until somebody corrects it."""
    service, clock, broker = svc
    day = date(2016, 6, 28)

    def look(at_: datetime, ahead: float, check: Callable[[], None]) -> list[str]:
        clock.now = at_
        broker.now = clock.now - timedelta(seconds=ahead)
        before = len(clock_warnings(service))
        for _ in range(2):  # the second time nothing is sent
            check()
            service._clock_warned = set()  # a restart: only the file is left
        return [r["body"].split(" Alpaca")[0] for r in clock_warnings(service)[before:]]

    assert look(utc(day, 0, 30), 3.1, service.startup) == ["It is 3.1 s ahead of"]
    assert look(utc(day, 7, 30), 3.8, service.clock_check) == ["It is 3.8 s ahead of"]
    assert look(utc(day, 8, 59), 4.0, service.clock_check) == []  # still the check of 07:30
    assert look(utc(day, 19, 0), 6.0, service.clock_check) == ["It is 6.0 s ahead of"]
    assert service.sleeves[0].halted() is None
    assert look(utc(date(2016, 6, 29), 7, 30), 4.0, service.clock_check) == ["It is 4.0 s ahead of"]


@pytest.mark.parametrize(
    "text",
    ["", "{", "[]", "null", '{"session": "2016-06-28"}', '{"session": "2016-06-28", "kinds": 1}',
     '{"session": "2016-06-27", "kinds": ["07:30"]}'],
)  # fmt: skip
def test_an_old_or_damaged_clock_file_silences_nothing(svc, text: str) -> None:  # type: ignore[no-untyped-def]
    service, clock, broker = svc
    service.paper.state_dir.mkdir(parents=True, exist_ok=True)
    service._clock_file().write_text(text, encoding="utf-8")
    broker.now = clock.now - timedelta(seconds=4)
    service.clock_check()
    assert len(clock_warnings(service)) == 1
    assert json.loads(service._clock_file().read_text(encoding="utf-8"))["kinds"] == ["07:30"]


def test_the_clock_warning_survives_a_full_disk(svc, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    service, clock, broker = svc
    broker.now = clock.now - timedelta(seconds=4)

    def full(*_: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(Path, "replace", full)
    service.clock_check()
    service.clock_check()
    assert len(clock_warnings(service)) == 1


def test_a_start_check_close_to_the_limit_warns(svc, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    service, clock, broker = svc
    [sleeve] = service.sleeves
    broker.now = clock.now - timedelta(seconds=30)
    service.startup()
    assert "host clock is +30.0 s off" in (sleeve.halted() or "")
    assert clock_warnings(service) == []  # the halt says it
    sleeve.resume()
    broker.now = clock.now - timedelta(seconds=4)
    order: list[str] = []
    reads: list[int] = []
    warn, read = service.alerter.warn, broker.clock

    def noted_warn(title: str, body: str = "") -> bool:
        order.append(title)
        return bool(warn(title, body))

    def noted_read() -> object:
        reads.append(1)
        return read()

    monkeypatch.setattr(service.alerter, "warn", noted_warn)
    monkeypatch.setattr(broker, "clock", noted_read)
    service._each("x", service.sleeves, lambda s: order.append("job"))
    assert order == ["job", CLOCK_TITLE]  # never before the orders
    assert len(reads) == 1  # by the start check itself: Alpaca isn't asked again
    assert sleeve.ready
    service._each("x", service.sleeves, lambda s: order.append("job"))
    assert order == ["job", CLOCK_TITLE, "job"]  # nothing new was measured


def test_a_failing_clock_check_does_not_stop_a_job(svc, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    service, clock, broker = svc
    broker.now = clock.now - timedelta(seconds=4)

    def broken(*_: object) -> None:
        raise ValueError("bad")

    monkeypatch.setattr(service, "_warn_clock", broken)
    service.startup()
    assert service.sleeves[0].ready
    assert "bad" not in alerts(service)


def test_a_silent_alpaca_is_asked_by_one_sleeve_only(svc) -> None:  # type: ignore[no-untyped-def]
    service, clock, _ = svc
    [good] = service.sleeves
    asked: list[str] = []

    def silent() -> None:
        asked.append("first")
        raise BrokerUnavailableError("silent")

    def answer() -> SimpleNamespace:
        asked.append("second")
        return SimpleNamespace(timestamp=clock.now - timedelta(seconds=4))

    first, second = (
        SimpleNamespace(cfg=SimpleNamespace(name=n), broker=SimpleNamespace(clock=c))
        for n, c in (("first", silent), ("second", answer))
    )
    service.sleeves[:] = [first, second]
    service.clock_check()
    assert asked == ["first"]
    service.sleeves[:] = []
    service.clock_check()  # only shadows: nobody to ask
    service.sleeves[:] = [good]
    assert clock_warnings(service) == []


@pytest.mark.parametrize("answer", [None, SimpleNamespace(timestamp=None), SimpleNamespace(timestamp=1)])
def test_an_answer_without_a_time_is_no_failed_job(svc, monkeypatch, answer: object) -> None:  # type: ignore[no-untyped-def]
    service, _, broker = svc
    monkeypatch.setattr(broker, "clock", lambda: answer)
    guarded(service, "clock_check", service.clock_check)()
    assert not (service.paper.logs_dir / "alerts.log").exists()


@pytest.mark.parametrize(
    ("behind", "text"),
    [((10.0, 0.2), None), ((10.0, 4.2), "4.2 s behind"), ((1.0, -4.2), None), ((-4.4, -4.2), "4.2 s ahead")],
)
def test_a_large_difference_is_read_twice(svc, monkeypatch, behind, text: str | None) -> None:  # type: ignore[no-untyped-def]
    """The first answer came after retries, so the host seems 10 s behind: is it really off?"""
    service, clock, broker = svc
    answers = iter(behind)
    monkeypatch.setattr(
        broker, "clock", lambda: SimpleNamespace(timestamp=clock.now + timedelta(seconds=next(answers)))
    )
    service.clock_check()
    found = [r["body"] for r in clock_warnings(service)]
    assert found == [] if text is None else text in found[0]


def test_the_clock_is_checked_every_morning_and_evening(svc) -> None:  # type: ignore[no-untyped-def]
    service, clock, _ = svc
    trigger = build_scheduler(service).get_job("clock_check").trigger
    saturday = utc(date(2016, 7, 2), 0, 0)
    first = trigger.get_next_fire_time(None, saturday)
    second = trigger.get_next_fire_time(first, first + timedelta(seconds=1))
    assert [t.astimezone(UTC) for t in (first, second)] == [
        utc(date(2016, 7, 2), 7, 30),
        utc(date(2016, 7, 2), 19, 0),
    ]
    assert not service.missed_matters("clock_check", clock.now)  # a computer that sleeps at 07:30


@pytest.mark.parametrize("change", ["promotion", "demotion", "demotion not recorded"])
def test_a_new_champions_clock_warning_comes_after_the_record(  # type: ignore[no-untyped-def]
    svc, monkeypatch, tmp_path: Path, change: str
) -> None:
    """The clock warning can take half a minute: a crash in it must not cost the registry's entry."""
    service, clock, broker = svc
    service.paper = service.paper.model_copy(update={"promotion": promoting(tmp_path)})
    service.desk.cfg = service.paper.promotion
    service.startup()
    clock.now = utc(date(2016, 6, 29), 16, 30)
    broker.now = clock.now - timedelta(seconds=4)
    review = DEMOTED
    if change == "promotion":
        empty = pd.Series(dtype=float)
        forward = pd.Series({"2016-06-28": 0.01})
        won = Track("bh2_shadow", SWING, forward, 0, empty, write_config(tmp_path, "bh2"), None, "r-2")
        won = replace(won, clock_key="key won")
        passed = Verdict(won.name, True, [], {"p_pnl": 0.95, "p_sharpe": 0.93, "sessions": 45.0})
        review = Review(Verdict("bh", True, [], {}, champion=True), [passed], [(won, passed)], won)
        service.desk.registry.start_clock(won.name, won.clock_key, "r", date(2016, 6, 1))
    monkeypatch.setattr(service.desk, "review", lambda champion, judge: review)
    monkeypatch.setattr(service.desk, "start_clocks", lambda on: None)
    order: list[str] = []
    record, look, warn = (
        service.desk.registry.record_promotion, service.desk.registry.record_look, service.alerter.warn
    )  # fmt: skip

    def noted_record(*args: str) -> None:
        order.append("record")
        if change == "demotion not recorded":
            raise sqlite3.OperationalError("database is locked")
        record(*args)

    def noted_look(*args: object) -> None:
        order.append("look")
        look(*args)

    def noted_warn(title: str, body: str = "") -> bool:
        if title == CLOCK_TITLE:
            order.append("clock")
        return bool(warn(title, body))

    monkeypatch.setattr(service.desk.registry, "record_promotion", noted_record)
    monkeypatch.setattr(service.desk.registry, "record_look", noted_look)
    monkeypatch.setattr(service.alerter, "warn", noted_warn)
    out = service._promotion(date(2016, 6, 29))
    assert ("PROMOTED bh2_shadow" if change == "promotion" else "DEMOTED bh -> cash") in out
    assert order == (["record", "look", "clock"] if change == "promotion" else ["record", "clock"])
    assert "4.0 s ahead of" in clock_warnings(service)[0]["body"]
    [sleeve] = service.sleeves
    assert sleeve.ready
    assert sleeve.halted() is None
