"""Docker's health check of runner, collector and retrainer (SPEC §8.2): is the heartbeat file fresh?

    python -m walkforward.monitoring.health [--name collector] [--max-age 180]

It runs every minute in each service, so it imports only the standard library: no pandas, no config, no CLI
(`wf paper health` gives the same verdict through `check`, but loads the whole program first).
Exit code 0 if the heartbeat is fresh, 1 if it is missing, unreadable, too old or over 60 s in the future.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from walkforward.monitoring.heartbeat import MAX_FUTURE_SECONDS, heartbeat_age_seconds

MAX_AGE_SECONDS = 180.0
LOGS_DIR = Path("logs")  # `paper.logs_dir` in configs/system.yaml, which a test compares


def check(logs_dir: Path, name: str, now: datetime, max_age_seconds: float) -> tuple[bool, str]:
    """Whether the heartbeat of service `name` is fresh, and the line to print."""
    try:
        age = heartbeat_age_seconds(logs_dir / "heartbeat" / f"{name}.json", now)
    except (TypeError, ValueError):  # JSON, but without a usable time
        return False, "unhealthy: heartbeat unreadable"
    if age is None:
        return False, "unhealthy: heartbeat missing"
    if age < -MAX_FUTURE_SECONDS:
        return False, f"unhealthy: heartbeat {-age:.0f} s in the future"
    if age > max_age_seconds:
        return False, f"unhealthy: heartbeat {age:.0f} s old"
    return True, f"healthy: heartbeat {age:.0f} s old"


def main(argv: Sequence[str] | None = None, now: datetime | None = None) -> int:
    parser = argparse.ArgumentParser(description="Exit 0 if a service's heartbeat is fresh, 1 otherwise.")
    parser.add_argument("--max-age", type=float, default=MAX_AGE_SECONDS, help="seconds (default: 180)")
    parser.add_argument("--name", default="runner", help="runner (default), collector or retrainer")
    parser.add_argument("--logs-dir", type=Path, default=LOGS_DIR, help="default: logs")
    args = parser.parse_args(argv)
    healthy, line = check(args.logs_dir, args.name, now or datetime.now(UTC), args.max_age)
    print(line, file=sys.stdout if healthy else sys.stderr)
    return 0 if healthy else 1


if __name__ == "__main__":
    sys.exit(main())
