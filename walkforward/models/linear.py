"""Regularized linear and logistic models (SPEC §6.3), the first model family to try.

`ridge` regresses the net forward return; `logistic` classifies whether it is positive and
predicts `P(up) - 0.5` scaled by the training labels' mean absolute return, so both predict a
return-like number usable with the same cost threshold.
"""

from __future__ import annotations

import inspect
from typing import Any

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression, Ridge

from walkforward.models.base import Model, Preprocessor

# scikit-learn 1.10 replaced LogisticRegression's C with alpha = 1 / C (C is deprecated there); the
# lockfile resolves 1.9 on Python 3.11 and 1.10 on newer Pythons, so pass whichever this one takes.
_HAS_ALPHA = "alpha" in inspect.signature(LogisticRegression).parameters


def _strength(c: float) -> dict[str, float]:
    return {"alpha": 1 / c} if _HAS_ALPHA else {"C": c}


class RidgeModel(Model):
    name = "ridge"

    def fit(self, X: pd.DataFrame, y: pd.Series) -> RidgeModel:
        self.features = list(X.columns)
        self.prep = Preprocessor(self.params.get("clip_quantile", 0.01)).fit(X)
        self.model = Ridge(alpha=float(self.params.get("alpha", 100.0)))
        self.model.fit(self.prep.transform(X), y.to_numpy(dtype=float))
        return self

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        out: np.ndarray = self.model.predict(self.prep.transform(X))
        return out

    def importance(self) -> pd.Series:
        return pd.Series(np.abs(self.model.coef_), index=self.features)

    def coefficients(self) -> pd.Series:
        return pd.Series(self.model.coef_, index=self.features)


class LogisticModel(Model):
    name = "logistic"

    def fit(self, X: pd.DataFrame, y: pd.Series) -> LogisticModel:
        self.features = list(X.columns)
        self.prep = Preprocessor(self.params.get("clip_quantile", 0.01)).fit(X)
        c: Any = float(self.params.get("C", 0.01))  # inverse regularization strength, as in older sklearn
        self.model = LogisticRegression(**_strength(c), max_iter=500, random_state=self.seed)
        target = (y.to_numpy(dtype=float) > 0).astype(int)
        self.model.fit(self.prep.transform(X), target)
        self.scale = float(np.nanmean(np.abs(y.to_numpy(dtype=float)))) * 2
        return self

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        p_up = self.model.predict_proba(self.prep.transform(X))[:, 1]
        out: np.ndarray = (p_up - 0.5) * self.scale
        return out

    def importance(self) -> pd.Series:
        return pd.Series(np.abs(self.model.coef_[0]), index=self.features)
