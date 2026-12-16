"""In-fold filtering, clustered importance and stability."""

from __future__ import annotations

import math

import pandas as pd
import pytest

from tests.models.conftest import panel
from walkforward.features.selection import (
    clustered_importance,
    feature_clusters,
    importance_stability,
    unstable_features,
    usable_features,
)

P = panel(symbols=4)


def test_usable_features() -> None:
    X = P[["f_good", "f_sparse"]].assign(flat=1.0)
    assert usable_features(X, 0.5) == ["f_good"]
    assert usable_features(X, 0.9) == ["f_good", "f_sparse"]


def test_clusters_group_near_duplicates() -> None:
    clusters = feature_clusters(P[["f_good", "f_twin", "f_noise"]], sample=2000)
    assert clusters["f_good"] == clusters["f_twin"]
    assert clusters["f_noise"] != clusters["f_good"]
    assert feature_clusters(P[["f_good"]]) == {"f_good": 1}
    table = clustered_importance(pd.Series({"f_good": 3.0, "f_twin": 1.0, "f_noise": 1.0}), clusters)
    assert table.iloc[0]["share"] == pytest.approx(0.8)
    assert table.iloc[0]["members"] == "f_good, f_twin"


def test_stability() -> None:
    same = pd.DataFrame([{"a": 3, "b": 2, "c": 1}] * 3)
    assert importance_stability(same) == pytest.approx(1.0)
    flipped = pd.DataFrame([{"a": 3, "b": 2, "c": 1}, {"a": 1, "b": 2, "c": 3}])
    assert importance_stability(flipped) == pytest.approx(-1.0)
    assert math.isnan(importance_stability(same.iloc[:1]))
    wide = pd.DataFrame([{f"f{i}": 10 - i for i in range(10)}, {f"f{i}": i for i in range(10)}])
    assert "f0" in unstable_features(wide)


def test_stability_with_a_single_feature_is_undefined() -> None:
    one = pd.DataFrame([{"a": 1.0}, {"a": 2.0}])
    assert math.isnan(importance_stability(one))
