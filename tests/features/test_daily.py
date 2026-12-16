"""Daily features: hand-computed values, cross-sectional ones, and truncation for every daily feature."""

from __future__ import annotations

import math
import statistics
from collections.abc import Sequence
from datetime import date

import numpy as np
import pandas as pd
import pytest

from tests.features.conftest import CAL
from walkforward.data.bars import daily_timestamp
from walkforward.features import daily as dly
from walkforward.features.base import Kind, SymbolFrame, daily_frame
from walkforward.features.registry import features_of
from walkforward.strategies.base import ADJ_FACTOR

DAYS = CAL.sessions(date(2026, 1, 2), date(2027, 6, 30))[:260]


def bars(closes: Sequence[float], opens: Sequence[float] | None = None) -> pd.DataFrame:
    opens = opens or closes
    df = pd.DataFrame(
        {"open": opens, "high": [c * 1.01 for c in closes], "low": [c * 0.99 for c in closes], "close": closes,
         "volume": [1000.0 * (1 + i % 3) for i in range(len(closes))], "vwap": closes,
         "trade_count": 10.0, ADJ_FACTOR: 1.0},
        index=pd.DatetimeIndex([daily_timestamp(d) for d in DAYS[: len(closes)]]),
    )  # fmt: skip
    return df


LINEAR = [100 + i for i in range(260)]
F = SymbolFrame(daily_frame(bars(LINEAR, [c - 0.5 for c in LINEAR])), Kind.DAILY)


def val(fn, i: int, f: SymbolFrame = F) -> float:  # type: ignore[no-untyped-def]
    return float(fn(f).iloc[i])


def test_price_action() -> None:
    assert val(dly.d_ret_1d, 10) == pytest.approx(110 / 109 - 1)
    assert val(dly.d_ret_5d, 10) == pytest.approx(110 / 105 - 1)
    assert val(dly.d_ret_20d, 30) == pytest.approx(130 / 110 - 1)
    assert math.isnan(val(dly.d_ret_20d, 19))
    assert val(dly.d_gap, 10) == pytest.approx(109.5 / 109 - 1)
    assert val(dly.d_intraday, 10) == pytest.approx(110 / 109.5 - 1)
    high, low = 110 * 1.01, 91 * 0.99
    assert val(dly.d_range_pos_20d, 10 + 19 - 19 + 19) == pytest.approx(
        (129 - 110 * 0.99) / (129 * 1.01 - 110 * 0.99)
    )
    assert high > low


def test_trend_and_momentum() -> None:
    assert val(dly.d_ma_dist_50d, 60) == pytest.approx(160 / statistics.mean(range(111, 161)) - 1)
    assert val(dly.d_ma_dist_200d, 210) == pytest.approx(310 / statistics.mean(range(111, 311)) - 1)
    assert val(dly.d_trend_r2_20d, 30) == pytest.approx(1.0)
    assert val(dly.d_breakout_50d, 60) == pytest.approx(160 / 159 - 1)
    assert val(dly.d_rsi_2, 10) == pytest.approx(100.0)
    assert math.isnan(val(dly.d_rsi_2, 1))
    assert val(dly.d_rsi_14, 20) == pytest.approx(100.0)
    assert val(dly.d_mom_accel, 20) == pytest.approx((120 / 115 - 1) - (115 / 110 - 1))


def test_mean_reversion_and_volatility() -> None:
    window = list(range(111, 131))
    assert val(dly.d_z_20d, 30) == pytest.approx((130 - statistics.mean(window)) / statistics.stdev(window))
    assert val(dly.d_z_5d, 30) == pytest.approx((130 - 128) / statistics.stdev(range(126, 131)))
    logs = [math.log((100 + k) / (99 + k)) for k in range(11, 31)]
    assert val(dly.d_rv_20d, 30) == pytest.approx(statistics.stdev(logs))
    assert val(dly.d_vol_ratio, 70) > 0
    assert val(dly.d_parkinson_20d, 30) == pytest.approx(
        math.sqrt(math.log(1.01 / 0.99) ** 2 / (4 * math.log(2)))
    )
    assert val(dly.d_range_today, 30) == pytest.approx(1.0)


def test_volume_and_calendar() -> None:
    dv = [(100 + i) * 1000.0 * (1 + i % 3) for i in range(260)]
    assert val(dly.d_rel_dvol, 30) == pytest.approx(dv[30] / statistics.mean(dv[10:30]))
    assert val(dly.d_log_dvol_20d, 30) == pytest.approx(math.log(statistics.mean(dv[11:31])))
    assert np.isfinite(val(dly.d_vol_price_corr, 40))
    assert val(dly.d_day_of_week, 0) == DAYS[0].weekday()
    jan2 = val(dly.d_month_turn, 0)
    assert jan2 == 1
    assert val(dly.d_month_turn, 8) == 0
    pre = dly.d_pre_holiday(F)
    fridays = [i for i, d in enumerate(DAYS) if d.weekday() == 4]
    assert pre.iloc[fridays[2]] == 1  # a weekend follows
    assert pre.iloc[1] == 0


def panel() -> pd.DataFrame:
    t1, t2 = pd.Timestamp("2027-01-05", tz="UTC"), pd.Timestamp("2027-01-06", tz="UTC")
    rows = [(t1, "AAA", 0.02, 0.05, 0.1, 0.01, 1.2, 0.05), (t1, "SPY", 0.01, 0.02, 0.03, 0.008, 1.0, 0.01),
            (t1, "BBB", -0.01, -0.03, -0.1, 0.02, 0.8, -0.02), (t2, "AAA", 0.0, 0.01, 0.0, 0.01, 1.0, 0.0),
            (t2, "SPY", 0.005, 0.01, 0.0, 0.009, 1.0, 0.0)]  # fmt: skip
    cols = [
        "timestamp",
        "symbol",
        "d_ret_1d",
        "d_ret_5d",
        "d_ret_20d",
        "d_rv_20d",
        "d_rel_dvol",
        "d_ma_dist_50d",
    ]
    return pd.DataFrame(rows, columns=cols).set_index(["timestamp", "symbol"])


def test_cross_sectional() -> None:
    p = panel()
    t1 = p.index[0][0]
    assert dly.d_ret_1d_vs_spy(p)[(t1, "AAA")] == pytest.approx(0.01)
    assert dly.d_ret_5d_vs_spy(p)[(t1, "BBB")] == pytest.approx(-0.05)
    assert dly.d_rank_ret_1d(p)[(t1, "AAA")] == pytest.approx(1.0)
    assert dly.d_rank_ret_5d(p)[(t1, "BBB")] == pytest.approx(1 / 3)
    assert dly.d_rank_ret_20d(p)[(t1, "AAA")] == pytest.approx(1.0)
    assert dly.d_rank_rv_20d(p)[(t1, "BBB")] == pytest.approx(1.0)
    assert dly.d_rank_rel_dvol(p)[(t1, "AAA")] == pytest.approx(1.0)
    assert dly.d_mkt_ret_5d(p)[(t1, "BBB")] == pytest.approx(0.02)
    assert dly.d_mkt_rv_20d(p)[(t1, "AAA")] == pytest.approx(0.008)
    assert dly.d_breadth_ma50(p)[(t1, "AAA")] == pytest.approx(2 / 3)
    assert dly.d_dispersion_1d(p)[(t1, "AAA")] == pytest.approx(statistics.stdev([0.02, 0.01, -0.01]))
    no_spy = p.drop(index="SPY", level="symbol")
    assert math.isnan(dly.d_mkt_rv_20d(no_spy).iloc[0])


DAILY = [f for f in features_of(Kind.DAILY) if f.symbol_fn is not None]


@pytest.mark.parametrize("feature", DAILY, ids=lambda f: f.name)
def test_no_lookahead_truncation(feature) -> None:  # type: ignore[no-untyped-def]
    rng = np.random.default_rng(5)
    closes = list(50 * np.cumprod(1 + rng.normal(0, 0.015, 260)))
    opens = [c * (1 + rng.normal(0, 0.003)) for c in closes]
    full_bars = bars(closes, opens)
    full = feature.symbol_fn(SymbolFrame(daily_frame(full_bars), Kind.DAILY))
    for cut in (230, 255):
        part = feature.symbol_fn(SymbolFrame(daily_frame(full_bars.iloc[:cut]), Kind.DAILY))
        assert np.allclose(part.to_numpy(float), full.iloc[:cut].to_numpy(float), equal_nan=True), (
            feature.name
        )
        assert part.notna().any()
