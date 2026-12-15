"""Buy & hold benchmark (SPEC §5.1): fully invested in one symbol (SPY by default), dividends reinvested.

Benchmark only: exempt from the holding-period and per-position limits, never a trading candidate.
"""

from __future__ import annotations

from walkforward.engine.dataview import DataView
from walkforward.strategies.base import Context, Decision, Strategy


class BuyAndHold(Strategy):
    """Target 100% of equity in `symbol` every bar (so dividend cash is reinvested)."""

    name = "buy_hold"
    horizon = "swing"
    benchmark = True

    def __init__(self, symbol: str = "SPY", weight: float = 1.0) -> None:
        self.symbol = symbol
        self.weight = weight

    def on_bar(self, ctx: Context, data: DataView) -> Decision:
        return {self.symbol: self.weight}
