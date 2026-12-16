"""Minute grid, session helpers, and the lookahead (truncation) test for every symbol feature."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from tests.features.conftest import CAL, SESSIONS, at, frame, noisy_bars, price, raw_bars
from walkforward.features.base import (
    Kind,
    SymbolFrame,
    daily_frame,
    in_session_shift,
    log,
    minute_grid,
    per_session,
    safe_div,
    session_first,
    sqrt,
)
from walkforward.features.registry import features_of


def test_minute_grid_fills_gaps_within_sessions_only() -> None:
    bars = raw_bars(SESSIONS[:2], skip={(0, 5), (1, 0), (1, 1)})
    grid = minute_grid(bars, CAL)
    assert len(grid) == 780
    row = grid.iloc[5]
    assert row["close"] == pytest.approx(price(0, 4))  # carried forward
    assert row["volume"] == 0
    assert row["open"] == pytest.approx(price(0, 4))
    assert row["stale_minutes"] == 1
    assert math.isnan(grid.iloc[390]["close"])  # never carried across sessions
    assert grid.iloc[392]["stale_minutes"] == 0
    assert list(grid["minute"].iloc[388:392]) == [388, 389, 0, 1]
    assert minute_grid(bars.iloc[:0], CAL).empty


def test_session_helpers() -> None:
    f = frame(SESSIONS[:3])
    shifted = in_session_shift(f, f.close, 2)
    assert math.isnan(shifted.iloc[at(f, 1, 1)])
    assert shifted.iloc[at(f, 1, 2)] == pytest.approx(price(1, 0))
    first = session_first(f, f.close.where(f.col("minute") >= 3))
    assert math.isnan(first.iloc[at(f, 1, 2)])  # causal: not known before minute 3
    assert first.iloc[at(f, 1, 10)] == pytest.approx(price(1, 3))
    table = pd.Series({int(f.session.iloc[0]): 7.0})
    assert per_session(f, table).iloc[5] == 7.0
    assert math.isnan(per_session(f, table).iloc[400])
    assert math.isnan(safe_div(pd.Series([1.0]), pd.Series([0.0])).iloc[0])
    assert log(pd.Series([math.e])).iloc[0] == pytest.approx(1.0)
    assert sqrt(pd.Series([4.0])).iloc[0] == pytest.approx(2.0)
    assert f.prior_close(1).iloc[at(f, 2, 0)] == pytest.approx(price(1, 389))
    assert len(f) == 1170
    assert f.cached("x", lambda: pd.Series([1.0])) is f.cached("x", lambda: pd.Series([2.0]))


def test_daily_frame_adds_session() -> None:
    idx = pd.DatetimeIndex([pd.Timestamp("2027-01-05 05:00", tz="UTC")])
    out = daily_frame(pd.DataFrame({"close": [1.0]}, index=idx))
    assert out["session"].iloc[0] == SESSIONS[1].toordinal()


INTRADAY = [f for f in features_of(Kind.INTRADAY) if f.symbol_fn is not None]


@pytest.mark.parametrize("feature", INTRADAY, ids=lambda f: f.name)
def test_no_lookahead_truncation(feature) -> None:  # type: ignore[no-untyped-def]
    """Recomputing on data cut at an arbitrary minute gives identical values up to the cut (§13)."""
    bars = noisy_bars(sessions=34)
    full = feature.symbol_fn(SymbolFrame(minute_grid(bars, CAL), Kind.INTRADAY))
    for cut in (len(bars) * 4 // 5 + 37, len(bars) - 200):
        part = bars.iloc[:cut]
        values = feature.symbol_fn(SymbolFrame(minute_grid(part, CAL), Kind.INTRADAY))
        last = part.index[-1]
        a = values[values.index <= last]
        b = full[full.index <= last]
        assert np.allclose(a.to_numpy(float), b.to_numpy(float), equal_nan=True, rtol=1e-9, atol=1e-12), (
            feature.name
        )
        assert a.notna().any(), f"{feature.name} is all NaN"
