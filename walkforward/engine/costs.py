"""Trading cost model (SPEC §3.3, §4).

Default model, per side: a half-spread in bps (per symbol once calibrated from our own fills,
milestone 6, else the configured default), plus a penalty for size above a fraction of the bar's
volume, times a stress multiplier. Commission per share (0 by default) and a borrow fee on short
positions accrued per session.

`TieredCostModel` (opt-in, `costs.tiers_file`) replaces the flat half-spread by one that depends on the
stock's recent dollar volume and price, dearer at the opening price, and adds a square-root impact term.
Its table can also give the half-spread by time of day (`tiered.time_of_day`, opt-in).
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Protocol

import numpy as np
import pandas as pd

from walkforward.config import CostConfig, TimeOfDayCosts
from walkforward.data.bars import NY, session_dates
from walkforward.data.calendar import MarketCalendar
from walkforward.engine.orders import Side

BPS = 1e-4
SESSIONS_PER_YEAR = 252
MINUTE = pd.Timedelta(minutes=1)


class CostModel(Protocol):
    """What the simulated broker needs from a cost model."""

    def slippage_bps(
        self,
        symbol: str,
        quantity: float,
        price: float,
        bar_volume: float,
        timestamp: pd.Timestamp | None = None,
        at_bar_open: bool = False,
    ) -> float:
        """Per-side cost in basis points for this fill (>= 0).

        `timestamp`: the start of the bar it fills on; `at_bar_open`: it fills at that bar's open.
        """
        ...

    def commission(self, quantity: float) -> float:
        """Commission in dollars for this fill (>= 0)."""
        ...

    def borrow_fee(self, short_market_value: float) -> float:
        """Dollars to charge for holding a short of this (absolute) value for one session (>= 0)."""
        ...


class DefaultCostModel:
    """Spread plus participation penalty, from `CostConfig`."""

    def __init__(self, config: CostConfig | None = None) -> None:
        self.config = config or CostConfig()
        self._check_config()

    def _check_config(self) -> None:
        if self.config.tiers_file is not None or self.config.tiered is not None:
            raise ValueError("costs with tiers need TieredCostModel: the flat model would ignore the table")

    def slippage_bps(
        self,
        symbol: str,
        quantity: float,
        price: float,
        bar_volume: float,
        timestamp: pd.Timestamp | None = None,
        at_bar_open: bool = False,
    ) -> float:
        c = self.config
        penalty = self._participation_bps(quantity, bar_volume)
        return (c.half_spread_for(symbol) + penalty) * c.multiplier

    def _participation_bps(self, quantity: float, bar_volume: float) -> float:
        participation = quantity / bar_volume if bar_volume > 0 else 1.0
        excess_pct = max(0.0, participation - self.config.participation_threshold) * 100
        return self.config.participation_penalty_bps * excess_pct

    def commission(self, quantity: float) -> float:
        return abs(quantity) * self.config.commission_per_share * self.config.multiplier

    def borrow_fee(self, short_market_value: float) -> float:
        return (
            abs(short_market_value)
            * self.config.borrow_fee_annual
            / SESSIONS_PER_YEAR
            * self.config.multiplier
        )


@dataclass(frozen=True)
class DollarVolume:
    """Mean daily dollar volume by symbol, as known before each session.

    `days[symbol]` are session ordinals, ascending; `means[symbol][i]` averages the sessions up to and
    including `days[symbol][i]`, so it may price fills only on later sessions (`before`).
    """

    days: Mapping[str, np.ndarray]
    means: Mapping[str, np.ndarray]

    def before(self, symbol: str, session: date) -> float:
        """The mean known before `session` opens; 0 (the dearest tier) with no earlier session."""
        days = self.days.get(symbol)
        if days is None:
            return 0.0
        i = int(np.searchsorted(days, session.toordinal(), side="left")) - 1
        return float(self.means[symbol][i]) if i >= 0 else 0.0


def trailing_dollar_volume(
    daily: pd.DataFrame, sessions: Sequence[date], lookback: int
) -> tuple[np.ndarray, np.ndarray]:
    """One symbol's `DollarVolume` arrays from its raw daily bars: close x volume averaged over the last
    `lookback` of `sessions`. Sessions without a bar after its first count as zero (halts, delisting);
    a newly listed stock averages the sessions it has."""
    value = pd.Series(
        (daily["close"] * daily["volume"]).to_numpy(dtype=float),
        index=session_dates(pd.DatetimeIndex(daily.index.get_level_values("timestamp"))),
    )
    if value.empty:
        return np.zeros(0, dtype=np.int64), np.zeros(0)
    days = [d for d in sessions if d >= value.index[0]]
    mean = value.reindex(days).fillna(0.0).rolling(lookback, min_periods=1).mean()
    return np.array([d.toordinal() for d in days], dtype=np.int64), mean.to_numpy(dtype=float)


class TieredCostModel(DefaultCostModel):
    """Half-spread by dollar volume and price, plus square-root impact (`config.tiered`, SPEC §3.3).

    Per side: half-spread + impact x sqrt(order as % of the mean daily dollar volume) + the bar
    participation penalty, all times the stress multiplier. At the session's opening price (daily bars'
    opens, the auction, the first minute bar) the first two are scaled up. A symbol in
    `half_spread_by_symbol` keeps its own half-spread.

    With `tiered.time_of_day`, the half-spread also depends on when in the session the fill happens (the
    bar's start) and the opening spread multiplier is not used: the first bucket is measured at the open.
    """

    def __init__(self, config: CostConfig, dollar_volume: DollarVolume, calendar: MarketCalendar) -> None:
        super().__init__(config)
        self.dollar_volume = dollar_volume
        self.calendar = calendar

    def _check_config(self) -> None:
        if self.config.tiered is None:
            raise ValueError("TieredCostModel needs costs.tiered (load the run config's tiers_file)")

    def slippage_bps(
        self,
        symbol: str,
        quantity: float,
        price: float,
        bar_volume: float,
        timestamp: pd.Timestamp | None = None,
        at_bar_open: bool = False,
    ) -> float:
        c, table = self.config, self.config.tiered
        if table is None or timestamp is None:
            raise ValueError("tiered costs need the fill's timestamp")
        local = timestamp.tz_convert(NY)
        session = local.date()
        volume = self.dollar_volume.before(symbol, session)
        row = next(i for i, t in enumerate(table.tiers) if volume >= t.min_dollar_volume)
        tier = table.tiers[row]
        column = next(i for i, floor in enumerate(table.price_floors) if price >= floor)
        by_time = table.time_of_day
        table_spread = (
            tier.half_spread_bps[column]
            if by_time is None
            else self._bucket(by_time, local, session).half_spread_bps[row][column]
        )
        spread = c.half_spread_by_symbol.get(symbol, table_spread)
        order_pct = min(quantity * price / volume, 1.0) * 100 if volume > 0 else 100.0
        impact = tier.impact_bps * math.sqrt(order_pct)
        if at_bar_open and self._starts_session(local, session):
            if by_time is None or symbol in c.half_spread_by_symbol:
                spread *= table.open_spread_multiplier
            impact *= table.open_impact_multiplier
        return (spread + impact + self._participation_bps(quantity, bar_volume)) * c.multiplier

    def _bucket(
        self, buckets: Sequence[TimeOfDayCosts], local: pd.Timestamp, session: date
    ) -> TimeOfDayCosts:
        """The last bucket that has started at `local`. A daily bar doesn't say when in the session it
        filled, so it pays the first bucket (the open's)."""
        if local == local.normalize():
            return buckets[0]
        open_, close = self.calendar.open_close(session)
        since, left = (local - open_) / MINUTE, (close - local) / MINUTE
        found = buckets[0]
        for b in buckets[1:]:
            started = since >= b.after_open if b.after_open is not None else left <= (b.before_close or 0)
            if started:
                found = b
        return found

    def _starts_session(self, local: pd.Timestamp, session: date) -> bool:
        """Is a bar starting at `local` the session's first? (daily bars are stamped midnight)"""
        return local == local.normalize() or local == self.calendar.open_close(session)[0]


def build_cost_model(
    config: CostConfig, dollar_volume: DollarVolume | None, calendar: MarketCalendar
) -> DefaultCostModel:
    """The cost model a config asks for; an error if it asks for tiers without the volumes they need."""
    if config.tiered is None:
        return DefaultCostModel(config)
    if dollar_volume is None:
        raise ValueError("tiered costs need the run's daily dollar volumes")
    return TieredCostModel(config, dollar_volume, calendar)


def fill_price(side: Side, reference_price: float, slippage_bps: float) -> float:
    """Price after costs: buys pay up, sells receive less."""
    return reference_price * (1 + side.sign * slippage_bps * BPS)
