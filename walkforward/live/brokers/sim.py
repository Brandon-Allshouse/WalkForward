"""In-memory broker with the live interface: dry runs, tests and chaos tests (SPEC §12.2, §13).

Orders fill only when told to: `fill()` for a hand-picked execution, or `process(prices)` to fill
every marketable open order at the given prices with the engine's cost model (the same slippage
the backtest charges). Failure injection (`fail_next`) simulates the broker problems the order
manager must survive: timeouts before or after the broker accepted an order, outages, rejections.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum

from walkforward.engine.costs import CostModel, fill_price
from walkforward.engine.orders import Side
from walkforward.live.brokers.base import (
    Account,
    Asset,
    BrokerClock,
    BrokerOrder,
    BrokerPosition,
    BrokerRejectedError,
    BrokerTimeoutError,
    BrokerUnavailableError,
    DuplicateOrderError,
    LiveOrderKind,
    OrderRequest,
    OrderState,
)

EPS = 1e-9


class Failure(StrEnum):
    TIMEOUT_BEFORE = "timeout_before"  # the request never arrived, but the caller can't know that
    TIMEOUT_AFTER = "timeout_after"  # the broker accepted the order, then the response was lost
    UNAVAILABLE = "unavailable"
    REJECT = "reject"


@dataclass
class _Order:
    request: OrderRequest
    broker_id: str
    state: OrderState
    filled: float = 0.0
    notional: float = 0.0  # sum of fill qty * price
    submitted_at: datetime | None = None
    cancel_polls: int = -1  # asynchronous cancel: reads left before it takes effect (-1: none pending)
    trouble: str = ""

    def view(self) -> BrokerOrder:
        r = self.request
        return BrokerOrder(
            client_order_id=r.client_order_id,
            broker_id=self.broker_id,
            symbol=r.symbol,
            side=r.side,
            quantity=r.quantity,
            state=self.state,
            filled_quantity=self.filled,
            filled_avg_price=self.notional / self.filled if self.filled > EPS else None,
            limit_price=r.limit_price,
            submitted_at=self.submitted_at,
            detail="pending_cancel" if self.cancel_polls > 0 else "",
            trouble=self.trouble,
        )


class SimLiveBroker:
    name = "sim"

    def __init__(
        self,
        cash: float = 100_000.0,
        *,
        cost_model: CostModel | None = None,
        now: datetime | None = None,
        allow_short: bool = False,
    ) -> None:
        self.cash = cash
        self.cost_model = cost_model
        self.now = now or datetime(2027, 1, 4, 15, 0, tzinfo=UTC)
        self.allow_short = allow_short
        self.is_open = True
        self.orders: dict[str, _Order] = {}
        self.quantities: dict[str, float] = {}
        self.avg_price: dict[str, float] = {}
        self.prices: dict[str, float] = {}
        self.last_equity = cash
        self.last_closes: dict[str, float] = {}
        self.untradable: set[str] = set()
        self.fail_next: list[Failure] = []
        self.submit_calls = 0
        self.cancel_delay_polls = 0  # >0: a cancel takes effect only after this many get_order reads
        # Alpaca: "buying power is reduced by existing open buy long and sell short orders"
        self.reserves_purchases = True
        self.hold_for_orders = False  # Alpaca: shares held by open sell orders can't be sold again

    # ---------------------------------------------------------------- test controls
    def set_price(self, symbol: str, price: float) -> None:
        self.prices[symbol] = price

    def fill(self, client_order_id: str, quantity: float, price: float) -> BrokerOrder:
        """Execute `quantity` of an open order at `price` (no costs added)."""
        o = self.orders[client_order_id]
        if o.state.is_terminal:
            raise ValueError(f"order {client_order_id} is {o.state}")
        qty = min(quantity, o.request.quantity - o.filled)
        sign = o.request.side.sign
        held = self.quantities.get(o.request.symbol, 0.0)
        new = held + sign * qty
        if held * new >= 0 and abs(new) > abs(held):  # adding to a position: weighted average entry
            avg = self.avg_price.get(o.request.symbol, 0.0)
            self.avg_price[o.request.symbol] = (abs(held) * avg + qty * price) / abs(new)
        elif held * new < 0:  # flipped through zero
            self.avg_price[o.request.symbol] = price
        if abs(new) <= EPS:
            self.quantities.pop(o.request.symbol, None)
            self.avg_price.pop(o.request.symbol, None)
        else:
            self.quantities[o.request.symbol] = new
        self.cash -= sign * qty * price
        o.filled += qty
        o.notional += qty * price
        o.state = OrderState.FILLED if o.filled >= o.request.quantity - EPS else OrderState.PARTIALLY_FILLED
        self.prices.setdefault(o.request.symbol, price)
        return o.view()

    def expire_open(self) -> None:
        """End of day: open DAY/OPG orders expire."""
        for o in self.orders.values():
            if o.state.is_open:
                o.state = OrderState.EXPIRED

    def process(self, prices: Mapping[str, float]) -> list[BrokerOrder]:
        """Fill every marketable open order completely at `prices` (+ cost-model slippage)."""
        self.prices.update(prices)
        done = []
        for cid, o in list(self.orders.items()):
            r = o.request
            if not o.state.is_open or r.symbol not in prices:
                continue
            ref = prices[r.symbol]
            if r.kind is LiveOrderKind.STOP:
                assert r.stop_price is not None
                if (r.side is Side.BUY and ref < r.stop_price) or (
                    r.side is Side.SELL and ref > r.stop_price
                ):
                    continue
            if r.kind is LiveOrderKind.LIMIT:
                assert r.limit_price is not None
                if (r.side is Side.BUY and ref > r.limit_price) or (
                    r.side is Side.SELL and ref < r.limit_price
                ):
                    continue
            qty = r.quantity - o.filled
            if r.side is Side.SELL and not self.allow_short:
                qty = min(qty, max(self.quantities.get(r.symbol, 0.0), 0.0))
                if qty <= EPS:
                    o.state = OrderState.CANCELLED
                    continue
            price = ref
            if self.cost_model is not None:
                price = fill_price(r.side, ref, self.cost_model.slippage_bps(r.symbol, qty, ref, 1e12))
            if r.limit_price is not None:
                price = min(price, r.limit_price) if r.side is Side.BUY else max(price, r.limit_price)
            done.append(self.fill(cid, qty, price))
        return done

    # ---------------------------------------------------------------- Broker interface
    def submit(self, request: OrderRequest) -> BrokerOrder:
        self.submit_calls += 1
        failure = self.fail_next.pop(0) if self.fail_next else None
        if failure is Failure.TIMEOUT_BEFORE:
            raise BrokerTimeoutError("simulated timeout (order not received)")
        if failure is Failure.UNAVAILABLE:
            raise BrokerUnavailableError("simulated outage")
        if failure is Failure.REJECT:
            raise BrokerRejectedError("simulated rejection")
        if request.client_order_id in self.orders:
            raise DuplicateOrderError(request.client_order_id)
        if request.symbol in self.untradable:
            raise BrokerRejectedError(f"{request.symbol} is not tradable")
        if self.hold_for_orders and request.side is Side.SELL:
            held = sum(
                o.request.quantity - o.filled
                for o in self.orders.values()
                if o.state.is_open and o.request.symbol == request.symbol and o.request.side is Side.SELL
            )
            if request.quantity > self.quantities.get(request.symbol, 0.0) - held + EPS:
                raise BrokerRejectedError(f"insufficient qty available for order (held for orders: {held:g})")
        o = _Order(request, uuid.uuid4().hex, OrderState.ACCEPTED, submitted_at=self.now)
        self.orders[request.client_order_id] = o
        if failure is Failure.TIMEOUT_AFTER:
            raise BrokerTimeoutError("simulated timeout (order was accepted)")
        return o.view()

    def get_order(self, client_order_id: str) -> BrokerOrder | None:
        o = self.orders.get(client_order_id)
        if o is None:
            return None
        if o.cancel_polls > 0:
            o.cancel_polls -= 1
        if o.cancel_polls == 0 and o.state.is_open:
            o.state = OrderState.CANCELLED
            o.cancel_polls = -1
        return o.view()

    def open_orders(self) -> list[BrokerOrder]:
        return [o.view() for o in self.orders.values() if o.state.is_open]

    def cancel(self, client_order_id: str) -> None:
        o = self.orders.get(client_order_id)
        if o is not None and o.state.is_open:
            if self.cancel_delay_polls > 0:
                o.cancel_polls = self.cancel_delay_polls  # like Alpaca's pending_cancel
            else:
                o.state = OrderState.CANCELLED

    def positions(self) -> dict[str, BrokerPosition]:
        return {
            s: BrokerPosition(
                s,
                q,
                self.avg_price.get(s, 0.0),
                q * self.prices.get(s, self.avg_price.get(s, 0.0)),
                self.last_closes.get(s),
            )
            for s, q in self.quantities.items()
        }

    def account(self) -> Account:
        equity = self.cash + sum(p.market_value for p in self.positions().values())
        reserved = sum(
            (o.request.quantity - o.filled) * self._value(o.request)
            for o in self.orders.values()
            if self.reserves_purchases and o.state.is_open and o.request.side is Side.BUY
        )
        return Account(
            equity=equity,
            cash=self.cash,
            buying_power=max(self.cash - reserved, 0.0),
            last_equity=self.last_equity,
        )

    def _value(self, request: OrderRequest) -> float:
        """What one share of an open purchase holds back: its limit, else its stop, else the last price."""
        return request.limit_price or request.stop_price or self.prices.get(request.symbol, 0.0)

    def clock(self) -> BrokerClock:
        return BrokerClock(self.now, self.is_open)

    def asset(self, symbol: str) -> Asset:
        ok = symbol not in self.untradable
        return Asset(symbol, tradable=ok, active=ok)
