"""Reconciliation, crash recovery checks, clock drift and stale data (SPEC §12.2).

The order manager is the only thing trading its paper account, so the account must show exactly
the positions its recorded fills imply and exactly its working orders. `reconcile` brings every
order up to date from the broker, then compares:

- positions (halt on any difference),
- open orders (an order at the broker the OMS doesn't know, or the reverse: halt; the reverse includes an
  unresolved order that isn't sent again: the sleeve is stopped or halted, or it is from an earlier day;
  only a warning for an entry held back because of a broken cost table, and nothing for a daily sleeve's
  order that waits for the next try before the open, or that a check refused on such a try, or for one that
  the broker stopped, suspended or gave an unknown state, `OrderManager.stuck`: a person is told of it),
- cash against the baseline minus fill notional (warning only: fees aren't orders, and in a live
  account neither are dividends; paper accounts book no dividends and no splits, `ex_dates.py`).

The answers come one after the other: every open order, the account, the positions, the open orders. A fill in
between looks like a difference. So if the first look finds one that would halt, everything is read a second
time at once, and only what that look finds counts. No order is sent in the second look.

On first start the account must be flat with no open orders; the runner adopts nothing it didn't
place. The runner calls this at startup (and refuses to trade until it passes), every few minutes
during the session, and at the end of the day.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from walkforward.live.brokers.base import Broker, OrderState
from walkforward.live.oms import HELD_ENTRY, HELD_FOR_CHECKS, HELD_REFUSED, OrderManager

QTY_TOLERANCE = 1e-6
BASELINE_KEY = "baseline_cash"


class Severity(StrEnum):
    HALT = "halt"
    WARN = "warn"


@dataclass(frozen=True)
class Mismatch:
    kind: str
    key: str  # symbol or client_order_id
    expected: float | str
    actual: float | str
    severity: Severity = Severity.HALT

    def describe(self) -> str:
        return f"{self.kind} {self.key}: expected {self.expected}, broker has {self.actual}"


@dataclass(frozen=True)
class ReconcileReport:
    at: datetime
    mismatches: list[Mismatch] = field(default_factory=list)
    positions: dict[str, float] = field(default_factory=dict)
    equity: float = 0.0
    cash: float = 0.0

    @property
    def ok(self) -> bool:
        """No mismatch that must halt trading."""
        return not any(m.severity is Severity.HALT for m in self.mismatches)

    def summary(self) -> str:
        if not self.mismatches:
            return f"reconciled: {len(self.positions)} positions, equity {self.equity:,.2f}"
        return "; ".join(m.describe() for m in self.mismatches)


def reconcile(
    oms: OrderManager,
    broker: Broker,
    now: datetime,
    *,
    cash_tolerance: float = 1.0,
    sell_fee_bps: float = 0.0,
) -> ReconcileReport:
    """Compare the OMS with the broker account (after syncing every open order), twice if the first look finds
    a difference that would halt: an order may have filled while the answers came in.

    The ledger has no fees; the broker deducts regulatory fees on sales (SEC fee, FINRA TAF), so its
    cash may fall short of ours by up to `sell_fee_bps` of everything sold, never the other way."""
    first = _compare(oms, broker, now, cash_tolerance, sell_fee_bps)
    if first.ok:
        return first
    oms.log_event("reconcile_again", summary=first.summary())
    return _compare(oms, broker, now, cash_tolerance, sell_fee_bps, resend=False)


def _compare(
    oms: OrderManager,
    broker: Broker,
    now: datetime,
    cash_tolerance: float,
    sell_fee_bps: float,
    *,
    resend: bool = True,
) -> ReconcileReport:
    oms.sync(resend=resend)
    account = broker.account()
    actual = {s: p.quantity for s, p in broker.positions().items() if abs(p.quantity) > QTY_TOLERANCE}
    broker_open = {o.client_order_id for o in broker.open_orders()}
    mismatches: list[Mismatch] = []
    baseline = oms.get_value(BASELINE_KEY)
    if baseline is None and not oms.orders():
        # First start: adopt nothing we didn't place.
        if actual or broker_open:
            mismatches.append(
                Mismatch(
                    "first_start",
                    "account",
                    "flat with no open orders",
                    f"{len(actual)} positions, {len(broker_open)} open orders",
                )
            )
        else:
            oms.set_value(BASELINE_KEY, repr(account.cash))
            oms.log_event("baseline", cash=account.cash)
        return ReconcileReport(now, mismatches, actual, account.equity, account.cash)
    expected = oms.expected_positions()
    for symbol in sorted(set(expected) | set(actual)):
        e, a = expected.get(symbol, 0.0), actual.get(symbol, 0.0)
        if abs(e - a) > QTY_TOLERANCE:
            mismatches.append(Mismatch("position", symbol, e, a))
    ours_open = {o.client_order_id for o in oms.orders(open_only=True) if o.state is not OrderState.NEW}
    for cid in sorted(broker_open - ours_open):
        mismatches.append(Mismatch("unknown_order", cid, "not in OMS", "open"))
    for cid in sorted(ours_open - broker_open):
        if why := oms.held_back.get(cid):
            if why in (HELD_FOR_CHECKS, HELD_REFUSED):
                continue
            severity = Severity.WARN if why == HELD_ENTRY else Severity.HALT
            mismatches.append(Mismatch("held_order", cid, "submitted", f"no such order ({why})", severity))
            continue
        if oms.stuck(cid):
            continue
        mismatches.append(Mismatch("missing_order", cid, "open", "not open at broker"))
    if baseline is not None:
        fills = oms.fills()
        expected_cash = float(baseline) - sum(f.signed_quantity * f.price for f in fills)
        sold = sum(-f.signed_quantity * f.price for f in fills if f.signed_quantity < 0)
        shortfall = expected_cash - account.cash  # > 0: the broker has less (fees)
        if not -cash_tolerance <= shortfall <= cash_tolerance + sold * sell_fee_bps * 1e-4:
            mismatches.append(
                Mismatch("cash", "account", round(expected_cash, 2), round(account.cash, 2), Severity.WARN)
            )
    return ReconcileReport(now, mismatches, actual, account.equity, account.cash)


def clock_drift_seconds(broker: Broker, now: datetime) -> float:
    """Host clock minus broker clock, in seconds."""
    return (now - broker.clock().timestamp).total_seconds()


def is_stale(latest_bar_end: datetime | None, now: datetime, max_age_seconds: float) -> bool:
    """True if there is no bar yet or the newest bar ended more than `max_age_seconds` ago."""
    return latest_bar_end is None or (now - latest_bar_end).total_seconds() > max_age_seconds
