"""Family H on a hand-built panel."""

from __future__ import annotations

import math

import pandas as pd
import pytest

from walkforward.features import relative as rel

T1, T2 = pd.Timestamp("2027-01-05 15:00", tz="UTC"), pd.Timestamp("2027-01-05 15:15", tz="UTC")


def panel(with_spy: bool = True) -> pd.DataFrame:
    rows = [
        (T1, "AAA", 0.03, 0.01, 0.02, -0.05, 2.0, 0.3),
        (T1, "BBB", -0.01, 0.00, 0.01, 0.02, 1.0, 0.1),
        (T1, "SPY", 0.01, 0.005, 0.004, 0.01, 1.5, 0.2),
        (T2, "AAA", 0.02, 0.0, 0.01, 0.00, 0.5, 0.2),
        (T2, "SPY", -0.01, 0.001, 0.0, 0.0, 1.0, 0.1),
    ]
    if not with_spy:
        rows = [r for r in rows if r[1] != "SPY"]
    df = pd.DataFrame(
        rows,
        columns=[
            "timestamp",
            "symbol",
            "ret_60m",
            "ret_15m",
            "ret_session",
            "ret_5d",
            "rel_dvol_tod",
            "rv_30m",
        ],
    )
    return df.set_index(["timestamp", "symbol"])


def test_vs_spy() -> None:
    p = panel()
    assert rel.ret_60m_vs_spy(p)[(T1, "AAA")] == pytest.approx(0.02)
    assert rel.ret_60m_vs_spy(p)[(T2, "AAA")] == pytest.approx(0.03)
    assert rel.ret_15m_vs_spy(p)[(T1, "BBB")] == pytest.approx(-0.005)
    assert rel.ret_session_vs_spy(p)[(T1, "SPY")] == pytest.approx(0.0)
    assert math.isnan(rel.ret_60m_vs_spy(panel(with_spy=False))[(T1, "AAA")])


def test_ranks_are_per_timestamp() -> None:
    p = panel()
    r = rel.rank_ret_60m(p)
    assert r[(T1, "AAA")] == pytest.approx(1.0)
    assert r[(T1, "BBB")] == pytest.approx(1 / 3)
    assert r[(T2, "SPY")] == pytest.approx(0.5)
    assert rel.rank_ret_5d(p)[(T1, "AAA")] == pytest.approx(1 / 3)
    assert rel.rank_ret_session(p)[(T1, "AAA")] == pytest.approx(1.0)
    assert rel.rank_rel_dvol(p)[(T1, "AAA")] == pytest.approx(1.0)
    assert rel.rank_rv_30m(p)[(T1, "BBB")] == pytest.approx(1 / 3)


def test_rows_at_one_time_ignore_other_times() -> None:
    """Truncation: dropping later timestamps doesn't change earlier values."""
    p = panel()
    early = p.loc[[T1]]
    for fn in (rel.ret_60m_vs_spy, rel.rank_ret_60m):
        pd.testing.assert_series_equal(fn(early), fn(p).loc[[T1]])
