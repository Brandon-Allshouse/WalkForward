"""Family A against hand-computed values on the synthetic market (see conftest)."""

from __future__ import annotations

import math

import pytest

from tests.features.conftest import at, frame, price
from walkforward.features import price_action as pa

F = frame()


def val(fn, k: int, m: int) -> float:  # type: ignore[no-untyped-def]
    return float(fn(F).iloc[at(F, k, m)])


@pytest.mark.parametrize(("fn", "n"), [(pa.ret_5m, 5), (pa.ret_15m, 15), (pa.ret_30m, 30), (pa.ret_60m, 60)])
def test_window_returns(fn, n: int) -> None:  # type: ignore[no-untyped-def]
    assert val(fn, 3, 100) == pytest.approx(price(3, 100) / price(3, 100 - n) - 1)
    assert math.isnan(val(fn, 3, n - 1))  # would reach into the previous session
    assert val(fn, 3, n) == pytest.approx(price(3, n) / price(3, 0) - 1)


def test_session_and_overnight() -> None:
    assert val(pa.ret_session, 3, 100) == pytest.approx(price(3, 100) / price(3, 0) - 1)
    assert val(pa.gap, 3, 10) == pytest.approx(price(3, 0) / price(2, 389) - 1)
    assert math.isnan(val(pa.gap, 0, 10))  # no previous session
    assert val(pa.ret_prev_day, 3, 10) == pytest.approx(price(2, 389) / price(1, 389) - 1)
    assert math.isnan(val(pa.ret_prev_day, 1, 10))


def test_multi_day_returns() -> None:
    assert val(pa.ret_5d, 6, 10) == pytest.approx(price(6, 10) / price(1, 389) - 1)
    assert math.isnan(val(pa.ret_5d, 4, 10))
    assert val(pa.ret_20d, 21, 10) == pytest.approx(price(21, 10) / price(1, 389) - 1)


def test_range_and_body() -> None:
    # Range so far: low = first close - 0.02, high = current close + 0.02.
    assert val(pa.range_pos_session, 3, 100) == pytest.approx((1.00 + 0.02) / (1.00 + 0.04))
    # Last 15 minutes: start close at minute 85, range from minute 86's low to minute 100's high.
    assert val(pa.body_15m, 3, 100) == pytest.approx(0.15 / (0.14 + 0.04))
    assert math.isnan(val(pa.body_15m, 3, 14))
