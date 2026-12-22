"""Staggered reversal: `hold_sessions` overlapping sub-portfolios, one re-picked per session.

Same signal and picks as `xs_reversal`, but instead of one rebalance every `hold_sessions`
sessions, every session the worst `n_long` are picked and kept for `hold_sessions` sessions. The
target is the equal-weight mix of the live picks lists, so the result no longer depends on the
phase of the rebalance cycle (journal 2026-12-19-vol-scaled-reversal) and is invested more evenly.
"""

from __future__ import annotations

from collections import deque

from walkforward.engine.dataview import DataView
from walkforward.strategies.base import Context, Decision, StrategyEnv
from walkforward.strategies.xs_reversal import XsReversal, XsReversalParams, bottom_picks


def blend_tranches(tranches: list[list[str]], gross: float, tranche_count: int) -> dict[str, float]:
    """Each tranche gets `gross / tranche_count`, split equally over its picks; same symbols add up."""
    targets: dict[str, float] = {}
    for picks in tranches:
        for s in picks:
            targets[s] = targets.get(s, 0.0) + gross / tranche_count / len(picks)
    return targets


class XsReversalStaggered(XsReversal):
    name = "xs_reversal_staggered"

    def __init__(self, params: XsReversalParams, env: StrategyEnv | None = None) -> None:
        super().__init__(params, env)
        if params.hedge_symbols:
            raise ValueError("the staggered variant is long-only")
        self.tranches: deque[list[str]] = deque(maxlen=params.hold_sessions)

    def on_bar(self, ctx: Context, data: DataView) -> Decision:
        p = self.p
        cs = data.cross_section("close", "xs_ret")
        picks = bottom_picks(
            cs.symbols, cs.values["xs_ret"], cs.values["close"], self.members(ctx), p.min_price, p.n_long
        )
        if not picks:
            return None
        self.tranches.append(picks)
        return self.blend()

    def blend(self) -> dict[str, float]:
        return blend_tranches(list(self.tranches), self.p.gross, self.p.hold_sessions)
