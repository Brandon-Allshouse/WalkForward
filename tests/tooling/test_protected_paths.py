"""Tests for the agent protected-path check (SPEC §9.4)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from walkforward.tooling.protected_paths import changed_paths, is_protected, main, protected_changes

PROTECTED = [
    "walkforward/engine/broker.py",
    "walkforward/research/metrics.py",
    "walkforward/research/deflated_sharpe.py",
    "walkforward/research/evaluator.py",
    "walkforward/research/robustness.py",
    "walkforward/research/registry.py",
    "walkforward/research/splits.py",
    "walkforward/research/runner.py",
    "walkforward/research/cli.py",
    "walkforward/reports/html_report.py",
    "walkforward/models/forward.py",
    "walkforward/models/train.py",
    "tests/models/test_forward.py",
    "tests/models/test_train.py",
    "tests/research/test_runner.py",
    "tests/research/test_cli.py",
    "tests/reports/test_html_report.py",
    "walkforward/live/risk.py",
    "walkforward/live/promotion.py",
    "walkforward/live/brokers/alpaca_live.py",
    "walkforward/agent/guardrails.py",
    "walkforward/tooling/protected_paths.py",
    "tests/engine/test_broker.py",
    "tests/research/test_metrics.py",
    "tests/live/test_promotion.py",
    "tests/tooling/test_protected_paths.py",
    "configs/features/checks/intraday_v1-eeec3acf18cf.json",
    ".env",
    ".env.live",
    "live_approval.yaml",
    "configs/live/limits.yaml",
    "configs/system.yaml",
    "configs/costs/us_stocks.yaml",
    "configs/costs/approved_lower.yaml",
    "data/costs/calibrated.yaml",
    "configs/universe/us_broad_filed_endings.csv",
    "walkforward/config.py",
    "walkforward/data/endings.py",
    "walkforward/data/reserve.py",
    "walkforward/data/added_actions.py",
    "walkforward/data/corporate_actions.py",
    "configs/added_actions.yaml",
    "configs/dividend_corrections.yaml",
    "configs/long_holds.yaml",
    "configs/holdout_second_looks.yaml",
    "tests/data/test_added_actions.py",
    "tests/data/test_corporate_actions.py",
    "tests/data/test_reserve.py",
    ".github/workflows/ci.yml",
    "pyproject.toml",
    "agent/AGENT.md",
    "./walkforward/engine/clock.py",
]

UNPROTECTED = [
    "walkforward/features/trend.py",
    "walkforward/labels/forward_returns.py",
    "walkforward/models/linear.py",
    "walkforward/strategies/orb.py",
    "walkforward/research/walk_forward.py",
    "walkforward/research/metrics_extra.py",
    "walkforward/research/sweep.py",
    "walkforward/strategies/registry.py",
    "tests/features/test_trend.py",
    "configs/strategies/orb.yaml",
    "docs/journal.md",
    "walkforward/engineering_notes.py",
    "walkforward/data/costs.py",
    ".env.example",
]


@pytest.mark.parametrize("path", PROTECTED)
def test_protected(path: str) -> None:
    assert is_protected(path)


@pytest.mark.parametrize("path", UNPROTECTED)
def test_unprotected(path: str) -> None:
    assert not is_protected(path)


@pytest.mark.parametrize("path", ["Configs/Costs/approved_lower.yaml", "walkforward/CONFIG.py", ".ENV"])
def test_other_capitals_do_not_get_around_it(path: str) -> None:
    """On Windows and macOS these are the same files."""
    assert is_protected(path)


def test_protected_changes_keeps_order() -> None:
    paths = ["docs/journal.md", "walkforward/live/oms.py", "walkforward/engine/costs.py"]
    assert protected_changes(paths) == ["walkforward/live/oms.py", "walkforward/engine/costs.py"]


def test_main_explicit_paths(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["docs/journal.md"]) == 0
    assert main(["docs/journal.md", "walkforward/engine/broker.py"]) == 1
    assert "walkforward/engine/broker.py" in capsys.readouterr().err


def test_main_requires_base_or_paths() -> None:
    with pytest.raises(SystemExit) as exc:
        main([])
    assert exc.value.code == 2


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=repo,
        check=True,
        capture_output=True,
    )


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    _git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "README.md").write_text("hi")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-qm", "init")
    _git(tmp_path, "checkout", "-qb", "agent/idea")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _commit(repo: Path, rel: str) -> None:
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("x")
    _git(repo, "add", rel)
    _git(repo, "commit", "-qm", f"add {rel}")


def test_diff_against_base_allowed(repo: Path) -> None:
    _commit(repo, "walkforward/features/new_feature.py")
    assert changed_paths("main") == ["walkforward/features/new_feature.py"]
    assert main(["--base", "main"]) == 0


def test_diff_against_base_protected(repo: Path) -> None:
    _commit(repo, "walkforward/engine/broker.py")
    assert main(["--base", "main"]) == 1


def test_rename_out_of_protected_path_is_caught(repo: Path) -> None:
    _git(repo, "checkout", "-q", "main")
    _commit(repo, "walkforward/live/risk.py")
    _git(repo, "checkout", "-qB", "agent/move")
    (repo / "walkforward" / "features").mkdir(parents=True)
    _git(repo, "mv", "walkforward/live/risk.py", "walkforward/features/risk.py")
    _git(repo, "commit", "-qm", "move")
    assert "walkforward/live/risk.py" in changed_paths("main")
    assert main(["--base", "main"]) == 1
