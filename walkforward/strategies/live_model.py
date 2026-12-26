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

If today's code computes other features than at the model's training (`features/check.py`), it opens
nothing and says why in `problem`; the runner sends that as an alert.

Only intraday labels (15m, 30m, 60m, close) are supported. Warm-up: the run needs enough sessions of history
for the set's longest lookback (20-day features: 25 sessions).
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import pandas as pd
from pydantic import Field

from walkforward.engine.dataview import DataView
from walkforward.features import check
from walkforward.features.compute import Membership, live_panel
from walkforward.features.registry import FeatureSet, load_feature_set
from walkforward.models.base import Model
from walkforward.models.registry import ModelConfig, load_model, resolve_version
from walkforward.strategies.base import Context, Decision, ParamStrategy, StrategyEnv, StrategyParams
from walkforward.strategies.model_strategy import trade_predictions

BPS = 1e-4
HORIZONS = {"15m": 15, "30m": 30, "60m": 60, "close": None}


log = logging.getLogger(__name__)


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
    rebuilt = frozenset(
        {"version", "config", "horizon_minutes", "model", "fset", "label_cost", "cost", "problem"}
    )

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
        summary: dict[str, Any] | None = None  # damaged or missing: like a failed check, as exits must go on
        try:
            summary = dict(json.loads((folder / "summary.json").read_text(encoding="utf-8")))
            differs = check.problem(folder, summary.get("feature_set_hash"), self.fset, self.model.features)
        except (OSError, ValueError, TypeError) as exc:
            differs = f"its summary.json can't be read ({type(exc).__name__}: {exc})"
        self.problem = f"{self.version}: {differs}" if differs else ""
        if self.problem:  # a backtest has no alerts
            log.warning("no new positions: %s", self.problem)
        if p.label_cost_bps is not None:
            self.label_cost = p.label_cost_bps * BPS
        elif summary is None:
            self.label_cost = float("nan")  # nothing is predicted
        else:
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
        return live_panel(bars, self.fset, calendar, self._membership(symbols))

    def prepare(self, bars: pd.DataFrame) -> pd.DataFrame:
        """Column `pred`: predicted return net of `round_trip_cost_bps`, on decision bars (NaN elsewhere).
        None at all if the features aren't those of the training (`problem`): nothing is opened then, and
        exits, which need no prediction, go on."""
        out = pd.Series(float("nan"), index=bars.index)
        panel = pd.DataFrame() if self.problem else self.features(bars)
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
