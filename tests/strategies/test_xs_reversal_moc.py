"""Reversal traded at the close: ranked at one close, ordered at the next open, filled at that close."""

from __future__ import annotations

from typing import Any

import pandas as pd
import pytest

from tests.engine.conftest import CAL, daily, sessions
from walkforward.config import CostConfig, PortfolioConfig
from walkforward.engine.backtest import Backtest
from walkforward.engine.costs import DefaultCostModel
from walkforward.research.intraday_entry import session_points
from walkforward.strategies.base import ADJ_FACTOR, CLOSE, SESSION_POINT, StrategyEnv
from walkforward.strategies.xs_reversal import XsReversalParams
from walkforward.strategies.xs_reversal_moc import XsReversalMoc

D = sessions(pd.Timestamp("2024-01-02").date(), 6)
NY = "America/New_York"
# A falls on D[1], B on D[2]; opens differ from closes so a fill shows where it happened.
CLOSES = {
    "A": [100.0, 90.0, 95.0, 96.0, 97.0, 98.0],
    "B": [100.0, 100.0, 80.0, 82.0, 84.0, 86.0],
    "C": [100.0, 101.0, 102.0, 103.0, 104.0, 105.0],
}


def points(closes: dict[str, list[float]] = CLOSES) -> pd.DataFrame:
    d = pd.concat([daily(s, D, [x + 1 for x in c], c) for s, c in closes.items()]).sort_index()
    d[ADJ_FACTOR] = 1.0
    return session_points(d, CAL)


def strategy(hold: int = 1) -> XsReversalMoc:
    uni = pd.DataFrame({"effective_date": D[0], "rank": [1, 2, 3], "symbol": ["A", "B", "C"]})
    params = XsReversalParams(lookback_sessions=1, n_long=1, hold_sessions=hold, gross=0.5)
    return XsReversalMoc(params, StrategyEnv(calendar=CAL, universe=uni))


def run(bars: pd.DataFrame, hold: int = 1) -> Any:
    return Backtest(
        strategy(hold),
        bars,
        portfolio=PortfolioConfig(max_position_fraction=0.5, net_pending_sells=True),
        cost_model=DefaultCostModel(CostConfig(half_spread_bps=0.0)),
    ).run()


def rows(result: Any) -> list[tuple[str, str, str, float]]:
    return [
        (f.timestamp.tz_convert(NY).strftime("%m-%d"), f.symbol, f.side.value, f.reference_price)
        for f in result.portfolio.fills
    ]


def test_ranked_at_one_close_and_filled_at_the_next() -> None:
    got = rows(run(points()))
    assert got[0] == (D[2].strftime("%m-%d"), "A", "buy", 95.0)  # worst on D[1], bought at D[2]'s close
    assert sorted(got[1:3]) == sorted(
        [(D[3].strftime("%m-%d"), "A", "sell", 96.0), (D[3].strftime("%m-%d"), "B", "buy", 82.0)]
    )


def test_signal_is_close_to_close_and_causal() -> None:
    b = points()
    s = strategy().prepare(b)["xs_ret"]
    assert s[b[SESSION_POINT] != CLOSE].isna().all()
    assert s.xs("A", level="symbol").dropna().iloc[0] == pytest.approx(-0.10)
    stamps = b.index.get_level_values("timestamp")
    for t in stamps.unique():
        keep = stamps <= t
        pd.testing.assert_series_equal(strategy().prepare(b[keep])["xs_ret"], s[keep])


def test_decisions_ignore_the_future() -> None:
    changed = {
        s: c[:3] + [x * k for x in c[3:]] for (s, c), k in zip(CLOSES.items(), (2, 1, 0.5), strict=True)
    }
    cut = CAL.open_close(D[2])[1]

    def orders(r: Any) -> list[tuple[Any, ...]]:
        return [(o.submitted_at, o.symbol, o.side, o.quantity) for o in r.orders if o.submitted_at <= cut]

    base = orders(run(points(), hold=2))
    assert base
    assert base == orders(run(points(changed), hold=2))


def test_needs_session_points() -> None:
    assert strategy().entry_candidates(points()) == set()
    with pytest.raises(ValueError, match="intraday_entry"):
        strategy().prepare(daily("A", D, CLOSES["A"]))
