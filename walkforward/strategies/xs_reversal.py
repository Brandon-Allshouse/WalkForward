"""Short-term cross-sectional reversal (SPEC §5.6), swing, daily bars, stock universe.

Every `hold_sessions` sessions, buy the `n_long` tradable universe members with the worst
`lookback_sessions` return (adjusted closes), equal weight, and close the rest. Membership is
point-in-time (§3.6): the month's universe minus symbols with a recent corporate action.

Market-neutral variant: with `hedge_symbols` (needs shorting enabled), half the gross goes long
and half short, split across the hedge ETFs (several, because each position is capped at 10%).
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
from walkforward.strategies.base import (
    Context,
    Decision,
    ParamStrategy,
    StrategyEnv,
    StrategyParams,
    adjusted_close,
)


def bottom_picks(
    symbols: Sequence[str],
    returns: np.ndarray,
    closes: np.ndarray,
    members: set[str],
    min_price: float,
    n: int,
) -> list[str]:
    """The `n` members with the lowest finite return and a raw close of at least `min_price`."""
    ranked = sorted(
        (float(ret), symbol)
        for symbol, ret, close in zip(symbols, returns, closes, strict=True)
        if symbol in members and np.isfinite(ret) and close >= min_price
    )
    return [symbol for _, symbol in ranked[:n]]


class XsReversalParams(StrategyParams):
    lookback_sessions: int = Field(default=3, ge=1, le=5)
    n_long: int = Field(default=10, ge=1)
    hold_sessions: int = Field(default=3, ge=1, le=5)
    gross: float = Field(default=1.0, gt=0, le=1)
    min_price: float = Field(default=10.0, ge=0)  # raw close on the decision date
    hedge_symbols: list[str] = Field(default_factory=list)
    # sessions a name is skipped from a corporate action on (None: the universe's own rule). Below
    # `lookback_sessions`, a spin-off's price drop still counts as a loss on the last of them.
    action_exclusion: int | None = Field(default=None, ge=0)


class XsReversal(ParamStrategy[XsReversalParams]):
    name = "xs_reversal"
    horizon = "swing"
    needs_universe = True
    params_model = XsReversalParams

    def __init__(self, params: XsReversalParams, env: StrategyEnv | None = None) -> None:
        super().__init__(params, env)
        if params.hedge_symbols and not self.env.shorting_enabled:
            raise ValueError("the market-neutral variant needs shorting enabled (portfolio.shorting_enabled)")
        self.last_rebalance: date | None = None

    def required_symbols(self) -> list[str]:
        return list(self.p.hedge_symbols)

    def prepare(self, bars: pd.DataFrame) -> pd.DataFrame:
        """Column `xs_ret`: the return over the last `lookback_sessions` bars (adjusted closes)."""
        adj = adjusted_close(bars)
        by = adj.groupby(bars.index.get_level_values("symbol"), group_keys=False)
        ret = by.transform(lambda x: x / x.shift(self.p.lookback_sessions) - 1)
        return pd.DataFrame({"xs_ret": ret}, index=bars.index)

    def members(self, ctx: Context) -> set[str]:
        universe = self.env.universe
        if universe is None:
            raise ValueError("xs_reversal needs the stock universe (run `wf universe build`)")
        calendar = self.env.calendar or MarketCalendar()
        env = self.env
        exclusion = env.exclusion_days if self.p.action_exclusion is None else self.p.action_exclusion
        return set(tradable_on(universe, ctx.session, calendar, env.action_dates, exclusion))

    def on_bar(self, ctx: Context, data: DataView) -> Decision:
        p = self.p
        if self.last_rebalance is not None:
            since = len(ctx.calendar.sessions(self.last_rebalance, ctx.session)) - 1
            if since < p.hold_sessions:
                return None
        members = self.members(ctx) - set(p.hedge_symbols)
        cs = data.cross_section("close", "xs_ret")
        picks = bottom_picks(
            cs.symbols, cs.values["xs_ret"], cs.values["close"], members, p.min_price, p.n_long
        )
        if not picks:  # nothing rankable yet (warm-up): try again next session, keep what's held
            return None
        self.last_rebalance = ctx.session
        long_gross = p.gross / 2 if p.hedge_symbols else p.gross
        targets = {s: long_gross / len(picks) for s in picks}
        if p.hedge_symbols:
            for h in p.hedge_symbols:
                targets[h] = -(p.gross / 2) / len(p.hedge_symbols)
        return targets
