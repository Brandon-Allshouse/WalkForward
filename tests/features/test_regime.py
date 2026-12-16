"""Family I on a hand-built panel."""

from __future__ import annotations

import math
import statistics

import pandas as pd
import pytest

from tests.features.test_relative import T1, T2, panel
from walkforward.features import regime


def test_market_values_broadcast() -> None:
    p = panel()
    p["rv_30m"] = p["rv_30m"]
    assert regime.mkt_ret_session(p)[(T1, "AAA")] == pytest.approx(0.004)
    assert regime.mkt_rv_30m(p)[(T2, "AAA")] == pytest.approx(0.1)
    assert math.isnan(regime.mkt_ret_session(panel(with_spy=False))[(T1, "AAA")])


def test_breadth_and_dispersion() -> None:
    p = panel()
    p["ma_dist_20d"] = [0.1, -0.1, 0.2, float("nan"), 0.0]
    assert regime.breadth_session(p)[(T1, "BBB")] == pytest.approx(1.0)  # all three up since the open
    assert regime.breadth_session(p)[(T2, "AAA")] == pytest.approx(0.5)  # 0.01 up, 0.0 not
    assert regime.breadth_ma_20d(p)[(T1, "AAA")] == pytest.approx(2 / 3)
    assert regime.breadth_ma_20d(p)[(T2, "AAA")] == pytest.approx(0.0)  # NaN ignored, 0.0 not above
    assert regime.dispersion_60m(p)[(T1, "AAA")] == pytest.approx(statistics.stdev([0.03, -0.01, 0.01]))
    early = p.loc[[T1]]
    pd.testing.assert_series_equal(regime.breadth_session(early), regime.breadth_session(p).loc[[T1]])
