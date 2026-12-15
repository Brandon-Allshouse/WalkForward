"""Fail if git tracks any Claude/agent file or secret (SPEC §12.7).

`.gitignore` keeps these files out by default; this check catches anything that
was force-added or slipped in before the ignore rules existed. It runs as a
pre-commit hook and in CI:

    python -m walkforward.tooling.tracked_files
"""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Callable, Iterable, Sequence
from pathlib import PurePosixPath

# Exact file names that must never be tracked, wherever they appear.
_FORBIDDEN_NAMES = frozenset({"CLAUDE.local.md", ".mcp.json", ".env", "live_approval.yaml"})
# File suffixes for key material.
_FORBIDDEN_SUFFIXES = (".pem", ".key")
# Allowed despite matching a secret pattern.
_ALLOWED_NAMES = frozenset({".env.example"})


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
    if found:
        print(f"{len(found)} forbidden file(s); see SPEC §12.7", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
