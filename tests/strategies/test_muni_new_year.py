"""Municipal New Year trade: dates by hand from the NYSE calendar, share counts by hand from made-up closes."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError

from tests.engine.conftest import CAL, daily
from walkforward.config import CostConfig, PortfolioConfig, load_run_config
from walkforward.engine.backtest import Backtest, BacktestResult
from walkforward.engine.costs import DefaultCostModel
from walkforward.engine.orders import ExitReason
from walkforward.strategies.base import StrategyEnv
from walkforward.strategies.muni_new_year import MuniNewYear, MuniNewYearParams, allocate, new_year_window

REPO_ROOT = Path(__file__).resolve().parents[2]
STUDY = REPO_ROOT / "docs/research_journal/scripts/2026-12-22-forced-sellers.py"
P = MuniNewYearParams()
FEW = MuniNewYearParams(min_funds=2)
SPAN = CAL.sessions(date(2025, 12, 22), date(2026, 1, 14))
NINE = PortfolioConfig(starting_cash=1000, max_position_fraction=0.05).model_copy(
    update={"max_holding_days": 9}
)
FREE = DefaultCostModel(CostConfig(half_spread_bps=0))


@pytest.mark.parametrize(
    ("year", "decision", "entry", "last_entry", "final", "sale"),
    [
        (2018, "2018-12-24", "2018-12-26", "2018-12-28", "2019-01-08", "2019-01-09"),  # decided on a half-day
        (2020, "2020-12-24", "2020-12-28", "2020-12-30", "2021-01-08", "2021-01-11"),
        (2021, "2021-12-27", "2021-12-28", "2021-12-30", "2022-01-07", "2022-01-10"),  # 31 December trades
        (2024, "2024-12-24", "2024-12-26", "2024-12-30", "2025-01-08", "2025-01-10"),  # closed on 9 January
        (2025, "2025-12-24", "2025-12-26", "2025-12-30", "2026-01-08", "2026-01-09"),
        (2026, "2026-12-24", "2026-12-28", "2026-12-30", "2027-01-08", "2027-01-11"),
    ],
)
def test_dates(year: int, decision: str, entry: str, last_entry: str, final: str, sale: str) -> None:
    w = new_year_window(CAL, year, P)
    assert [d.isoformat() for d in w] == [decision, entry, last_entry, final]
    assert CAL.next_session(w.final).isoformat() == sale
    assert len(CAL.sessions(w.entry, w.final)) == 9  # exactly the sessions the exception allows


def test_window_cannot_be_longer_than_approved() -> None:
    for change in ({"sessions_left": 5}, {"january_sessions": 6}, {"invested": 1.0}, {"max_weight": 0.06}):
        with pytest.raises(ValidationError):
            MuniNewYearParams.model_validate(change)
    late = MuniNewYearParams(sessions_left=2, late_sessions=3)  # never into January
    assert new_year_window(CAL, 2025, late).last_entry == date(2025, 12, 31)


def test_allocate_by_hand() -> None:
    # $1,000, 20 funds: $950 to spend, $47.50 each, at most $50 in one. Nineteen at $10 get 4 shares ($760),
    # one at $24 gets 1. Left: $166. Furthest below: Z ($23.50), but 2 x 24 = 48 fits under $50 -> 2 shares,
    # $142 left. Then the $10 funds, alphabetical: 5 x 10 = $50 is still allowed, 14 of them fit ($140).
    prices = {f"F{i:02d}": 10.0 for i in range(19)} | {"Z": 24.0}
    shares = allocate(prices, 1000, P)
    assert shares["Z"] == 2
    assert [shares[f"F{i:02d}"] for i in range(19)] == [5] * 14 + [4] * 5
    assert sum(n * prices[s] for s, n in shares.items()) == 948
    assert allocate(dict(reversed(prices.items())), 1000, P) == shares  # the input's order doesn't matter
    assert allocate({}, 1000, P) == {}
    assert allocate({"A": 60.0, "B": 10.0}, 1000, P) == {"B": 5}  # one share of A is over the cap


def test_allocate_spends_90_to_95_percent_at_real_price_levels() -> None:
    for shift in range(40):
        prices = {f"F{i:02d}": 6 + (i * 7 + shift) % 20 + 0.01 * shift for i in range(25)}
        spent = {s: n * prices[s] for s, n in allocate(prices, 1000, P).items()}
        assert len(spent) == 25
        assert 900 <= sum(spent.values()) <= 950
        assert max(spent.values()) <= 50


def flat(prices: Mapping[str, float], days: Sequence[date] = SPAN) -> pd.DataFrame:
    return pd.concat([daily(s, days, [p] * len(days)) for s, p in prices.items()]).sort_index()


def run(bars: pd.DataFrame, p: MuniNewYearParams = FEW, portfolio: PortfolioConfig = NINE) -> BacktestResult:
    symbols = tuple(bars.index.get_level_values("symbol").unique())
    strategy = MuniNewYear(p, StrategyEnv(symbols=symbols, calendar=CAL))
    return Backtest(strategy, bars, calendar=CAL, portfolio=portfolio, cost_model=FREE).run()


def fills(result: BacktestResult) -> list[tuple[str, str, str, float]]:
    return [
        (f.timestamp.tz_convert("America/New_York").date().isoformat(), f.side.value, f.symbol, f.quantity)
        for f in result.portfolio.fills
    ]


def test_trade_by_hand() -> None:
    # $47.50 would be each fund's half of $950, but no fund gets more than $50: 5 x $10 and 2 x $24.
    days = SPAN
    a = daily("A", days, [10.0 if d < date(2026, 1, 1) else 11.0 for d in days])
    result = run(pd.concat([a, daily("B", days, [24.0] * len(days))]).sort_index())
    assert fills(result) == [
        ("2025-12-26", "buy", "A", 5),
        ("2025-12-26", "buy", "B", 2),
        ("2026-01-09", "sell", "A", 5),
        ("2026-01-09", "sell", "B", 2),
    ]
    assert result.final_equity == pytest.approx(1005)  # 5 x $1


def test_without_the_exception_the_engine_sells_after_five_sessions() -> None:
    result = run(flat({"A": 10.0, "B": 24.0}), portfolio=PortfolioConfig(starting_cash=1000))
    sold = [f for f in result.portfolio.fills if f.side.value == "sell"]
    assert {f.timestamp.date() for f in sold} == {date(2026, 1, 5)}
    assert {f.reason for f in sold} == {ExitReason.FORCED_HOLDING_LIMIT}
    assert len(result.portfolio.fills) == 4  # sold early, and not bought back


def test_truncated_history_gives_the_same_fills() -> None:
    prices = {"A": 10.0, "B": 24.0, "C": 7.0}
    bars = flat(prices)
    noisy = bars.copy()
    noisy[["open", "high", "low", "close"]] *= (
        1 + 0.001 * (pd.Series(range(len(bars))) % 7).to_numpy()[:, None]
    )
    full = run(noisy)
    stamps = noisy.index.get_level_values("timestamp")
    for cut in stamps.unique():
        part = run(noisy[stamps <= cut])
        assert part.portfolio.fills == [f for f in full.portfolio.fills if f.timestamp <= cut], cut


def missing_bars(symbol: str, *days: date) -> pd.DataFrame:
    bars = flat({"A": 10.0, "B": 24.0, "C": 7.0})
    when = pd.DatetimeIndex(bars.index.get_level_values("timestamp")).tz_convert("America/New_York").date
    gone = (bars.index.get_level_values("symbol") == symbol) & np.isin(when, list(days))
    return bars[~gone]


def test_a_fund_that_does_not_trade_on_the_purchase_day_is_bought_later_or_not_at_all() -> None:
    dec = [date(2025, 12, d) for d in (24, 26, 29, 30, 31)]
    out = fills(run(missing_bars("C", dec[1])))
    assert ("2025-12-29", "buy", "C", 7) not in out  # no bar on the 26th: no order for the 29th
    assert ("2025-12-30", "buy", "C", 7) in out  # decided on the 29th, the last session in time
    out = fills(run(missing_bars("C", *dec[1:4])))
    assert not [f for f in out if f[2] == "C"]
    out = fills(run(missing_bars("C", dec[0])))  # no bar at the deciding close: left out of the plan
    assert not [f for f in out if f[2] == "C"]


def test_too_few_funds_buys_nothing() -> None:
    assert fills(run(flat({"A": 10.0, "B": 24.0}), P)) == []


def test_a_late_start_buys_until_the_third_session_and_then_skips_the_year() -> None:
    prices = {"A": 10.0, "B": 24.0}
    bought = {
        start: {f[0] for f in fills(run(flat(prices, [d for d in SPAN if d >= start]))) if f[1] == "buy"}
        for start in SPAN
        if start <= date(2026, 1, 5)
    }
    assert bought[date(2025, 12, 26)] == {"2025-12-29"}
    assert bought[date(2025, 12, 29)] == {"2025-12-30"}
    assert all(not days for start, days in bought.items() if start >= date(2025, 12, 30))


def test_halted_at_the_sale_is_sold_at_the_next_bar() -> None:
    out = fills(run(missing_bars("C", date(2026, 1, 9), date(2026, 1, 12))))
    assert [f for f in out if f[1] == "sell" and f[2] == "C"] == [("2026-01-13", "sell", "C", 7)]


@pytest.mark.skipif(not STUDY.exists(), reason="docs/ is not in the Docker test image")
def test_repo_config_is_the_study() -> None:
    cfg = load_run_config(REPO_ROOT / "configs/strategies/muni_new_year.yaml")
    assert MuniNewYearParams.model_validate(cfg.params) == P
    script = STUDY.read_text("utf-8")
    listed = script.split("FUNDS = [")[1].split("]")[0]
    funds = [s.strip().strip('"') for s in listed.split(",") if s.strip()]
    assert cfg.symbols.split(",") == funds
    assert len(set(funds)) == 25
