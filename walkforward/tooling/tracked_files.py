"""Fail if git tracks any Claude/agent file or secret (SPEC §12.7).

Also fails if the tracked `.env.example` template has real values filled in.

`.gitignore` keeps these files out by default; this check catches anything that
was force-added or slipped in before the ignore rules existed. It runs as a
pre-commit hook and in CI:

    python -m walkforward.tooling.tracked_files
"""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path, PurePosixPath

# Exact file names that must never be tracked, wherever they appear.
_FORBIDDEN_NAMES = frozenset({"CLAUDE.local.md", ".mcp.json", ".env", "live_approval.yaml"})
# File suffixes for key material.
_FORBIDDEN_SUFFIXES = (".pem", ".key")
# Allowed despite matching a secret pattern.
_ALLOWED_NAMES = frozenset({".env.example"})
# The env template must ship with empty values, except for these non-secret settings.
ENV_TEMPLATE = ".env.example"
_TEMPLATE_KEYS_WITH_VALUES = frozenset({"AGENT_AUTH"})


# (predicate on the path, reason), checked in order; the first match wins.
_RULES: tuple[tuple[Callable[[PurePosixPath], bool], str], ...] = (
    (lambda p: p.parts[0] == "agent", "root agent/ directory is local only"),
    (lambda p: str(p) == "CLAUDE.md", "root CLAUDE.md is local only"),
    (lambda p: ".claude" in p.parts, ".claude/ directory is local only"),
    (lambda p: any("claude" in part.lower() for part in p.parts), "path contains 'claude'"),
    (lambda p: p.name in _FORBIDDEN_NAMES, "forbidden file name"),
    (lambda p: p.name.startswith(".env."), "environment/secrets file"),
    (lambda p: p.name.endswith(_FORBIDDEN_SUFFIXES), "key material"),
)


def violation(path: str) -> str | None:
    """Return why `path` must not be tracked, or None if it is fine.

    `path` is a repo-relative path as printed by `git ls-files` (forward slashes).
    The "claude" match is case-insensitive, which is stricter than `.gitignore`.
    `.env.example` is allowed unless it sits somewhere Claude-related.
    """
    p = PurePosixPath(path)
    if not p.parts:
        return None
    for matches, reason in _RULES[:4]:
        if matches(p):
            return reason
    if p.name in _ALLOWED_NAMES:
        return None
    for matches, reason in _RULES[4:]:
        if matches(p):
            return reason
    return None


def find_violations(paths: Iterable[str]) -> list[tuple[str, str]]:
    """Return `(path, reason)` for every path that must not be tracked."""
    found: list[tuple[str, str]] = []
    for path in paths:
        reason = violation(path)
        if reason is not None:
            found.append((path, reason))
    return found


def filled_template_keys(text: str) -> list[str]:
    """Keys in an env template that have a value but must be empty (real secrets pasted in)."""
    filled: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = (part.strip() for part in line.removeprefix("export ").split("=", 1))
        if value.strip("'\"") and key not in _TEMPLATE_KEYS_WITH_VALUES:
            filled.append(key)
    return filled


def staged_text(path: str) -> str:
    """Contents of `path` as staged in the git index (what a commit would record)."""
    return subprocess.run(
        ["git", "show", f":{path}"], check=True, capture_output=True, text=True, encoding="utf-8"
    ).stdout


def tracked_paths() -> list[str]:
    """Return the paths git currently tracks (index included)."""
    out = subprocess.run(["git", "ls-files", "-z"], check=True, capture_output=True, text=True).stdout
    return [p for p in out.split("\0") if p]


def main(argv: Sequence[str] | None = None) -> int:
    """Check the given paths, or everything `git ls-files` reports. Returns an exit code."""
    args = list(sys.argv[1:] if argv is None else argv)
    paths = args if args else tracked_paths()
    found = find_violations(paths)
    for path, reason in found:
        print(f"forbidden tracked file: {path} ({reason})", file=sys.stderr)
    if ENV_TEMPLATE in paths:
        # Explicit paths are read from disk; otherwise check what is staged.
        text = Path(ENV_TEMPLATE).read_text(encoding="utf-8") if args else staged_text(ENV_TEMPLATE)
        for key in filled_template_keys(text):
            # Never print the value itself.
            found.append((ENV_TEMPLATE, f"{key} has a value"))
            print(f"{ENV_TEMPLATE}: {key} has a value; secrets belong in .env", file=sys.stderr)
    if found:
        print(f"{len(found)} problem(s); see SPEC §12.7", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
