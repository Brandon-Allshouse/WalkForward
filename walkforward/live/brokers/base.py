"""Broker interface for paper and live trading (SPEC §12.2).

Every adapter (`SimLiveBroker`, `AlpacaPaperBroker`, later `AlpacaLiveBroker`) speaks in these
types, so the order manager, risk checks, reconciliation and runner never depend on one broker.

Orders are identified by our deterministic `client_order_id`; the broker's own id is kept for
reference. Errors are split by what they tell the caller about the order:
- `BrokerRejectedError`: the broker definitely did not accept it (bad request, insufficient funds).
- `BrokerUnavailableError`: the request definitely did not reach the broker (rate limited, refused
  connection before sending): safe to retry later.
- `BrokerTimeoutError`: unknown whether the broker accepted it (timeout, connection dropped, server
  error). The order manager must look the order up by `client_order_id` before doing anything else.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from walkforward.engine.orders import Side


class OrderState(StrEnum):
    """Order lifecycle in the order manager (§12.2)."""

    NEW = "new"  # recorded by us, not yet sent
    SUBMITTED = "submitted"  # sent, no answer from the broker yet
    ACCEPTED = "accepted"  # acknowledged by the broker, nothing filled
    PARTIALLY_FILLED = "partially_filled"
    FILLED = "filled"
    CANCELLED = "cancelled"
    REJECTED = "rejected"
    EXPIRED = "expired"

    @property
    def is_terminal(self) -> bool:
        return self in TERMINAL_STATES

    @property
    def is_open(self) -> bool:
        return not self.is_terminal


TERMINAL_STATES = frozenset(
    {OrderState.FILLED, OrderState.CANCELLED, OrderState.REJECTED, OrderState.EXPIRED}
)


class LiveTif(StrEnum):
    DAY = "day"
    OPG = "opg"  # opening auction only (market-on-open / limit-on-open)
    GTC = "gtc"


class LiveOrderKind(StrEnum):
    MARKET = "market"
    LIMIT = "limit"
    STOP = "stop"  # becomes a market order once the stop price trades (protective exits)


class BrokerError(RuntimeError):
    """Base class for broker failures."""


class BrokerRejectedError(BrokerError):
    """The broker refused the request; the order does not exist there."""


class BrokerUnavailableError(BrokerError):
    """The request did not reach the broker; nothing changed there. Retry later."""


class BrokerTimeoutError(BrokerError):
    """Unknown outcome: the request may or may not have taken effect."""


class DuplicateOrderError(BrokerRejectedError):
    """An order with this `client_order_id` already exists at the broker."""


@dataclass(frozen=True)
class OrderRequest:
    client_order_id: str
    symbol: str
    side: Side
    quantity: float
    kind: LiveOrderKind
    tif: LiveTif
    limit_price: float | None = None
    stop_price: float | None = None

    def __post_init__(self) -> None:
        if not self.quantity > 0:
            raise ValueError(f"order quantity must be positive, got {self.quantity}")
        if self.kind is LiveOrderKind.LIMIT and (self.limit_price is None or not self.limit_price > 0):
            raise ValueError("limit orders need a positive limit_price")
        if self.kind is LiveOrderKind.STOP and (self.stop_price is None or not self.stop_price > 0):
            raise ValueError("stop orders need a positive stop_price")
        if not 0 < len(self.client_order_id) <= 48:  # Alpaca's limit
            raise ValueError("client_order_id must be 1-48 characters")


@dataclass(frozen=True)
class BrokerOrder:
    """The broker's view of one order."""

    client_order_id: str
    broker_id: str
    symbol: str
    side: Side
    quantity: float
    state: OrderState
    filled_quantity: float = 0.0
    filled_avg_price: float | None = None
    limit_price: float | None = None
    submitted_at: datetime | None = None
    updated_at: datetime | None = None
    detail: str = ""
    filled_at: datetime | None = None  # the latest execution, by the broker's clock (None: not reported)
    trouble: str = ""  # why a person must look at it: suspended, or a status we don't know


@dataclass(frozen=True)
class BrokerPosition:
    symbol: str
    quantity: float  # signed
    avg_entry_price: float
    market_value: float
    last_close: float | None = None  # the broker's price at the previous close


@dataclass(frozen=True)
class Account:
    equity: float
    cash: float
    buying_power: float
    last_equity: float  # equity at the previous session's close
    trading_blocked: bool = False


@dataclass(frozen=True)
class BrokerClock:
    timestamp: datetime
    is_open: bool


@dataclass(frozen=True)
class Asset:
    symbol: str
    tradable: bool
    active: bool
    fractionable: bool = False


class Broker(Protocol):
    """What the order manager needs from a broker adapter."""

    name: str

    def submit(self, request: OrderRequest) -> BrokerOrder: ...

    def get_order(self, client_order_id: str) -> BrokerOrder | None: ...

    def open_orders(self) -> list[BrokerOrder]: ...

    def cancel(self, client_order_id: str) -> None: ...

    def positions(self) -> dict[str, BrokerPosition]: ...

    def account(self) -> Account: ...

    def clock(self) -> BrokerClock: ...

    def asset(self, symbol: str) -> Asset: ...
