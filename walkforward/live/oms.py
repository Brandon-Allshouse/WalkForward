"""Order management system: persistent order state machine with idempotent submission (SPEC §12.2).

Every order goes through one state machine, persisted in SQLite before anything is sent:

    new -> submitted -> accepted -> partially_filled -> filled / cancelled / rejected / expired

Every transition is written to `transitions` with a timestamp. Illegal transitions raise. But an answer of the
broker that doesn't fit our state never does, since that would keep the caller from every other order: its
fills are booked, the state stays, and a person is told (`on_trouble`).

Idempotency: an order's `client_order_id` is derived from the decision (sleeve, strategy version,
decision time, symbol, side), so recomputing the same decision after a crash yields the same id.
The order is stored as `submitted` *before* the request goes out; if the answer is lost (timeout),
the order is looked up by id at the broker before anything is resent, and a resend with the same
id is refused by the broker as a duplicate. A retry can never double-submit.
"Unknown at the broker" may only mean "not there yet", so such an order stays `submitted`. It is sent again
only on the New York day it was first sent, and only if the runner's `hold` has no objection. On a later
day a day order is closed in our book: had it arrived, the broker would know it, and it can't trade any more.
A good-till-cancelled order would still trade if it did arrive, so it stays open and halts the sleeve.
All this relies on the broker refusing a used id also when that order has long been filled. Our simulated
broker does. Alpaca's paper account refused the id of an open and of a cancelled order (2026-12-23); also
refused for two filled orders (2026-12-23, paper).

Fills are recorded from increases in the broker's filled quantity (price from the change in the
average fill price), each with the decision-time price, so slippage can be measured per fill. A fill's time
is the broker's (`filled_at`, the latest execution in the increase); ours, when we noticed it, only if the
broker gives none or an impossible one.
A `corrections` row says what happened to a position without an order of ours: a split, a new symbol, a
trade made on the broker's website (`live/correct.py`). It changes no fill: `fills` applies them on reading.
Otherwise the OMS is the only writer to its paper account, so the positions its fills imply are what the
broker must show (checked by `reconcile.py`).
"""

from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from walkforward.data.bars import NY
from walkforward.engine.orders import Side
from walkforward.live.brokers.base import (
    Broker,
    BrokerError,
    BrokerOrder,
    BrokerRejectedError,
    BrokerTimeoutError,
    BrokerUnavailableError,
    DuplicateOrderError,
    LiveOrderKind,
    LiveTif,
    OrderRequest,
    OrderState,
)

log = logging.getLogger(__name__)

EPS = 1e-9
ARRIVES_WITHIN = timedelta(hours=1)  # a request without an answer is certainly not on its way any more

S = OrderState
ALLOWED: dict[OrderState, frozenset[OrderState]] = {
    S.NEW: frozenset({S.SUBMITTED, S.CANCELLED}),
    S.SUBMITTED: frozenset({S.ACCEPTED, S.PARTIALLY_FILLED, S.FILLED, S.CANCELLED, S.REJECTED, S.EXPIRED}),
    S.ACCEPTED: frozenset({S.PARTIALLY_FILLED, S.FILLED, S.CANCELLED, S.REJECTED, S.EXPIRED}),
    S.PARTIALLY_FILLED: frozenset({S.PARTIALLY_FILLED, S.FILLED, S.CANCELLED, S.REJECTED, S.EXPIRED}),
    S.FILLED: frozenset(),
    S.CANCELLED: frozenset(),
    S.REJECTED: frozenset(),
    S.EXPIRED: frozenset(),
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
    client_order_id TEXT PRIMARY KEY,
    sleeve TEXT NOT NULL,
    strategy_version TEXT NOT NULL,
    session TEXT NOT NULL,
    decision_time TEXT NOT NULL,
    symbol TEXT NOT NULL,
    side TEXT NOT NULL,
    quantity REAL NOT NULL,
    kind TEXT NOT NULL,
    tif TEXT NOT NULL,
    limit_price REAL,
    stop_price REAL,
    decision_price REAL NOT NULL,
    reason TEXT NOT NULL,
    state TEXT NOT NULL,
    broker_id TEXT,
    filled_quantity REAL NOT NULL DEFAULT 0,
    filled_avg_price REAL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS orders_state ON orders(state);
CREATE TABLE IF NOT EXISTS transitions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    client_order_id TEXT NOT NULL,
    from_state TEXT,
    to_state TEXT NOT NULL,
    at TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS fills (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    client_order_id TEXT NOT NULL,
    symbol TEXT NOT NULL,
    side TEXT NOT NULL,
    quantity REAL NOT NULL,
    price REAL NOT NULL,
    decision_price REAL NOT NULL,
    at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS corrections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    kind TEXT NOT NULL,
    symbol TEXT NOT NULL,
    effective TEXT NOT NULL,
    reason TEXT NOT NULL,
    to_symbol TEXT NOT NULL,
    ratio REAL NOT NULL,
    quantity REAL NOT NULL,
    price REAL NOT NULL,
    undoes INTEGER
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    kind TEXT NOT NULL,
    detail TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS kv (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


class IllegalTransitionError(RuntimeError):
    """An order was asked to move to a state its current state can't reach."""


def client_order_id(
    sleeve: str, strategy_version: str, decision_time: datetime, symbol: str, side: Side
) -> str:
    """Deterministic id for one order of one decision (at most one per symbol and side)."""
    key = f"{sleeve}|{strategy_version}|{decision_time.astimezone(UTC).isoformat()}|{symbol}|{side.value}"
    return "wf-" + hashlib.sha256(key.encode()).hexdigest()[:40]


@dataclass(frozen=True)
class OrderIntent:
    """A decided order, before it is stored."""

    session: date
    decision_time: datetime
    symbol: str
    side: Side
    quantity: float
    kind: LiveOrderKind
    tif: LiveTif
    decision_price: float  # last price seen when the decision was made (or `OrderManager.reprice` ran)
    limit_price: float | None = None
    stop_price: float | None = None
    reason: str = "strategy"


@dataclass(frozen=True)
class StoredOrder:
    client_order_id: str
    sleeve: str
    strategy_version: str
    session: date
    decision_time: datetime
    symbol: str
    side: Side
    quantity: float
    kind: LiveOrderKind
    tif: LiveTif
    limit_price: float | None
    stop_price: float | None
    decision_price: float
    reason: str
    state: OrderState
    broker_id: str | None
    filled_quantity: float
    filled_avg_price: float | None
    detail: str

    @property
    def remaining(self) -> float:
        return self.quantity - self.filled_quantity

    def request(self) -> OrderRequest:
        return OrderRequest(
            self.client_order_id,
            self.symbol,
            self.side,
            self.quantity,
            self.kind,
            self.tif,
            self.limit_price,
            self.stop_price,
        )


@dataclass(frozen=True)
class FillRecord:
    client_order_id: str
    symbol: str
    side: Side
    quantity: float
    price: float
    decision_price: float
    at: datetime
    stop_price: float | None = None  # a stop order's trigger
    ratio: float = 1.0  # shares now for one share traded: later splits (`corrected`)
    traded_as: str | None = None  # the symbol then, if a later correction concerns this fill
    by_hand: bool = False  # not an order of ours: a trade on the website, or cash for a fraction

    def as_traded(self) -> FillRecord:
        """The shares, prices and symbol of the day it traded."""
        if self.traded_as is None:
            return self
        return replace(self._scaled(1 / self.ratio, self.traded_as), ratio=1.0, traded_as=None)

    def _scaled(self, ratio: float, symbol: str) -> FillRecord:
        """`ratio` new shares for one old: the dollars stay the same."""
        return replace(
            self,
            symbol=symbol,
            quantity=self.quantity * ratio,
            price=self.price / ratio,
            decision_price=self.decision_price / ratio,
            stop_price=None if self.stop_price is None else self.stop_price / ratio,
            ratio=self.ratio * ratio,
            traded_as=self.traded_as or self.symbol,
        )

    @property
    def signed_quantity(self) -> float:
        return self.side.sign * self.quantity

    @property
    def slippage_bps(self) -> float:
        """Cost in bps (positive = worse) versus the decision price, for a stop order versus its stop price:
        the way from the decision to the stop is the market's move, not a cost (as in `costs/fills.py`)."""
        if self.by_hand:
            return 0.0
        reference = self.decision_price if self.stop_price is None else self.stop_price
        return self.side.sign * (self.price / reference - 1) * 1e4


@dataclass(frozen=True)
class Correction:
    """A position changed without an order of ours, from `effective` on. What was traded before it counts
    `ratio` times and as `to_symbol`; `quantity` (signed) more shares were traded then at `price`."""

    kind: str
    symbol: str
    effective: datetime
    reason: str
    to_symbol: str = ""  # "": the same
    ratio: float = 1.0
    quantity: float = 0.0
    price: float = 0.0
    undoes: int | None = None  # the id of an entry that no longer counts
    id: int = 0
    at: datetime | None = None  # when it was entered

    @property
    def symbol_now(self) -> str:
        return self.to_symbol or self.symbol


def in_force(corrections: list[Correction]) -> list[Correction]:
    """Those not undone, in the order they happened."""
    undone = {c.undoes for c in corrections}
    kept = [c for c in corrections if c.undoes is None and c.id not in undone]
    return sorted(kept, key=lambda c: c.effective)


def corrected(fills: list[FillRecord], corrections: list[Correction]) -> list[FillRecord]:
    """The fills in today's shares and symbols, with the trades made by hand; oldest first."""
    entries = in_force(corrections)
    if not entries:
        return fills
    out = list(fills)
    for c in entries:
        if c.ratio != 1 or c.symbol_now != c.symbol:
            out = [
                f._scaled(c.ratio, c.symbol_now)
                if f.symbol == c.symbol and (f.at < c.effective or (f.by_hand and f.at == c.effective))
                else f
                for f in out
            ]
        if c.quantity:
            side = Side.BUY if c.quantity > 0 else Side.SELL
            cid, size = f"correction-{c.id}", abs(c.quantity)
            out.append(FillRecord(cid, c.symbol_now, side, size, c.price, c.price, c.effective, by_hand=True))
    return sorted(out, key=lambda f: f.at)


def positions_of(fills: list[FillRecord]) -> dict[str, float]:
    out: dict[str, float] = {}
    for f in fills:
        out[f.symbol] = out.get(f.symbol, 0.0) + f.signed_quantity
    return {s: q for s, q in out.items() if abs(q) > EPS}


def read_fills(db: sqlite3.Connection) -> list[FillRecord]:
    """As recorded, before any correction."""
    rows = db.execute(
        "SELECT f.*, o.stop_price FROM fills f JOIN orders o USING (client_order_id) ORDER BY f.id"
    )
    return [
        FillRecord(
            r["client_order_id"], r["symbol"], Side(r["side"]), r["quantity"], r["price"],
            r["decision_price"], datetime.fromisoformat(r["at"]), r["stop_price"],
        )
        for r in rows
    ]  # fmt: skip


def read_corrections(db: sqlite3.Connection) -> list[Correction]:
    """Every entry, also those undone. A reader may come before the table: `OrderManager` creates it."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name = 'corrections'").fetchone():
        return []
    return [
        Correction(
            r["kind"], r["symbol"], datetime.fromisoformat(r["effective"]), r["reason"], r["to_symbol"],
            r["ratio"], r["quantity"], r["price"], r["undoes"], r["id"], datetime.fromisoformat(r["at"]),
        )
        for r in db.execute("SELECT * FROM corrections ORDER BY id")
    ]  # fmt: skip


def _row_to_order(r: sqlite3.Row) -> StoredOrder:
    return StoredOrder(
        client_order_id=r["client_order_id"],
        sleeve=r["sleeve"],
        strategy_version=r["strategy_version"],
        session=date.fromisoformat(r["session"]),
        decision_time=datetime.fromisoformat(r["decision_time"]),
        symbol=r["symbol"],
        side=Side(r["side"]),
        quantity=r["quantity"],
        kind=LiveOrderKind(r["kind"]),
        tif=LiveTif(r["tif"]),
        limit_price=r["limit_price"],
        stop_price=r["stop_price"],
        decision_price=r["decision_price"],
        reason=r["reason"],
        state=OrderState(r["state"]),
        broker_id=r["broker_id"],
        filled_quantity=r["filled_quantity"],
        filled_avg_price=r["filled_avg_price"],
        detail=r["detail"],
    )


# `held_back` for this reason is only a warning when reconciling: the sleeve must go on closing positions.
HELD_ENTRY = "not sent again: no new positions while the cost table is broken or the account blocked"
# For these two not even that: the next try sends the order, or a check has refused it and said so.
HELD_FOR_CHECKS = "not sent again before this morning's checks"
HELD_REFUSED = "not sent again: refused by a check after a try without an answer"
CANCEL_TOLD_KEY = "cancel_failed:"  # + client order id: its failed cancel has been alerted
TROUBLE_KEY = "trouble:"  # + client order id: what has been alerted about it
REFUSED_KEY = "refused:"  # + client order id: such an order
HELD_SALE_KEY = "held_sale:"  # + client order id: an unsent exit that a halt or STOP file holds back


class OrderManager:
    """Orders of one sleeve on one broker account, persisted in `db_path`."""

    def __init__(
        self,
        db_path: Path,
        broker: Broker,
        *,
        sleeve: str,
        strategy_version: str,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        hold: Callable[[StoredOrder], str | None] = lambda order: None,
        on_never_arrived: Callable[[StoredOrder], None] = lambda order: None,
        on_refused_filled: Callable[[StoredOrder], None] = lambda order: None,
        on_cancel_failed: Callable[[BrokerError], None] = lambda exc: None,
        on_trouble: Callable[[StoredOrder, str], None] = lambda order, why: None,
        day_over: Callable[[datetime], bool] | None = None,
    ) -> None:
        """`hold(order)`: why an order that the broker doesn't know must not be sent again now (None: it may).
        It then stays `submitted`, and reconciliation reports it. `on_never_arrived` hears of every
        order that is closed because it never reached the broker, `on_refused_filled` of every new fill of
        an order that a check had refused, `on_cancel_failed` of the first failed cancel of each of them,
        `on_trouble` once of an accepted order that the broker rejects or suspends, or that it describes in a
        way that doesn't fit. `day_over(sent)`: is the session over for which a day order sent then counts?
        One sent after the close counts for the next. Without it: is it a later day?"""
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.db_path = db_path
        self.broker = broker
        self.sleeve = sleeve
        self.strategy_version = strategy_version
        self.now = now
        self.hold = hold
        self.on_never_arrived = on_never_arrived
        self.on_refused_filled = on_refused_filled
        self.on_cancel_failed = on_cancel_failed
        self.on_trouble = on_trouble
        self.day_over = day_over or self._later_day
        self.held_back: dict[str, str] = {}  # as of the last `sync`: orders not sent again, and why
        self._held_noted: set[str] = set()
        self.unreachable = False  # the last order sent did not get through to the broker
        # The scheduler's startup runs on the main thread and its jobs on one worker thread, one at a time
        # (single-worker executor), so the connection is shared across threads but never used concurrently.
        self._db = sqlite3.connect(db_path, isolation_level=None, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.executescript(SCHEMA)

    def _later_day(self, sent: datetime) -> bool:
        return sent.astimezone(NY).date() < self.now().astimezone(NY).date()

    def close(self) -> None:
        self._db.close()

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        self._db.execute("BEGIN IMMEDIATE")
        try:
            yield self._db
        except BaseException:
            self._db.execute("ROLLBACK")
            raise
        self._db.execute("COMMIT")

    def _ts(self) -> str:
        return self.now().astimezone(UTC).isoformat()

    # ---------------------------------------------------------------- key/value and audit events
    def get_value(self, key: str) -> str | None:
        row = self._db.execute("SELECT value FROM kv WHERE key = ?", (key,)).fetchone()
        return None if row is None else str(row["value"])

    def set_value(self, key: str, value: str) -> None:
        self._db.execute("INSERT OR REPLACE INTO kv(key, value) VALUES (?, ?)", (key, value))

    def log_event(self, kind: str, **detail: Any) -> None:
        if not (kind == "decision" and not detail.get("orders")):  # empty decisions every minute: db only
            level = logging.WARNING if detail.get("ok") is False else logging.INFO
            log.log(level, "%s: %s", kind, json.dumps(detail, default=str, sort_keys=True))
        self._db.execute(
            "INSERT INTO events(at, kind, detail) VALUES (?, ?, ?)",
            (self._ts(), kind, json.dumps(detail, default=str, sort_keys=True)),
        )

    def events(self, kind: str | None = None) -> list[tuple[datetime, str, dict[str, Any]]]:
        q = "SELECT at, kind, detail FROM events" + (" WHERE kind = ?" if kind else "") + " ORDER BY id"
        rows = self._db.execute(q, (kind,) if kind else ()).fetchall()
        return [(datetime.fromisoformat(r["at"]), r["kind"], json.loads(r["detail"])) for r in rows]

    # ---------------------------------------------------------------- reads
    def get(self, cid: str) -> StoredOrder | None:
        row = self._db.execute("SELECT * FROM orders WHERE client_order_id = ?", (cid,)).fetchone()
        return None if row is None else _row_to_order(row)

    def orders(self, *, open_only: bool = False, session: date | None = None) -> list[StoredOrder]:
        """In the order they were stored (rowid: orders are never deleted), whatever the clock said."""
        q, args = "SELECT * FROM orders WHERE 1=1", []
        if open_only:
            q += f" AND state NOT IN ({','.join('?' * 4)})"
            args += [S.FILLED.value, S.CANCELLED.value, S.REJECTED.value, S.EXPIRED.value]
        if session is not None:
            q += " AND session = ?"
            args.append(session.isoformat())
        rows = self._db.execute(q + " ORDER BY rowid", args).fetchall()
        return [_row_to_order(r) for r in rows]

    def transitions(self, cid: str) -> list[tuple[OrderState | None, OrderState]]:
        rows = self._db.execute(
            "SELECT from_state, to_state FROM transitions WHERE client_order_id = ? ORDER BY id", (cid,)
        ).fetchall()
        return [(OrderState(r[0]) if r[0] else None, OrderState(r[1])) for r in rows]

    def fills(self, since: datetime | None = None, *, adding: Correction | None = None) -> list[FillRecord]:
        """With the corrections: in today's shares and symbols (`FillRecord.as_traded`: in the day's).
        `adding`: as if this one were stored too."""
        entries = self.corrections() + ([] if adding is None else [adding])
        fills = corrected(read_fills(self._db), entries)
        return fills if since is None else [f for f in fills if f.at >= since]

    def corrections(self) -> list[Correction]:
        return read_corrections(self._db)

    def counted_since(self) -> dict[str, date]:
        """The New York day of the last split or new symbol entered, by today's symbol: the position's number
        of shares is right from then on."""
        out: dict[str, date] = {}
        for c in in_force(self.corrections()):
            if c.ratio != 1 or c.symbol_now != c.symbol:
                out.pop(c.symbol, None)
                out[c.symbol_now] = c.effective.astimezone(NY).date()
        return out

    def split_on(self, day: date) -> set[str]:
        """Today's symbols of the stocks with a split entered for `day`; a new symbol alone is none."""
        out: set[str] = set()
        for c in in_force(self.corrections()):
            if c.symbol in out:
                out = out - {c.symbol} | {c.symbol_now}
            if c.ratio != 1 and c.effective.astimezone(NY).date() == day:
                out.add(c.symbol_now)
        return out

    def add_correction(self, c: Correction, check: Callable[[], object]) -> int:
        """Store a correction; returns its id. `check` runs inside the transaction, so nothing that another
        process writes can come in between; it raises if the correction doesn't fit (any more)."""
        with self._tx() as db:
            check()
            row = db.execute(
                """INSERT INTO corrections(at, kind, symbol, effective, reason, to_symbol, ratio, quantity,
                   price, undoes) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    self._ts(), c.kind, c.symbol, c.effective.astimezone(UTC).isoformat(), c.reason,
                    c.to_symbol, c.ratio, c.quantity, c.price, c.undoes,
                ),
            )  # fmt: skip
            new = int(row.lastrowid or 0)
            entry = {k: v for k, v in vars(c).items() if k not in ("at", "id", "kind")}
            self.log_event("correction", id=new, what=c.kind, **entry)
        return new

    def expected_positions(self) -> dict[str, float]:
        """Signed positions implied by every fill this OMS has recorded, and by the corrections."""
        return positions_of(self.fills())

    # ---------------------------------------------------------------- state machine
    def _transition(
        self, db: sqlite3.Connection, order: StoredOrder, to: OrderState, detail: str = ""
    ) -> None:
        if to not in ALLOWED[order.state]:
            raise IllegalTransitionError(f"{order.client_order_id}: {order.state} -> {to} is not allowed")
        ts = self._ts()
        log.log(
            logging.WARNING if to is S.REJECTED else logging.INFO,
            "%s %s %s %g %s: %s -> %s%s",
            order.sleeve, order.client_order_id[:11], order.side.value, order.quantity, order.symbol,
            order.state.value, to.value, f" ({detail})" if detail else "",
        )  # fmt: skip
        db.execute(
            "UPDATE orders SET state = ?, updated_at = ?, detail = ? WHERE client_order_id = ?",
            (to.value, ts, detail, order.client_order_id),
        )
        db.execute(
            "INSERT INTO transitions(client_order_id, from_state, to_state, at, detail) "
            "VALUES (?, ?, ?, ?, ?)",
            (order.client_order_id, order.state.value, to.value, ts, detail),
        )

    def create(self, intent: OrderIntent) -> StoredOrder:
        """Store a new order (state `new`). The same decision again returns the stored order."""
        cid = client_order_id(
            self.sleeve, self.strategy_version, intent.decision_time, intent.symbol, intent.side
        )
        existing = self.get(cid)
        if existing is not None:
            return existing
        OrderRequest(  # validates before anything is stored
            cid,
            intent.symbol,
            intent.side,
            intent.quantity,
            intent.kind,
            intent.tif,
            intent.limit_price,
            intent.stop_price,
        )
        ts = self._ts()
        with self._tx() as db:
            db.execute(
                """INSERT INTO orders(client_order_id, sleeve, strategy_version, session, decision_time,
                   symbol, side, quantity, kind, tif, limit_price, stop_price, decision_price, reason,
                   state, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    cid,
                    self.sleeve,
                    self.strategy_version,
                    intent.session.isoformat(),
                    intent.decision_time.astimezone(UTC).isoformat(),
                    intent.symbol,
                    intent.side.value,
                    intent.quantity,
                    intent.kind.value,
                    intent.tif.value,
                    intent.limit_price,
                    intent.stop_price,
                    intent.decision_price,
                    intent.reason,
                    S.NEW.value,
                    ts,
                    ts,
                ),
            )
            db.execute(
                "INSERT INTO transitions(client_order_id, from_state, to_state, at) VALUES (?, NULL, ?, ?)",
                (cid, S.NEW.value, ts),
            )
        order = self.get(cid)
        assert order is not None
        return order

    def reprice(self, cid: str, limit_price: float, price: float) -> StoredOrder:
        """A new limit for an order that has not been sent, and the last price it comes from (from now on its
        `decision_price`, which collar and slippage refer to). An order already sent stays as it is."""
        with self._tx() as db:  # read inside the transaction: another process may be sending
            order = self._require(cid)
            if order.state is not S.NEW:
                return order
            replace(order.request(), limit_price=limit_price)  # validates
            db.execute(
                "UPDATE orders SET limit_price = ?, decision_price = ?, updated_at = ? "
                "WHERE client_order_id = ?",
                (limit_price, price, self._ts(), cid),
            )
        self.log_event(
            "repriced", client_order_id=cid, symbol=order.symbol, limit=limit_price, price=price,
            old_limit=order.limit_price, old_price=order.decision_price,
        )  # fmt: skip
        return self._require(cid)

    def send(self, cid: str) -> StoredOrder:
        """Send a `new` (or unresolved `submitted`) order. Never double-submits."""
        order = self._require(cid)
        if order.state is S.NEW:
            with self._tx() as db:
                self._transition(db, order, S.SUBMITTED)
        elif order.state is not S.SUBMITTED:
            return order
        else:  # submitted earlier with an unknown outcome: look before resending
            found = self.broker.get_order(cid)
            if found is not None:
                return self.apply(found)
        return self._submit_once(cid)

    def _submit_once(self, cid: str) -> StoredOrder:
        order = self._require(cid)
        self.unreachable = False
        try:
            view = self.broker.submit(order.request())
        except (BrokerTimeoutError, DuplicateOrderError) as exc:
            found = self.broker.get_order(cid)
            if found is not None:
                return self.apply(found)
            self.log_event("submit_unresolved", client_order_id=cid, error=str(exc))
        except BrokerUnavailableError as exc:
            self.unreachable = True
            self.log_event("submit_deferred", client_order_id=cid, error=str(exc))
        except BrokerRejectedError as exc:
            with self._tx() as db:
                self._transition(db, order, S.REJECTED, str(exc)[:300])
        else:
            return self.apply(view)
        return self._require(cid)  # unresolved orders stay submitted; `sync` resolves them

    def submit(self, intent: OrderIntent) -> StoredOrder:
        return self.send(self.create(intent).client_order_id)

    def apply(self, view: BrokerOrder) -> StoredOrder:
        """Update an order from the broker's view: state, broker id, and new fills. Never raises because of
        what the broker says about the order."""
        order = self._require(view.client_order_id)
        trouble = view.trouble
        new_filled = view.filled_quantity - order.filled_quantity
        with self._tx() as db:
            if new_filled > EPS:
                prev_notional = order.filled_quantity * (order.filled_avg_price or 0.0)
                notional = view.filled_quantity * (view.filled_avg_price or 0.0)
                price = (notional - prev_notional) / new_filled
                slip = ""
                if reference := order.stop_price or order.decision_price:
                    sign = 1 if order.side is Side.BUY else -1
                    slip = f", slippage {sign * (price / reference - 1) * 1e4:+.1f} bps"
                log.info(
                    "%s fill: %s %g %s @ %.4f (decision %s%s)",
                    order.sleeve, order.side.value, new_filled, order.symbol, price,
                    order.decision_price, slip,
                )  # fmt: skip
                db.execute(
                    """INSERT INTO fills(client_order_id, symbol, side, quantity, price, decision_price, at)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (
                        order.client_order_id,
                        order.symbol,
                        order.side.value,
                        new_filled,
                        price,
                        order.decision_price,
                        self._fill_time(db, view),
                    ),
                )
                db.execute(
                    "UPDATE orders SET filled_quantity = ?, filled_avg_price = ? WHERE client_order_id = ?",
                    (view.filled_quantity, view.filled_avg_price, order.client_order_id),
                )
            db.execute(
                "UPDATE orders SET broker_id = ? WHERE client_order_id = ?",
                (view.broker_id, order.client_order_id),
            )
            target = view.state
            if target is S.PARTIALLY_FILLED and order.state is S.PARTIALLY_FILLED and new_filled <= EPS:
                pass  # no change
            elif target is S.ACCEPTED and order.state is S.PARTIALLY_FILLED:
                pass  # broker reports a transitional status; keep the more advanced state
            elif target is not order.state and target not in ALLOWED[order.state]:
                trouble = f"Alpaca calls it {target.value}, in our book it is {order.state.value}"
            elif target is not order.state:
                self._transition(db, order, target, view.detail)
                if target is S.REJECTED and order.state is not S.SUBMITTED:  # else the sender tells it
                    trouble = "Alpaca rejected it after accepting it, so nothing more of it trades"
        after = self._require(view.client_order_id)
        if trouble:
            self._tell_trouble(after, trouble)
        if new_filled > EPS and self._is_refused(after):
            self.on_refused_filled(after)
        return after

    def _tell_trouble(self, order: StoredOrder, why: str) -> None:
        key = TROUBLE_KEY + order.client_order_id
        if self.get_value(key) == why:
            return
        self.log_event("order_trouble", client_order_id=order.client_order_id, symbol=order.symbol, why=why)
        self.on_trouble(order, why)
        self.set_value(key, why)

    def _fill_time(self, db: sqlite3.Connection, view: BrokerOrder) -> str:
        """When the newly seen shares traded. A time before the order existed or in the future can't be
        right (`updated_at` is no stand-in: a cancel moves it too), so then it is the time we noticed."""
        now = self.now()
        cid = (view.client_order_id,)
        row = db.execute("SELECT created_at FROM orders WHERE client_order_id = ?", cid).fetchone()
        at = view.filled_at
        if at is None or not datetime.fromisoformat(row["created_at"]) <= at <= now:
            at = now
        return at.astimezone(UTC).isoformat()

    def cancel(self, cid: str) -> StoredOrder:
        order = self._require(cid)
        if order.state is S.NEW:
            with self._tx() as db:
                self._transition(db, order, S.CANCELLED, "cancelled before sending")
        elif order.state.is_open:
            self.broker.cancel(cid)
            found = self.broker.get_order(cid)
            if found is not None:
                return self.apply(found)
        return self._require(cid)

    def cancel_all(self, keep: Callable[[StoredOrder], bool] = lambda order: False) -> int:
        """Cancel the open orders that `keep` doesn't want. One that fails doesn't stop the others; its error
        is raised in the end."""
        n = 0
        failed: BrokerError | None = None
        for o in self.orders(open_only=True):
            if keep(self._require(o.client_order_id)):  # as it is now: another process may be sending
                continue
            try:
                self.cancel(o.client_order_id)
                n += 1
            except BrokerError as exc:
                failed = failed or exc
        if failed is not None:
            raise failed
        return n

    def sync(self, *, resend: bool = True) -> list[StoredOrder]:
        """Refresh open orders from the broker and resolve unresolved submissions; returns changed orders.
        Without `resend` no order is sent: one that would go out again stays as it is."""
        changed = []
        self.held_back = {}
        for order in self.orders(open_only=True):
            if order.state is S.NEW:
                continue
            found = self.broker.get_order(order.client_order_id)
            if found is not None:
                after = self._stop_refused(self.apply(found))
            elif order.state is S.SUBMITTED:
                after = self.resolve(order, resend=resend)
            else:
                self.log_event("order_missing_at_broker", client_order_id=order.client_order_id)
                continue
            if after != order:
                changed.append(after)
            if order.state is S.SUBMITTED and after.state is S.REJECTED:
                self._tell_trouble(after, "Alpaca rejected it, after a try without an answer")
        return changed

    def _is_refused(self, order: StoredOrder) -> bool:
        return self.get_value(REFUSED_KEY + order.client_order_id) is not None

    def allow_again(self, order: StoredOrder) -> None:
        """Take back a refusal: the order may be sent again, under its own id."""
        self._db.execute("DELETE FROM kv WHERE key = ?", (REFUSED_KEY + order.client_order_id,))

    def cancel_refused(self) -> None:
        """Look for the orders that a check refused after a try without an answer; cancel one that did reach
        the broker."""
        for order in self.orders(open_only=True):
            if self._is_refused(order):
                found = self.broker.get_order(order.client_order_id)
                if found is not None:
                    self._stop_refused(self.apply(found))

    def _stop_refused(self, order: StoredOrder) -> StoredOrder:
        """Cancel an order at the broker if a check has refused it. A failed cancel is repeated when it is
        next looked at, and must not keep the caller from the other orders."""
        if not (order.state.is_open and self._is_refused(order)):
            return order
        self.log_event("refused_arrived", client_order_id=order.client_order_id, symbol=order.symbol)
        try:
            return self.cancel(order.client_order_id)
        except BrokerError as exc:
            log.warning("%s: refused order %s not cancelled: %s", self.sleeve, order.client_order_id, exc)
            if self.get_value(CANCEL_TOLD_KEY + order.client_order_id) is None:
                self.on_cancel_failed(exc)
                self.set_value(CANCEL_TOLD_KEY + order.client_order_id, "yes")
            return self._require(order.client_order_id)

    def first_sent(self, cid: str) -> datetime:
        """When the order became `submitted`; `session` is the decision's day, often the one before."""
        row = self._db.execute(
            "SELECT at FROM transitions WHERE client_order_id = ? AND to_state = ? ORDER BY id LIMIT 1",
            (cid, S.SUBMITTED.value),
        ).fetchone()
        return datetime.fromisoformat(row["at"])

    def resolve(self, order: StoredOrder, *, resend: bool = True) -> StoredOrder:
        """A `submitted` order that the broker doesn't know: send it again, hold it back or close it."""
        cid, now = order.client_order_id, self.now()
        sent = self.first_sent(cid)
        if sent.astimezone(NY).date() == now.astimezone(NY).date():
            why = HELD_REFUSED if self._is_refused(order) else self.hold(order)
            if why is not None:
                return self._hold_back(order, why)
            return self.send(cid) if resend else order  # `send` looks once more
        if order.tif is LiveTif.GTC or now - sent < ARRIVES_WITHIN:
            return self._hold_back(order, "first sent on an earlier day, not sent again")
        found = self.broker.get_order(cid)  # once more: this answer closes the order
        if found is not None:
            return self._stop_refused(self.apply(found))
        with self._tx() as db:
            self._transition(db, order, S.CANCELLED, "never reached the broker: not known there a day later")
        self.log_event("never_arrived", client_order_id=cid, symbol=order.symbol)
        closed = self._require(cid)
        self.on_never_arrived(closed)
        return closed

    def stuck(self, cid: str) -> bool:
        """Is an open order that the broker's list of open orders lacks only stopped, suspended or in a state
        we don't know? Then it is no mismatch, and a person is told. Once its day is over an order with an
        end (for the day, for the opening) can't trade any more, so it is closed in our book, or it would
        stand in the way of every later one. Shares it traded unseen show in the positions. Until then a
        protective stop stays a mismatch: a position that counts on it may have no protection."""
        order, view = self._require(cid), self.broker.get_order(cid)
        if view is None or view.state.is_terminal or not (view.trouble or view.detail == "stopped"):
            return False
        order = self.apply(view)
        unlisted = f"Alpaca calls it {view.detail or 'in trouble'} and doesn't list it as open"
        if order.tif is not LiveTif.GTC and self.day_over(self.first_sent(cid)):
            with self._tx() as db:
                self._transition(db, order, S.EXPIRED, f"{view.detail or view.trouble}, its day is over")
            self._tell_trouble(self._require(cid), f"{unlisted}. Its day is over, so our book closes it")
            return True
        if order.kind is LiveOrderKind.STOP or order.tif is LiveTif.GTC:
            return False
        if not view.trouble:  # else `apply` has told it
            self._tell_trouble(order, unlisted)
        return True

    def _hold_back(self, order: StoredOrder, why: str) -> StoredOrder:
        self.held_back[order.client_order_id] = why
        if order.client_order_id not in self._held_noted:
            self._held_noted.add(order.client_order_id)
            self.log_event("resend_held", client_order_id=order.client_order_id, why=why)
        return order

    def _require(self, cid: str) -> StoredOrder:
        order = self.get(cid)
        if order is None:
            raise KeyError(f"unknown order {cid}")
        return order
