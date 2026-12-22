"""Earnings drift at the close: decided at one close, ordered at the next open, filled at that close."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from tests.engine.conftest import CAL, daily
from tests.strategies.test_earnings_drift import D, bars, env, make_store
from walkforward.config import CostConfig, PortfolioConfig
from walkforward.data.sources.base import ACTION_COLUMNS
from walkforward.engine.backtest import Backtest, Ending
from walkforward.engine.costs import DefaultCostModel
from walkforward.research.intraday_entry import session_points
from walkforward.strategies.base import ADJ_FACTOR, CLOSE, SESSION_POINT
from walkforward.strategies.earnings_drift_moc import EarningsDriftMoc, EarningsDriftMocParams

NY = "America/New_York"


def points(raw: pd.DataFrame | None = None) -> pd.DataFrame:
    """The daily test bars as open and close points; opens are 1 above the close, so a fill shows its place."""
    d = (bars() if raw is None else raw).sort_index()
    d["open"] = d["close"] + 1
    d["high"] = d["open"]
    d[ADJ_FACTOR] = 1.0
    return session_points(d, CAL)


def strategy(config: Path, hold: int = 2) -> EarningsDriftMoc:
    return EarningsDriftMoc(EarningsDriftMocParams(earnings_config=str(config), hold_sessions=hold), env())


def run(config: Path, b: pd.DataFrame, hold: int = 2, **kw: Any) -> Any:
    return Backtest(
        strategy(config, hold),
        b,
        portfolio=PortfolioConfig(net_pending_sells=True),
        cost_model=DefaultCostModel(CostConfig(half_spread_bps=0.0)),
        **kw,
    ).run()


def rows(result: Any) -> list[tuple[Any, ...]]:
    return [
        (f.timestamp.tz_convert(NY).date(), f.timestamp.tz_convert(NY).hour, f.symbol, f.side.value)
        for f in result.portfolio.fills
    ]


@pytest.mark.parametrize("hold", [2, 4])
def test_entries_and_exits_fill_at_closes(tmp_path: Path, hold: int) -> None:
    r = run(make_store(tmp_path), points(), hold)
    # A (+9% net of SPY) and K (+4%) react on D[1]: bought at D[2]'s close, sold `hold` closes later.
    want = [(D[2], 16, s, "buy") for s in "AK"] + [(D[2 + hold], 16, s, "sell") for s in "AK"]
    assert sorted(rows(r)) == sorted(want)
    assert {f.reference_price for f in r.portfolio.fills} == {55.0, 52.5}  # closes, never the opens


def test_reaction_is_close_to_close_and_causal(tmp_path: Path) -> None:
    config, b = make_store(tmp_path), points()
    full = strategy(config).prepare(b)["ed_excess"]
    assert full[b[SESSION_POINT] != CLOSE].isna().all()
    assert full.xs("A", level="symbol").dropna().iloc[0] == pytest.approx(0.09)
    stamps = b.index.get_level_values("timestamp")
    for t in stamps.unique():
        keep = stamps <= t
        pd.testing.assert_series_equal(strategy(config).prepare(b[keep])["ed_excess"], full[keep])


def test_decisions_ignore_the_future(tmp_path: Path) -> None:
    config, raw = make_store(tmp_path), bars()
    cut = CAL.open_close(D[2])[1]
    later = raw.index.get_level_values("timestamp") > raw.xs("A", level="symbol").index[2]
    changed = raw.copy()
    changed.loc[later, ["open", "high", "low", "close"]] *= 2

    def orders(r: Any) -> list[tuple[Any, ...]]:
        return [(o.submitted_at, o.symbol, o.side, o.quantity) for o in r.orders if o.submitted_at <= cut]

    base = orders(run(config, points(raw)))
    assert base
    assert base == orders(run(config, points(changed)))


def test_a_ticker_that_ends_while_held_is_not_sold_again(tmp_path: Path) -> None:
    raw = bars()
    day = pd.DatetimeIndex(raw.index.get_level_values("timestamp")).tz_convert(NY).date
    raw = raw[~((raw.index.get_level_values("symbol") == "A") & (day > D[4]))]
    r = run(make_store(tmp_path), points(raw), endings={"A": [Ending(D[4], 0.3)]})
    sells = [f for f in r.portfolio.fills if f.symbol == "A" and f.side.value == "sell"]
    assert len(sells) == 1


def test_a_split_before_the_sale_is_sold_whole(tmp_path: Path) -> None:
    raw = bars()
    day = pd.DatetimeIndex(raw.index.get_level_values("timestamp")).tz_convert(NY).date
    after = (raw.index.get_level_values("symbol") == "A") & (day >= D[4])
    raw.loc[after, ["open", "high", "low", "close"]] /= 2
    split = pd.DataFrame(
        [("s", "A", D[4], "split", 2.0, 0.0, "forward_splits")], columns=list(ACTION_COLUMNS)
    )
    r = run(make_store(tmp_path), points(raw), actions=split)  # 2:1 on the day of the sale
    bought, *sold = [f for f in r.portfolio.fills if f.symbol == "A"]
    assert [(f.side.value, f.quantity) for f in sold] == [("sell", 2 * bought.quantity)]


def test_a_five_session_hold_is_refused(tmp_path: Path) -> None:
    """The engine's holding limit would sell it at the open."""
    with pytest.raises(ValueError, match="less than or equal to 4"):
        strategy(make_store(tmp_path), hold=5)


def test_needs_session_points(tmp_path: Path) -> None:
    s = strategy(make_store(tmp_path))
    assert s.entry_candidates(points()) == set()
    with pytest.raises(ValueError, match="intraday_entry"):
        s.prepare(daily("A", D, [50.0] * len(D)))
