"""Tests for the agent protected-path check (SPEC §9.4)."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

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


# ---------------------------------------------------------------- the workflows
REPO_ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = REPO_ROOT / ".github" / "workflows"
SCRIPT = "walkforward/tooling/protected_paths.py"
OWNER, OTHER = "the-owner", "another-account"


def _workflow(name: str) -> dict[Any, Any]:
    if not WORKFLOWS.exists():  # inside the image
        pytest.skip("no .github in this checkout")
    loaded: dict[Any, Any] = yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))
    return loaded


def _run_check(repo: Path, *, author: str = OWNER, sender: str = OWNER, branch: str = "docs/x") -> int:
    """The workflow's own script, run in `repo` as GitHub would for such a pull request against `main`."""
    step = _workflow("protected-paths.yml")["jobs"]["protected-paths"]["steps"][-1]
    assert step["shell"] == "python"
    values = {"OWNER": OWNER, "AUTHOR": author, "SENDER": sender, "HEAD_BRANCH": branch, "BASE": "main"}
    assert set(step["env"]) == set(values)
    temp = repo.parent / f"{repo.name}-runner"
    temp.mkdir(exist_ok=True)
    (temp / "step.py").write_text(step["run"], encoding="utf-8")
    env = {**os.environ, **values, "RUNNER_TEMP": str(temp)}
    return subprocess.run([sys.executable, str(temp / "step.py")], cwd=repo, env=env, check=False).returncode


@pytest.fixture
def pull_request(repo: Path) -> Path:
    """A branch off a `main` that holds the real script."""
    _git(repo, "checkout", "-q", "main")
    path = repo / SCRIPT
    path.parent.mkdir(parents=True)
    path.write_bytes((REPO_ROOT / SCRIPT).read_bytes())
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "script")
    _git(repo, "checkout", "-qB", "change")
    return repo


@pytest.mark.parametrize(
    ("who", "expected"),
    [
        ({}, 0),  # the owner's own work may touch protected files
        ({"branch": "agent/idea"}, 1),  # the agent's branch, also when the owner's account opened it
        ({"branch": "Agent/idea"}, 1),
        ({"author": OTHER}, 1),  # any other account, whatever the branch is called
        ({"sender": OTHER}, 1),  # ... also when it pushed to a pull request of the owner
    ],
)
def test_who_may_change_a_protected_file(pull_request: Path, who: dict[str, str], expected: int) -> None:
    _commit(pull_request, "walkforward/engine/broker.py")
    assert _run_check(pull_request, **who) == expected


def test_other_accounts_may_change_the_rest(pull_request: Path) -> None:
    _commit(pull_request, "docs/journal.md")
    assert _run_check(pull_request, author=OTHER, sender=OTHER, branch="agent/idea") == 0


def test_a_changed_copy_of_the_check_does_not_judge_itself(pull_request: Path) -> None:
    (pull_request / SCRIPT).write_text("raise SystemExit(0)\n", encoding="utf-8")
    _git(pull_request, "commit", "-qam", "another check")
    assert _run_check(pull_request, author=OTHER) == 1


def test_a_base_without_the_script_fails(repo: Path) -> None:
    _commit(repo, "docs/journal.md")
    assert _run_check(repo, author=OTHER) != 0


def test_the_workflow_keeps_its_name_and_its_few_rights() -> None:
    flow = _workflow("protected-paths.yml")
    assert list(flow["jobs"]) == ["protected-paths"]  # branch protection requires a check of this name
    assert "name" not in flow["jobs"]["protected-paths"]
    assert flow["permissions"] == {"contents": "read"}
    assert list(flow[True]) == ["pull_request"]  # YAML reads the key `on` as true
    assert set(flow[True]["pull_request"]["types"]) >= {"opened", "synchronize", "reopened", "edited"}
    step = flow["jobs"]["protected-paths"]["steps"][-1]
    assert "if" not in step
    assert "${{" not in step["run"]  # a branch's name must never become code
    assert step["env"]["OWNER"] == "${{ github.repository_owner }}"
    assert step["env"]["AUTHOR"] == "${{ github.event.pull_request.user.login }}"
    assert step["env"]["SENDER"] == "${{ github.event.sender.login }}"


def test_actions_of_third_parties_are_pinned_to_a_commit() -> None:
    _workflow("ci.yml")  # skips inside the image
    text = "\n".join(p.read_text(encoding="utf-8") for p in sorted(WORKFLOWS.glob("*.y*ml")))
    used = [a for a in re.findall(r"uses:\s*(\S+)", text) if not a.startswith("actions/")]
    assert used
    assert [a for a in used if not re.fullmatch(r"[\w.-]+/[\w./-]+@[0-9a-f]{40}", a)] == []
