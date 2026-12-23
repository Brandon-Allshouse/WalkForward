"""Daily regime signals: hand-computed values and truncation (no lookahead)."""

from __future__ import annotations

import math
from datetime import date

import numpy as np
import pandas as pd
import pytest

from tests.engine.conftest import daily, minutes, sessions
from walkforward.features.regime_daily import (
    breadth,
    daily_closes,
    drawdown,
    lag_one_session,
    realized_vol,
    trailing_median,
    trailing_rank,
    trend_gap,
)
from walkforward.strategies.base import ADJ_FACTOR

D = sessions(date(2024, 1, 2), 6)


def series(values: list[float]) -> pd.Series:
    return pd.Series(values, index=pd.Index(D[: len(values)], name="session"), dtype=float)


def test_trend_gap_by_hand() -> None:
    out = trend_gap(series([10, 11, 12, 9]), 3)
    assert np.isnan(out.iloc[0])
    assert np.isnan(out.iloc[1])
    assert out.iloc[2] == pytest.approx(12 / 11 - 1)  # mean(10, 11, 12) = 11
    assert out.iloc[3] == pytest.approx(9 / 32 * 3 - 1)  # mean(11, 12, 9) = 32 / 3


def test_realized_vol_by_hand() -> None:
    out = realized_vol(series([100, 110, 99, 99]), 2, 252)
    r1, r2, r3 = math.log(1.1), math.log(0.9), 0.0
    assert np.isnan(out.iloc[1])  # only one return so far
    assert out.iloc[2] == pytest.approx(np.std([r1, r2], ddof=1) * math.sqrt(252))
    assert out.iloc[3] == pytest.approx(np.std([r2, r3], ddof=1) * math.sqrt(252))


def test_trailing_rank_by_hand() -> None:
    out = trailing_rank(series([3, 1, 2, 5, 4]), 3)
    assert np.isnan(out.iloc[1])
    assert out.iloc[2] == pytest.approx(2 / 3)  # [3, 1, 2]: 1 and 2 are <= 2
    assert out.iloc[3] == pytest.approx(1.0)  # [1, 2, 5]: the highest
    assert out.iloc[4] == pytest.approx(2 / 3)  # [2, 5, 4]


def test_trailing_rank_matches_pandas_exactly() -> None:
    """The array version gives the same bits as a rolling apply, with gaps, ties and short series."""
    rng = np.random.default_rng(4)
    x = pd.Series(np.round(rng.normal(0, 1, 400), 1), name="v")
    x[rng.choice(400, 5, replace=False)] = np.nan
    x[250] = np.inf
    for window in (2, 7, 60, 400, 401):
        slow = x.rolling(window, min_periods=window).apply(lambda a: float(np.mean(a <= a[-1])), raw=True)
        pd.testing.assert_series_equal(trailing_rank(x, window), slow, check_exact=True)


def test_trailing_median_by_hand() -> None:
    out = trailing_median(series([3, 1, 2, 8, np.nan, 4]), 3)
    assert np.isnan(out.iloc[1])
    assert out.iloc[2] == pytest.approx(2.0)  # [3, 1, 2]
    assert out.iloc[3] == pytest.approx(2.0)  # [1, 2, 8]
    assert np.isnan(out.iloc[4])  # a missing value in the window: unknown, not a 2-value median
    assert np.isnan(out.iloc[5])


def test_drawdown_by_hand() -> None:
    out = drawdown(series([100, 120, 90, 60]), 3)
    assert np.isnan(out.iloc[1])
    assert out.iloc[2] == pytest.approx(90 / 120 - 1)
    assert out.iloc[3] == pytest.approx(60 / 120 - 1)  # window [120, 90, 60]


def test_breadth_by_hand_and_members() -> None:
    closes = pd.DataFrame(
        {"A": [1, 2, 3], "B": [3, 2, 1], "C": [1, 1, 2]}, index=pd.Index(D[:3], name="session"), dtype=float
    )
    out = breadth(closes, 2, 1)
    assert np.isnan(out.iloc[0])  # no full window yet
    assert out.iloc[1] == pytest.approx(1 / 3)  # A up (2 > 1.5); B down; C equal (not above)
    assert out.iloc[2] == pytest.approx(2 / 3)
    assert np.isnan(breadth(closes, 2, 4).iloc[2])  # fewer than min_symbols count
    only_b = breadth(closes, 2, 1, members=lambda d: {"B"})
    assert only_b.iloc[2] == 0.0
    assert breadth(pd.DataFrame(dtype=float), 2, 1).empty


def test_lag_one_session() -> None:
    out = lag_one_session(series([1, 2, 3]))
    assert np.isnan(out.iloc[0])
    assert out.iloc[1] == 1
    assert out.iloc[2] == 2


def test_daily_closes_daily_and_minute_bars() -> None:
    bars = pd.concat([daily("A", D[:3], [10, 11, 12]), daily("B", D[1:3], [5, 6])])
    bars[ADJ_FACTOR] = 1.0
    bars.loc[bars.index.get_level_values("symbol") == "A", ADJ_FACTOR] = [0.5, 0.5, 1.0]
    wide = daily_closes(bars)
    assert list(wide.index) == D[:3]
    assert list(wide["A"]) == [5.0, 5.5, 12.0]  # adjusted
    assert np.isnan(wide["B"].iloc[0])
    assert wide["B"].iloc[2] == 6.0
    m = pd.concat([minutes("A", D[0], lambda i: 100 + i), minutes("A", D[1], 50.0)])
    wm = daily_closes(m)
    assert wm["A"].iloc[0] == 100 + 389  # the session's last minute bar
    assert wm["A"].iloc[1] == 50.0
    assert daily_closes(bars.iloc[:0]).empty


@pytest.mark.parametrize("cut", [3, 10, 20, 29])
def test_signals_are_causal(cut: int) -> None:
    """Every signal at a session uses that session and earlier ones only (truncation test)."""
    days = sessions(date(2024, 1, 2), 30)
    rng = np.random.default_rng(3)
    closes = pd.DataFrame(
        100 * np.exp(np.cumsum(rng.normal(0, 0.02, size=(30, 4)), axis=0)),
        index=pd.Index(days, name="session"),
        columns=list("ABCD"),
    )

    def all_signals(c: pd.DataFrame) -> pd.DataFrame:
        a = c["A"]
        return pd.DataFrame(
            {
                "trend": trend_gap(a, 5),
                "vol": realized_vol(a, 5, 252),
                "rank": trailing_rank(realized_vol(a, 5, 252), 4),
                "median": trailing_median(realized_vol(a, 5, 252), 4),
                "dd": drawdown(a, 10),
                "breadth": breadth(c, 5, 2),
                "lag": lag_one_session(a),
            }
        )

    full = all_signals(closes)
    part = all_signals(closes.iloc[: cut + 1])
    pd.testing.assert_frame_equal(part, full.iloc[: cut + 1])
