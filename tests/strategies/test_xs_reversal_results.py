"""The reversal without losers that filed results inside the return's window."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from tests.engine.conftest import CAL, daily, sessions
from tests.strategies.conftest import assert_causal
from tests.strategies.test_earnings_drift import filing, make_store
from walkforward.config import CostConfig, PortfolioConfig
from walkforward.engine.backtest import Backtest
from walkforward.engine.costs import DefaultCostModel
from walkforward.research.intraday_entry import session_points
from walkforward.strategies.base import ADJ_FACTOR, CLOSE, SESSION_POINT, StrategyEnv
from walkforward.strategies.xs_reversal_results import (
    EXPLAINED,
    XsReversalResults,
    XsReversalResultsParams,
    filed_between,
)

D = sessions(pd.Timestamp("2024-01-02").date(), 6)
NY = "America/New_York"
# On D[1] (2024-01-03) A falls most, then B; C rises.
CLOSES = {
    "A": [100.0, 80.0, 81.0, 82.0, 83.0, 84.0],
    "B": [100.0, 90.0, 91.0, 92.0, 93.0, 94.0],
    "C": [100.0, 101.0, 102.0, 103.0, 104.0, 105.0],
}


def points() -> pd.DataFrame:
    d = pd.concat([daily(s, D, c, c) for s, c in CLOSES.items()]).sort_index()
    d[ADJ_FACTOR] = 1.0
    return session_points(d, CAL)


def strategy(config: Path, **params: Any) -> XsReversalResults:
    uni = pd.DataFrame({"effective_date": D[0], "rank": [1, 2, 3], "symbol": ["A", "B", "C"]})
    p = XsReversalResultsParams(
        lookback_sessions=1, n_long=1, hold_sessions=1, gross=0.5, earnings_config=str(config), **params
    )
    return XsReversalResults(p, StrategyEnv(calendar=CAL, universe=uni))


def flags(config: Path, symbol: str, **params: Any) -> list[float]:
    bars = points()
    out = strategy(config, **params).prepare(bars)[EXPLAINED]
    assert out[bars[SESSION_POINT] != CLOSE].isna().all()
    return [float(v) for v in out[bars[SESSION_POINT] == CLOSE].xs(symbol, level="symbol")]


def first_buy(config: Path, **params: Any) -> tuple[str, str, float]:
    result = Backtest(
        strategy(config, **params),
        points(),
        portfolio=PortfolioConfig(max_position_fraction=0.5, net_pending_sells=True),
        cost_model=DefaultCostModel(CostConfig(half_spread_bps=0.0)),
    ).run()
    f = result.portfolio.fills[0]
    return f.timestamp.tz_convert(NY).strftime("%m-%d"), f.symbol, f.reference_price


def test_window_is_open_at_its_start_and_closed_at_its_end() -> None:
    filed = np.array([10, 20])
    assert filed_between(filed, np.array([9, 10, 19, 20]), np.array([10, 19, 20, 30])).tolist() == [
        True, False, True, False,
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("at", "form", "expected"),
    [
        ("2024-01-02 16:00:00", "8-K", [0, 0, 0, 0, 0, 0]),  # by the close before: that day's news
        ("2024-01-02 16:00:01", "8-K", [0, 1, 0, 0, 0, 0]),  # just after it: the next day's fall
        ("2024-01-03 16:00:00", "8-K", [0, 1, 0, 0, 0, 0]),  # by the deciding close
        ("2024-01-03 16:00:01", "8-K", [0, 0, 1, 0, 0, 0]),  # not known yet on D[1]
        ("2024-01-03 07:00:00", "8-K/A", [0, 0, 0, 0, 0, 0]),  # an amendment
    ],
)
def test_flag_boundaries(tmp_path: Path, at: str, form: str, expected: list[int]) -> None:
    config = make_store(tmp_path, [filing("A", "a-1", at, form=form)])
    assert flags(config, "A") == expected
    assert flags(config, "B") == [0] * 6  # another company's


def test_longer_window_and_placebo_offset(tmp_path: Path) -> None:
    config = make_store(tmp_path, [filing("A", "a-1", "2024-01-03 07:00")])  # falls into D[1]
    p = XsReversalResultsParams(lookback_sessions=3, earnings_config=str(config))
    bars = points()
    three = XsReversalResults(p, StrategyEnv(calendar=CAL)).prepare(bars)[EXPLAINED]
    got = three[bars[SESSION_POINT] == CLOSE].xs("A", level="symbol")
    assert got.tolist() == [0, 0, 0, 1, 0, 0]  # D[3]'s window is (D[0], D[3]]; D[4]'s starts at D[1]
    assert flags(config, "A", offset_sessions=2) == [0, 0, 0, 1, 0, 0]  # D[1] moved two sessions on


def test_explained_loser_is_replaced_by_the_next(tmp_path: Path) -> None:
    quiet = make_store(tmp_path / "quiet", [filing("C", "c-1", "2024-01-03 07:00")])
    assert first_buy(quiet) == (D[2].strftime("%m-%d"), "A", 81.0)  # worst on D[1], bought at D[2]'s close
    news = make_store(tmp_path / "news", [filing("A", "a-1", "2024-01-03 07:00")])
    assert first_buy(news) == (D[2].strftime("%m-%d"), "B", 91.0)
    late = make_store(tmp_path / "late", [filing("A", "a-1", "2024-01-03 16:30")])  # after the decision
    assert first_buy(late) == (D[2].strftime("%m-%d"), "A", 81.0)


def test_counts_and_messages(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    config = make_store(tmp_path, [filing("A", "a-1", "2024-01-03 07:00")])
    s = strategy(config, report_every=5)
    result = Backtest(
        s,
        points(),
        portfolio=PortfolioConfig(max_position_fraction=0.5, net_pending_sells=True),
        cost_model=DefaultCostModel(CostConfig(half_spread_bps=0.0)),
    ).run()
    assert (s.decided, s.picked, s.passed_over) == (5, 5, 1)  # nothing to rank on D[0]
    assert "5 picked, 1 passed over" in caplog.text
    assert any("passed over (results): A" in m for m in result.messages)


def test_causal(tmp_path: Path) -> None:
    rows = [filing("A", "a-1", "2024-01-03 07:00"), filing("B", "b-1", "2024-01-04 16:30")]
    config = make_store(tmp_path, rows)
    assert_causal(lambda: strategy(config), points(), cuts=range(12))


def test_empty_bars(tmp_path: Path) -> None:
    config = make_store(tmp_path, [filing("A", "a-1", "2024-01-03 07:00")])
    assert strategy(config).prepare(points().iloc[:0]).empty
