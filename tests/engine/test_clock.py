"""Tests for the backtest clock."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from walkforward.engine.clock import Clock


def ns(*stamps: str) -> np.ndarray:
    return pd.DatetimeIndex(list(stamps), tz="UTC").as_unit("ns").asi8


def test_ticks_and_session_boundaries() -> None:
    clock = Clock(ns("2024-01-02 20:58", "2024-01-02 20:59", "2024-01-03 14:30"))
    ticks = list(clock)
    assert len(clock) == 3
    assert [t.session for t in ticks] == [date(2024, 1, 2), date(2024, 1, 2), date(2024, 1, 3)]
    assert [t.last_of_session for t in ticks] == [False, True, True]
    assert ticks[0].next_timestamp == ticks[1].timestamp
    assert ticks[2].next_timestamp is None
    assert ticks[2].next_session is None
    assert clock.sessions == [date(2024, 1, 2), date(2024, 1, 3)]


def test_rejects_unsorted_or_duplicate() -> None:
    with pytest.raises(ValueError, match="increasing"):
        Clock(ns("2024-01-03", "2024-01-02"))
    with pytest.raises(ValueError, match="increasing"):
        Clock(ns("2024-01-02", "2024-01-02"))
    assert len(Clock(np.array([], dtype=np.int64))) == 0
