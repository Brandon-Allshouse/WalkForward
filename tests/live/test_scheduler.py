"""The paper service end to end on mocked data and a simulated broker; the job schedule."""

from __future__ import annotations

import json
import threading
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
import yaml

from tests.data.mock_api import MockApi, config_for, make_context
from tests.live.conftest import Clock, utc
from walkforward.config import (
    CostCalibrationConfig,
    LiveOrderType,
    ModelShadowConfig,
    PaperConfig,
    PromotionConfig,
    ShadowConfig,
    SleeveConfig,
    SystemConfig,
)
from walkforward.costs.calibration import CostFit
from walkforward.data.bars import Feed
from walkforward.live import scheduler
from walkforward.live.brokers.sim import SimLiveBroker
from walkforward.live.champion import Review
from walkforward.live.guards import ModeGuardError
from walkforward.live.promotion import SWING, ChampionState, Track, Verdict
from walkforward.live.scheduler import PaperService, build_scheduler, guarded
from walkforward.monitoring.alerts import Alerter, FileSink
from walkforward.secrets import Secrets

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
    cc = CostCalibrationConfig(spreads_dir=tmp_path / "costs" / "spreads", reports_dir=tmp_path / "reports")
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
    assert "tracking: paper" in summary
    assert "parity:" in summary
    assert "bh_shadow (shadow): equity" in summary
    assert (service.paper.state_dir / "shadows" / "bh_shadow" / "equity.csv").exists()
    assert (sleeve.dir / "tracking" / "sessions.csv").exists()
    assert "Daily summary 2016-06-29" in alerts(service)
    assert "costs: 0/200 marketable fills for calibration; default costs in use" in summary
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

    monkeypatch.setattr(service, "_calibrate_costs", calibrate)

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
        "fill_check",
        "eod",
        "review",
        "digest",
        "intraday",
        "heartbeat",
    }
    decide = sched.get_job("decide").trigger
    assert "hour='16'" in str(decide)
    assert "minute='20'" in str(decide)

    def broken() -> None:
        raise ValueError("bad")

    job = guarded(service, "x", broken)
    job()  # never raises
    assert "paper job x failed" in alerts(service)
    assert job.__name__ == "job_x"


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


def test_monthly_cost_calibration(svc, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    service, *_ = svc
    assert service._calibrate_costs(date(2016, 6, 30)) == "cost calibration: not enough fills yet"
    result = CostFit(datetime(2016, 6, 30, tzinfo=UTC), 250, 1.5, {"SPY": 1.25}, {"SPY": 250})
    monkeypatch.setattr(scheduler, "calibrate_now", lambda system, session: result)
    assert service._calibrate_costs(date(2016, 6, 30)) == f"cost calibration {result.version}"
    assert service.system.costs.half_spread_by_symbol == {"SPY": 1.25}
    assert "costs calibrated" in alerts(service)


def test_model_shadow_in_the_daily_summary(svc, monkeypatch, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    service, clock, broker = svc
    service.startup()
    calls: list[str] = []

    class Forward:
        def __init__(self, ctx: object, system: object, cfg: ModelShadowConfig) -> None:
            self.dir = tmp_path / "live" / "models" / cfg.name

        def refresh(self, session: date) -> None:
            calls.append("refresh")

        def update(self, session: date) -> int:
            calls.append("update")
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
    model_ok = Verdict("ms", True, [], {})
    review = Review(keep, [passed, model_ok], track, ["ms"])
    monkeypatch.setattr(service.desk, "review", lambda champion: review)
    out = service._promotion(date(2016, 6, 29))
    assert "PROMOTED bh2_shadow" in out
    new = service.sleeves[0]
    assert new is not old
    assert new.run.name == "bh2"
    assert not (old.dir / "strategy_state.pkl").exists()  # set aside for the old strategy
    state = ChampionState.load(tmp_path / "live" / "champion.yaml")
    assert state is not None
    assert (state.name, state.strategy_config) == ("bh2_shadow", challenger)
    assert "champion changed" in alerts(service)
    assert "ms: passes every promotion gate" in alerts(service)
    assert "promoted bh2_shadow over bh" in (tmp_path / "live" / "journal.md").read_text(encoding="utf-8")
    assert service.desk.registry.champion() == "r-2"

    # a bad run: demoted back to the previous champion, then to cash
    demote = Review(Verdict("bh", False, ["drawdown -20% beyond -15%"], {}, champion=True))
    monkeypatch.setattr(service.desk, "review", lambda champion: demote)
    out = service._promotion(date(2016, 6, 30))
    assert "DEMOTED bh2_shadow -> bh" in out
    assert service.sleeves[0].run.name == "bh"
    out = service._promotion(date(2016, 7, 1))
    assert "DEMOTED bh -> cash" in out
    assert service.sleeves[0].run.strategy == "cash"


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
        scheduler, "check_parity", lambda live, h, tol: SimpleNamespace(ok=True, line=lambda: "ok")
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
        cfg=SimpleNamespace(name="bad", feed=Feed.SIP, start=date(2016, 6, 1)), run=good.run, intraday=False,
        ready=True, halted=lambda: None, _last_reconcile=None, dir=good.dir, oms=good.oms, version="v",
        close=lambda: None, startup=broken, **dict.fromkeys(names, broken),
    )  # fmt: skip
    service.sleeves.insert(0, bad)
    monkeypatch.setattr(type(good), "submit_pending", lambda s: turns.append("submit"))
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
