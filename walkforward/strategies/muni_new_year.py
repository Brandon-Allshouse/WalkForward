"""Municipal closed-end funds over New Year (journal 2026-12-22-forced-sellers, part A). Paper only.

Private holders sell losers for tax reasons in December and prices recover in January. Once a year:

- at the close that leaves `sessions_left` sessions in the year, decide to buy an equal-weight basket of the
  run's symbols at the next open;
- after January's `january_sessions`-th close, decide to sell all of it at the next open;
- cash the rest of the year. All dates come from the market calendar.

What happens when something goes wrong:

- *Purchase missed, or filled in part.* What is missing is ordered again at each close until the purchase
  could still fill `late_sessions` sessions after the planned one. Later nothing is bought: the year is
  skipped, or the trade goes on with what it has. Shares sold in the meantime are never bought back.
- *Sale missed.* Anything still held outside the window is ordered to be sold at every close.
- *A fund without a bar at the deciding close* (halted, delisted) is left out; with fewer than `min_funds`
  funds nothing is bought at that close.

**Share counts** (`allocate`): whole shares, from the deciding closes. Every fund gets the whole shares that
fit an equal part of `invested` x equity. Then one share at a time goes to the fund furthest below its part
in dollars (ties: alphabetical), as long as the total stays within `invested` x equity and the fund within
`max_weight` x equity. So the basket never costs more than `invested` at those closes.

The trade lasts longer than the trading limit of five sessions. Only the paper sleeve named in
`walkforward.config` may do that; in any other run the engine sells after five.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from datetime import date
from typing import NamedTuple

from pydantic import Field

from walkforward.data.calendar import MarketCalendar
from walkforward.engine.dataview import DataView
from walkforward.engine.orders import ExitReason, Order, Side
from walkforward.strategies.base import (
    Context,
    Decision,
    ParamStrategy,
    StrategyEnv,
    StrategyParams,
    exit_order,
)

MID_YEAR = 7  # months before this one belong to the New Year that has passed


class MuniNewYearParams(StrategyParams):
    # the upper bounds of the first two are the nine sessions the owner approved
    sessions_left: int = Field(default=4, ge=1, le=4)  # in the year, after the deciding close
    january_sessions: int = Field(default=5, ge=1, le=5)  # the last of them decides the sale
    late_sessions: int = Field(default=2, ge=0, le=3)  # how much later a missed purchase may still fill
    invested: float = Field(default=0.95, gt=0, le=0.95)  # of equity, at the deciding closes
    max_weight: float = Field(default=0.05, gt=0, le=0.05)  # of equity in one fund
    min_funds: int = Field(default=20, ge=1)


class NewYearWindow(NamedTuple):
    decision: date  # its close decides the purchase
    entry: date  # bought at this session's open
    last_entry: date  # the last session a late purchase may fill in
    final: date  # its close decides the sale


def new_year_window(calendar: MarketCalendar, year: int, p: MuniNewYearParams) -> NewYearWindow:
    """The window that starts in December of `year`."""
    december = calendar.sessions(date(year, 12, 1), date(year, 12, 31))
    january = calendar.sessions(date(year + 1, 1, 1), date(year + 1, 1, 31))
    first = len(december) - p.sessions_left
    last = min(first + p.late_sessions, len(december) - 1)
    return NewYearWindow(
        december[first - 1], december[first], december[last], january[p.january_sessions - 1]
    )


def allocate(prices: Mapping[str, float], equity: float, p: MuniNewYearParams) -> dict[str, int]:
    """Whole shares per fund (see the module docstring); funds that get none are left out."""
    if not prices:
        return {}
    budget, cap = p.invested * equity, p.max_weight * equity
    part = budget / len(prices)
    shares = {s: math.floor(min(part, cap) / prices[s]) for s in sorted(prices)}
    left = budget - sum(n * prices[s] for s, n in shares.items())
    while True:
        fits = [s for s, n in shares.items() if prices[s] <= left and (n + 1) * prices[s] <= cap]
        if not fits:
            return {s: n for s, n in shares.items() if n}
        furthest = max(fits, key=lambda s: part - shares[s] * prices[s])  # the first of equals
        shares[furthest] += 1
        left -= prices[furthest]


class MuniNewYear(ParamStrategy[MuniNewYearParams]):
    name = "muni_new_year"
    horizon = "swing"
    params_model = MuniNewYearParams

    def __init__(self, params: MuniNewYearParams, env: StrategyEnv | None = None) -> None:
        super().__init__(params, env)
        # saved by the live driver after every bar, so a restart continues the same trade
        self.year = 0  # the December the plan belongs to
        self.plan: dict[str, int] = {}
        self.seen: dict[str, float] = {}  # most shares held at any close since the plan was made

    def _window(self, ctx: Context) -> NewYearWindow:
        year = ctx.session.year - (ctx.session.month < MID_YEAR)
        if year != self.year:
            self.year, self.plan, self.seen = year, {}, {}
        return new_year_window(ctx.calendar, year, self.p)

    def on_bar(self, ctx: Context, data: DataView) -> Decision:
        window = self._window(ctx)
        following = ctx.calendar.next_session(ctx.session)
        for symbol, held in ctx.positions.items():
            self.seen[symbol] = max(self.seen.get(symbol, 0.0), held)
        ctx.cancel_all()  # each close decides afresh: nothing older is left working
        if window.entry <= following <= window.last_entry:
            return self._purchases(ctx, data)
        if window.entry <= following <= window.final:
            return None
        return self._sales(ctx)

    def _purchases(self, ctx: Context, data: DataView) -> list[Order]:
        prices = {s: bar.close for s in self.env.symbols if s in data.symbols and (bar := data.current(s))}
        if not any(self.seen.values()):  # nothing bought yet: plan with today's prices
            self.plan = allocate(prices, ctx.equity, self.p) if len(prices) >= self.p.min_funds else {}
        value = 0.0
        for symbol, held in ctx.positions.items():
            last = data.latest(symbol) if symbol in data.symbols else None
            value += held * last.close if last is not None else 0.0
        room = self.p.invested * ctx.equity - value
        orders = []
        for symbol, planned in sorted(self.plan.items()):
            if symbol not in prices:
                continue
            missing = planned - self.seen.get(symbol, 0.0)
            quantity = math.floor(min(missing, room / prices[symbol]) + 1e-9)
            if quantity >= 1:
                orders.append(Order(symbol, Side.BUY, float(quantity)))
                room -= quantity * prices[symbol]
        return orders

    def _sales(self, ctx: Context) -> list[Order]:
        forced = {o.symbol for o in ctx.open_orders if o.reason is not ExitReason.STRATEGY}
        sales = [exit_order(ctx, s) for s in sorted(ctx.positions) if s not in forced]
        return [o for o in sales if o is not None]
