"""Research cutoff, holdout guard and walk-forward windows."""

from __future__ import annotations

import itertools
from datetime import date

import pytest

from walkforward.research.splits import (
    HoldoutError,
    Window,
    research_cutoff,
    resolve_end,
    walk_forward_windows,
)

TODAY = date(2026, 12, 15)


def test_research_cutoff() -> None:
    assert research_cutoff(TODAY, 6) == date(2026, 6, 15)
    assert research_cutoff(date(2026, 8, 31), 6) == date(2026, 2, 28)


def test_resolve_end() -> None:
    assert resolve_end(None, TODAY, 6) == (date(2026, 6, 15), False)
    assert resolve_end(date(2025, 1, 1), TODAY, 6) == (date(2025, 1, 1), False)
    with pytest.raises(HoldoutError, match="research cutoff"):
        resolve_end(date(2026, 7, 1), TODAY, 6)
    assert resolve_end(date(2026, 7, 1), TODAY, 6, include_holdout=True) == (date(2026, 7, 1), True)
    assert resolve_end(None, TODAY, 6, include_holdout=True) == (TODAY, True)


def test_walk_forward_windows() -> None:
    w = walk_forward_windows(date(2020, 1, 1), date(2021, 8, 15), 12, 3)
    assert w == [
        Window(date(2020, 1, 1), date(2020, 12, 31), date(2021, 1, 1), date(2021, 3, 31)),
        Window(date(2020, 4, 1), date(2021, 3, 31), date(2021, 4, 1), date(2021, 6, 30)),
        Window(date(2020, 7, 1), date(2021, 6, 30), date(2021, 7, 1), date(2021, 8, 15)),
    ]
    for a, b in itertools.pairwise(w):
        assert b.test_start > a.test_end  # test windows never overlap
    assert walk_forward_windows(date(2020, 1, 1), date(2020, 6, 1), 12, 3) == []
