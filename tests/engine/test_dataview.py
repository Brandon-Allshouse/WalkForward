"""Tests for the structural lookahead guard."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from tests.engine.conftest import daily, sessions
from walkforward.engine.dataview import BarStore, DataView, LookaheadError

DAYS = sessions(date(2024, 1, 2), 5)


def store() -> BarStore:
    a = daily("A", DAYS, [10.0, 11.0, 12.0, 13.0, 14.0])
    b = daily("B", [DAYS[0], DAYS[2], DAYS[4]], [100.0, 102.0, 104.0])
    return BarStore(pd.concat([a, b]))


def view_at(i: int) -> DataView:
    v = DataView(store())
    v._advance(pd.Timestamp(store().timestamps[i], tz="UTC"))
    return v


def test_history_stops_at_now() -> None:
    v = view_at(2)
    assert v.values("A").tolist() == [10.0, 11.0, 12.0]
    assert v.values("A", n=2).tolist() == [11.0, 12.0]
    assert v.values("A", n=0).tolist() == []
    assert v.values("B").tolist() == [100.0, 102.0]
    h = v.history("A", "open", n=2)
    assert h.tolist() == [11.0, 12.0]
    assert h.index[-1] == v.now
    assert v.session == DAYS[2]


def test_latest_and_current() -> None:
    v = view_at(1)
    b = v.latest("B")
    assert b is not None
    assert b.close == 100.0
    assert v.current("B") is None  # B didn't trade on DAYS[1]
    current = v.current("A")
    assert current is not None
    assert current.close == 11.0


def test_future_access_raises() -> None:
    v = view_at(1)
    future = pd.Timestamp(store().timestamps[3], tz="UTC")
    with pytest.raises(LookaheadError):
        v.at("A", future)
    past = v.at("A", pd.Timestamp(store().timestamps[0], tz="UTC"))
    assert past is not None
    assert past.close == 10.0
    assert v.at("B", pd.Timestamp(store().timestamps[1], tz="UTC")) is None


def test_before_first_bar_nothing_visible() -> None:
    v = DataView(store())
    assert v.values("A").tolist() == []
    assert v.latest("A") is None


def test_frame_and_metadata() -> None:
    v = view_at(4)
    f = v.frame("close", n=2)
    assert list(f.columns) == ["A", "B"]
    assert f["A"].dropna().tolist() == [13.0, 14.0]
    assert v.symbols == ("A", "B")
    assert "close" in v.fields


def test_errors() -> None:
    v = view_at(1)
    with pytest.raises(KeyError, match="symbol"):
        v.values("ZZZ")
    with pytest.raises(KeyError, match="field"):
        v.values("A", "nope")
    with pytest.raises(ValueError, match="non-negative"):
        v.values("A", n=-1)
    with pytest.raises(ValueError, match="backwards"):
        v._advance(pd.Timestamp(store().timestamps[0], tz="UTC"))


def test_store_validation_and_layout() -> None:
    s = store()
    assert len(s) == 8
    assert len(s.timestamps) == 5
    assert [s.symbol_at(r) for r in s.rows_at(0)] == ["A", "B"]
    assert isinstance(s.values["close"], np.ndarray)
    with pytest.raises(ValueError, match="indexed"):
        BarStore(pd.DataFrame({"close": [1.0]}))
    bars = daily("A", DAYS[:1], [1.0])
    with pytest.raises(ValueError, match="duplicate"):
        BarStore(pd.concat([bars, bars]))
    with pytest.raises(ValueError, match="missing columns"):
        BarStore(bars.drop(columns=["vwap"]))
