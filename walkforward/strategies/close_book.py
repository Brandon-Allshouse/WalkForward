"""A staggered book of `hold_sessions` tranches, traded only at the close (journals 2026-12-22-*).

At every close a subclass picks up to `n_per_session` new names. They are ordered on the next session's
opening bar and fill at that session's close (a market-on-close order sent hours ahead), and are sold the
same way, `hold_sessions` closes later. So 1/`hold_sessions` of the book is new each session and no result
depends on the day a rebalance cycle started.

- A name in the book is never picked again until after its sale. Each position is one hold of a fixed length,
  and none reaches the engine's holding limit, which would sell it in the opening auction. That limit counts
  from the first purchase, so persistent signals would run into it all the time.
- Every name gets the same weight (`gross` over all slots) when it is bought and is not resized afterwards.
- Unfilled slots stay in cash. A name that could not be bought is tried again while its tranche lives, and is
  sold with it.

It runs on an intraday-entry run's bars (`RunConfig.intraday_entry`), like `xs_reversal_moc`. It needs
`portfolio.net_pending_sells` (sales and purchases share the close) and `max_holding_days` above
`hold_sessions`.
"""

from __future__ import annotations

from abc import abstractmethod
from collections import deque
from datetime import date
from typing import TypeVar

import numpy as np
import pandas as pd
from pydantic import Field

from walkforward.data.calendar import MarketCalendar
from walkforward.data.universe import tradable_on
from walkforward.engine.dataview import DataView
from walkforward.strategies.base import (
    ADJ_FACTOR,
    CLOSE,
    SESSION_POINT,
    Context,
    Decision,
    ParamStrategy,
    StrategyEnv,
    StrategyParams,
    adjusted_close,
    entry_order,
    exit_order,
)


class CloseBookParams(StrategyParams):
    # 6 is the longest hold that can end at a close: research's holding limit of 7 sells at the open
    hold_sessions: int = Field(default=6, ge=1, le=6)
    n_per_session: int = Field(default=5, ge=1)
    gross: float = Field(default=1.0, gt=0, le=1)
    min_price: float = Field(default=10.0, ge=0)  # raw close on the decision date
    max_gap_sessions: int = Field(default=20, ge=1)  # a longer break in trading starts a new history


B = TypeVar("B", bound=CloseBookParams)


def life_keys(index: pd.Index, max_gap_sessions: int) -> list[np.ndarray]:
    """Group keys (symbol, life) per row of a time-sorted [timestamp, symbol] index with one row a session.

    A break of more than `max_gap_sessions` sessions starts a new life: the ticker may be another company's,
    and windows must not reach across. Sessions are counted on the index's own dates.
    """
    stamps = pd.DatetimeIndex(index.get_level_values("timestamp"))
    symbols = index.get_level_values("symbol").to_numpy()
    ordinal = pd.Series(np.unique(stamps.asi8).searchsorted(stamps.asi8))
    missed = ordinal.groupby(symbols).diff() - 1
    life = (missed > max_gap_sessions).groupby(symbols).cumsum().to_numpy()
    return [symbols, life]


def adjusted_volume(bars: pd.DataFrame) -> pd.Series:
    """Share volume in today's shares: a 2:1 split doubles the earlier volumes. The factor also holds
    dividends, which moves a one-year volume ratio by about the dividend yield."""
    return bars["volume"] / bars[ADJ_FACTOR] if ADJ_FACTOR in bars.columns else bars["volume"].astype(float)


class CloseBook(ParamStrategy[B]):
    """Subclasses add `signals` (causal columns, one row a session) and `pick`."""

    horizon = "swing"
    needs_universe = True
    signal_columns: tuple[str, ...] = ()

    def __init__(self, params: B, env: StrategyEnv | None = None) -> None:
        super().__init__(params, env)
        self.tranches: deque[list[str]] = deque(maxlen=params.hold_sessions)

    @abstractmethod
    def signals(self, close: pd.Series, volume: pd.Series, keys: list[np.ndarray]) -> pd.DataFrame:
        """`signal_columns` from adjusted closes and volumes, grouped by `keys` (symbol, life)."""

    @abstractmethod
    def pick(self, symbols: np.ndarray, values: dict[str, np.ndarray], free: np.ndarray) -> list[str]:
        """This close's names, best first. `symbols` are the eligible ones, `free` those not in the book."""

    def entry_candidates(self, daily: pd.DataFrame) -> set[tuple[str, date]]:
        """No minute bars: every fill is at the close."""
        return set()

    def prepare(self, bars: pd.DataFrame) -> pd.DataFrame:
        """The signal columns on close bars (NaN on auction bars and sessions without a trade)."""
        if SESSION_POINT not in bars.columns:
            raise ValueError(f"{self.name} needs an intraday_entry run (auction and close bars)")
        closes = bars[(bars[SESSION_POINT] == CLOSE) & (bars["volume"] > 0)]
        if closes.empty:
            return pd.DataFrame(np.nan, index=bars.index, columns=list(self.signal_columns))
        keys = life_keys(closes.index, self.p.max_gap_sessions)
        out = self.signals(adjusted_close(closes), adjusted_volume(closes), keys)
        return out[list(self.signal_columns)].astype(float).reindex(bars.index)

    def members(self, ctx: Context) -> set[str]:
        env = self.env
        if env.universe is None:
            raise ValueError(f"{self.name} needs a stock universe (run `wf universe broad build`)")
        calendar = env.calendar or MarketCalendar()
        return set(tradable_on(env.universe, ctx.session, calendar, env.action_dates, env.exclusion_days))

    def on_bar(self, ctx: Context, data: DataView) -> Decision:
        open_, close = ctx.calendar.open_close(ctx.session)
        if ctx.timestamp == close:
            self._decide(ctx, data)
            return None
        return self._orders(ctx, data) if ctx.timestamp == open_ else None

    def _decide(self, ctx: Context, data: DataView) -> None:
        """Add this close's tranche, empty if nothing qualifies (the oldest one drops out either way)."""
        cs = data.cross_section("close", *self.signal_columns)
        members = self.members(ctx)
        ok = np.array([s in members for s in cs.symbols], dtype=bool) & (
            cs.values["close"] >= self.p.min_price
        )
        for column in self.signal_columns:
            ok &= np.isfinite(cs.values[column])
        symbols = np.array(cs.symbols, dtype=object)[ok]
        # the tranche dropping out counts as held: it is sold at the close a new purchase would fill at
        held = {s for tranche in self.tranches for s in tranche} | set(ctx.positions)
        free = np.array([s not in held for s in symbols], dtype=bool)
        self.tranches.append(self.pick(symbols, {c: cs.values[c][ok] for c in self.signal_columns}, free))

    def _orders(self, ctx: Context, data: DataView) -> Decision:
        """Sell what is no longer in a tranche; buy what is and isn't held (on a run's first day, all)."""
        live = [s for tranche in self.tranches for s in tranche]
        weight = self.p.gross / (self.p.hold_sessions * self.p.n_per_session)
        orders = [exit_order(ctx, s) for s in sorted(set(ctx.positions) - set(live))]
        for symbol in live:
            bar = None if ctx.position(symbol) else data.current(symbol)
            if bar is not None:  # no bar now: halted or gone, tried again next session
                orders.append(entry_order(ctx, symbol, weight, bar.close))
        return [o for o in orders if o is not None] or None
