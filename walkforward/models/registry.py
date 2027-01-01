"""Model configs, the model factory, and saved model versions (SPEC §6.3, §6.6).

A model config (`configs/models/*.yaml`) names a feature set, a label, a model type and its
parameters, the walk-forward windows and how predictions become trades. Every trained version is
saved under `experiments/models/<version>/` (the fitted model, its out-of-sample predictions and
metrics) and recorded in the experiment registry's `model_versions` table; the live runner (milestone
6) loads models only by registry version.
"""

from __future__ import annotations

import hashlib
import json
import pickle
import re
from datetime import date
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, field_validator

from walkforward.config import StrictModel, WalkForwardConfig, load_config
from walkforward.models.base import Model
from walkforward.models.lgbm import LgbmModel
from walkforward.models.linear import LogisticModel, RidgeModel

MODELS: dict[str, type[Model]] = {"ridge": RidgeModel, "logistic": LogisticModel, "lgbm": LgbmModel}


def build_model(name: str, params: dict[str, Any] | None = None, seed: int = 0) -> Model:
    try:
        cls = MODELS[name]
    except KeyError:
        raise ValueError(f"unknown model {name!r}; known: {sorted(MODELS)}") from None
    return cls(params, seed)


class TradeRules(StrictModel):
    """From predictions to trades (§6.5)."""

    edge_cost_multiple: float = Field(default=2.0, ge=1)  # trade only if predicted gross edge > k x cost
    max_positions: int = Field(default=10, ge=1)
    weight: float = Field(default=0.10, gt=0, le=0.10)  # per position (max position 10%)
    # off: also short predicted losers (research simulation only; the live model strategies trade long,
    # and `wf costs breakeven` re-prices long-only rules)
    long_only: bool = True


class ModelConfig(StrictModel):
    """`configs/models/<name>.yaml`."""

    name: str = Field(pattern=r"^[a-z0-9][a-z0-9_\-]*$")
    description: str = ""
    feature_set: Path
    # 15m30m: scaled exit, half at 15 minutes and half at 30 (labels.forward_returns.BLENDED_LABELS)
    # 15m_traded, 15m_traded_wait: research only, bought and sold in minutes with a trade; 15m_carried is
    # their control (labels.forward_returns.TRADED_HORIZONS)
    label: Literal[
        "15m", "30m", "15m30m", "60m", "close", "1d", "3d", "5d",
        "15m_traded", "15m_traded_wait", "15m_carried",
    ] = "60m"  # fmt: skip
    model: str = "ridge"
    params: dict[str, Any] = Field(default_factory=dict)
    tune: dict[str, list[Any]] = Field(default_factory=dict)  # chosen by purged CV inside each window
    cv_folds: int = Field(default=4, ge=2)
    embargo_minutes: int = Field(default=60, ge=0)
    seed: int = 0
    start: date | None = None  # default: the feature set's start
    end: date | None = None  # default: the research cutoff
    walk_forward: WalkForwardConfig = WalkForwardConfig(train_months=12, test_months=3)
    features: list[str] = Field(default_factory=list)  # subset of the set (default: all)
    drop_families: list[str] = Field(default_factory=list)  # ablation
    max_missing: float = Field(default=0.5, ge=0, le=1)  # in-fold: drop features missing more than this
    trades: TradeRules = TradeRules()
    # ablation: out-of-sample Sharpe decides only when both runs trade at least this often;
    # below it the paired daily IC difference decides (a Sharpe from a handful of trades is noise)
    ablation_min_trades: int = Field(default=100, ge=1)

    @field_validator("feature_set", mode="before")
    @classmethod
    def _posix_path(cls, value: Any) -> Any:
        # a model trained on Windows saved "configs\\features\\x.yaml"; the Linux runner must still find it
        return str(value).replace("\\", "/") if isinstance(value, (str, Path)) else value

    def content_hash(self) -> str:
        payload = json.dumps(self.model_dump(mode="json"), sort_keys=True)
        return hashlib.sha256(payload.encode()).hexdigest()


def load_model_config(path: Path) -> ModelConfig:
    return load_config(path, ModelConfig)


def save_model(model: Model, folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "model.pkl"
    with path.open("wb") as fh:
        pickle.dump(model, fh)
    return path


def load_model(folder: Path) -> Model:
    with (folder / "model.pkl").open("rb") as fh:
        model: Model = pickle.load(fh)  # our own file, written by save_model
    return model


LATEST = "latest:"


def resolve_version(models_dir: Path, spec: str) -> str:
    """A model version folder name; `latest:<config name>` is that config's newest version."""
    if not spec.startswith(LATEST):
        return spec
    name = spec.removeprefix(LATEST)
    pattern = re.compile(rf"^{re.escape(name)}-(\d{{8}}-\d{{6}})-[0-9a-f]{{8}}$")
    found = sorted(
        (m.group(1), d.name)
        for d in models_dir.glob(f"{name}-*")
        if d.is_dir() and (m := pattern.match(d.name))
    )
    if not found:
        raise FileNotFoundError(f"no version of model {name!r} in {models_dir}")
    return found[-1][1]
