"""Staggered reversal traded only at the close (journal 2026-12-21-small-cap-reversal).

The picks of `xs_reversal_staggered` (each session's `n_long` worst `lookback_sessions` returns, held for
`hold_sessions` sessions), but the order for a close's picks goes out on the next session's opening bar and
fills at that session's close: a market-on-close order sent hours ahead. It gives up the first day of the
rebound to avoid the opening auction, where spreads are several times wider.

It runs on an intraday-entry run's bars (`RunConfig.intraday_entry`): each daily bar as an auction bar at the
open and a close bar at the close (`SESSION_POINT`). Sales and purchases share the close, so it needs
`portfolio.net_pending_sells`. No minute bars are needed for the names (`entry_candidates` is empty).
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

from walkforward.engine.dataview import DataView
from walkforward.strategies.base import CLOSE, SESSION_POINT, Context, Decision
from walkforward.strategies.xs_reversal_staggered import XsReversalStaggered


class XsReversalMoc(XsReversalStaggered):
    name = "xs_reversal_moc"

    def entry_candidates(self, daily: pd.DataFrame) -> set[tuple[str, date]]:
        """No minute bars: every fill is at the close."""
        return set()

    def prepare(self, bars: pd.DataFrame) -> pd.DataFrame:
        """`xs_ret` between closes, on close bars only."""
        if SESSION_POINT not in bars.columns:
            raise ValueError("xs_reversal_moc needs an intraday_entry run (auction and close bars)")
        closes = bars[bars[SESSION_POINT] == CLOSE]
        out = pd.DataFrame({"xs_ret": np.nan}, index=bars.index)
        out["xs_ret"] = super().prepare(closes)["xs_ret"].reindex(bars.index)
        return out

    def on_bar(self, ctx: Context, data: DataView) -> Decision:
        open_, close = ctx.calendar.open_close(ctx.session)
        if ctx.timestamp == close:
            super().on_bar(ctx, data)  # adds this close's picks; ordered at the next open
            return None
        if ctx.timestamp != open_ or not self.tranches:
            return None
        return self.blend()
