"""Family D against hand-computed values."""

from __future__ import annotations

import math
import statistics

import pytest

from tests.features.conftest import at, frame, price
from walkforward.features import mean_reversion as mr

F = frame()


def val(fn, k: int, m: int) -> float:  # type: ignore[no-untyped-def]
    return float(fn(F).iloc[at(F, k, m)])


def test_vwap_distance() -> None:
    vwap = 100 + 3 + 0.01 * 100 / 2  # equal volumes: the average close of minutes 0..100
    assert val(mr.vwap_dist, 3, 100) == pytest.approx(price(3, 100) / vwap - 1)


def test_bollinger_pct_b() -> None:
    window = [price(3, m) for m in range(41, 101)]
    mean, sd = statistics.mean(window), statistics.stdev(window)
    expected = (price(3, 100) - (mean - 2 * sd)) / (4 * sd)
    assert val(mr.bb_pct_60m, 3, 100) == pytest.approx(expected)
    assert math.isnan(val(mr.bb_pct_60m, 3, 58))


def test_z_20d() -> None:
    closes = [price(k, 389) for k in range(1, 21)]
    expected = (price(21, 10) - statistics.mean(closes)) / statistics.stdev(closes)
    assert val(mr.z_20d, 21, 10) == pytest.approx(expected)
