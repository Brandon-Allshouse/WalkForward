"""Triple-barrier labels on hand-built price paths."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from walkforward.labels.triple_barrier import triple_barrier


def grid(closes: list[float], sessions: list[int] | None = None) -> pd.DataFrame:
    idx = pd.date_range("2027-01-05 14:30", periods=len(closes), freq="1min", tz="UTC")
    return pd.DataFrame(
        {"open": closes, "close": closes, "session": sessions or [1] * len(closes)}, index=idx
    )


def test_up_down_and_time_limit() -> None:
    g = grid([100, 100, 101, 102, 99, 98, 100, 100, 100, 100])
    # From row 0: entry 100 (row 1's open); +1.5% hit at row 3 (102) before -1.5% at row 5 (98).
    # From row 3: entry 99 (row 4); 98 is -1.01%: no hit within 3 bars at 1.5% -> 0.
    # From row 2: entry 102; 99 is -2.9% -> -1.
    out = triple_barrier(g, np.array([0, 3, 2]), horizon=3, width=np.array([0.015, 0.015, 0.015]))
    assert list(out) == [1.0, 0.0, -1.0]


def test_session_end_missing_width_and_same_bar() -> None:
    g = grid([100, 100, 103, 100], sessions=[1, 1, 1, 2])
    out = triple_barrier(g, np.array([0, 2, 0]), horizon=5, width=np.array([0.02, 0.02, np.nan]))
    assert out[0] == 1.0  # path stops at the session's end (row 2)
    assert math.isnan(out[1])  # no next bar in the session
    assert math.isnan(out[2])  # no width
    assert all(np.isnan(triple_barrier(g, np.array([2]), 3, np.array([0.01]))))
    both = grid([100, 100, 90], sessions=[1, 1, 1])
    assert triple_barrier(both, np.array([0]), 2, np.array([0.05]))[0] == -1.0
