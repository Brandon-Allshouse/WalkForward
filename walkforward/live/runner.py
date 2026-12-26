"""Live paper runner: one `SleeveRunner` per strategy and paper account (SPEC §8.2, §12.2).

Daily sleeves (the champion, swing on daily bars):
  decide (after the close, once SIP bars are final) -> orders stored as `new` for the next open;
  submit (before the open) -> reconcile, ask Alpaca for splits and new symbols, risk-check and send the
  orders (`order_type`: marketable day limits in every sleeve today; limit-on-open is supported);
  fill check (after the open) -> cancel what did not fill, sync fills, reconcile.
  With `buy_after_sells` (opt-in), purchases that don't fit beside the shares still held wait for the sales:
  from the open on `watch` and `check` put them through every check again each minute, until a deadline.
Intraday sleeves: a minute loop during regular hours -> poll bars, decide on each new bar, risk-check
and send marketable limits, flatten before the close (chasing the price if an exit doesn't fill). What an
outage left open over a close is sold the same way from the next session's first poll on.
Both: reconcile at start, every few minutes and at the end of the day; end-of-day summary.

Safety, checked before any order: startup reconciliation passed, no `STOP` file (kill switch:
cancels working orders except newer exits of `flatten`, sends nothing; `<state_dir>/STOP` for all sleeves
or `<state_dir>/<sleeve>/STOP`;
not halted (daily loss limit or a reconciliation mismatch halt a sleeve until `wf paper resume`),
in both cases an order the broker doesn't know isn't sent again (except exits of `flatten`, see `_hold`),
broker clock within the allowed drift, fresh data (stale bars block new entries). Every decision,
order, veto and fill is logged with the price at decision time.
"""

from __future__ import annotations

import json
import logging
import math
import time
from collections import defaultdict
from collections.abc import Callable, Hashable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from datetime import time as time_of_day
from pathlib import Path
from statistics import mean, stdev
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd

from walkforward.config import LiveOrderType, PaperConfig, RunConfig, SleeveConfig, SystemConfig
from walkforward.data.bars import session_dates
from walkforward.data.calendar import MarketCalendar
from walkforward.data.sources.base import ActionKind
from walkforward.data.universe import members_on
from walkforward.engine.orders import ExitReason, Order, OrderType, Side, TimeInForce
from walkforward.live.brokers.base import (
    Account,
    Broker,
    BrokerError,
    BrokerOrder,
    BrokerPosition,
    LiveOrderKind,
    LiveTif,
    OrderState,
)
from walkforward.live.driver import (
    AccountView,
    Step,
    StrategyDriver,
    market_limit,
    strategy_version,
    to_intent,
)
from walkforward.live.fits import check_fit
from walkforward.live.fractions import refusal, under_minimum
from walkforward.live.inputs import SleeveData, Window
from walkforward.live.oms import (
    EPS,
    HELD_ENTRY,
    HELD_FOR_CHECKS,
    HELD_REFUSED,
    HELD_SALE_KEY,
    REFUSED_KEY,
    FillRecord,
    OrderIntent,
    OrderManager,
    StoredOrder,
    client_order_id,
)
from walkforward.live.reconcile import (
    QTY_TOLERANCE,
    ReconcileReport,
    clock_drift_seconds,
    is_stale,
    reconcile,
)
from walkforward.live.risk import NO_ENTRIES, RiskContext, RiskManager, RiskVeto
from walkforward.live.state_owner import owner_of
from walkforward.monitoring.alerts import Alerter, Level
from walkforward.strategies.registry import build_strategy

log = logging.getLogger(__name__)

PAPER_BROKERS = frozenset({"alpaca_paper", "sim"})  # where a sleeve with a holding exception may trade
HELD_OVER_KEY = "held_over"  # the last session that began with positions left by an outage
FLATTEN_KEY = "flatten:"  # + client order id: an exit that `flatten` made
CANCEL_POLL_SECONDS = 0.25  # how often to re-read an order while waiting for its cancel

# A daily sleeve warns if at least this share of its symbols has no bar for the session it decides on. A few
# stocks of a wide universe are halted or just delisted on a normal day; one symbol in twenty is not normal.
MISSING_BARS_SHARE = 0.05
MISSING_BARS_LISTED = 10  # symbols named in that warning

HALT_KEY = "halted"
LOSS_KEY = "loss_limit"  # "<session> pending" from a loss trip until every position has its exit, then "done"
LOSS_AGAIN_SECONDS = 5.0  # a loss beyond the limit is read a second time after this pause
LOSS_SEEN_FOR = timedelta(minutes=3)  # a daily sleeve's first look needs no pause for the second this long
SPLIT_AGAIN = timedelta(minutes=5)  # before an automatic exit, ask for splits this often at most: a question
# without an answer holds up every sleeve for `paper.split_check_seconds`
EXIT_AGAIN = timedelta(minutes=5)  # an unfinished loss exit leaves a working order in place this long
UNSENT_EXIT_FOR = timedelta(minutes=2)  # a `flatten` exit stored but not sent: its risk check may still run
LAST_TICK_KEY = "last_tick"
ORDER_STOPPED = "order not sent: split or new symbol"
LAST_SUBMIT = time_of_day(9, 27)  # New York: the daily sleeves' orders start going out by then at the latest
EVENING_CLOSES_KEY = "evening_closes"  # a daily sleeve's newest closes of the stocks with unsent orders
WAITING_KEY = "waiting:"  # + order id: a purchase that waits for the sales: the day it may go out, and why
GIVEN_UP_TOLD_KEY = "given_up_told:"  # + order id
GIVEN_UP_KEY = "given_up"  # orders without an answer that are not sent again, until an alert has told it
PROBLEM_KEY = "strategy_problem"  # the last session on which a strategy's `problem` was told
ROOM_RULES = ("gross", "buying_power")  # what a filled sale can make room for
DUST_KEY = "dust"  # leftovers under $1 that have been reported
EQUITY_START_KEY = "equity_start"  # first equity on record: the sleeve's forward P&L baseline


def _shows_split(pos: BrokerPosition, ratio: float) -> bool:
    """Is the price since the last close nearer to the split's than to none? Yes if that close is unknown, or
    if it is itself so far from the entry price: then Alpaca has divided that close, but not the shares."""
    if not pos.last_close:
        return True
    moves = [pos.market_value / pos.quantity / pos.last_close]
    if pos.avg_entry_price:
        moves.append(pos.last_close / pos.avg_entry_price)
    between: float = ratio**-0.5
    return any(m < between if ratio > 1 else m > between for m in moves)


DayPrices = Callable[[list[str], date], Mapping[str, float]]  # a session's official opens, or closes


class SplitsUnknownError(RuntimeError):
    """Alpaca didn't say whether a stock has split."""


class LateBarsError(RuntimeError):
    """The bars a daily sleeve would decide on don't reach the session (yet)."""


@dataclass(frozen=True)
class OpenFills:
    """A daily sleeve's orders decided at one close and filled the next session, split at that session's open
    (bps, + = worse for us, each order counted once). Only the second part can be a cost: the first is the
    market's move, which the backtest, filling at the open too, has as well."""

    orders: int
    overnight_bps: float  # last close to the open
    open_bps: float  # the open to our fill
    open_se: float | None  # its standard error, from two orders up
    without_open: int = 0  # orders left out: no opening price

    def line(self) -> str:
        text = (
            f"{self.orders} order{'s' if self.orders != 1 else ''}: "
            f"overnight move {self.overnight_bps:+.1f} bps (the market, not a cost), "
            f"filled {self.open_bps:+.1f} bps against the open"
        )
        if self.open_se is not None:
            text += f" (standard error {self.open_se:.1f})"
        if self.without_open:
            text += f", {self.without_open} without an opening price"
        return text


def open_fills(fills: list[FillRecord], opens: Mapping[str, float]) -> OpenFills | None:
    """Split one session's fills at the open, per order (partial fills averaged); None without any price."""
    by_order: dict[str, list[FillRecord]] = {}
    for f in fills:
        by_order.setdefault(f.client_order_id, []).append(f)
    overnight, against_open, missing = [], [], 0
    for parts in by_order.values():
        first = parts[0]
        opened = opens.get(first.symbol, float("nan"))
        if not opened > 0:
            missing += 1
            continue
        price = sum(p.quantity * p.price for p in parts) / sum(p.quantity for p in parts)
        overnight.append(first.side.sign * (opened / first.decision_price - 1) * 1e4)
        against_open.append(first.side.sign * (price / opened - 1) * 1e4)
    n = len(against_open)
    if not n:
        return None
    se = stdev(against_open) / math.sqrt(n) if n > 1 else None
    return OpenFills(n, mean(overnight), mean(against_open), se, missing)


@dataclass
class DayReport:
    """One sleeve's end of day, for the summary."""

    sleeve: str
    session: date
    equity: float | None = None
    day_pnl: float | None = None
    fills: int = 0
    slippage_bps: float | None = None  # mean vs decision price (stops: the stop price), weighted by dollars
    overnight: bool = False  # decided at the close before, so `slippage_bps` includes the overnight move
    at_open: OpenFills | None = None  # the overnight move and the fill against the open, apart
    open_positions: int = 0
    notes: list[str] = field(default_factory=list)

    def line(self) -> str:
        if self.equity is None:
            return f"{self.sleeve}: " + ("; ".join(self.notes) or "no data")
        parts = [f"{self.sleeve}: equity {self.equity:,.0f}"]
        if self.day_pnl is not None:
            parts.append(f"day {self.day_pnl:+,.0f}")
        parts.append(f"{self.fills} fills")
        if self.at_open is not None:
            parts.append(self.at_open.line())
        elif self.slippage_bps is not None:
            what = "{:+.1f} bps against the last close" if self.overnight else "slippage {:+.1f} bps"
            parts.append(what.format(self.slippage_bps))
        parts.append(f"{self.open_positions} positions")
        return ", ".join(parts) + ("".join(f"\n  - {n}" for n in self.notes))


# At the broker, but without a chance to fill (Alpaca's words): such an exit closes nothing.
NOT_WORKING = frozenset({"pending_cancel", "done_for_day", "suspended"})


def listing(orders: list[StoredOrder]) -> str:
    return ", ".join(f"{o.side.value} {o.quantity:g} {o.symbol}" for o in orders)


def _action_text(action: Mapping[Hashable, Any]) -> str:
    split = action["kind"] == ActionKind.SPLIT.value
    what = f"split, {action['ratio']:g} new shares for one old" if split else "new symbol"
    return f"{what}, {action['ex_date']}"


def unclear_text(order: StoredOrder) -> str:
    return (
        f"the fate of the order in {order.symbol} is unclear, check Alpaca's website "
        f"({order.side.value} {order.quantity:g}, no answer when it was sent)"
    )


class SleeveRunner:
    def __init__(
        self,
        cfg: SleeveConfig,
        run: RunConfig,
        system: SystemConfig,
        broker: Broker,
        data: SleeveData,
        alerter: Alerter,
        calendar: MarketCalendar,
        *,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.cfg = cfg
        self.sleep = sleep
        self.run = run
        self.paper: PaperConfig = system.paper
        self.system = system
        self.broker = broker
        self.data = data
        self.alerter = alerter
        self.calendar = calendar
        self.now = now
        self.version = strategy_version(run)
        self.dir = self.paper.state_dir / cfg.name
        self.oms = OrderManager(
            self.dir / "oms.sqlite", broker, sleeve=cfg.name, strategy_version=self.version, now=now,
            hold=self._hold,
            on_never_arrived=self._never_arrived,
            on_refused_filled=self._refused_filled,
            on_cancel_failed=self._cancel_failed,
            on_trouble=self._order_trouble,
            day_over=self._day_over,
        )  # fmt: skip
        self.risk = RiskManager(cfg.risk)
        self.pcfg = check_fit(cfg, run, system)
        if cfg.holding_exception is not None and broker.name not in PAPER_BROKERS:
            raise ValueError(f"{cfg.name}: a holding_exception is for paper only, not for {broker.name}")
        self.intraday = run.timeframe.is_intraday
        self.ready = False
        self.clock_drift: float | None = None  # of a passed start check, until the service has looked at it
        self._last_reconcile: datetime | None = None
        self.unclear: list[StoredOrder] = []  # after `flatten`: sent, but the broker doesn't know them
        self.not_closed: list[str] = []  # after `flatten`: what a person must look at
        self._named: set[str] = set()
        self._by_hand = False  # a person's `flatten` is running: the only one to send under a STOP file
        self._loss_seen: datetime | None = None  # a daily sleeve's first look at a loss beyond the limit
        self._splits: dict[str, tuple[date, float]] = {}  # listed ones: (session, new shares for one old)
        self._split_asked: datetime | None = None
        self._split_unanswered: date | None = None  # the session of a question without an answer
        self._stop_noted = False  # the kill switch has been alerted
        self._loss_noted: date | None = None  # the last session with a loss alert under a STOP file
        self._prices: dict[str, float] = {}
        self._blocked = False  # Alpaca has blocked the account (as last read)
        self._block_noted = False
        self.unfinished: str | None = None  # why the last `submit_pending` needs another try
        self._refused: dict[str, date] = {}  # orders a check has refused, and when
        self._splits_known: set[tuple[date, str]] = set()  # stocks with an answer after the open that day
        self._held_up: str | None = None  # why the last minute's waiting purchases could not be tried

    # ---------------------------------------------------------------- guards
    def halted(self) -> str | None:
        return self.oms.get_value(HALT_KEY) or None

    def halt(self, reason: str) -> None:
        self.ready = False  # after `resume` the startup check comes first (`recover`); exits don't ask for it
        if self.halted():
            return
        self.oms.set_value(HALT_KEY, reason)
        self.oms.log_event("halt", reason=reason)
        self.alerter.critical(
            f"{self.cfg.name} halted", f"{reason}\nResume with `wf paper resume {self.cfg.name}`."
        )
        self._cancel_entries("halt")

    def resume(self) -> None:
        self.oms.set_value(HALT_KEY, "")
        self.oms.set_value(LOSS_KEY, "")  # an unfinished loss exit ends here
        self.oms.log_event("resume")

    def stop_file(self) -> Path | None:
        for path in (self.paper.state_dir / "STOP", self.dir / "STOP"):
            if path.exists():
                return path
        return None

    def _hold(self, order: StoredOrder) -> str | None:
        """Why an order that the broker doesn't know must not be sent again now (`_not_now`). One that is
        `_out_of_time` or `_past_fill_check` counts as refused from now on: that halts nothing, and `sync`
        cancels it if it turns up."""
        if self._out_of_time(order) or self._past_fill_check(order):
            self._give_up(order)
            return HELD_REFUSED
        return self._not_now(order)

    def _not_now(self, order: StoredOrder) -> str | None:
        """`_hold` for the order itself.

        Until the fill check a daily sleeve's order goes out only through a step with every check:
        `submit_pending` before the open, `_send_silent_again` after it.

        An exit made by `flatten` protects: it is sent again despite a halt, and under a STOP file by
        `flatten` itself. But only while it does no more than close the position the broker shows now."""
        # first: this reason doesn't halt the sleeve, also not after the close
        if (self.risk.no_entries is not None or self._blocked) and order.side is Side.BUY:
            position = self.broker.positions().get(order.symbol)
            if position is None or position.quantity >= 0:  # else it covers a short
                return HELD_ENTRY
        now = self.now()
        session = now.astimezone(ZoneInfo(self.paper.timezone)).date()
        if not self.calendar.is_session(session) or now >= self.calendar.open_close(session)[1]:
            return "not sent again: the session is over"
        closing = self._flattened_at(order) is not None
        stopped = self.stop_file() is not None and not (closing and self._by_hand)
        if stopped or (self.halted() and not closing):
            return "not sent again while the sleeve is stopped or halted"
        if closing and not self._only_closes(order.symbol, order.side, order.quantity, order.client_order_id):
            return "not sent again: it would do more than close the position"
        if closing and self.halted() and not self._by_hand:
            there = self.broker.positions().get(order.symbol)
            ours = self.oms.expected_positions().get(order.symbol, 0.0)
            if abs((0.0 if there is None else there.quantity) - ours) > QTY_TOLERANCE:
                return "not sent again: the number of shares is in doubt"
        early = now < self.calendar.open_close(session)[0] or self._ordinary(order)
        return HELD_FOR_CHECKS if early and not self.intraday and not closing else None

    def _flattened_at(self, order: StoredOrder) -> datetime | None:
        """When `flatten` last wanted this exit; None: another order."""
        at = self.oms.get_value(FLATTEN_KEY + order.client_order_id)
        return None if at is None else datetime.fromisoformat(at)

    def _mark_flattened(self, order: StoredOrder) -> None:
        self.oms.set_value(FLATTEN_KEY + order.client_order_id, self.now().isoformat())

    def _only_closes(self, symbol: str, side: Side, quantity: float, cid: str | None = None) -> bool:
        """Does an order (`cid`, if it is stored) do no more than close the position? Counted together with
        every other open order on the same side, also those placed on the website."""
        ours = self.oms.orders(open_only=True)
        known = {o.client_order_id for o in ours}
        others: list[tuple[StoredOrder | BrokerOrder, float]] = [
            (o, o.remaining) for o in ours if o.client_order_id != cid
        ]
        others += [
            (b, b.quantity - b.filled_quantity)
            for b in self.broker.open_orders()
            if b.client_order_id not in known
        ]
        rest = sum(q for o, q in others if (o.symbol, o.side) == (symbol, side))
        position = self.broker.positions().get(symbol)
        room = 0.0 if position is None else -side.sign * position.quantity
        return quantity + rest <= room + EPS

    def _never_arrived(self, order: StoredOrder) -> None:
        if self.oms.get_value(GIVEN_UP_TOLD_KEY + order.client_order_id) is not None:
            return
        self.alerter.critical(
            f"{self.cfg.name}: order never reached the broker",
            f"{order.side.value} {order.quantity:g} {order.symbol}, sent on an earlier day, is closed in our "
            "book and not sent again",
        )

    def _refused_filled(self, order: StoredOrder) -> None:
        rest = "Any rest is being cancelled; the" if order.remaining > EPS else "The"
        self.alerter.critical(
            f"{self.cfg.name}: refused order was filled",
            f"{order.side.value} {order.quantity:g} {order.symbol}: {order.filled_quantity:g} shares traded. "
            "The order had got no answer, then a check refused it or its time ran out, but it had reached "
            "Alpaca. "
            f"{rest} fill is in our book",
        )

    def _order_trouble(self, order: StoredOrder, why: str) -> None:
        self.alerter.critical(
            f"{self.cfg.name}: order in trouble",
            f"{order.side.value} {order.quantity:g} {order.symbol}: {why}. {order.filled_quantity:g} shares "
            "traded. The other orders go on. Compare this order and the position on Alpaca's website",
        )

    def _day_over(self, sent: datetime) -> bool:
        """Is it a later day than the session for which a day order sent at `sent` counts?"""
        tz = ZoneInfo(self.paper.timezone)
        day = sent.astimezone(tz).date()
        if not self.calendar.is_session(day) or sent >= self.calendar.open_close(day)[1]:
            day = self.calendar.next_session(day)
        return self.now().astimezone(tz).date() > day

    def _being_sent(self, order: StoredOrder) -> bool:
        """Stored by `flatten` a moment ago, perhaps in another process, and not sent yet."""
        made = self._flattened_at(order)
        return order.state is OrderState.NEW and made is not None and self.now() - made <= UNSENT_EXIT_FOR

    def _cancel_entries(self, why: str) -> list[StoredOrder]:
        """Stopped or halted: cancel every working order except those that only close a position (protective
        stops, exits), and return these. An order not sent yet (`new`) goes too, unless `_being_sent`; a
        daily sleeve's exit whose morning is still to come (`_can_wait`) is only held back.

        The broker's position decides, not our book, and together the kept orders never exceed it: the newest
        stay, orders placed on the website count first. Every check repeats this, so a stop whose shares were
        sold elsewhere goes too, and a failed cancel is tried again."""
        self._drop_held_sales()
        if not self.oms.orders(open_only=True):
            return []
        kept: list[StoredOrder] = []
        held: list[StoredOrder] = []
        lost: list[StoredOrder] = []
        drop: list[StoredOrder] = []
        too_large: list[StoredOrder] = []
        try:
            # Positions before orders: a fill in between makes an order look smaller, never too large.
            room = {s: p.quantity for s, p in self.broker.positions().items()}
            there = {o.client_order_id: o for o in self.broker.open_orders()}
        except BrokerError as exc:
            self._cancel_failed(exc)
            return []
        ours = self.oms.orders(open_only=True)
        self._less_website_orders(room, there, {o.client_order_id for o in ours})
        waiting = [] if self._loss_pending() else [o for o in ours if self._unsent_for_the_day(o)]
        for o in [*reversed([o for o in ours if o not in waiting]), *reversed(waiting)]:  # sent ones first
            if self._being_sent(o):
                continue
            seen = there.get(o.client_order_id)
            size = o.remaining if seen is None else seen.quantity - seen.filled_quantity
            left = -o.side.sign * room.get(o.symbol, 0.0)
            if o.state is not OrderState.NEW and size <= left + EPS:
                room[o.symbol] = room.get(o.symbol, 0.0) + o.side.sign * size
                kept.append(o)
                continue
            if o in waiting and size <= left + EPS:
                room[o.symbol] = room.get(o.symbol, 0.0) + o.side.sign * size
                if self._can_wait(o):
                    held.append(o)
                    continue
                lost.append(o)
            drop.append(o)
            if seen is not None and left > 0:
                too_large.append(o)
        gone = {o.client_order_id for o in drop}
        stays = {o.client_order_id for o in held}
        try:
            # One sent since then is another process's `flatten`: the next check looks at it.
            self.oms.cancel_all(
                lambda o: (
                    self._being_sent(o)
                    or o.client_order_id in stays
                    or (o.state is not OrderState.NEW and o.client_order_id not in gone)
                )
            )
        except BrokerError as exc:
            self._cancel_failed(exc)
        if n := sum(o.state is OrderState.NEW or o.client_order_id in there for o in drop):
            self.oms.log_event("cancel_all", why=why, orders=n)
        if too_large:
            self.alerter.critical(
                f"{self.cfg.name}: exit cancelled",
                f"{listing(too_large)}: more than Alpaca's position, counted with the other open orders. "
                "The shares may have no stop now: check Alpaca's website",
            )
        self._hold_sales(held[::-1], why)
        self._sales_not_made(lost[::-1])
        return kept[::-1]

    @staticmethod
    def _less_website_orders(
        room: dict[str, float], there: Mapping[str, BrokerOrder], ours: set[str]
    ) -> None:
        """Take off what orders placed on the website already close. Not one for an amount in dollars: how
        much it closes isn't known, and for $50 our stop for the whole position must not go."""
        for cid in there.keys() - ours:
            web = there[cid]
            if not math.isfinite(web.quantity):
                continue
            left = -web.side.sign * room.get(web.symbol, 0.0)
            if left > 0:
                room[web.symbol] = room.get(web.symbol, 0.0) + web.side.sign * min(
                    left, web.quantity - web.filled_quantity
                )

    def _unsent_for_the_day(self, order: StoredOrder) -> bool:
        return order.state is OrderState.NEW and self._ordinary(order)

    def _can_wait(self, order: StoredOrder) -> bool:
        """Can an unsent exit still go out on the one morning it was decided for? One held back already waits
        until the last try of that morning is over."""
        tz = ZoneInfo(self.paper.timezone)
        held = self.oms.get_value(HELD_SALE_KEY + order.client_order_id) is not None
        end = LAST_SUBMIT if held else self.paper.submit_time
        return self.now() < datetime.combine(self.calendar.next_session(order.session), end, tz)

    def _hold_sales(self, orders: list[StoredOrder], why: str) -> None:
        new = [o for o in orders if self.oms.get_value(HELD_SALE_KEY + o.client_order_id) is None]
        if not new:
            return
        self.alerter.critical(
            f"{self.cfg.name}: sales held back",
            f"{listing(new)}. Not sent while the {why} lasts. If it ends before "
            f"{self.paper.submit_time:%H:%M} ET on {self.calendar.next_session(new[-1].session)}, they go "
            "out then, after every check. Else they are cancelled and the positions stay. Unsent purchases "
            "are cancelled now and don't come back",
        )
        for o in new:
            self.oms.set_value(HELD_SALE_KEY + o.client_order_id, why)
            self.oms.log_event("held_sale", client_order_id=o.client_order_id, symbol=o.symbol, why=why)

    def _drop_held_sales(self) -> None:
        """Cancel the exits that were held back and whose morning is over, also if the sleeve trades again:
        the strategy or the holding limit decides anew, on today's position and price."""
        late = [
            o
            for o in self.oms.orders(open_only=True)
            if o.state is OrderState.NEW
            and self.oms.get_value(HELD_SALE_KEY + o.client_order_id) is not None
            and not self._can_wait(o)
        ]
        for o in late:
            self.oms.cancel(o.client_order_id)
            self.oms.log_event("too_late", client_order_id=o.client_order_id, symbol=o.symbol)
        self._sales_not_made(late)

    def _sales_not_made(self, orders: list[StoredOrder]) -> None:
        if orders:
            self.alerter.critical(
                f"{self.cfg.name}: sales not made",
                f"{listing(orders)}, cancelled because of a halt or a STOP file. The positions stay until "
                "the strategy or the holding limit sells them; `paper flatten` closes every position now",
            )

    def _cancel_failed(self, exc: BrokerError) -> None:
        self.alerter.critical(f"{self.cfg.name}: cancel failed", f"{exc}. The next check tries again.")

    def _name_unprotected(self, session: date) -> None:
        """An intraday sleeve that is stopped or halted: name once a session each position that the working
        stops and exits don't cover in full. Nothing else sells it before the close."""
        cover: dict[tuple[str, Side], float] = {}
        positions = self.broker.positions()
        dust = self._dust(positions)
        for o in self.broker.open_orders():
            if o.detail not in NOT_WORKING:
                size = o.quantity - o.filled_quantity if math.isfinite(o.quantity) else 0.0  # in dollars
                cover[o.symbol, o.side] = cover.get((o.symbol, o.side), 0.0) + size
        texts = []
        for symbol, pos in sorted(positions.items()):
            covered = cover.get((symbol, Side.SELL if pos.quantity > 0 else Side.BUY), 0.0)
            key = f"{session} unprotected {symbol}"
            if symbol in dust or abs(pos.quantity) <= covered + QTY_TOLERANCE or key in self._named:
                continue
            self._named.add(key)
            texts.append(f"{symbol}: {pos.quantity:g} shares, protected {covered:g}")
        if texts:
            self.alerter.critical(
                f"{self.cfg.name}: not fully protected",
                "; ".join(texts) + ". No working stop or exit covers the rest: `paper flatten` closes it, "
                "or set a stop on Alpaca's website",
            )

    def startup(self) -> bool:
        """Crash recovery: refuse to trade until the broker clock and account check out."""
        self._drop_waiting()
        now = self.now()
        try:
            drift = clock_drift_seconds(self.broker, now)
            if abs(drift) > self.paper.max_clock_drift_seconds:
                self.halt(
                    f"host clock is {drift:+.1f} s off the broker's "
                    f"(max {self.paper.max_clock_drift_seconds:g})"
                )
                return False
            self.clock_drift = drift
            report = self.reconcile(now)
        except BrokerError as exc:
            self.alerter.critical(f"{self.cfg.name}: broker unavailable at startup", str(exc))
            return False
        self.ready = report.ok and not self.halted()
        if self.oms.get_value(EQUITY_START_KEY) is None and report.ok:
            self.oms.set_value(EQUITY_START_KEY, repr(report.equity))
        self.oms.log_event("startup", ok=self.ready, version=self.version)
        return self.ready

    def recover(self) -> bool:
        """Before each job: a sleeve that could not start (the broker was down, or it was halted and has been
        resumed since) tries again, instead of staying out until someone restarts the service."""
        if self.halted():  # perhaps by another process, `paper eod` for example
            self.ready = False
        if self.ready or self.halted() or self.stop_file() is not None:
            return self.ready
        if self.startup():
            self.alerter.info(f"{self.cfg.name}: ready again", "the startup checks now pass")
        return self.ready

    def reconcile(self, now: datetime) -> ReconcileReport:
        self._give_up_silent()
        report = reconcile(self.oms, self.broker, now, sell_fee_bps=self.paper.sell_fee_bps)
        self._last_reconcile = now
        self.oms.log_event("reconcile", ok=report.ok, summary=report.summary())
        if not report.ok:
            self.halt(f"reconciliation mismatch: {report.summary()}")
        elif report.mismatches:
            self.alerter.warn(f"{self.cfg.name}: reconciliation warning", report.summary())
        return report

    def can_trade(self) -> bool:
        """No while a STOP file is there or the sleeve is halted; then its entries are cancelled.

        Ends an unfinished loss exit under a STOP file (the limit is judged afresh when it is gone), and one
        without a halt: the runner died between the two, and a later halt for another reason must not sell."""
        self._drop_held_sales()
        stop = self.stop_file()
        if (stop or not self.halted()) and (self.oms.get_value(LOSS_KEY) or "").endswith(" pending"):
            self.oms.set_value(LOSS_KEY, "")
        kept = (
            self._cancel_entries("halt" if stop is None else "kill switch") if stop or self.halted() else []
        )
        if stop is None:
            self._stop_noted = False
            return self.ready and not self.halted()
        if not self._stop_noted:
            self._stop_noted = True
            text = f"{stop} exists: no orders until it is removed. Positions stay, also over the close"
            if kept:
                text += f"\nstill working, as they only close positions: {listing(kept)}"
            self.alerter.critical(f"{self.cfg.name}: kill switch", text)
        return False

    def check(self, now: datetime) -> None:
        """A daily sleeve's check during the session, every `reconcile_minutes` (an intraday one: `cycle`)."""
        self._drop_waiting()
        self.reconcile(now)
        self.can_trade()  # a new STOP file: cancels the entries
        self._check_loss()
        self._send_silent_again()
        self._buy_waiting()
        self._alert_block()

    def watch(self, now: datetime) -> None:
        """A daily sleeve, every minute between two checks, from the time its orders go out: a new STOP file
        cancels the entries; a loss seen by the last check is confirmed, an unfinished loss exit goes on.
        An order that is refused or given up is looked for: it may arrive late, or its cancel have failed."""
        self._drop_waiting()
        self._give_up_silent()
        try:
            self.oms.cancel_refused()
        except BrokerError as exc:  # a minute later again
            log.warning("%s: refused orders not looked for: %s", self.cfg.name, exc)
        finally:  # any other error is raised after the checks
            self._watch_limits(now)

    def _watch_limits(self, now: datetime) -> None:
        self.can_trade()
        open_, close = self.calendar.open_close(now.astimezone(ZoneInfo(self.paper.timezone)).date())
        if open_ <= pd.Timestamp(now) < close and (self._loss_seen is not None or self._loss_pending()):
            self._check_loss()
        self._send_silent_again()
        self._buy_waiting()
        self._alert_block()

    # ---------------------------------------------------------------- purchases that wait for the sales
    def waiting(self) -> list[StoredOrder]:
        """Purchases not sent yet that wait for the sales, in the decision's order."""
        return [
            o
            for o in self.oms.orders(open_only=True)
            if o.state is OrderState.NEW and self.oms.get_value(WAITING_KEY + o.client_order_id) is not None
        ]

    def _buying_time(self, at: datetime, *, started: bool = True) -> bool:
        """Is this one of the minutes in which waiting purchases may go out? Not `started`: or before."""
        rule = self.cfg.buy_after_sells
        local = at.astimezone(ZoneInfo(self.paper.timezone))
        if rule is None or not self.calendar.is_session(local.date()):
            return False
        minute = pd.Timestamp(at).floor("min")
        open_, close = self.calendar.open_close(local.date())
        if minute > open_ + pd.Timedelta(minutes=rule.last_minute) or minute >= close:
            return False
        begun = minute >= open_ + pd.Timedelta(minutes=rule.first_minute)
        return local.time() < self.paper.fill_check_time and (begun or not started)

    def _waits(self, order: StoredOrder, veto: RiskVeto, now: datetime) -> bool:
        """Does this refused order wait for the sales? Then it is marked with today's date: left over, it must
        not go out on another day (`_drop_waiting`), nor get a new limit in the evening (`_renew_unsent`)."""
        if (
            veto.rule not in ROOM_RULES
            or order.side is not Side.BUY
            or order.state is not OrderState.NEW
            or not self._buying_time(now, started=False)
        ):
            return False
        key = WAITING_KEY + order.client_order_id
        known = self.oms.get_value(key) is not None
        day = now.astimezone(ZoneInfo(self.paper.timezone)).date().isoformat()
        self.oms.set_value(key, json.dumps({"day": day, "rule": veto.rule, "detail": veto.detail}))
        if not known:
            self.oms.log_event(
                "waits", client_order_id=order.client_order_id, rule=veto.rule, detail=veto.detail
            )
        return True

    def _out_of_time(self, order: StoredOrder) -> bool:
        """A purchase that waited, went out without an answer and is unknown to the broker after the last
        minute: sent again now, it would pass no check, and after the fill check nothing would cancel it."""
        marked = self.oms.get_value(WAITING_KEY + order.client_order_id) is not None
        return marked and not self._buying_time(self.now(), started=False)

    def _drop_waiting(self, *, over: bool = False) -> None:
        """Cancel the purchases whose time to wait is `over`: from the fill check on, or on a later day. Every
        job of a daily sleeve asks first, before the broker: after a restart, a sleep over the deadline or
        with the switch turned off again, none may go out late. One sent without an answer is given up: never
        sent again, and cancelled if it turns up. One alert names them all, also one that has turned up and
        been cancelled since; not one that has traded, which has an alert of its own."""
        orders = [
            o
            for o in self.oms.orders(open_only=True)
            if o.state in (OrderState.NEW, OrderState.SUBMITTED)
            and self.oms.get_value(WAITING_KEY + o.client_order_id) is not None
        ]
        known = {o.client_order_id for o in orders}
        given_up = [
            o
            for cid in self._given_up()
            if self.oms.get_value(WAITING_KEY + cid) is not None and (o := self.oms.get(cid)) is not None
        ]
        orders += [o for o in given_up if o.client_order_id not in known]
        if not orders:
            self._held_up = None
            return
        now = self.now().astimezone(ZoneInfo(self.paper.timezone))
        texts: list[str] = []
        told: list[str] = []
        unclear = False
        for o in orders:
            mark = json.loads(self.oms.get_value(WAITING_KEY + o.client_order_id) or "{}")
            if not over and mark["day"] == f"{now.date()}" and now.time() < self.paper.fill_check_time:
                continue
            if o.state is not OrderState.NEW:
                if o.state is OrderState.SUBMITTED and self._is_refused(o) and o not in given_up:
                    continue  # told before, or refused by a check that told it
                self._give_up(o)
                told.append(o.client_order_id)
                if o.state is OrderState.SUBMITTED:
                    unclear = True
                    why = "no answer from Alpaca: not sent again, and cancelled if it turns up there"
                    texts.append(f"{o.side} {o.quantity:g} {o.symbol} ({why})")
                elif o.filled_quantity <= EPS:
                    texts.append(f"{o.side} {o.quantity:g} {o.symbol} (arrived late, cancelled unfilled)")
                continue
            self.oms.cancel(o.client_order_id)
            self.oms.log_event(
                "veto", client_order_id=o.client_order_id, rule=mark["rule"], detail=mark["detail"]
            )
            texts.append(f"{o.side} {o.quantity:g} {o.symbol} ({mark['detail']})")
        if texts:
            why = f" Last problem: {self._held_up}." if self._held_up else ""
            self.alerter.warn(
                f"{self.cfg.name}: {len(texts)} purchase{'s' if len(texts) != 1 else ''} not made"
                + (" or not confirmed" if unclear else ""),
                f"{'; '.join(texts)}. They waited for the sales and did not get out in time.{why}",
            )
        if told:
            self._told(told)

    def _buy_waiting(self) -> None:
        """Once a minute, from the open to the deadline: each waiting purchase through every check again, in
        the decision's order. A broker without an answer is no alert: the next minute tries again, and
        `_drop_waiting` tells what was not bought."""
        if not self._may_buy():
            return
        if not self._buying_time(self.now()):
            self._look_for_silent()
            return
        today = self.now().astimezone(ZoneInfo(self.paper.timezone)).date()
        orders = [o for o in self.waiting() if self._refused.get(o.client_order_id) != today]
        if not orders:
            return
        try:
            self._held_up = self._try_waiting(orders)
        except (BrokerError, SplitsUnknownError) as exc:
            self._held_up = f"{type(exc).__name__}: {exc}"
        if self._held_up is not None:
            log.warning("%s: waiting purchases held up: %s", self.cfg.name, self._held_up)

    def _look_for_silent(self) -> None:
        """After the last minute: did the last purchase without an answer arrive? Unknown, it is given up."""
        if any(self._out_of_time(o) for o in self._unanswered()):
            try:
                self.oms.sync()
            except BrokerError as exc:
                self._held_up = f"{type(exc).__name__}: {exc}"

    def _may_buy(self) -> bool:
        """Cheap, without a request: `can_trade` has just run and cancels what must not go out."""
        return self.ready and not self.halted() and self.stop_file() is None

    def _try_waiting(self, orders: list[StoredOrder]) -> str | None:
        """Returns why it stopped early. `_send` lets an order wait on if there is still no room for it."""
        self.oms.sync()  # what the sales have filled
        if self._loss_seen is None:  # else the first look was a moment ago
            self._check_loss()
        if self._loss_seen is not None:
            return "the loss limit is reached, a second look follows"
        if not self._may_buy():
            return None
        if silent := self._unanswered():
            return f"no answer for {listing(silent)}"
        self._load_closes(orders)
        today = self.now().astimezone(ZoneInfo(self.paper.timezone)).date()
        asked = {(today, o.symbol) for o in orders}
        go = orders
        alarms: list[tuple[Level, str, str]] = []
        if not asked <= self._splits_known:  # one answer after the open is enough for the day
            go, alarms = self._without_splits(orders, 0, late=True)
            self._splits_known = asked
        try:
            for order in go:
                if not self._buying_time(self.now()) or not self._may_buy():
                    break
                self._send(order)
                if silent := self._unanswered():  # it may be working: nothing more until that is clear
                    return f"no answer for {listing(silent)}"
        finally:
            for level, title, text in alarms:
                self.alerter.send(level, title, text)
        return None

    def _unanswered(self) -> list[StoredOrder]:
        """Not those that a check has refused: they won't be sent again, and `_risk_ctx` counts them."""
        return [
            o
            for o in self.oms.orders(open_only=True)
            if o.state is OrderState.SUBMITTED and not self._is_refused(o)
        ]

    # ---------------------------------------------------------------- orders without an answer
    def _is_refused(self, order: StoredOrder) -> bool:
        return self.oms.get_value(REFUSED_KEY + order.client_order_id) is not None

    def _ordinary(self, order: StoredOrder) -> bool:
        """A daily sleeve's order for the day. Not an exit of `flatten` or a stop: they protect, and are sent
        again until the close."""
        return self._for_the_day(order) and self._flattened_at(order) is None

    def _for_the_day(self, order: StoredOrder) -> bool:
        return not self.intraday and order.tif is LiveTif.DAY and order.stop_price is None

    def _past_fill_check(self, order: StoredOrder) -> bool:
        """An `_ordinary` order without an answer, sent today, from the fill check on. (The next day `sync`
        closes it as never arrived.)"""
        if order.state is not OrderState.SUBMITTED or not self._ordinary(order):
            return False
        tz = ZoneInfo(self.paper.timezone)
        now, sent = self.now().astimezone(tz), self.oms.first_sent(order.client_order_id).astimezone(tz)
        return sent.date() == now.date() and now.time() >= self.paper.fill_check_time

    def _given_up(self) -> list[str]:
        """Ids of the orders given up that no alert has told yet."""
        ids: list[str] = json.loads(self.oms.get_value(GIVEN_UP_KEY) or "[]")
        return ids

    def _give_up(self, order: StoredOrder) -> None:
        """Never sent again; `sync` and `watch` cancel it if it turns up."""
        cid = order.client_order_id
        self.oms.set_value(REFUSED_KEY + cid, "yes")
        if cid not in (ids := self._given_up()):
            self.oms.set_value(GIVEN_UP_KEY, json.dumps([*ids, cid]))

    def _told(self, cids: list[str]) -> None:
        for cid in cids:
            self.oms.set_value(GIVEN_UP_TOLD_KEY + cid, "yes")
        self.oms.set_value(GIVEN_UP_KEY, json.dumps([c for c in self._given_up() if c not in cids]))

    def _give_up_silent(self) -> None:
        """From the fill check on, before anything else asks the broker: an order without an answer is looked
        for. Filled, it is an ordinary one; still open, it is cancelled, as the fill check does; unknown, it
        is given up. If the broker can't be reached, the next minute looks again (`_hold` sends nothing)."""
        try:
            for o in self._unanswered():
                if not self._past_fill_check(o):
                    continue
                found = self.broker.get_order(o.client_order_id)
                if found is None:
                    self._give_up(o)
                elif self.oms.apply(found).state.is_open:
                    self.oms.set_value(
                        REFUSED_KEY + o.client_order_id, "yes"
                    )  # so a failed cancel is repeated
                    self.oms.cancel_refused()
        except BrokerError as exc:
            log.warning("%s: orders without an answer not looked for: %s", self.cfg.name, exc)
        self._tell_given_up()

    def _tell_given_up(self) -> None:
        orders = [
            o
            for cid in self._given_up()
            if self.oms.get_value(WAITING_KEY + cid) is None and (o := self.oms.get(cid)) is not None
        ]  # `_drop_waiting` tells the others
        sales = [o for o in orders if o.side is Side.SELL]
        buys = [o for o in orders if o.side is Side.BUY]
        after = "Alpaca does not know it. It is not sent again, and is cancelled if it turns up"
        if sales:
            limits = "; ".join(filter(None, (self._sold_by(o.symbol) for o in sales)))
            self.alerter.critical(
                f"{self.cfg.name}: sale without an answer not made",
                f"{listing(sales)}: {after}. So the stock stays held. Nothing has to be done: the strategy "
                "may sell it at its next decision, and otherwise the holding limit orders the sale"
                f"{limits and ': '}{limits}. If you want it sold now, ask Claude",
            )
        if buys:
            self.alerter.warn(
                f"{self.cfg.name}: purchase without an answer not made",
                f"{listing(buys)}: {after}. Nothing has to be done: the strategy may order it again at its "
                "next decision, this evening at the earliest",
            )
        if orders:
            self._told([o.client_order_id for o in orders])

    def _sold_by(self, symbol: str) -> str | None:
        """The evening whose decision sells a position at the latest (`_holding_exits`)."""
        opened = self.opened_sessions().get(symbol)
        if opened is None:
            return None
        most = self.pcfg.max_holding_days
        last = self.calendar.sessions(opened, opened + timedelta(days=2 * most + 14))[most - 1]
        today = self.now().astimezone(ZoneInfo(self.paper.timezone)).date()
        return f"{symbol} on the evening of {max(last, today)}, for the next open"

    def _send_silent_again(self) -> None:
        """Between the open and the fill check, once a minute: an order without an answer that the broker
        doesn't know goes through the split and risk checks again, as in `submit_pending`, and is sent."""
        now = self.now()
        session = now.astimezone(ZoneInfo(self.paper.timezone)).date()
        if (
            self._loss_seen is not None
            or not self._may_buy()
            or not any(map(self._ordinary, self._unanswered()))
        ):
            return
        if not self.calendar.is_session(session) or now < self.calendar.open_close(session)[0]:
            return
        alarms: list[tuple[Level, str, str]] = []
        try:
            self.oms.sync()
            silent = [
                o for o in self._unanswered() if self.oms.held_back.get(o.client_order_id) == HELD_FOR_CHECKS
            ]
            if not silent:
                return
            self._load_closes(silent)
            try:
                go, alarms = self._without_splits(silent, 0, late=True)
            except SplitsUnknownError as exc:  # a purchase can wait for the next minute
                go = [o for o in silent if o.side is Side.SELL]
                text = f"{exc}. Sent unchecked: {listing(go)}"
                alarms = [(Level.CRITICAL, f"{self.cfg.name}: split check failed", text)] if go else []
            for order in go:
                late = (
                    self.now().astimezone(ZoneInfo(self.paper.timezone)).time() >= self.paper.fill_check_time
                )
                if late or not self._may_buy():
                    break
                sent = self._send(order)
                if sent is not None and sent.state is OrderState.SUBMITTED:  # no answer again
                    break
        except BrokerError as exc:
            log.warning("%s: orders without an answer not sent again: %s", self.cfg.name, exc)
        finally:
            for level, title, text in alarms:
                self.alerter.send(level, title, text)

    def _leave(self) -> dict[str, str]:
        """Stocks that an exit nobody asked for must not touch, as their number of shares is in doubt."""
        self._ask_splits()
        return {**self._split_stocks(), **(self._disagreements() if self.halted() or not self.ready else {})}

    def _disagreements(self) -> dict[str, str]:
        """Stocks whose shares differ between our book and the broker. Read twice: a fill between the two
        readings of one comparison looks the same."""
        found: dict[str, str] = {}
        for attempt in range(2):
            self.oms.sync()
            ours = self.oms.expected_positions()
            theirs = {s: p.quantity for s, p in self.broker.positions().items()}
            now = {
                s: f"our book has {ours.get(s, 0.0):g} shares, Alpaca {theirs.get(s, 0.0):g}: nothing sent"
                for s in ours.keys() | theirs.keys()
                if abs(theirs.get(s, 0.0) - ours.get(s, 0.0)) > QTY_TOLERANCE
            }
            found = {s: text for s, text in now.items() if not attempt or s in found}
            if not found:
                break
        return found

    # ---------------------------------------------------------------- account and orders
    def account_view(self) -> AccountView:
        acct = self.broker.account()
        there = self.broker.positions()
        dust = self._dust(there)  # the strategy can't sell it, and must not take it for a position
        positions = {s: p.quantity for s, p in there.items() if s not in dust}
        return AccountView(acct.cash, acct.equity, positions, self.oms.orders(open_only=True))

    def _dust(self, positions: Mapping[str, BrokerPosition]) -> set[str]:
        """Leftovers under $1, too small for Alpaca to sell; in a sleeve with whole shares after a stock
        dividend, for example. Not while an order in the stock works: that is a position being built or
        closed.

        Under $1 now and at the last close (or the entry price): one false price must not hide a position."""
        small = set()
        for s, p in positions.items():
            before = p.quantity * (p.last_close or p.avg_entry_price)
            if under_minimum(p.quantity, before) and under_minimum(p.quantity, p.market_value or before):
                small.add(s)
        if not small:
            return small
        return small - {o.symbol for o in self.oms.orders(open_only=True) if o.state is not OrderState.NEW}

    def _alert_block(self) -> None:
        """Once per block, and after the orders: an alert can take half a minute."""
        if self._blocked and not self._block_noted:
            self.oms.log_event("account_blocked")
            self.alerter.critical(
                f"{self.cfg.name}: Alpaca has blocked the account",
                "No new positions. Exits are still tried, but Alpaca may refuse them too: look at its "
                "website and write to its support",
            )
        self._block_noted = self._blocked

    def _risk_ctx(self, cid: str) -> RiskContext:
        acct = self.broker.account()
        self._blocked = acct.trading_blocked
        positions = self.broker.positions()
        prices = dict(self._prices)
        for s, p in positions.items():
            if p.quantity:
                prices.setdefault(s, p.market_value / p.quantity)
        return RiskContext(
            equity=acct.equity,
            buying_power=acct.buying_power,
            positions={s: p.quantity for s, p in positions.items()},
            prices=prices,
            # Orders at the broker (stored-but-unsent `new` orders, including the one being checked, aren't).
            open_orders=[
                o
                for o in self.oms.orders(open_only=True)
                if o.state is not OrderState.NEW and o.client_order_id != cid  # it had no answer before
            ],
            tradable=lambda s: (a := self.broker.asset(s)).tradable and a.active,
            shorting_enabled=self.pcfg.shorting_enabled,
            blocked=acct.trading_blocked,
        )

    def _send(self, order: StoredOrder) -> StoredOrder | None:
        """Risk-check a stored order and send it, or cancel it with the veto logged. It is `new`, or was sent
        without an answer: then the order manager looks for it at the broker first."""
        now = self.now()
        intent = OrderIntent(
            order.session, order.decision_time, order.symbol, order.side, order.quantity, order.kind,
            order.tif, order.decision_price, order.limit_price, order.stop_price, order.reason,
        )  # fmt: skip
        price = self._prices.get(order.symbol, order.decision_price)
        if why := refusal(order.quantity, price, order.tif):
            self._refuse(order)
            self.oms.log_event(
                "not_sent", client_order_id=order.client_order_id, symbol=order.symbol, why=why
            )
            if order.tif is not LiveTif.DAY:
                self.alerter.warn(f"{self.cfg.name}: order not sent", f"{order.symbol}: {why}")
            return None
        ctx = self._risk_ctx(order.client_order_id)
        veto = self.risk.check(intent, ctx, now)
        if veto is not None and self._waits(order, veto, now):
            return None
        if veto is not None:
            try:
                self._refuse(order)
            finally:  # no later try would tell it
                self.oms.log_event(
                    "veto", client_order_id=order.client_order_id, rule=veto.rule, detail=veto.detail
                )
                if veto.rule not in (NO_ENTRIES, *self.paper.quiet_veto_rules):  # the ban has its own alert
                    self.alerter.warn(f"{self.cfg.name}: order vetoed ({veto.rule})", veto.detail)
            return None
        if self.stop_file() is not None and not self._by_hand:  # written while the orders were going out
            exit_ = self._unsent_for_the_day(order) and not self._increases(order)
            if not exit_:  # the exits are cancelled by the next look, which names them together
                self._refuse(order)
            self.oms.log_event("stopped", client_order_id=order.client_order_id, symbol=order.symbol)
            return None
        if order.state is OrderState.NEW:
            self.risk.record_sent(now)
        sent = self.oms.send(order.client_order_id)
        try:  # shows how Alpaca counts purchases that still work; after the order, which it must not stop
            self.oms.log_event(
                "sending", client_order_id=order.client_order_id, buying_power=ctx.buying_power
            )
        except Exception:
            log.exception("%s: buying power before %s not stored", self.cfg.name, order.symbol)
        if sent.state is OrderState.REJECTED:
            self.alerter.warn(
                f"{self.cfg.name}: order rejected",
                f"{sent.symbol} {sent.side} {sent.quantity:g}: {sent.detail}",
            )
        return sent

    def _refuse(self, order: StoredOrder) -> None:
        """Cancel an order that a check has refused. One sent without an answer may be unknown to the broker:
        then it stays open in our book, and must not be sent again."""
        cid = order.client_order_id
        self._refused[cid] = self.now().astimezone(ZoneInfo(self.paper.timezone)).date()
        if order.state is OrderState.NEW:
            self.oms.cancel(cid)
        else:
            self.oms.set_value(REFUSED_KEY + cid, "yes")
            self.oms.cancel_refused()  # `watch` and `sync` do it if it shows up later

    def _record_step(self, step: Step) -> None:
        folder = self.dir / "signals"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{step.session.isoformat()}.parquet"
        snap = step.snapshot.reset_index()
        if path.exists():
            snap = pd.concat([pd.read_parquet(path), snap], ignore_index=True)
            snap = snap.drop_duplicates(subset=["timestamp", "symbol"], keep="last")
        snap.to_parquet(path, index=False)
        for issue in step.issues:
            self.oms.log_event(
                "sizing",
                symbol=issue.symbol,
                detail=issue.detail,
                requested=issue.requested,
                allowed=issue.allowed,
            )
        self.oms.log_event(
            "decision",
            at=step.timestamp,
            orders=[f"{o.side} {o.quantity:g} {o.symbol}" for o in step.orders],
            cancels=len(step.cancels),
        )

    def _window(self, session: date, now: datetime) -> Window:
        """The bars to decide on. A daily sleeve has one decision a day, so a read that fails or that lacks
        the session's bars is repeated; that is safe because nothing has been decided or stored yet."""
        attempts = 1 if self.intraday else self.paper.decision_attempts
        for attempt in range(1, attempts):
            try:
                return self._read_window(session, now)
            except Exception as exc:
                detail = f"{type(exc).__name__}: {exc}"
                self.oms.log_event("data_retry", attempt=attempt, detail=detail)
                self.sleep(self.paper.decision_retry_seconds)
        return self._read_window(session, now)

    def _read_window(self, session: date, now: datetime) -> Window:
        window = self.data.window(self.run, self.cfg.feed, session, now)
        if not self.intraday and not self._with_bar(window.bars, session):
            raise LateBarsError(f"no bars for {session}")
        return window

    @staticmethod
    def _with_bar(bars: pd.DataFrame, session: date) -> set[str]:
        """Symbols that have a bar on `session`."""
        days = session_dates(pd.DatetimeIndex(bars.index.get_level_values("timestamp")))
        return set(bars.index.get_level_values("symbol")[days == session])

    def _warn_missing_bars(self, window: Window, session: date) -> None:
        """Warn if a noticeable share of the sleeve's symbols, or one it holds, has no bar for `session`.
        The sleeve still decides: symbols without a bar are normal, only many of them are not.

        With a stock universe only its current members count: the window holds every past member too."""
        universe = window.env.universe
        known = set(window.env.symbols if universe is None else members_on(universe, session))
        there = self._with_bar(window.bars, session)
        lacking = sorted(known - there)
        held = sorted(set(self.oms.expected_positions()) - there)
        if not held and (not lacking or len(lacking) < MISSING_BARS_SHARE * len(known)):
            return
        more = ", ..." if len(lacking) > MISSING_BARS_LISTED else ""
        detail = f"{len(lacking)} of {len(known)} symbols"
        detail += f": {', '.join(lacking[:MISSING_BARS_LISTED])}{more}" if lacking else ""
        detail += f"; held: {', '.join(held)}" if held else ""
        self.oms.log_event("missing_bars", session=session, lacking=lacking, held=held)
        self.alerter.warn(
            f"{self.cfg.name}: stale data, no bar for {session} in part of the symbols",
            f"{detail}; decided on the others",
        )

    def _steps(self, session: date, now: datetime) -> list[Step]:
        window = self._window(session, now)
        bars = window.bars
        if bars.empty:
            return []
        strategy = build_strategy(self.run.strategy, self.run.params, window.env)
        driver = StrategyDriver(
            strategy, self.calendar, self.pcfg, self.dir / "strategy_state.pkl", self.run.params,
            owner_of(self.run, self.version),
        )  # fmt: skip
        try:
            return self._decide_on(driver, window, session, now)
        finally:  # after the orders: an alert can take half a minute
            if driver.not_loaded:
                self._tell_not_loaded(driver.not_loaded)
            if strategy.problem:
                self._tell_problem(strategy.problem, session)

    def _tell_not_loaded(self, text: str) -> None:
        try:
            self.oms.log_event("state_set_aside", detail=text)
            # critical: it is said once, and only these are sent again if they don't arrive
            self.alerter.critical(f"{self.cfg.name}: saved state of another strategy not used", text)
        except Exception:
            log.exception("%s: not told: %s", self.cfg.name, text)

    def _tell_problem(self, text: str, session: date) -> None:
        """Once a session: the strategy is built again at each poll."""
        try:
            if self.oms.get_value(PROBLEM_KEY) == session.isoformat():
                return
            self.oms.set_value(PROBLEM_KEY, session.isoformat())
            self.oms.log_event("strategy_problem", detail=text)
            self.alerter.critical(f"{self.cfg.name}: the strategy opens nothing", text)
        except Exception:
            log.exception("%s: not told: %s", self.cfg.name, text)

    def _decide_on(self, driver: StrategyDriver, window: Window, session: date, now: datetime) -> list[Step]:
        bars = window.bars
        stamps = pd.DatetimeIndex(bars.index.get_level_values("timestamp")).unique().sort_values()
        saved = self.oms.get_value(LAST_TICK_KEY)
        after = pd.Timestamp(saved) if saved else (stamps[-2] if len(stamps) > 1 else None)
        done = driver.decided
        if not self.intraday and done is not None and (after is None or done > after):
            # Stopped between the state and the last tick: that decision is complete, orders included.
            self.oms.set_value(LAST_TICK_KEY, done.isoformat())
            after = done
        if not self.intraday and (after is None or stamps[-1] > after):
            self._warn_missing_bars(window, session)
        steps = []
        for step in driver.steps(bars, after, self.account_view, hide_own=not self.intraday):
            self._prices.update(step.prices)
            if not self.intraday:
                self._save_closes(step, now)
            # Which comes first, state or orders, and why: see `StrategyDriver.steps`.
            if self.intraday:
                driver.save_state(step.timestamp)
            self._act(step, now)
            if not self.intraday:
                driver.save_state(step.timestamp)
            self.oms.set_value(LAST_TICK_KEY, step.timestamp.isoformat())
            steps.append(step)
        return steps

    def _act(self, step: Step, now: datetime) -> list[StoredOrder]:
        """Store (daily) or send (intraday) one step's orders; apply its cancels."""
        self._record_step(step)
        decided_at = step.timestamp.to_pydatetime()
        # An order stored by an earlier try of this same decision stays: create() below finds it again.
        cancels = [cid for cid in step.cancels if self._decided_at(cid) != decided_at]
        for cid in cancels:
            self.oms.cancel(cid)
        unconfirmed = self._confirm_cancels(cancels) if self.intraday else set()
        bar_end = (step.timestamp + pd.Timedelta(minutes=self.run.timeframe.minutes)).to_pydatetime()
        stale = self.intraday and is_stale(bar_end, now, self.paper.stale_bar_seconds)
        out = []
        resized: list[str] = []
        orders = step.orders if self.intraday else self._with_holding_exits(step)
        for order in orders:
            price = step.prices.get(order.symbol)
            if price is None:
                self.oms.log_event("no_price", symbol=order.symbol)
                continue
            if order.symbol in unconfirmed:  # e.g. an exit while the stop still holds the shares
                self.oms.log_event("cancel_unconfirmed", symbol=order.symbol)
                continue
            if self.intraday and self._increases(order):
                if self._in_flatten_window(step.timestamp):
                    self.oms.log_event("too_close_to_close", symbol=order.symbol)
                    continue
                if stale:  # a late bar: never open positions on old prices
                    self.oms.log_event("stale_bar", symbol=order.symbol, bar=step.timestamp)
                    continue
            stored = self.oms.create(to_intent(order, self.cfg, step.session, decided_at, price))
            if self.intraday and stored.state is OrderState.NEW:
                sent = self._send(stored)
                if sent is not None:
                    out.append(sent)
            else:  # daily, or sent by an earlier try: checked again it would count twice (`sync` follows it)
                out.append(stored)
                if not self.intraday and abs(stored.quantity - order.quantity) > 1e-9:
                    resized.append(f"{order.symbol} {stored.quantity:g} instead of {order.quantity:g}")
        if not self.intraday:
            self._drop_earlier_try(decided_at, {o.client_order_id for o in out}, resized)
            self._keep_newest()
            self._renew_unsent(step, decided_at)
        return out

    def _drop_earlier_try(self, decided_at: datetime, issued: set[str], resized: list[str]) -> None:
        """An interrupted decision was repeated, perhaps on more complete bars: only this try's basket may
        stay. After the new orders are stored, so another interruption leaves too many orders, not too few.

        The same symbol and side again is the same order (one id per decision), and it keeps its first
        size: a buy close to what is wanted now, a sell of shares that are held. A rest is closed at the
        next rebalance; the warning names it."""
        for o in self.oms.orders(open_only=True):
            if o.decision_time == decided_at and o.client_order_id not in issued:
                self.oms.cancel(o.client_order_id)
                self.oms.log_event("replaced", client_order_id=o.client_order_id, symbol=o.symbol)
        if resized:
            self.alerter.warn(f"{self.cfg.name}: repeated decision kept earlier sizes", ", ".join(resized))

    def _keep_newest(self) -> None:
        """At most one decision's unsent orders per stock: the last one stored; older ones are cancelled.
        Not the latest `decision_time`: an evening's is midnight, a flatten order's of that day the minute.

        A missed morning or a made-up evening leaves orders of an earlier decision waiting. A second order
        for the same stock was sized as if the first did not exist: two sells of one position (the second is
        refused as a short, even if it is the full exit and the first only a trim), or a purchase twice.
        Older orders for other stocks stay, since the strategy's state counts on them. Orders already at the
        broker are left alone: the risk check counts them."""
        unsent = [o for o in self.oms.orders(open_only=True) if o.state is OrderState.NEW]
        newest = {o.symbol: o.decision_time for o in unsent}  # in storing order: the last one stands
        for o in unsent:
            if o.decision_time != newest[o.symbol]:
                self.oms.cancel(o.client_order_id)
                self.oms.log_event("replaced", client_order_id=o.client_order_id, symbol=o.symbol)

    def _save_closes(self, step: Step, now: datetime) -> None:
        """For `_load_closes`. Before anything is repriced, so a stop in between can't lose them."""
        unsent = {o.symbol for o in self.oms.orders(open_only=True) if o.state is OrderState.NEW}
        closes = {s: step.prices[s] for s in sorted(unsent) if s in step.prices}
        ours = unsent | set(self.oms.expected_positions())
        bars = {s: day for s, day in self._last_bars().items() if s in ours}
        bars |= {s: step.session.isoformat() for s in sorted(ours) if s in step.snapshot.index}
        saved = {"at": now.isoformat(), "closes": closes, "bars": bars}
        self.oms.set_value(EVENING_CLOSES_KEY, json.dumps(saved))

    def _last_bars(self) -> dict[str, str]:
        """Session of the last bar seen, for each stock held or with an unsent order."""
        saved = self.oms.get_value(EVENING_CLOSES_KEY)
        bars: dict[str, str] = json.loads(saved).get("bars", {}) if saved else {}
        return bars

    def _load_closes(self, orders: list[StoredOrder]) -> None:
        """After a restart: the newest close known for each unsent order. The price collar then refuses an old
        limit after a split, as without the restart; the order's own close would be compared with itself.
        For an order stored after that evening, its own price is the newer one."""
        saved = self.oms.get_value(EVENING_CLOSES_KEY)
        evening = json.loads(saved) if saved else {"closes": {}}
        for o in orders:
            close = evening["closes"].get(o.symbol)
            if close is None or o.decision_time > datetime.fromisoformat(evening["at"]):
                close = o.decision_price
            self._prices.setdefault(o.symbol, close)

    def _doubtful(self, order: StoredOrder, step: Step) -> bool:
        """No bar tonight (`step.prices` then holds an older close), or a close so far from the order's that a
        split may have changed the number of shares."""
        if order.symbol not in step.snapshot.index:
            return True
        low, high = self.paper.late_price_low, self.paper.late_price_high
        return not low * order.decision_price <= step.prices[order.symbol] <= high * order.decision_price

    def _renew_unsent(self, step: Step, decided_at: datetime) -> None:
        """After an evening's decision: orders that a missed morning left unsent get a limit from tonight's
        close, by the rule for new ones. At the old limit the price collar would refuse them once the price
        has moved in their favour. Size and decision stay. A purchase more than one session late is
        cancelled, one of the sleeve with a holding exception is left to `_too_late`; an exit always stays.
        A limit that the strategy chose itself is not moved.

        If the price is `_doubtful`, the size may be wrong: a purchase is cancelled, and an exit keeps its old
        limit, which the price collar refuses after a split. A person is told."""
        dropped: list[StoredOrder] = []
        held: list[StoredOrder] = []
        for o in self.oms.orders(open_only=True):
            if o.state is not OrderState.NEW or o.decision_time == decided_at:
                continue
            if o.session < step.session and self._increases(o):
                if self.cfg.holding_exception is not None:
                    continue
                if o.tif is not LiveTif.GTC and o.session < self.calendar.previous_session(step.session):
                    dropped.append(o)
                    continue
            if self._doubtful(o, step):
                (dropped if self._increases(o) else held).append(o)
                continue
            price = step.prices[o.symbol]
            own_limit = o.limit_price != market_limit(o.decision_price, o.side, self.cfg)
            if price != o.decision_price and not own_limit:
                self.oms.reprice(o.client_order_id, market_limit(price, o.side, self.cfg), price)
        self._drop_late(dropped)
        self._name_held(held, step)

    def _name_held(self, orders: list[StoredOrder], step: Step) -> None:
        if not orders:
            return
        texts = []
        for o in orders:
            close = f"close {o.decision_price:g} -> {step.prices.get(o.symbol, math.nan):g}"
            there = o.symbol in step.snapshot.index
            texts.append(f"{o.side} {o.quantity:g} {o.symbol} ({close if there else 'no price tonight'})")
            self.oms.log_event("late_exit_held", client_order_id=o.client_order_id, symbol=o.symbol)
        self.alerter.critical(
            f"{self.cfg.name}: late exit not repriced",
            f"{'; '.join(texts)}. Possibly a split, or the price is missing. The order keeps its old limit "
            "and number of shares. Before 09:20 ET: look for a split and compare the shares on Alpaca's "
            "website. See the runbook, 'late exit not repriced'.",
        )

    def _drop_late(self, orders: list[StoredOrder]) -> None:
        for o in orders:
            self.oms.cancel(o.client_order_id)
            self.oms.log_event("too_late", client_order_id=o.client_order_id, symbol=o.symbol)
        if orders:
            self.alerter.warn(f"{self.cfg.name}: late orders dropped", listing(orders))

    def _decided_at(self, cid: str) -> datetime | None:
        order = self.oms.get(cid)
        return None if order is None else order.decision_time

    def _confirm_cancels(self, cids: list[str]) -> set[str]:
        """Wait (up to `cancel_confirm_seconds`) until the broker has closed the cancelled orders.

        Alpaca cancels asynchronously (`pending_cancel`), and shares still held by an open stop make a
        new sell in that symbol fail. Returns the symbols whose cancels are still open.
        """
        waited = 0.0
        while True:
            still = [o for cid in cids if (o := self.oms.get(cid)) is not None and o.state.is_open]
            if not still:
                return set()
            if waited >= self.paper.cancel_confirm_seconds:
                return {o.symbol for o in still}
            self.sleep(CANCEL_POLL_SECONDS)
            waited += CANCEL_POLL_SECONDS
            for o in still:
                found = self.broker.get_order(o.client_order_id)
                if found is not None:
                    self.oms.apply(found)

    def _increases(self, order: Order | StoredOrder) -> bool:
        held = sum(p.quantity for s, p in self.broker.positions().items() if s == order.symbol)
        return abs(held + order.side.sign * order.quantity) > abs(held)

    # ---------------------------------------------------------------- holding period (daily sleeves)
    def opened_sessions(self) -> dict[str, date]:
        """Session each current position was opened in (from the fill history). A rest that reconciliation
        ignores is no position.

        A fill without a usable time from the broker carries the time we noticed it. After a sleep that is
        the next session: an intraday sleeve then takes the order's own, which can't be later than the fill.
        A daily sleeve's order belongs to the evening before its fill."""
        tz = ZoneInfo(self.paper.timezone)
        qty: dict[str, float] = {}
        opened: dict[str, date] = {}
        for f in self.oms.fills():
            before = qty.get(f.symbol, 0.0)
            after = before + f.signed_quantity
            rest = under_minimum(before, before * f.price) and abs(after) > abs(before)
            if (abs(before) <= QTY_TOLERANCE or rest) and abs(after) > QTY_TOLERANCE:
                day = f.at.astimezone(tz).date()
                order = self.oms.get(f.client_order_id) if self.intraday else None
                opened[f.symbol] = day if order is None else min(day, order.session)
            qty[f.symbol] = after
        return {s: d for s, d in opened.items() if abs(qty.get(s, 0.0)) > QTY_TOLERANCE}

    def _with_holding_exits(self, step: Step) -> list[Order]:
        """The step's orders and the exits at the holding limit; such an exit replaces the strategy's order
        for that stock, as in the engine."""
        exits = self._holding_exits(step)
        due = {o.symbol for o in exits}
        return [o for o in step.orders if o.symbol not in due] + exits

    def _holding_exits(self, step: Step) -> list[Order]:
        """Close positions that would exceed the max holding period at the next session (engine rule),
        unless the step closes them itself: a trim, a top-up or a limit that may not fill doesn't."""
        nxt = self.calendar.next_session(step.session)
        there = self.broker.positions()
        dust = self._dust(there)
        positions = {s: p.quantity for s, p in there.items() if s not in dust}
        closing = {
            o.symbol
            for o in step.orders
            if o.type is OrderType.MARKET
            and abs(positions.get(o.symbol, 0.0) + o.side.sign * o.quantity) < 1e-9
        }
        out = []
        for symbol, opened in self.opened_sessions().items():
            age = len(self.calendar.sessions(opened, nxt)) - 1
            qty = positions.get(symbol, 0.0)
            if age >= self.pcfg.max_holding_days and qty and symbol not in closing:
                side = Side.SELL if qty > 0 else Side.BUY
                out.append(
                    Order(symbol, side, abs(qty), tif=TimeInForce.DAY, reason=ExitReason.FORCED_HOLDING_LIMIT)
                )
        return out

    # ---------------------------------------------------------------- daily sleeves
    def decide(self, session: date) -> int:
        """After the close: decide on the session's bar, store orders for the next open; returns how many."""
        self._drop_waiting()
        if not self.can_trade():
            return 0
        now = self.now()
        before = {o.client_order_id for o in self.oms.orders()}
        try:
            self._steps(session, now)
        except LateBarsError:
            self.alerter.critical(
                f"{self.cfg.name}: no bars for {session}",
                f"decision skipped (stale data) after {self.paper.decision_attempts} tries. Once the bars "
                "are there, `wf paper decide` makes it up this evening.",
            )
            return 0
        new = [o for o in self.oms.orders(open_only=True) if o.client_order_id not in before]
        if new:
            listing = ", ".join(f"{o.side} {o.quantity:g} {o.symbol}" for o in new)
            self.alerter.info(f"{self.cfg.name}: {len(new)} orders for the next open", listing)
        return len(new)

    def unsent(self, before: date) -> list[StoredOrder]:
        """Orders decided before a session that were not sent, or got no answer and still may be sent. Not the
        purchases that wait for the sales: their time comes after the open."""
        states = (OrderState.NEW, OrderState.SUBMITTED)
        waiting = {o.client_order_id for o in self.waiting()}
        return [
            o
            for o in self.oms.orders(open_only=True)
            if o.session < before
            and o.state in states
            and o.client_order_id not in waiting
            and self.oms.get_value(REFUSED_KEY + o.client_order_id) is None
        ]

    def _last_submit_over(self) -> bool:
        return self.now().astimezone(ZoneInfo(self.paper.timezone)).time() >= LAST_SUBMIT

    def submit_pending(self, sleeves_after: int = 0, *, again: bool = False) -> int:
        """Before the open: reconcile, then risk-check and send the stored orders. Returns orders sent.
        `sleeves_after`: how many more have to send theirs by `LAST_SUBMIT`.

        If the broker can't be reached, it raises or says why in `unfinished`, and may be called `again` until
        `LAST_SUBMIT`: every check is made afresh. An order sent without an answer is looked up first, twice
        (`sync` and `send`), then goes through the same checks as the others, after them."""
        self.unfinished = None
        self._drop_waiting()
        if not self.can_trade():
            return 0
        now = self.now()
        if not self._check_loss(at_once=True) or not self.reconcile(now).ok:
            return 0
        # Unless all goes well, the check after the open comes at once: it looks for unanswered orders.
        checked, self._last_reconcile = self._last_reconcile, None
        self._keep_newest()  # an evening stopped halfway may have left orders of two decisions
        sent = 0
        self._drop_late([o for o in self.oms.orders(open_only=True) if self._too_late(o, now)])
        today = now.astimezone(ZoneInfo(self.paper.timezone)).date()
        there = [o for o in self.oms.orders(open_only=True) if self._refused.get(o.client_order_id) != today]
        unsent = [o for o in there if o.state is OrderState.NEW]
        unsent += [o for o in there if self.oms.held_back.get(o.client_order_id) == HELD_FOR_CHECKS]
        self._load_closes(unsent)
        alarms: list[tuple[Level, str, str]] = []
        if unsent:
            unsent, alarms = self._without_splits(unsent, sleeves_after)
        silent: list[StoredOrder] = []
        done = False
        try:
            for i, order in enumerate(unsent):
                if again and self._last_submit_over():
                    late = f"{LAST_SUBMIT:%H:%M} came before {len(unsent) - i} orders were sent"
                    self.unfinished = "; ".join(filter(None, (self.unfinished, late)))
                    break
                result = self._send(order)
                if result is not None and result.state is OrderState.SUBMITTED:
                    silent.append(result)
                    self.unfinished = f"no answer for {listing(silent)}"
                    # Each further order can hold up every sleeve for as long as a request may take.
                    if self.oms.unreachable or self._last_submit_over():
                        break
                elif result is not None and result.state is not OrderState.REJECTED:
                    sent += 1
            done = self.unfinished is None
            if done:
                self._last_reconcile = checked
        finally:
            # After the orders: without a network an alert can take half a minute. If nothing went out, the
            # next try judges the orders again; only the stopped ones are cancelled for good.
            for level, title, text in alarms:
                if done or sent or title.endswith(ORDER_STOPPED):
                    self.alerter.send(level, title, text)
            self._alert_block()
        return sent

    def _without_splits(
        self, orders: list[StoredOrder], sleeves_after: int, *, late: bool = False
    ) -> tuple[list[StoredOrder], list[tuple[Level, str, str]]]:
        """The orders that may go out, and alerts to send after them (level, title, text). Cancelled are:
        purchases of a stock that has split or got a new symbol since its shares were counted, and exits after
        a reverse split or a new symbol (`_exit_after`). Without an answer from Alpaca every order goes out:
        a purchase with an old number is too small (2:1) or doesn't fill at its limit (1:10); a top-up of a
        held stock can reach twice the wanted position. `late` is for purchases that wait after the open:
        without an answer it raises, as they can wait another minute.

        Counted: at the decision's close, or for a stock already held when the position was opened. That our
        books agree with the broker since then proves nothing: until the broker enters the split, both show
        the old number."""
        now = self.now().astimezone(ZoneInfo(self.paper.timezone))
        today, name = now.date(), self.cfg.name
        opened = self.opened_sessions()
        held = {s: p.quantity for s, p in self.broker.positions().items()}
        counted = self.oms.counted_since()  # a split entered by hand (`correct.py`)
        since = {
            s: min(o.session, max(opened.get(s, o.session), counted.get(s, date.min)))
            for o in orders
            for s in [o.symbol]
        }
        start = min(since.values()) + timedelta(days=1)
        if start > today:
            return orders, []  # decided and bought today
        left = (datetime.combine(today, LAST_SUBMIT, now.tzinfo) - now).total_seconds()
        seconds = self.paper.split_check_seconds
        if not late:
            seconds = min(seconds, left / (sleeves_after + 1))
        try:
            if seconds <= 0:
                raise TimeoutError(f"no time left before {LAST_SUBMIT:%H:%M}")
            found = self.data.share_changes(sorted(since), start, today, seconds).to_dict("records")
        except Exception as exc:
            if late:
                raise SplitsUnknownError(f"splits could not be checked: {type(exc).__name__}: {exc}") from exc
            text = f"{type(exc).__name__}: {exc}. All orders go out unchecked: {listing(orders)}."
            self.oms.log_event("split_check_failed", why=text)
            return orders, [(Level.CRITICAL, f"{name}: split check failed", text)]
        go: list[StoredOrder] = []
        stop: list[StoredOrder] = []
        texts = defaultdict[str, list[str]](list)
        for o in orders:
            actions = [a for a in found if a["symbol"] == o.symbol and a["ex_date"] > since[o.symbol]]
            if not actions:
                go.append(o)
                continue
            what, have, failed = "stopped", held.get(o.symbol, 0.0), ""
            if abs(have + o.side.sign * o.quantity) <= abs(have):  # an exit
                try:
                    what = self._exit_after(actions, o, opened.get(o.symbol, o.session), today)
                except Exception as exc:  # the others must go out, and the alerts too
                    failed = f"; could not be judged: {type(exc).__name__}"
                    log.exception("%s: %s could not be judged after a split", name, o.symbol)
            line = f"{o.side} {o.quantity:g} {o.symbol} ({'; '.join(map(_action_text, actions))}{failed})"
            texts[what].append(line)
            (stop if what == "stopped" else go).append(o)
        for o in stop:
            try:
                self._refuse(o)
                self.oms.log_event("share_change", client_order_id=o.client_order_id, symbol=o.symbol)
            except Exception:  # it stays unsent for today
                log.exception("%s: the order for %s could not be cancelled", name, o.symbol)
        alerts = {
            "stopped": (
                Level.CRITICAL,
                ORDER_STOPPED,
                "The number of shares or the symbol may be out of date, so it was not sent. If you "
                "hold the stock, compare its shares on Alpaca's website before you use `flatten`. See the "
                "runbook, 'order not sent'.",
            ),
            "in spite": (
                Level.CRITICAL,
                "exit sent in spite of a split or new symbol",
                f"{self.paper.split_stop_sessions} sessions later Alpaca still shows our number of shares "
                "and this symbol. Compare the position on its website after the open.",
            ),
            "more shares": (
                Level.WARN,
                "exit after a split",
                "It goes out with the old number of shares. A rest may be left, or it may not fill.",
            ),
        }
        return go, [
            (level, f"{name}: {title}", f"{'; '.join(texts[what])}. {text}")
            for what, (level, title, text) in alerts.items()
            if what in texts
        ]

    def _exit_after(
        self, actions: list[dict[Hashable, Any]], order: StoredOrder, opened: date, today: date
    ) -> str:
        """What happens to an exit. More shares than the order says: it can't sell too many. Fewer, or another
        symbol: stopped for `split_stop_sessions`. After that the change did not touch the position, since the
        broker still has our number and the symbol (`reconcile`), or every exit would be stopped for ever.

        But not if the price shows the reverse split: then the broker is late and the exit would sell too
        many. That ends when the broker enters it: the books differ, and the sleeve halts. Without a close
        since a reverse split the price can't tell, so the exit stays stopped too."""
        serious = [a for a in actions if a["kind"] != ActionKind.SPLIT.value or a["ratio"] < 1]
        if not serious:
            return "more shares"
        newest = max(a["ex_date"] for a in serious)
        if len(self.calendar.sessions(newest, today)) - 1 < self.paper.split_stop_sessions:
            return "stopped"
        reverse = [a for a in serious if a["ratio"] < 1]
        if not reverse:
            return "in spite"
        if self._last_bars().get(order.symbol, "") < max(a["ex_date"] for a in reverse).isoformat():
            return "stopped"
        tz = ZoneInfo(self.paper.timezone)
        fills = [f for f in self.oms.fills() if f.symbol == order.symbol and not f.by_hand]
        paid = min(f.price for f in fills if f.at.astimezone(tz).date() >= opened)
        moved = self._prices[order.symbol] / paid
        shown = any(moved > a["ratio"] ** -0.5 for a in reverse)  # nearer to it than to 1
        return "stopped" if shown else "in spite"

    def _too_late(self, order: StoredOrder, now: datetime) -> bool:
        """An unsent purchase from before the last session goes out only if the last evening's decision ran:
        then it has that close's price (`_renew_unsent`). Without it nobody knows a newer price. Exits always
        go out. The sleeve with a holding exception buys only at the open right after the decision; its next
        close decides whether a purchase is still in time."""
        last = self.calendar.previous_session(now.astimezone(ZoneInfo(self.paper.timezone)).date())
        if order.state is not OrderState.NEW or order.session >= last or order.tif is LiveTif.GTC:
            return False
        if self.cfg.holding_exception is None:
            tick = self._latest_bar()
            if tick is not None and tick.tz_convert(self.paper.timezone).date() >= last:
                return False
        return self._increases(order)

    def check_fills(self) -> None:
        """After the open: what didn't fill at the open is cancelled (the backtest fills at the next open
        or not at all; a day limit left working could fill hours later), then reconcile. An exit of `flatten`
        stays: it closes a position on purpose, and nothing would send it again."""
        self._drop_waiting(over=True)
        self._give_up_silent()
        self.oms.sync()
        if self.cfg.order_type is LiveOrderType.MARKETABLE_LIMIT:
            for order in self.oms.orders(open_only=True):
                if order.tif is not LiveTif.DAY or order.state is OrderState.NEW:
                    continue
                if self._flattened_at(order) is None:
                    self.oms.cancel(order.client_order_id)  # the order log records the cancel
            self.oms.sync()
        self.reconcile(self.now())
        self._check_loss()
        self._alert_block()

    # ---------------------------------------------------------------- intraday sleeves
    def _flatten_time(self, session: date) -> pd.Timestamp:
        _, close = self.calendar.open_close(session)
        return close - pd.Timedelta(minutes=self.pcfg.intraday_flatten_minutes_before_close)

    def _in_flatten_window(self, bar_start: pd.Timestamp) -> bool:
        """The engine's rule: the bar after the next one would start after the flatten time."""
        length = pd.Timedelta(minutes=self.run.timeframe.minutes)
        session = bar_start.tz_convert(self.paper.timezone).date()
        return bar_start + 2 * length > self._flatten_time(session)

    def cycle(self) -> None:
        """One intraday iteration (call every minute, at `poll_second`, during the session)."""
        now = self.now()
        session = now.astimezone(ZoneInfo(self.paper.timezone)).date()
        if not self.calendar.is_session(session):
            return
        open_, close = self.calendar.open_close(session)
        if not open_ <= pd.Timestamp(now) < close:
            return
        try:
            self.oms.sync()
            due = self._last_reconcile is None or now - self._last_reconcile >= timedelta(
                minutes=self.paper.reconcile_minutes
            )
            if due:
                self.reconcile(now)
            if not self._protected(now, session):
                return
            if self._close_held_over(session):
                return
            if not self._poll_due(now, open_):
                return
            self._steps(session, now)
            newest = self._latest_bar()
            length = pd.Timedelta(minutes=self.run.timeframe.minutes)
            bar_end = None if newest is None else (newest + length).to_pydatetime()
            warmed_up = (
                pd.Timestamp(now) - open_ > pd.Timedelta(seconds=self.paper.stale_bar_seconds) + length
            )
            if warmed_up and is_stale(bar_end, now, self.paper.stale_bar_seconds):
                self.alerter.warn(
                    f"{self.cfg.name}: stale data", f"no new bars for over {self.paper.stale_bar_seconds} s"
                )
        except BrokerError as exc:
            self.alerter.critical(f"{self.cfg.name}: broker error", str(exc))
        finally:
            self._alert_block()

    def _protected(self, now: datetime, session: date) -> bool:
        """The loss limit and the exit before the close, also while halted; under a STOP file nothing is
        sent. Returns whether the strategy may go on.

        Not started, for example as the broker's clock gave no answer after a `resume`: only the exit before
        the close, without the stocks whose shares differ between our book and the broker."""
        trading, stopped = self.can_trade(), self.stop_file() is not None
        started = trading or stopped or self.halted() is not None
        go_on = started and self._check_loss() and trading
        length = pd.Timedelta(minutes=self.run.timeframe.minutes)
        if not stopped and pd.Timestamp(now) >= self._flatten_time(session) - length:
            self.flatten("intraday close", ExitReason.FORCED_INTRADAY_CLOSE, self._leave())
            go_on = False
        elif not stopped and self.halted():
            self._close_held_over(session)
        if stopped or self.halted():
            self._name_unprotected(session)
        return go_on

    def _close_held_over(self, session: date) -> bool:
        """An outage over the close left positions open: sell them now, at today's price, before the strategy
        sees a bar. Stepping through the old bars it would price its exits by them, and after a gap down
        they don't fill all day. True while there are any; every poll prices the exits anew. A sleeve that
        halted itself does so too. Left out is what is in doubt; the strategy still waits, as it would sell
        the same number."""
        held = sorted(s for s, opened in self.opened_sessions().items() if opened < session)
        if held:
            dust = self._dust(self.broker.positions())
            held = [s for s in held if s not in dust]
        if not held:
            return False
        leave = self._leave()
        held = [s for s in held if s not in leave]
        if not held:
            return True
        if self.oms.get_value(HELD_OVER_KEY) != session.isoformat():
            self.oms.set_value(HELD_OVER_KEY, session.isoformat())
            self.alerter.warn(f"{self.cfg.name}: positions held over a close", f"closing {', '.join(held)}")
        self.flatten("held over a close", ExitReason.FORCED_INTRADAY_CLOSE, leave)
        return True

    def _poll_due(self, now: datetime, open_: pd.Timestamp) -> bool:
        """Step the strategy this minute? Every minute by default; with `poll_minutes` N, in the first two
        minutes of each N-minute block (the decision bar may arrive a little late; the driver steps
        every bar since the last one, so a second look never repeats a decision)."""
        n = self.cfg.poll_minutes
        if n <= 1:
            return True
        minutes = int((pd.Timestamp(now) - open_).total_seconds() // 60)
        return minutes % n < 2

    def _latest_bar(self) -> pd.Timestamp | None:
        saved = self.oms.get_value(LAST_TICK_KEY)
        return pd.Timestamp(saved) if saved else None

    def flatten(
        self,
        why: str,
        reason: ExitReason = ExitReason.STRATEGY,
        leave: Mapping[str, str] | None = None,
        *,
        by_hand: bool = False,
        patient: bool = False,
    ) -> int:
        """Close every position with marketable limits (re-pricing unfilled exits); returns how many of the
        exits sent now are working or filled.

        An earlier call's exit that got no answer is first sent again, if `_hold` allows it, and so is a daily
        sleeve's sale (`_take_over`). Any other order that the broker doesn't know may still arrive: a second
        sale could then make a short position. Its symbol is left alone. `not_closed` and an alert name it,
        and every position that ends up without a working exit for its full size, for a person to check.

        Orders placed on the website count first: the exit is for the shares they leave. If they may close all
        of them, no exit can go out, and the sleeve's own stop or exit in the stock isn't cancelled either.

        `leave`: stocks not to touch, with the reason; their stops keep working. Exits that nobody asked for
        leave out those whose number of shares is in doubt (`_leave`).
        `by_hand`: a person asked for it, so it also sends under a STOP file, and leaves out only a stock with
        a reverse split listed today whose old number of shares the broker still shows.
        `patient`: exits that still work well stay in place (`_good_exits`)."""
        if not by_hand and self.stop_file() is not None:  # written a moment ago: keep the stops, too
            self.not_closed = ["a STOP file is there: nothing sent"]
            return 0
        if by_hand:
            self._ask_splits()
            leave = dict(leave or {}) | {
                s: text for s, text in self._split_stocks().items() if self._splits[s][1] < 1
            }
        self._by_hand = by_hand
        try:
            sent = self._flatten(why, reason, leave or {}, patient)
        finally:
            self._by_hand = False
        key = f"{self._split_unanswered} splits unchecked"
        if not by_hand and self.splits_unchecked() and key not in self._named:  # after the exits
            self._named.add(key)
            self.alerter.warn(
                f"{self.cfg.name}: splits could not be checked",
                "Exits go out with the number of shares Alpaca shows; after a reverse split that can be too "
                "many. Compare the shares on its website",
            )
        return sent

    def splits_unchecked(self) -> bool:
        """The last question about splits, asked today, got no answer."""
        return self._split_unanswered == self.now().astimezone(ZoneInfo(self.paper.timezone)).date()

    def _flatten(self, why: str, reason: ExitReason, leave: Mapping[str, str], patient: bool) -> int:
        now = self.now()
        minute = now.replace(second=0, microsecond=0)
        notes: dict[str, str] = {}  # symbol -> why it has no new exit
        self.not_closed = []
        sent = self._resend_exits(leave)
        good = self._good_exits(now) if patient else set()
        there = self.broker.positions()
        left = self._left_by_website(there)
        taken = {s: p.quantity for s, p in there.items() if p.quantity and abs(left[s]) <= EPS}
        cancelled, unsent = self._cancel_older(now, leave, good, taken)
        waiting = {o.client_order_id for o in unsent.values()}
        still = {
            o.symbol
            for o in self.oms.orders(open_only=True)
            if o.client_order_id not in waiting and not self._lost_purchase(o)
        }
        there = self.broker.positions()
        left = self._left_by_website(there)
        dust = self._dust(there)
        for symbol, pos in sorted(there.items()):
            if symbol in leave:
                notes[symbol] = leave[symbol]
                continue
            if not pos.quantity or symbol in dust:
                continue
            if symbol in taken or abs(left[symbol]) <= EPS:
                notes[symbol] = (
                    f"an open order on Alpaca's website may {'sell' if pos.quantity > 0 else 'buy back'} "
                    "all of it, so no exit of ours goes out, and a stop of ours that works stays"
                )
                continue
            if symbol in still:
                continue
            if left[symbol] != pos.quantity:
                notes[symbol] = "an open order on Alpaca's website counts first, ours is for the rest"
            stored = self._store_exit(pos, left[symbol], minute, reason, unsent.get(symbol))
            if stored is None:
                notes[symbol] = "other open orders already close a part, or it has just changed"
            elif stored.state is OrderState.NEW:
                self._mark_flattened(stored)  # before sending
                self._send(stored)
                sent.append(stored.client_order_id)
        for cid in waiting - set(sent):  # no longer wanted in this size
            self.oms.cancel(cid)
        # A person hears of a lost purchase too; the loss exit must not wait for it (it has its own alert).
        self.unclear = [
            o
            for o in self.oms.orders(open_only=True)
            if o.state is OrderState.SUBMITTED and (self._by_hand or not self._lost_purchase(o))
        ]
        self._name({o.client_order_id: unclear_text(o) for o in self.unclear})
        live = self._name_open_positions(set(cancelled), notes, set(taken))
        filled = {o.client_order_id for o in self.oms.orders() if o.state is OrderState.FILLED}
        count = len(set(sent) & (live | filled))
        if count:
            self.oms.log_event("flatten", why=why, orders=count)
        return count

    def _cancel_older(
        self, now: datetime, leave: Mapping[str, str], good: set[str], taken: Mapping[str, float]
    ) -> tuple[list[str], dict[str, StoredOrder]]:
        """Cancel what stands in the way of new exits, stops too, and wait for it. But in a stock whose shares
        (`taken`) an order on the website may all close, no exit can follow: what closes it stays.

        Returns the ids, and by symbol the exits that an error left unsent within this minute."""
        minute = now.replace(second=0, microsecond=0)
        cancelled: list[str] = []
        unsent: dict[str, StoredOrder] = {}
        for o in self.oms.orders(open_only=True):
            if o.symbol in leave or o.client_order_id in good:
                continue
            if o.decision_time == minute and self._flattened_at(o) is not None:
                # From this very minute: cancelled, it could not be made anew (same id).
                self._mark_flattened(o)
                if o.state is OrderState.NEW:
                    unsent[o.symbol] = o
                continue
            works = o.state not in (OrderState.NEW, OrderState.SUBMITTED)
            if works and o.side.sign * taken.get(o.symbol, 0.0) < 0:
                continue
            if o.reason == ExitReason.STRATEGY.value or (now - o.decision_time) > timedelta(seconds=55):
                self.oms.cancel(o.client_order_id)
                cancelled.append(o.client_order_id)
        self._confirm_cancels(cancelled)
        return cancelled, unsent

    def _lost_purchase(self, order: StoredOrder) -> bool:
        """Never sent again, and cancelled if it turns up: it is in no exit's way."""
        silent = order.state is OrderState.SUBMITTED and self._ordinary(order)
        return silent and order.side is Side.BUY and self._is_refused(order)

    def _good_exits(self, now: datetime) -> set[str]:
        """Working exits of an earlier `flatten` that need no new price yet: for all shares that orders on the
        website leave, not older than `EXIT_AGAIN`, and the market has not moved beyond their limit. A new
        order would lose the place in the queue, and costs about ten calls: too many for 25 funds every
        minute."""
        there = {o.client_order_id: o for o in self.broker.open_orders()}
        positions = self.broker.positions()
        left = self._left_by_website(positions)
        good = set()
        for o in self.oms.orders(open_only=True):
            seen, pos = there.get(o.client_order_id), positions.get(o.symbol)
            if seen is None or pos is None or not pos.quantity or o.limit_price is None:
                continue
            if (
                self._flattened_at(o) is not None
                and now - o.decision_time <= EXIT_AGAIN
                and seen.detail not in NOT_WORKING
                and seen.quantity - seen.filled_quantity + EPS >= abs(left[o.symbol])
                and o.side.sign * (o.limit_price - pos.market_value / pos.quantity) >= 0
            ):
                good.add(o.client_order_id)
        return good

    def _resend_exits(self, leave: Mapping[str, str]) -> list[str]:
        """Exits of an earlier `flatten` that got no answer: resolve them (`_hold`)."""
        sent = []
        self._take_over(leave)
        for o in self.oms.orders(open_only=True):
            if (
                o.state is OrderState.SUBMITTED
                and o.symbol not in leave
                and self._flattened_at(o) is not None
            ):
                self._mark_flattened(o)
                if self.oms.resolve(o).state is not OrderState.SUBMITTED:
                    sent.append(o.client_order_id)
        return sent

    def _take_over(self, leave: Mapping[str, str]) -> None:
        """A daily sleeve's ordinary orders without an answer must not keep a position open. One that closes
        becomes an exit of `flatten` and goes out again under its own id, also if it was given up: the broker
        takes an id once, so should the first request still arrive, nothing is sold twice. A new order could
        not promise that. `_flatten` then replaces it at today's price. A purchase is given up.

        Not after the close: nothing can be sent, and an order given up must stay so. An order both taken over
        and refused is from a process that was stopped in between."""
        now = self.now()
        session = now.astimezone(ZoneInfo(self.paper.timezone)).date()
        if not self.calendar.is_session(session) or now >= self.calendar.open_close(session)[1]:
            return
        lost = [
            o
            for o in self.oms.orders(open_only=True)
            if o.state is OrderState.SUBMITTED
            and o.symbol not in leave
            and (self._ordinary(o) or (self._for_the_day(o) and self._is_refused(o)))
        ]
        positions = self.broker.positions() if lost else {}  # no request for nothing: the exits come after it
        for o in lost:
            pos = positions.get(o.symbol)
            if pos is not None and self._only_closes(o.symbol, o.side, o.quantity, o.client_order_id):
                self._mark_flattened(o)
                self.oms.allow_again(o)
            elif o.side is Side.BUY and not self._is_refused(o):
                self._give_up(o)

    def _left_by_website(self, positions: Mapping[str, BrokerPosition]) -> dict[str, float]:
        """The shares of each position that open orders placed on the website don't close already. One for an
        amount in dollars may close them all: an exit beside it could sell too many."""
        room = {s: p.quantity for s, p in positions.items()}
        there = {o.client_order_id: o for o in self.broker.open_orders()}
        ours = {o.client_order_id for o in self.oms.orders(open_only=True)}
        self._less_website_orders(room, there, ours)
        for web in (o for cid, o in there.items() if cid not in ours and not math.isfinite(o.quantity)):
            if web.side.sign * room.get(web.symbol, 0.0) < 0:
                room[web.symbol] = 0.0
        return room

    def _store_exit(
        self,
        pos: BrokerPosition,
        left: float,
        minute: datetime,
        reason: ExitReason,
        unsent: StoredOrder | None,
    ) -> StoredOrder | None:
        """The exit for the shares `left` of a position: a new one, or the one an error left `unsent`. None:
        it would sell (or buy back) more than the position, counting the other open orders."""
        price = abs(pos.market_value / pos.quantity)
        self._prices[pos.symbol] = price
        if unsent is not None:
            fits = self._only_closes(pos.symbol, unsent.side, unsent.quantity, unsent.client_order_id)
            return unsent if fits else None
        side = Side.SELL if pos.quantity > 0 else Side.BUY
        if not self._only_closes(pos.symbol, side, abs(left)):
            return None
        intent = OrderIntent(
            minute.astimezone(ZoneInfo(self.paper.timezone)).date(),
            minute,
            pos.symbol,
            side,
            abs(left),
            LiveOrderKind.LIMIT,
            LiveTif.DAY,
            price,
            market_limit(price, side, self.cfg),
            reason=reason.value,
        )
        # Marked before it is stored: another process that looks in between must know it as an exit.
        cid = client_order_id(self.cfg.name, self.version, minute, pos.symbol, side)
        self.oms.set_value(FLATTEN_KEY + cid, self.now().isoformat())
        return self.oms.create(intent)

    def _name_open_positions(self, cancelled: set[str], notes: dict[str, str], taken: set[str]) -> set[str]:
        """Name every position without working exits for its full size, and those `taken` by an order on the
        website: what still works there is older than this call. Returns the ids of working orders."""
        live: set[str] = set()
        closing: dict[tuple[str, Side], float] = {}
        for o in self.oms.orders(open_only=True):
            if o.state in (OrderState.NEW, OrderState.SUBMITTED) or o.kind is LiveOrderKind.STOP:
                continue
            view = self.broker.get_order(o.client_order_id)
            if view is None:
                continue
            fresh = self.oms.apply(view)
            if not fresh.state.is_open or view.detail in NOT_WORKING or o.client_order_id in cancelled:
                if fresh.state.is_open:
                    notes.setdefault(o.symbol, "the cancel of its older order isn't confirmed yet")
                continue
            live.add(o.client_order_id)
            closing[o.symbol, o.side] = closing.get((o.symbol, o.side), 0.0) + fresh.remaining
        unclear = {o.symbol for o in self.unclear}
        texts = {}
        session = self.now().astimezone(ZoneInfo(self.paper.timezone)).date()
        there = self.broker.positions()  # after the orders: a fill shows here
        dust = self._dust(there)
        for symbol, pos in sorted(there.items()):
            side = Side.SELL if pos.quantity > 0 else Side.BUY
            if (
                symbol in dust
                or symbol in unclear
                or (symbol not in taken and closing.get((symbol, side), 0.0) + EPS >= abs(pos.quantity))
            ):
                continue
            note = notes.get(symbol, "no order, or it was refused or cancelled")
            texts[f"{session} {symbol}"] = (
                f"{symbol}: {pos.quantity:g} shares have no working exit for all of them ({note}), "
                "check Alpaca's website"
            )
        self._name(texts)
        return live

    def _name(self, texts: dict[str, str]) -> None:
        """For the caller of `flatten`; each only once as an alert, as the last minutes repeat `flatten`."""
        self.not_closed += texts.values()
        new = [text for key, text in texts.items() if key not in self._named]
        self._named.update(texts)
        if new:
            self.alerter.critical(f"{self.cfg.name}: not everything could be closed", "\n".join(new))

    def _loss_pending(self) -> bool:
        """The loss limit has tripped, and not every position has its exit yet."""
        return self.halted() is not None and (self.oms.get_value(LOSS_KEY) or "").endswith(" pending")

    def _check_loss(self, *, at_once: bool = False) -> bool:
        """Max daily loss: flatten and halt. Returns False once tripped. A halted sleeve is checked too.

        Before it trips, a second look: `at_once` (and for an intraday sleeve) after a short pause, else at
        the next minute's `watch`; if that comes too late to count, after the pause too. Then
        `_ask_splits`. Its exits go out once a session, but are repeated at every check, whatever the equity,
        until each position has one: the first try may have cancelled the stops and then failed. Under a STOP
        file nothing is sold, only alerted."""
        session = self.now().astimezone(ZoneInfo(self.paper.timezone)).date()
        stopped = self.stop_file() is not None
        if self._loss_pending() and not stopped:
            self._sell_out()
            return False
        if (stopped and self._loss_noted == session) or (
            self.halted() and self.oms.get_value(LOSS_KEY) == f"{session} done"
        ):
            return False
        loss = self._loss_beyond_limit()
        seen = self._loss_seen
        if loss is not None and seen is None and not (at_once or self.intraday):
            self._loss_seen = self.now()
            self.oms.log_event("loss_seen", loss=loss)
            return True
        if loss is not None and (seen is None or at_once or self.now() - seen > LOSS_SEEN_FOR):
            self.sleep(LOSS_AGAIN_SECONDS)
            loss = self._loss_beyond_limit()
        self._loss_seen = None
        if loss is not None and self._ask_splits():
            loss = self._loss_beyond_limit()
        if loss is None:
            return True
        if stopped:
            self._loss_noted = session
            self.alerter.critical(
                f"{self.cfg.name}: loss limit reached under the kill switch",
                f"{loss}. The STOP file holds everything back: `paper flatten` closes the positions",
            )
            return False
        self.oms.set_value(LOSS_KEY, f"{session} pending")  # before the first cancel
        if before := self.halted():
            other = before.split("daily loss limit")[0].rstrip("; ")  # not the loss of an earlier day
            self.oms.set_value(HALT_KEY, f"{other}; {loss}" if other else loss)
            self.oms.log_event("halt", reason=loss)
            self.alerter.critical(f"{self.cfg.name}: loss limit reached while halted", loss)
        else:
            self.halt(loss)
        self._sell_out()
        return False

    def _sell_out(self) -> None:
        session = self.now().astimezone(ZoneInfo(self.paper.timezone)).date()
        earlier = not (self.oms.get_value(LOSS_KEY) or "").startswith(str(session))
        self.oms.set_value(LOSS_KEY, f"{session} pending")
        try:
            self.flatten("daily loss limit", leave=self._leave(), patient=True)
            if not self.not_closed:
                self.oms.set_value(LOSS_KEY, f"{session} done")
        finally:
            if earlier:
                self.alerter.critical(
                    f"{self.cfg.name}: loss exit goes on",
                    "On an earlier day the daily loss limit tripped, and not every position got its exit. "
                    f"The sleeve goes on selling. `paper resume {self.cfg.name}` or a STOP file ends that",
                )

    def _loss_beyond_limit(self) -> str | None:
        """Is the equity below the limit? In words, or None. The broker's figure, but stocks with a listed
        split at the new number of shares, where the broker shows the new price and the old number."""
        acct = self.broker.account()
        self._blocked = acct.trading_blocked
        equity = acct.equity
        if self._splits:
            positions = self.broker.positions()
            for s in self._split_stocks():
                ratio = self._splits[s][1]
                if _shows_split(positions[s], ratio):
                    equity += positions[s].market_value * (ratio - 1)
        floor = acct.last_equity * (1 - self.cfg.risk.max_daily_loss)
        return f"daily loss limit: equity {equity:,.2f} below {floor:,.2f}" if equity < floor else None

    def _split_stocks(self) -> dict[str, str]:
        """Held stocks with a split listed today whose old number of shares the broker still shows (so
        does our book, until a person enters the split: `correct.py`), with the reason to leave them alone."""
        if not self._splits:
            return {}
        today = self.now().astimezone(ZoneInfo(self.paper.timezone)).date()
        ours, opened = self.oms.expected_positions(), self.opened_sessions()
        entered = self.oms.split_on(today)  # then an equal number is the new one
        return {
            s: f"a split is listed, {self._splits[s][1]:g} new shares for one old, and Alpaca still shows "
            "the old number: nothing sent; close it on Alpaca's website, with the number after the split"
            for s, p in self.broker.positions().items()
            if s in self._splits
            and self._splits[s][0] == today
            and s not in entered
            and opened.get(s) != today  # sold and bought again since: the new number
            and abs(p.quantity - ours.get(s, 0.0)) <= QTY_TOLERANCE
        }

    def _ask_splits(self) -> bool:
        """Before an exit that sells the broker's number of shares: ask Alpaca which stocks held over the
        night split today. True if it names a new one. Not again within `SPLIT_AGAIN`. Without an answer
        everything goes on with the broker's figures."""
        now = self.now()
        if self._split_asked is not None and now - self._split_asked < SPLIT_AGAIN:
            return False
        session = now.astimezone(ZoneInfo(self.paper.timezone)).date()
        opened = self.opened_sessions()
        held = [
            s
            for s, p in sorted(self.broker.positions().items())
            if p.quantity and opened.get(s) != session and self._splits.get(s, (None,))[0] != session
        ]
        if not held:
            return False
        self._split_asked = now
        try:
            start = self.calendar.previous_session(session) + timedelta(days=1)
            seconds = self.paper.split_check_seconds
            found = self.data.share_changes(held, start, session, seconds).to_dict("records")
        except Exception as exc:
            self._split_unanswered = session
            self.oms.log_event("split_check_failed", why=f"{type(exc).__name__}: {exc}", symbols=held)
            return False
        self._split_unanswered = None
        listed = {a["symbol"]: float(a["ratio"]) for a in found if a["kind"] == ActionKind.SPLIT.value}
        self._splits.update({s: (session, ratio) for s, ratio in listed.items()})
        if listed:
            orders = self._cancel_too_large({s: ratio for s, ratio in listed.items() if ratio < 1})
            names = ", ".join(f"{s} ({ratio:g} new shares for one old)" for s, ratio in listed.items())
            self.alerter.critical(
                f"{self.cfg.name}: split listed for a held stock",
                f"{names}. While Alpaca shows the old number of shares, the loss limit counts the new one, "
                f"and no automatic exit goes out for the stock. Compare the shares on Alpaca's website"
                f"{orders}",
            )
        return bool(listed)

    def _cancel_too_large(self, reverse: Mapping[str, float]) -> str:
        """After a reverse split: cancel our orders for more shares than are left, stops too. Text for the
        alert, which must go out also if the broker fails here."""
        if not reverse:
            return ""
        try:
            there, old = self.broker.positions(), self._split_stocks()
        except BrokerError as exc:
            return f". Its orders could not be checked ({exc}): cancel stops for the old number yourself"
        gone: list[StoredOrder] = []
        failed: list[StoredOrder] = []
        for o in self.oms.orders(open_only=True):
            if o.symbol not in reverse or o.symbol not in there:
                continue
            left = abs(there[o.symbol].quantity) * (reverse[o.symbol] if o.symbol in old else 1.0)
            if o.remaining <= left + EPS:
                continue
            try:
                self.oms.cancel(o.client_order_id)
                gone.append(o)
            except BrokerError:
                failed.append(o)
        text = f". Cancelled, as larger than the new number: {listing(gone)}" if gone else ""
        if failed:
            text += f". NOT cancelled, do it on Alpaca's website: {listing(failed)}"
        return text

    # ---------------------------------------------------------------- end of day
    def end_of_day(
        self, session: date, opens: DayPrices | None = None, closes: DayPrices | None = None
    ) -> DayReport:
        """`opens`: the session's opening prices, to split a daily sleeve's fills (`open_fills`).
        `closes`: the closing ones, to value the account as its replay is valued."""
        report = DayReport(self.cfg.name, session)
        now = self.now()
        try:
            rec = self.reconcile(now)
            acct = self.broker.account()
            dust = self._dust(self.broker.positions())
        except BrokerError as exc:
            report.notes.append(f"broker unavailable: {exc}")
            return report
        self._blocked = acct.trading_blocked
        self._alert_block()
        self._report_dust(dust, set(rec.positions))
        if dust:
            report.notes.append(f"leftovers under $1: {', '.join(sorted(dust))}")
        report.equity = acct.equity
        report.day_pnl = acct.equity - acct.last_equity
        report.open_positions = len(rec.positions)
        tz = ZoneInfo(self.paper.timezone)
        fills = [f for f in self.oms.fills() if f.at.astimezone(tz).date() == session and not f.by_hand]
        report.fills = len(fills)
        report.overnight = not self.intraday
        dollars = sum(f.quantity * f.price for f in fills)
        if dollars:
            report.slippage_bps = sum(f.slippage_bps * f.quantity * f.price for f in fills) / dollars
        if report.overnight and fills and opens is not None:
            report.at_open = open_fills(fills, opens(sorted({f.symbol for f in fills}), session))
        if self.intraday and (left := sorted(set(rec.positions) - dust)):
            report.notes.append(f"NOT FLAT at the close: {', '.join(left)}")
            self.alerter.critical(f"{self.cfg.name}: not flat after the close", ", ".join(left))
        vetoes: dict[str, int] = {}
        for at, _, detail in self.oms.events("veto"):
            if at.astimezone(tz).date() == session:
                vetoes[detail["rule"]] = vetoes.get(detail["rule"], 0) + 1
        if vetoes:
            report.notes.append(
                "orders refused by risk checks: " + ", ".join(f"{n} {r}" for r, n in sorted(vetoes.items()))
            )
        if self.halted():
            report.notes.append(f"halted: {self.halted()}")
        if self.stop_file() is not None:
            report.notes.append("kill switch on")
        self.oms.log_event(
            "eod", session=session, equity=acct.equity, cash=acct.cash, positions=rec.positions
        )
        self._write_equity(session, acct, self._at_close(session, acct.cash, rec.positions, closes))
        return report

    def _report_dust(self, dust: set[str], held: set[str]) -> None:
        """Each leftover once, until the position is gone."""
        known = set(json.loads(self.oms.get_value(DUST_KEY) or "[]"))
        if new := sorted(dust - known):
            self.alerter.info(
                f"{self.cfg.name}: leftover under $1",
                f"{', '.join(new)}: too small for an order at Alpaca. It stays in the account and in the "
                "reconciliation, but doesn't count as a position",
            )
        if (now := (known & held) | dust) != known:
            self.oms.set_value(DUST_KEY, json.dumps(sorted(now)))

    def _at_close(
        self, session: date, cash: float, positions: Mapping[str, float], closes: DayPrices | None
    ) -> float | None:
        """The account at the official closing prices; None if one is missing, or if this isn't the session's
        own evening (these are today's positions)."""
        if self.now().astimezone(ZoneInfo(self.paper.timezone)).date() != session:
            return None
        prices = closes(sorted(positions), session) if positions and closes is not None else {}
        if missing := [s for s in sorted(positions) if not prices.get(s, 0.0) > 0]:
            self.oms.log_event("no_close", session=session, symbols=missing)
            return None
        return cash + sum(q * prices[s] for s, q in positions.items())

    def _write_equity(self, session: date, account: Account, at_close: float | None) -> None:
        """`equity` is the broker's figure, at after-hours prices by 16:30: the loss limit, the gates and the
        pages use it. `equity_at_close` is ours, for the comparison with the replay."""
        row = {"session": session.isoformat(), "equity": account.equity, "cash": account.cash}
        if at_close is not None:
            row["equity_at_close"] = at_close
        path = self.dir / "equity.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row) + "\n")

    def close(self) -> None:
        self.oms.close()
