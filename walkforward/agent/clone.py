"""The agent's own clone of the repo (SPEC §9.4): reset to `origin/main` before every run.

The agent works in its container's clone, never in the human's working tree. Each run starts from
the current `main`: earlier sessions' uncommitted files are cleaned away (their branches were
pushed already). Ignored paths stay: `data/` and `experiments/` are mounts inside the clone.
Git authenticates through `gh` with `GH_TOKEN` from the environment (`gh auth setup-git`), so the
token is never written into the clone's config.
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from pathlib import Path

Run = Callable[..., subprocess.CompletedProcess[str]]
AUTHOR = ("walkforward-agent", "agent@walkforward.invalid")


class CloneError(RuntimeError):
    """The clone could not be prepared (network, credentials, repository URL)."""


def refresh_clone(workdir: Path, url: str, run: Run = subprocess.run) -> str:
    """Fetch and reset `workdir` to origin/main (initialising it first). Returns the commit."""

    def git(*args: str) -> str:
        proc = run(["git", *args], cwd=workdir, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise CloneError(f"git {args[0]} failed: {(proc.stderr or proc.stdout).strip()[:300]}")
        return str(proc.stdout).strip()

    workdir.mkdir(parents=True, exist_ok=True)
    setup = run(["gh", "auth", "setup-git"], cwd=workdir, capture_output=True, text=True, check=False)
    if setup.returncode != 0:
        raise CloneError(f"gh auth setup-git failed (is GH_TOKEN set?): {setup.stderr.strip()[:300]}")
    if not (workdir / ".git").exists():
        git("init", "--initial-branch", "main")  # not `clone`: the folder already holds the mounts
        git("remote", "add", "origin", url)
    git("fetch", "--prune", "origin")
    git("checkout", "--force", "-B", "main", "origin/main")
    git("reset", "--hard", "origin/main")
    git("clean", "-fd")  # untracked leftovers; ignored files (mounts, caches) stay
    git("config", "user.name", AUTHOR[0])
    git("config", "user.email", AUTHOR[1])
    return git("rev-parse", "HEAD")
