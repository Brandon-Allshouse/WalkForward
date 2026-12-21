"""Scaled-exit (blended) labels: hand-computed values and no information past the last exit."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from tests.features.conftest import SESSIONS, at, frame, price
from walkforward.labels.forward_returns import blend_labels, intraday_labels

F = frame(SESSIONS[:2])
GRID = pd.DataFrame({"open": F.adj("open"), "close": F.close, "session": F.session}, index=F.index)
HORIZONS = {"15m": 15, "30m": 30}


def test_hand_computed_blend() -> None:
    rows = np.array([at(F, 0, 14), at(F, 0, 374)])
    out = blend_labels(intraday_labels(GRID, rows, cost=0.001, horizons=HORIZONS), "15m30m")
    entry = F.adj("open").iloc[at(F, 0, 15)]
    half_15 = price(0, 29) / entry - 1 - 0.001
    half_30 = price(0, 44) / entry - 1 - 0.001
    assert out["label_15m30m"].iloc[0] == pytest.approx((half_15 + half_30) / 2)
    assert out["label_end_15m30m"].iloc[0] == F.index[at(F, 0, 44)] + pd.Timedelta(minutes=1)
    # 15 minutes fit before the close but 30 don't: the whole blend is missing, not half of it
    assert math.isnan(out["label_15m30m"].iloc[1])
    assert pd.isna(out["label_end_15m30m"].iloc[1])


def test_blend_uses_no_bar_after_the_last_exit() -> None:
    row = at(F, 0, 100)
    full = blend_labels(intraday_labels(GRID, np.array([row]), 0.001, HORIZONS), "15m30m")
    cut = GRID.iloc[: row + 31]  # ends with the 30-minute exit bar
    truncated = blend_labels(intraday_labels(cut, np.array([row]), 0.001, HORIZONS), "15m30m")
    assert truncated["label_15m30m"].iloc[0] == pytest.approx(full["label_15m30m"].iloc[0])
    short = GRID.iloc[: row + 30]  # one bar short of the exit: no label rather than a partial one
    missing = blend_labels(intraday_labels(short, np.array([row]), 0.001, HORIZONS), "15m30m")
    assert math.isnan(missing["label_15m30m"].iloc[0])
