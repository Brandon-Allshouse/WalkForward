"""`wf agent budget` on a temp registry; `wf agent snapshot` on temp folders."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import ClassVar

import pytest
from apscheduler.events import EVENT_JOB_MISSED, JobExecutionEvent
from typer.testing import CliRunner

from walkforward.agent import cli
from walkforward.agent.runner import AgentResult, AgentSetupError
from walkforward.cli import app
from walkforward.config import load_system_config
from walkforward.data.manifest import Manifest
from walkforward.research.registry import Registry
from walkforward.secrets import Secrets

runner = CliRunner()
REPO = Path(__file__).resolve().parents[2]


def test_budget(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    base = load_system_config(REPO / "configs" / "system.yaml")
    research = base.research.model_copy(update={"registry": tmp_path / "r.db"})
    system = base.model_copy(update={"research": research})
    now = datetime(2027, 3, 15, 12, tzinfo=UTC)
    monkeypatch.setattr(cli, "_system", lambda: system)
    monkeypatch.setattr(cli, "_now", lambda: now)
    result = runner.invoke(app, ["agent", "budget"])
    assert result.exit_code == 0, result.output
    assert "weekly: agent run allowed" in result.output
    assert "no agent runs yet" in result.output
    Registry(tmp_path / "r.db").record_agent_run(
        "weekly", "sonnet", 2.25, 41, 600, "ok", "2 hypotheses", at=now
    )
    result = runner.invoke(app, ["agent", "budget"])
    assert "spent $2.25 of $150.00" in result.output
    assert "2027-03-15 12:00 weekly  sonnet   $ 2.25  41 turns  10.0 min  ok  2 hypotheses" in result.output


def test_snapshot(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    base = load_system_config(REPO / "configs" / "system.yaml")
    data = base.data.model_copy(update={"root": tmp_path / "data"})
    agent = base.agent.model_copy(update={"research_dir": tmp_path / "data" / "research"})
    system = base.model_copy(update={"data": data, "agent": agent})
    monkeypatch.setattr(cli, "_system", lambda: system)
    monkeypatch.setattr(cli, "_now", lambda: datetime(2027, 1, 1, 3, tzinfo=UTC))  # 2026-12-31 in New York
    refused = runner.invoke(app, ["agent", "snapshot"])
    assert isinstance(refused.exception, FileNotFoundError)  # no main data folder: nothing is touched
    Manifest(tmp_path / "data" / "manifest.sqlite")
    result = runner.invoke(app, ["agent", "snapshot"])
    assert result.exit_code == 0, result.output
    assert "research snapshot through 2026-06-30" in result.output  # six months before 12-31
    assert (tmp_path / "data" / "research" / "SNAPSHOT.json").exists()


def _service_system(tmp_path: Path):  # type: ignore[no-untyped-def]
    base = load_system_config(REPO / "configs" / "system.yaml")
    research = base.research.model_copy(update={"registry": tmp_path / "r.db"})
    paper = base.paper.model_copy(update={"logs_dir": tmp_path / "logs"})
    return base.model_copy(update={"research": research, "paper": paper})


class FakeRunner:
    outcome = "ok"
    fail = False

    prepared: ClassVar[list[object]] = []

    def __init__(self, cfg, registry, *, root, environ, prepare) -> None:  # type: ignore[no-untyped-def]
        self.root, self.environ = root, environ
        FakeRunner.prepared.append(prepare)

    def run(self, mode, *, cwd):  # type: ignore[no-untyped-def]
        if FakeRunner.fail:
            raise AgentSetupError("agent files missing: agent/AGENT.md")
        return AgentResult(mode, "sonnet", FakeRunner.outcome, 1.5, 20, 600.0, "one hypothesis")


@pytest.fixture
def service(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    system = _service_system(tmp_path)
    monkeypatch.setattr(cli, "_system", lambda: system)
    monkeypatch.setattr(cli, "load_secrets", Secrets)  # no real alert channels in tests
    monkeypatch.setattr(cli, "AgentRunner", FakeRunner)
    FakeRunner.outcome, FakeRunner.fail = "ok", False
    return system


def test_run_once_alerts_the_outcome(service, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    result = runner.invoke(app, ["agent", "run"])
    assert result.exit_code == 0, result.output
    assert "agent weekly run: ok, $1.50, 20 turns, 10.0 min: one hypothesis" in result.output
    alerts = (tmp_path / "logs" / "alerts.log").read_text(encoding="utf-8")
    assert "agent weekly run finished" in alerts
    FakeRunner.outcome = "error_max_turns"
    runner.invoke(app, ["agent", "run", "--mode", "triage"])
    assert "agent triage run: error_max_turns" in (tmp_path / "logs" / "alerts.log").read_text(
        encoding="utf-8"
    )
    assert runner.invoke(app, ["agent", "run", "--mode", "daily"]).exit_code == 2


def test_run_that_cannot_start(service, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    FakeRunner.fail = True
    result = runner.invoke(app, ["agent", "run"])
    assert result.exit_code == 1
    assert "agent weekly run could not start" in (tmp_path / "logs" / "alerts.log").read_text(
        encoding="utf-8"
    )


def test_no_session_is_lost_without_an_alert(service, tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    def broken(*_: object, **__: object) -> None:
        raise OSError("disk gone")

    alerts = tmp_path / "logs" / "alerts.log"
    with monkeypatch.context() as m:
        m.setattr(FakeRunner, "run", broken)
        assert runner.invoke(app, ["agent", "run"]).exit_code == 1
    text = alerts.read_text(encoding="utf-8")
    assert "agent weekly run failed" in text
    assert "OSError: disk gone" in text
    sched = cli.build_agent_scheduler(service, lambda: None)
    sched._dispatch_event(
        JobExecutionEvent(EVENT_JOB_MISSED, "weekly", "default", datetime(2027, 1, 3, 20, tzinfo=UTC))
    )
    assert "agent weekly run missed" in alerts.read_text(encoding="utf-8")


def test_scheduled_service(service, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    FakeRunner.fail = True  # a failing run must not stop the service

    class Sched:
        def __init__(self, job) -> None:  # type: ignore[no-untyped-def]
            self.job = job

        def start(self) -> None:
            self.job()
            raise KeyboardInterrupt

    real = cli.build_agent_scheduler
    monkeypatch.setattr(cli, "build_agent_scheduler", lambda system, job: Sched(job))
    result = runner.invoke(app, ["agent", "run", "--scheduled"])
    assert result.exit_code == 0, result.output
    assert "research runs on sun,mon,wed,thu at 20:00" in result.output
    assert "stopped" in result.output
    [job] = real(service, lambda: None).get_jobs()
    assert "day_of_week='sun,mon,wed,thu'" in str(job.trigger)
    assert "hour='20'" in str(job.trigger)
    one_day = service.model_copy(update={"agent": service.agent.model_copy(update={"weekday": "sun"})})
    [single] = real(one_day, lambda: None).get_jobs()
    assert "day_of_week='sun'" in str(single.trigger)


def test_environment_reads_dotenv_under_the_process(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    assert "WF_TEST_ONLY" not in cli._environ()
    (tmp_path / ".env").write_text("WF_TEST_ONLY=from-file\nWF_TEST_BOTH=file\n", encoding="utf-8")
    monkeypatch.setenv("WF_TEST_BOTH", "process")
    env = cli._environ()
    assert env["WF_TEST_ONLY"] == "from-file"
    assert env["WF_TEST_BOTH"] == "process"


def test_clone_url_resets_only_a_separate_workdir(service, tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.chdir(tmp_path)
    url = "https://github.com/o/r.git"
    refused = runner.invoke(app, ["agent", "run", "--clone-url", url])  # --workdir . is this folder
    assert refused.exit_code == 2
    assert "not this folder" in refused.output
    waits: list[float] = []
    monkeypatch.setattr(cli, "time", SimpleNamespace(sleep=waits.append))  # only this module's own waits
    unseeded = runner.invoke(app, ["agent", "run", "--clone-url", url, "--workdir", "clone"])
    assert unseeded.exit_code == 1  # without the main registry's history: no spend, too few trials
    assert "the merge job has not run yet" in unseeded.output
    assert not (tmp_path / "r.db").exists()
    assert "could not start" in (tmp_path / "logs" / "alerts.log").read_text(encoding="utf-8")
    assert waits == [cli.HISTORY_WAIT_SECONDS] * (cli.HISTORY_TRIES - 1)
    answers = iter(["not yet", None, None, None])  # the retrainer finishes while the launcher waits
    monkeypatch.setattr(cli, "history_problem", lambda path, now: next(answers))
    checked: list[Path] = []

    def left_out(dest: Path, cfg: object) -> tuple[bool, str]:
        checked.append(dest)
        return True, ""

    monkeypatch.setattr(cli, "reserve_left_out", left_out)
    FakeRunner.prepared.clear()
    assert runner.invoke(app, ["agent", "run", "--clone-url", url, "--workdir", "clone"]).exit_code == 0
    assert checked == [Path("clone/data")]  # where the container mounts its data, not `agent.research_dir`
    assert runner.invoke(app, ["agent", "run"]).exit_code == 0
    assert callable(FakeRunner.prepared[0])
    assert FakeRunner.prepared[1] is None  # no URL: the workdir is used as it is
    calls: list[tuple[Path, str]] = []
    monkeypatch.setattr(cli, "refresh_clone", lambda path, u: calls.append((path, u)))
    FakeRunner.prepared[0](Path("clone"))
    assert calls == [(Path("clone"), url)]


def test_no_run_while_its_data_holds_the_reserve(service, tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """A snapshot without the reserve rule, a stopped one or none: no session, but an alert that says why."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli, "history_problem", lambda path, now: None)
    data = tmp_path / "clone" / "data"
    data.mkdir(parents=True)
    command = ["agent", "run", "--workdir", "clone", "--clone-url", "https://github.com/o/r.git"]
    FakeRunner.prepared.clear()
    missing = runner.invoke(app, command)
    assert missing.exit_code == 1
    assert "SNAPSHOT.json is missing" in missing.output
    (data / "SNAPSHOT.json").write_text('{"since": "2026-12-22"}', encoding="utf-8")
    old = runner.invoke(app, command)
    assert old.exit_code == 1
    assert "without the reserve rule" in old.output
    assert FakeRunner.prepared == []  # the runner was never built
    alerts = (tmp_path / "logs" / "alerts.log").read_text(encoding="utf-8")
    assert alerts.count("agent weekly run could not start") == 2


def test_merge_by_hand(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    system = _service_system(tmp_path)
    monkeypatch.setattr(cli, "_system", lambda: system)
    monkeypatch.delenv("WF_IN_CONTAINER", raising=False)
    refused = runner.invoke(app, ["agent", "merge"])
    assert refused.exit_code == 2
    assert "use a container" in refused.output
    monkeypatch.setenv("WF_IN_CONTAINER", "1")
    Registry(tmp_path / "r.db")
    done = runner.invoke(app, ["agent", "merge"])
    assert done.exit_code == 0, done.output
    assert "agent registry merged: nothing new" in done.output
    Registry(tmp_path / "agent" / "registry.db").record_promotion("promote", "mine")
    assert runner.invoke(app, ["agent", "merge"]).exit_code == 1
