"""Tests for the strategy interface and context."""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from walkforward.data.calendar import MarketCalendar
from walkforward.engine.dataview import DataView
from walkforward.strategies.base import Context, Decision, Strategy


class Minimal(Strategy):
    def on_bar(self, ctx: Context, data: DataView) -> Decision:
        return None


def test_defaults() -> None:
    s = Minimal()
    assert s.horizon == "swing"
    assert not s.benchmark
    assert s.prepare(pd.DataFrame()) is None
    ctx = Context(MarketCalendar())
    s.on_start(ctx)
    s.on_end(ctx)


def test_abstract() -> None:
    with pytest.raises(TypeError):
        Strategy()  # type: ignore[abstract]


def test_context_helpers() -> None:
    ctx = Context(MarketCalendar(), positions={"SPY": 10.0})
    ctx.session = date(2024, 11, 29)  # half-day: closes 18:00 UTC
    ctx.timestamp = pd.Timestamp("2024-11-29 17:30", tz="UTC")
    assert ctx.minutes_to_close() == 30
    assert ctx.position("SPY") == 10.0
    assert ctx.position("QQQ") == 0.0
    ctx.log("hello")
    assert ctx.messages == ["2024-11-29T17:30:00+00:00 hello"]


# ---------------------------------------------------------------- helpers added in milestone 3
from walkforward.engine.orders import ExitReason, Order, OrderType, Side  # noqa: E402
from walkforward.strategies.base import (  # noqa: E402
    ADJ_FACTOR,
    HoldingTracker,
    NoParams,
    ParamStrategy,
    StrategyEnv,
    adjusted_close,
    bar_length,
    entry_order,
    exit_order,
    flatten_orders,
    session_of,
)

CAL = MarketCalendar()


def ctx_with(positions: dict[str, float] | None = None, orders: list[Order] | None = None) -> Context:
    c = Context(CAL, positions=positions or {}, open_orders=orders or [])
    c.equity = 100_000.0
    return c


def test_entry_and_exit_orders() -> None:
    c = ctx_with({"A": 5.0, "B": -3.0})
    o = entry_order(c, "X", 0.10, 99.0)
    assert o is not None
    assert (o.side, o.quantity) == (Side.BUY, 101.0)
    short = entry_order(c, "X", 0.10, 99.0, Side.SELL)
    assert short is not None
    assert short.side is Side.SELL
    assert entry_order(c, "X", 0.10, 0.0) is None
    assert entry_order(c, "X", 0.0, 10.0) is None
    assert entry_order(c, "X", 0.0001, 50.0) is None  # under one share
    a, b = exit_order(c, "A"), exit_order(c, "B")
    assert a is not None
    assert (a.side, a.quantity) == (Side.SELL, 5.0)
    assert b is not None
    assert (b.side, b.quantity) == (Side.BUY, 3.0)
    assert exit_order(c, "X") is None


def test_orders_for_cancel_and_flatten() -> None:
    stop = Order("A", Side.SELL, 5, OrderType.STOP, stop_price=1.0, id=1)
    forced = Order("A", Side.SELL, 5, reason=ExitReason.FORCED_HOLDING_LIMIT, id=2)
    pending_exit = Order("B", Side.BUY, 3, id=3)
    c = ctx_with({"A": 5.0, "B": -3.0}, [stop, forced, pending_exit])
    assert c.orders_for("A") == [stop]
    orders = flatten_orders(c)
    assert [(o.symbol, o.side, o.quantity) for o in orders] == [("A", Side.SELL, 5.0)]  # B already exiting
    assert c.cancel_requests == [1]  # the stop; never the forced exit
    c.cancel_requests.clear()
    c.cancel_all()
    assert c.cancel_requests == [1, 3]
    c.cancel_requests.clear()
    c.cancel_all("B")
    assert c.cancel_requests == [3]


def test_holding_tracker() -> None:
    t = HoldingTracker()
    c = ctx_with({"A": 1.0})
    c.session = date(2024, 1, 2)
    t.update(c)
    c.session = date(2024, 1, 5)
    assert t.sessions_held(c, "A") == 3
    assert t.sessions_held(c, "B") == 0
    c.positions = {}
    t.update(c)
    assert t.opened == {}


def test_bar_helpers() -> None:
    idx = pd.MultiIndex.from_tuples(
        [
            (pd.Timestamp("2024-01-02 14:30", tz="UTC"), "X"),
            (pd.Timestamp("2024-01-02 14:31", tz="UTC"), "X"),
            (pd.Timestamp("2024-01-02 14:32", tz="UTC"), "X"),
        ],
        names=["timestamp", "symbol"],
    )
    bars = pd.DataFrame({"close": [10.0, 11.0, 12.0]}, index=idx)
    assert bar_length(bars) == pd.Timedelta(minutes=1)
    assert bar_length(bars.iloc[:1]) == pd.Timedelta(days=1)
    assert adjusted_close(bars).tolist() == [10.0, 11.0, 12.0]
    bars[ADJ_FACTOR] = [0.5, 0.5, 1.0]
    assert adjusted_close(bars).tolist() == [5.0, 5.5, 12.0]
    assert set(session_of(bars)) == {date(2024, 1, 2)}


def test_param_strategy_validates_params() -> None:
    class P(ParamStrategy[NoParams]):
        def on_bar(self, ctx: Context, data: DataView) -> Decision:
            return None

    s = P.from_params({}, StrategyEnv(max_position_fraction=0.2))
    assert isinstance(s.p, NoParams)
    assert s.env.max_position_fraction == 0.2
    assert P(NoParams()).env.symbols == ()
    assert s.required_symbols() == []
    assert not P.needs_universe
    with pytest.raises(ValueError, match="extra"):
        P.from_params({"typo": 1})


def test_bar_length_prefers_the_known_bar_size() -> None:
    one = pd.DataFrame(
        {"close": [1.0]},
        index=pd.MultiIndex.from_tuples(
            [(pd.Timestamp("2027-01-04 14:30", tz="UTC"), "X")], names=["timestamp", "symbol"]
        ),
    )
    assert bar_length(one) == pd.Timedelta(days=1)  # one bar: unknown spacing
    assert bar_length(one, pd.Timedelta(minutes=1)) == pd.Timedelta(minutes=1)
