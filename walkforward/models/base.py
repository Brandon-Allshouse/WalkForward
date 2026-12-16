"""Model interface and in-fold preprocessing (SPEC §6.3).

Every statistic a model uses to prepare its inputs (medians for missing values, clipping bounds,
means and standard deviations) is fitted on the training fold only and reused unchanged on the
test fold: no statistics of the whole dataset ever reach a model (§6.2).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

import numpy as np
import pandas as pd


class Preprocessor:
    """Median-impute, clip at the training quantiles, standardize (all fitted on training rows)."""

    def __init__(self, clip_quantile: float = 0.01) -> None:
        self.clip_quantile = clip_quantile
        self.columns: list[str] = []

    def fit(self, X: pd.DataFrame) -> Preprocessor:
        self.columns = list(X.columns)
        q = self.clip_quantile
        self.median = X.median()
        self.lower = X.quantile(q)
        self.upper = X.quantile(1 - q)
        clipped = X.fillna(self.median).clip(self.lower, self.upper, axis=1)
        self.mean = clipped.mean()
        self.std = clipped.std().replace(0, 1.0).fillna(1.0)
        return self

    def transform(self, X: pd.DataFrame) -> np.ndarray:
        X = X[self.columns]
        z = (X.fillna(self.median).clip(self.lower, self.upper, axis=1) - self.mean) / self.std
        return z.fillna(0.0).to_numpy(dtype=float)


class Model(ABC):
    """Fit on a training fold, predict on unseen rows. Deterministic for a given seed."""

    name: str = "model"

    def __init__(self, params: dict[str, Any] | None = None, seed: int = 0) -> None:
        self.params = dict(params or {})
        self.seed = seed
        self.features: list[str] = []

    @abstractmethod
    def fit(self, X: pd.DataFrame, y: pd.Series) -> Model: ...

    @abstractmethod
    def predict(self, X: pd.DataFrame) -> np.ndarray: ...

    @abstractmethod
    def importance(self) -> pd.Series:
        """Per-feature importance from the fitted model (absolute, comparable within one model)."""
