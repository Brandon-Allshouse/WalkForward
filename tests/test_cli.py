"""Tests for the `wf` CLI."""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from walkforward import __version__
from walkforward.cli import _STUBS, NOT_IMPLEMENTED_EXIT, app, main

REPO_ROOT = Path(__file__).resolve().parents[1]
runner = CliRunner()


def test_version() -> None:
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert result.output.strip() == f"wf {__version__}"


def test_no_args_shows_help() -> None:
    result = runner.invoke(app, [])
    assert "Usage" in result.output


def test_config_check_ok() -> None:
    result = runner.invoke(app, ["config", "check", "--path", str(REPO_ROOT / "configs" / "system.yaml")])
    assert result.exit_code == 0, result.output
    assert "ok" in result.output
    assert "core=15" in result.output


def test_config_check_invalid(tmp_path: Path) -> None:
    bad = tmp_path / "bad.yaml"
    bad.write_text("universe: {core: []}\n")
    result = runner.invoke(app, ["config", "check", "--path", str(bad)])
    assert result.exit_code == 1
    assert "invalid config" in result.output


def test_config_check_missing_file(tmp_path: Path) -> None:
    result = runner.invoke(app, ["config", "check", "--path", str(tmp_path / "nope.yaml")])
    assert result.exit_code == 1


SPEC_COMMANDS = [
    ["fetch", "--universe", "core", "--timeframe", "1Min", "--start", "2018-01-01"],
    ["collect"],
    ["features", "build", "--set", "v1"],
    ["features", "ablate", "--family", "trend"],
    ["market"],
    ["train", "--model", "lgbm_60min"],
    ["backtest", "--config", "configs/strategies/orb.yaml"],
    ["run", "--config", "x.yaml"],
    ["evaluate", "--candidate", "abc"],
    ["paper"],
    ["promote", "--status"],
    ["review", "daily"],
    ["agent", "run", "--mode", "weekly"],
    ["agent", "budget"],
    ["reproduce", "run123"],
    ["live", "readiness"],
    ["live", "approve"],
    ["live", "status"],
    ["live", "halt"],
    ["live", "flatten"],
    ["tax", "export", "--year", "2027"],
    ["compare"],
]


@pytest.mark.parametrize("argv", SPEC_COMMANDS, ids=lambda a: " ".join(a[:2]))
def test_every_spec_command_exists_and_is_stubbed(argv: list[str]) -> None:
    result = runner.invoke(app, argv)
    assert result.exit_code == NOT_IMPLEMENTED_EXIT, result.output
    assert "not implemented yet (milestone" in result.output


def test_stub_table_covers_spec_commands() -> None:
    assert len(_STUBS) == len(SPEC_COMMANDS)


def test_main_entry_point(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.argv", ["wf", "--version"])
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 0
