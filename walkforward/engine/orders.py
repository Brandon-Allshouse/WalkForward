"""Orders and fills shared by strategies, the simulated broker and (later) the live OMS (SPEC §4, §12.2).

Quantities are positive; `Side` gives the direction. A fill's `signed_quantity`
is + for buys and - for sells.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

import pandas as pd


class Side(StrEnum):
    BUY = "buy"
    SELL = "sell"

    @property
    def sign(self) -> int:
        return 1 if self is Side.BUY else -1


class OrderType(StrEnum):
    MARKET = "market"
    LIMIT = "limit"  # fills only if the bar trades through the limit
    STOP = "stop"  # becomes a market order once the bar reaches the stop


class TimeInForce(StrEnum):
    DAY = "day"  # expires at the end of the session it was submitted in
    GTC = "gtc"


class OrderStatus(StrEnum):
    NEW = "new"
    PARTIALLY_FILLED = "partially_filled"
    FILLED = "filled"
    CANCELLED = "cancelled"
    EXPIRED = "expired"
    REJECTED = "rejected"

    @property
    def is_open(self) -> bool:
        return self in (OrderStatus.NEW, OrderStatus.PARTIALLY_FILLED)


class ExitReason(StrEnum):
    """Why an order exists: the strategy's own decision, or an engine-forced exit."""

    STRATEGY = "strategy"
    FORCED_INTRADAY_CLOSE = "forced_intraday_close"  # flatten before the session close
    FORCED_HOLDING_LIMIT = "forced_holding_limit"  # position reached the max holding period
    DELISTED = "delisted"  # the ticker stopped trading: settled at its last close less the ending's loss
    CASH_IN_LIEU = "cash_in_lieu"  # the fraction of a share a split left, paid out (`strict_holds` only)


@dataclass
class Order:
    """A request to trade. `id`, `submitted_at`, `status` and `filled` are managed by the broker."""

    symbol: str
    side: Side
    quantity: float
    type: OrderType = OrderType.MARKET
    limit_price: float | None = None
    stop_price: float | None = None
    tif: TimeInForce = TimeInForce.DAY
    reason: ExitReason = ExitReason.STRATEGY
    id: int = -1
    submitted_at: pd.Timestamp | None = None
    status: OrderStatus = OrderStatus.NEW
    filled: float = 0.0
    note: str = ""

    def __post_init__(self) -> None:
        if not self.quantity > 0:
            raise ValueError(f"order quantity must be positive, got {self.quantity}")
        if self.type is OrderType.LIMIT and (self.limit_price is None or not self.limit_price > 0):
            raise ValueError("limit orders need a positive limit_price")
        if self.type is OrderType.STOP and (self.stop_price is None or not self.stop_price > 0):
            raise ValueError("stop orders need a positive stop_price")

    @property
    def remaining(self) -> float:
        return self.quantity - self.filled


@dataclass(frozen=True)
class Fill:
    """An execution. `price` includes slippage; `reference_price` is the bar price before costs."""

    order_id: int
    symbol: str
    timestamp: pd.Timestamp
    side: Side
    quantity: float
    price: float
    reference_price: float
    commission: float
    reason: ExitReason = ExitReason.STRATEGY

    @property
    def signed_quantity(self) -> float:
        return self.side.sign * self.quantity

    @property
    def slippage_cost(self) -> float:
        """Dollars paid versus the reference price (never negative)."""
        return abs(self.price - self.reference_price) * self.quantity

    @property
    def total_cost(self) -> float:
        return self.slippage_cost + self.commission


@dataclass
class Rejection:
    """An order (or target) the engine refused or reduced, with why."""

    timestamp: pd.Timestamp
    symbol: str
    detail: str
    requested: float = 0.0
    allowed: float = 0.0
    extra: dict[str, float] = field(default_factory=dict)
