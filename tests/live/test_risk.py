"""Pre-trade risk: each rule vetoes, reducing orders pass, hand-computed limits."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from tests.engine.conftest import Scripted, daily, sessions
from walkforward.config import PortfolioConfig, RiskLimits
from walkforward.engine.backtest import Backtest
from walkforward.engine.dataview import DataView
from walkforward.engine.orders import Order, OrderType, Side, TimeInForce
from walkforward.live.brokers.base import LiveOrderKind, LiveTif, OrderState
from walkforward.live.oms import OrderIntent, StoredOrder
from walkforward.live.risk import RiskContext, RiskManager
from walkforward.strategies.base import Context, Decision

NOW = datetime(2027, 1, 4, 15, 0, tzinfo=UTC)
LIMITS = RiskLimits(
    max_position_fraction=0.10,
    max_order_value=15_000,
    max_orders_per_minute=3,
    max_gross_exposure=1.0,
    price_collar=0.02,
    max_daily_loss=0.03,
)


def intent(
    symbol: str = "A", side: Side = Side.BUY, qty: float = 50, limit: float | None = 100.0
) -> OrderIntent:
    kind = LiveOrderKind.LIMIT if limit else LiveOrderKind.MARKET
    return OrderIntent(date(2027, 1, 4), NOW, symbol, side, qty, kind, LiveTif.DAY, 100.0, limit)


def working(
    symbol: str, side: Side, qty: float, limit: float = 100.0, state: OrderState = OrderState.ACCEPTED
) -> StoredOrder:
    return StoredOrder(
        f"wf-{symbol}{side}", "s", "v", date(2027, 1, 4), NOW, symbol, side, qty, LiveOrderKind.LIMIT,
        LiveTif.DAY, limit, None, 100.0, "strategy", state, "b", 0.0, None, "",
    )  # fmt: skip


def ctx(
    positions: dict[str, float] | None = None,
    orders: list[StoredOrder] | None = None,
    equity: float = 100_000,
    buying_power: float = 100_000,
    prices: dict[str, float] | None = None,
    untradable: frozenset[str] = frozenset(),
) -> RiskContext:
    return RiskContext(
        equity=equity,
        buying_power=buying_power,
        positions=positions or {},
        prices=prices or {"A": 100.0, "B": 100.0, "C": 100.0},
        open_orders=orders or [],
        tradable=lambda s: s not in untradable,
    )


def rule(intent_: OrderIntent, context: RiskContext, rm: RiskManager | None = None) -> str | None:
    veto = (rm or RiskManager(LIMITS)).check(intent_, context, NOW)
    return None if veto is None else veto.rule


def test_ok_order_passes() -> None:
    assert rule(intent(), ctx()) is None  # 50 x 100 = 5% of equity


@pytest.mark.parametrize(
    ("order", "context", "expected"),
    [
        (intent(), ctx(untradable=frozenset({"A"})), "not_tradable"),
        (intent(symbol="Z"), ctx(), "no_price"),
        (intent(limit=102.5), ctx(), "price_collar"),
        (intent(limit=97.9), ctx(), "price_collar"),
        (intent(side=Side.SELL, qty=10), ctx(), "short"),
        (intent(limit=None), ctx(), "market_order"),
        (intent(qty=200, limit=100.0), ctx(equity=1e7, buying_power=1e7), "order_value"),
        (intent(qty=60), ctx({"A": 50}), "position"),  # 110 shares = 11%
        (intent(qty=40), ctx(orders=[working("A", Side.BUY, 80)]), "position"),  # pending counts
        (intent(qty=60), ctx({"B": 950}), "gross"),  # 95% + 6% > 1x
        (intent(qty=60), ctx({"B": 900}, orders=[working("C", Side.BUY, 50)]), "gross"),
        (intent(qty=60), ctx(buying_power=5_000), "buying_power"),
        (
            intent(qty=30),
            ctx(buying_power=5_000, orders=[working("B", Side.BUY, 25, state=OrderState.SUBMITTED)]),
            "buying_power",
        ),
    ],
)
def test_vetoes(order: OrderIntent, context: RiskContext, expected: str) -> None:
    assert rule(order, context) == expected


@pytest.mark.parametrize("state", [OrderState.ACCEPTED, OrderState.PARTIALLY_FILLED])
def test_purchases_the_broker_has_confirmed_are_already_in_its_buying_power(state: OrderState) -> None:
    """Counted a second time they refused half of a basket. The gross limit still counts them."""
    order = working("B", Side.BUY, 25, state=state)
    assert rule(intent(qty=30), ctx(buying_power=3_000, orders=[order])) is None
    assert rule(intent(qty=30), ctx(buying_power=2_999, orders=[order])) == "buying_power"
    assert rule(intent(qty=60), ctx({"C": 920}, orders=[order], buying_power=1e6)) == "gross"


def test_a_sale_without_an_answer_neither_takes_nor_gives_buying_power() -> None:
    sale = working("B", Side.SELL, 25, state=OrderState.SUBMITTED)
    assert rule(intent(qty=30), ctx({"B": 25}, orders=[sale], buying_power=3_000)) is None
    assert rule(intent(qty=30), ctx({"B": 25}, orders=[sale], buying_power=2_999)) == "buying_power"


def test_gross_edge_is_allowed() -> None:
    assert rule(intent(qty=50), ctx({"B": 950})) is None  # exactly 1.0x


def test_reducing_orders_skip_exposure_limits() -> None:
    # Over every limit already, but selling reduces: allowed (even as a market order).
    big = ctx({"A": 5_000}, equity=10_000, buying_power=0)
    assert rule(intent(side=Side.SELL, qty=5_000, limit=None), big) is None
    # A pending sell already covers the position: a second sell would go short.
    assert (
        rule(intent(side=Side.SELL, qty=10), ctx({"A": 10}, orders=[working("A", Side.SELL, 10)])) == "short"
    )
    # Selling into a pending buy reduces the net exposure: allowed.
    assert rule(intent(side=Side.SELL, qty=10), ctx({"A": 10}, orders=[working("A", Side.BUY, 50)])) is None


def test_a_blocked_account_gets_no_entries_but_exits() -> None:
    assert rule(intent(), replace(ctx(), blocked=True)) == "no_entries"
    assert rule(intent(side=Side.SELL, qty=10), replace(ctx({"A": 10}), blocked=True)) is None


def test_no_entries_blocks_only_what_adds_exposure() -> None:
    rm = RiskManager(LIMITS)
    rm.no_entries = "the cost table is broken"
    assert rule(intent(), ctx(), rm) == "no_entries"
    assert rule(intent(qty=1), ctx({"A": 10}), rm) == "no_entries"
    assert rule(intent(side=Side.SELL, qty=10), ctx({"A": 10}), rm) is None
    assert rule(intent(side=Side.SELL, qty=10, limit=None), ctx({"A": 10}), rm) is None
    assert rule(intent(qty=10), ctx({"A": -10}), rm) is None  # buying back a short
    flip = intent(side=Side.SELL, qty=15)
    long = replace(ctx({"A": 10}), shorting_enabled=True)
    assert rule(flip, long, rm) == "no_entries"  # closes 10 and opens 5
    assert rule(flip, long) is None  # allowed without the ban, as before
    assert rule(intent(side=Side.SELL, qty=10), long, rm) is None


def test_pending_sells_on_other_symbols_do_not_add_gross() -> None:
    assert rule(intent(qty=50), ctx({"B": 950}, orders=[working("B", Side.SELL, 100)])) is None


NET = LIMITS.model_copy(update={"net_pending_sells": True})


def test_rebalance_buy_is_vetoed_before_its_sells_fill_by_default() -> None:
    """Fully invested (B: 1,000 x $100 = 1.0x) with a working sell of 500 B for today: buying $5k of A
    counts all of B, 1.05x > 1.0x, so it is vetoed (today's paper behaviour)."""
    sell_b = working("B", Side.SELL, 500)
    assert rule(intent(qty=50), ctx({"B": 1_000}, orders=[sell_b])) == "gross"
    assert "net_pending_sells" not in LIMITS.model_dump()  # off: left out of dumps (hashes unchanged)


def test_net_pending_sells_counts_todays_working_sells_as_filled() -> None:
    rm = RiskManager(NET)
    sell_b = working("B", Side.SELL, 500)
    assert rule(intent(qty=50), ctx({"B": 1_000}, orders=[sell_b]), rm) is None  # 0.5x + 0.05x
    assert rule(intent(qty=110), ctx({"B": 1_000}, orders=[sell_b]), rm) == "position"  # 11%: others stay
    # Edge: B 500 left + A 500 = exactly 1.0x passes; one more share does not.
    big = NET.model_copy(update={"max_position_fraction": 1.0, "max_order_value": 1e9})
    rm_big = RiskManager(big)
    assert rule(intent(qty=500), ctx({"B": 1_000}, orders=[sell_b]), rm_big) is None
    assert rule(intent(qty=501), ctx({"B": 1_000}, orders=[sell_b]), rm_big) == "gross"
    # A sell for another session does not count; nor does more than is held (never below flat).
    yesterday = replace(sell_b, session=date(2027, 1, 1))
    assert rule(intent(qty=50), ctx({"B": 1_000}, orders=[yesterday]), rm) == "gross"
    oversold = working("B", Side.SELL, 1_500)
    assert rule(intent(qty=500), ctx({"B": 1_000}, orders=[oversold]), rm_big) is None


def test_net_pending_sells_leaves_shorts_alone() -> None:
    """A working sell on a short adds exposure: still counted (shorting enabled)."""
    c = ctx({"B": -900}, orders=[working("B", Side.SELL, 50)])
    c = RiskContext(c.equity, c.buying_power, c.positions, c.prices, c.open_orders, c.tradable, True)
    assert rule(intent(qty=60), c, RiskManager(NET)) == "gross"  # 900 + 50 + 60 shares x $100 > $100k


def test_shorting_enabled_allows_short() -> None:
    c = ctx()
    c = RiskContext(c.equity, c.buying_power, c.positions, c.prices, c.open_orders, c.tradable, True)
    assert rule(intent(side=Side.SELL, qty=10), c) is None


def test_order_rate_window() -> None:
    rm = RiskManager(LIMITS)
    for i in range(3):
        rm.record_sent(NOW - timedelta(seconds=50 - i))
    assert rule(intent(), ctx(), rm) == "order_rate"
    rm2 = RiskManager(LIMITS)
    for _ in range(3):
        rm2.record_sent(NOW - timedelta(seconds=61))
    assert rule(intent(), ctx(), rm2) is None  # old sends drop out of the window


def test_all_violations_are_listed() -> None:
    rm = RiskManager(LIMITS)
    rules = [v.rule for v in rm._violations(intent(symbol="Z"), ctx(untradable=frozenset({"Z"})), NOW)]
    assert rules == ["not_tradable", "no_price"]  # stops at no price: nothing else can be checked
    rules = [v.rule for v in rm._violations(intent(qty=200, limit=None), ctx(buying_power=1_000), NOW)]
    assert rules == ["market_order", "order_value", "position", "buying_power"]


# ---------------------------------------------------------------- the backtest's `gross_counts_pending`
@pytest.mark.parametrize("seed", range(60))
def test_the_backtest_option_refuses_what_paper_refuses(seed: int) -> None:
    """The same holdings, working orders, equity, prices and list of orders, in the same order: the backtest
    with `gross_counts_pending` accepts exactly the orders that this module lets through."""
    rng = np.random.default_rng(seed)
    names = list("ABCDEFGHIJKL")
    price = {s: round(float(rng.uniform(5, 400)), 2) for s in names}
    days = sessions(date(2024, 1, 2), 5)
    seen: dict[str, object] = {}

    def lots(low: float, high: float) -> dict[str, float]:
        return {s: float(int(100_000 * rng.uniform(low, high) / price[s])) for s in names}

    def script(ctx: Context, data: DataView) -> Decision:
        if ctx.session == days[0]:
            some = rng.choice(names, 7, replace=False)
            size = lots(0.02, 0.15)
            return [Order(s, Side.BUY, size[s]) for s in some[:5]] + [
                Order(s, Side.BUY, size[s], OrderType.LIMIT, limit_price=price[s] / 2, tif=TimeInForce.GTC)
                for s in some[4:]  # these wait; the fifth name is bought and waits too
            ]
        if ctx.session == days[1]:  # sales that wait: selling such a name again would go short
            return [
                Order(s, Side.SELL, q, OrderType.LIMIT, limit_price=price[s] * 2, tif=TimeInForce.GTC)
                for s, q in ctx.positions.items()
                if q > 0 and rng.random() < 0.4
            ]
        if ctx.session != days[2]:
            return None
        size = lots(0.02, 0.2)
        wanted = []
        for s in rng.permutation(names):
            held = ctx.position(s)
            sell = held > 0 and rng.random() < 0.6
            wanted.append((str(s), Side.SELL, held) if sell else (str(s), Side.BUY, size[s]))
        seen.update(
            positions=dict(ctx.positions), working=list(ctx.open_orders), equity=ctx.equity, orders=wanted
        )
        return [Order(*o) for o in wanted]

    limit = {"max_position_fraction": 0.2, "max_gross_exposure": 0.9}
    bars = pd.concat([daily(s, days, [p] * len(days)) for s, p in price.items()])
    result = Backtest(
        Scripted(script), bars, portfolio=PortfolioConfig(gross_counts_pending=True, **limit)
    ).run()
    at = bars.index.get_level_values("timestamp").unique()[2]
    backtest = [(o.symbol, o.side, o.quantity) for o in result.orders if o.submitted_at == at]

    rm = RiskManager(RiskLimits(max_order_value=1e9, max_orders_per_minute=1000, price_collar=0.05, **limit))
    open_ = [working(o.symbol, o.side, o.remaining, price[o.symbol] / 2) for o in seen["working"]]  # type: ignore[attr-defined]
    paper, rules = [], set()
    for symbol, side, qty in seen["orders"]:  # type: ignore[attr-defined]
        context = ctx(seen["positions"], open_, seen["equity"], 1e9, price)  # type: ignore[arg-type]
        veto = rm.check(intent(symbol, side, qty, price[symbol] * (1 + 0.03 * side.sign)), context, NOW)
        if veto is None:
            paper.append((symbol, side, qty))
            open_.append(working(symbol, side, qty, price[symbol] * 1.03))
        else:
            rules.add(veto.rule)
    assert backtest == paper
    assert rules
    assert rules <= {"gross", "position", "short"}


def test_the_backtest_option_does_not_sell_what_a_waiting_stop_sells() -> None:
    """600 of 1,000 shares wait in a stop: a sale of all 1,000 would go short by 600, as paper says too.
    The 400 left may go. At 12% of equity against a limit of 10%, it isn't called a position limit."""
    days = sessions(date(2024, 1, 2), 5)

    def script(ctx: Context, data: DataView) -> Decision:
        if ctx.session == days[0]:
            return [Order("A", Side.BUY, 1000.0)]
        if ctx.session == days[1]:
            return [Order("A", Side.SELL, 600.0, OrderType.STOP, stop_price=5.0, tif=TimeInForce.GTC)]
        if ctx.session == days[2]:
            return [Order("A", Side.SELL, 1000.0), Order("A", Side.SELL, 400.0)]
        return None

    result = Backtest(
        Scripted(script),
        daily("A", days, [10.0, 10.0, 12.0, 12.0, 12.0]),
        portfolio=PortfolioConfig(gross_counts_pending=True, max_position_fraction=0.1),
    ).run()
    assert [r.detail for r in result.rejections] == ["order refused whole: would go short"]
    assert [o.quantity for o in result.orders] == [1000.0, 600.0, 400.0]
    stop = working("A", Side.SELL, 600.0, 5.0)
    paper = ctx({"A": 1000.0}, [stop], 100_000.0, 1e9, {"A": 12.0})
    veto = RiskManager(LIMITS).check(intent("A", Side.SELL, 1000.0, 11.9), paper, NOW)
    assert veto is not None
    assert veto.rule == "short"
