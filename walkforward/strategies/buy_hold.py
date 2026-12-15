"""Buy & hold benchmark (SPEC §5.1): fully invested in one symbol (SPY by default), dividends reinvested.

Benchmark only: exempt from the holding-period and per-position limits, never a trading candidate.
"""

from __future__ import annotations

from pydantic import Field

from walkforward.engine.dataview import DataView
from walkforward.strategies.base import Context, Decision, ParamStrategy, StrategyEnv, StrategyParams


class BuyAndHoldParams(StrategyParams):
    symbol: str = "SPY"
    weight: float = Field(default=1.0, gt=0, le=1)


class BuyAndHold(ParamStrategy[BuyAndHoldParams]):
    """Target 100% of equity in `symbol` every bar (so dividend cash is reinvested)."""

    name = "buy_hold"
    horizon = "swing"
    benchmark = True
    params_model = BuyAndHoldParams

    def __init__(self, params: BuyAndHoldParams | str = "SPY", env: StrategyEnv | None = None) -> None:
        super().__init__(BuyAndHoldParams(symbol=params) if isinstance(params, str) else params, env)

    @property
    def symbol(self) -> str:
        return self.p.symbol

    def required_symbols(self) -> list[str]:
        return [self.p.symbol]

    def on_bar(self, ctx: Context, data: DataView) -> Decision:
        return {self.p.symbol: self.p.weight}
