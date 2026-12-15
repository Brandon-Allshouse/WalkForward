"""Strategy interface shared by backtest, shadow and paper trading (SPEC §4).

A strategy sees the market only through a `DataView` (history up to the current
bar) and the account through a `Context`. On each bar it returns either explicit
orders or target weights (fraction of equity per symbol; symbols left out are
closed). It never fills anything itself: the engine (or, later, the OMS) does,
at the next bar or later.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import TYPE_CHECKING, Any, Literal

import pandas as pd

from walkforward.engine.orders import Order

if TYPE_CHECKING:
    from walkforward.data.calendar import MarketCalendar
    from walkforward.engine.dataview import DataView

Horizon = Literal["intraday", "overnight", "swing"]
Decision = list[Order] | dict[str, float] | None


@dataclass
class Context:
    """The account as the strategy may see it, refreshed by the engine before each `on_bar`."""

    calendar: MarketCalendar
    params: Mapping[str, Any] = field(default_factory=dict)
    timestamp: pd.Timestamp = field(default_factory=lambda: pd.Timestamp(0, tz="UTC"))
    session: date = date(1970, 1, 1)
    cash: float = 0.0
    equity: float = 0.0
    positions: dict[str, float] = field(default_factory=dict)
    open_orders: list[Order] = field(default_factory=list)
    messages: list[str] = field(default_factory=list)

    def position(self, symbol: str) -> float:
        return self.positions.get(symbol, 0.0)

    def minutes_to_close(self) -> float:
        """Minutes from the current bar's timestamp to this session's regular close."""
        _, close = self.calendar.open_close(self.session)
        return (close - self.timestamp).total_seconds() / 60

    def log(self, message: str) -> None:
        self.messages.append(f"{self.timestamp.isoformat()} {message}")


class Strategy(ABC):
    """Base class. Subclasses set `name`, `horizon` and implement `on_bar`."""

    name: str = "strategy"
    horizon: Horizon = "swing"
    # Benchmarks (buy & hold SPY) are exempt from the holding-period and per-position limits.
    benchmark: bool = False

    def prepare(self, bars: pd.DataFrame) -> pd.DataFrame | None:
        """Optional vectorized feature columns, indexed like `bars`. Must be causal (no future data)."""
        return None

    def on_start(self, ctx: Context) -> None:  # noqa: B027 - optional hook
        """Called once before the first bar."""

    @abstractmethod
    def on_bar(self, ctx: Context, data: DataView) -> Decision:
        """Called after each bar closes. Return orders, target weights, or None for no change."""

    def on_end(self, ctx: Context) -> None:  # noqa: B027 - optional hook
        """Called once after the last bar."""
