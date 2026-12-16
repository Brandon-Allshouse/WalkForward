"""LightGBM models (SPEC §6.3): only used once linear models show real signal.

Deterministic: fixed seed, `deterministic=True`, single thread for bit-for-bit reproducibility.
Missing values are handled natively by the trees, so inputs are not imputed or scaled.
"""

from __future__ import annotations

import lightgbm as lgb
import numpy as np
import pandas as pd

from walkforward.models.base import Model

DEFAULTS = {
    "n_estimators": 300,
    "learning_rate": 0.03,
    "num_leaves": 15,
    "min_child_samples": 500,  # large leaves: noisy targets
    "subsample": 0.8,
    "subsample_freq": 1,
    "colsample_bytree": 0.8,
    "reg_lambda": 10.0,
}


class LgbmModel(Model):
    name = "lgbm"

    def fit(self, X: pd.DataFrame, y: pd.Series) -> LgbmModel:
        self.features = list(X.columns)
        params = {**DEFAULTS, **self.params}
        self.model = lgb.LGBMRegressor(
            **params, random_state=self.seed, deterministic=True, force_row_wise=True, n_jobs=1, verbose=-1
        )
        self.model.fit(X.to_numpy(dtype=np.float32), y.to_numpy(dtype=float))
        return self

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        out = np.asarray(self.model.predict(X[self.features].to_numpy(dtype=np.float32)), dtype=float)
        return out

    def importance(self) -> pd.Series:
        gain = self.model.booster_.feature_importance(importance_type="gain")
        return pd.Series(gain, index=self.features, dtype=float)
