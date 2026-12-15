"""Overnight drift: buy near the close, sell at the next open; the overnight/intraday split."""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from tests.engine.conftest import CAL, daily, minutes, sessions
from walkforward.config import PortfolioConfig
from walkforward.engine.backtest import Backtest
from walkforward.strategies.base import StrategyEnv
from walkforward.strategies.overnight import OvernightDrift, OvernightParams, decompose_returns

D = sessions(date(2024, 1, 2), 3)
NY = "America/New_York"


def hhmm(t: pd.Timestamp) -> str:
    return t.tz_convert(NY).strftime("%Y-%m-%d %H:%M")


def test_round_trip_close_to_open() -> None:
    bars = pd.concat([minutes(s, d, 100.0) for d in D for s in ("A", "B")])
    s = OvernightDrift(OvernightParams(), StrategyEnv(symbols=("A", "B"), calendar=CAL))
    r = Backtest(s, bars, portfolio=PortfolioConfig()).run()
    a = [f for f in r.portfolio.fills if f.symbol == "A"]
    assert [hhmm(f.timestamp) for f in a] == [
        "2024-01-02 15:59",  # decided on 15:58, filled at the last bar's open
        "2024-01-03 09:30",  # sold on the 15:59 bar, for the next session's open
        "2024-01-03 15:59",
        "2024-01-04 09:30",
        "2024-01-04 15:59",
    ]
    assert a[0].quantity == 100  # 10% (the cap) of $100k at $100
    assert r.forced_exits.empty


def test_weights() -> None:
    env = StrategyEnv(symbols=("A", "B", "C", "D", "E", "F", "G", "H", "I", "J", "K", "L"))
    s = OvernightDrift(OvernightParams(), env)
    assert s.weight(None) == pytest.approx(1 / 12)  # type: ignore[arg-type]
    assert OvernightDrift(OvernightParams(weight=0.05)).weight(None) == 0.05  # type: ignore[arg-type]
    few = OvernightDrift(OvernightParams(), StrategyEnv(symbols=("A",), max_position_fraction=0.1))
    assert few.weight(None) == 0.1  # type: ignore[arg-type]


def test_missed_last_bar_sells_next_session() -> None:
    day0 = minutes("A", D[0], 100.0)
    day0 = day0.iloc[:-1]  # no 15:59 bar: the sell can't be sent on the last bar
    bars = pd.concat([day0, minutes("A", D[1], 100.0)])
    s = OvernightDrift(OvernightParams(), StrategyEnv(symbols=("A",), calendar=CAL))
    r = Backtest(s, bars).run()
    times = [hhmm(f.timestamp) for f in r.portfolio.fills]
    # Known edge case: the entry sent at 15:58 has no later bar that session, so it fills at the next
    # open; the strategy then sees a position from an earlier session and exits on the next bar.
    assert times[:2] == ["2024-01-03 09:30", "2024-01-03 09:31"]


def test_needs_intraday_bars() -> None:
    with pytest.raises(ValueError, match="intraday"):
        OvernightDrift(OvernightParams()).prepare(daily("A", D, [1.0, 1.0, 1.0]))


def test_decompose_returns_by_hand() -> None:
    idx = pd.MultiIndex.from_product(
        [pd.DatetimeIndex(["2024-01-02", "2024-01-03", "2024-01-04"], tz="UTC"), ["SPY"]],
        names=["timestamp", "symbol"],
    )
    bars = pd.DataFrame({"open": [100.0, 102.0, 99.0], "close": [101.0, 100.0, 103.0]}, index=idx)
    out = decompose_returns(bars)
    assert out["overnight"].tolist() == pytest.approx([1.0, 102 / 101, 102 / 101 * 99 / 100])
    assert out["intraday"].tolist() == pytest.approx([1.01, 1.01 * 100 / 102, 1.01 * 100 / 102 * 103 / 99])
    assert out["total"].iloc[-1] == pytest.approx(103 / 100)  # overnight x intraday = close to close
