"""Cross-sectional reversal: point-in-time members, worst performers, holding, hedge."""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from tests.engine.conftest import CAL, daily, sessions
from tests.strategies.conftest import assert_causal
from walkforward.config import PortfolioConfig
from walkforward.engine.backtest import Backtest
from walkforward.strategies.base import StrategyEnv
from walkforward.strategies.xs_reversal import XsReversal, XsReversalParams

D = sessions(date(2024, 1, 2), 12)


def universe(symbols: list[str], day: date = date(2024, 1, 2)) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "effective_date": [day] * len(symbols),
            "decision_date": [day] * len(symbols),
            "rank": range(1, len(symbols) + 1),
            "symbol": symbols,
            "dollar_volume": 1e9,
            "close": 50.0,
        }
    )


def bars() -> pd.DataFrame:
    # On D[1]: A -10%, B -5%, C +5%, D -20% (D is not a member), E -30% but $5 (below min price).
    paths = {
        "A": [50.0, 45.0] + [45.0] * 10,
        "B": [50.0, 47.5] + [47.5] * 10,
        "C": [50.0, 52.5] + [52.5] * 10,
        "D": [50.0, 40.0] + [40.0] * 10,
        "E": [8.0, 5.6] + [5.6] * 10,
        "SPY": [400.0] * 12,
    }
    return pd.concat([daily(s, D, p) for s, p in paths.items()])


def env(**kw: object) -> StrategyEnv:
    fields: dict[str, object] = {"calendar": CAL, "universe": universe(["A", "B", "C", "E"]), **kw}
    return StrategyEnv(**fields)  # type: ignore[arg-type]


def test_picks_worst_tradable_members() -> None:
    s = XsReversal(XsReversalParams(lookback_sessions=1, n_long=2, hold_sessions=3), env())
    pcfg = PortfolioConfig(max_position_fraction=0.5, min_rebalance_fraction=0.005)
    r = Backtest(s, bars(), portfolio=pcfg).run()
    first = [f for f in r.portfolio.fills if f.timestamp == r.portfolio.fills[0].timestamp]
    assert sorted(f.symbol for f in first) == ["A", "B"]
    stamps = bars().index.get_level_values("timestamp").unique().sort_values()
    assert first[0].timestamp == stamps[2]  # first 1-session return on D[1]'s close, bought at D[2]
    # Rebalances every 3 sessions and keeps A and B (no 1-share trims within the rebalance band);
    # the engine still closes them at the 5-session limit, and the next rebalance buys them back.
    reasons = [(f.symbol, f.side.value, f.reason.value) for f in r.portfolio.fills]
    assert reasons == [
        ("A", "buy", "strategy"),
        ("B", "buy", "strategy"),
        ("A", "sell", "forced_holding_limit"),
        ("B", "sell", "forced_holding_limit"),
        ("A", "buy", "strategy"),
        ("B", "buy", "strategy"),
    ]


def test_recent_corporate_action_excludes_a_symbol() -> None:
    s = XsReversal(XsReversalParams(lookback_sessions=1, n_long=1), env(action_dates={"A": {D[1]}}))
    r = Backtest(s, bars()).run()
    assert r.portfolio.fills[0].symbol == "B"


def test_market_neutral_hedge() -> None:
    with pytest.raises(ValueError, match="shorting"):
        XsReversal(XsReversalParams(hedge_symbols=["SPY"]), env())
    p = XsReversalParams(lookback_sessions=1, n_long=2, hold_sessions=3, hedge_symbols=["SPY"])
    s = XsReversal(p, env(shorting_enabled=True))
    assert s.required_symbols() == ["SPY"]
    r = Backtest(s, bars(), portfolio=PortfolioConfig(shorting_enabled=True, max_position_fraction=0.5)).run()
    spy = [f for f in r.portfolio.fills if f.symbol == "SPY"]
    assert spy
    assert spy[0].side.value == "sell"
    assert abs(r.portfolio.quantity("SPY")) * 400 == pytest.approx(50_000, rel=0.02)


def test_needs_universe_and_waits_for_returns() -> None:
    with pytest.raises(ValueError, match="universe"):
        Backtest(XsReversal(XsReversalParams(), StrategyEnv(calendar=CAL)), bars()).run()
    s = XsReversal(XsReversalParams(lookback_sessions=5), env())
    b = bars()
    early = b[
        b.index.get_level_values("timestamp")
        <= b.index.get_level_values("timestamp").unique().sort_values()[3]
    ]
    r = Backtest(s, early).run()
    assert r.portfolio.fills == []  # no 5-session return yet
    assert XsReversal.needs_universe


def test_features_are_causal() -> None:
    assert_causal(lambda: XsReversal(XsReversalParams(lookback_sessions=2), env()), bars(), [0, 1, 2, 5, 11])
