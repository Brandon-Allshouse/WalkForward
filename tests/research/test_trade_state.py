"""Trade-state diagnostics: Hurst by hand, windows, states from earlier exits only, the control."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from walkforward.research.trade_state import (
    hurst,
    hurst_states,
    net_bps,
    per_year,
    previous_winner,
    state_table,
    trade_x,
    welch_t,
    window_hurst,
)

T0 = pd.Timestamp("2024-01-02 14:30", tz="UTC")


def ts(i: int) -> pd.Timestamp:
    return T0 + pd.Timedelta(minutes=i)


def test_hurst_by_hand() -> None:
    assert hurst(np.array([0.0, 1, 2, 3])) == pytest.approx(1.0)  # K(1)=1, K(2)=2
    assert hurst(np.array([0.0, 3, 1, 2])) == 0.0  # K(1)=2, K(2)=1: slope -1, clipped
    assert hurst(np.array([0.0, 1, 0, 1, 0, 1])) == pytest.approx(0.0)  # K(1)=K(3)=1; K(2)=0 skipped
    assert math.isnan(hurst(np.array([0.0, 1, 0, 1])))  # one usable lag
    assert math.isnan(hurst(np.array([1.0, 2, 3])))  # tau_max 1
    walk = np.cumsum(np.random.default_rng(0).normal(size=2000))
    assert 0.35 < hurst(walk) < 0.65  # a random walk: about 0.5


def test_window_hurst_averages_ohlc() -> None:
    w = pd.DataFrame(
        {"open": [0.0, 1, 2, 3], "high": [0.0, 3, 1, 2], "low": [1.0, 1, 1, 1], "close": [0.0, 1, 2, 3]}
    )
    assert window_hurst(w) == pytest.approx((1 + 0 + 1) / 3)  # flat low: undefined, left out
    assert math.isnan(window_hurst(w.assign(open=1.0, high=1.0, close=1.0)))


def bars(prices: list[float], symbol: str = "X") -> pd.DataFrame:
    idx = pd.MultiIndex.from_arrays([[ts(i) for i in range(len(prices))], [symbol] * len(prices)])
    idx = idx.set_names(["timestamp", "symbol"])
    p = np.asarray(prices)
    return pd.DataFrame({"open": p, "high": p + 0.5, "low": p - 0.5, "close": p}, index=idx)


def trade(entry: int, exit_: int, pnl: float = 1.0, symbol: str = "X") -> dict[str, object]:
    return {
        "symbol": symbol,
        "entry_time": ts(entry),
        "exit_time": ts(exit_),
        "pnl": pnl,
        "costs": 0.5,
        "quantity": 10.0,
        "entry_price": 100.0,
    }


def test_trade_x_windows() -> None:
    prices = [100.0 + (i % 3) for i in range(20)] + [100.0 + i for i in range(20)]
    b = bars(prices)
    trades = pd.DataFrame([trade(24, 27), trade(2, 5), trade(30, 31), trade(5, 99)])
    out = trade_x(trades, b, nmin=4)
    # trade 0: bars 24..27 (N=4, trending), pre-window bars 20..23 (also trending)
    assert out.loc[0, "n_bars"] == 4
    assert bool(out.loc[0, "valid"])
    assert out.loc[0, "h_in"] == pytest.approx(window_hurst(b.iloc[24:28]))
    assert out.loc[0, "x"] == pytest.approx(window_hurst(b.iloc[24:28]) - window_hurst(b.iloc[20:24]))
    assert not out.loc[1, "valid"]  # needs bars -2..1 before it: no history
    assert out.loc[2, "n_bars"] == 2
    assert not out.loc[2, "valid"]
    assert pd.isna(out.loc[3, "n_bars"])  # exit bar not in the data


def test_hurst_states_by_hand() -> None:
    # X of four earlier trades: 0.1, 0.3, 0.25, 0.4 (exits at minutes 10, 20, 30, 40)
    trades = pd.DataFrame(
        [trade(5, 10), trade(15, 20), trade(25, 30), trade(35, 40), trade(41, 50), trade(35, 45)]
    )
    x = pd.Series([0.1, 0.3, 0.25, 0.4, 0.0, 0.0])
    valid = pd.Series([True, True, True, True, True, False])
    st = hurst_states(trades, x, valid)
    assert list(st.iloc[:2]) == ["UNKNOWN", "UNKNOWN"]
    assert st.iloc[2] == "ABOVE_UP"  # X_j = 0.3 >= mean(0.1, 0.3) and >= 0.1
    assert st.iloc[3] == "ABOVE_DOWN"  # X_j = 0.25 >= mean(0.1, 0.3, 0.25), < 0.3
    assert st.iloc[4] == "ABOVE_UP"  # X_j = 0.4 >= mean 0.2625 and >= 0.25
    # entry at minute 35: trade 3 (exit 40) is not done yet -> state from trades 0..2 (same as trade 3)
    assert st.iloc[5] == st.iloc[3]


def test_hurst_states_ignore_overlapping_and_other_symbols() -> None:
    trades = pd.DataFrame(
        [trade(0, 10), trade(5, 20), trade(8, 30), trade(31, 40), trade(31, 40, symbol="Y")]
    )
    x = pd.Series([0.1, 0.5, 0.2, 0.0, 0.0])
    valid = pd.Series([True] * 5)
    st = hurst_states(trades, x, valid)
    assert st.iloc[2] == "UNKNOWN"  # entry at 8: nothing has exited yet
    assert st.iloc[3] == "BELOW_DOWN"  # last exits: 0.5 (exit 20) then 0.2 (exit 30): mean 0.267
    assert st.iloc[4] == "UNKNOWN"  # Y has no history of its own


def test_states_are_causal_under_truncation() -> None:
    rng = np.random.default_rng(1)
    rows = [trade(10 * k, 10 * k + int(rng.integers(1, 15))) for k in range(30)]
    trades = pd.DataFrame(rows)
    x = pd.Series(rng.normal(size=30))
    valid = pd.Series(rng.random(30) > 0.2)
    full = hurst_states(trades, x, valid)
    for cut in (5, 12, 29):
        part = hurst_states(trades.iloc[:cut], x.iloc[:cut], valid.iloc[:cut])
        pd.testing.assert_series_equal(part, full.iloc[:cut])


def test_previous_winner_control() -> None:
    trades = pd.DataFrame([trade(0, 10, 5.0), trade(11, 20, -1.0), trade(15, 25), trade(21, 30)])
    pw = previous_winner(trades)
    assert list(pw) == ["UNKNOWN", "WIN", "WIN", "LOSS"]


def test_net_bps_and_tables() -> None:
    trades = pd.DataFrame([trade(0, 1, 10.0), trade(2, 3, -20.0), trade(4, 5, 30.0)])
    b1, b2 = net_bps(trades), net_bps(trades, 2.0)
    assert list(b1) == pytest.approx([100.0, -200.0, 300.0])  # $10 on $1,000 = 100 bps
    assert list(b2) == pytest.approx([95.0, -205.0, 295.0])  # costs ($0.50) paid once more
    state = pd.Series(["A", "B", "A"])
    table = state_table(state, b1, b2)
    assert table.loc["A", "trades"] == 2
    assert table.loc["A", "bps_1x"] == pytest.approx(200.0)
    assert table.loc["ALL", "bps_2x"] == pytest.approx(185.0 / 3)
    assert pd.isna(table.loc["A", "t_1x_vs_rest"])  # one trade on the other side
    years = per_year(trades, pd.Series([True, False, True]), b1)
    assert years.loc[2024, "taken"] == 2
    assert years.loc[2024, "skipped_bps"] == -200.0
    assert pd.isna(per_year(trades, pd.Series([True] * 3), b1).loc[2024, "skipped_bps"])


def test_welch_t_by_hand() -> None:
    a, b = [1.0, 2.0, 3.0], [0.0, 0.0, 1.0, 1.0]
    se = math.sqrt(1.0 / 3 + (1 / 3) / 4)
    assert welch_t(a, b) == pytest.approx((2.0 - 0.5) / se)
    assert math.isnan(welch_t([1.0], b))
    assert math.isnan(welch_t([1.0, 1.0], [2.0, 2.0]))
