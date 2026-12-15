"""Research period vs holdout (SPEC §9.4).

Everything after the research cutoff (today minus `research_cutoff_months`) is the holdout: only
the deterministic evaluator (milestone 6) may look at it. Backtests end at the cutoff by default;
a human can pass `--include-holdout`, and the run is then flagged in the registry and left off
the leaderboard. Walk-forward windows are also built here.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

import pandas as pd


class HoldoutError(ValueError):
    """A research run asked for data after the research cutoff."""


def research_cutoff(today: date, months: int) -> date:
    """The last date research may use: `months` calendar months before `today`."""
    return (pd.Timestamp(today) - pd.DateOffset(months=months)).date()


def resolve_end(
    end: date | None, today: date, months: int, include_holdout: bool = False
) -> tuple[date, bool]:
    """The run's end date and whether it reaches into the holdout."""
    cutoff = research_cutoff(today, months)
    resolved = end or (today if include_holdout else cutoff)
    if resolved > cutoff and not include_holdout:
        raise HoldoutError(
            f"end {resolved} is after the research cutoff {cutoff}: the last {months} months are the "
            "holdout (only the evaluator sees them). A human can pass --include-holdout."
        )
    return resolved, resolved > cutoff


@dataclass(frozen=True)
class Window:
    """One walk-forward step: choose on `[train_start, train_end]`, trade `[test_start, test_end]`."""

    train_start: date
    train_end: date
    test_start: date
    test_end: date


def walk_forward_windows(start: date, end: date, train_months: int, test_months: int) -> list[Window]:
    """Rolling windows: train `train_months`, test the next `test_months`, step by `test_months`.

    The last test window is cut at `end`. No window if the data can't cover one training period.
    """
    out: list[Window] = []
    t0 = pd.Timestamp(start)
    while True:
        test_start = t0 + pd.DateOffset(months=train_months)
        if test_start.date() > end:
            break
        test_end = min((test_start + pd.DateOffset(months=test_months)).date() - timedelta(days=1), end)
        out.append(Window(t0.date(), test_start.date() - timedelta(days=1), test_start.date(), test_end))
        t0 = t0 + pd.DateOffset(months=test_months)
    return out
