"""Ridge and logistic models find a planted signal; deterministic."""

from __future__ import annotations

import numpy as np
import pytest

from tests.models.conftest import panel
from walkforward.models import linear
from walkforward.models.linear import LogisticModel, RidgeModel

P = panel(symbols=6)
X, Y = P[["f_good", "f_noise"]], P["label_60m"]


def test_ridge_recovers_the_signal() -> None:
    m = RidgeModel({"alpha": 1.0}).fit(X, Y)
    coef = m.coefficients()
    assert coef["f_good"] > 10 * abs(coef["f_noise"])
    assert np.corrcoef(m.predict(X), Y)[0, 1] > 0.3
    assert m.importance().idxmax() == "f_good"
    again = RidgeModel({"alpha": 1.0}).fit(X, Y)
    assert np.array_equal(m.predict(X), again.predict(X))


def test_logistic_predicts_direction() -> None:
    m = LogisticModel({"C": 1.0}, seed=3).fit(X, Y)
    p = m.predict(X)
    assert np.corrcoef(p, P["f_good"])[0, 1] > 0.9
    assert m.importance().idxmax() == "f_good"
    assert m.scale > 0


@pytest.mark.parametrize("has_alpha", [True, False])
def test_logistic_strength_for_either_sklearn(monkeypatch: pytest.MonkeyPatch, has_alpha: bool) -> None:
    # scikit-learn >= 1.10 takes alpha = 1 / C; older versions take C (the lockfile has both)
    monkeypatch.setattr(linear, "_HAS_ALPHA", has_alpha)
    assert linear._strength(0.01) == ({"alpha": 100.0} if has_alpha else {"C": 0.01})
