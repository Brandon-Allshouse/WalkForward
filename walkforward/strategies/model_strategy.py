"""Model-driven strategy (SPEC §6.5): trade a model version's predictions through the engine.

Predictions (a model version's `predictions.parquet`, index `[timestamp, symbol]`, column `pred`:
the predicted return net of one round-trip cost) are attached to the bars by timestamp. A prediction
on a decision bar is acted on at that bar's close, so the entry fills at the next bar's open, the
label's entry. Rules, as in the panel simulation (`research.walk_forward.simulate`):

- enter long only when `pred > threshold` (the predicted gross edge exceeds 2x the round-trip cost
  when `threshold` is one cost), best predictions first, at most `max_positions`, `weight` each;
- exit `horizon_minutes` after the decision (the exit order goes out on the bar whose close is the
  label's exit, filling at the next open), or at the engine's intraday flatten for `close` models.

The panel simulation evaluates whole universes quickly; this strategy runs the same decisions
through the event-driven engine (partial fills, volume caps, exact timing) on the symbols one cares
about, and is what a model shadow or paper sleeve runs.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from pydantic import Field

from walkforward.engine.dataview import DataView
from walkforward.engine.orders import Order
from walkforward.strategies.base import (
    Context,
    Decision,
    ParamStrategy,
    StrategyEnv,
    StrategyParams,
    entry_order,
    exit_order,
)


class ModelParams(StrategyParams):
    predictions: Path
    horizon_minutes: int | None = Field(default=60, ge=1)  # None: hold to the intraday flatten
    threshold: float = Field(default=0.0008, ge=0)  # minimum predicted net return
    max_positions: int = Field(default=10, ge=1)
    weight: float = Field(default=0.10, gt=0, le=0.10)


class ModelStrategy(ParamStrategy[ModelParams]):
    name = "model"
    horizon = "intraday"
    params_model = ModelParams

    def __init__(self, params: ModelParams, env: StrategyEnv | None = None) -> None:
        super().__init__(params, env)
        self.entered: dict[str, pd.Timestamp] = {}

    def prepare(self, bars: pd.DataFrame) -> pd.DataFrame:
        """Column `pred`: the model's prediction on its decision bars, NaN elsewhere (no lookahead:
        each prediction comes from a model trained before its test window)."""
        preds = pd.read_parquet(self.p.predictions, columns=["pred"])["pred"]
        return pd.DataFrame({"pred": preds.reindex(bars.index).to_numpy()}, index=bars.index)

    def on_bar(self, ctx: Context, data: DataView) -> Decision:
        p = self.p
        orders: list[Order] = []
        held = {s for s, q in ctx.positions.items() if q}
        for symbol in sorted(held):
            entered = self.entered.get(symbol)
            due = p.horizon_minutes is not None and (
                entered is None or ctx.timestamp >= entered + pd.Timedelta(minutes=p.horizon_minutes)
            )
            if due and not ctx.orders_for(symbol):
                order = exit_order(ctx, symbol)
                if order is not None:
                    orders.append(order)
        pending = {o.symbol for o in ctx.open_orders}
        slots = p.max_positions - len(held | pending)
        if slots <= 0:
            return orders
        cs = data.cross_section("close", "pred")
        ranked = sorted(
            (
                (float(pred), symbol, float(close))
                for symbol, pred, close in zip(cs.symbols, cs.values["pred"], cs.values["close"], strict=True)
                if pred > p.threshold and symbol not in held and symbol not in pending  # NaN: never
            ),
            reverse=True,
        )
        for _, symbol, close in ranked[:slots]:
            order = entry_order(ctx, symbol, p.weight, close)
            if order is not None:
                orders.append(order)
                self.entered[symbol] = ctx.timestamp
        return orders
