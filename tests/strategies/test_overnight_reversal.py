"""The overnight-intraday tug of war: trailing overnight ranks, auction entry, exit at the close."""

from __future__ import annotations

from datetime import date
from typing import Any

import numpy as np
import pandas as pd
import pytest

from tests.engine.conftest import CAL, daily, minutes, sessions
from walkforward.config import CostConfig, PortfolioConfig
from walkforward.engine.backtest import Backtest
from walkforward.engine.costs import DefaultCostModel
from walkforward.research.intraday_entry import session_points
from walkforward.strategies.base import ADJ_FACTOR, SESSION_POINT, StrategyEnv
from walkforward.strategies.overnight_reversal import (
    OvernightReversal,
    OvernightReversalParams,
    extremes,
    trailing_overnight,
)

D = sessions(date(2024, 1, 2), 5)
NY = "America/New_York"
# Per symbol: (opens, closes). Overnight log returns on D[1], D[2]:
# A: 98/100, 97/99 (weakest); B: 0, 0; C: 102/100, 104/101 (strongest)
PRICES = {
    "A": ([100.0, 98.0, 97.0, 96.0, 95.0], [100.0, 99.0, 98.0, 97.0, 96.0]),
    "B": ([100.0, 100.0, 100.0, 100.0, 100.0], [100.0, 100.0, 100.0, 100.0, 100.0]),
    "C": ([100.0, 102.0, 104.0, 106.0, 108.0], [100.0, 101.0, 103.0, 105.0, 107.0]),
}


def points(prices: dict[str, Any] = PRICES) -> pd.DataFrame:
    d = pd.concat([daily(s, D, o, c) for s, (o, c) in prices.items()]).sort_index()
    d[ADJ_FACTOR] = 1.0
    return session_points(d, CAL)


def env(short: bool = False, symbols: tuple[str, ...] = ("A", "B", "C")) -> StrategyEnv:
    ranks = range(1, len(symbols) + 1)
    uni = pd.DataFrame({"effective_date": D[0], "rank": ranks, "symbol": list(symbols)})
    return StrategyEnv(calendar=CAL, universe=uni, shorting_enabled=short)


def run(bars: pd.DataFrame, short: bool = False) -> Any:
    p = OvernightReversalParams(lookback_sessions=2, n_side=1, gross=0.5, allow_short=short)
    s = OvernightReversal(p, env(short))
    pcfg = PortfolioConfig(max_position_fraction=0.5, shorting_enabled=short)
    costs = DefaultCostModel(CostConfig(half_spread_bps=4.0))
    return Backtest(s, bars, portfolio=pcfg, cost_model=costs).run()


def rows(result: Any) -> list[tuple[str, str, str, float, float]]:
    return [
        (
            f.timestamp.tz_convert(NY).strftime("%m-%d %H:%M"),
            f.symbol,
            f.side.value,
            f.quantity,
            f.reference_price,
        )
        for f in result.portfolio.fills
    ]


def test_trailing_overnight_by_hand() -> None:
    b = points()
    s = trailing_overnight(b, 2)
    assert s[b[SESSION_POINT] == 0.0].isna().all()  # only close bars carry the signal
    a = s.xs("A", level="symbol").dropna().to_numpy()
    want = [np.log(98 / 100) + np.log(97 / 99), np.log(97 / 99) + np.log(96 / 98)]
    assert a[:2] == pytest.approx(want)
    assert len(a) == 3  # D[2], D[3], D[4]: two overnight returns need three sessions
    # a 2:1 split before D[2]'s open: raw prices halve, the factor undoes it
    split = points({"A": ([100.0, 98.0, 48.5, 48.0, 47.5], [100.0, 99.0, 49.0, 48.5, 48.0])})
    day = pd.DatetimeIndex(split.index.get_level_values("timestamp")).tz_convert(NY).date
    split[ADJ_FACTOR] = np.where(day < D[2], 0.5, 1.0)
    assert trailing_overnight(split, 2).dropna().to_numpy() == pytest.approx(a)


def test_signal_is_causal_under_truncation() -> None:
    # SPY minute bars sit between the points, as in a run
    clock = pd.concat([minutes("SPY", d, 400.0).iloc[1:2] for d in D])
    clock[ADJ_FACTOR], clock[SESSION_POINT] = 1.0, np.nan
    b = pd.concat([points(), clock]).sort_index(level=["timestamp", "symbol"])
    full = trailing_overnight(b, 2)
    assert full.xs("SPY", level="symbol").isna().all()
    stamps = b.index.get_level_values("timestamp")
    ends = [t for t in stamps.unique() if (b.loc[t][SESSION_POINT] == 1.0).any()]
    for t in ends:  # everything known at each session's close
        keep = stamps <= t
        pd.testing.assert_series_equal(trailing_overnight(b[keep], 2), full[keep])


def test_decisions_ignore_the_future() -> None:
    changed = {s: (list(o), list(c)) for s, (o, c) in PRICES.items()}
    # reverse every ranking from D[4]'s open on (A stays affordable: a buy is cut to the cash at its fill)
    for s, (o, c) in changed.items():
        o[4], c[4] = {"A": (120.0, 120.0), "B": (100.0, 90.0), "C": (20.0, 20.0)}[s]
    base, other = rows(run(points())), rows(run(points(changed)))
    d4 = D[4].strftime("%m-%d")
    assert [r for r in base if r[0][:5] < d4] == [r for r in other if r[0][:5] < d4]
    # D[4]'s entry was decided at D[3]'s close: same name and size, only the fill price moves
    entry, entry2 = (next(r for r in x if r[0] == f"{d4} 09:30") for x in (base, other))
    assert entry[:4] == entry2[:4]


def test_buys_the_weakest_at_the_open_and_sells_at_the_close() -> None:
    r = run(points())
    d3, d4 = D[3].strftime("%m-%d"), D[4].strftime("%m-%d")
    qty = np.floor(0.5 * 100_000 / 98)  # sized at D[2]'s close, the decision price
    got = rows(r)
    assert got[:2] == [(f"{d3} 09:30", "A", "buy", qty, 96.0), (f"{d3} 16:00", "A", "sell", qty, 97.0)]
    assert [g[:3] for g in got[2:]] == [(f"{d4} 09:30", "A", "buy"), (f"{d4} 16:00", "A", "sell")]
    first = 100_000 + qty * (97.0 * (1 - 4e-4) - 96.0 * (1 + 4e-4))
    q2 = np.floor(0.5 * first / 97)
    assert r.final_equity == pytest.approx(first + q2 * (96.0 * (1 - 4e-4) - 95.0 * (1 + 4e-4)))
    assert not r.portfolio.positions  # flat at the end of every session


def test_long_short_adds_the_strongest() -> None:
    got = rows(run(points(), short=True))
    d3 = D[3].strftime("%m-%d")
    q_a, q_c = np.floor(25_000 / 98), np.floor(25_000 / 103)
    assert sorted(got[:4]) == sorted(
        [
            (f"{d3} 09:30", "C", "sell", q_c, 106.0),
            (f"{d3} 09:30", "A", "buy", q_a, 96.0),
            (f"{d3} 16:00", "A", "sell", q_a, 97.0),
            (f"{d3} 16:00", "C", "buy", q_c, 105.0),
        ]
    )


def test_extremes_filters_and_needs_both_sides() -> None:
    names = ["A", "B", "C", "D", "E"]
    signal = np.array([0.1, np.nan, -0.2, 0.3, -0.9])
    closes = np.array([50.0, 50.0, 50.0, 50.0, 5.0])  # E is under $10
    assert extremes(names, signal, closes, set(names), 10.0, 1) == (["C"], ["D"])
    assert extremes(names, signal, closes, {"A", "C"}, 10.0, 1) == (["C"], ["A"])
    assert extremes(names, signal, closes, set(names), 10.0, 2) == ([], [])  # 3 usable < 4


def test_requirements() -> None:
    with pytest.raises(ValueError, match="shorting"):
        OvernightReversal(OvernightReversalParams(allow_short=True), env())
    s = OvernightReversal(OvernightReversalParams(), StrategyEnv(calendar=CAL))
    assert s.entry_candidates(pd.DataFrame()) == set()
    with pytest.raises(ValueError, match="intraday_entry"):
        s.prepare(daily("A", D, [1.0] * 5))
    with pytest.raises(ValueError, match="universe"):
        Backtest(s, points()).run()
    b = points()
    with pytest.raises(ValueError, match="one auction bar"):
        trailing_overnight(b.iloc[1:], 2)


def test_an_entry_cut_by_cash_is_not_completed_at_the_close() -> None:
    # fully invested in A (sized at 98 on D[2]'s close), which opens 10% up: the cash buys fewer shares
    gap = {**PRICES, "A": ([100.0, 98.0, 97.0, 107.8, 95.0], [100.0, 99.0, 98.0, 97.0, 96.0])}
    p = OvernightReversalParams(lookback_sessions=2, n_side=1)
    pcfg = PortfolioConfig(max_position_fraction=1.0)
    r = Backtest(OvernightReversal(p, env()), points(gap), portfolio=pcfg).run()
    d3 = [x for x in rows(r) if x[0].startswith(D[3].strftime("%m-%d"))]
    bought = d3[0][3]
    assert bought < np.floor(100_000 / 98)
    assert [(x[0][-5:], x[2], x[3]) for x in d3] == [("09:30", "buy", bought), ("16:00", "sell", bought)]
    assert not r.portfolio.positions
