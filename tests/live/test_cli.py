"""`wf paper ...` and `wf alerts test` with the service and secrets replaced (no network)."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, date, datetime, timedelta
from functools import partial
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
from typer.testing import CliRunner

from tests.data.mock_api import MockApi, make_context
from tests.live.conftest import Clock, utc
from tests.live.test_scheduler import KEYS, system_with, write_config
from walkforward.cli import app
from walkforward.config import CostTableError
from walkforward.engine.orders import Side
from walkforward.live import cli, correct
from walkforward.live.brokers.base import BrokerUnavailableError, LiveOrderKind, LiveTif, OrderRequest
from walkforward.live.brokers.sim import Failure, SimLiveBroker
from walkforward.live.ex_dates import MissedSplit, read_splits, write_split
from walkforward.live.inputs import CacheData
from walkforward.live.oms import OrderIntent
from walkforward.live.promotion import ChampionState
from walkforward.live.runner import LOSS_KEY
from walkforward.live.scheduler import PaperService
from walkforward.monitoring.alerts import Alerter, FileSink
from walkforward.monitoring.heartbeat import write_heartbeat
from walkforward.secrets import Secrets

runner = CliRunner()
REAL_SERVICE = cli._service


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

    monkeypatch.setenv("WF_IN_CONTAINER", "1")
    monkeypatch.setattr(cli, "_system", lambda: system)
    monkeypatch.setattr(cli, "_secrets", lambda: KEYS)
    monkeypatch.setattr(cli, "_service", service)
    monkeypatch.setattr(cli, "_now", lambda: clock.now)
    return system, clock, broker, made


def test_only_the_service_sends_unsent_alerts_again(env, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """A command by hand beside it must not send the same stored alerts."""
    system, *_ = env
    kept: list[Path] = []
    monkeypatch.setattr(Alerter, "keep_unsent", lambda self, path: kept.append(path))
    runner.invoke(app, ["paper", "check"])
    assert kept == []
    monkeypatch.setattr(cli, "build_scheduler", lambda svc: SimpleNamespace(start=lambda: None, idle=True))
    result = runner.invoke(app, ["paper"])
    assert result.exit_code == 0, result.output
    assert kept == [system.paper.logs_dir / "unsent_runner.json"]


def test_check(env) -> None:  # type: ignore[no-untyped-def]
    result = runner.invoke(app, ["paper", "check"])
    assert result.exit_code == 0, result.output
    assert "bh: equity 100,000.00, cash 100,000.00, 0 positions, 0 open orders, market open" in result.output


def _unfit(env, monkeypatch, tmp_path: Path) -> Path:  # type: ignore[no-untyped-def]
    """The saved champion's config is missing; returns the cash config."""
    system, *_ = env
    cash = write_config(tmp_path, "cash_cfg", "cash")
    changes = {"champion_sleeve": "bh", "state_file": tmp_path / "champion.yaml", "cash_config": cash}
    promotion = system.paper.promotion.model_copy(update=changes)
    paper = system.paper.model_copy(update={"promotion": promotion})
    monkeypatch.setattr(cli, "_system", lambda: system.model_copy(update={"paper": paper}))
    ChampionState("gone", Path("gone.yaml"), date(2016, 6, 1)).save(promotion.state_file)
    return cash


def test_an_unfit_champions_sleeve_can_be_flattened(env, monkeypatch, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    _unfit(env, monkeypatch, tmp_path)
    svc = cli._service(cli._system(), KEYS)
    svc.startup()
    svc.close()
    assert "bh: HALTED (the saved champion can't run" in runner.invoke(app, ["paper", "status"]).output
    broker = env[2]
    broker.quantities["SPY"], broker.prices["SPY"] = 5, 200.0
    result = runner.invoke(app, ["paper", "flatten", "bh"])
    assert "bh: 1 closing orders sent" in result.output


def test_a_sleeve_that_is_not_started_points_to_the_broker(env, monkeypatch, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    _unfit(env, monkeypatch, tmp_path).unlink()
    says = "bh: NOT started, the saved champion can't run in it, nor can cash"
    for command in (["check"], ["status"], ["halt"], ["halt", "--sleeve", "bh"], ["flatten", "bh"]):
        result = runner.invoke(app, ["paper", *command])
        assert result.exit_code == (1 if command[0] == "flatten" else 0), result.output
        assert says in result.output
        assert "use Alpaca's website" in result.output
    assert "running" not in runner.invoke(app, ["paper", "status"]).output


@pytest.mark.parametrize("command", [["status"], ["halt"]])
def test_a_damaged_champion_file_stops_neither_status_nor_halt(  # type: ignore[no-untyped-def]
    env, monkeypatch, tmp_path: Path, command: list[str]
) -> None:
    _unfit(env, monkeypatch, tmp_path)
    svc = cli._service(env[0], KEYS)  # an order book for `status`
    svc.close()
    (tmp_path / "champion.yaml").write_text("name: [damaged", encoding="utf-8")
    result = runner.invoke(app, ["paper", *command])
    assert result.exit_code == 0, result.output
    assert "champion.yaml can't be read (ParserError)" in result.output
    if command == ["halt"]:
        assert (env[0].paper.state_dir / "STOP").exists()
    else:
        assert "bh: running; 0 open orders; flat" in result.output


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
    halted = runner.invoke(app, ["paper", "halt"])
    assert halted.exit_code == 0
    assert "Stops and exits already at Alpaca keep working" in halted.output
    assert runner.invoke(app, ["paper", "halt", "--sleeve", "bh"]).exit_code == 0
    assert runner.invoke(app, ["paper", "halt", "--sleeve", "nope"]).exit_code == 1
    svc.sleeves[0].halt("test halt")
    svc.sleeves[0].oms.set_value(LOSS_KEY, "2016-06-28 pending")
    out = runner.invoke(app, ["paper", "status"]).output
    assert "heartbeat: 12 s ago" in out
    assert "KILL SWITCH ON" in out
    assert "bh: HALTED (test halt), STOP; 0 open orders; flat" in out
    assert runner.invoke(app, ["paper", "resume", "nope"]).exit_code == 1
    for wrong in ([], ["bh", "--all"]):
        result = runner.invoke(app, ["paper", "resume", *wrong])
        assert result.exit_code == 1
        assert "name one sleeve, or --all" in result.output
    result = runner.invoke(app, ["paper", "resume", "bh"])
    assert "bh: its halt and its STOP file are gone" in result.output
    assert not svc.sleeves[0].oms.get_value(LOSS_KEY)
    assert "still stopped" in result.output  # the switch for all sleeves stays
    assert "paper resume --all" in result.output
    out = runner.invoke(app, ["paper", "status"]).output
    assert "bh: running; 0 open orders; flat" in out
    assert "KILL SWITCH ON" in out
    svc.sleeves[0].halt("again")
    assert runner.invoke(app, ["paper", "halt", "--sleeve", "bh"]).exit_code == 0
    result = runner.invoke(app, ["paper", "resume", "--all"])
    assert result.exit_code == 0
    assert "kill switch for all sleeves off" in result.output
    assert "bh: still HALTED (again), STOP" in result.output
    out = runner.invoke(app, ["paper", "status"]).output
    assert "bh: HALTED (again), STOP; 0 open orders; flat" in out
    assert "KILL SWITCH" not in out
    result = runner.invoke(app, ["paper", "resume", "bh"])
    assert "still stopped" not in result.output
    result = runner.invoke(app, ["paper", "resume", "--all"])
    assert "there was no STOP file for all sleeves" in result.output
    assert "still" not in result.output
    svc.close()


def test_flatten(env) -> None:  # type: ignore[no-untyped-def]
    assert runner.invoke(app, ["paper", "flatten", "nope"]).exit_code == 1
    result = runner.invoke(app, ["paper", "flatten", "bh"])
    assert result.exit_code == 0, result.output
    assert "bh: 0 closing orders sent" in result.output


def test_flatten_names_an_order_whose_fate_is_unclear(env) -> None:  # type: ignore[no-untyped-def]
    system, clock, broker, _ = env
    svc = cli._service(system, KEYS)
    sleeve = svc.sleeves[0]
    sleeve.startup()
    broker.fail_next = [Failure.TIMEOUT_BEFORE]
    sleeve.oms.submit(
        OrderIntent(
            clock.now.date(), clock.now, "SPY", Side.BUY, 5, LiveOrderKind.LIMIT, LiveTif.DAY, 200.0, 201.0
        )
    )
    svc.close()
    assert runner.invoke(app, ["paper", "halt"]).exit_code == 0
    result = runner.invoke(app, ["paper", "flatten", "bh"])
    assert result.exit_code == 1
    assert "bh: 0 closing orders sent" in result.output
    assert "the fate of the order in SPY is unclear, check Alpaca's website" in result.output
    assert "fate of the order in SPY" in (system.paper.logs_dir / "alerts.log").read_text(encoding="utf-8")


def test_flatten_sells_under_the_kill_switch(env) -> None:  # type: ignore[no-untyped-def]
    system, _, broker, _ = env
    svc = cli._service(system, KEYS)
    svc.sleeves[0].startup()
    svc.close()
    broker.quantities["SPY"], broker.prices["SPY"] = 5, 200.0
    assert runner.invoke(app, ["paper", "halt"]).exit_code == 0
    result = runner.invoke(app, ["paper", "flatten", "bh"])
    assert "bh: 1 closing orders sent" in result.output
    assert len(broker.open_orders()) == 1


def test_flatten_says_when_splits_could_not_be_checked(env, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    def down(*_: object) -> None:
        raise TimeoutError("no answer in 10 s")

    monkeypatch.setattr(CacheData, "share_changes", down)
    system, _, broker, _ = env
    svc = cli._service(system, KEYS)
    svc.sleeves[0].startup()
    svc.close()
    assert "splits" not in runner.invoke(app, ["paper", "flatten", "bh"]).output  # nothing held
    broker.quantities["SPY"], broker.prices["SPY"] = 5, 200.0
    result = runner.invoke(app, ["paper", "flatten", "bh"])
    assert result.exit_code == 0, result.output
    assert "bh: 1 closing orders sent" in result.output
    assert "bh: splits could not be checked, compare the shares on Alpaca's website" in result.output


def test_flatten_fails_if_a_position_stays_without_an_exit(env) -> None:  # type: ignore[no-untyped-def]
    system, _, broker, _ = env
    svc = cli._service(system, KEYS)
    svc.sleeves[0].startup()
    svc.close()
    broker.quantities["SPY"], broker.prices["SPY"] = 5, 200.0
    broker.untradable.add("SPY")
    result = runner.invoke(app, ["paper", "flatten", "bh"])
    assert result.exit_code == 1
    assert "bh: 0 closing orders sent" in result.output
    assert "SPY: 5 shares" in result.output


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


def test_a_missed_decision_can_be_made_by_hand_once(env) -> None:  # type: ignore[no-untyped-def]
    system, clock, broker, _ = env
    day = date(2016, 6, 29)

    def run(hour: int, minute: int, on: date = day):  # type: ignore[no-untyped-def]
        clock.now = broker.now = utc(on, hour, minute)
        return runner.invoke(app, ["paper", "decide"])

    def orders() -> list[tuple[str, str, date]]:
        svc = cli._service(system, KEYS)
        try:
            return [(o.symbol, str(o.state), o.session) for o in svc.sleeves[0].oms.orders()]
        finally:
            svc.close()

    for result in (run(16, 25), run(20, 0), run(18, 0, date(2016, 7, 4))):  # too early, too late, a holiday
        assert result.exit_code == 1
        assert "from 16:30 to 20:00" in result.output
    assert orders() == []
    result = run(16, 30)
    assert result.exit_code == 0, result.output
    assert "bh: decided" in result.output
    stored = orders()
    assert stored
    assert {(state, session) for _, state, session in stored} == {("new", day)}  # sent at the next open
    assert "nothing to do" in run(17, 0).output
    assert orders() == stored


def test_a_late_decision_that_fails_is_reported(env, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    _, clock, broker, _ = env
    clock.now = utc(date(2016, 6, 29), 18, 0)  # the broker's clock is hours off: the sleeve halts itself
    result = runner.invoke(app, ["paper", "decide"])
    assert result.exit_code == 1
    assert "bh: NO decision" in result.output
    assert runner.invoke(app, ["paper", "resume", "bh"]).exit_code == 0
    broker.now = clock.now
    monkeypatch.setattr("walkforward.live.runner.SleeveRunner.decide", lambda self, session: 1 / 0)
    result = runner.invoke(app, ["paper", "decide"])
    assert result.exit_code == 1
    assert "bh: NO decision" in result.output


@pytest.mark.parametrize("idle", [True, False])
def test_run_service_until_interrupted(env, monkeypatch, idle: bool) -> None:  # type: ignore[no-untyped-def]
    *_, made = env
    closed: list[bool] = []
    monkeypatch.setattr(PaperService, "close", lambda self: closed.append(True))

    class FakeScheduler:
        def __init__(self) -> None:
            self.idle = idle

        def start(self) -> None:
            raise KeyboardInterrupt

    monkeypatch.setattr(cli, "build_scheduler", lambda svc: FakeScheduler())
    result = runner.invoke(app, ["paper"])
    assert result.exit_code == 0, result.output
    assert closed == ([True] if idle else [])  # a job still writing keeps its order database
    for s in made[0].sleeves:
        s.close()
    assert "paper service running: 1 sleeves" in result.output
    assert "stopped" in result.output


@pytest.fixture
def broken_table(env, monkeypatch):  # type: ignore[no-untyped-def]
    """The config as it loads with a typo in an approved cost table."""
    system, *_ = env

    def strict() -> None:
        raise CostTableError("calibrated.yaml: half_spread_by_symbol.SPY: wrong")

    monkeypatch.setattr(cli, "_system", strict)
    monkeypatch.setattr("walkforward.config.load_system_config", lambda *, cost_table: system)
    return system


def test_emergency_commands_work_with_a_broken_cost_table(env, broken_table) -> None:  # type: ignore[no-untyped-def]
    _, _, broker, _ = env
    svc = cli._service(broken_table, KEYS)
    svc.sleeves[0].startup()
    svc.close()
    broker.quantities["SPY"], broker.prices["SPY"] = 5, 200.0
    for command in (
        ["halt"], ["status"], ["flatten", "bh"], ["resume", "--all"], ["resume", "bh"], ["check"]
    ):  # fmt: skip
        result = runner.invoke(app, ["paper", *command])
        assert result.exit_code == 0, result.output
        assert "half_spread_by_symbol.SPY: wrong" in result.output, command
        if command[0] == "flatten":
            assert "bh: 1 closing orders sent" in result.output
    assert "wrong" in runner.invoke(app, ["paper", "health"]).output
    assert runner.invoke(app, ["alerts", "test"]).exit_code == 0
    for name in ("decide", "eod"):  # these count with the costs
        result = runner.invoke(app, ["paper", name])
        assert result.exit_code == 1
        assert "error: calibrated.yaml" in result.output


def test_flatten_sends_no_unanswered_entry_again_with_a_broken_cost_table(env, broken_table) -> None:  # type: ignore[no-untyped-def]
    _, clock, broker, _ = env
    svc = cli._service(broken_table, KEYS)
    svc.sleeves[0].startup()
    broker.fail_next = [Failure.TIMEOUT_BEFORE]
    svc.sleeves[0].oms.submit(
        OrderIntent(
            clock.now.date(), clock.now, "SPY", Side.BUY, 5, LiveOrderKind.LIMIT, LiveTif.DAY, 200.0, 201.0
        )
    )
    svc.close()
    calls = broker.submit_calls
    runner.invoke(app, ["paper", "flatten", "bh"])
    assert broker.submit_calls == calls
    log = broken_table.paper.logs_dir / "alerts.log"
    assert "cost table broken" not in log.read_text(
        encoding="utf-8"
    )  # the runner's alert, not this command's


def test_the_runner_closes_but_opens_nothing_on_a_broken_cost_table(env, broken_table, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    _, _, broker, made = env

    class FakeScheduler:
        idle = False

        def start(self) -> None:
            [sleeve] = made[0].sleeves
            broker.quantities["SPY"], broker.prices["SPY"] = 5, 200.0
            assert "broken" in (sleeve.risk.no_entries or "")
            assert sleeve.flatten("test") == 1
            raise KeyboardInterrupt

    monkeypatch.setattr(cli, "build_scheduler", lambda svc: FakeScheduler())
    result = runner.invoke(app, ["paper"])
    assert result.exit_code == 0, result.output
    made[0].close()
    text = (broken_table.paper.logs_dir / "alerts.log").read_text(encoding="utf-8")
    assert text.count("cost table broken: no new positions") == 1
    assert text.index("cost table broken") < text.index("paper runner started")
    assert "CRITICAL" in text.upper()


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
    assert "collector running (no live recording; evening minute bars and market snapshot)" in result.output
    assert stopped == [True]
    system = env[0]
    live = system.live_data.model_copy(update={"record_bars": True, "record_quotes": True})
    monkeypatch.setattr(cli, "_system", lambda: system.model_copy(update={"live_data": live}))
    result = runner.invoke(app, ["collect"])
    assert "collector running (recording bars and quotes, websocket cap 30)" in result.output


def test_collector_beats_without_recording(env, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    """Nothing to record: the heartbeat is still written every minute, in and out of the session."""
    from datetime import timedelta

    from tests.data.mock_api import config_for
    from walkforward.data import service as data_service
    from walkforward.monitoring.heartbeat import is_healthy

    system, *_ = env
    monkeypatch.setattr(data_service, "open_data", lambda *_a, **_kw: make_context(tmp_path, MockApi()))
    svc = cli._collector_service(config_for(tmp_path), KEYS)
    beat = system.paper.logs_dir / "heartbeat" / "collector.json"
    for in_session in (True, False):
        beat.unlink(missing_ok=True)
        monkeypatch.setattr(svc, "in_session", lambda inside=in_session: inside)
        cli.build_collector_scheduler(svc, system).get_job("minute").func()
        assert is_healthy(beat, cli._now() + timedelta(seconds=60), 180)
    assert svc.thread is None
    svc.collector.ctx.close()


@pytest.fixture
def no_tables(env, tmp_path: Path, monkeypatch):  # type: ignore[no-untyped-def]
    """The real services' data context, where the public table is broken and the second one is missing."""
    from tests.data.conftest import empty_close_fixes
    from tests.data.mock_api import config_for
    from walkforward.data.added_actions import ADDED_ACTIONS

    system, *_ = env
    reserve_table = system.data.root / system.reserve.table
    reserve_table.parent.mkdir(parents=True)
    reserve_table.write_bytes(b"")
    empty_close_fixes(tmp_path)
    (tmp_path / ADDED_ACTIONS).write_text("actions: [{", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    return system.model_copy(update={"data": config_for(system.data.root).data})


def test_exits_work_with_broken_added_actions(env, no_tables, monkeypatch, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    from walkforward.data import service as data_service

    _, clock, broker, _ = env
    real = data_service.open_data

    def offline(system, secrets, **kw):  # type: ignore[no-untyped-def]
        return real(system, None, offline=True, now=clock, **kw)

    monkeypatch.setattr(data_service, "open_data", offline)
    with pytest.raises(ValueError, match=r"added_actions\.yaml"):
        offline(no_tables, KEYS)  # type: ignore[no-untyped-call]
    alerter = Alerter(FileSink(tmp_path / "logs" / "alerts.log"), now=clock)
    monkeypatch.setattr(cli, "_alerter", lambda *_a: alerter)
    monkeypatch.setattr(
        cli, "PaperService", lambda *a: PaperService(*a, now=clock, broker_factory=lambda k, s: broker,
                                                    environ={}, root=tmp_path)
    )  # fmt: skip
    svc = REAL_SERVICE(no_tables, KEYS)
    svc.startup()
    broker.quantities["SPY"], broker.prices["SPY"] = 5, 200.0
    assert svc.sleeves[0].flatten("test") == 1
    svc.close()
    text = (tmp_path / "logs" / "alerts.log").read_text(encoding="utf-8")
    assert text.count("added corporate actions incomplete") == 1


def test_the_collector_warns_and_starts_with_broken_added_actions(env, no_tables) -> None:  # type: ignore[no-untyped-def]
    svc = cli._collector_service(no_tables, KEYS)
    assert svc.collector.ctx.actions.read().empty
    svc.collector.ctx.close()
    text = (no_tables.paper.logs_dir / "alerts.log").read_text(encoding="utf-8")
    assert text.count("added corporate actions incomplete") == 1


def test_the_services_start_and_exits_work_without_the_prices(env, monkeypatch, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    """A service that ended here would be restarted again and again, and nobody could close a position."""
    from datetime import date

    from tests.data.mock_api import config_for
    from walkforward.data import service as data_service
    from walkforward.data.bars import Feed, Timeframe

    system, clock, broker, _ = env
    root = system.data.root
    system = system.model_copy(update={"data": config_for(root).data})
    ctx = make_context(root, MockApi())
    span = (date(2016, 1, 4), date(2016, 1, 29))
    data_service.fetch(ctx, ["SPY"], *span, Timeframe.DAY1, Feed.SIP)
    ctx.close()
    (root / "bars").rename(root / "away")
    monkeypatch.setattr("time.sleep", lambda _: None)
    alerter = Alerter(FileSink(tmp_path / "logs" / "lost.log"), now=clock)
    monkeypatch.setattr(cli, "_alerter", lambda *_a: alerter)
    monkeypatch.setattr(
        cli, "PaperService", lambda *a: PaperService(*a, now=clock, broker_factory=lambda k, s: broker,
                                                    environ={}, root=tmp_path)
    )  # fmt: skip
    svc = REAL_SERVICE(system, KEYS)
    broker.quantities["SPY"], broker.prices["SPY"] = 5, 200.0
    assert svc.sleeves[0].flatten("test") == 1
    svc.close()
    collector = cli._collector_service(system, KEYS)
    collector.collector.ctx.close()
    text = (tmp_path / "logs" / "lost.log").read_text(encoding="utf-8")
    assert text.count("stored prices are missing") == 1  # the collector's; the runner's comes at its start


def test_collector_scheduler_jobs_never_raise(env, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    system, *_ = env
    alerts: list[str] = []

    class Boom:
        thread = None
        collector = SimpleNamespace(ctx=SimpleNamespace(on_progress=lambda _report: None))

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


def test_the_collectors_evening_job_beats_only_on_progress(env, tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from tests.data.mock_api import config_for
    from walkforward.data import service as data_service
    from walkforward.monitoring import heartbeat

    system, clock, *_ = env
    ticks = SimpleNamespace(now=0.0)
    monkeypatch.setattr(cli, "JobBeat", partial(heartbeat.JobBeat, clock=lambda: ticks.now))
    monkeypatch.setattr(data_service, "open_data", lambda *_a, **_kw: make_context(tmp_path, MockApi()))
    svc = cli._collector_service(config_for(tmp_path), KEYS)
    beat = system.paper.logs_dir / "heartbeat" / "collector.json"
    ages: list[float | None] = []

    def wait(seconds: float) -> None:
        ticks.now += seconds
        clock.now += timedelta(seconds=seconds)

    def end_of_day() -> None:
        for _ in range(20):  # 20 minutes, one file after the other
            wait(60)
            svc.collector.ctx.cache.progress()
            ages.append(heartbeat.heartbeat_age_seconds(beat, clock.now))
        wait(400)  # then it hangs
        ages.append(heartbeat.heartbeat_age_seconds(beat, clock.now))

    monkeypatch.setattr(svc, "end_of_day", end_of_day)
    cli.build_collector_scheduler(svc, system).get_job("eod").func()
    assert ages == [0.0] * 20 + [400.0]  # unhealthy again, as Docker allows 180 s
    svc.collector.ctx.close()


def test_collector_service_factory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from tests.data.mock_api import config_for
    from walkforward.data import service as data_service

    monkeypatch.setattr(data_service, "open_data", lambda *_a, **_kw: make_context(tmp_path, MockApi()))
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


def test_order_databases_are_opened_only_in_a_container(env, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    system, *_, made = env
    runner.invoke(app, ["paper", "halt", "--sleeve", "bh"])
    stop = system.paper.state_dir / "bh" / "STOP"
    monkeypatch.delenv("WF_IN_CONTAINER")
    for args, instead in (
        ([], "docker compose --profile services up -d runner"),
        (["check"], "docker compose run --rm cli paper check"),
        (["status"], "docker compose run --rm cli paper status"),
        (["resume", "bh"], "docker compose run --rm cli paper resume bh"),
        (["resume", "--all"], "docker compose run --rm cli paper resume --all"),
        (["flatten", "bh"], "docker compose run --rm cli paper flatten bh"),
        (["decide"], "docker compose run --rm cli paper decide"),
        (["eod"], "docker compose run --rm cli paper eod"),
        (["eod", "--date", "2016-06-29"], "docker compose run --rm cli paper eod --date 2016-06-29"),
    ):
        result = runner.invoke(app, ["paper", *args])
        assert result.exit_code == 1, args
        assert result.output.rstrip().endswith(instead)
    assert made == []
    assert stop.exists()  # a refused resume changes nothing
    assert not (system.paper.state_dir / "bh" / "oms.sqlite").exists()
    assert runner.invoke(app, ["paper", "halt"]).exit_code == 0  # the kill switch works everywhere
    assert "missing" in runner.invoke(app, ["paper", "health"]).output


def test_collector_grace_periods_and_missed_jobs(env) -> None:  # type: ignore[no-untyped-def]
    from tests.live.conftest import CAL

    system, *_ = env
    ctx = SimpleNamespace(on_progress=lambda _report: None)
    collector = SimpleNamespace(calendar=CAL, ctx=ctx)
    svc = SimpleNamespace(in_session=lambda: False, collector=collector, alert=None)
    sched = cli.build_collector_scheduler(svc, system)  # type: ignore[arg-type]
    assert sched.get_job("eod").misfire_grace_time == 12_000  # 16:40 to 20:00; APScheduler's default is 1 s
    assert sched.get_job("minute").misfire_grace_time == 60
    assert sched.matters("eod", utc(date(2016, 6, 29), 16, 40))
    assert not sched.matters("eod", utc(date(2016, 7, 4), 16, 40))  # a holiday
    assert not sched.matters("minute", utc(date(2016, 6, 29), 16, 40))


@pytest.fixture
def wrong_count(env):  # type: ignore[no-untyped-def]
    """bh holds 10 SPY bought on 06-28; Alpaca shows 5 after a reverse split on 06-29. The sleeve is halted."""
    system, clock, broker, _ = env
    svc = cli._service(system, KEYS)
    [sleeve] = svc.sleeves
    sleeve.startup()
    now, clock.now = clock.now, utc(date(2016, 6, 28), 10, 0)
    order = sleeve.oms.submit(
        OrderIntent(
            clock.now.date(), clock.now, "SPY", Side.BUY, 10, LiveOrderKind.LIMIT, LiveTif.DAY, 200.0, 201.0
        )
    )
    broker.fill(order.client_order_id, 10, 200.0)
    sleeve.oms.sync()
    clock.now = now
    broker.quantities["SPY"] = 5
    sleeve.reconcile(now)
    assert sleeve.halted()
    return sleeve, broker


def listed(monkeypatch, *ratios: float) -> None:  # type: ignore[no-untyped-def]
    rows = [
        {
            "symbol": "SPY",
            "ex_date": date(2016, 6, 29),
            "kind": "split",
            "ratio": r,
            "detail": "reverse_splits",
        }
        for r in ratios
    ]
    frame = pd.DataFrame(rows, columns=["symbol", "ex_date", "kind", "ratio", "detail"])
    monkeypatch.setattr(CacheData, "share_changes", lambda *a: frame)


SPLIT = ["paper", "correct", "split", "bh", "SPY", "1:2", "--ex-date", "2016-06-29", "--reason", "listed"]


def test_correct_split_shows_first_and_writes_only_with_the_flag(wrong_count, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    sleeve, _ = wrong_count
    listed(monkeypatch, 0.5)
    shown = runner.invoke(app, SPLIT)
    assert shown.exit_code == 0, shown.output
    assert "SPY: our book 10 -> 5 shares, Alpaca 5" in shown.output
    assert "Nothing written" in shown.output
    assert sleeve.oms.corrections() == []
    done = runner.invoke(app, [*SPLIT, "--write"])
    assert done.exit_code == 0, done.output
    assert "correction 1 is written" in done.output
    assert "paper resume bh" in done.output
    assert sleeve.oms.expected_positions() == {"SPY": 5}
    assert sleeve.halted()
    assert "1  " in runner.invoke(app, ["paper", "correct", "list", "bh"]).output
    undo = ["paper", "correct", "undo", "bh", "1", "--reason", "typo"]
    assert "10 shares" in runner.invoke(app, undo).output
    assert sleeve.oms.expected_positions() == {"SPY": 5}
    assert runner.invoke(app, [*undo, "--write"]).exit_code == 0
    assert sleeve.oms.expected_positions() == {"SPY": 10}
    assert "undone" in runner.invoke(app, ["paper", "correct", "list", "bh"]).output


def test_correct_notices_an_order_just_cancelled_on_the_website(wrong_count, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    sleeve, broker = wrong_count
    listed(monkeypatch, 0.5)
    at = utc(date(2016, 6, 29), 9, 50)
    stop = sleeve.oms.submit(
        OrderIntent(
            at.date(), at, "SPY", Side.SELL, 10, LiveOrderKind.STOP, LiveTif.DAY, 200.0, stop_price=180.0
        )
    )
    assert "has an open order" in runner.invoke(app, SPLIT).output
    broker.cancel(stop.client_order_id)
    assert runner.invoke(app, SPLIT).exit_code == 0


def test_correct_split_refuses_what_alpaca_does_not_list(wrong_count, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    sleeve, _ = wrong_count
    listed(monkeypatch, 0.1)
    result = runner.invoke(app, [*SPLIT, "--write"])
    assert result.exit_code == 1
    assert "Alpaca lists" in result.output

    def silent(*_: object) -> None:
        raise TimeoutError("no answer")

    monkeypatch.setattr(CacheData, "share_changes", silent)
    result = runner.invoke(app, [*SPLIT, "--write"])
    assert result.exit_code == 1
    assert "no answer" in result.output
    for wrong in ("2", "a:b", "1:2:3"):
        assert runner.invoke(app, [wrong if a == "1:2" else a for a in SPLIT]).exit_code == 1
    assert sleeve.oms.corrections() == []


def test_correct_trade_and_symbol(wrong_count) -> None:  # type: ignore[no-untyped-def]
    sleeve, broker = wrong_count
    trade = ["paper", "correct", "trade", "bh", "sell", "5", "SPY", "--price", "201.5", "--reason", "website"]
    result = runner.invoke(app, [*trade, "--at", "2016-06-28 15:45", "--write"])
    assert result.exit_code == 0, result.output
    fill = sleeve.oms.fills()[-1]
    assert (fill.quantity, fill.price, fill.at) == (5, 201.5, utc(date(2016, 6, 28), 15, 45))
    broker.quantities = {"NEW": 5}
    symbol = ["paper", "correct", "symbol", "bh", "SPY", "NEW", "--date", "2016-06-29", "--reason", "renamed"]
    result = runner.invoke(app, [*symbol, "--write"])
    assert result.exit_code == 0, result.output
    assert sleeve.oms.expected_positions() == {"NEW": 5}
    assert runner.invoke(app, ["paper", "correct", "list", "nope"]).exit_code == 1


def test_correct_runs_only_in_a_container(wrong_count, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("WF_IN_CONTAINER", "")
    result = runner.invoke(app, SPLIT)
    assert result.exit_code == 1
    assert "docker compose run --rm cli paper correct split" in result.output


def test_correct_split_then_a_sale(wrong_count, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Alpaca shows 3: 10 became 5 by a split of 1:2, and 2 were sold on its website."""
    sleeve, broker = wrong_count
    broker.quantities["SPY"] = 3
    listed(monkeypatch, 0.1)
    more = [*SPLIT, "--more-to-come", "--write"]
    assert "Alpaca lists" in runner.invoke(app, more).output  # day and ratio are checked all the same
    listed(monkeypatch, 0.5)
    assert runner.invoke(app, [*SPLIT, "--write"]).exit_code == 1
    result = runner.invoke(app, more)
    assert result.exit_code == 0, result.output
    assert "not finished" in result.output
    assert "paper resume" not in result.output
    assert sleeve.halted()
    trade = ["paper", "correct", "trade", "bh", "sell", "2", "SPY", "--price", "400", "--reason", "website"]
    result = runner.invoke(app, [*trade, "--at", "2016-06-29 09:45", "--write"])
    assert result.exit_code == 0, result.output
    assert "paper resume bh" in result.output
    assert sleeve.oms.expected_positions() == {"SPY": 3}


def test_correct_symbol_then_a_sale_and_a_split_rounded_up(wrong_count, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    sleeve, broker = wrong_count
    symbol = ["paper", "correct", "symbol", "bh", "SPY", "NEW", "--date", "2016-06-29", "--reason", "x"]
    broker.quantities = {"NEW": 4}
    assert runner.invoke(app, [*symbol, "--write"]).exit_code == 1
    assert runner.invoke(app, [*symbol, "--more-to-come", "--write"]).exit_code == 0
    assert sleeve.oms.expected_positions() == {"NEW": 10}
    undo = ["paper", "correct", "undo", "bh", "1", "--reason", "x", "--write"]
    assert runner.invoke(app, undo).exit_code == 0
    broker.quantities = {"SPY": 4}
    listed(monkeypatch, 1 / 3)
    third = ["1:3" if a == "1:2" else a for a in SPLIT]
    assert "--rounded-up" in runner.invoke(app, third).output
    result = runner.invoke(app, [*third, "--rounded-up", "--write"])
    assert result.exit_code == 0, result.output


def test_correct_says_when_the_order_book_is_busy(wrong_count, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    listed(monkeypatch, 0.5)

    def busy(*_: object) -> None:
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(correct, "refresh", busy)
    result = runner.invoke(app, SPLIT)
    assert result.exit_code == 1
    assert "nothing written, try again" in result.output


def test_correct_never_sends_an_unanswered_exit_again(wrong_count, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    sleeve, broker = wrong_count
    listed(monkeypatch, 0.5)
    broker.fail_next = [Failure.TIMEOUT_BEFORE]
    sleeve.flatten("by hand")
    calls = broker.submit_calls
    for flags in ([], ["--write"]):
        assert "has an open order" in runner.invoke(app, [*SPLIT, *flags]).output
    assert broker.submit_calls == calls


def test_correct_needs_a_word_if_the_old_number_is_shown(wrong_count, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    sleeve, broker = wrong_count
    broker.quantities["SPY"] = 10
    listed(monkeypatch, 0.5)
    more = [*SPLIT, "--more-to-come", "--write"]
    result = runner.invoke(app, more)
    assert result.exit_code == 1
    assert "--sold-meanwhile" in result.output
    assert sleeve.oms.corrections() == []
    assert runner.invoke(app, [*more, "--sold-meanwhile"]).exit_code == 0
    assert len(sleeve.oms.corrections()) == 1


def test_correct_says_so_too_if_the_order_book_is_busy_at_the_start(wrong_count, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Opening a book of an older version adds the table, which needs the lock."""

    def busy(*_: object) -> None:
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(cli, "_service", busy)
    result = runner.invoke(app, SPLIT)
    assert result.exit_code == 1
    assert "nothing written, try again" in result.output


def test_correct_equity_shows_first_and_writes_only_with_the_flag(env) -> None:  # type: ignore[no-untyped-def]
    system, *_ = env
    folder = system.paper.state_dir / "bh"
    folder.mkdir(parents=True, exist_ok=True)
    command = ["paper", "correct", "equity", "bh", "SPY", "--ex-date", "2016-06-29", "--reason", "seen"]
    result = runner.invoke(app, command)
    assert result.exit_code == 1
    assert "no split of SPY on 2016-06-29 is waiting" in result.output
    write_split(folder, MissedSplit("SPY", "2016-06-29", 4.0, 10.0, 1515.0, 1515.0), datetime.now(UTC))
    assert "a false loss of $1,515.00\n" in runner.invoke(app, command).output
    rows = [{"session": f"2016-06-{d}", "equity": e} for d, e in ((28, 100_000), (29, 98_000))]
    (folder / "equity.jsonl").write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
    shown = runner.invoke(app, command)
    assert "a false loss of $1,515.00, 1.5% of the account before" in shown.output
    assert runner.invoke(app, [*command, "--amount", "1000000000", "--write"]).exit_code == 1
    assert "Nothing written" in shown.output
    assert not read_splits(folder)[("SPY", "2016-06-29")].confirmed
    done = runner.invoke(app, [*command, "--amount", "1500", "--write"])
    assert done.exit_code == 0, done.output
    split = read_splits(folder)[("SPY", "2016-06-29")]
    assert (split.confirmed, split.amount, split.reason) == (True, 1500.0, "seen")
