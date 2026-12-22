"""Range breakout: the event by hand, ranking, causality."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from tests.engine.conftest import CAL, daily
from tests.strategies.conftest import assert_causal
from tests.strategies.test_close_book import D
from walkforward.research.intraday_entry import session_points
from walkforward.strategies.base import ADJ_FACTOR, CLOSE, SESSION_POINT
from walkforward.strategies.range_breakout import RangeBreakout, RangeBreakoutParams


def make(**kw: object) -> RangeBreakout:
    base = {"range_sessions": 6, "quiet_sessions": 2, "volume_base_sessions": 2, "n_per_session": 2}
    return RangeBreakout(RangeBreakoutParams.model_validate({**base, **kw}))


def bars() -> pd.DataFrame:
    """Range of 3 closes, 2 quiet ones, then today: 6 sessions in all."""
    a = daily("A", D[:9], [10.0, 12.0, 11.0, 11.0, 12.0, 13.0, 14.0, 13.0, 13.5])
    a["volume"] = [100.0, 100.0, 100.0, 100.0, 300.0, 800.0, 100.0, 100.0, 100.0]
    a[ADJ_FACTOR] = 1.0
    return session_points(a, CAL)


def test_events_by_hand() -> None:
    b = bars()
    out = make().prepare(b)[b[SESSION_POINT] == CLOSE]
    # D[5]: 13 > max(10, 12, 11) with 11 and 12 inside (touching the top is not above it): a first close above.
    # D[6]: 14 is above too, but D[5] already was.
    assert out["rb_event"].isna().tolist() == [True] * 5 + [False] * 4
    assert out["rb_event"].tolist()[5:] == [1.0, 0.0, 0.0, 0.0]
    assert out["rb_volume"].tolist()[5] == pytest.approx(800 / 200)


def test_signals_are_causal() -> None:
    assert_causal(make, bars(), range(18))


def test_the_most_unusual_volume_comes_first() -> None:
    symbols = np.array(list("ABCD"), dtype=object)
    values = {"rb_event": np.array([1.0, 1.0, 0.0, 1.0]), "rb_volume": np.array([2.0, 5.0, 9.0, 3.0])}
    free = np.ones(4, dtype=bool)
    assert make().pick(symbols, values, free) == ["B", "D"]
    free[1] = False
    assert make().pick(symbols, values, free) == ["D", "A"]
    assert make().pick(symbols, {**values, "rb_event": np.zeros(4)}, free) == []


def test_the_range_must_be_longer_than_its_quiet_part() -> None:
    with pytest.raises(ValueError, match="range_sessions"):
        make(range_sessions=3).prepare(bars())
