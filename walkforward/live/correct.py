"""Corrections of a halted sleeve's order book (`wf paper correct`), for what happened to a position without
an order of ours: a split, a new symbol, a trade made on Alpaca's website, cash for a fraction of a share.

An entry must make our number of shares equal to Alpaca's, so it can't invent a position. If two things
happened to one stock, only the last entry can: those before it say so (`more`), and until the last one is
entered the startup check halts the sleeve again. An entry is a row of its
own; no fill is changed (`oms.corrected` applies the rows on reading). A wrong one is undone by a second.
The strategy's saved state stays as it is: it holds dates, and the next decision reads the positions.
Not covered: mergers, spin-offs, units exchanged for other securities.
"""

from __future__ import annotations

import math
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import date, datetime, time

import pandas as pd

from walkforward.data.bars import NY
from walkforward.data.sources.base import ActionKind
from walkforward.engine.orders import Side
from walkforward.live.brokers.base import Broker, BrokerOrder, BrokerPosition, OrderState
from walkforward.live.oms import (
    HELD_SALE_KEY,
    Correction,
    FillRecord,
    OrderManager,
    StoredOrder,
    in_force,
    positions_of,
)
from walkforward.live.reconcile import BASELINE_KEY, QTY_TOLERANCE
from walkforward.live.runner import HALT_KEY

BUSY = "the order book is in use: nothing written, try again"


class CorrectionError(ValueError):
    """The correction doesn't fit: nothing is written."""


def _morning(day: date) -> datetime:
    return datetime.combine(day, time(0), NY)


def _unequal(symbol: str, ours: float, there: float) -> str:
    return (
        f"{symbol}: our book would have {ours:g} shares, Alpaca has {there:g}. If this stock had a split or "
        "a new symbol and also a trade on the website: enter the split or symbol first, with --more-to-come, "
        "then the trade without it"
    )


def _above_zero(what: str, value: float) -> None:
    if not (math.isfinite(value) and value > 0):
        raise CorrectionError(f"{what} must be above 0, not {value:g}")


def listed_split(found: pd.DataFrame, new: float, old: float, ex_date: date) -> None:
    """Refuse a split that is not among Alpaca's (`found`)."""
    rows = found[found["kind"] == ActionKind.SPLIT.value]
    for day, ratio in zip(rows["ex_date"], rows["ratio"], strict=True):
        if day == ex_date and math.isclose(ratio, new / old, rel_tol=1e-6):
            return
    there = [
        f"{r:g} new shares for one old on {d}" for d, r in zip(rows["ex_date"], rows["ratio"], strict=True)
    ]
    raise CorrectionError(
        f"{new:g}:{old:g} is {new / old:g} new shares for one old on {ex_date}, but Alpaca lists: "
        f"{'; '.join(there) or 'nothing for that day'}"
    )


def split(
    oms: OrderManager,
    broker: Broker,
    symbol: str,
    new: float,
    old: float,
    ex_date: date,
    reason: str,
    *,
    to: str = "",
    cash_paid: float | None = None,
    rounded_up: bool = False,
    more: bool = False,
) -> Correction:
    """`new` shares for `old`, perhaps with a new symbol (`to`). `cash_paid`: for the fraction of a share that
    is missing at Alpaca afterwards; it is entered as sold for that. `rounded_up`: Alpaca made a whole share
    of the fraction; the rest is entered as bought for nothing. `more`: another entry follows, so Alpaca's
    number doesn't show yet what became of the fraction: it follows from ours."""
    if not (new > 0 and old > 0) or new == old:
        raise CorrectionError(f"{new:g}:{old:g} is no split")
    entry = Correction("split", symbol, _morning(ex_date), reason, to, new / old)
    ours = positions_of(oms.fills(adding=entry)).get(entry.symbol_now, 0.0)
    there = broker.positions().get(entry.symbol_now)
    have = 0.0 if there is None else there.quantity
    if more:
        whole = math.ceil(abs(ours) - QTY_TOLERANCE) if rounded_up else math.floor(abs(ours) + QTY_TOLERANCE)
        have = math.copysign(whole, ours) if rounded_up or cash_paid is not None else ours
    rest = ours - have
    if abs(rest) <= QTY_TOLERANCE:
        if rounded_up or cash_paid is not None:
            raise CorrectionError("no fraction of a share is left: leave out --cash-paid and --rounded-up")
        return entry
    if abs(rest) >= 1 or not ours:
        raise CorrectionError(_unequal(entry.symbol_now, ours, have))
    if rest * ours < 0:
        if not rounded_up or cash_paid is not None:
            raise CorrectionError(
                f"Alpaca has {abs(rest):g} more ({have:g} against {ours:g}). If it rounded the fraction up "
                "to a whole share, use --rounded-up, without --cash-paid"
            )
        return replace(entry, quantity=-rest)
    if cash_paid is None or rounded_up:
        raise CorrectionError(
            f"{abs(rest):g} shares are missing at Alpaca ({ours:g} against {have:g}). If they were paid in "
            "cash, add --cash-paid with the amount (0 if it hasn't arrived yet: undo and repeat it then)"
        )
    if not (math.isfinite(cash_paid) and cash_paid >= 0):
        raise CorrectionError("--cash-paid can't be negative")
    return replace(entry, quantity=-rest, price=cash_paid / abs(rest))


def new_symbol(old: str, new: str, day: date, reason: str) -> Correction:
    return Correction("symbol", old, _morning(day), reason, new)


def by_hand(symbol: str, side: Side, quantity: float, price: float, at: datetime, reason: str) -> Correction:
    """A trade made on Alpaca's website; several of one stock as one, at their average price."""
    _above_zero("the number of shares", quantity)
    _above_zero("the price", price)
    return Correction("trade", symbol, at, reason, quantity=side.sign * quantity, price=price)


def undo(oms: OrderManager, number: int, reason: str) -> Correction:
    """An entry after which correction `number` no longer counts."""
    first = _to_undo(oms, number)
    return Correction("undo", first.symbol, first.effective, reason, first.to_symbol, undoes=number)


def _to_undo(oms: OrderManager, number: int) -> Correction:
    for c in in_force(oms.corrections()):
        if c.id == number:
            return c
    raise CorrectionError(f"can't undo {number}: no such correction, already undone, or itself an undo")


def _held_sales(oms: OrderManager) -> list[StoredOrder]:
    """Unsent sales that wait for the end of the halt: nothing of them is at the broker."""
    return [
        o
        for o in oms.orders(open_only=True)
        if o.state is OrderState.NEW and oms.get_value(HELD_SALE_KEY + o.client_order_id) is not None
    ]


def _outdated(oms: OrderManager, entry: Correction) -> list[StoredOrder]:
    """Held sales whose number of shares or symbol the entry changes."""
    return [o for o in _held_sales(oms) if o.symbol in (entry.symbol, entry.symbol_now)]


def _check_allowed(oms: OrderManager, open_orders: Sequence[BrokerOrder], entry: Correction) -> None:
    if not oms.get_value(HALT_KEY):
        raise CorrectionError(f"{oms.sleeve} is not halted: it halts itself once the books differ")
    if len(oms.orders(open_only=True)) > len(_held_sales(oms)) or open_orders:
        raise CorrectionError(
            f"{oms.sleeve} has an open order: cancel it first, on Alpaca's website "
            "(one that never got there is closed the next day by itself)"
        )
    if not entry.reason.strip():
        raise CorrectionError("give a reason")
    if entry.effective > oms.now():
        raise CorrectionError(f"{entry.effective.astimezone(NY):%Y-%m-%d %H:%M} is in the future")
    if entry.undoes is not None:
        _to_undo(oms, entry.undoes)
    if entry.ratio != 1 and entry.symbol in oms.split_on(entry.effective.astimezone(NY).date()):
        raise CorrectionError(f"a split of {entry.symbol} on that day is already entered: undo it first")


def _check_booked(entry: Correction, old: float, there: Mapping[str, float]) -> None:
    """An entry made before Alpaca books the split: our book would have the new number, Alpaca the old number
    at the new price, and the loss limit would take that for a loss and sell the other stocks."""
    if entry.ratio == 1:
        return
    for s in (entry.symbol, entry.symbol_now):
        if s in there and abs(there[s] - old) <= QTY_TOLERANCE:
            raise CorrectionError(
                f"Alpaca shows {there[s]:g} {s}, the number from before the split. If it hasn't booked the "
                "split yet, wait. If it has, and your sale left just this number, add --sold-meanwhile"
            )


def _sold_too_early(fills: Sequence[FillRecord], symbol: str) -> bool:
    """Do the sales run ahead of the purchases at any time? (A sleeve without short positions.)"""
    held = 0.0
    for f in fills:
        held += f.signed_quantity if f.symbol == symbol else 0.0
        if held < -QTY_TOLERANCE:
            return True
    return False


def plan(
    oms: OrderManager,
    positions: Mapping[str, BrokerPosition],
    open_orders: Sequence[BrokerOrder],
    cash: float,
    entry: Correction,
    more: bool = False,
    sold: bool = False,
) -> str:
    """What `entry` would change, against the account as the broker shows it; raises if it is not allowed.
    `more`: another entry for this stock follows, so the numbers needn't be equal yet. `sold`: Alpaca has
    booked the split, although it shows the number from before it."""
    _check_allowed(oms, open_orders, entry)
    fills = oms.fills(adding=entry)
    before, after = oms.expected_positions(), positions_of(fills)
    if before == after:
        raise CorrectionError(f"{entry.symbol}: this changes no position in our book")
    there = {s: p.quantity for s, p in positions.items()}
    if more and not sold:
        _check_booked(entry, before.get(entry.symbol, 0.0), there)
    lines = []
    for s in dict.fromkeys((entry.symbol, entry.symbol_now)):
        old, new, have = before.get(s, 0.0), after.get(s, 0.0), there.get(s, 0.0)
        if entry.undoes is None and not more and abs(new - have) > QTY_TOLERANCE:
            raise CorrectionError(_unequal(s, new, have))
        lines.append(f"{s}: our book {old:g} -> {new:g} shares, Alpaca {have:g}")
    if entry.kind == "trade" and _sold_too_early(fills, entry.symbol):
        lines.append("at that time our book held fewer shares than were sold: check --at")
    baseline = oms.get_value(BASELINE_KEY)
    if baseline is not None:
        ours = float(baseline) - sum(f.signed_quantity * f.price for f in fills)
        word = "more" if ours > cash else "less"
        lines.append(
            f"cash: our book {ours:,.2f}, {abs(ours - cash):,.2f} {word} than Alpaca. Dividends and fees "
            "explain a little; otherwise check the price or the amount"
        )
    differ = [
        s
        for s in sorted(after.keys() | there.keys())
        if abs(after.get(s, 0) - there.get(s, 0)) > QTY_TOLERANCE
    ]
    for o in _outdated(oms, entry):
        lines.append(f"the waiting sale of {o.quantity:g} {o.symbol} is cancelled: its number is from before")
    if differ:
        lines.append(f"still different from Alpaca afterwards: {', '.join(differ)}")
    if more:
        lines.append(f"not finished: enter what else happened to {entry.symbol_now} before you resume")
    return "\n".join(lines)


def refresh(oms: OrderManager, broker: Broker) -> None:
    """Our open orders as the broker has them now, one cancelled on its website for example. Not `sync`: that
    may send an unanswered exit again."""
    for order in oms.orders(open_only=True):
        if order.state is not OrderState.NEW:
            seen = broker.get_order(order.client_order_id)
            if seen is not None:
                oms.apply(seen)


def show(oms: OrderManager, broker: Broker, entry: Correction, more: bool = False, sold: bool = False) -> str:
    return plan(oms, broker.positions(), broker.open_orders(), broker.account().cash, entry, more, sold)


def write(
    oms: OrderManager, broker: Broker, entry: Correction, more: bool = False, sold: bool = False
) -> int:
    """Store the entry and return its number. Checked again inside the transaction: the runner may have
    written something since."""
    positions, orders, cash = broker.positions(), broker.open_orders(), broker.account().cash
    dropped = 0
    try:
        plan(oms, positions, orders, cash, entry, more, sold)  # raises before anything is cancelled
        for o in _outdated(oms, entry):  # before the entry: after a crash the sale is missing, never wrong
            oms.cancel(o.client_order_id)
            dropped += 1
        return oms.add_correction(entry, lambda: plan(oms, positions, orders, cash, entry, more, sold))
    except (sqlite3.OperationalError, CorrectionError) as exc:
        text = str(exc) if isinstance(exc, CorrectionError) else f"{BUSY} ({exc})"
        if dropped:
            text += f". But the waiting sale of {entry.symbol} is already cancelled"
        raise CorrectionError(text) from exc
