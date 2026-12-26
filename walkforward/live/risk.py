"""Pre-trade risk checks: an independent module that can veto any order (SPEC §12.2).

The runner sizes orders with the same code as the backtest; this module doesn't trust that and
checks every order again against the account as the broker reports it plus the orders already
working. Orders that reduce a position are always allowed through the exposure limits (so the
runner can always get flat), but still need a tradable symbol and a sane price.

Rules: tradable and active asset (halted/LULD-paused symbols show as not tradable), a reference
price exists, limit price inside the collar around the last trade, no market orders that add
exposure, no shorts unless enabled, max order value, max position, max gross exposure (1x: no
leverage), buying power, max orders per minute. `no_entries` refuses everything that adds exposure
or turns a position around (while the approved cost table is broken); so does an account that the
broker has blocked.

Gross exposure counts every held share until its sell fills. With `net_pending_sells` (opt-in, off by
default) a long's working sells for the same session count as filled, so a rebalance's buys fit once
its exits are at the broker (they must be sent first). Buying power is still checked as before.

Buying power is the broker's figure. By Alpaca's page on orders, the purchases it has accepted are already
taken off (its account page says plain cash at multiplier 1). So only those without an answer yet
(`submitted`) are added to the new one; they may or may not be in the figure. If it lags behind an
acceptance, an order too many goes out and the broker refuses it: the gross limit counts them all, at the
last price.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from walkforward.config import RiskLimits
from walkforward.live.brokers.base import LiveOrderKind, OrderState
from walkforward.live.oms import OrderIntent, StoredOrder

EPS = 1e-9
NO_ENTRIES = "no_entries"
BLOCKED = "Alpaca has blocked the account: no new positions"


@dataclass(frozen=True)
class RiskVeto:
    symbol: str
    rule: str
    detail: str


@dataclass(frozen=True)
class RiskContext:
    """The account at check time: broker positions and equity, working orders, last trades."""

    equity: float
    buying_power: float
    positions: Mapping[str, float]  # signed shares
    prices: Mapping[str, float]  # last trade per symbol
    open_orders: Sequence[StoredOrder]
    tradable: Callable[[str], bool]
    shorting_enabled: bool = False
    blocked: bool = False  # the broker has blocked the account: like `no_entries`


class RiskManager:
    def __init__(self, limits: RiskLimits) -> None:
        self.limits = limits
        self.no_entries: str | None = None  # why nothing may add exposure now; exits still go out
        self._sent: deque[datetime] = deque()

    def record_sent(self, at: datetime) -> None:
        self._sent.append(at)

    def _rate_ok(self, now: datetime) -> bool:
        while self._sent and now - self._sent[0] >= timedelta(minutes=1):
            self._sent.popleft()
        return len(self._sent) < self.limits.max_orders_per_minute

    def check(self, intent: OrderIntent, ctx: RiskContext, now: datetime) -> RiskVeto | None:
        """None if the order may go out, else the first rule it breaks."""
        return next(self._violations(intent, ctx, now), None)

    def _violations(self, intent: OrderIntent, ctx: RiskContext, now: datetime) -> Iterator[RiskVeto]:
        lim, sym = self.limits, intent.symbol
        if not ctx.tradable(sym):
            yield RiskVeto(sym, "not_tradable", f"{sym} is halted, inactive or not tradable")
        last = ctx.prices.get(sym)
        if last is None or not last > 0:
            yield RiskVeto(sym, "no_price", f"no last trade for {sym}")
            return
        if not self._rate_ok(now):
            yield RiskVeto(sym, "order_rate", f"more than {lim.max_orders_per_minute} orders in a minute")
        limit = intent.limit_price
        if limit is not None and abs(limit / last - 1) > lim.price_collar + EPS:
            yield RiskVeto(
                sym,
                "price_collar",
                f"limit {limit:.4f} is over {lim.price_collar:.1%} from last trade {last:.4f}",
            )
        held = ctx.positions.get(sym, 0.0)
        pending = sum(o.side.sign * o.remaining for o in ctx.open_orders if o.symbol == sym)
        after = held + pending + intent.side.sign * intent.quantity
        if after < -EPS and not ctx.shorting_enabled:
            yield RiskVeto(sym, "short", f"{sym}: would go short ({after:g} shares) with shorting disabled")
        adds = abs(after) > abs(held + pending) + EPS
        why = self.no_entries or (BLOCKED if ctx.blocked else None)
        if why is not None and (adds or after * (held + pending) < -EPS):  # or turns it around
            yield RiskVeto(sym, NO_ENTRIES, why)
        if adds:  # the exposure limits apply
            yield from self._exposure(intent, ctx, last, after)

    def _exposure(
        self, intent: OrderIntent, ctx: RiskContext, last: float, after: float
    ) -> Iterator[RiskVeto]:
        lim, sym = self.limits, intent.symbol
        if intent.kind is LiveOrderKind.MARKET:
            yield RiskVeto(
                sym, "market_order", "market orders may only reduce positions; use a marketable limit"
            )
        value = intent.quantity * (intent.limit_price or last)
        if value > lim.max_order_value + EPS:
            yield RiskVeto(sym, "order_value", f"order value {value:,.0f} above {lim.max_order_value:,.0f}")
        weight = abs(after) * last / ctx.equity
        if weight > lim.max_position_fraction + EPS:
            yield RiskVeto(
                sym,
                "position",
                f"{sym} would be {weight:.1%} of equity (max {lim.max_position_fraction:.0%})",
            )
        held = dict(ctx.positions)
        if lim.net_pending_sells:  # working sells of longs for this session count as filled (to flat)
            for o in ctx.open_orders:
                long = held.get(o.symbol, 0.0)
                if o.symbol != sym and o.side.sign < 0 and o.session == intent.session and long > 0:
                    held[o.symbol] = max(long - o.remaining, 0.0)
        gross = sum(abs(q) * ctx.prices.get(s, 0.0) for s, q in held.items() if s != sym)
        for o in ctx.open_orders:  # working orders on other symbols that add exposure
            if o.symbol != sym and _adds(o, ctx.positions):
                gross += o.remaining * ctx.prices.get(o.symbol, o.limit_price or 0.0)
        gross += abs(after) * last
        if gross > lim.max_gross_exposure * ctx.equity + EPS:
            yield RiskVeto(
                sym,
                "gross",
                f"gross exposure would be {gross / ctx.equity:.2f}x (max {lim.max_gross_exposure:g}x)",
            )
        if intent.side.sign > 0:
            pending_buys = sum(
                o.remaining * (o.limit_price or ctx.prices.get(o.symbol, 0.0))
                for o in ctx.open_orders
                if o.side.sign > 0 and o.state is OrderState.SUBMITTED  # the others are in the figure
            )
            if value + pending_buys > ctx.buying_power + EPS:
                need = value + pending_buys
                yield RiskVeto(
                    sym, "buying_power", f"needs {need:,.0f}, buying power {ctx.buying_power:,.0f}"
                )


def _adds(order: StoredOrder, positions: Mapping[str, float]) -> bool:
    """Does a working order add to its symbol's exposure?"""
    held = positions.get(order.symbol, 0.0)
    return abs(held + order.side.sign * order.remaining) > abs(held)
