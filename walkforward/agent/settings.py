"""The agent's Claude Code settings: deny rules generated from the protected-path list (SPEC §9.4).

`wf agent settings` writes `agent/settings.json` (local, git-ignored, mounted read-only), so the deny
rules never drift from what CI enforces (`walkforward/tooling/protected_paths.py`). Deny rules are
one of three layers: protected paths are also read-only mounts or absent in the container, and CI
fails any agent PR that touches them. Rule paths are absolute (`//...`): a leading single `/` would be
relative to the settings file's own folder.

    Edit(...)   covers Write and NotebookEdit too; a protected directory gets `/**`
    Read(...)   secrets, and other processes' environments (/proc)
    Bash(...)   commands that would look at the holdout, trade, fetch data, or bypass review
"""

from __future__ import annotations

import json
from pathlib import Path, PurePosixPath
from typing import Any

from walkforward.tooling.protected_paths import PROTECTED

# Commands the agent must never run, whatever its allowlist says.
DENIED_COMMANDS: tuple[str, ...] = (
    "Bash(wf evaluate *)",  # the holdout is looked at by a human (or a host-side job), never the agent
    "Bash(uv run wf evaluate *)",
    "Bash(wf paper *)",
    "Bash(uv run wf paper *)",
    "Bash(wf live *)",
    "Bash(uv run wf live *)",
    "Bash(wf fetch *)",  # no data beyond its snapshot (and no network to fetch it)
    "Bash(uv run wf fetch *)",
    "Bash(git push --force *)",
    "Bash(git push -f *)",
    "Bash(git push origin main*)",
    "Bash(git push origin HEAD:main*)",
    "Bash(gh pr merge *)",
    "Bash(gh api *)",
    "Bash(gh repo *)",
    "Bash(gh secret *)",
)


def deny_rules(workdir: PurePosixPath) -> list[str]:
    """`workdir` is the clone's absolute path inside the container (e.g. /work/WalkForward)."""
    if not workdir.is_absolute():
        raise ValueError(f"the agent's workdir must be absolute, got {workdir}")
    root = "/" + str(workdir).rstrip("/")  # `//abs/path`: absolute from the filesystem root
    edits = [f"Edit({root}/{p}**)" if p.endswith("/") else f"Edit({root}/{p})" for p in PROTECTED]
    reads = [f"Read({root}/.env)", f"Read({root}/.env.live)", "Read(//proc/**)"]
    return [*edits, *reads, *DENIED_COMMANDS]


def build_settings(workdir: PurePosixPath) -> dict[str, Any]:
    return {
        "permissions": {"deny": deny_rules(workdir)},
        "env": {"DISABLE_AUTOUPDATER": "1", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"},
    }


def write_settings(path: Path, workdir: PurePosixPath) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(build_settings(workdir), indent=2) + "\n", encoding="utf-8")
    return path
