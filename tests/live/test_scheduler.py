"""The paper service end to end on mocked data and a simulated broker; the job schedule."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
import yaml

from tests.data.mock_api import MockApi, config_for, make_context
from tests.live.conftest import Clock, utc
from walkforward.config import LiveOrderType, PaperConfig, ShadowConfig, SleeveConfig, SystemConfig
from walkforward.data.bars import Feed
from walkforward.live.brokers.sim import SimLiveBroker
from walkforward.live.guards import ModeGuardError
from walkforward.live.scheduler import PaperService, build_scheduler, guarded
from walkforward.monitoring.alerts import Alerter, FileSink
from walkforward.secrets import Secrets

KEYS = Secrets.model_validate({"alpaca_api_key": "k", "alpaca_secret_key": "s"})


def write_config(tmp_path: Path) -> Path:
    path = tmp_path / "bh.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "name": "bh",
                "strategy": "buy_hold",
                "params": {"weight": 0.1},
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
    return cfg.model_copy(update={"paper": paper})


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

    def boom(*a: object) -> str:
        raise RuntimeError("replay broke")

    monkeypatch.setattr(service, "_shadow", boom)
    at(clock, broker, utc(date(2016, 6, 30), 16, 30))
    summary = service.end_of_day()
    assert calls == [date(2016, 6, 30)]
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
        "submit",
        "fill_check",
        "eod",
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
