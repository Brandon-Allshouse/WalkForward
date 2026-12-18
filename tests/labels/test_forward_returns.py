"""Forward-return labels against hand-computed values."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from tests.features.conftest import SESSIONS, at, frame, price
from walkforward.labels.forward_returns import intraday_labels, round_trip_cost

F = frame(SESSIONS[:2])
GRID = pd.DataFrame({"open": F.adj("open"), "close": F.close, "session": F.session}, index=F.index)


def test_round_trip_cost() -> None:
    assert round_trip_cost(4.0) == pytest.approx(0.0008)
    assert round_trip_cost(4.0, 2.0) == pytest.approx(0.0016)


def test_hand_computed_labels() -> None:
    rows = np.array([at(F, 0, 14), at(F, 0, 374), at(F, 1, 389)])
    out = intraday_labels(GRID, rows, cost=0.001)
    entry = price(0, 14)  # the next bar's open is this bar's close in the synthetic market
    assert out["label_15m"].iloc[0] == pytest.approx(price(0, 29) / entry - 1 - 0.001)
    assert out["label_30m"].iloc[0] == pytest.approx(price(0, 44) / entry - 1 - 0.001)
    assert out["label_60m"].iloc[0] == pytest.approx(price(0, 74) / entry - 1 - 0.001)
    assert out["label_close"].iloc[0] == pytest.approx(price(0, 389) / entry - 1 - 0.001)
    # 15:44 decision: 15 minutes fit exactly, 60 don't (never across the close).
    assert out["label_15m"].iloc[1] == pytest.approx(price(0, 389) / price(0, 374) - 1 - 0.001)
    assert math.isnan(out["label_30m"].iloc[1])  # 30 minutes don't fit either
    assert math.isnan(out["label_60m"].iloc[1])
    # The session's last bar: nothing left to trade.
    assert out.iloc[2][["label_15m", "label_30m", "label_60m", "label_close"]].isna().all()
    # Label end = close of the exit bar.
    assert out["label_end_15m"].iloc[0] == F.index[at(F, 0, 29)] + pd.Timedelta(minutes=1)
    assert pd.isna(out["label_end_60m"].iloc[1])
    assert out["label_end_30m"].iloc[0] == F.index[at(F, 0, 44)] + pd.Timedelta(minutes=1)
    assert list(out.index) == [F.index[r] for r in rows]


def test_daily_labels_hand_computed() -> None:
    from walkforward.labels.forward_returns import daily_labels

    idx = pd.date_range("2027-01-04", periods=6, freq="D", tz="UTC")
    opens = pd.DataFrame({"open": [10.0, 11.0, 12.0, 13.0, 14.0, 15.0]}, index=idx)
    out = daily_labels(opens, cost=0.001, horizons={"1d": 1, "3d": 3})
    # Decided at day 0's close: buy at day 1's open (11), 1-day hold exits at day 2's open (12).
    assert out["label_1d"].iloc[0] == pytest.approx(12 / 11 - 1 - 0.001)
    assert out["label_3d"].iloc[0] == pytest.approx(14 / 11 - 1 - 0.001)
    assert out["label_end_1d"].iloc[0] == idx[2]
    assert math.isnan(out["label_1d"].iloc[4])  # no exit open left
    assert math.isnan(out["label_3d"].iloc[2])
    assert pd.isna(out["label_end_3d"].iloc[3])
    assert len(daily_labels(opens.iloc[:1], 0.0)) == 1
