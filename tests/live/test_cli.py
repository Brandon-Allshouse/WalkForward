"""`wf paper ...` and `wf alerts test` with the service and secrets replaced (no network)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from typer.testing import CliRunner

from tests.data.mock_api import MockApi, make_context
from tests.live.conftest import Clock, utc
from tests.live.test_scheduler import KEYS, system_with
from walkforward.cli import app
from walkforward.engine.orders import Side
from walkforward.live import cli
from walkforward.live.brokers.base import BrokerUnavailableError, LiveOrderKind, LiveTif, OrderRequest
from walkforward.live.brokers.sim import SimLiveBroker
from walkforward.live.scheduler import PaperService
from walkforward.monitoring.alerts import Alerter, FileSink
from walkforward.monitoring.heartbeat import write_heartbeat
from walkforward.secrets import Secrets

runner = CliRunner()


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    system = system_with(tmp_path)
    clock = Clock(utc(date(2016, 6, 29), 10, 0))
    broker = SimLiveBroker(now=clock.now)
    made: list[PaperService] = []

    def service(sys_cfg, secrets):  # type: ignore[no-untyped-def]
        ctx = make_context(tmp_path / "data", MockApi(), now=clock)
        alerter = Alerter(FileSink(tmp_path / "logs" / "alerts.log"), now=clock)
        svc = PaperService(
            sys_cfg,
            secrets,
            ctx,
            alerter,
            now=clock,
            broker_factory=lambda k, s: broker,
            environ={},
            root=tmp_path,
        )
        made.append(svc)
        return svc

    monkeypatch.setattr(cli, "_system", lambda: system)
    monkeypatch.setattr(cli, "_secrets", lambda: KEYS)
    monkeypatch.setattr(cli, "_service", service)
    monkeypatch.setattr(cli, "_now", lambda: clock.now)
    return system, clock, broker, made


def test_check(env) -> None:  # type: ignore[no-untyped-def]
    result = runner.invoke(app, ["paper", "check"])
    assert result.exit_code == 0, result.output
    assert "bh: equity 100,000.00, cash 100,000.00, 0 positions, 0 open orders, market open" in result.output


def test_check_reports_broker_errors(env, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    _, _, broker, _ = env

    def down() -> None:
        raise BrokerUnavailableError("paper API down")

    monkeypatch.setattr(broker, "account", down)
    result = runner.invoke(app, ["paper", "check"])
    assert result.exit_code == 1
    assert "paper API down" in result.output


def test_status_halt_resume(env) -> None:  # type: ignore[no-untyped-def]
    system, clock, *_ = env
    result = runner.invoke(app, ["paper", "status"])
    assert "heartbeat: none" in result.output
    assert "bh: no state yet" in result.output
    # Some state: a startup creates the OMS database.
    svc = cli._service(system, KEYS)
    svc.sleeves[0].startup()
    write_heartbeat(system.paper.logs_dir / "heartbeat" / "runner.json", clock.now - timedelta(seconds=12))
    assert runner.invoke(app, ["paper", "halt"]).exit_code == 0
    assert runner.invoke(app, ["paper", "halt", "--sleeve", "bh"]).exit_code == 0
    assert runner.invoke(app, ["paper", "halt", "--sleeve", "nope"]).exit_code == 1
    svc.sleeves[0].halt("test halt")
    out = runner.invoke(app, ["paper", "status"]).output
    assert "heartbeat: 12 s ago" in out
    assert "KILL SWITCH ON" in out
    assert "bh: HALTED (test halt), STOP; 0 open orders; flat" in out
    assert runner.invoke(app, ["paper", "resume", "nope"]).exit_code == 1
    result = runner.invoke(app, ["paper", "resume", "bh"])
    assert "bh resumed" in result.output
    out = runner.invoke(app, ["paper", "status"]).output
    assert "bh: running; 0 open orders; flat" in out
    assert "KILL SWITCH" not in out
    svc.close()


def test_flatten(env) -> None:  # type: ignore[no-untyped-def]
    assert runner.invoke(app, ["paper", "flatten", "nope"]).exit_code == 1
    result = runner.invoke(app, ["paper", "flatten", "bh"])
    assert result.exit_code == 0, result.output
    assert "bh: 0 closing orders sent" in result.output


def test_eod_and_health(env) -> None:  # type: ignore[no-untyped-def]
    system, clock, *_ = env
    result = runner.invoke(app, ["paper", "eod", "--date", "2016-07-04"])
    assert "not a trading session" in result.output
    result = runner.invoke(app, ["paper", "health"])
    assert result.exit_code == 1
    assert "missing" in result.output
    hb = system.paper.logs_dir / "heartbeat" / "runner.json"
    write_heartbeat(hb, clock.now - timedelta(seconds=10))
    assert runner.invoke(app, ["paper", "health"]).exit_code == 0
    write_heartbeat(hb, clock.now - timedelta(seconds=500))
    assert "500 s old" in runner.invoke(app, ["paper", "health"]).output
    assert runner.invoke(app, ["paper", "health", "--name", "collector"]).exit_code == 1


def test_eod_runs(env) -> None:  # type: ignore[no-untyped-def]
    result = runner.invoke(app, ["paper", "eod", "--date", "2016-06-29"])
    assert result.exit_code == 0, result.output
    assert "bh_shadow (shadow)" in result.output


def test_run_service_until_interrupted(env, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    class FakeScheduler:
        def start(self) -> None:
            raise KeyboardInterrupt

    monkeypatch.setattr(cli, "build_scheduler", lambda svc: FakeScheduler())
    result = runner.invoke(app, ["paper"])
    assert result.exit_code == 0, result.output
    assert "paper service running: 1 sleeves" in result.output
    assert "stopped" in result.output


def test_run_refuses_live_traces(env, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from walkforward.live.guards import ModeGuardError

    def refuse(system, secrets):  # type: ignore[no-untyped-def]
        raise ModeGuardError("live-only variables")

    monkeypatch.setattr(cli, "_service", refuse)
    result = runner.invoke(app, ["paper"])
    assert result.exit_code == 1
    assert "live-only variables" in result.output


def test_alerts_test(env, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    system, *_ = env
    result = runner.invoke(app, ["alerts", "test"])
    assert result.exit_code == 0
    assert "none (log file only)" in result.output
    assert "walkforward test alert" in (system.paper.logs_dir / "alerts.log").read_text(encoding="utf-8")


def test_default_factories(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(Path(__file__).resolve().parents[2])
    assert cli._system().paper.sleeves
    assert isinstance(cli._secrets(), Secrets)
    assert cli._now().tzinfo is UTC
    assert isinstance(cli._now(), datetime)
    alerter = cli._alerter(system_with(tmp_path), Secrets())
    assert alerter.remote == []
    unused = OrderRequest("c", "A", Side.BUY, 1, LiveOrderKind.MARKET, LiveTif.DAY)
    assert unused.symbol == "A"


def test_collect_runs_until_interrupted(env, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    stopped: list[bool] = []

    class FakeService:
        thread = None

        def stop_stream(self) -> None:
            stopped.append(True)

    class FakeScheduler:
        def start(self) -> None:
            raise KeyboardInterrupt

    monkeypatch.setattr(cli, "_collector_service", lambda system, secrets: FakeService())
    monkeypatch.setattr(cli, "build_collector_scheduler", lambda svc, system: FakeScheduler())
    result = runner.invoke(app, ["collect"])
    assert result.exit_code == 0, result.output
    assert "collector running (websocket cap 30)" in result.output
    assert stopped == [True]


def test_collector_scheduler_jobs_never_raise(env, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    system, *_ = env
    alerts: list[str] = []

    class Boom:
        thread = None

        def alert(self, title: str, body: str) -> None:
            alerts.append(title)

        def minute(self) -> None:
            raise RuntimeError("x")

        def end_of_day(self) -> None:
            raise RuntimeError("y")

    sched = cli.build_collector_scheduler(Boom(), system)  # type: ignore[arg-type]
    assert {j.id for j in sched.get_jobs()} == {"minute", "eod"}
    for job in sched.get_jobs():
        job.func()
    assert alerts == ["collector error", "collector end of day failed"]
    assert (system.paper.logs_dir / "heartbeat" / "collector.json").exists()


def test_collector_service_factory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from tests.data.mock_api import config_for
    from walkforward.data import service as data_service

    monkeypatch.setattr(data_service, "open_data", lambda system, secrets: make_context(tmp_path, MockApi()))
    svc = cli._collector_service(config_for(tmp_path), KEYS)
    assert svc.collector.live is not None
    assert svc.stream_factory().__class__.__name__ == "AlpacaStream"
    svc.collector.ctx.close()


def test_service_logging_never_shows_request_urls(tmp_path: Path) -> None:
    import logging

    with cli._file_logging(tmp_path / "svc.log"):
        assert logging.getLogger("httpx").getEffectiveLevel() == logging.WARNING
        assert logging.getLogger("apscheduler").getEffectiveLevel() == logging.WARNING  # 30 s job noise
        logging.getLogger("httpx").info("HTTP Request: POST https://discord.com/api/webhooks/1/SECRET")
        logging.getLogger("walkforward.test").info("kept")
    text = (tmp_path / "svc.log").read_text(encoding="utf-8")
    assert "SECRET" not in text
    assert "kept" in text
