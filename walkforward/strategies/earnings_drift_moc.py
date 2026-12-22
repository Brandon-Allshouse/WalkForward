"""Post-earnings drift traded only at the close (journal 2026-12-21-small-cap-earnings-drift).

The events, reaction and picks of `earnings_drift`, decided at a session's close, but the orders go out on the
next session's opening bar and fill at that session's close: a market-on-close order sent hours ahead. It
avoids the opening auction, where spreads are several times wider, and gives up the first day after the
reaction. Exits work the same way, so a hold is measured from close to close. It is at most 4 sessions: at 5
the engine's holding limit sells first, in the opening auction this strategy avoids.

It runs on an intraday-entry run's bars (`RunConfig.intraday_entry`), like `xs_reversal_moc`.
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
from pydantic import Field

from walkforward.engine.dataview import DataView
from walkforward.engine.orders import Order, Side
from walkforward.strategies.base import CLOSE, SESSION_POINT, Context, Decision, StrategyEnv, exit_order
from walkforward.strategies.earnings_drift import EarningsDrift, EarningsDriftParams


class EarningsDriftMocParams(EarningsDriftParams):
    hold_sessions: int = Field(default=4, ge=1, le=4)


class EarningsDriftMoc(EarningsDrift):
    name = "earnings_drift_moc"
    params_model = EarningsDriftMocParams

    def __init__(self, params: EarningsDriftParams, env: StrategyEnv | None = None) -> None:
        super().__init__(params, env)
        self.waiting: list[Order] = []  # decided at the last close, sent at the next open

    def entry_candidates(self, daily: pd.DataFrame) -> set[tuple[str, date]]:
        """No minute bars: every fill is at the close."""
        return set()

    def prepare(self, bars: pd.DataFrame) -> pd.DataFrame:
        """`ed_excess` between closes, on close bars only."""
        if SESSION_POINT not in bars.columns:
            raise ValueError("earnings_drift_moc needs an intraday_entry run (auction and close bars)")
        closes = bars[bars[SESSION_POINT] == CLOSE]
        out = pd.DataFrame({"ed_excess": np.nan}, index=bars.index)
        out["ed_excess"] = super().prepare(closes)["ed_excess"].reindex(bars.index)
        return out

    def on_bar(self, ctx: Context, data: DataView) -> Decision:
        open_, close = ctx.calendar.open_close(ctx.session)
        if ctx.timestamp == close:
            decided = super().on_bar(ctx, data)
            self.waiting = [o for o in decided if isinstance(o, Order)] if isinstance(decided, list) else []
            return None
        if ctx.timestamp != open_ or not self.waiting:
            return None
        orders, self.waiting = self.waiting, []
        # A sale is of the position as it is now: a split may have changed it since the decision, and a ticker
        # that ended (or was closed by the engine) has nothing left to sell.
        sent = [exit_order(ctx, o.symbol) if o.side is Side.SELL else o for o in orders]
        return [o for o in sent if o is not None] or None
