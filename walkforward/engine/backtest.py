"""Event-driven backtest loop with limits, forced exits and corporate actions (SPEC §4).

Per clock tick (bar timestamp):
1. New session: apply that session's corporate actions to holdings (splits, dividends) and
   charge borrow fees on shorts held overnight. Without fractional shares, the fraction of a share
   that a split leaves is paid out at the last price, without costs: it could never be sold, and it
   would block the symbol. With `endings` (opt-in), first settle holdings
   whose ticker stopped trading, and cancel its orders: without it they stay at the last price.
   With `stale_after_sessions`, a message names a holding that hasn't traded for longer than that.
2. Fill orders submitted on earlier ticks against this tick's bars (`SimBroker`).
3. Mark the portfolio at this tick's closes.
4. Show the strategy everything up to this bar and ask for a decision; apply its cancel requests.
5. Turn the decision into orders, enforce limits (position size, gross exposure, no shorts,
   no new intraday exposure near the close), and submit; they can fill from the next bar.
   By default a buy's gross room is the current portfolio's, before the same decision's sells
   fill. With `portfolio.net_pending_sells` (opt-in, long-only) the decision's reducing orders
   are checked first and count as filled, as do pending orders; at the fill (step 2) buys may
   then only spend the gross room left before that tick's fills plus what its filled sells
   raised, so a sell that does not fill (halt, missing bar, volume cap) frees nothing.
   `portfolio.gross_counts_pending` (opt-in) checks purchases as the paper risk check does.
6. Engine-forced exits: flatten intraday strategies before the session's close (5 minutes
   by default, from the calendar so half-days are right; their pending orders are cancelled
   too) and close any position about to exceed the maximum holding period. Both are market
   orders that fill at the next bar, are good-till-cancelled (a halted symbol exits at its
   next bar), and are tagged in the fill log.
7. End of session: DAY orders expire.

With `strict_holds` (opt-in, for holds of weeks to months) the run fails if something happened to a
holding that the books can't show: a spin-off or another action that changes its value, a split or
dividend on a day the run has no bar for, a dividend at or above the last price (adjusted prices leave it
out, so signal and account would disagree), or a stock that stopped trading without an ending.

Benchmarks (`Strategy.benchmark`) skip the holding-period and per-position limits only.
"""

from __future__ import annotations

import math
import time
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import NamedTuple

import numpy as np
import pandas as pd

from walkforward.config import CostConfig, ExecutionConfig, PortfolioConfig
from walkforward.data.bars import BAR_COLUMNS, NY
from walkforward.data.calendar import MarketCalendar
from walkforward.data.sources.base import ActionKind
from walkforward.engine.broker import SimBroker
from walkforward.engine.clock import Clock, Tick
from walkforward.engine.costs import CostModel, DefaultCostModel
from walkforward.engine.dataview import MARKET_VOLUME, BarStore, DataView
from walkforward.engine.orders import ExitReason, Order, Rejection, Side, TimeInForce
from walkforward.engine.portfolio import QTY_EPSILON, Portfolio
from walkforward.engine.sizing import clip_targets, rebalance_orders
from walkforward.strategies.base import Context, Decision, Strategy

# In the message about a position in a stock that stopped trading
STALE_NOTE = "held without a trade in the market"
# Actions of kind `other` that leave a holding's value alone or end its ticker, which `endings` settles
BOOKED_ELSEWHERE = (
    "name_change",
    "stock_merger",
    "cash_merger",
    "stock_and_cash_merger",
    "worthless",
    "redemption",
)
SHOWN = 10  # unbooked events named in the error


class Ending(NamedTuple):
    """A ticker's last session, and the share of its last close that holders lost."""

    last_session: date
    loss: float


@dataclass
class BacktestResult:
    """Everything a report needs; every number traces back to `fills`."""

    strategy: str
    equity: pd.DataFrame
    fills: pd.DataFrame
    orders: list[Order]
    rejections: list[Rejection]
    portfolio: Portfolio
    bars: int
    seconds: float
    messages: list[str] = field(default_factory=list)

    @property
    def final_equity(self) -> float:
        return self.portfolio.equity()

    @property
    def total_return(self) -> float:
        return self.final_equity / self.portfolio.starting_cash - 1

    @property
    def forced_exits(self) -> pd.DataFrame:
        if self.fills.empty:
            return self.fills
        return self.fills[self.fills["reason"] != ExitReason.STRATEGY.value]


def _bar_length(bars: pd.DataFrame) -> pd.Timedelta:
    """The bar size: the most common gap between consecutive timestamps (1 day if unknown)."""
    ts = pd.DatetimeIndex(bars.index.get_level_values("timestamp").unique()).sort_values()
    gaps = pd.Series(ts[1:] - ts[:-1])
    if gaps.empty:
        return pd.Timedelta(days=1)
    return pd.Timedelta(gaps.mode().iloc[0])


def _unbookable(kind: str, detail: str, *, late: bool) -> str:
    """What an action does to a holding that the engine can't book; empty if it can. `late`: the run has no
    bar on its day, and the engine books splits and dividends only on days it runs."""
    if kind == ActionKind.SPINOFF.value:
        return "spin-off: the new company's shares are missing"
    if kind == ActionKind.OTHER.value and not detail.startswith(BOOKED_ELSEWHERE):
        return f"{detail or 'unknown action'}: its effect on the holding isn't known"
    if late and kind in (ActionKind.SPLIT.value, ActionKind.DIVIDEND.value):
        return f"{kind} on a day without bars"
    return ""


def _is_daily(bars: pd.DataFrame) -> bool:
    ts = pd.DatetimeIndex(bars.index.get_level_values("timestamp")).tz_convert("America/New_York")
    return bool(((ts.hour == 0) & (ts.minute == 0)).all())


class Backtest:
    """Runs one strategy over a bars frame (raw prices) with optional corporate actions."""

    def __init__(
        self,
        strategy: Strategy,
        bars: pd.DataFrame,
        *,
        calendar: MarketCalendar | None = None,
        portfolio: PortfolioConfig | None = None,
        execution: ExecutionConfig | None = None,
        cost_model: CostModel | None = None,
        actions: pd.DataFrame | None = None,
        params: dict[str, object] | None = None,
        endings: Mapping[str, Sequence[Ending]] | None = None,
        stale_after_sessions: int | None = None,
        strict_holds: bool = False,
    ) -> None:
        if strict_holds and (endings is None or stale_after_sessions is None):
            raise ValueError("strict_holds needs the endings table and stale_after_sessions")
        self.strategy = strategy
        self.calendar = calendar or MarketCalendar()
        self.pcfg = portfolio or PortfolioConfig()
        self.ecfg = execution or ExecutionConfig()
        self.cost_model = cost_model or DefaultCostModel(CostConfig())
        self.daily = _is_daily(bars) if len(bars) else True
        self.bar_length = _bar_length(bars)
        if strategy.horizon == "intraday" and self.daily:
            raise ValueError("intraday strategies need intraday bars")
        features = strategy.prepare(bars)
        columns = [*BAR_COLUMNS, *([MARKET_VOLUME] if MARKET_VOLUME in bars.columns else [])]
        frame = bars[columns] if features is None else bars[columns].join(features)
        self.store = BarStore(frame)
        self.view = DataView(self.store)
        self.clock = Clock(self.store.timestamps)
        self.broker = SimBroker(
            self.cost_model,
            self.ecfg.participation_rate,
            whole_shares=not self.pcfg.fractional_shares,
            allow_short=self.pcfg.shorting_enabled,
        )
        self.portfolio = Portfolio(cash=self.pcfg.starting_cash)
        self.ctx = Context(self.calendar, params or {})
        self.rejections: list[Rejection] = []
        self._flatten_cache: dict[date, pd.Timestamp] = {}
        self._actions: dict[date, list[tuple[str, str, float, float]]] = defaultdict(list)
        self._strict = strict_holds
        self._unbooked: list[str] = []  # what `strict_holds` found
        self._watched: dict[date, list[tuple[str, str, str]]] = defaultdict(list)  # symbol, kind, detail
        if actions is not None:
            for ex, sym, kind, ratio, amount in zip(
                actions["ex_date"],
                actions["symbol"],
                actions["kind"],
                actions["ratio"],
                actions["amount"],
                strict=True,
            ):
                self._actions[ex].append((str(sym), str(kind), float(ratio), float(amount)))
            if strict_holds:
                for ex, sym, kind, detail in zip(
                    actions["ex_date"], actions["symbol"], actions["kind"], actions["detail"], strict=True
                ):
                    self._watched[ex].append((str(sym), str(kind), str(detail)))
        self._watched_days = sorted(self._watched, reverse=True)
        sessions = self.clock.sessions
        # Finished tickers still to settle, latest first (popped from the end). A life over before the run
        # began has nothing of ours, and its ticker may be another company's by now.
        pairs = [(e, s) for s, es in (endings or {}).items() for e in es]
        self._endings = sorted(
            (p for p in pairs if sessions and p[0].last_session >= sessions[0]), reverse=True
        )
        if sessions:
            all_days = self.calendar.sessions(sessions[0], sessions[-1] + timedelta(days=10))
            self._session_index = {d: i for i, d in enumerate(all_days)}
        else:
            self._session_index = {}
        self._stale_after = stale_after_sessions
        self._traded: dict[str, np.ndarray] = {}  # symbol -> times of its bars with volume, once needed
        self._named_stale: set[tuple[str, date]] = set()

    # ---------------------------------------------------------------- main loop
    def run(self) -> BacktestResult:
        started = time.perf_counter()
        self._refresh_context(None)
        self.strategy.on_start(self.ctx)
        prev_session: date | None = None
        for tick in self.clock:
            if tick.session != prev_session:
                if prev_session is not None:
                    if self._strict:
                        self._find_unbooked(prev_session, tick.session)
                    self._new_session(tick.session, tick.timestamp)
                prev_session = tick.session
            wanted = {o.symbol for o in self.broker.open_orders()}  # the only bars the broker looks at
            if wanted:
                bars = self.store.bars_at(tick.index, tick.timestamp, wanted)
                held = {s: p.quantity for s, p in self.portfolio.positions.items()}
                for fill in self.broker.process(bars, self._fill_cash(), held):
                    self.portfolio.apply_fill(fill, tick.session)
            self.portfolio.mark(tick.timestamp, self.store.closes_at(tick.index))
            self.view._advance(tick.timestamp)
            self._refresh_context(tick)
            decision = self.strategy.on_bar(self.ctx, self.view)
            self._process_cancels()
            for order in self._orders_from(decision, tick):
                self.broker.submit(order, tick.timestamp)
            self._forced_exits(tick)
            if tick.last_of_session:
                self.broker.expire_day_orders(tick.timestamp)
        self.strategy.on_end(self.ctx)
        if self._strict and prev_session is not None:
            self._refuse_unbooked(prev_session)
        return BacktestResult(
            self.strategy.name,
            self.portfolio.equity_frame(),
            self.portfolio.fills_frame(),
            list(self.broker.orders.values()),
            self.rejections,
            self.portfolio,
            len(self.store),
            time.perf_counter() - started,
            self.ctx.messages,
        )

    def _fill_cash(self) -> float:
        """Cash the broker may spend on this tick's buys (it adds each filled sell's proceeds first).

        With `net_pending_sells`, also capped by the gross room before this tick's fills, so buys get
        only the room left plus what the sells that actually filled raised.
        """
        cash = self.portfolio.cash
        if not self.pcfg.net_pending_sells or self.strategy.benchmark:
            return cash
        room = self.pcfg.max_gross_exposure * self.portfolio.equity() - self.portfolio.gross_exposure()
        return min(cash, max(room, 0.0))

    def _refresh_context(self, tick: Tick | None) -> None:
        c = self.ctx
        if tick is not None:
            c.timestamp, c.session = tick.timestamp, tick.session
        c.cash = self.portfolio.cash
        c.equity = self.portfolio.equity()
        c.positions = {s: p.quantity for s, p in self.portfolio.positions.items()}
        c.open_orders = self.broker.open_orders()

    def _process_cancels(self) -> None:
        """Cancel the strategy's requested orders (never an engine-forced exit)."""
        for order_id in self.ctx.cancel_requests:
            order = self.broker.orders.get(order_id)
            if order is not None and order.reason is ExitReason.STRATEGY:
                self.broker.cancel(order_id)
        self.ctx.cancel_requests.clear()

    def _settle_endings(self, session: date, now: pd.Timestamp) -> None:
        """Close positions and cancel orders in tickers whose last session is before `session`."""
        while self._endings and self._endings[-1][0].last_session < session:
            ending, symbol = self._endings.pop()
            self.broker.cancel_all(symbol)
            held = self.portfolio.quantity(symbol)
            if held:
                # a short gains nothing from a failure it could not have covered
                loss = ending.loss if held > 0 else 0.0
                price = self.portfolio.last_price[symbol] * (1 - loss)
                self.portfolio.apply_fill(self.broker.settle(symbol, held, price, now), session)

    def _find_unbooked(self, before: date, session: date) -> None:
        """What happened to the holdings after `before` that `_new_session(session)` doesn't book."""
        while self._watched_days and self._watched_days[-1] <= session:
            day = self._watched_days.pop()
            for symbol, kind, detail in self._watched[day] if day > before else ():
                if not self.portfolio.quantity(symbol):
                    continue
                if any(s == symbol and e.last_session < session for e, s in self._endings):
                    continue  # its life is over: `_new_session` settles it first
                if what := _unbookable(kind, detail, late=day != session):
                    self._unbooked.append(f"{day} {symbol} {what}")

    def _refuse_unbooked(self, last: date) -> None:
        """Fail if a holding's value is wrong, or can't be known because it no longer trades."""
        assert self._stale_after is not None
        found = list(self._unbooked)
        for symbol in self.portfolio.positions:
            traded = self._last_trade(symbol)
            missed = self._session_index[last] - self._session_index.get(traded, 0) if traded else math.inf
            if missed > self._stale_after:
                found.append(
                    f"{symbol} no trade since {traded}, still held at the end and not in the endings"
                )
        if found:
            more = f" and {len(found) - SHOWN} more" if len(found) > SHOWN else ""
            raise ValueError(
                f"the result would be wrong, {len(found)} events during holds can't be booked: "
                f"{'; '.join(found[:SHOWN])}{more}. Don't just leave these stocks out: that is hindsight"
            )

    def _pay_fraction(self, symbol: str, session: date, now: pd.Timestamp, paid: float) -> None:
        """Cash for the fraction of a share the day's splits left, at the last price, without costs. `paid`:
        the day's dividends for each new share, booked already; the last price still contains them."""
        held = self.portfolio.quantity(symbol)
        part = abs(held) - math.floor(abs(held) + QTY_EPSILON)
        if part > QTY_EPSILON:
            price = max(self.portfolio.last_price[symbol] - paid, 0.0)
            fill = self.broker.settle(symbol, math.copysign(part, held), price, now, ExitReason.CASH_IN_LIEU)
            self.portfolio.apply_fill(fill, session)

    def _last_trade(self, symbol: str) -> date | None:
        """The session of a stock's last bar with volume so far."""
        if symbol not in self._traded:
            rows = self.store.rows[symbol]
            self._traded[symbol] = self.store.ts[rows[self.store.values["volume"][rows] > 0]]
        times = self._traded[symbol]
        seen = int(np.searchsorted(times, self.view._now, side="right"))
        return pd.Timestamp(int(times[seen - 1]), tz="UTC").tz_convert(NY).date() if seen else None

    def _note_stale(self, session: date) -> None:
        """Say once if a held stock had no trade in more sessions than `stale_after_sessions`.
        Bars without volume don't count: Alpaca repeats a dead ticker's last price in them."""
        if self._stale_after is None:
            return
        for symbol in self.portfolio.positions:
            last = self._last_trade(symbol)
            if last is None:
                continue
            missed = self._session_index[session] - self._session_index.get(last, 0) - 1
            if missed > self._stale_after and (symbol, last) not in self._named_stale:
                self._named_stale.add((symbol, last))
                price = self.portfolio.last_price[symbol]
                self.ctx.messages.append(
                    f"{session} {symbol} {STALE_NOTE} since {last}, still counted at {price:.2f}: "
                    "halted, or the ticker ended and the endings table doesn't have it"
                )

    def _new_session(self, session: date, now: pd.Timestamp) -> None:
        self._settle_endings(session, now)
        self._note_stale(session)
        # Overnight borrow fee on shorts carried into this session.
        short = abs(self.portfolio.short_value())
        if short > 0:
            self.portfolio.charge(self.cost_model.borrow_fee(short))
        paid: dict[str, float] = defaultdict(float)  # today's dividends so far, for each share held now
        split: dict[str, None] = {}  # today's split symbols, in order
        for symbol, kind, ratio, amount in self._actions.get(session, []):
            if kind == ActionKind.SPLIT.value and ratio > 0:
                self.portfolio.apply_split(symbol, ratio)
                paid[symbol] /= ratio
                split[symbol] = None
                for o in self.broker.open_orders(symbol):  # prices/quantities are stale after a split
                    self.broker.cancel(o.id)
            elif kind == ActionKind.DIVIDEND.value:
                if self._strict and self.portfolio.quantity(symbol):
                    price = self.portfolio.last_price[symbol]
                    if amount >= price:
                        self._unbooked.append(
                            f"{session} {symbol} dividend {amount:g} at or above the last price {price:g}"
                        )
                self.portfolio.apply_dividend(symbol, amount)
                paid[symbol] += amount
        if not self.pcfg.fractional_shares:
            for symbol in split:  # after all of the day's splits and dividends, whatever their order
                self._pay_fraction(symbol, session, now, paid[symbol])

    # ---------------------------------------------------------------- decisions -> orders
    def _last_price(self, symbol: str) -> float | None:
        last = self.view.values(symbol, "close", 1)
        return float(last[0]) if len(last) else None

    def _flatten_time(self, session: date) -> pd.Timestamp:
        """Flatten time for a session (cached: called on every intraday bar)."""
        cached = self._flatten_cache.get(session)
        if cached is None:
            _, close = self.calendar.open_close(session)
            cached = close - pd.Timedelta(minutes=self.pcfg.intraday_flatten_minutes_before_close)
            self._flatten_cache[session] = cached
        return cached

    def _in_flatten_window(self, tick: Tick) -> bool:
        """Intraday only: is the next bar the last chance to exit before the flatten time?

        True when the bar after the next one would start after the flatten time, so an exit
        sent now fills at the next bar: 15:55 on 1-minute bars, 15:45 on 15-minute bars
        (earlier on half-days). Also true on a session's last bar.
        """
        if self.strategy.horizon != "intraday":
            return False
        if tick.next_timestamp is None or tick.last_of_session:
            return True
        return tick.next_timestamp + self.bar_length > self._flatten_time(tick.session)

    def _reject(self, tick: Tick, symbol: str, detail: str, requested: float, allowed: float) -> None:
        self.rejections.append(Rejection(tick.timestamp, symbol, detail, requested, allowed))

    def _orders_from(self, decision: Decision, tick: Tick) -> list[Order]:
        if decision is None:
            return []
        if isinstance(decision, dict):
            return self._orders_from_targets(decision, tick)
        return self._check_batch(list(decision), tick)

    def _orders_from_targets(self, targets: dict[str, float], tick: Tick) -> list[Order]:
        """Target weights (fraction of equity) -> orders. Symbols not listed are closed."""
        for o in self.broker.open_orders():
            if o.reason is ExitReason.STRATEGY:
                self.broker.cancel(o.id)
        weights = self._clip_targets(targets, tick)
        positions = {s: p.quantity for s, p in self.portfolio.positions.items()}
        equity = self.portfolio.equity()
        raw, issues = rebalance_orders(weights, positions, equity, self._last_price, self.pcfg)
        for issue in issues:
            self._reject(tick, issue.symbol, issue.detail, issue.requested, issue.allowed)
        return self._check_batch(raw, tick)

    def _increases(self, order: Order) -> bool:
        current = self.portfolio.quantity(order.symbol)
        return abs(current + order.side.sign * order.quantity) > abs(current) + QTY_EPSILON

    def _check_batch(self, orders: list[Order], tick: Tick) -> list[Order]:
        """Check one decision's orders; returns the accepted ones in decision order.

        Default: each order is checked against the current portfolio. With `net_pending_sells`, orders
        that reduce exposure are checked first, and the gross room of each order that adds exposure
        counts pending orders and this decision's already-accepted orders as filled. With
        `gross_counts_pending`, see `_refused_as_on_paper`.
        """
        if self.pcfg.gross_counts_pending:
            working = self.broker.open_orders()
            taken: list[Order] = []
            for order in orders:
                if (checked := self._check_order(order, tick, working=working + taken)) is not None:
                    taken.append(checked)
            return taken
        if not self.pcfg.net_pending_sells:
            return [c for o in orders if (c := self._check_order(o, tick)) is not None]
        projected = {s: p.quantity for s, p in self.portfolio.positions.items()}
        for o in self.broker.open_orders():
            projected[o.symbol] = projected.get(o.symbol, 0.0) + o.side.sign * o.remaining
        gross = self.portfolio.gross_exposure()
        for symbol, qty in list(projected.items()):
            projected[symbol] = max(qty, 0.0)  # long-only: a sell never takes a position below zero
            price = self._last_price(symbol) or 0.0
            gross += (projected[symbol] - abs(self.portfolio.quantity(symbol))) * price
        accepted: dict[int, Order] = {}
        for i in sorted(range(len(orders)), key=lambda k: self._increases(orders[k])):  # sells first
            checked = self._check_order(orders[i], tick, gross=gross)
            if checked is None:
                continue
            accepted[i] = checked
            symbol = checked.symbol
            before = projected.get(symbol, 0.0)
            projected[symbol] = max(before + checked.side.sign * checked.quantity, 0.0)
            gross += (projected[symbol] - before) * (self._last_price(symbol) or 0.0)
        return [accepted[i] for i in sorted(accepted)]

    def _clip_targets(self, targets: dict[str, float], tick: Tick) -> dict[str, float]:
        """Apply the no-short, per-position and gross limits to target weights (logging each cut)."""
        weights, issues = clip_targets(targets, self.pcfg, benchmark=self.strategy.benchmark)
        for issue in issues:
            self._reject(tick, issue.symbol, issue.detail, issue.requested, issue.allowed)
        return weights

    def _refused_as_on_paper(self, order: Order, price: float, working: list[Order]) -> str | None:
        """Why the paper risk check (`live/risk.py`, without its `net_pending_sells`) would refuse the order.

        Every held share counts until its sell has filled, `working` orders that add exposure count as filled,
        all at the last close (not at a limit). Only the rules on short positions,
        position size and gross: paper's limits in dollars, its buying power, a sleeve's own
        `max_position_fraction` and `max_gross_exposure`, and the account's value at 09:20 aren't known here.
        At the fill a purchase is still cut to the cash that is left, while paper may borrow.
        `tests/live/test_risk.py` compares the two.
        """
        held = {s: p.quantity for s, p in self.portfolio.positions.items()}
        pending = [(o.symbol, o.side.sign * o.remaining) for o in working]
        before = held.get(order.symbol, 0.0) + sum(q for s, q in pending if s == order.symbol)
        after = before + order.side.sign * order.quantity
        if after < -QTY_EPSILON and not self.pcfg.shorting_enabled:
            return "order refused whole: would go short"
        if abs(after) <= abs(before) + QTY_EPSILON:
            return None  # reduces exposure
        equity = self.portfolio.equity()
        if abs(after) * price > (self.pcfg.max_position_fraction + QTY_EPSILON) * equity:
            return "order refused whole: position limit"
        added = [(s, q) for s, q in pending if abs(held.get(s, 0.0) + q) > abs(held.get(s, 0.0))]
        others = [(s, q) for s, q in [*held.items(), *added] if s != order.symbol]
        gross = sum(abs(q) * (self._last_price(s) or 0.0) for s, q in others) + abs(after) * price
        if gross > self.pcfg.max_gross_exposure * equity + QTY_EPSILON:
            return "order refused whole: gross limit, with the purchases before it"
        return None

    def _check_order(
        self, order: Order, tick: Tick, gross: float | None = None, working: list[Order] | None = None
    ) -> Order | None:
        """Enforce limits on one strategy order; may reduce its quantity. None if rejected.

        `gross`: the gross exposure its room is measured against (default: the current portfolio's).
        `working` (`gross_counts_pending`): checked on top of these, and refused whole instead of reduced.
        """
        symbol = order.symbol
        if symbol not in self.store.rows:
            self._reject(tick, symbol, "unknown symbol", order.quantity, 0.0)
            return None
        current = self.portfolio.quantity(symbol)
        increases = self._increases(order)
        if increases and self._in_flatten_window(tick):
            self._reject(tick, symbol, "new intraday exposure too close to the close", order.quantity, 0.0)
            return None
        if increases and any(o.reason is not ExitReason.STRATEGY for o in self.broker.open_orders(symbol)):
            self._reject(tick, symbol, "position is being force-closed", order.quantity, 0.0)
            return None
        qty = order.quantity
        if order.side is Side.SELL and not self.pcfg.shorting_enabled:
            qty = min(qty, max(current, 0.0))
        price = self._last_price(symbol)
        if working is not None and price and not self.strategy.benchmark:
            if why := self._refused_as_on_paper(order, price, working):
                self._reject(tick, symbol, why, order.quantity, 0.0)
                return None
        elif increases and price and not self.strategy.benchmark:
            equity = self.portfolio.equity()
            room = self.pcfg.max_position_fraction * equity / price - abs(current)
            now = self.portfolio.gross_exposure() if gross is None else gross
            gross_room = (self.pcfg.max_gross_exposure * equity - now) / price
            qty = min(qty, max(0.0, room), max(0.0, gross_room))
        if not self.pcfg.fractional_shares:
            qty = float(math.floor(qty + 1e-9))
        if qty <= QTY_EPSILON:
            self._reject(tick, symbol, "order exceeds limits", order.quantity, 0.0)
            return None
        if qty < order.quantity - QTY_EPSILON:
            self._reject(tick, symbol, "order reduced to fit limits", order.quantity, qty)
            order.quantity = qty
        return order

    # ---------------------------------------------------------------- forced exits
    def _close(self, symbol: str, reason: ExitReason, tick: Tick) -> None:
        qty = self.portfolio.quantity(symbol)
        pending = sum(o.remaining for o in self.broker.open_orders(symbol) if o.reason is reason)
        if pending:
            return
        for o in self.broker.open_orders(symbol):
            self.broker.cancel(o.id)
        side = Side.SELL if qty > 0 else Side.BUY
        # GTC: if the symbol has no bar before the close (a halt), the exit fills at its next bar.
        self.broker.submit(Order(symbol, side, abs(qty), tif=TimeInForce.GTC, reason=reason), tick.timestamp)

    def _forced_exits(self, tick: Tick) -> None:
        if self.strategy.horizon == "intraday" and self._in_flatten_window(tick):
            # Pending strategy orders could still open a position after the flatten point (e.g. a
            # limit entry sent earlier that fills late), so they are cancelled too.
            for o in self.broker.open_orders():
                if o.reason is ExitReason.STRATEGY:
                    self.broker.cancel(o.id)
            for symbol in list(self.portfolio.positions):
                self._close(symbol, ExitReason.FORCED_INTRADAY_CLOSE, tick)
            return
        if not self.portfolio.positions:
            return
        if self.strategy.benchmark or tick.next_session is None:
            return
        next_index = self._session_index[tick.next_session]
        for symbol, pos in list(self.portfolio.positions.items()):
            age_at_next = next_index - self._session_index[pos.opened_session]
            if age_at_next >= self.pcfg.max_holding_days:
                self._close(symbol, ExitReason.FORCED_HOLDING_LIMIT, tick)
