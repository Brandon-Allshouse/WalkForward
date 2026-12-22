"""Robustness statistics (SPEC §7.2) on hand-built inputs."""

from __future__ import annotations

import itertools
import math
from datetime import date

import numpy as np
import pandas as pd
import pytest

from tests.engine.conftest import Scripted, daily, minutes, once, sessions
from walkforward.engine.backtest import Backtest, Ending
from walkforward.engine.dataview import DataView
from walkforward.engine.orders import Order, Side
from walkforward.research import robustness
from walkforward.strategies.base import Context, Decision

D = sessions(date(2024, 1, 2), 30)


def test_check_to_dict() -> None:
    c = robustness.Check("x", None, math.nan, math.inf, "detail")
    assert c.to_dict() == {"name": "x", "passed": None, "value": None, "threshold": None, "detail": "detail"}
    assert robustness.Check("y", True, 1.5, 0.0, "").to_dict()["value"] == 1.5


# ---------------------------------------------------------------- bootstrap
def test_block_indices_are_circular_blocks() -> None:
    idx = robustness.block_bootstrap_indices(10, 4, 3, np.random.default_rng(0))
    assert idx.shape == (4, 10)
    for row in idx:
        for start in range(0, 9, 3):
            block = row[start : start + 3]
            assert all((b - a) % 10 == 1 for a, b in itertools.pairwise(block))


def test_bootstrap_interval_and_determinism() -> None:
    rng = np.random.default_rng(1)
    good = pd.Series(0.002 + 0.005 * rng.standard_normal(500))
    a = robustness.bootstrap(good, samples=300, block=5, confidence=0.9, seed=3)
    b = robustness.bootstrap(good, samples=300, block=5, confidence=0.9, seed=3)
    assert a == b
    assert a.sharpe_low < a.sharpe_median < a.sharpe_high
    assert a.sharpe_low > 0
    assert a.prob_sharpe_positive == 1.0
    assert a.drawdown_low <= a.drawdown_median <= a.drawdown_high <= 0
    bad = robustness.bootstrap(-good, samples=300, block=5, seed=3)
    assert bad.sharpe_high < 0
    assert bad.prob_sharpe_positive == 0.0
    flat = robustness.bootstrap(pd.Series([0.0, 0.0, 0.0]), samples=20, block=10)
    assert flat.sharpe_median == 0.0
    nan = robustness.bootstrap(pd.Series([0.01]))
    assert math.isnan(nan.sharpe_low)


# ---------------------------------------------------------------- random entries
def rising_minutes() -> pd.DataFrame:
    """Three sessions of 1-minute bars rising 0.01 per bar across sessions."""
    frames = []
    for k, d in enumerate(D[:3]):
        offset = k * 390

        def px(i: int, offset: int = offset) -> float:
            return 100 + 0.01 * (offset + i)

        frames.append(minutes("X", d, px))
    return pd.concat(frames)


def trades_frame(rows: list[dict[str, object]]) -> pd.DataFrame:
    return pd.DataFrame(rows)


def one_trade(
    bars: pd.DataFrame, i0: int, i1: int, pnl: float, side: str = "long", symbol: str = "X"
) -> dict[str, object]:
    stamps = bars.index.get_level_values("timestamp")
    return {
        "symbol": symbol,
        "side": side,
        "quantity": 100.0,
        "entry_price": 100.0,
        "entry_time": stamps[i0],
        "exit_time": stamps[i1],
        "sessions_held": 0,
        "pnl": pnl,
    }


def test_random_entries_by_hand() -> None:
    bars = rising_minutes()
    # Price rises 0.01 per bar from ~100: a 10-bar long earns about 0.1% of $10,000 = $10 at random.
    good = trades_frame([one_trade(bars, 0, 10, 50.0)])
    r = robustness.random_entry_benchmark(good, bars, samples=200, round_trip_cost=0.0, seed=0)
    assert r.trades == 1
    assert r.skipped == 0
    assert 9.0 < r.median < 10.1
    assert r.actual == 50.0
    assert r.percentile_rank == 1.0
    assert r.actual > r.threshold
    bad = trades_frame([one_trade(bars, 0, 10, 1.0)])
    assert (
        robustness.random_entry_benchmark(bad, bars, samples=200, round_trip_cost=0.0).percentile_rank == 0.0
    )
    costly = robustness.random_entry_benchmark(good, bars, samples=200, round_trip_cost=0.01, seed=0)
    assert costly.median == pytest.approx(r.median - 100.0, abs=0.5)  # 1% of $10,000
    short = trades_frame([one_trade(bars, 0, 10, 0.0, side="short")])
    assert robustness.random_entry_benchmark(short, bars, samples=50, round_trip_cost=0.0).median < 0


def test_random_entries_stay_inside_one_session_for_intraday_trades() -> None:
    bars = rising_minutes()
    # A 389-bar intraday trade only fits at the very first bar of a session.
    t = trades_frame([one_trade(bars, 0, 389, 0.0)])
    r = robustness.random_entry_benchmark(t, bars, samples=100, round_trip_cost=0.0)
    opens = bars["open"].to_numpy()
    possible = {round(10_000 * (opens[k * 390 + 389] / opens[k * 390] - 1), 6) for k in range(3)}
    assert round(r.median, 6) in possible


def test_random_entries_edge_cases() -> None:
    bars = rising_minutes()
    empty = robustness.random_entry_benchmark(pd.DataFrame(), bars)
    assert (empty.trades, empty.actual) == (0, 0.0)
    assert math.isnan(empty.threshold)
    unknown = trades_frame([one_trade(bars, 0, 10, 1.0, symbol="Z") | {"symbol": "Z"}])
    r = robustness.random_entry_benchmark(unknown, bars)
    assert (r.trades, r.skipped) == (0, 1)
    assert math.isnan(r.percentile_rank)
    too_long = one_trade(bars, 0, len(bars) - 1, 1.0) | {"sessions_held": 0}
    r = robustness.random_entry_benchmark(trades_frame([too_long]), bars)
    assert r.skipped == 1


def held(bars: pd.DataFrame, n_bars: int, side: str = "long") -> pd.DataFrame:
    """A real trade over the first `n_bars` bars, $10,000, P&L 0."""
    t = one_trade(bars, 0, n_bars, 0.0, side=side)
    return trades_frame([t | {"sessions_held": n_bars}])


def test_random_holds_across_a_split_count_the_new_shares() -> None:
    """1:20 reverse split at an unchanged value: raw prices would show +1,900%."""
    bars = daily("X", D[:6], [5.0, 5.0, 5.0, 100.0, 100.0, 100.0])
    split = pd.DataFrame([{"symbol": "X", "ex_date": D[3], "kind": "split", "ratio": 0.05, "amount": 0.0}])
    dividend = split.assign(kind="dividend", ratio=1.0, amount=1.0)
    actions = pd.concat([split, dividend], ignore_index=True)
    r = robustness.random_entry_benchmark(held(bars, 2), bars, round_trip_cost=0.0, actions=actions)
    assert r.threshold == pytest.approx(0.0)
    assert r.median == pytest.approx(0.0)
    raw = robustness.random_entry_benchmark(held(bars, 2), bars, round_trip_cost=0.0)
    assert raw.threshold == pytest.approx(190_000)


def test_random_holds_end_with_the_ticker() -> None:
    """X dies at $10 after D[2] with a 30% loss; its ticker comes back at $80 as another company."""
    first = daily("X", D[:3], [10.0, 10.0, 10.0])
    filler = daily("X", D[3:5], [10.0, 10.0], volume=0.0)
    second = daily("X", D[5:6], [80.0])
    bars = pd.concat([first, filler, second])
    endings = {"X": [Ending(D[2], 0.3), Ending(date(2000, 1, 3), 1.0)]}
    r = robustness.random_entry_benchmark(held(bars, 3), bars, round_trip_cost=0.0, endings=endings)
    assert r.median == r.threshold == pytest.approx(-3_000)  # every 3-bar hold in the first life ends there
    short = robustness.random_entry_benchmark(
        held(bars, 3, "short"), bars, round_trip_cost=0.0, endings=endings
    )
    assert short.median == short.threshold == pytest.approx(0.0)
    inside = robustness.random_entry_benchmark(
        held(bars, 1), bars, samples=300, round_trip_cost=0.0, endings=endings
    )
    assert inside.threshold == pytest.approx(0.0)  # some holds end inside the life at $10
    assert inside.median in (pytest.approx(0.0), pytest.approx(-3_000))


# ---------------------------------------------------------------- delay
def test_delayed_strategy_submits_one_bar_later() -> None:
    bars = daily("X", D[:5], [10.0, 11.0, 12.0, 13.0, 14.0])
    seen: list[date] = []

    def script(ctx: Context, data: DataView) -> Decision:
        seen.append(ctx.session)
        return [Order("X", Side.BUY, 1)] if len(seen) == 1 else None

    inner = Scripted(script)
    r = Backtest(robustness.Delayed(inner, 1), bars).run()
    (fill,) = r.portfolio.fills
    assert fill.reference_price == 12.0  # decided on D0, sent on D1, filled at D2's open
    base = Backtest(Scripted(once(Order("X", Side.BUY, 1))), bars).run()
    assert base.portfolio.fills[0].reference_price == 11.0


def test_delayed_passes_hooks_through() -> None:
    calls: list[str] = []

    class Inner(Scripted):
        def prepare(self, bars: pd.DataFrame) -> pd.DataFrame:
            calls.append("prepare")
            return pd.DataFrame({"f": 1.0}, index=bars.index)

        def on_start(self, ctx: Context) -> None:
            calls.append("start")

        def on_end(self, ctx: Context) -> None:
            calls.append("end")

        def required_symbols(self) -> list[str]:
            return ["H"]

    inner = Inner(lambda c, d: None, horizon="overnight")
    wrapped = robustness.Delayed(inner, 2)
    assert (wrapped.horizon, wrapped.name, wrapped.required_symbols()) == (
        "overnight",
        "scripted+delay2",
        ["H"],
    )
    Backtest(wrapped, daily("X", D[:3], [1.0, 1.0, 1.0])).run()
    assert calls == ["prepare", "start", "end"]
    with pytest.raises(ValueError, match="at least one bar"):
        robustness.Delayed(inner, 0)


# ---------------------------------------------------------------- sub-periods
def test_sub_period_consistency_by_hand() -> None:
    days = [date(2024, 1, 2), date(2024, 1, 3), date(2024, 2, 1), date(2024, 4, 1), date(2024, 4, 2)]
    eq = pd.Series([110.0, 105.0, 125.0, 120.0, 130.0], index=days)
    s = robustness.sub_period_consistency(eq, 100.0, top_days=2)
    assert s.monthly.to_dict() == {"2024-01": 5.0, "2024-02": 20.0, "2024-04": 5.0}
    assert s.quarterly.to_dict() == {"2024Q1": 25.0, "2024Q2": 5.0}
    assert s.positive_month_share == 1.0
    assert s.positive_quarter_share == 1.0
    assert s.top_days_share == pytest.approx((20 + 10) / 30)
    losing = robustness.sub_period_consistency(pd.Series([90.0], index=[days[0]]), 100.0)
    assert math.isnan(losing.top_days_share)
    assert losing.positive_month_share == 0.0
    empty = robustness.sub_period_consistency(pd.Series(dtype=float), 100.0)
    assert empty.monthly.empty
    assert math.isnan(empty.positive_month_share)


# ---------------------------------------------------------------- plateau
SWEEP = {"a": [1, 2, 3], "b": [10, 20]}


def test_plateau_neighbours() -> None:
    score = {(1, 10): 0.5, (2, 10): 1.0, (3, 10): 0.7, (1, 20): 0.1, (2, 20): 0.9, (3, 20): -0.2}
    points = [({"a": a, "b": b, "fixed": 0}, v) for (a, b), v in score.items()]
    p = robustness.plateau(points, SWEEP)
    assert p.best_params == {"a": 2, "b": 10, "fixed": 0}
    assert p.neighbours == 3  # (1,10), (3,10), (2,20)
    assert p.neighbour_mean == pytest.approx((0.5 + 0.7 + 0.9) / 3)
    assert p.ratio == pytest.approx(0.7)


def test_plateau_edge_cases() -> None:
    assert math.isnan(robustness.plateau([], SWEEP).ratio)
    assert math.isnan(robustness.plateau([({"a": 1, "b": 10}, math.nan)], SWEEP).best)
    single = robustness.plateau([({"a": 1, "b": 10}, 1.0)], SWEEP)
    assert single.neighbours == 0
    assert math.isnan(single.ratio)
    negative = robustness.plateau([({"a": 1, "b": 10}, -1.0), ({"a": 2, "b": 10}, -2.0)], SWEEP)
    assert negative.neighbours == 1
    assert math.isnan(negative.ratio)
