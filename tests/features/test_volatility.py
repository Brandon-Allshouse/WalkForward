"""Family E against hand-computed values."""

from __future__ import annotations

import math
import statistics

import pytest

from tests.features.conftest import at, frame, price
from walkforward.features import volatility as vol

F = frame()
SCALE = math.sqrt(390)


def val(fn, k: int, m: int) -> float:  # type: ignore[no-untyped-def]
    return float(fn(F).iloc[at(F, k, m)])


def logret(k: int, m: int) -> float:
    return math.log(price(k, m) / price(k, m - 1))


def test_rv_30m_and_session() -> None:
    last30 = [logret(3, m) for m in range(71, 101)]
    assert val(vol.rv_30m, 3, 100) == pytest.approx(statistics.stdev(last30) * SCALE)
    assert math.isnan(val(vol.rv_30m, 3, 29))
    today = [logret(3, m) for m in range(1, 101)]
    assert val(vol.rv_session, 3, 100) == pytest.approx(statistics.stdev(today) * SCALE, rel=1e-6)
    assert math.isnan(val(vol.rv_session, 3, 4))


def test_rv_20d_and_ratio() -> None:
    daily = [math.log(price(k, 389) / price(k - 1, 389)) for k in range(1, 21)]
    rv20 = statistics.stdev(daily)
    assert val(vol.rv_20d, 21, 100) == pytest.approx(rv20)
    assert val(vol.vol_ratio, 21, 100) == pytest.approx(val(vol.rv_30m, 21, 100) / rv20)
    assert math.isnan(val(vol.rv_20d, 19, 100))


def test_parkinson() -> None:
    hl = [math.log((price(k, 389) + 0.02) / (price(k, 0) - 0.02)) ** 2 for k in range(1, 21)]
    expected = math.sqrt(statistics.mean(hl) / (4 * math.log(2)))
    assert val(vol.parkinson_20d, 21, 10) == pytest.approx(expected)
