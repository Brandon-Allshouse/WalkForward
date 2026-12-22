"""Short-term momentum: signals by hand, the double sort, causality."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from tests.engine.conftest import CAL, daily
from tests.strategies.conftest import assert_causal
from tests.strategies.test_close_book import D
from walkforward.research.intraday_entry import session_points
from walkforward.strategies.base import ADJ_FACTOR, CLOSE, SESSION_POINT
from walkforward.strategies.short_term_momentum import ShortTermMomentum, ShortTermMomentumParams


def make(**kw: object) -> ShortTermMomentum:
    return ShortTermMomentum(
        ShortTermMomentumParams.model_validate(
            {"formation_sessions": 2, "volume_base_sessions": 4, "n_per_session": 1, **kw}
        )
    )


def bars() -> pd.DataFrame:
    a = daily("A", D[:6], [100.0, 100.0, 100.0, 55.0, 60.0, 66.0])
    a["volume"] = [100.0, 100.0, 100.0, 200.0, 600.0, 1000.0]
    a[ADJ_FACTOR] = [0.5, 0.5, 0.5, 1.0, 1.0, 1.0]  # 2:1 split on D[3]
    b = daily("B", D[:6], [10.0, 11.0, 12.0, 13.0, 14.0, 15.0])
    b[ADJ_FACTOR] = 1.0
    return session_points(pd.concat([a, b]).sort_index(), CAL)


def test_signals_by_hand() -> None:
    b = bars()
    out = make().prepare(b)[b[SESSION_POINT] == CLOSE]
    a = out.xs("A", level="symbol")
    # adjusted closes 50, 50, 50, 55, 60, 66; adjusted volumes 200, 200, 200, 200, 600, 1000
    assert a["stm_return"].tolist()[2:] == pytest.approx([0.0, 0.10, 0.20, 0.20])
    assert a["stm_turnover"].isna().tolist() == [True] * 3 + [False] * 3  # a full base is needed
    assert a["stm_turnover"].tolist()[3:] == pytest.approx([1.0, 400 / 300, 800 / 500])
    assert out.xs("B", level="symbol")["stm_turnover"].tolist()[3:] == pytest.approx([1.0] * 3)


def test_signals_are_causal() -> None:
    assert_causal(make, bars(), range(12))


def test_picks_the_most_active_of_the_winners() -> None:
    symbols = np.array(list("ABCDEFGHIJ"), dtype=object)
    ret = np.array([0.5, 0.4, 0.3, 0.2, 0.1, 0, -0.1, -0.2, -0.3, -0.4])
    turnover = np.array([1.0, 2.0, 1.5, 9.0, 9, 9, 9, 9, 9, 9])  # D and later are not winners
    values = {"stm_return": ret, "stm_turnover": turnover}
    s = make(winner_fraction=0.3, n_per_session=2)
    free = np.ones(10, dtype=bool)
    assert s.pick(symbols, values, free) == ["B", "C"]
    free[1] = False  # B is in the book: the next one of the same winners, never a name from outside
    assert s.pick(symbols, values, free) == ["C", "A"]
    assert s.pick(symbols[:2], {k: v[:2] for k, v in values.items()}, free[:2]) == []
