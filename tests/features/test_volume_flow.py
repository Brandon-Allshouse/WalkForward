"""Family F against hand-computed values."""

from __future__ import annotations

import math
import statistics

import pytest

from tests.features.conftest import at, frame, price
from walkforward.features import volume_flow as vf

F = frame()


def val(fn, k: int, m: int, f=F) -> float:  # type: ignore[no-untyped-def]
    return float(fn(f).iloc[at(f, k, m)])


def cum_dvol(k: int, m: int) -> float:
    return sum(price(k, j) * 1000 for j in range(m + 1))


def test_relative_dollar_volume_by_time_of_day() -> None:
    usual = statistics.mean(cum_dvol(k, 100) for k in range(1, 21))
    assert val(vf.rel_dvol_tod, 21, 100) == pytest.approx(cum_dvol(21, 100) / usual)
    assert math.isnan(val(vf.rel_dvol_tod, 3, 100))  # fewer than 5 earlier sessions


def test_last_15_minutes_share() -> None:
    last = sum(price(3, j) for j in range(86, 101))
    assert val(vf.dvol_15m_share, 3, 100) == pytest.approx(last / sum(price(3, j) for j in range(101)))


def test_trade_size_and_liquidity() -> None:
    assert val(vf.trade_size_rel, 10, 100) == pytest.approx(1.0)  # always 100 shares per trade
    daily = [sum(price(k, j) * 1000 for j in range(390)) for k in range(1, 21)]
    assert val(vf.log_dvol_20d, 21, 10) == pytest.approx(math.log(statistics.mean(daily)))


def test_stale_minutes() -> None:
    sparse = frame(skip={(3, 50), (3, 51), (4, 0)})
    assert val(vf.stale_minutes, 3, 49, sparse) == 0
    assert val(vf.stale_minutes, 3, 51, sparse) == 2
    assert val(vf.stale_minutes, 3, 52, sparse) == 0
    assert math.isnan(val(vf.stale_minutes, 4, 0, sparse))  # no trade yet this session
