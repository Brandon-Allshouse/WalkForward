"""Tests for the tracked-files hygiene check (SPEC §12.7)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from walkforward.tooling import tracked_files
from walkforward.tooling.tracked_files import filled_template_keys, find_violations, main, violation

FORBIDDEN = [
    "CLAUDE.md",
    "CLAUDE.local.md",
    "docs/CLAUDE.local.md",
    ".claude/settings.json",
    "sub/.claude/x",
    ".mcp.json",
    "agent/AGENT.md",
    "agent/prompts/weekly_research.md",
    "walkforward/agent/claude_runner.py",
    "notes/Claude-notes.txt",
    ".github/workflows/claude-review.yml",
    ".env",
    ".env.live",
    ".env.local",
    "deploy/.env",
    "live_approval.yaml",
    "certs/server.pem",
    "id.key",
]

ALLOWED = [
    ".env.example",
    "README.md",
    "docs/SPEC.md",
    "walkforward/agent/runner.py",
    "walkforward/agent/guardrails.py",
    "tests/agent/test_runner.py",
    ".github/workflows/ai-review.yml",
    "walkforward/data/cache.py",
    "configs/live_limits_example.md",
    "env.py",
    "keyboard.py",
    "",
]


@pytest.mark.parametrize("path", FORBIDDEN)
def test_forbidden_paths_flagged(path: str) -> None:
    assert violation(path) is not None


@pytest.mark.parametrize("path", ALLOWED)
def test_allowed_paths_pass(path: str) -> None:
    assert violation(path) is None


def test_find_violations_reports_only_bad_paths() -> None:
    found = find_violations(["README.md", ".env", "agent/x"])
    assert [p for p, _ in found] == [".env", "agent/x"]


def test_main_with_explicit_paths(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["README.md"]) == 0
    assert main(["README.md", "CLAUDE.md"]) == 1
    err = capsys.readouterr().err
    assert "CLAUDE.md" in err
    assert "1 problem" in err


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    _git(tmp_path, "init", "-q")
    (tmp_path / "README.md").write_text("hi")
    _git(tmp_path, "add", "README.md")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_main_reads_git_index_clean(repo: Path) -> None:
    assert tracked_files.tracked_paths() == ["README.md"]
    assert main([]) == 0


def test_main_reads_git_index_dirty(repo: Path) -> None:
    (repo / ".env").write_text("SECRET=1")
    _git(repo, "add", "-f", ".env")
    assert main([]) == 1


def test_repository_itself_is_clean() -> None:
    """The real repo must never track forbidden files (skipped where .git is absent, e.g. Docker)."""
    root = Path(__file__).resolve().parents[2]
    if not (root / ".git").exists():
        pytest.skip("not a git checkout")
    out = subprocess.run(
        ["git", "ls-files", "-z"], cwd=root, check=True, capture_output=True, text=True
    ).stdout
    assert find_violations(p for p in out.split("\0") if p) == []


def test_filled_template_keys() -> None:
    text = (
        "# comment\n"
        "\n"
        "ALPACA_API_KEY=\n"
        "SEC_USER_AGENT=abc123 \n"
        'export ANTHROPIC_API_KEY="sk-x"\n'
        "EMPTY_QUOTED=''\n"
        "AGENT_AUTH=subscription\n"
        "not an assignment\n"
    )
    assert filled_template_keys(text) == ["SEC_USER_AGENT", "ANTHROPIC_API_KEY"]


def test_repo_env_template_is_empty() -> None:
    """The real template ships blank (skipped where it is absent, e.g. the Docker test image)."""
    template = Path(__file__).resolve().parents[2] / ".env.example"
    if not template.exists():
        pytest.skip("no .env.example in this checkout")
    assert filled_template_keys(template.read_text(encoding="utf-8")) == []


def test_main_flags_filled_template_on_disk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env.example").write_text("ALPACA_SECRET_KEY=topsecretvalue\n")
    assert main([".env.example"]) == 1
    err = capsys.readouterr().err
    assert "ALPACA_SECRET_KEY has a value" in err
    assert "topsecretvalue" not in err


def test_main_checks_staged_template_not_working_copy(repo: Path) -> None:
    template = repo / ".env.example"
    template.write_text("ALPACA_API_KEY=\n")
    _git(repo, "add", ".env.example")
    template.write_text("ALPACA_API_KEY=unstaged-secret\n")
    assert main([]) == 0  # the unstaged edit isn't what a commit would record
    _git(repo, "add", ".env.example")
    assert main([]) == 1
