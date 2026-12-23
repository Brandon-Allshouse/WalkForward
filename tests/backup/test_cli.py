"""`wf backup ...` as a person uses it."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest
from typer.testing import CliRunner

from tests.backup.conftest import PASSWORD, SECRETS, SUNDAY, add_trials
from walkforward.backup import cli
from walkforward.cli import app
from walkforward.config import SystemConfig
from walkforward.secrets import Secrets

runner = CliRunner()


@pytest.fixture
def here(system: SystemConfig, project: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(project)
    monkeypatch.setenv("WF_IN_CONTAINER", "1")
    monkeypatch.setattr(cli, "load_system_config", lambda *, cost_table: system)
    monkeypatch.setattr(cli, "load_secrets", lambda: SECRETS)
    monkeypatch.setattr(cli, "_now", lambda: SUNDAY)
    return project


def wf(*args: str, typed: str | None = None) -> tuple[int, str]:
    result = runner.invoke(app, ["backup", *args], input=typed)
    assert PASSWORD not in result.output
    return result.exit_code, result.output


def test_off(here: Path, cloud: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "load_secrets", Secrets)
    code, out = wf("run")
    assert code == 1
    assert "backups are off" in out
    code, out = wf("list")
    assert code == 0
    assert "backups are off" in out
    assert list(cloud.iterdir()) == []


def test_run_list_verify_restore(
    here: Path, cloud: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    code, out = wf("list")
    assert (code, "there is no good backup yet" in out) == (0, True)
    code, out = wf("run")
    assert code == 0, out
    assert "read back ok" in out
    name = next(cloud.iterdir()).name
    code, out = wf("list")
    assert name in out
    assert "1 backups" in out
    assert "recent enough" in out
    assert "recent" not in wf("list", "--folder", str(cloud))[1]
    code, out = wf("verify")
    assert code == 0
    assert f"{name}: ok" in out
    assert "not included: CLAUDE.md" in out
    assert wf("verify", name, "--ask", typed=f"{PASSWORD}\n")[0] == 0
    code, out = wf("verify", "--ask", typed="something else\n")
    assert code == 1
    assert "wrong password" in out
    monkeypatch.delenv("WF_IN_CONTAINER")
    monkeypatch.setattr(cli, "load_secrets", Secrets)  # a new computer without .env: it asks
    code, out = wf("restore", str(cloud / name), "--to", str(tmp_path / "back"), typed=f"{PASSWORD}\n")
    assert code == 0, out
    assert "all checked" in out
    assert "submitted: buy 5 SPY" in out
    assert "All services off" in out
    assert (tmp_path / "back/experiments/registry.db").exists()
    code, out = wf("restore", "latest", "--to", str(tmp_path / "back"), typed=f"{PASSWORD}\n")
    assert code == 1
    assert "not an empty folder" in out


def test_old_ones_and_problems_are_shown(here: Path, cloud: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for day in range(1, 9):
        at = SUNDAY + timedelta(days=day)
        monkeypatch.setattr(cli, "_now", lambda at=at: at)
        assert wf("run")[0] == 0
    (here / "experiments/agent/registry.db").write_text("rubbish" * 1000)
    monkeypatch.setattr(cli, "_now", lambda: SUNDAY + timedelta(days=9))
    code, out = wf("run", "--full")
    assert code == 1
    assert "problem: left out: experiments/agent/registry.db" in out
    assert "goes with the next backup" in wf("list")[1]


def test_errors(here: Path, cloud: Path, tmp_path: Path) -> None:
    code, out = wf("verify", "walkforward-x.wfbackup")
    assert code == 1
    assert "no backup 'walkforward-x.wfbackup'" in out
    code, out = wf("verify", "--folder", str(tmp_path / "gone"))
    assert code == 1
    assert "is not there" in out
    add_trials(here / "experiments/registry.db", 1)
    assert wf("run")[0] == 0
    code, out = wf("run")
    assert code == 1
    assert "exists already" in out
