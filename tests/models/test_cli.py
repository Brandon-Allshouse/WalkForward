"""`wf features build|labels|list|ablate`, `wf train`, `wf market` with factories replaced (no network)."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from functools import partial
from pathlib import Path
from types import SimpleNamespace

import pytest
from apscheduler.executors.base import run_job
from typer.testing import CliRunner

from tests.data.conftest import empty_close_fixes
from tests.features.test_market import ctx as market_ctx
from tests.models.test_train import REPO, TODAY, fake_ctx, store_panel, write_set
from walkforward.backup.crypt import BackupError
from walkforward.cli import app
from walkforward.config import CostTableError, load_system_config
from walkforward.data import service
from walkforward.data.lost_files import LostFilesError
from walkforward.features import base as _base  # noqa: F401  (registry import order)
from walkforward.live.jobs import ServiceScheduler
from walkforward.models import cli
from walkforward.models.train import Trainer
from walkforward.monitoring.alerts import Alerter, FileSink
from walkforward.monitoring.heartbeat import JobBeat, heartbeat_age_seconds
from walkforward.secrets import Secrets

runner = CliRunner()
REAL_CONTEXT = cli._context


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    system = load_system_config(REPO / "configs" / "system.yaml")
    data = system.data.model_copy(update={"root": tmp_path / "data"})
    research = system.research.model_copy(update={"registry": tmp_path / "registry.db"})
    system = system.model_copy(update={"data": data, "research": research})
    context = fake_ctx()
    context.close = lambda: None
    monkeypatch.setattr(cli, "_system", lambda: system)
    monkeypatch.setattr(cli, "_context", lambda s, **_kw: context)
    monkeypatch.setattr(cli, "_today", lambda: TODAY)
    monkeypatch.setattr(cli, "_alerter", lambda s: Alerter(FileSink(tmp_path / "alerts.log")))
    monkeypatch.chdir(tmp_path)
    empty_close_fixes(tmp_path)
    return system, context, tmp_path


def model_config(tmp_path: Path, set_path: Path) -> Path:
    path = tmp_path / "m.yaml"
    path.write_text(
        f"name: m\nfeature_set: {set_path.as_posix()}\nlabel: 60m\nmodel: ridge\nparams: {{alpha: 1.0}}\n"
        "walk_forward: {train_months: 6, test_months: 6}\n"
    )
    return path


def test_train_and_ablate(env) -> None:  # type: ignore[no-untyped-def]
    *_, tmp_path = env
    set_path = write_set(tmp_path)
    store_panel(tmp_path, set_path)
    cfg = model_config(tmp_path, set_path)
    result = runner.invoke(app, ["train", "--config", str(cfg)])
    assert result.exit_code == 0, result.output
    assert "Sharpe" in result.output
    assert runner.invoke(app, ["train", "--config", str(cfg), "--model", "lgbm"]).exit_code == 1
    trained: list[str] = []
    real_train = Trainer.train

    def counting(self, config):  # type: ignore[no-untyped-def]
        trained.append(config.name)
        return real_train(self, config)

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(Trainer, "train", counting)
        result = runner.invoke(
            app, ["features", "ablate", "--family", "volatility", "--family", "B", "--config", str(cfg)]
        )
    assert result.exit_code == 0, result.output
    assert "family E (volatility)" in result.output
    assert "family B (trend)" in result.output
    assert trained == ["m", "m-noe", "m-nob"]  # the base model is trained once
    journal_text = (tmp_path / "docs" / "journal.md").read_text(encoding="utf-8")
    assert "family E" in journal_text
    assert "family B" in journal_text
    assert runner.invoke(app, ["features", "ablate", "--family", "Q", "--config", str(cfg)]).exit_code == 1


def test_list_and_build(env, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    _, _, tmp_path = env
    result = runner.invoke(
        app, ["features", "list", "--set", str(REPO / "configs" / "features" / "intraday_v1.yaml")]
    )
    assert result.exit_code == 0, result.output
    assert "ret_15m" in result.output
    built: list[date] = []

    class FakeBuilder:
        def __init__(self, ctx, system, fset, store, *, end, log):  # type: ignore[no-untyped-def]
            built.append(end)

        def build(self, rebuild: bool = False) -> SimpleNamespace:
            return SimpleNamespace(line=lambda: f"built rebuild={rebuild}")

    monkeypatch.setattr(cli, "DatasetBuilder", FakeBuilder)
    (tmp_path / "configs" / "features").mkdir(parents=True)
    (tmp_path / "configs" / "features" / "intraday_v1.yaml").write_text(
        (REPO / "configs" / "features" / "intraday_v1.yaml").read_text()
    )
    result = runner.invoke(app, ["features", "build", "--set", "intraday_v1", "--rebuild"])
    assert result.exit_code == 0, result.output
    assert "built rebuild=True" in result.output
    assert built == [date(2023, 1, 1)]  # the research cutoff, never the holdout
    assert runner.invoke(app, ["features", "build", "--set", "nope"]).exit_code == 1


def test_add_labels(env, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    calls: list[tuple[date, str, dict[str, int | None]]] = []
    traded_calls: list[list[str]] = []

    class FakeBuilder:
        def __init__(self, ctx, system, fset, store, *, end, log):  # type: ignore[no-untyped-def]
            self.end = end

        def build_labels(self, name: str, horizons: dict[str, int | None], traded: list[str]) -> Path:
            calls.append((self.end, name, horizons))
            traded_calls.append(traded)
            return Path("labels") / f"{name}.parquet"

    class FakeStore:
        def __init__(self, root: Path) -> None:
            pass

        def manifest(self, fset: object) -> dict[str, object]:
            return {"end": "2022-12-30"}

    monkeypatch.setattr(cli, "DatasetBuilder", FakeBuilder)
    monkeypatch.setattr(cli, "FeatureStore", FakeStore)
    set_path = str(REPO / "configs" / "features" / "intraday_v1.yaml")
    result = runner.invoke(app, ["features", "labels", "--set", set_path, "--horizon", "30m"])
    assert result.exit_code == 0, result.output
    assert "labels 30m" in result.output
    assert calls == [(date(2022, 12, 30), "30m", {"30m": 30})]  # the store's own end: the same rows
    args = ["features", "labels", "--set", set_path, "--horizon", "30m", "--horizon", "15m_traded"]
    assert runner.invoke(app, args).exit_code == 0
    assert calls[-1] == (date(2022, 12, 30), "30m-15m_traded", {"30m": 30})
    assert traded_calls == [[], ["15m_traded"]]
    bad = runner.invoke(app, ["features", "labels", "--set", set_path, "--horizon", "45m"])
    assert bad.exit_code == 1
    assert "unknown intraday horizons" in bad.output


def test_market(env, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    _, _, tmp_path = env
    mc = market_ctx(tmp_path / "m")
    mc.close = lambda: None
    monkeypatch.setattr(cli, "_context", lambda s, **_kw: mc)
    result = runner.invoke(app, ["market", "--date", "2027-06-30"])
    assert result.exit_code == 0, result.output
    assert "Market state as of 2027-06-30" in result.output
    result = runner.invoke(app, ["market"])
    assert "Market state as of 2023-06-30" in result.output


def test_default_factories(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(REPO)
    system = cli._system()
    assert system.paper.sleeves
    assert cli._today() == datetime.now(UTC).date()  # UTC, like the research cutoff (not the local date)
    assert cli._set_path("intraday_v1") == Path("configs/features/intraday_v1.yaml")
    assert cli._set_path("x/y.yaml") == Path("x/y.yaml")
    c = cli._context(system)
    c.close()


def test_retrain_command(env, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    system, *_ = env
    seen: list[list[Path]] = []

    def once(system: object, configs: list[Path], today: date, progress: object = None) -> list[str]:
        seen.append(configs)
        return ["m: new version v2"]

    monkeypatch.setattr(cli, "retrain_once", once)
    result = runner.invoke(app, ["retrain", "--config", "a.yaml"])
    assert result.exit_code == 0, result.output
    assert "m: new version v2" in result.output
    assert seen == [[Path("a.yaml")]]
    empty = system.model_copy(update={"retrain": system.retrain.model_copy(update={"configs": []})})
    monkeypatch.setattr(cli, "_system", lambda: empty)
    assert runner.invoke(app, ["retrain"]).exit_code == 1

    started: list[str] = []

    class Sched:
        def __init__(self, *jobs) -> None:  # type: ignore[no-untyped-def]
            self.jobs = jobs

        def start(self) -> None:
            for job in self.jobs:
                job()
            started.append("ran")
            raise KeyboardInterrupt

    monkeypatch.setattr(
        cli, "build_retrain_scheduler", lambda system, j, s, r, rc, alert, m, beat: Sched(j, s, r, m)
    )
    monkeypatch.setattr(cli, "refresh_data", lambda rc, resolve, today, progress: [f"refreshed {today}"])
    monkeypatch.setattr(
        cli, "snapshot_now", lambda system, today, progress: SimpleNamespace(line=lambda: "snapshot ok")
    )
    merged = SimpleNamespace(line=lambda: "merge ok", problems=[])
    monkeypatch.setattr(cli, "merge_now", lambda system, today: merged)
    result = runner.invoke(app, ["retrain", "--scheduled", "--config", "b.yaml"])
    assert result.exit_code == 0, result.output
    assert "merge ok" in result.output
    assert "retrainer running: 1 config(s), first sat of each month" in result.output
    assert "research snapshot nightly at 02:00" in result.output
    assert "snapshot ok" in result.output
    assert "data refresh mon-fri 21:30" in result.output
    assert f"refreshed {cli._local_today(system)}" in result.output
    assert started == ["ran"]
    assert "stopped" in result.output
    assert "; backups off" in result.output


def test_the_retrainer_without_models_keeps_its_other_jobs(env, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """An empty `retrain.configs` must not stop the service: it also refreshes, merges and backs up."""
    system, *_ = env
    empty = system.model_copy(update={"retrain": system.retrain.model_copy(update={"configs": []})})
    monkeypatch.setattr(cli, "_system", lambda: empty)
    monkeypatch.setattr(cli, "retrain_once", lambda *args: pytest.fail("trained"))
    names: list[str] = []

    def start(self: ServiceScheduler) -> None:
        names.extend(j.id for j in self.get_jobs())
        raise KeyboardInterrupt

    monkeypatch.setattr(ServiceScheduler, "start", start)
    result = runner.invoke(app, ["retrain", "--scheduled"])
    assert result.exit_code == 0, result.output
    assert "retrainer running: no model to retrain; research snapshot nightly" in result.output
    assert names == ["snapshot", "data_refresh", "agent_merge", "heartbeat"]


def test_the_retrainer_runs_on_a_broken_cost_table_but_trains_nothing(env, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    system, _, tmp_path = env
    problem = "calibrated.yaml: half_spread_by_symbol.SPY: wrong"

    def strict() -> None:
        raise CostTableError(problem)

    monkeypatch.setattr(cli, "_system", strict)
    monkeypatch.setattr("walkforward.config.load_system_config", lambda *, cost_table: system)
    monkeypatch.setattr(cli, "retrain_once", lambda *args: pytest.fail("trained"))
    monkeypatch.setattr(cli, "load_secrets", Secrets)

    def start(self: ServiceScheduler) -> None:
        with pytest.raises(CostTableError, match="wrong"):
            self.get_job("retrain").func()
        raise KeyboardInterrupt

    monkeypatch.setattr(ServiceScheduler, "start", start)
    result = runner.invoke(app, ["retrain", "--scheduled", "--config", "b.yaml"])
    assert result.exit_code == 0, result.output
    text = (tmp_path / "alerts.log").read_text(encoding="utf-8")
    assert text.count("cost table broken: no retraining") == 1
    assert problem in text
    result = runner.invoke(app, ["retrain", "--config", "b.yaml"])  # by hand: refused
    assert result.exit_code == 1


@pytest.mark.parametrize("broken", [False, True])
def test_the_retrainer_refreshes_data_but_trains_nothing_on_broken_added_actions(  # type: ignore[no-untyped-def]
    env, monkeypatch: pytest.MonkeyPatch, broken: bool
) -> None:
    system, _, tmp_path = env
    reserve_table = system.data.root / system.reserve.table
    reserve_table.parent.mkdir(parents=True)
    if broken:  # the list is there, the second table isn't
        reserve_table.write_bytes(b"")
    monkeypatch.setattr(cli, "_context", REAL_CONTEXT)
    monkeypatch.setattr(cli, "_online", REAL_CONTEXT)
    monkeypatch.setattr(cli, "load_secrets", Secrets)
    monkeypatch.setattr(cli, "retrain", lambda *_a, **_kw: SimpleNamespace(line=lambda: "trained"))
    core = ",".join(system.universe.core)

    def start(self: ServiceScheduler) -> None:
        assert cli._resolve_symbols(core) == list(system.universe.core)
        if broken:
            with pytest.raises(ValueError, match=r"added_actions\.yaml is missing"):
                self.get_job("retrain").func()
        else:
            self.get_job("retrain").func()
        raise KeyboardInterrupt

    monkeypatch.setattr(ServiceScheduler, "start", start)
    result = runner.invoke(app, ["retrain", "--scheduled", "--config", "b.yaml"])
    assert result.exit_code == 0, result.output
    log = tmp_path / "alerts.log"
    text = log.read_text(encoding="utf-8") if log.exists() else ""
    assert text.count("added corporate actions incomplete") == broken


def test_the_backup_job(env, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    """Only with both settings in .env; after the evening's jobs, once on the weekend; problems are alerted."""
    system, _, tmp_path = env
    good = {"backup_dir": "C:/cloud", "backup_password": "maple-Tiger-canoe-7-lantern"}
    ran: list[str] = []

    def start(self: ServiceScheduler) -> None:
        job = self.get_job("backup")
        when = str(job.trigger)
        assert "day_of_week='mon-fri,sun'" in when
        assert "hour='18', minute='15'" in when
        assert job.misfire_grace_time == 3 * 3600
        self._logger = logging.getLogger("apscheduler.test")
        for event in run_job(job, "default", [datetime.now(UTC)], "apscheduler.test"):
            self._dispatch_event(event)
        raise KeyboardInterrupt

    def fake(minutes: float, progress: object) -> str:
        assert minutes == system.backup.time_limit_minutes
        ran.append("backup")
        raise BackupError("left out: x")

    monkeypatch.setattr(ServiceScheduler, "start", start)
    monkeypatch.setattr(cli, "run_limited", fake)
    alerts = tmp_path / "alerts.log"
    for values, title in (
        (good, "retrainer job backup failed"),
        (good | {"backup_password": "weak"}, "backups are set up wrongly"),
    ):
        secrets = Secrets.model_validate(values)
        monkeypatch.setattr(cli, "load_secrets", lambda s=secrets: s)
        result = runner.invoke(app, ["retrain", "--scheduled", "--config", "b.yaml"])
        assert result.exit_code == 0, result.output
        assert "; backup mon-fri and sun 18:15" in result.output
        text = alerts.read_text(encoding="utf-8")
        assert title in text
        assert good["backup_password"] not in text + result.output
    assert ran == ["backup", "backup"]
    monkeypatch.setattr(ServiceScheduler, "start", lambda self: self.get_job("backup").func())
    monkeypatch.setattr(cli, "run_limited", lambda minutes, progress: "backup ok")
    assert "backup ok" in runner.invoke(app, ["retrain", "--scheduled", "--config", "b.yaml"]).output


def test_retrain_schedule_and_once(env, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    system, _, _ = env
    sched = cli.build_retrain_scheduler(system, lambda: None)
    [job] = sched.get_jobs()  # no snapshot job unless given
    assert [j.id for j in cli.build_retrain_scheduler(system, lambda: None, lambda: None).get_jobs()] == [
        "retrain",
        "snapshot",
    ]
    nightly = cli.build_retrain_scheduler(system, lambda: None, lambda: None).get_job("snapshot")
    refresh = cli.build_retrain_scheduler(system, lambda: None, None, lambda: None).get_job("data_refresh")
    when = str(refresh.trigger)  # configs/data_refresh.yaml defaults: weekdays 21:30 ET
    assert "day_of_week='mon-fri'" in when
    assert "hour='21'" in when
    assert "minute='30'" in when
    assert refresh.misfire_grace_time == 3600
    hourly = cli.build_retrain_scheduler(system, lambda: None, merge_job=lambda: None).get_job("agent_merge")
    assert "minute='50'" in str(hourly.trigger)
    start = datetime.now(UTC)
    first = hourly.trigger.get_next_fire_time(None, start)
    assert abs((first - start).total_seconds()) < 60  # at the start, then every hour
    assert hourly.trigger.get_next_fire_time(first, start + timedelta(seconds=61)).minute == 50
    assert "hour='2'" in str(nightly.trigger)
    trigger = str(job.trigger)
    assert "day='1-7'" in trigger
    assert "day_of_week='sat'" in trigger
    assert "hour='6'" in trigger
    closed: list[bool] = []
    fake = SimpleNamespace(close=lambda: closed.append(True))
    monkeypatch.setattr(cli, "_online", lambda s: fake)
    monkeypatch.setattr(cli, "_trainer", lambda s, c, log: "trainer")
    monkeypatch.setattr(
        cli, "retrain", lambda c, s, t, path, today, log: SimpleNamespace(line=lambda: f"done {path}")
    )
    assert cli.retrain_once(system, [Path("x.yaml")], date(2027, 1, 2)) == ["done x.yaml"]
    assert closed == [True]


def test_resolve_symbols_and_local_today(env, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    system, *_ = env
    closed: list[bool] = []
    monkeypatch.setattr(cli, "_context", lambda s, **_kw: SimpleNamespace(close=lambda: closed.append(True)))
    monkeypatch.setattr(service, "resolve_symbols", lambda ctx, spec: [spec.upper()])
    assert cli._resolve_symbols("spy") == ["SPY"]
    assert closed == [True]
    today = cli._local_today(system)
    assert abs((today - datetime.now(UTC).date()).days) <= 1


def test_failed_retrainer_jobs_are_alerted(env, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    *_, tmp_path = env

    def broken(*args: object, **kw: object) -> list[str]:
        raise RuntimeError("no space")

    monkeypatch.setattr(cli, "retrain_once", broken)
    monkeypatch.setattr(cli, "snapshot_now", broken)
    lines = ["news refresh failed: TimeoutError: slow", "earnings ok"]
    monkeypatch.setattr(cli, "refresh_data", lambda rc, resolve, today, progress: lines)
    merged = SimpleNamespace(line=lambda: "merged", problems=["2 rows of trials were deleted"])
    monkeypatch.setattr(cli, "merge_now", lambda system, today: merged)

    def start(self: ServiceScheduler) -> None:
        self._logger = logging.getLogger("apscheduler.test")
        for job in [j for j in self.get_jobs() if j.id != "heartbeat"]:
            for event in run_job(job, "default", [datetime.now(UTC)], "apscheduler.test"):
                self._dispatch_event(event)
        raise KeyboardInterrupt

    monkeypatch.setattr(ServiceScheduler, "start", start)
    result = runner.invoke(app, ["retrain", "--scheduled", "--config", "b.yaml"])
    assert result.exit_code == 0, result.output
    assert "earnings ok" in result.output
    sent = [json.loads(x) for x in (tmp_path / "alerts.log").read_text(encoding="utf-8").splitlines()]
    assert [(a["title"], a["body"]) for a in sent] == [
        ("retrainer job retrain failed", "RuntimeError: no space"),
        ("retrainer job snapshot failed", "RuntimeError: no space"),
        ("retrainer job data_refresh failed", "RuntimeError: news refresh failed: TimeoutError: slow"),
        ("retrainer job agent_merge failed", "RuntimeError: 2 rows of trials were deleted"),
    ]


def test_the_alerter_writes_to_the_services_log(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "load_secrets", Secrets)
    system = load_system_config(REPO / "configs" / "system.yaml")
    alerter = cli._alerter(system)
    assert alerter.remote == []
    assert alerter.file_sink.path == system.paper.logs_dir / "alerts.log"


def test_every_retrainer_job_beats_on_progress(env, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    """The service beats when it starts and every minute; during a job only after its steps, and never
    longer than the job may take."""
    system, *_ = env
    clock = SimpleNamespace(now=0.0)
    start = datetime(2027, 1, 4, 15, 0, tzinfo=UTC)
    monkeypatch.setattr(cli, "_now", lambda: start + timedelta(seconds=clock.now))
    monkeypatch.setattr(cli, "JobBeat", partial(JobBeat, clock=lambda: clock.now))
    secrets = Secrets.model_validate({"backup_dir": "C:/x", "backup_password": "maple-Tiger-canoe-7-lantern"})
    monkeypatch.setattr(cli, "load_secrets", lambda: secrets)
    path = system.paper.logs_dir / "heartbeat" / "retrainer.json"
    ages: list[float | None] = []

    def work(progress: Callable[[], object], seconds: float) -> None:
        clock.now += seconds
        progress()
        ages.append(heartbeat_age_seconds(path, cli._now()))

    def steps(*_: object, progress: Callable[[], object], **__: object) -> object:
        work(progress, 60)
        work(progress, 60)
        clock.now += 1000  # hangs
        ages.append(heartbeat_age_seconds(path, cli._now()))
        work(progress, 24 * 3600)  # goes round in circles for a day
        return SimpleNamespace(line=lambda: "ok")

    monkeypatch.setattr(cli, "snapshot_now", steps)
    monkeypatch.setattr(
        cli, "retrain_once", lambda system, configs, today, progress: (steps(progress=progress), [])[1]
    )
    monkeypatch.setattr(cli, "refresh_data", lambda *a, **k: (steps(*a, **k), [])[1])
    monkeypatch.setattr(cli, "run_limited", lambda minutes, progress: steps(progress=progress) and "ok")

    def run(self: ServiceScheduler) -> None:
        assert heartbeat_age_seconds(path, cli._now()) == 0  # before the first job
        beat = self.get_job("heartbeat")
        assert beat.trigger.interval == timedelta(seconds=60)
        assert not self.matters("heartbeat", start)  # one missed behind a long job is no alert
        assert self.matters("snapshot", start)
        for name in ("retrain", "snapshot", "data_refresh", "backup"):
            ages.clear()
            beat.func()
            self.get_job(name).func()
            assert ages == [0.0, 0.0, 1000.0, 1000.0 + 24 * 3600], name
        raise KeyboardInterrupt

    monkeypatch.setattr(ServiceScheduler, "start", run)
    result = runner.invoke(app, ["retrain", "--scheduled", "--config", "b.yaml"])
    assert result.exit_code == 0, result.output


def test_a_retrain_beats_after_each_training_window(env, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    system, *_ = env
    steps: list[int] = []
    hooked: list[object] = []
    fake = SimpleNamespace(close=lambda: None, on_progress=hooked.append)
    monkeypatch.setattr(cli, "_online", lambda s: fake)
    monkeypatch.setattr(cli, "_trainer", lambda s, c, log: SimpleNamespace(log=log))

    def retrain(
        ctx: object, s: object, t: Trainer, path: Path, today: date, log: Callable[[str], None]
    ) -> object:
        log("panel")  # the store's symbols
        t.log("window")  # the walk-forward windows
        return SimpleNamespace(line=lambda: "done")

    monkeypatch.setattr(cli, "retrain", retrain)

    def progress() -> None:
        steps.append(1)

    assert cli.retrain_once(system, [Path("x.yaml")], date(2027, 1, 2), progress) == ["done"]
    assert hooked == [progress]  # each request and file
    assert len(steps) == 2


def test_lost_prices_are_an_error_message_not_a_traceback(env, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    def lost(s: object, **_kw: object) -> None:
        raise LostFilesError("sip/1Day: gone")

    monkeypatch.setattr(cli, "_context", lost)
    result = runner.invoke(app, ["features", "list", "--set", "intraday_v1"])
    assert result.exit_code == 1
    assert "error: sip/1Day: gone" in result.output
