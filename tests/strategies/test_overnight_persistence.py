"""Overnight persistence: ranks at the open, bought at the close, sold at the next open (or kept)."""

from __future__ import annotations

from datetime import date
from typing import Any

import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError

from tests.engine.conftest import CAL, daily, minutes, sessions
from walkforward.config import CostConfig, PortfolioConfig
from walkforward.engine.backtest import Backtest
from walkforward.engine.costs import DefaultCostModel
from walkforward.research.intraday_entry import session_points
from walkforward.strategies.base import ADJ_FACTOR, AUCTION, SESSION_POINT, StrategyEnv
from walkforward.strategies.overnight_persistence import (
    OvernightPersistence,
    OvernightPersistenceParams,
    overnight_at_open,
    select,
)

D = sessions(date(2024, 1, 2), 6)
NY = "America/New_York"
# Per symbol: (opens, closes). A gains every night, B is flat, C loses every night.
PRICES: dict[str, tuple[list[float], list[float]]] = {
    "A": ([100.0, 102.0, 104.0, 106.0, 108.0, 110.0], [100.0, 101.0, 103.0, 105.0, 107.0, 109.0]),
    "B": ([100.0] * 6, [100.0] * 6),
    "C": ([100.0, 98.0, 97.0, 96.0, 95.0, 94.0], [100.0, 99.0, 98.0, 97.0, 96.0, 95.0]),
}


def points(prices: dict[str, Any] = PRICES) -> pd.DataFrame:
    d = pd.concat([daily(s, D, o, c) for s, (o, c) in prices.items()]).sort_index()
    d[ADJ_FACTOR] = 1.0
    return session_points(d, CAL)


def env(symbols: tuple[str, ...] = ("A", "B", "C"), **kw: Any) -> StrategyEnv:
    ranks = range(1, len(symbols) + 1)
    uni = pd.DataFrame({"effective_date": D[0], "rank": ranks, "symbol": list(symbols)})
    return StrategyEnv(calendar=CAL, universe=uni, **kw)


def run(
    bars: pd.DataFrame,
    *,
    keep_rank: int | None = None,
    gross: float = 0.5,
    e: StrategyEnv | None = None,
    actions: pd.DataFrame | None = None,
    **p: Any,
) -> Any:
    params = OvernightPersistenceParams(
        lookback_sessions=2, n_long=1, keep_rank=keep_rank, gross=gross, **{"min_names": 2, **p}
    )
    pcfg = PortfolioConfig(
        max_position_fraction=gross,
        net_pending_sells=keep_rank is not None,
        min_rebalance_fraction=0.005,  # as in system.yaml
    )
    costs = DefaultCostModel(CostConfig(half_spread_bps=4.0))
    strategy = OvernightPersistence(params, e or env())
    return Backtest(strategy, bars, portfolio=pcfg, cost_model=costs, actions=actions).run()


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


def day(i: int) -> str:
    return D[i].strftime("%m-%d")


def test_overnight_at_open_by_hand() -> None:
    b = points()
    s = overnight_at_open(b, 2)
    assert s[b[SESSION_POINT] != AUCTION].isna().all()  # only auction bars carry the signal
    a = s.xs("A", level="symbol").dropna()
    # D[2]'s open knows the nights into D[1] and D[2]
    assert a.iloc[0] == pytest.approx(np.log(102 / 100) + np.log(104 / 101))
    assert a.iloc[1] == pytest.approx(np.log(104 / 101) + np.log(106 / 103))
    assert a.index[0] == CAL.open_close(D[2])[0]
    assert len(a) == 4
    # a 2:1 split before D[2]'s open: raw prices halve, the factor undoes it
    o, c = PRICES["A"]
    split = points({"A": (o[:2] + [x / 2 for x in o[2:]], c[:2] + [x / 2 for x in c[2:]])})
    days = pd.DatetimeIndex(split.index.get_level_values("timestamp")).tz_convert(NY).date
    split[ADJ_FACTOR] = np.where(days < D[2], 0.5, 1.0)
    assert overnight_at_open(split, 2).dropna().to_numpy() == pytest.approx(a.to_numpy())


def test_signal_is_causal_under_truncation() -> None:
    # SPY minute bars sit between the points, as in a run
    clock = pd.concat([minutes("SPY", d, 400.0).iloc[1:2] for d in D])
    clock[ADJ_FACTOR], clock[SESSION_POINT] = 1.0, np.nan
    b = pd.concat([points(), clock]).sort_index(level=["timestamp", "symbol"])
    full = overnight_at_open(b, 2)
    assert full.xs("SPY", level="symbol").isna().all()
    stamps = b.index.get_level_values("timestamp")
    for t in stamps.unique():  # at every bar: the open (no close yet), the clock bar, the close
        keep = stamps <= t
        pd.testing.assert_series_equal(overnight_at_open(b[keep], 2), full[keep])


@pytest.mark.parametrize("keep_rank", [None, 2])
def test_decisions_ignore_the_future(keep_rank: int | None) -> None:
    """D[3]'s close and everything after change: D[3]'s order (decided at its open) keeps name and size."""
    changed = {s: (list(o), list(c)) for s, (o, c) in PRICES.items()}
    for s, (o, c) in changed.items():
        scale = {"A": 0.5, "B": 1.0, "C": 1.5}[s]
        c[3:], o[4:] = [x * scale for x in c[3:]], [x * scale for x in o[4:]]
    base = run(points(), keep_rank=keep_rank)
    other = run(points(changed), keep_rank=keep_rank)
    cut = CAL.open_close(D[3])[0]

    def orders(r: Any) -> list[tuple[Any, ...]]:
        return [(o.submitted_at, o.symbol, o.side, o.quantity) for o in r.orders if o.submitted_at <= cut]

    assert orders(base)
    assert orders(base) == orders(other)


def test_buys_the_strongest_at_the_close_and_sells_at_the_open() -> None:
    r = run(points())
    qty = np.floor(0.5 * 100_000 / 104)  # sized at D[2]'s open, the decision price
    got = rows(r)
    assert got[:2] == [
        (f"{day(2)} 16:00", "A", "buy", qty, 103.0),
        (f"{day(3)} 09:30", "A", "sell", qty, 106.0),
    ]
    first = 100_000 + qty * (106.0 * (1 - 4e-4) - 103.0 * (1 + 4e-4))
    assert got[2][:4] == (f"{day(3)} 16:00", "A", "buy", np.floor(0.5 * first / 106))
    # every buy is at a close, every sell at an open: flat all day
    assert {(g[0][-5:], g[2]) for g in got} == {("16:00", "buy"), ("09:30", "sell")}


def test_keeps_a_held_name_through_the_day_until_it_leaves_the_keep_rank() -> None:
    # B is a little weaker than A, then jumps ahead at D[3]'s open; A falls to rank 3 at D[4]'s open
    prices = {
        "A": ([100.0, 102.0, 102.0, 102.0, 90.0, 90.0], [100.0, 100.0, 100.0, 100.0, 90.0, 90.0]),
        "B": ([100.0, 101.0, 101.0, 105.0, 105.0, 105.0], [100.0, 100.0, 100.0, 105.0, 105.0, 105.0]),
        "C": ([100.0] * 6, [100.0] * 6),
    }
    got = rows(run(points(prices), keep_rank=2))
    qty = np.floor(0.5 * 100_000 / 102)
    assert got[0] == (f"{day(2)} 16:00", "A", "buy", qty, 100.0)
    # D[3]: B ranks first, A second: kept, no trade. D[4]: A is third: A out, B in, both at the close
    assert [(g[0], g[1], g[2]) for g in got[1:3]] == [
        (f"{day(4)} 16:00", "A", "sell"),
        (f"{day(4)} 16:00", "B", "buy"),
    ]
    # without the keep rank the switch to B comes a day earlier
    assert (f"{day(3)} 16:00", "B", "buy") in [g[:3] for g in rows(run(points(prices)))]


def test_a_switch_at_full_gross_is_bought_with_the_sale() -> None:
    prices = {
        "A": ([100.0, 102.0, 102.0, 80.0, 80.0, 80.0], [100.0, 100.0, 100.0, 80.0, 80.0, 80.0]),
        "B": ([100.0] * 6, [100.0] * 6),
    }
    got = rows(run(points(prices), keep_rank=1, gross=1.0))
    assert [g[:3] for g in got[1:3]] == [(f"{day(3)} 16:00", "A", "sell"), (f"{day(3)} 16:00", "B", "buy")]
    # 980 A (sized at 102) cost 98,000 and fetch 78,400; with the 2,000 left over that buys B at 100
    cash = 100_000 - 980 * 100 * (1 + 4e-4) + 980 * 80 * (1 - 4e-4)
    assert (got[1][3], got[2][3]) == (980.0, np.floor(cash / (100 * (1 + 4e-4))))


def test_a_split_morning_exit_waits_for_the_close() -> None:
    o, c = PRICES["A"]
    halved = {**PRICES, "A": (o[:3] + [x / 2 for x in o[3:]], c[:3] + [x / 2 for x in c[3:]])}
    bars = points(halved)
    days = pd.DatetimeIndex(bars.index.get_level_values("timestamp")).tz_convert(NY).date
    is_a = bars.index.get_level_values("symbol") == "A"
    bars[ADJ_FACTOR] = np.where(is_a & (days < D[3]), 0.5, 1.0)
    split = pd.DataFrame(
        {"ex_date": [D[3]], "symbol": ["A"], "kind": ["split"], "ratio": [2.0], "amount": [0.0]}
    )
    got = rows(run(bars, e=env(action_dates={"A": {D[3]}}), actions=split))
    qty = got[0][3]
    assert got[0][:3] == (f"{day(2)} 16:00", "A", "buy")
    assert (f"{day(3)} 16:00", "A", "sell", 2 * qty, 52.5) in got  # and not bought again that day
    assert not [g for g in got if g[:3] == (f"{day(3)} 16:00", "A", "buy")]


def test_select() -> None:
    ranked = ["A", "B", "C", "D", "E"]
    assert select(ranked, {"C"}, 2, None) == ["A", "B"]
    assert select(ranked, {"C", "E"}, 2, 4) == ["C", "A"]  # C stays, E is beyond rank 4
    assert select(ranked, {"B", "C", "D"}, 2, 4) == ["B", "C"]
    assert select(ranked, set(), 2, 4) == ["A", "B"]


def test_filters_and_requirements() -> None:
    assert run(points(), min_names=4).portfolio.fills == []  # three eligible names only
    cheap = {**PRICES, "A": tuple([x / 20 for x in side] for side in PRICES["A"])}
    assert {g[1] for g in rows(run(points(cheap)))} == {"B"}  # A is under $10
    assert {g[1] for g in rows(run(points(), e=env(("B", "C"))))} == {"B"}  # A isn't a member
    with pytest.raises(ValidationError, match="keep_rank"):
        OvernightPersistenceParams(n_long=10, keep_rank=5)
    s = OvernightPersistence(OvernightPersistenceParams(), StrategyEnv(calendar=CAL))
    assert s.entry_candidates(pd.DataFrame()) == set()
    with pytest.raises(ValueError, match="intraday_entry"):
        s.prepare(daily("A", D, [1.0] * 6))
    with pytest.raises(ValueError, match="universe"):
        Backtest(s, points()).run()


def test_an_entry_cut_by_cash_is_not_completed_later() -> None:
    # fully invested in A (sized at 104 on D[2]'s open), which closes 10% up: the cash buys fewer shares
    o, c = PRICES["A"]
    r = run(points({**PRICES, "A": (o, [*c[:2], 114.4, *c[3:]])}), gross=1.0)
    got = rows(r)
    assert got[0][3] < np.floor(100_000 / 104)
    assert got[1] == (f"{day(3)} 09:30", "A", "sell", got[0][3], 106.0)
