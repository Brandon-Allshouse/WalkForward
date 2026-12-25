"""Simulated broker: next-bar fills with costs, limits, stops and partial fills (SPEC §4).

Rules:
- An order can only fill on a bar that starts after it was submitted (decide on bar t, fill at t+1+).
- Market orders fill at the bar's open. Limit orders fill only if the bar trades *through* the
  limit (buy: low < limit; sell: high > limit), at the better of open and limit, never worse than
  the limit. Stops trigger when the bar reaches the stop and fill at the worse of open and stop.
- A fill takes at most `participation_rate` of the bar's volume (its `liquidity`: the whole market's when
  the bars are one venue's, see `Bar.market_volume`); the rest stays open (partial fill).
- No fills on bars with zero volume or on missing bars (halts): the order waits.
- Buys never spend more cash than is available (no leverage); sells are processed first.
- With shorting off, a sell never takes a position below zero at fill time (even if several
  sell orders are open); a sell with nothing left to sell is cancelled.
- DAY orders expire at the end of the session they could first fill in (an order sent on a
  session's last bar is for the next session).
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping

import pandas as pd

from walkforward.engine.costs import CostModel, fill_price
from walkforward.engine.dataview import Bar
from walkforward.engine.orders import ExitReason, Fill, Order, OrderStatus, OrderType, Side, TimeInForce


class SimBroker:
    """Order book and fill simulation for backtests and shadow trading."""

    def __init__(
        self,
        cost_model: CostModel,
        participation_rate: float,
        *,
        whole_shares: bool = True,
        allow_short: bool = False,
    ) -> None:
        if not 0 < participation_rate <= 1:
            raise ValueError("participation_rate must be in (0, 1]")
        self.cost_model = cost_model
        self.participation_rate = participation_rate
        self.whole_shares = whole_shares
        self.allow_short = allow_short
        self.orders: dict[int, Order] = {}  # every order ever submitted (the audit trail)
        self._open: dict[int, Order] = {}  # open orders only, so each bar costs O(open orders)
        self._next_id = 1

    # ---------------------------------------------------------------- order management
    def submit(self, order: Order, now: pd.Timestamp) -> Order:
        if order.id != -1:
            raise ValueError("order already submitted")
        order.id = self._next_id
        self._next_id += 1
        order.submitted_at = now
        order.status = OrderStatus.NEW
        self.orders[order.id] = order
        self._open[order.id] = order
        return order

    def _finish(self, order: Order, status: OrderStatus, note: str = "") -> None:
        """Move an open order to a final status (the only place orders leave the open set)."""
        order.status = status
        if note:
            order.note = note
        self._open.pop(order.id, None)

    def open_orders(self, symbol: str | None = None) -> list[Order]:
        return [o for o in self._open.values() if symbol is None or o.symbol == symbol]

    def cancel(self, order_id: int) -> None:
        order = self.orders[order_id]
        if order.status.is_open:
            self._finish(order, OrderStatus.CANCELLED)

    def cancel_all(self, symbol: str | None = None) -> int:
        orders = self.open_orders(symbol)
        for o in orders:
            self._finish(o, OrderStatus.CANCELLED)
        return len(orders)

    def expire_day_orders(self, now: pd.Timestamp) -> int:
        """End of session at bar `now`: open DAY orders submitted before `now` expire.

        An order submitted on the session's last bar (after the close, e.g. on daily bars)
        is for the next session, like a real order placed after hours.
        """
        n = 0
        for o in self.open_orders():
            if o.tif is TimeInForce.DAY and o.submitted_at is not None and o.submitted_at < now:
                self._finish(o, OrderStatus.EXPIRED)
                n += 1
        return n

    def settle(
        self,
        symbol: str,
        position: float,
        price: float,
        now: pd.Timestamp,
        reason: ExitReason = ExitReason.DELISTED,
    ) -> Fill:
        """Close `position` (signed) at `price` without a market: its ticker stopped trading."""
        side = Side.SELL if position > 0 else Side.BUY
        order = Order(symbol, side, abs(position), reason=reason)
        self.submit(order, now)
        order.filled = order.quantity
        self._finish(order, OrderStatus.FILLED)
        return Fill(order.id, symbol, now, side, order.quantity, price, price, 0.0, reason)

    # ---------------------------------------------------------------- simulation
    def _reference_price(self, order: Order, bar: Bar) -> float | None:
        if order.type is OrderType.MARKET:
            return bar.open
        if order.type is OrderType.LIMIT:
            limit = float(order.limit_price)  # type: ignore[arg-type]
            if order.side is Side.BUY:
                return min(bar.open, limit) if bar.low < limit else None
            return max(bar.open, limit) if bar.high > limit else None
        stop = float(order.stop_price)  # type: ignore[arg-type]
        if order.side is Side.BUY:
            return max(bar.open, stop) if bar.high >= stop else None
        return min(bar.open, stop) if bar.low <= stop else None

    def _round(self, qty: float) -> float:
        return float(math.floor(qty + 1e-9)) if self.whole_shares else qty

    def process(
        self, bars: Iterable[Bar], cash: float, positions: Mapping[str, float] | None = None
    ) -> list[Fill]:
        """Try to fill open orders against this tick's bars. Returns fills in execution order.

        `positions` (signed quantities) stops sells overshooting into a short when shorting is off.
        """
        held = dict(positions or {})
        by_symbol = {b.symbol: b for b in bars}
        eligible = [
            o
            for o in self._open.values()
            if o.symbol in by_symbol
            and o.submitted_at is not None
            and o.submitted_at < by_symbol[o.symbol].timestamp
        ]
        eligible.sort(key=lambda o: (o.side is Side.BUY, o.id))  # sells first, then by submission
        fills: list[Fill] = []
        for order in eligible:
            bar = by_symbol[order.symbol]
            sellable = None if self.allow_short else max(held.get(order.symbol, 0.0), 0.0)
            if order.side is Side.SELL and sellable is not None and sellable <= 1e-9:
                self._finish(order, OrderStatus.CANCELLED, "nothing left to sell (shorting off)")
                continue
            fill = self._try_fill(order, bar, cash, sellable)
            if fill is None:
                continue
            cash -= fill.signed_quantity * fill.price + fill.commission
            held[order.symbol] = held.get(order.symbol, 0.0) + fill.signed_quantity
            fills.append(fill)
        return fills

    def _try_fill(self, order: Order, bar: Bar, cash: float, sellable: float | None = None) -> Fill | None:
        if not bar.volume > 0:
            return None
        ref = self._reference_price(order, bar)
        if ref is None or not ref > 0:
            return None
        qty = self._round(min(order.remaining, self.participation_rate * bar.liquidity))
        if order.side is Side.SELL and sellable is not None:
            qty = min(qty, sellable)
        if qty <= 0:
            return None
        slip = self.cost_model.slippage_bps(
            order.symbol, qty, ref, bar.liquidity, bar.timestamp, at_bar_open=ref == bar.open
        )
        price = fill_price(order.side, ref, slip)
        if order.type is OrderType.LIMIT:  # a limit order never fills worse than its limit
            limit = float(order.limit_price)  # type: ignore[arg-type]
            price = min(price, limit) if order.side is Side.BUY else max(price, limit)
        if order.side is Side.BUY:
            per_share = price + self.cost_model.commission(1.0)
            qty = self._round(min(qty, max(cash, 0.0) / per_share))
            if qty <= 0:
                return None
        order.filled += qty
        if order.remaining <= 1e-9:
            self._finish(order, OrderStatus.FILLED)
        else:
            order.status = OrderStatus.PARTIALLY_FILLED
        return Fill(
            order.id,
            order.symbol,
            bar.timestamp,
            order.side,
            qty,
            price,
            ref,
            self.cost_model.commission(qty),
            order.reason,
        )
