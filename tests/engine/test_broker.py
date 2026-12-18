"""Tests for the simulated broker's fill rules."""

from __future__ import annotations

import pandas as pd
import pytest

from walkforward.config import CostConfig
from walkforward.engine.broker import SimBroker
from walkforward.engine.costs import DefaultCostModel
from walkforward.engine.dataview import Bar
from walkforward.engine.orders import Order, OrderStatus, OrderType, Side, TimeInForce

T0 = pd.Timestamp("2024-01-02 14:30", tz="UTC")
T1 = pd.Timestamp("2024-01-02 14:31", tz="UTC")
T2 = pd.Timestamp("2024-01-02 14:32", tz="UTC")
FREE = DefaultCostModel(CostConfig(half_spread_bps=0.0))


def bar(o: float, h: float, lo: float, c: float, v: float = 1e6, t: pd.Timestamp = T1, s: str = "X") -> Bar:
    return Bar(s, t, o, h, lo, c, v, c, 1.0)


def status(order: Order) -> OrderStatus:
    """Read the status through a call so type narrowing doesn't assume it can't change."""
    return order.status


def broker(
    cost: DefaultCostModel = FREE, rate: float = 1.0, whole: bool = True, short: bool = True
) -> SimBroker:
    """Fill-rule tests allow shorts so sells don't need a position; the no-short guard has its own tests."""
    return SimBroker(cost, rate, whole_shares=whole, allow_short=short)


def test_never_fills_on_the_bar_it_was_submitted() -> None:
    b = broker()
    b.submit(Order("X", Side.BUY, 10), T1)
    assert b.process([bar(10, 11, 9, 10, t=T1)], 1e6) == []
    fills = b.process([bar(10.5, 11, 9, 10, t=T2)], 1e6)
    assert [(f.quantity, f.price) for f in fills] == [(10, 10.5)]


def test_market_fill_includes_costs() -> None:
    b = broker(DefaultCostModel())
    b.submit(Order("X", Side.BUY, 100), T0)
    (f,) = b.process([bar(100.0, 101, 99, 100)], 1e6)
    assert f.reference_price == 100.0
    assert f.price == pytest.approx(100.04)
    assert f.slippage_cost == pytest.approx(4.0)


@pytest.mark.parametrize(
    ("side", "limit", "bar_ohlc", "expected"),
    [
        (Side.BUY, 9.5, (10, 10.2, 9.5, 10), None),  # touched, not traded through
        (Side.BUY, 9.5, (10, 10.2, 9.4, 10), 9.5),  # through: filled at the limit
        (Side.BUY, 9.5, (9.0, 9.6, 8.9, 9.2), 9.0),  # opened below: filled at the open (better)
        (Side.SELL, 10.5, (10, 10.5, 9.8, 10), None),
        (Side.SELL, 10.5, (10, 10.6, 9.8, 10), 10.5),
        (Side.SELL, 10.5, (11, 11.2, 10.9, 11), 11.0),
    ],
)
def test_limit_orders_need_trade_through(
    side: Side, limit: float, bar_ohlc: tuple[float, float, float, float], expected: float | None
) -> None:
    b = broker()
    b.submit(Order("X", side, 5, OrderType.LIMIT, limit_price=limit), T0)
    fills = b.process([bar(*bar_ohlc)], 1e6)
    assert [f.price for f in fills] == ([] if expected is None else [expected])


def test_limit_never_fills_worse_than_limit_even_with_costs() -> None:
    b = broker(DefaultCostModel())
    b.submit(Order("X", Side.BUY, 5, OrderType.LIMIT, limit_price=9.5), T0)
    (f,) = b.process([bar(10, 10.2, 9.4, 10)], 1e6)
    assert f.price == 9.5
    assert f.slippage_cost == 0.0


@pytest.mark.parametrize(
    ("side", "stop", "bar_ohlc", "expected"),
    [
        (Side.BUY, 10.5, (10, 10.4, 9.9, 10), None),
        (Side.BUY, 10.5, (10, 10.6, 9.9, 10.5), 10.5),
        (Side.BUY, 10.5, (11, 11.1, 10.9, 11), 11.0),  # gapped through: worse of open and stop
        (Side.SELL, 9.5, (10, 10.1, 9.6, 10), None),
        (Side.SELL, 9.5, (10, 10.1, 9.4, 9.6), 9.5),
        (Side.SELL, 9.5, (9.0, 9.1, 8.9, 9.0), 9.0),
    ],
)
def test_stops(
    side: Side, stop: float, bar_ohlc: tuple[float, float, float, float], expected: float | None
) -> None:
    b = broker()
    b.submit(Order("X", side, 5, OrderType.STOP, stop_price=stop), T0)
    fills = b.process([bar(*bar_ohlc)], 1e6)
    assert [f.price for f in fills] == ([] if expected is None else [expected])


def test_partial_fills_capped_by_participation() -> None:
    b = broker(rate=0.1)
    o = b.submit(Order("X", Side.BUY, 250), T0)
    (f1,) = b.process([bar(10, 10, 10, 10, v=1000, t=T1)], 1e6)
    assert f1.quantity == 100
    assert status(o) is OrderStatus.PARTIALLY_FILLED
    (f2,) = b.process([bar(10, 10, 10, 10, v=1000, t=T2)], 1e6)
    (f3,) = b.process([bar(10, 10, 10, 10, v=1000, t=T2 + pd.Timedelta(minutes=1))], 1e6)
    assert (f2.quantity, f3.quantity) == (100, 50)
    assert status(o) is OrderStatus.FILLED


def test_no_fill_without_volume_or_bar() -> None:
    b = broker(rate=0.1)
    b.submit(Order("X", Side.BUY, 5), T0)
    assert b.process([bar(10, 10, 10, 10, v=0)], 1e6) == []  # halted
    assert b.process([bar(10, 10, 10, 10, s="Y")], 1e6) == []  # no bar for X
    assert b.process([bar(10, 10, 10, 10, v=5)], 1e6) == []  # 10% of 5 shares rounds to 0
    assert broker(rate=0.1, whole=False).submit(Order("X", Side.BUY, 5), T0).status is OrderStatus.NEW
    frac = broker(rate=0.1, whole=False)
    frac.submit(Order("X", Side.BUY, 5), T0)
    (f,) = frac.process([bar(10, 10, 10, 10, v=5)], 1e6)
    assert f.quantity == pytest.approx(0.5)


def test_buys_limited_by_cash_and_sells_go_first() -> None:
    b = broker(short=False)
    b.submit(Order("X", Side.BUY, 100), T0)
    b.submit(Order("Y", Side.SELL, 50), T0)
    fills = b.process([bar(10, 10, 10, 10), bar(10, 10, 10, 10, s="Y")], 600.0, {"Y": 50})
    assert [(f.symbol, f.quantity) for f in fills] == [("Y", 50), ("X", 100)]  # 600 + 500 = 1100 >= 1000
    b2 = broker()
    b2.submit(Order("X", Side.BUY, 100), T0)
    (f,) = b2.process([bar(10, 10, 10, 10)], 555.0)
    assert f.quantity == 55
    b3 = broker()
    b3.submit(Order("X", Side.BUY, 100), T0)
    assert b3.process([bar(10, 10, 10, 10)], 5.0) == []


def test_day_orders_expire_gtc_persist_and_cancel() -> None:
    b = broker()
    day = b.submit(Order("X", Side.BUY, 1, OrderType.LIMIT, limit_price=1.0), T0)
    gtc = b.submit(Order("X", Side.BUY, 1, OrderType.LIMIT, limit_price=1.0, tif=TimeInForce.GTC), T0)
    late = b.submit(Order("X", Side.BUY, 1, OrderType.LIMIT, limit_price=1.0), T1)
    assert b.expire_day_orders(T1) == 1  # submitted on the last bar: kept for next session
    assert status(day) is OrderStatus.EXPIRED
    assert status(late) is OrderStatus.NEW
    assert status(gtc) is OrderStatus.NEW
    b.cancel(gtc.id)
    b.cancel(gtc.id)  # idempotent
    assert status(gtc) is OrderStatus.CANCELLED
    assert b.cancel_all("X") == 1
    assert b.open_orders() == []


def test_validation() -> None:
    with pytest.raises(ValueError, match="participation_rate"):
        SimBroker(FREE, 0.0)
    b = broker()
    o = b.submit(Order("X", Side.BUY, 1), T0)
    with pytest.raises(ValueError, match="already submitted"):
        b.submit(o, T0)


def test_sells_never_overshoot_into_a_short_when_shorting_is_off() -> None:
    b = broker(short=False)
    first = b.submit(Order("X", Side.SELL, 30), T0)
    second = b.submit(Order("X", Side.SELL, 30), T0)
    fills = b.process([bar(10, 10, 10, 10)], 0.0, {"X": 40})
    assert [f.quantity for f in fills] == [30, 10]
    assert status(first) is OrderStatus.FILLED
    assert status(second) is OrderStatus.PARTIALLY_FILLED
    assert b.process([bar(10, 10, 10, 10, t=T2)], 0.0, {"X": 0}) == []
    assert status(second) is OrderStatus.CANCELLED
    assert second.note == "nothing left to sell (shorting off)"


def test_shorting_allowed() -> None:
    b = SimBroker(FREE, 1.0, allow_short=True)
    b.submit(Order("X", Side.SELL, 30), T0)
    (f,) = b.process([bar(10, 10, 10, 10)], 0.0)
    assert f.quantity == 30


def test_one_venue_bars_fill_against_the_market_volume() -> None:
    """IEX minute bars carry a few % of the market's volume: with `market_volume` set, fills and the
    participation cost use it (hand-computed: 100 shares of a 1,000-share IEX bar = 10% participation,
    but 0.25% of the 40,000-share market)."""
    venue = Bar("X", T1, 10, 10, 10, 10, 1000, 10, 1.0)
    market = Bar("X", T1, 10, 10, 10, 10, 1000, 10, 1.0, market_volume=40_000)
    assert (venue.liquidity, market.liquidity) == (1000, 40_000)
    assert Bar("X", T1, 10, 10, 10, 10, 1000, 10, 1.0, market_volume=float("nan")).liquidity == 1000

    capped = broker(rate=0.05)
    capped.submit(Order("X", Side.BUY, 100), T0)
    assert [f.quantity for f in capped.process([venue], 1e6)] == [50]  # 5% of the IEX bar only
    full = broker(rate=0.05)
    full.submit(Order("X", Side.BUY, 100), T0)
    assert [f.quantity for f in full.process([market], 1e6)] == [100]

    cost = DefaultCostModel(
        CostConfig(half_spread_bps=4.0, participation_threshold=0.01, participation_penalty_bps=5.0)
    )
    on_venue = broker(cost)
    on_venue.submit(Order("X", Side.BUY, 100), T0)
    (f1,) = on_venue.process([venue], 1e6)
    assert f1.slippage_cost == pytest.approx(100 * 10 * (4 + 5 * 9) / 1e4)  # 10% - 1% = 9 points over
    on_market = broker(cost)
    on_market.submit(Order("X", Side.BUY, 100), T0)
    (f2,) = on_market.process([market], 1e6)
    assert f2.slippage_cost == pytest.approx(100 * 10 * 4 / 1e4)  # under the threshold: the spread only
