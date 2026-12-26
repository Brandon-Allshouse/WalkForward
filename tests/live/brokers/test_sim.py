"""In-memory live broker: fills, accounting, failure injection."""

from __future__ import annotations

import pytest

from walkforward.config import CostConfig
from walkforward.engine.costs import DefaultCostModel
from walkforward.engine.orders import Side
from walkforward.live.brokers.base import (
    BrokerRejectedError,
    BrokerTimeoutError,
    BrokerUnavailableError,
    DuplicateOrderError,
    LiveOrderKind,
    LiveTif,
    OrderRequest,
    OrderState,
)
from walkforward.live.brokers.sim import Failure, SimLiveBroker


def req(
    cid: str, side: Side = Side.BUY, qty: float = 10, limit: float | None = None, sym: str = "A"
) -> OrderRequest:
    kind = LiveOrderKind.LIMIT if limit else LiveOrderKind.MARKET
    return OrderRequest(cid, sym, side, qty, kind, LiveTif.DAY, limit)


def test_fill_accounting_hand_computed() -> None:
    b = SimLiveBroker(cash=10_000)
    b.submit(req("1"))
    b.fill("1", 4, 100)
    assert b.get_order("1").state is OrderState.PARTIALLY_FILLED  # type: ignore[union-attr]
    b.fill("1", 10, 110)  # only 6 left
    o = b.get_order("1")
    assert o is not None
    assert o.state is OrderState.FILLED
    assert o.filled_avg_price == pytest.approx((4 * 100 + 6 * 110) / 10)
    assert b.cash == pytest.approx(10_000 - 1060)
    pos = b.positions()["A"]
    assert pos.avg_entry_price == pytest.approx(106)
    b.set_price("A", 120)
    assert b.account().equity == pytest.approx(10_000 - 1060 + 1200)
    b.submit(req("2", Side.SELL, 10))
    b.fill("2", 10, 120)
    assert b.positions() == {}
    assert b.cash == pytest.approx(10_140)
    with pytest.raises(ValueError, match="filled"):
        b.fill("2", 1, 1)


def test_short_flip_resets_entry() -> None:
    b = SimLiveBroker(allow_short=True)
    b.submit(req("1", qty=5))
    b.fill("1", 5, 10)
    b.submit(req("2", Side.SELL, 8))
    b.fill("2", 8, 12)
    assert b.positions()["A"].quantity == -3
    assert b.positions()["A"].avg_entry_price == 12


def test_process_marketable_and_costs() -> None:
    b = SimLiveBroker(cost_model=DefaultCostModel(CostConfig(half_spread_bps=10)))
    b.submit(req("buy", limit=100.5))
    b.submit(req("away", limit=90, sym="B"))
    done = b.process({"A": 100.0, "B": 95.0})
    assert [o.client_order_id for o in done] == ["buy"]
    assert done[0].filled_avg_price == pytest.approx(100.1)  # 10 bps worse, inside the limit
    b.submit(req("sell-none", Side.SELL, 5, sym="B"))
    b.process({"B": 95.0})
    assert b.get_order("sell-none").state is OrderState.CANCELLED  # type: ignore[union-attr]
    b.submit(req("tight", limit=100.05))
    done = b.process({"A": 100.0})
    assert done[0].filled_avg_price == pytest.approx(100.05)  # capped at the limit
    b.submit(req("sell-limit", Side.SELL, 5, limit=101))
    assert b.process({"A": 100.0}) == []


def test_open_purchases_reduce_the_buying_power() -> None:
    b = SimLiveBroker(cash=1_000)
    b.set_price("B", 20.0)
    b.submit(req("a", qty=10, limit=40))  # at its limit: $400
    b.submit(req("b", qty=5, sym="B"))  # a market order at the last price: $100
    assert (b.account().cash, b.account().buying_power) == (1_000, 500)
    b.fill("a", 4, 39.0)  # $156 paid, $240 still held back
    assert b.account().buying_power == pytest.approx(1_000 - 156 - 240 - 100)
    b.cancel("a")
    b.submit(req("sale", Side.SELL, 4, limit=39))  # a sale gives nothing before it fills
    assert b.account().buying_power == pytest.approx(1_000 - 156 - 100)
    b.reserves_purchases = False
    assert b.account().buying_power == pytest.approx(1_000 - 156)


def test_failures_and_duplicates() -> None:
    b = SimLiveBroker()
    b.fail_next = [Failure.TIMEOUT_BEFORE, Failure.UNAVAILABLE, Failure.REJECT, Failure.TIMEOUT_AFTER]
    with pytest.raises(BrokerTimeoutError):
        b.submit(req("1"))
    assert b.get_order("1") is None
    with pytest.raises(BrokerUnavailableError):
        b.submit(req("1"))
    with pytest.raises(BrokerRejectedError):
        b.submit(req("1"))
    with pytest.raises(BrokerTimeoutError):
        b.submit(req("1"))
    assert b.get_order("1") is not None  # accepted despite the timeout
    with pytest.raises(DuplicateOrderError):
        b.submit(req("1"))
    b.untradable.add("Z")
    with pytest.raises(BrokerRejectedError, match="not tradable"):
        b.submit(req("z", sym="Z"))
    assert not b.asset("Z").tradable
    assert b.submit_calls == 6


def test_cancel_expire_clock() -> None:
    b = SimLiveBroker()
    b.submit(req("1"))
    b.submit(req("2"))
    b.cancel("1")
    b.cancel("missing")
    assert [o.client_order_id for o in b.open_orders()] == ["2"]
    b.expire_open()
    assert b.open_orders() == []
    assert b.get_order("2").state is OrderState.EXPIRED  # type: ignore[union-attr]
    assert b.clock().is_open
    assert b.account().last_equity == 100_000


def test_stop_orders_trigger() -> None:
    b = SimLiveBroker()
    b.submit(req("buy", qty=10))
    b.fill("buy", 10, 100)
    stop = OrderRequest("stop", "A", Side.SELL, 10, LiveOrderKind.STOP, LiveTif.DAY, stop_price=95)
    b.submit(stop)
    assert b.process({"A": 96}) == []
    done = b.process({"A": 94})
    assert [(o.client_order_id, o.filled_avg_price) for o in done] == [("stop", 94)]
    b.submit(OrderRequest("bstop", "A", Side.BUY, 1, LiveOrderKind.STOP, LiveTif.DAY, stop_price=105))
    assert b.process({"A": 104}) == []
    assert len(b.process({"A": 106})) == 1
