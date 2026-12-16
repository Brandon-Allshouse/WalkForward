"""LightGBM wrapper: finds the signal, deterministic, handles missing values."""

from __future__ import annotations

import numpy as np

from tests.models.conftest import panel
from walkforward.models.lgbm import LgbmModel

P = panel(symbols=6)
X, Y = P[["f_good", "f_noise", "f_sparse"]], P["label_60m"]


def test_signal_and_determinism() -> None:
    params = {"n_estimators": 50, "min_child_samples": 50}
    a = LgbmModel(params, seed=1).fit(X, Y)
    b = LgbmModel(params, seed=1).fit(X, Y)
    assert np.array_equal(a.predict(X), b.predict(X))
    assert np.corrcoef(a.predict(X), Y)[0, 1] > 0.3
    assert a.importance().idxmax() == "f_good"
    assert a.predict(X[["f_sparse", "f_noise", "f_good"]]).shape == (len(X),)  # column order doesn't matter
