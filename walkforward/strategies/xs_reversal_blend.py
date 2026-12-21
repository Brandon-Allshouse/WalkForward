"""Reversal blended with a fixed market sleeve, within the position and holding limits.

Same signal, picks and rebalance cycle as `xs_reversal`, but each rebalance puts `market_weight` of
equity equally into `market_symbols` (e.g. the sector SPDRs, an equal-sector stand-in for SPY that
stays under the 10% per-position cap) and the rest of `gross` equally into the reversal's picks. The
engine's holding limit closes a market ETF after `max_holding_days`; between rebalances the strategy
buys a market ETF back as soon as it is flat with no order working (one session out, two costs: the
limit applies to every strategy except benchmarks). Journal 2026-12-21-reversal-overlay.
"""

from __future__ import annotations

from pydantic import Field, model_validator

from walkforward.engine.dataview import DataView
from walkforward.strategies.base import Context, Decision, StrategyEnv, entry_order
from walkforward.strategies.xs_reversal import XsReversal, XsReversalParams, bottom_picks


class XsReversalBlendParams(XsReversalParams):
    market_symbols: list[str] = Field(default_factory=lambda: ["SPY"], min_length=1)
    market_weight: float = Field(default=0.1, ge=0, lt=1)

    @model_validator(mode="after")
    def _fits(self) -> XsReversalBlendParams:
        if self.hedge_symbols:
            raise ValueError("the blend is long-only (no hedge_symbols)")
        if self.market_weight >= self.gross:
            raise ValueError("market_weight must leave part of gross for the reversal")
        if len(set(self.market_symbols)) != len(self.market_symbols):
            raise ValueError("market_symbols has duplicates")
        return self


def blend_targets(
    picks: list[str], market: list[str], market_weight: float, gross: float
) -> dict[str, float]:
    """`market_weight` split over `market`, `gross - market_weight` over `picks` (equal weights)."""
    targets = {s: market_weight / len(market) for s in market}
    for s in picks:
        targets[s] = targets.get(s, 0.0) + (gross - market_weight) / len(picks)
    return targets


class XsReversalBlend(XsReversal):
    name = "xs_reversal_blend"
    params_model = XsReversalBlendParams
    p: XsReversalBlendParams

    def __init__(self, params: XsReversalParams, env: StrategyEnv | None = None) -> None:
        super().__init__(params, env)
        per = self.p.market_weight / len(self.p.market_symbols)
        if per > self.env.max_position_fraction + 1e-12:
            raise ValueError(
                f"each market symbol would get {per:.2%}, above the {self.env.max_position_fraction:.0%} "
                "per-position cap: add symbols or lower market_weight"
            )

    def required_symbols(self) -> list[str]:
        return list(self.p.market_symbols)

    def on_bar(self, ctx: Context, data: DataView) -> Decision:
        p = self.p
        market = list(p.market_symbols)
        due = self.last_rebalance is None or (
            len(ctx.calendar.sessions(self.last_rebalance, ctx.session)) - 1 >= p.hold_sessions
        )
        cs = data.cross_section("close", "xs_ret")
        if due:
            members = self.members(ctx) - set(market)
            picks = bottom_picks(
                cs.symbols, cs.values["xs_ret"], cs.values["close"], members, p.min_price, p.n_long
            )
            if picks:
                self.last_rebalance = ctx.session
                return blend_targets(picks, market, p.market_weight, p.gross)
        if self.last_rebalance is None:  # warm-up: nothing rankable yet
            return None
        return self._refill(ctx, dict(zip(cs.symbols, cs.values["close"].tolist(), strict=True)), market)

    def _refill(self, ctx: Context, closes: dict[str, float], market: list[str]) -> Decision:
        """Buy back market ETFs the holding limit closed (flat, nothing working), at their weight."""
        busy = {o.symbol for o in ctx.open_orders}
        weight = self.p.market_weight / len(market)
        orders = []
        for s in market:
            if ctx.position(s) != 0 or s in busy or s not in closes:
                continue
            order = entry_order(ctx, s, weight, closes[s])
            if order is not None:
                orders.append(order)
        return orders or None
