"""Family J (sector-relative returns) on a hand-built panel."""

from __future__ import annotations

import math

import pandas as pd
import pytest

from walkforward.features import cross_asset as ca

T1, T2 = pd.Timestamp("2027-01-05 15:00", tz="UTC"), pd.Timestamp("2027-01-05 15:15", tz="UTC")
MAPPING = {"AAPL": "XLK", "XLK": "XLK", "JPM": "XLF", "XLF": "XLF"}


def panel() -> pd.DataFrame:
    rows = [
        (T1, "AAPL", 0.030, 0.010, 0.020),
        (T1, "JPM", -0.010, 0.002, 0.010),
        (T1, "ZZZ", 0.005, 0.004, 0.003),  # unmapped: measured against SPY
        (T1, "XLK", 0.010, 0.004, 0.012),
        (T1, "SPY", 0.008, 0.001, 0.006),
        (T2, "AAPL", 0.020, -0.003, 0.025),
        (T2, "JPM", 0.000, 0.001, 0.011),  # XLF has no row at T2
        (T2, "XLK", 0.015, -0.001, 0.010),
        (T2, "SPY", 0.009, 0.000, 0.007),
    ]
    df = pd.DataFrame(rows, columns=["timestamp", "symbol", "ret_60m", "ret_15m", "ret_session"])
    return df.set_index(["timestamp", "symbol"])


def test_hand_computed_vs_sector() -> None:
    p = panel()
    r60 = ca.vs_sector(p, "ret_60m", MAPPING, "SPY")
    assert r60[(T1, "AAPL")] == pytest.approx(0.030 - 0.010)
    assert r60[(T1, "ZZZ")] == pytest.approx(0.005 - 0.008)
    assert r60[(T1, "XLK")] == pytest.approx(0.0)  # an ETF against itself
    assert r60[(T2, "AAPL")] == pytest.approx(0.020 - 0.015)
    assert math.isnan(r60[(T2, "JPM")])  # its sector has no value at that time: missing, not SPY
    r15 = ca.vs_sector(p, "ret_15m", MAPPING, "SPY")
    assert math.isnan(r15[(T1, "JPM")])  # XLF has no row at T1 either
    assert r15[(T2, "AAPL")] == pytest.approx(-0.003 + 0.001)


def test_registered_features_use_the_config_map() -> None:
    p = panel()
    out = ca.ret_session_vs_sector(p)
    market, mapping = ca.sector_map()
    assert market == "SPY"
    assert mapping["AAPL"] == "XLK"
    assert mapping["JPM"] == "XLF"
    assert out[(T1, "AAPL")] == pytest.approx(0.020 - 0.012)
    assert ca.ret_15m_vs_sector(p)[(T2, "AAPL")] == pytest.approx(-0.002)
    assert ca.ret_60m_vs_sector(p)[(T1, "XLK")] == pytest.approx(0.0)


def test_rows_at_one_time_ignore_other_times() -> None:
    """Truncation: dropping later timestamps doesn't change earlier values."""
    p = panel()
    early = p.loc[[T1]]
    for fn in (ca.ret_15m_vs_sector, ca.ret_60m_vs_sector, ca.ret_session_vs_sector):
        pd.testing.assert_series_equal(fn(early), fn(p).loc[[T1]])
