"""Target weights -> orders, shared by the backtest and the live runner (SPEC §4, §8.2).

One implementation, so a strategy's targets turn into the same share quantities in a backtest,
in shadow mode and on the paper account (training/serving parity for sizing).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from walkforward.config import PortfolioConfig
from walkforward.engine.orders import Order, Side
from walkforward.engine.portfolio import QTY_EPSILON


@dataclass(frozen=True)
class SizingIssue:
    """A target that was cut or could not be sized, with why (becomes a `Rejection` or a log line)."""

    symbol: str
    detail: str
    requested: float
    allowed: float


def clip_targets(
    targets: Mapping[str, float], pcfg: PortfolioConfig, *, benchmark: bool = False
) -> tuple[dict[str, float], list[SizingIssue]]:
    """Apply the no-short, per-position and gross limits to target weights.

    Benchmarks skip the per-position cap (buy & hold SPY is 100% in one symbol).
    """
    weights = dict(targets)
    issues: list[SizingIssue] = []
    for symbol, w in list(weights.items()):
        if w < 0 and not pcfg.shorting_enabled:
            issues.append(SizingIssue(symbol, "short target with shorting disabled", w, 0.0))
            weights[symbol] = 0.0
        elif abs(w) > pcfg.max_position_fraction and not benchmark:
            capped = math.copysign(pcfg.max_position_fraction, w)
            issues.append(SizingIssue(symbol, "target above max position", w, capped))
            weights[symbol] = capped
    gross = sum(abs(w) for w in weights.values())
    if gross > pcfg.max_gross_exposure:
        scale = pcfg.max_gross_exposure / gross
        issues.append(
            SizingIssue("*", "targets above max gross exposure; scaled", gross, pcfg.max_gross_exposure)
        )
        weights = {s: w * scale for s, w in weights.items()}
    return weights, issues


def rebalance_orders(
    weights: Mapping[str, float],
    positions: Mapping[str, float],
    equity: float,
    price_of: Callable[[str], float | None],
    pcfg: PortfolioConfig,
) -> tuple[list[Order], list[SizingIssue]]:
    """Orders that move `positions` (signed shares) to `weights` (fractions of `equity`).

    Symbols held but not in `weights` are closed. Whole shares unless fractional shares are on;
    a small resize of a held position (same side, under `min_rebalance_fraction` of equity) is skipped.
    Orders come out sorted by symbol, as market orders; callers choose the live order type.
    """
    orders: list[Order] = []
    issues: list[SizingIssue] = []
    min_qty = QTY_EPSILON if pcfg.fractional_shares else 1.0
    for symbol in sorted(set(weights) | {s for s, q in positions.items() if abs(q) > QTY_EPSILON}):
        price = price_of(symbol)
        if price is None or not price > 0:
            if weights.get(symbol):
                issues.append(SizingIssue(symbol, "no price yet", weights[symbol], 0.0))
            continue
        desired = weights.get(symbol, 0.0) * equity / price
        if not pcfg.fractional_shares:
            desired = float(math.trunc(desired))
        current = positions.get(symbol, 0.0)
        diff = desired - current
        if abs(diff) < min_qty:
            continue
        if desired * current > 0 and abs(diff) * price < pcfg.min_rebalance_fraction * equity:
            continue  # a small top-up or trim of a held position: not worth the trade
        orders.append(Order(symbol, Side.BUY if diff > 0 else Side.SELL, abs(diff)))
    return orders, issues
