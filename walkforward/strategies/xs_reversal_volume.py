"""Volume-conditioned short-term reversal: the champion, skipping losers that fell on heavy volume.

Same signal (the `lookback_sessions` return on adjusted closes), universe, rebalance cycle and sizing as
`xs_reversal`. Each candidate's volume ratio is

    ratio = mean volume over the lookback's `lookback_sessions` bars / median volume over the
            `volume_sessions` bars before them

(split-adjusted volume, raw volume / `adj_factor`, so a split inside the windows does not look like
heavy trading; a ratio is scale-invariant, as SPEC §3.4 asks of adjusted data). Walking the ranking from
the worst return up, names with a ratio above `max_volume_ratio` are skipped and the next-worst names
refill the book, so it keeps `n_long` names. A name without a defined ratio (too little volume history)
is kept, as the champion would. Hypothesis: low-volume drops revert (liquidity), heavy-volume drops
continue (information). Journal 2026-12-21-volume-reversal.

The rebalance clock is the champion's (it starts on the first session the ranking exists), and every
rebalance's kept and skipped names are recorded in `decisions` for the out-of-sample diagnostic.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd
from pydantic import Field, model_validator

from walkforward.engine.dataview import DataView
from walkforward.strategies.base import ADJ_FACTOR, Context, Decision, StrategyEnv, adjusted_close
from walkforward.strategies.xs_reversal import XsReversal, XsReversalParams, bottom_picks


class XsReversalVolumeParams(XsReversalParams):
    volume_sessions: int = Field(default=60, ge=2, le=252)
    max_volume_ratio: float = Field(default=2.0, gt=0)

    @model_validator(mode="after")
    def _long_only(self) -> XsReversalVolumeParams:
        if self.hedge_symbols:
            raise ValueError("the volume-conditioned reversal is long-only (no hedge_symbols)")
        return self


@dataclass(frozen=True)
class VolumeDecision:
    """One rebalance: the names bought and the heavier-volume names the refill passed over."""

    session: date
    kept: tuple[str, ...]
    skipped: tuple[str, ...]


def volume_picks(
    ranked: Sequence[str], ratio: dict[str, float], max_ratio: float, n: int
) -> tuple[list[str], list[str]]:
    """The first `n` of `ranked` (worst first) whose ratio is not above `max_ratio` (a missing or NaN
    ratio is kept), and the names skipped before the last pick was found."""
    kept: list[str] = []
    skipped: list[str] = []
    for s in ranked:
        if len(kept) == n:
            break
        r = ratio.get(s, float("nan"))
        if np.isfinite(r) and r > max_ratio:
            skipped.append(s)
        else:
            kept.append(s)
    return kept, skipped


class XsReversalVolume(XsReversal):
    name = "xs_reversal_volume"
    params_model = XsReversalVolumeParams
    p: XsReversalVolumeParams

    def __init__(self, params: XsReversalParams, env: StrategyEnv | None = None) -> None:
        super().__init__(params, env)
        self.decisions: list[VolumeDecision] = []

    def prepare(self, bars: pd.DataFrame) -> pd.DataFrame:
        """Columns `xs_ret` (the champion's signal) and `vol_ratio` (see the module docstring)."""
        k, n = self.p.lookback_sessions, self.p.volume_sessions
        sym = bars.index.get_level_values("symbol")
        adj = adjusted_close(bars)
        ret = adj.groupby(sym, group_keys=False).transform(lambda x: x / x.shift(k) - 1)
        volume = bars["volume"].astype(float)
        if ADJ_FACTOR in bars.columns:
            volume = volume / bars[ADJ_FACTOR]
        by = volume.groupby(sym, group_keys=False)
        recent = by.transform(lambda v: v.rolling(k, min_periods=k).mean())
        base = by.transform(lambda v: v.shift(k).rolling(n, min_periods=n).median())
        ratio = (recent / base).where(base > 0)
        return pd.DataFrame({"xs_ret": ret, "vol_ratio": ratio}, index=bars.index)

    def on_bar(self, ctx: Context, data: DataView) -> Decision:
        p = self.p
        if self.last_rebalance is not None:
            since = len(ctx.calendar.sessions(self.last_rebalance, ctx.session)) - 1
            if since < p.hold_sessions:
                return None
        members = self.members(ctx)
        cs = data.cross_section("close", "xs_ret", "vol_ratio")
        ranked = bottom_picks(
            cs.symbols, cs.values["xs_ret"], cs.values["close"], members, p.min_price, len(cs.symbols)
        )
        if not ranked:  # nothing rankable yet (warm-up): try again next session, keep what's held
            return None
        self.last_rebalance = ctx.session
        ratio = dict(zip(cs.symbols, cs.values["vol_ratio"].tolist(), strict=True))
        picks, skipped = volume_picks(ranked, ratio, p.max_volume_ratio, p.n_long)
        self.decisions.append(VolumeDecision(ctx.session, tuple(picks), tuple(skipped)))
        if not picks:  # every rankable name fell on heavy volume: keep what's held
            return None
        return {s: p.gross / len(picks) for s in picks}
