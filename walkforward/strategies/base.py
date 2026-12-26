"""Strategy interface shared by backtest, shadow and paper trading (SPEC §4).

A strategy sees the market only through a `DataView` (history up to the current
bar) and the account through a `Context`. On each bar it returns either explicit
orders or target weights (fraction of equity per symbol; symbols left out are
closed). It never fills anything itself: the engine (or, later, the OMS) does,
at the next bar or later.
"""

from __future__ import annotations

import math
from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import TYPE_CHECKING, Any, ClassVar, Generic, Literal, TypeVar, cast

import pandas as pd
from pydantic import BaseModel, ConfigDict

from walkforward.data.bars import NY
from walkforward.engine.orders import ExitReason, Order, OrderType, Side

if TYPE_CHECKING:
    from walkforward.data.calendar import MarketCalendar
    from walkforward.engine.dataview import DataView

Horizon = Literal["intraday", "overnight", "swing"]
Decision = list[Order] | dict[str, float] | None

# Optional column the research runner adds to bars: adjusted close / raw close (§3.4). Strategies
# use it only for scale-invariant signals (returns, ratios, RSI, moving-average crossovers): for
# those, factors computed as of the run's end give exactly the point-in-time values, because a
# later split or dividend rescales a whole lookback window by one constant. Price levels used
# for sizing, orders and filters (e.g. "price >= $10") stay raw.
ADJ_FACTOR = "adj_factor"

# Optional column of intraday-entry runs (`research/intraday_entry.py`): which point of the session a
# daily bar stands for. Auction bars sit at the open (prices = the official open), close bars at the close
# (prices = the close); minute bars have NaN.
SESSION_POINT = "session_point"
AUCTION = 0.0
CLOSE = 1.0


class StrategyParams(BaseModel):
    """Base for strategy parameter models: immutable, unknown keys rejected."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class NoParams(StrategyParams):
    """For strategies without parameters."""


@dataclass
class StrategyEnv:
    """What a strategy may know when it is built, besides its parameters (set by the runner)."""

    symbols: tuple[str, ...] = ()
    calendar: MarketCalendar | None = None
    max_position_fraction: float = 0.10
    shorting_enabled: bool = False
    universe: pd.DataFrame | None = None  # point-in-time monthly membership (§3.6)
    action_dates: Mapping[str, set[date]] = field(default_factory=dict)
    exclusion_days: int = 2
    bar: pd.Timedelta | None = None  # the run's bar size; None: inferred from the bars (`bar_length`)
    # the run's first trading session (before it: warm-up, decisions dropped); None: not known
    first_session: date | None = None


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
    cancel_requests: list[int] = field(default_factory=list)

    def position(self, symbol: str) -> float:
        return self.positions.get(symbol, 0.0)

    def minutes_to_close(self) -> float:
        """Minutes from the current bar's timestamp to this session's regular close."""
        _, close = self.calendar.open_close(self.session)
        return (close - self.timestamp).total_seconds() / 60

    def log(self, message: str) -> None:
        self.messages.append(f"{self.timestamp.isoformat()} {message}")

    def orders_for(self, symbol: str) -> list[Order]:
        """This strategy's open orders for `symbol` (engine-forced exits excluded)."""
        return [o for o in self.open_orders if o.symbol == symbol and o.reason is ExitReason.STRATEGY]

    def cancel(self, order_id: int) -> None:
        """Ask the engine to cancel one of the strategy's open orders after this bar.

        Engine-forced exits can't be cancelled; requests for them are ignored.
        """
        self.cancel_requests.append(order_id)

    def cancel_all(self, symbol: str | None = None) -> None:
        """Cancel all of the strategy's open orders (for one symbol, or all)."""
        for o in self.open_orders:
            if o.reason is ExitReason.STRATEGY and (symbol is None or o.symbol == symbol):
                self.cancel(o.id)


class Strategy(ABC):
    """Base class. Subclasses set `name`, `horizon` and implement `on_bar`."""

    name: str = "strategy"
    horizon: Horizon = "swing"
    # Benchmarks (buy & hold SPY) are exempt from the holding-period and per-position limits.
    benchmark: bool = False
    # Needs the point-in-time stock universe (`StrategyEnv.universe`), as every strategy that picks stocks
    # from `universe` or a band: the bars also hold stocks that join later, and orders in those are refused.
    needs_universe: ClassVar[bool] = False
    # Attributes that `__init__` builds from the settings or from files. The live driver doesn't restore
    # them from a sleeve's saved state, so that an edited config counts (`live/driver.py`, `restore`).
    rebuilt: ClassVar[frozenset[str]] = frozenset()
    # Why the strategy opens nothing although it runs; the live runner sends it as an alert once a session.
    problem: str = ""

    def required_symbols(self) -> list[str]:
        """Symbols the strategy trades or reads beyond the run's symbol list (e.g. hedges)."""
        return []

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


P = TypeVar("P", bound=StrategyParams)


class ParamStrategy(Strategy, Generic[P]):
    """A strategy built from a validated parameter model (`params_model`) and a `StrategyEnv`."""

    params_model: ClassVar[type[StrategyParams]] = NoParams

    def __init__(self, params: P, env: StrategyEnv | None = None) -> None:
        self.p = params
        self.env = env or StrategyEnv()

    @classmethod
    def from_params(cls, params: Mapping[str, Any], env: StrategyEnv | None = None) -> ParamStrategy[P]:
        return cls(cast(P, cls.params_model.model_validate(dict(params))), env)


# ---------------------------------------------------------------- helpers
def bar_length(bars: pd.DataFrame, known: pd.Timedelta | None = None) -> pd.Timedelta:
    """The bar size: `known` (the run's timeframe) if given, else the most common gap between
    consecutive timestamps (1 day if there's only one). Pass `known` whenever the strategy has it: a
    live window can hold a single bar (an intraday strategy's first bar of the day)."""
    if known is not None:
        return known
    ts = pd.DatetimeIndex(bars.index.get_level_values("timestamp").unique()).sort_values()
    gaps = pd.Series(ts[1:] - ts[:-1])
    if gaps.empty:
        return pd.Timedelta(days=1)
    return pd.Timedelta(gaps.mode().iloc[0])


def adjusted_close(bars: pd.DataFrame) -> pd.Series:
    """Close times the runner's adjustment factor (raw close if there is none). See `ADJ_FACTOR`."""
    if ADJ_FACTOR in bars.columns:
        return bars["close"] * bars[ADJ_FACTOR]
    return bars["close"].copy()


def session_of(bars: pd.DataFrame) -> pd.Series:
    """Each bar's New York session date, as a Series aligned with `bars`."""
    ts = pd.DatetimeIndex(bars.index.get_level_values("timestamp")).tz_convert(NY)
    return pd.Series(ts.date, index=bars.index)


def entry_order(
    ctx: Context,
    symbol: str,
    weight: float,
    price: float,
    side: Side = Side.BUY,
    *,
    fractional: bool = False,
) -> Order | None:
    """A market order for `weight` of equity in whole shares at about `price` (None if under 1 share).
    `fractional` keeps the fraction: a small account can't round a $500 position to whole shares."""
    if not price > 0 or not weight > 0:
        return None
    if fractional:
        return Order(symbol, side, weight * ctx.equity / price)
    qty = math.floor(weight * ctx.equity / price)
    return Order(symbol, side, float(qty)) if qty >= 1 else None


def exit_order(ctx: Context, symbol: str) -> Order | None:
    """A market order that closes the whole position (None if flat)."""
    qty = ctx.position(symbol)
    if qty == 0:
        return None
    return Order(symbol, Side.SELL if qty > 0 else Side.BUY, abs(qty))


def flatten_orders(ctx: Context) -> list[Order]:
    """Close every position with market orders, cancelling the strategy's other orders first.

    Skips symbols that already have a pending market order (the exit sent on an earlier bar).
    """
    orders: list[Order] = []
    for symbol in sorted(ctx.positions):
        pending = ctx.orders_for(symbol)
        if any(o.type is OrderType.MARKET for o in pending):
            continue
        for o in pending:
            ctx.cancel(o.id)
        order = exit_order(ctx, symbol)
        if order is not None:
            orders.append(order)
    return orders


class HoldingTracker:
    """Remembers the session each position was first seen, to count sessions held."""

    def __init__(self) -> None:
        self.opened: dict[str, date] = {}

    def update(self, ctx: Context) -> None:
        for s in [s for s in self.opened if ctx.position(s) == 0]:
            del self.opened[s]
        for s, q in ctx.positions.items():
            if q != 0 and s not in self.opened:
                self.opened[s] = ctx.session

    def sessions_held(self, ctx: Context, symbol: str) -> int:
        """Sessions since the position was first seen (0 on that session)."""
        opened = self.opened.get(symbol)
        if opened is None:
            return 0
        return len(ctx.calendar.sessions(opened, ctx.session)) - 1
