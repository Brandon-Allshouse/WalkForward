"""Post-earnings announcement drift (PEAD) on SEC 8-K Item 2.02 filings, long only, daily bars.

On the close of each filing's first tradable session `T` (`EarningsStore`'s `tradable_session`), buy the stock
if its reaction `R = r_T(stock) - r_T(SPY)` (close before `T` to close of `T`, adjusted closes) is at least
`min_excess_reaction`; hold `hold_sessions` sessions (exit decided on the close `hold_sessions` sessions after
the entry decision, filled at the next open). The fill is at `T + 1`'s open: the reaction is known only at
`T`'s close.

Events (`earnings_events`): form 8-K only (amendments dropped), acceptance time known, the first 8-K per
ticker per calendar quarter of its acceptance date (ET), then filings whose `timing` is in `exclude_timing`
dropped (default intraday: the price reacted the session before `tradable_session`).

Point in time: `prepare` reads the store with `as_of` = the close of the last bar it is given (never
anything later than the data), and each decision keeps only filings with `available_at` at or before that
session's close. Being first in its quarter depends only on earlier filings, so this equals reading the
store `as_of` each decision (tested). Sizing: `weight` of equity per name (capped at the portfolio's
`max_position_fraction`), at most `max_positions` names, the largest reactions first; names held are not
bought again. Members: the point-in-time universe minus recent corporate actions (as `xs_reversal`).
Journal 2026-12-21-earnings-drift.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import cast

import numpy as np
import pandas as pd
from pydantic import Field

from walkforward.data.bars import NY as ET
from walkforward.data.calendar import MarketCalendar
from walkforward.data.earnings import EarningsStore, load_earnings_config
from walkforward.data.universe import tradable_on
from walkforward.engine.dataview import DataView
from walkforward.engine.orders import Order
from walkforward.strategies.base import (
    Context,
    Decision,
    ParamStrategy,
    StrategyEnv,
    StrategyParams,
    adjusted_close,
    entry_order,
    exit_order,
)

EVENT_COLUMNS = ("ticker", "accession", "available_at", "tradable_session", "timing")


def earnings_events(filings: pd.DataFrame, exclude_timing: tuple[str, ...] = ("intraday",)) -> pd.DataFrame:
    """Earnings events from `EarningsStore.read` rows: one per ticker per quarter (see the module doc)."""
    df = filings[(filings["form"] == "8-K") & filings["acceptance_time_known"].astype(bool)]
    df = df[df["tradable_session"].notna()]
    local = pd.DatetimeIndex(df["acceptance_at"]).tz_convert(ET)
    df = df.assign(_quarter=local.year * 4 + (local.month - 1) // 3)
    df = df.sort_values(["available_at", "accession"], kind="stable")
    first = df.groupby(["ticker", "_quarter"], sort=False).head(1)
    out = first[~first["timing"].isin(set(exclude_timing))]
    return out[list(EVENT_COLUMNS)].reset_index(drop=True)


class EarningsDriftParams(StrategyParams):
    min_excess_reaction: float = Field(default=0.03, ge=0)  # R = r_T(stock) - r_T(market) at least this
    hold_sessions: int = Field(default=5, ge=1, le=5)
    max_positions: int = Field(default=10, ge=1)
    weight: float = Field(default=0.10, gt=0, le=1)
    min_price: float = Field(default=10.0, ge=0)  # raw close on T
    market_symbol: str = "SPY"
    earnings_config: str = "configs/earnings.yaml"  # its store_dir holds the filings
    exclude_timing: tuple[str, ...] = ("intraday",)


class EarningsDrift(ParamStrategy[EarningsDriftParams]):
    name = "earnings_drift"
    horizon = "swing"
    needs_universe = True
    params_model = EarningsDriftParams

    def __init__(self, params: EarningsDriftParams, env: StrategyEnv | None = None) -> None:
        super().__init__(params, env)
        self.entered: dict[str, date] = {}  # symbol -> session of the entry decision
        self.by_session: dict[date, pd.DataFrame] = {}

    def required_symbols(self) -> list[str]:
        return [self.p.market_symbol]

    def store(self) -> EarningsStore:
        return EarningsStore(load_earnings_config(Path(self.p.earnings_config)).store_dir)

    @property
    def calendar(self) -> MarketCalendar:
        return self.env.calendar or MarketCalendar()

    def decision_time(self, session: date) -> pd.Timestamp:
        """When a daily decision is made: the session's close (its bar is final then)."""
        return pd.Timestamp(self.calendar.open_close(session)[1]).tz_convert("UTC")

    def load_events(self, as_of: pd.Timestamp) -> None:
        """Events from filings known at `as_of`, grouped by their tradable session."""
        events = earnings_events(self.store().read(as_of), tuple(self.p.exclude_timing))
        self.by_session = {cast(date, d): g for d, g in events.groupby("tradable_session", sort=True)}

    def prepare(self, bars: pd.DataFrame) -> pd.DataFrame:
        """Column `ed_excess`: each bar's close-to-close return minus the market's on the same bar."""
        adj = adjusted_close(bars)
        sym = bars.index.get_level_values("symbol")
        stamps = bars.index.get_level_values("timestamp")
        ret = adj.groupby(sym, group_keys=False).transform(lambda x: x / x.shift(1) - 1)
        market = ret[np.asarray(sym == self.p.market_symbol)]
        mkt = pd.Series(market.to_numpy(dtype=float), index=stamps[np.asarray(sym == self.p.market_symbol)])
        excess = ret.to_numpy(dtype=float) - mkt.reindex(stamps).to_numpy(dtype=float)
        if len(bars):
            last = pd.Timestamp(stamps.max()).tz_convert(ET).date()
            if not self.calendar.is_session(last):
                last = self.calendar.previous_session(last)
            self.load_events(self.decision_time(last))
        return pd.DataFrame({"ed_excess": excess}, index=bars.index)

    def members(self, ctx: Context) -> set[str]:
        universe = self.env.universe
        if universe is None:
            raise ValueError("earnings_drift needs the stock universe (run `wf universe build`)")
        env = self.env
        return set(tradable_on(universe, ctx.session, ctx.calendar, env.action_dates, env.exclusion_days))

    def todays_events(self, session: date) -> list[str]:
        """Tickers with an event whose tradable session is `session`, known by its close."""
        events = self.by_session.get(session)
        if events is None:
            return []
        known = events[events["available_at"] <= self.decision_time(session)]
        return list(dict.fromkeys(str(t) for t in known["ticker"]))

    def exits(self, ctx: Context) -> list[Order]:
        orders: list[Order] = []
        for symbol, decided in list(self.entered.items()):
            since = len(ctx.calendar.sessions(decided, ctx.session)) - 1
            if ctx.position(symbol) == 0:
                if since >= 1:  # the entry never filled, or the engine closed it already
                    del self.entered[symbol]
                continue
            if since < self.p.hold_sessions:
                continue
            del self.entered[symbol]
            if any(o.symbol == symbol for o in ctx.open_orders):  # an exit (forced or ours) is pending
                continue
            order = exit_order(ctx, symbol)
            if order is not None:
                orders.append(order)
        return orders

    def on_bar(self, ctx: Context, data: DataView) -> Decision:
        first = self.env.first_session
        if first is not None and ctx.session < first:
            return None  # warm-up: no state
        p = self.p
        orders = self.exits(ctx)
        tickers = self.todays_events(ctx.session)
        if tickers:
            members = self.members(ctx)
            cs = data.cross_section("close", "ed_excess")
            at = {s: i for i, s in enumerate(cs.symbols)}
            closes, excess = cs.values["close"], cs.values["ed_excess"]
            ranked = sorted(
                (
                    (-float(excess[at[t]]), t)
                    for t in tickers
                    if t in at
                    and t in members
                    and t not in self.entered
                    and ctx.position(t) == 0
                    and np.isfinite(excess[at[t]])
                    and excess[at[t]] >= p.min_excess_reaction
                    and closes[at[t]] >= p.min_price
                ),
            )
            slots = p.max_positions - len(self.entered)
            weight = min(p.weight, self.env.max_position_fraction)
            for _, symbol in ranked[: max(slots, 0)]:
                order = entry_order(ctx, symbol, weight, float(closes[at[symbol]]))
                if order is not None:
                    orders.append(order)
                    self.entered[symbol] = ctx.session
        return orders or None
