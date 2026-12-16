"""In-fold preprocessing: statistics come from the training rows only."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from walkforward.models.base import Preprocessor


def test_fit_on_train_apply_to_test() -> None:
    train = pd.DataFrame({"a": [1.0, 2.0, 3.0, np.nan, 100.0], "flat": [5.0] * 5})
    prep = Preprocessor(clip_quantile=0.25).fit(train)
    assert prep.median["a"] == pytest.approx(2.5)
    z = prep.transform(train)
    assert z.shape == (5, 2)
    assert np.all(z[:, 1] == 0)  # no variation: standardized to 0, never divided by zero
    test = pd.DataFrame({"flat": [5.0], "a": [1000.0]})  # columns reordered, an extreme value
    out = prep.transform(test)
    assert out[0, 0] == pytest.approx(z[:, 0].max())  # clipped at the training bound
    missing = prep.transform(pd.DataFrame({"a": [np.nan], "flat": [np.nan]}))
    assert np.isfinite(missing).all()
