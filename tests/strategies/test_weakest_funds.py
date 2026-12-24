"""Yesterday's weakest funds: picks, fills and share counts by hand from made-up prices."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from tests.engine.conftest import CAL, daily, minutes, sessions
from tests.strategies.conftest import assert_causal
from walkforward.config import CostConfig, PortfolioConfig, load_run_config, load_system_config
from walkforward.data.sources.base import ACTION_COLUMNS
from walkforward.engine.backtest import Backtest, BacktestResult
from walkforward.engine.costs import DefaultCostModel
from walkforward.engine.orders import ExitReason
from walkforward.strategies.base import ADJ_FACTOR, StrategyEnv
from walkforward.strategies.weakest_funds import LAST_RETURN, WeakestFunds, WeakestFundsParams

REPO_ROOT = Path(__file__).resolve().parents[2]
STUDY = REPO_ROOT / "docs/research_journal/scripts/2026-12-22-frequent-etf-rules.py"
DAYS = sessions(date(2025, 11, 24), 9)  # Mon 24 Nov to Fri 5 Dec: Thanksgiving, and a half-day on the 28th
HALF = PortfolioConfig(
    starting_cash=1000, max_position_fraction=0.51, net_pending_sells=True, fractional_shares=True
)
FREE = DefaultCostModel(CostConfig(half_spread_bps=0))


def funds(**moves: Sequence[float]) -> pd.DataFrame:
    """Each fund starts at $100 and moves by the given percentages, all of it before the open."""
    parts = []
    for symbol, pct in moves.items():
        close = 100 * np.cumprod([1.0, *(1 + np.array(pct) / 100)])
        parts.append(daily(symbol, DAYS[: len(close)], list(close)))
    return pd.concat(parts).sort_index()


def without(bars: pd.DataFrame, symbol: str, day: date) -> pd.DataFrame:
    when = pd.DatetimeIndex(bars.index.get_level_values("timestamp")).tz_convert("America/New_York").date
    keep = ~((bars.index.get_level_values("symbol") == symbol) & (when == day))
    out: pd.DataFrame = bars[keep]
    return out


def run(
    bars: pd.DataFrame,
    n: int = 2,
    portfolio: PortfolioConfig = HALF,
    actions: pd.DataFrame | None = None,
    symbols: tuple[str, ...] = (),
) -> BacktestResult:
    p = WeakestFundsParams(n_funds=n, fractional=portfolio.fractional_shares)
    strategy = WeakestFunds(p, StrategyEnv(symbols=symbols, calendar=CAL))
    return Backtest(strategy, bars, calendar=CAL, portfolio=portfolio, cost_model=FREE, actions=actions).run()


def fills(result: BacktestResult) -> list[tuple[int, str, str, object]]:
    """(session's number in DAYS, side, symbol, shares)."""
    return [
        (
            DAYS.index(f.timestamp.tz_convert("America/New_York").date()),
            f.side.value,
            f.symbol,
            pytest.approx(f.quantity),
        )
        for f in result.portfolio.fills
    ]


def test_trade_by_hand() -> None:
    bars = funds(A=[-1, -1, 5], B=[-2, 3, 0], C=[1, -3, 0], D=[2, 2, 0])
    # Close 1: B and A are the weakest. $500 each at the closes of $98 and $99, filled at the opens of session 2.
    # There A opens at 98.01 and B at 100.94: B's 5.102 shares now cost $515, more than half. A's cost $495.
    # Close 2: C (-3%) and A (-1%). A is kept as it is: no trade. B is sold, C gets what A leaves.
    a, b = 500 / 99, 500 / 98
    a_close, b_close = 99 * 0.99, 98 * 1.03
    cash = 1000 - b * b_close
    a_bought = min(a, cash / a_close)  # B, the weaker, is bought first; A is cut to the cash that is left
    equity = 1000.0  # opens equal closes on session 2, and there are no costs
    c = min(0.5, 1 - a_bought * a_close / equity) * equity / (101 * 0.97)
    assert fills(run(bars)) == [
        (2, "buy", "B", b),
        (2, "buy", "A", a_bought),
        (3, "sell", "B", b),
        (3, "buy", "C", c),
    ]


def test_bought_at_the_next_open_not_the_close() -> None:
    bars = pd.concat(
        [daily("A", DAYS[:4], [100, 100, 97, 96], [100, 99, 98, 95]), daily("B", DAYS[:4], [50.0] * 4)]
    )
    first = run(bars.sort_index(), n=1).portfolio.fills[0]
    assert (first.symbol, first.price) == ("A", 97)


def test_kept_funds_are_never_traded_twice_and_the_holding_limit_costs_one_session() -> None:
    # A is the weakest at closes 1 to 7. Bought at open 2, the engine sells it at open 7 (five sessions), although
    # close 6 chose it again; close 7 buys it back at open 8.
    result = run(
        funds(A=[-1] * 8, B=[1] * 8), n=1, portfolio=HALF.model_copy(update={"max_position_fraction": 1.0})
    )
    assert [(d, side, s) for d, side, s, _ in fills(result)] == [
        (2, "buy", "A"),
        (7, "sell", "A"),
        (8, "buy", "A"),
    ]
    assert result.portfolio.fills[1].reason is ExitReason.FORCED_HOLDING_LIMIT


def test_ties_go_to_the_fund_listed_first() -> None:
    bars = funds(A=[-1, 0], B=[-1, 0], C=[-1, 0])
    assert {f[2] for f in fills(run(bars, symbols=("C", "B", "A")))} == {"C", "B"}
    assert {f[2] for f in fills(run(bars))} == {"A", "B"}  # no list: alphabetical


def test_a_fund_without_a_bar_at_the_close_is_not_chosen_and_is_sold() -> None:
    bars = funds(A=[-3, -3, -3, 0], B=[-1, -1, -1, 0], C=[1, 1, 1, 0])
    held = {(d, side, s) for d, side, s, _ in fills(run(without(bars, "A", DAYS[2])))}
    # Chosen at close 1; no bar on session 2, so nothing to buy there and nothing to rank. Close 3 ranks it on
    # both days' fall (-5.9%) and it is bought at open 4.
    assert not {(d, side) for d, side, s in held if s == "A" and d < 4}
    assert (4, "buy", "A") in held
    held = {(d, side, s) for d, side, s, _ in fills(run(without(bars, "A", DAYS[3])))}
    assert (2, "buy", "A") in held
    assert (4, "sell", "A") in held  # held into the gap, not ranked at close 3


def test_fewer_ranked_funds_than_places_leaves_cash() -> None:
    result = run(funds(A=[-1, 0]))
    assert fills(result) == [(2, "buy", "A", 500 / 99)]


def split(symbol: str, day: date, ratio: float) -> pd.DataFrame:
    row = ("1", symbol, day, "split", ratio, np.nan, "forward_splits")
    return pd.DataFrame([row], columns=list(ACTION_COLUMNS))


def test_split_is_no_loss_and_delays_an_order_of_that_fund_by_a_session() -> None:
    bars = funds(A=[-1, -1, 0, 1], B=[1, 1, -1, -1])
    bars[ADJ_FACTOR] = 1.0
    a = bars.index.get_level_values("symbol") == "A"

    def with_split(k: int) -> pd.DataFrame:
        """2 for 1 with ex-date `DAYS[k]`."""
        when = pd.DatetimeIndex(bars.index.get_level_values("timestamp")).tz_convert("America/New_York").date
        out = bars.copy()
        out.loc[a & (when >= DAYS[k]), ["open", "high", "low", "close"]] /= 2
        out.loc[a & (when < DAYS[k]), ADJ_FACTOR] = 0.5
        return out

    one = HALF.model_copy(update={"max_position_fraction": 1.0})
    plain = [(d, side, s) for d, side, s, _ in fills(run(bars, 1, one))]
    assert plain == [(2, "buy", "A"), (4, "sell", "A"), (4, "buy", "B")]
    got = WeakestFunds(WeakestFundsParams()).prepare(with_split(2))[LAST_RETURN]
    expected = WeakestFunds(WeakestFundsParams()).prepare(bars)[LAST_RETURN]
    pd.testing.assert_series_equal(got, expected)
    late = run(with_split(2), 1, one, split("A", DAYS[2], 2.0))  # the purchase for session 2 is cancelled
    assert fills(late)[0][:3] == (3, "buy", "A")
    held = run(with_split(3), 1, one, split("A", DAYS[3], 2.0))  # held over the split: twice the shares sold
    bought, sold = held.portfolio.fills[:2]
    assert sold.quantity == pytest.approx(2 * bought.quantity)
    assert held.final_equity == pytest.approx(run(bars, 1, one).final_equity)


def noisy(n: int = 9) -> pd.DataFrame:
    rng = np.random.default_rng(7)
    return funds(**{s: rng.normal(0, 1, n - 1).tolist() for s in "ABCDEF"})


def test_features_and_fills_do_not_change_when_the_future_is_cut_off() -> None:
    bars = noisy()
    assert_causal(lambda: WeakestFunds(WeakestFundsParams()), bars, range(1, 9))
    full = run(bars)
    assert len(full.portfolio.fills) > 6
    stamps = bars.index.get_level_values("timestamp")
    for cut in stamps.unique():
        part = run(bars[stamps <= cut])
        assert part.portfolio.fills == [f for f in full.portfolio.fills if f.timestamp <= cut], cut


def test_intraday_bars_are_refused_and_no_bars_are_fine() -> None:
    strategy = WeakestFunds(WeakestFundsParams())
    with pytest.raises(ValueError, match="daily bars"):
        strategy.prepare(minutes("A", DAYS[0]))
    assert strategy.prepare(noisy().iloc[:0]).empty


def test_repo_config() -> None:
    cfg = load_run_config(REPO_ROOT / "configs/strategies/weakest_funds.yaml")
    assert WeakestFundsParams.model_validate(cfg.params) == WeakestFundsParams(n_funds=3, fractional=True)
    base = load_system_config(REPO_ROOT / "configs/system.yaml")
    portfolio = cfg.trading_portfolio(base.portfolio)
    assert portfolio.fractional_shares
    assert 1 / 3 < portfolio.max_position_fraction < 0.35
    fitted = base.costs.model_copy(update={"half_spread_by_symbol": {"XLE": 9.0}})
    assert cfg.costs == {}  # the normal costs: the lower ones were refused on 2026-12-24
    assert cfg.resolved_costs(fitted).half_spread_for("XLE") == 9.0


@pytest.mark.skipif(not STUDY.exists(), reason="docs/ is not in the Docker test image")
def test_repo_config_has_the_study_funds() -> None:
    script = STUDY.read_text("utf-8")
    listed = [script.split(f"\n{name} = [")[1].split("]")[0] for name in ("SECTORS", "INDUSTRIES")]
    study = [s.strip().strip('"') for part in listed for s in part.split(",")]
    cfg = load_run_config(REPO_ROOT / "configs/strategies/weakest_funds.yaml")
    assert cfg.symbols.split(",") == study
    assert len(study) == 16
