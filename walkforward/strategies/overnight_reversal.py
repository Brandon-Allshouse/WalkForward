"""Overnight-intraday tug of war (journal 2026-12-21-tug-of-war; Lou, Polk and Skouras 2019).

Stocks with strong trailing overnight returns tend to earn low intraday returns, and the reverse. At each
session's close, rank the tradable universe members by their overnight return (previous close to open,
adjusted) summed in logs over the last `lookback_sessions` sessions; the last one used is this session's
own open. Buy the `n_side` weakest at the next opening auction (with `allow_short` and shorting enabled,
also sell short the `n_side` strongest) and close everything at that session's close.

It runs on an intraday-entry run's bars (`RunConfig.intraday_entry`): each daily bar as an auction bar at
the open and a close bar at the close (`SESSION_POINT`). No minute bars are needed for the names
(`entry_candidates` is empty), so a position opened at the auction can only be closed at the official
close: the exit is sent on the auction bar (a market-on-close order) and fills at the close bar.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

import numpy as np
import pandas as pd
from pydantic import Field

from walkforward.data.calendar import MarketCalendar
from walkforward.data.universe import tradable_on
from walkforward.engine.dataview import DataView
from walkforward.engine.orders import Order
from walkforward.strategies.base import (
    AUCTION,
    CLOSE,
    SESSION_POINT,
    Context,
    Decision,
    ParamStrategy,
    StrategyEnv,
    StrategyParams,
    adjusted_close,
    exit_order,
)

SIGNAL = "tow_overnight"


class OvernightReversalParams(StrategyParams):
    lookback_sessions: int = Field(default=21, ge=1, le=250)
    n_side: int = Field(default=10, ge=1)  # names per side
    gross: float = Field(default=1.0, gt=0, le=1)  # long only: all long; with shorts: half each side
    min_price: float = Field(default=10.0, ge=0)  # raw close on the decision date
    allow_short: bool = False


def trailing_overnight(bars: pd.DataFrame, lookback: int) -> pd.Series:
    """On each close bar, the sum of the last `lookback` log overnight returns (adjusted auction price over
    the previous session's adjusted close), this session's included; NaN elsewhere and without the history."""
    price = adjusted_close(bars)
    point = bars[SESSION_POINT]
    auction, close = price[point == AUCTION], price[point == CLOSE]
    symbols = close.index.get_level_values("symbol")
    # one auction and one close bar per symbol and session, both sorted by time: align them by position
    by_symbol_open = auction.sort_index(level=["symbol", "timestamp"])
    by_symbol_close = close.sort_index(level=["symbol", "timestamp"])
    names = by_symbol_close.index.get_level_values("symbol")
    if len(symbols) != len(by_symbol_open) or not names.equals(
        by_symbol_open.index.get_level_values("symbol")
    ):
        raise ValueError("each daily bar needs one auction bar and one close bar")
    prev = by_symbol_close.groupby(level="symbol").shift(1).to_numpy()
    night = pd.Series(np.log(by_symbol_open.to_numpy() / prev), index=by_symbol_close.index)
    total = night.groupby(level="symbol").transform(lambda x: x.rolling(lookback).sum())
    out: pd.Series = total.reindex(bars.index)
    out.name = SIGNAL
    return out


def extremes(
    symbols: Sequence[str],
    signal: np.ndarray,
    closes: np.ndarray,
    members: set[str],
    min_price: float,
    n: int,
) -> tuple[list[str], list[str]]:
    """The `n` members with the lowest and the `n` with the highest finite signal (raw close at least
    `min_price`; ties by symbol). Both empty unless there are `2 n` such members."""
    ranked = sorted(
        (float(x), s)
        for s, x, c in zip(symbols, signal, closes, strict=True)
        if s in members and np.isfinite(x) and c >= min_price
    )
    if len(ranked) < 2 * n:
        return [], []
    return [s for _, s in ranked[:n]], [s for _, s in ranked[-n:]]


class OvernightReversal(ParamStrategy[OvernightReversalParams]):
    name = "overnight_reversal"
    # "swing" only so the engine accepts the entry orders sent at the close (they fill at the next open);
    # the strategy itself never holds a position overnight.
    horizon = "swing"
    needs_universe = True
    params_model = OvernightReversalParams

    def __init__(self, params: OvernightReversalParams, env: StrategyEnv | None = None) -> None:
        super().__init__(params, env)
        if params.allow_short and not self.env.shorting_enabled:
            raise ValueError("allow_short needs shorting enabled (portfolio.shorting_enabled)")

    def entry_candidates(self, daily: pd.DataFrame) -> set[tuple[str, date]]:
        """No minute bars: entries fill at the auction, exits at the close."""
        return set()

    def prepare(self, bars: pd.DataFrame) -> pd.DataFrame:
        if SESSION_POINT not in bars.columns:
            raise ValueError("overnight_reversal needs an intraday_entry run (auction and close bars)")
        return trailing_overnight(bars, self.p.lookback_sessions).to_frame()

    def members(self, ctx: Context) -> set[str]:
        env = self.env
        if env.universe is None:
            raise ValueError("overnight_reversal needs the stock universe (run `wf universe build`)")
        calendar = env.calendar or MarketCalendar()
        return set(tradable_on(env.universe, ctx.session, calendar, env.action_dates, env.exclusion_days))

    def on_bar(self, ctx: Context, data: DataView) -> Decision:
        open_, close = ctx.calendar.open_close(ctx.session)
        if ctx.timestamp == open_:  # filled at this auction: out at the close
            ctx.cancel_all()  # an entry cut to the cash at the auction must not fill its rest at the close
            exits: list[Order] = []
            for symbol in sorted(ctx.positions):
                order = exit_order(ctx, symbol)
                if order is not None:
                    exits.append(order)
            return exits or None
        if ctx.timestamp != close:
            return None
        p = self.p
        cs = data.cross_section("close", SIGNAL)
        weak, strong = extremes(
            cs.symbols, cs.values[SIGNAL], cs.values["close"], self.members(ctx), p.min_price, p.n_side
        )
        if not weak:
            return None
        side = p.gross / 2 if p.allow_short else p.gross
        targets = dict.fromkeys(weak, side / p.n_side)
        if p.allow_short:
            targets |= dict.fromkeys(strong, -side / p.n_side)
        return targets
