"""The shared feature code: decision grid, cross features, point-in-time membership."""

from __future__ import annotations

from datetime import date

import pandas as pd

from tests.features.conftest import CAL, SESSIONS, raw_bars
from walkforward.features.compute import Membership, decision_rows, intraday_frame, with_cross_features
from walkforward.features.registry import FeatureSet, FeatureSetConfig


def test_decision_rows_every_15_minutes_with_a_step_left() -> None:
    frame = intraday_frame(raw_bars(SESSIONS[:1]), CAL)
    rows = decision_rows(frame.df, CAL, 15)
    minutes = frame.df["minute"].to_numpy()[rows]
    assert minutes[0] == 14  # the 09:44 bar
    assert minutes[-1] == 374  # 15:44: its 15-minute horizon ends at the close
    assert len(rows) == 25


def test_cross_features_and_helpers() -> None:
    cfg = FeatureSetConfig.model_validate(
        {"name": "t", "kind": "intraday", "start": SESSIONS[0], "features": ["rank_ret_60m"]}
    )
    fset = FeatureSet(cfg)
    ts = pd.Timestamp("2027-01-04 15:00", tz="UTC")
    idx = pd.MultiIndex.from_product([[ts], ["A", "B", "C"]], names=["timestamp", "symbol"])
    panel = pd.DataFrame({"ret_60m": [0.01, 0.03, 0.02]}, index=idx)  # a helper of the rank feature
    out = with_cross_features(panel, fset)
    assert "ret_60m" not in out.columns
    ranks = out["rank_ret_60m"].xs(ts, level="timestamp").astype(float)
    assert ranks["B"] > ranks["C"] > ranks["A"]


def test_membership_is_point_in_time() -> None:
    uni = pd.DataFrame({"effective_date": [date(2027, 1, 1), date(2027, 2, 1)], "symbol": ["A", "B"]})
    m = Membership(uni, {"SPY"})
    assert m.members(date(2026, 12, 31)) == {"SPY"}
    assert m.members(date(2027, 1, 15)) == {"SPY", "A"}
    assert m.members(date(2027, 2, 2)) == {"SPY", "B"}
    assert m.symbols_between(date(2027, 1, 10), date(2027, 2, 10)) == ["A", "B", "SPY"]
