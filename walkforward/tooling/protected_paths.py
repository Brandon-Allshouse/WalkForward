"""Fail an agent PR that touches protected paths (SPEC §9.4).

The research agent may not change the engine, metrics, evaluator, live trading
code, promotion gates, their tests, secrets, live configs, CI config or its own
instructions. CI runs the copy of this file on the base branch (`.github/workflows/protected-paths.yml`) on
every PR from an `agent/` branch, and on every other PR that another account than the owner's opened or last
changed:

    python -m walkforward.tooling.protected_paths --base origin/main

It uses only the standard library, because CI runs it as a single file. Only a human can merge a PR that this
check fails.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from collections.abc import Iterable, Sequence

# Directory prefixes (ending in "/") and exact files the agent may not change.
PROTECTED: tuple[str, ...] = (
    # Engine, metrics, evaluator, live trading, promotion gates.
    "walkforward/engine/",
    "walkforward/research/metrics.py",
    "walkforward/research/deflated_sharpe.py",
    "walkforward/research/holding.py",
    "walkforward/research/evaluator.py",
    # How experiments are judged and counted: robustness verdicts, the trial registry, the
    # research/holdout cutoff and the runner that ties them together (milestone 3).
    "walkforward/research/robustness.py",
    "walkforward/research/placebo.py",
    "walkforward/research/registry.py",
    "walkforward/research/splits.py",
    "walkforward/research/runner.py",
    "walkforward/research/cli.py",  # who may register a main test, and that its entry is committed
    "walkforward/reports/",
    # The model shadows' forward record and how its ranking is computed.
    "walkforward/models/forward.py",
    "walkforward/models/train.py",
    # What trading costs (milestone 6): results are judged at these costs.
    "walkforward/costs/",
    "configs/costs/",
    "data/costs/",  # an approved cost table lies here
    "configs/long_holds.yaml",  # how long a research run may hold
    "configs/holdout_second_looks.yaml",  # who may look at the holdout again; only the owner signs
    "walkforward/config.py",  # defaults and checks of the costs, the gates and the portfolio limits
    # Which stocks a band run sees and what a holder loses when one disappears.
    "walkforward/data/endings.py",
    "configs/universe/",
    # What the features of older models gave at their training: the live check compares with it.
    "configs/features/checks/",
    # Which companies are kept for main tests and hidden from the agent.
    "walkforward/data/reserve.py",
    # Corrections of wrong vendor prices.
    "walkforward/data/close_fixes.py",
    "configs/daily_close_fixes.csv",
    "walkforward/data/added_actions.py",
    "walkforward/data/corporate_actions.py",  # which of the vendor's dividends count
    "configs/added_actions.yaml",
    "configs/dividend_corrections.yaml",
    "walkforward/live/",
    # Backups: they read everything, hold the password and delete old archives.
    "walkforward/backup/",
    # The agent's own launcher and guardrails, and these checks.
    "walkforward/agent/",
    "walkforward/tooling/",
    # Their tests.
    "tests/engine/",
    "tests/research/test_metrics.py",
    "tests/research/test_deflated_sharpe.py",
    "tests/research/test_holding.py",
    "tests/research/test_evaluator.py",
    "tests/research/test_robustness.py",
    "tests/research/test_placebo.py",
    "tests/research/test_registry.py",
    "tests/research/test_splits.py",
    "tests/research/test_runner.py",
    "tests/research/test_cli.py",
    "tests/reports/",
    "tests/models/test_forward.py",
    "tests/models/test_train.py",
    "tests/costs/",
    "tests/test_config.py",
    "tests/data/test_endings.py",
    "tests/data/test_reserve.py",
    "tests/data/test_close_fixes.py",
    "tests/data/test_added_actions.py",
    "tests/data/test_corporate_actions.py",
    "tests/live/",
    "tests/backup/",
    "tests/agent/",
    "tests/tooling/",
    # Secrets, live approval and live configs/limits.
    ".env",
    ".env.live",
    "live_approval.yaml",
    "configs/live/",
    "configs/system.yaml",
    # CI, build and dependency config (coverage threshold lives in pyproject).
    ".github/",
    ".pre-commit-config.yaml",
    "pyproject.toml",
    "uv.lock",
    "Dockerfile",
    "docker-compose.yml",
    # The agent's instructions, settings and budget.
    "agent/",
)


def is_protected(path: str) -> bool:
    """True if `path` (repo-relative, forward slashes) is protected, in any capitals: on Windows and macOS
    those are the same file."""
    path = path.removeprefix("./").lower()
    for rule in map(str.lower, PROTECTED):
        if rule.endswith("/"):
            if path.startswith(rule):
                return True
        elif path == rule:
            return True
    return False


def protected_changes(paths: Iterable[str]) -> list[str]:
    """Return the protected paths among `paths`, in input order."""
    return [p for p in paths if is_protected(p)]


def changed_paths(base: str) -> list[str]:
    """Paths changed between the merge base with `base` and HEAD (renames count as both sides)."""
    out = subprocess.run(
        ["git", "diff", "--name-only", "--no-renames", "-z", f"{base}...HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return [p for p in out.split("\0") if p]


def main(argv: Sequence[str] | None = None) -> int:
    """Check explicit paths, or the diff against `--base`. Returns an exit code."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", help="git ref to diff against, e.g. origin/main")
    parser.add_argument("paths", nargs="*", help="paths to check instead of a git diff")
    args = parser.parse_args(argv)
    if not args.paths and not args.base:
        parser.error("give --base or explicit paths")
    paths: list[str] = args.paths or changed_paths(args.base)
    hits = protected_changes(paths)
    for path in hits:
        print(f"protected path changed: {path}", file=sys.stderr)
    if hits:
        print(f"{len(hits)} protected path(s); a human must review and merge", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
