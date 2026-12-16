"""Cash (SPEC §8.3): hold nothing. What the champion sleeve trades after a demotion with no previous
champion to fall back to: its target weights are empty, so every held position is closed through the
normal decide/submit path (at the next open for a daily sleeve).

It must see the symbols the sleeve may hold, or it has no price to close them at: its config uses the
stock universe plus the core ETFs.
"""

from __future__ import annotations

from walkforward.engine.dataview import DataView
from walkforward.strategies.base import Context, Decision, ParamStrategy, StrategyParams


class CashParams(StrategyParams):
    pass


class Cash(ParamStrategy[CashParams]):
    name = "cash"
    horizon = "swing"
    params_model = CashParams

    def on_bar(self, ctx: Context, data: DataView) -> Decision:
        return {}
