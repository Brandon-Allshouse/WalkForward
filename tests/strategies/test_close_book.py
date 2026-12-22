"""The staggered close-to-close book: fills, fixed holds, no repeats, splits, dead tickers, no lookahead."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Any

import numpy as np
import pandas as pd
import pytest

from tests.engine.conftest import CAL, daily, sessions
from walkforward.config import CostConfig, PortfolioConfig
from walkforward.data.sources.base import ACTION_COLUMNS
from walkforward.engine.backtest import Backtest, Ending
from walkforward.engine.costs import DefaultCostModel
from walkforward.engine.orders import ExitReason
from walkforward.research.intraday_entry import session_points
from walkforward.research.runner import WarmupGate
from walkforward.strategies.base import ADJ_FACTOR, CLOSE, SESSION_POINT, StrategyEnv
from walkforward.strategies.close_book import CloseBook, CloseBookParams, adjusted_volume, life_keys

NY = "America/New_York"
D = sessions(date(2024, 1, 2), 24)


class Top(CloseBook[CloseBookParams]):
    """Picks the highest closes."""

    name = "top"
    params_model = CloseBookParams
    signal_columns = ("level",)

    def signals(self, close: pd.Series, volume: pd.Series, keys: list[np.ndarray]) -> pd.DataFrame:
        return pd.DataFrame({"level": close})

    def pick(self, symbols: np.ndarray, values: dict[str, np.ndarray], free: np.ndarray) -> list[str]:
        order = np.argsort(-values["level"], kind="stable")
        return [str(symbols[i]) for i in order if free[i]][: self.p.n_per_session]


def points(closes: Mapping[str, list[float]], factor: float = 1.0) -> pd.DataFrame:
    """Open and close points; opens are 1 above the close, so a fill shows where it happened."""
    d = pd.concat([daily(s, D[: len(c)], [x + 1 for x in c], c) for s, c in closes.items()]).sort_index()
    d[ADJ_FACTOR] = factor
    return session_points(d, CAL)


def strategy(symbols: str, **params: Any) -> Top:
    uni = pd.DataFrame({"effective_date": D[0], "rank": range(len(symbols)), "symbol": list(symbols)})
    return Top(CloseBookParams(**{"n_per_session": 1, **params}), StrategyEnv(calendar=CAL, universe=uni))


def run(s: Any, bars: pd.DataFrame, cap: int = 7, **kw: Any) -> Any:
    return Backtest(
        s,
        bars,
        calendar=CAL,
        portfolio=PortfolioConfig(
            net_pending_sells=True, max_holding_days=cap, max_position_fraction=1.0, starting_cash=1e6
        ),
        cost_model=DefaultCostModel(CostConfig(half_spread_bps=0.0)),
        **kw,
    ).run()


def rows(result: Any) -> list[tuple[int, int, str, str]]:
    return [
        (D.index(t.date()), t.hour, f.symbol, f.side.value)
        for f in result.portfolio.fills
        for t in [f.timestamp.tz_convert(NY)]
    ]


EIGHT = {s: [float(100 - i)] * 20 for i, s in enumerate("ABCDEFGH")}


def test_each_name_is_held_exactly_six_closes_and_never_forced_out() -> None:
    r = run(strategy("ABCDEFGH"), points(EIGHT))
    # A is picked at D[0]'s close, bought at D[1]'s, sold six closes later at D[7]'s; B one session later...
    got = [x for x in rows(r) if x[0] <= 8]
    # and once sold, A is free to be picked again
    want = [(i + 1, 16, s, "buy") for i, s in enumerate("ABCDEFGA")]
    want += [(7, 16, "A", "sell"), (8, 16, "B", "sell")]
    assert sorted(got) == sorted(want)
    assert r.forced_exits.empty
    assert {h for _, h, _, _ in rows(r)} == {16}  # nothing trades at an open


def test_a_name_in_the_book_is_not_picked_again_before_its_sale() -> None:
    """With one name it is bought, held six closes, sold, and bought again at the next close."""
    r = run(strategy("A"), points({"A": [100.0] * 16}))
    assert rows(r) == [(1, 16, "A", "buy"), (7, 16, "A", "sell"), (8, 16, "A", "buy"), (14, 16, "A", "sell"),
                       (15, 16, "A", "buy")]  # fmt: skip


def test_a_cap_of_six_would_sell_at_the_open() -> None:
    r = run(strategy("A"), points({"A": [100.0] * 10}), cap=6)
    assert rows(r)[:2] == [(1, 16, "A", "buy"), (7, 9, "A", "sell")]
    assert r.portfolio.fills[1].reason is ExitReason.FORCED_HOLDING_LIMIT


def test_weights_are_one_slot_and_positions_are_not_resized() -> None:
    closes = {**EIGHT, "A": [100.0, 100.0, *[200.0] * 18]}
    r = run(strategy("ABCDEFGH"), points(closes))
    a = [f for f in r.portfolio.fills if f.symbol == "A"][:2]
    assert [f.quantity for f in a] == [1650, 1650]  # 1/6 of 1,000,000 at the open's 101, sold whole
    assert r.equity["gross"].max() <= r.equity["equity"].max()


def test_a_run_starts_with_every_tranche_of_the_warm_up() -> None:
    r = run(WarmupGate(strategy("ABCDEFGH"), D[6]), points(EIGHT))
    first = [x for x in rows(r) if x[0] <= 7]
    # at D[6]'s open the tranches of D[0]..D[5] are live; A's is sold on schedule at D[7]'s close
    assert first[:6] == [(6, 16, s, "buy") for s in "ABCDEF"]
    assert sorted(first[6:]) == [(7, 16, "A", "sell"), (7, 16, "G", "buy")]


def test_a_session_without_picks_leaves_its_slot_in_cash() -> None:
    """Below the price floor nothing qualifies, and the older tranches still run out."""
    r = run(strategy("A", hold_sessions=2), points({"A": [100.0, 100.0, 9.0, 9.0, 9.0, 9.0]}))
    assert rows(r) == [(1, 16, "A", "buy"), (3, 16, "A", "sell")]


def test_a_halted_name_is_bought_when_it_trades_again() -> None:
    bars = points({"A": [100.0] * 8, "B": [50.0] * 8})
    day = pd.DatetimeIndex(bars.index.get_level_values("timestamp")).tz_convert(NY).date
    gone = (bars.index.get_level_values("symbol") == "A") & (day == D[1])
    r = run(strategy("AB", hold_sessions=3), bars[~gone])
    a = [x for x in rows(r) if x[2] == "A"]
    assert a[:2] == [(2, 16, "A", "buy"), (4, 16, "A", "sell")]  # sold with its tranche


def test_a_dead_ticker_is_settled_once_and_a_split_is_sold_whole() -> None:
    closes = {"A": [100.0] * 5, "B": [90.0] * 3 + [45.0] * 13, "C": [10.0] * 16}
    split = pd.DataFrame([("s", "B", D[3], "split", 2.0, 0.0, "")], columns=list(ACTION_COLUMNS))
    r = run(strategy("ABC"), points(closes), endings={"A": [Ending(D[4], 0.3)]}, actions=split)
    a = [f for f in r.portfolio.fills if f.symbol == "A"]
    assert [f.reason for f in a] == [ExitReason.STRATEGY, ExitReason.DELISTED]
    assert a[1].price == pytest.approx(70.0)
    bought, sold = [f for f in r.portfolio.fills if f.symbol == "B"][:2]
    assert sold.quantity == 2 * bought.quantity


def test_decisions_ignore_the_future() -> None:
    changed = {s: c[:4] + [x * (i + 1) for x in c[4:]] for i, (s, c) in enumerate(EIGHT.items())}
    cut = CAL.open_close(D[3])[1]

    def orders(r: Any) -> list[tuple[Any, ...]]:
        return [(o.submitted_at, o.symbol, o.side, o.quantity) for o in r.orders if o.submitted_at <= cut]

    base = orders(run(strategy("ABCDEFGH"), points(EIGHT)))
    assert len(base) == 3
    assert base == orders(run(strategy("ABCDEFGH"), points(changed)))


def test_signals_only_on_traded_closes() -> None:
    bars = points({"A": [100.0] * 4})
    bars.loc[bars.index.get_level_values("timestamp") == CAL.open_close(D[2])[1], "volume"] = 0
    level = strategy("A").prepare(bars)["level"]
    assert level[bars[SESSION_POINT] != CLOSE].isna().all()
    assert level[bars[SESSION_POINT] == CLOSE].isna().tolist() == [False, False, True, False]


def test_a_long_break_starts_a_new_life_and_a_short_one_does_not() -> None:
    a = daily("A", [*D[:3], *D[8:10]], [1.0] * 5)
    index = pd.concat([daily("S", D, [1.0] * len(D)), a]).sort_index().index
    assert isinstance(index, pd.MultiIndex)
    for gap, want in ((5, [0, 0, 0, 0, 0]), (4, [0, 0, 0, 1, 1])):  # five sessions missed
        symbols, life = life_keys(index, gap)
        assert life[symbols == "A"].tolist() == want
        assert not life[symbols == "S"].any()


def test_adjusted_volume_restates_earlier_volumes_after_a_split() -> None:
    bars = daily("A", D[:2], [100.0, 50.0])
    assert adjusted_volume(bars).tolist() == [1e6, 1e6]
    bars[ADJ_FACTOR] = [0.5, 1.0]  # 2:1 on the second day
    assert adjusted_volume(bars).tolist() == [2e6, 1e6]


def test_requirements_and_bounds() -> None:
    s = strategy("A")
    assert s.entry_candidates(points({"A": [100.0]})) == set()
    with pytest.raises(ValueError, match="intraday_entry"):
        s.prepare(daily("A", D[:2], [1.0, 1.0]))
    with pytest.raises(ValueError, match="stock universe"):
        run(Top(CloseBookParams(), StrategyEnv()), points({"A": [100.0]}))
    with pytest.raises(ValueError, match="less than or equal to 6"):
        CloseBookParams(hold_sessions=7)  # the engine would sell it at the open
