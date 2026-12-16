"""What would a trained model earn at other costs? (cost sensitivity, a diagnostic)

A model's walk-forward predictions and labels are net of the round-trip cost the dataset was built
with (`label_cost`). Re-pricing them at another cost `c` adds `label_cost` back and subtracts `c`
(flat, or per symbol from the calibrated table), then reruns the same trade rules (edge > k x cost).
Nothing is refitted and nothing is chosen, so this is a diagnostic, not a trial: it answers "how cheap
must execution be for this model to work?", and real fills answer "how cheap is it?".
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date

import pandas as pd

from walkforward.models.registry import TradeRules
from walkforward.models.train import compound
from walkforward.research.metrics import sharpe_ratio
from walkforward.research.walk_forward import simulate

BPS = 1e-4


@dataclass(frozen=True)
class CostPoint:
    label: str  # "4 bps" or "calibrated"
    trades: int
    avg_trade_bps: float
    sharpe: float
    total_return: float

    def line(self) -> str:
        return (
            f"{self.label:>12}: {self.trades:7,d} trades, avg {self.avg_trade_bps:+6.1f} bps net, "
            f"Sharpe {self.sharpe:+.2f}, total {self.total_return:+.1%}"
        )


def reprice(
    predictions: pd.DataFrame,
    rules: TradeRules,
    label_cost: float,
    cost: float | Mapping[str, float],
    sessions: Sequence[date],
    periods_per_year: int,
    label: str,
) -> CostPoint:
    """Trades and results at round-trip `cost` (a fraction; a mapping gives it per symbol)."""
    p = predictions
    if isinstance(cost, Mapping):
        symbols = p.index.get_level_values("symbol")
        c = pd.Series([cost.get(str(s), label_cost) for s in symbols], index=p.index, dtype=float)
    else:
        c = pd.Series(float(cost), index=p.index)
    shift = label_cost - c
    # rank by edge above the per-row threshold; the threshold is then 0 for every row
    frame = pd.DataFrame(
        {
            "pred": p["pred"] + shift - (rules.edge_cost_multiple - 1) * c,
            "label": p["label"] + shift,
            "label_end": p["label_end"],
        },
        index=p.index,
    )
    sim = simulate(frame, rules.model_copy(update={"edge_cost_multiple": 1.0}), 0.0, sessions)
    avg = float(sim.trades["ret"].mean()) / BPS if len(sim.trades) else 0.0
    return CostPoint(
        label, len(sim.trades), avg, sharpe_ratio(sim.daily, periods_per_year), compound(sim.daily)
    )


def breakeven(
    predictions: pd.DataFrame,
    rules: TradeRules,
    label_cost: float,
    round_trips_bps: Sequence[float],
    sessions: Sequence[date],
    periods_per_year: int,
    per_symbol: Mapping[str, float] | None = None,
) -> list[CostPoint]:
    """One point per flat round-trip cost (bps), plus the calibrated per-symbol costs if given."""
    points = [
        reprice(predictions, rules, label_cost, bps * BPS, sessions, periods_per_year, f"{bps:g} bps")
        for bps in round_trips_bps
    ]
    if per_symbol:
        points.append(
            reprice(predictions, rules, label_cost, per_symbol, sessions, periods_per_year, "calibrated")
        )
    return points
