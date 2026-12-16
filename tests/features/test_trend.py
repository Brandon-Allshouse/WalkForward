"""Family B against hand-computed values (linear prices: a perfect trend)."""

from __future__ import annotations

import math

import pytest

from tests.features.conftest import at, frame, price
from walkforward.features import trend

F = frame()


def val(fn, k: int, m: int) -> float:  # type: ignore[no-untyped-def]
    return float(fn(F).iloc[at(F, k, m)])


def test_ma_dist_60m() -> None:
    mean = 100 + 3 + 0.01 * (41 + 100) / 2
    assert val(trend.ma_dist_60m, 3, 100) == pytest.approx(price(3, 100) / mean - 1)
    assert math.isnan(val(trend.ma_dist_60m, 3, 58))


def test_regression_slope_and_r2() -> None:
    assert val(trend.slope_60m, 3, 100) == pytest.approx(0.01 * 60 / price(3, 100))
    assert val(trend.trend_r2_60m, 3, 100) == pytest.approx(1.0)
    assert math.isnan(val(trend.trend_r2_60m, 3, 58))


def test_daily_trend() -> None:
    mean_20 = 100 + 3.89 + sum(range(1, 21)) / 20  # sessions 1..20
    assert val(trend.ma_dist_20d, 21, 10) == pytest.approx(price(21, 10) / mean_20 - 1)
    assert val(trend.breakout_20d, 21, 10) == pytest.approx(price(21, 10) / price(20, 389) - 1)
    assert math.isnan(val(trend.ma_dist_20d, 19, 10))
