"""The agent's clone refresh with a fake git/gh."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest

from walkforward.agent.clone import CloneError, refresh_clone


class FakeGit:
    def __init__(self, fail: str | None = None) -> None:
        self.fail = fail
        self.calls: list[list[str]] = []

    def __call__(self, argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        self.calls.append(argv)
        bad = self.fail is not None and argv[:2] == self.fail.split()
        out = "abc123" if argv[1:] == ["rev-parse", "HEAD"] else ""
        return subprocess.CompletedProcess(argv, 1 if bad else 0, out, "denied" if bad else "")


def test_first_run_initialises_then_resets(tmp_path: Path) -> None:
    fake = FakeGit()
    assert refresh_clone(tmp_path / "clone", "https://github.com/o/r.git", run=fake) == "abc123"
    cmds = [" ".join(c) for c in fake.calls]
    assert cmds[0] == "gh auth setup-git"  # credentials from GH_TOKEN, never written to the config
    assert "git init --initial-branch main" in cmds
    assert "git remote add origin https://github.com/o/r.git" in cmds
    assert cmds.index("git fetch --prune origin") < cmds.index("git reset --hard origin/main")
    assert "git clean -fd" in cmds  # not -x: the data/ and experiments/ mounts are ignored files


def test_later_runs_skip_init(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    fake = FakeGit()
    refresh_clone(tmp_path, "u", run=fake)
    assert not any(c[:2] == ["git", "init"] for c in fake.calls)


def test_failures(tmp_path: Path) -> None:
    with pytest.raises(CloneError, match="is GH_TOKEN set"):
        refresh_clone(tmp_path, "u", run=FakeGit(fail="gh auth"))
    with pytest.raises(CloneError, match="git fetch failed: denied"):
        refresh_clone(tmp_path, "u", run=FakeGit(fail="git fetch"))
