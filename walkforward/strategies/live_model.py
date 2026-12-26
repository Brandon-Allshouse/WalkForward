"""A registered model traded live (SPEC §6.5, §8.1): features computed from the bars it is given, with
the training code (`features.compute`, shared with `features.store.DatasetBuilder`), so what the model
sees live is what it was trained on.

`prepare` builds, for every symbol in the bars, the minute grid and the feature set's symbol features,
keeps the decision bars (every `grid_minutes`) of point-in-time universe members (symbols the
universe never lists, i.e. the core ETFs, always count), adds the cross-sectional features, and
predicts with the saved model (`experiments/models/<version>/`, or `latest:<config name>`). The model
predicts the label: the forward return net of the dataset's round-trip cost (`label_cost`). Live, the
cost bar is `round_trip_cost_bps` instead, so column `pred` = predicted gross return minus that cost,
and an entry needs `pred > (edge_cost_multiple - 1) x cost`, i.e. a gross edge above k x cost, as in
research's trade rules. `on_bar` trades it like the `model` strategy (`trade_predictions`): best first,
at most `max_positions`, `weight` each, out after the label's horizon, flat by the close.

Only intraday labels (15m, 30m, 60m, close) are supported. Warm-up: the run needs enough sessions of history
for the set's longest lookback (20-day features: 25 sessions).
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pandas as pd
from pydantic import Field

from walkforward.engine.dataview import DataView
from walkforward.features.compute import (
    Membership,
    decision_rows,
    intraday_frame,
    symbol_values,
    with_cross_features,
)
from walkforward.features.registry import FeatureSet, load_feature_set
from walkforward.models.base import Model
from walkforward.models.registry import ModelConfig, load_model, resolve_version
from walkforward.strategies.base import Context, Decision, ParamStrategy, StrategyEnv, StrategyParams
from walkforward.strategies.model_strategy import trade_predictions

BPS = 1e-4
HORIZONS = {"15m": 15, "30m": 30, "60m": 60, "close": None}


class LiveModelParams(StrategyParams):
    model_version: str  # a version folder, or `latest:<model config name>`
    models_dir: Path = Path("experiments/models")
    round_trip_cost_bps: float = Field(default=8.0, gt=0)  # the cost the edge must clear (k x)
    edge_cost_multiple: float = Field(default=2.0, ge=1)
    label_cost_bps: float | None = Field(default=None, gt=0)  # the model's label cost; None: its summary
    max_positions: int = Field(default=10, ge=1)
    weight: float = Field(default=0.03, gt=0, le=0.10)


class LiveModelStrategy(ParamStrategy[LiveModelParams]):
    name = "live_model"
    horizon = "intraday"
    params_model = LiveModelParams
    rebuilt = frozenset({"version", "config", "horizon_minutes", "model", "fset", "label_cost", "cost"})

    def __init__(self, params: LiveModelParams, env: StrategyEnv | None = None) -> None:
        super().__init__(params, env)
        p = self.p
        self.version = resolve_version(p.models_dir, p.model_version)
        folder = p.models_dir / self.version
        self.config = ModelConfig.model_validate_json((folder / "config.json").read_text(encoding="utf-8"))
        if self.config.label not in HORIZONS:
            raise ValueError(f"live_model trades intraday labels only, not {self.config.label!r}")
        self.horizon_minutes = HORIZONS[self.config.label]
        self.model: Model = load_model(folder)
        self.fset: FeatureSet = load_feature_set(self.config.feature_set)
        if p.label_cost_bps is not None:
            self.label_cost = p.label_cost_bps * BPS
        else:
            summary = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
            if "label_cost" not in summary:
                raise ValueError(f"{self.version}: no label_cost in its summary; set label_cost_bps")
            self.label_cost = float(summary["label_cost"])
        self.cost = p.round_trip_cost_bps * BPS
        self.entered: dict[str, pd.Timestamp] = {}

    @property
    def threshold(self) -> float:
        return (self.p.edge_cost_multiple - 1) * self.cost

    def _membership(self, symbols: list[str]) -> Membership | None:
        uni = self.env.universe
        if uni is None or uni.empty:
            return None
        listed = set(uni["symbol"])
        return Membership(uni, {s for s in symbols if s not in listed})

    def features(self, bars: pd.DataFrame) -> pd.DataFrame:
        """The model's feature rows on the decision bars, indexed [timestamp, symbol]."""
        calendar = self.env.calendar
        if calendar is None:
            raise ValueError("live_model needs the market calendar in its environment")
        symbols = sorted(set(bars.index.get_level_values("symbol")))
        members = self._membership(symbols)
        parts = []
        for symbol in symbols:
            one: pd.DataFrame = bars.xs(symbol, level="symbol")  # type: ignore[assignment]
            frame = intraday_frame(one, calendar)
            grid = frame.df
            values = symbol_values(frame, self.fset)
            rows = decision_rows(grid, calendar, self.fset.config.grid_minutes)
            if not len(rows):
                continue
            part = pd.DataFrame({k: v.to_numpy()[rows] for k, v in values.items()}, index=grid.index[rows])
            if members is not None:
                sessions = [date.fromordinal(int(o)) for o in grid["session"].to_numpy()[rows]]
                part = part[[symbol in members.members(d) for d in sessions]]
            part["symbol"] = symbol
            parts.append(part)
        if not parts:
            return pd.DataFrame()
        panel = pd.concat(parts)
        panel.index.name = "timestamp"
        return with_cross_features(panel.set_index("symbol", append=True).sort_index(), self.fset)

    def prepare(self, bars: pd.DataFrame) -> pd.DataFrame:
        """Column `pred`: predicted return net of `round_trip_cost_bps`, on decision bars (NaN elsewhere)."""
        panel = self.features(bars)
        out = pd.Series(float("nan"), index=bars.index)
        if len(panel):
            gross = self.model.predict(panel[self.model.features]) + self.label_cost
            pred = pd.Series(gross - self.cost, index=panel.index)
            out = pred.reindex(bars.index)
        return pd.DataFrame({"pred": out.to_numpy()}, index=bars.index)

    def on_bar(self, ctx: Context, data: DataView) -> Decision:
        p = self.p
        return trade_predictions(
            ctx, data, self.entered, self.threshold, self.horizon_minutes, p.max_positions, p.weight
        )
