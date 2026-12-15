"""Trading cost model (SPEC §3.3, §4).

Default model, per side: a half-spread in bps, plus a penalty for size above a
fraction of the bar's volume, times a stress multiplier. Commission per share
(0 by default) and a borrow fee on short positions accrued per session.
Milestone 6 replaces the defaults with a model fitted to our own paper fills,
behind the same `CostModel` interface.
"""

from __future__ import annotations

from typing import Protocol

from walkforward.config import CostConfig
from walkforward.engine.orders import Side

BPS = 1e-4
SESSIONS_PER_YEAR = 252


class CostModel(Protocol):
    """What the simulated broker needs from a cost model."""

    def slippage_bps(self, symbol: str, quantity: float, price: float, bar_volume: float) -> float:
        """Per-side cost in basis points for this fill (>= 0)."""
        ...

    def commission(self, quantity: float) -> float:
        """Commission in dollars for this fill (>= 0)."""
        ...

    def borrow_fee(self, short_market_value: float) -> float:
        """Dollars to charge for holding a short of this (absolute) value for one session (>= 0)."""
        ...


class DefaultCostModel:
    """Spread plus participation penalty, from `CostConfig`."""

    def __init__(self, config: CostConfig | None = None) -> None:
        self.config = config or CostConfig()

    def slippage_bps(self, symbol: str, quantity: float, price: float, bar_volume: float) -> float:
        c = self.config
        participation = quantity / bar_volume if bar_volume > 0 else 1.0
        excess_pct = max(0.0, participation - c.participation_threshold) * 100
        return (c.half_spread_bps + c.participation_penalty_bps * excess_pct) * c.multiplier

    def commission(self, quantity: float) -> float:
        return abs(quantity) * self.config.commission_per_share * self.config.multiplier

    def borrow_fee(self, short_market_value: float) -> float:
        return (
            abs(short_market_value)
            * self.config.borrow_fee_annual
            / SESSIONS_PER_YEAR
            * self.config.multiplier
        )


def fill_price(side: Side, reference_price: float, slippage_bps: float) -> float:
    """Price after costs: buys pay up, sells receive less."""
    return reference_price * (1 + side.sign * slippage_bps * BPS)
