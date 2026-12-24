"""The reversal at the close without losers that fell on results (journal 2026-12-23-explained-losers).

`xs_reversal_moc` (each session's `n_long` worst `lookback_sessions` returns, bought at the next close, held
`hold_sessions` sessions), but a stock is passed over if its company filed results (SEC 8-K, Item 2.02) inside
the very window its return is measured over: accepted after the close `lookback_sessions` bars ago and at or
before the deciding close. The next-worst stocks refill the book, so it keeps `n_long` names. Hypothesis: a
fall without news is a price concession and comes back, a fall on news is information and doesn't.

`offset_sessions` moves the filing window that many bars into the past: a placebo that passes over the same
kind of companies (less than half as often: 0.5 against 1.2 for every ten picks), for a filing that has
nothing to do with the fall. Companies without filings in the store (foreign ones report on other forms)
are never passed over.

Point in time: `prepare` reads the store as of the last bar it is given, and a bar's flag counts only filings
available at that bar's close.
"""

from __future__ import annotations

import logging
from pathlib import Path

import numpy as np
import pandas as pd
from pydantic import Field

from walkforward.data.earnings import EarningsStore, load_earnings_config
from walkforward.engine.dataview import DataView
from walkforward.strategies.base import CLOSE, SESSION_POINT, Context, Decision, StrategyEnv
from walkforward.strategies.xs_reversal import XsReversalParams, bottom_picks
from walkforward.strategies.xs_reversal_moc import XsReversalMoc

log = logging.getLogger(__name__)

EXPLAINED = "explained"


class XsReversalResultsParams(XsReversalParams):
    earnings_config: str = "configs/earnings.yaml"  # its store_dir holds the filings
    offset_sessions: int = Field(default=0, ge=0, le=60)  # 0: the return's own window
    report_every: int = Field(default=0, ge=0)  # print the names passed over every so many decisions


def filed_between(filed: np.ndarray, after: np.ndarray, until: np.ndarray) -> np.ndarray:
    """For each pair of bounds: is any of `filed` (ascending) in (after, until]?"""
    count: np.ndarray = np.searchsorted(filed, until, side="right") - np.searchsorted(
        filed, after, side="right"
    )
    return count > 0


class XsReversalResults(XsReversalMoc):
    name = "xs_reversal_results"
    params_model = XsReversalResultsParams
    p: XsReversalResultsParams

    def __init__(self, params: XsReversalParams, env: StrategyEnv | None = None) -> None:
        super().__init__(params, env)
        self.decided = 0
        self.picked = 0  # names bought and passed over, all decisions together
        self.passed_over = 0

    def filing_times(self, as_of: pd.Timestamp) -> dict[str, np.ndarray]:
        """Each ticker's results filings known at `as_of`: ascending UTC nanoseconds."""
        store = EarningsStore(load_earnings_config(Path(self.p.earnings_config)).store_dir)
        df = store.read(as_of)
        df = df[(df["form"] == "8-K") & df["acceptance_time_known"].astype(bool)]
        times = pd.DatetimeIndex(df["available_at"]).tz_convert("UTC").as_unit("ns").asi8
        return {str(t): np.sort(times[rows]) for t, rows in df.groupby("ticker").indices.items()}

    def prepare(self, bars: pd.DataFrame) -> pd.DataFrame:
        """`xs_ret` as the parent, and `explained` on close bars: 1.0 if results were filed in the window."""
        out = super().prepare(bars)
        out[EXPLAINED] = np.nan
        closes = bars.index[(bars[SESSION_POINT] == CLOSE).to_numpy()]
        if len(closes) == 0:
            return out
        stamps = pd.DatetimeIndex(closes.get_level_values("timestamp")).tz_convert("UTC").as_unit("ns")
        filed = self.filing_times(stamps.max())
        symbols = closes.get_level_values("symbol")
        flags = np.zeros(len(closes))
        k, offset = self.p.lookback_sessions, self.p.offset_sessions
        for symbol, rows in pd.Series(stamps.asi8).groupby(symbols.to_numpy()).indices.items():
            if str(symbol) not in filed or len(rows) <= k + offset:
                continue
            at = stamps.asi8[rows]  # ascending: the bars are sorted by time
            hit = filed_between(filed[str(symbol)], at[: len(at) - k - offset], at[k : len(at) - offset])
            flags[rows[k + offset :]] = hit
        out[EXPLAINED] = pd.Series(flags, index=closes).reindex(out.index)
        return out

    def on_bar(self, ctx: Context, data: DataView) -> Decision:
        open_, close = ctx.calendar.open_close(ctx.session)
        if ctx.timestamp == close:
            self._pick(ctx, data)
            return None
        if ctx.timestamp != open_ or not self.tranches:
            return None
        return self.blend()

    def _pick(self, ctx: Context, data: DataView) -> None:
        cs = data.cross_section("close", "xs_ret", EXPLAINED)
        ranked = bottom_picks(
            cs.symbols, cs.values["xs_ret"], cs.values["close"], self.members(ctx), self.p.min_price,
            len(cs.symbols),
        )  # fmt: skip
        explained = {s for s, v in zip(cs.symbols, cs.values[EXPLAINED], strict=True) if v == 1.0}
        picks = [s for s in ranked if s not in explained][: self.p.n_long]
        if not picks:
            return
        self.tranches.append(picks)
        passed = [s for s in ranked[: ranked.index(picks[-1])] if s in explained]
        self.picked += len(picks)
        self.passed_over += len(passed)
        if passed:
            ctx.log(f"passed over (results): {', '.join(passed)}")
        self.decided += 1
        if self.p.report_every and self.decided % self.p.report_every == 0:  # visible at the CLI's level
            log.warning("%s: %d picked, %d passed over so far", ctx.session, self.picked, self.passed_over)
