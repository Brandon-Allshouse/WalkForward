"""Day trades of a stored model at measured costs (hand-computed)."""

from __future__ import annotations

import dataclasses
from datetime import date

import numpy as np
import pandas as pd
import pytest

from walkforward.config import CostConfig, TieredCosts
from walkforward.data.calendar import MarketCalendar
from walkforward.engine.costs import BPS, DollarVolume, TieredCostModel
from walkforward.research.intraday_costs import (
    DayTradeRules,
    day_trades,
    paired_test,
    random_controls,
    risk,
    simulate_day_trades,
)

CAL = MarketCalendar()
DAY, NEXT = date(2027, 1, 5), date(2027, 1, 6)
LABEL_COST = 8 * BPS
TABLE = TieredCosts.model_validate(
    {
        "price_floors": [100, 0],
        "tiers": [{"min_dollar_volume": 0, "half_spread_bps": [9, 9], "impact_bps": 0}],
        "lookback_sessions": 1,
        "open_spread_multiplier": 1,
        "open_impact_multiplier": 1,
        "time_of_day": [
            {"after_open": 0, "half_spread_bps": [[20, 10]]},
            {"after_open": 60, "half_spread_bps": [[4, 2]]},
            {"before_close": 30, "half_spread_bps": [[3, 1]]},
        ],
    }
)
RULES = DayTradeRules(
    equity=1000.0,
    weight=0.5,
    edge_cost_multiple=1.0,
    first_entry_minutes=60,
    exit_before_close_minutes=5,
    sale_fee_dollars=0.05,  # 1 bp of a $500 order
)


def known(value: float, *symbols: str) -> DollarVolume:
    """`value` for each symbol, known from the session before DAY on."""
    days = np.array([date(2027, 1, 4).toordinal(), DAY.toordinal()])
    return DollarVolume(dict.fromkeys(symbols, days), {s: np.array([value, value]) for s in symbols})


def predictions(rows: list[tuple[date, str, str, float, float]]) -> pd.DataFrame:
    """(session, time of the entry fill, symbol, gross prediction bps, gross label bps), held 30 minutes."""
    entry = [pd.Timestamp(f"{d} {t}", tz="America/New_York").tz_convert("UTC") for d, t, *_ in rows]
    index = pd.MultiIndex.from_arrays(
        [pd.DatetimeIndex(entry) - pd.Timedelta(minutes=1), [r[2] for r in rows]],
        names=["timestamp", "symbol"],
    )
    return pd.DataFrame(
        {
            "pred": [r[3] * BPS - LABEL_COST for r in rows],
            "label": [r[4] * BPS - LABEL_COST for r in rows],
            "label_end": pd.DatetimeIndex(entry) + pd.Timedelta(minutes=30),
        },
        index=index,
    )


def qualify(
    p: pd.DataFrame, rules: DayTradeRules = RULES, price: float = 50.0, **costs: object
) -> pd.DataFrame:
    symbols = sorted(set(p.index.get_level_values("symbol")))
    model = TieredCostModel(CostConfig.model_validate({"tiered": TABLE, **costs}), known(1e9, *symbols), CAL)
    return day_trades(p, LABEL_COST, rules, model, known(price, *symbols), CAL)


def test_cost_is_entry_plus_exit_plus_fee_at_their_times() -> None:
    p = predictions(
        [
            (DAY, "11:00", "A", 20.0, 0.0),  # midday in and out: 2 + 2 + 1
            (DAY, "15:15", "A", 20.0, 0.0),  # out at 15:45: 2 + 1 + 1
            (DAY, "10:15", "A", 90.0, 0.0),  # before the first entry time
            (DAY, "15:30", "A", 90.0, 0.0),  # would end at the close
        ]
    )
    got = qualify(p)
    assert (got["cost"] / BPS).tolist() == pytest.approx([5.0, 4.0])
    assert (got["gross_pred"] / BPS).tolist() == pytest.approx([20.0, 20.0])
    assert (qualify(p, price=100.0)["cost"] / BPS).tolist() == pytest.approx([9.0, 8.0])
    # a symbol's own calibrated half-spread wins
    own = qualify(p, half_spread_by_symbol={"A": 1.0})
    assert (own["cost"] / BPS).tolist() == pytest.approx([3.0, 3.0])


def test_trades_only_when_the_edge_clears_the_rows_own_cost() -> None:
    p = predictions([(DAY, "11:00", "A", 4.9, 0.0), (DAY, "11:00", "B", 5.1, 0.0)])
    assert qualify(p).index.get_level_values("symbol").tolist() == ["B"]
    assert qualify(p, dataclasses.replace(RULES, edge_cost_multiple=2.0)).empty


def test_unknown_price_is_not_traded_and_missing_label_end_dropped() -> None:
    p = predictions([(DAY, "11:00", "A", 90.0, 0.0), (DAY, "11:00", "B", 90.0, 0.0)])
    model = TieredCostModel(CostConfig(tiered=TABLE), known(1e9, "A", "B"), CAL)
    assert day_trades(p, LABEL_COST, RULES, model, known(50.0, "B"), CAL).index[0][1] == "B"
    p.loc[p.index[1], "label_end"] = pd.NaT
    assert day_trades(p, LABEL_COST, RULES, model, known(50.0, "B"), CAL).empty


def test_half_day_exits_before_the_early_close() -> None:
    half = date(2027, 11, 26)  # the day after Thanksgiving closes at 13:00
    p = predictions([(half, "12:15", "A", 90.0, 0.0), (half, "12:30", "A", 90.0, 0.0)])
    days = np.array([date(2027, 11, 24).toordinal()])
    dv = DollarVolume({"A": days}, {"A": np.array([1e9])})
    model = TieredCostModel(CostConfig(tiered=TABLE), dv, CAL)
    price = DollarVolume({"A": days}, {"A": np.array([50.0])})
    assert len(day_trades(p, LABEL_COST, RULES, model, price, CAL)) == 1


def test_selection_ignores_labels_and_later_rows() -> None:
    p = predictions(
        [(DAY, "11:00", "A", 20.0, 5.0), (DAY, "12:00", "B", 20.0, 5.0), (NEXT, "11:00", "A", 20.0, 5.0)]
    )
    full = qualify(p)
    changed = p.assign(label=-p["label"])
    pd.testing.assert_frame_equal(full.drop(columns="label"), qualify(changed).drop(columns="label"))
    cut = p.iloc[:2]
    pd.testing.assert_frame_equal(qualify(cut), full.iloc[:2])


def test_simulation_spends_the_settled_cash_once_a_session() -> None:
    p = predictions(
        [
            (DAY, "11:00", "A", 10.0, 30.0),
            (DAY, "12:00", "B", 10.0, -20.0),
            (DAY, "13:00", "C", 99.0, 99.0),  # both halves of the cash are spent, though A and B are sold
            (NEXT, "11:00", "C", 10.0, 15.0),
        ]
    )
    q = qualify(p)
    sim = simulate_day_trades(q, LABEL_COST, RULES, [DAY, NEXT])
    assert sim.trades["symbol"].tolist() == ["A", "B", "C"]
    assert (sim.trades["ret"] / BPS).tolist() == pytest.approx([25.0, -25.0, 10.0])
    assert (sim.daily / BPS).tolist() == pytest.approx([0.0, 5.0])
    double = simulate_day_trades(q, LABEL_COST, RULES, [DAY, NEXT], cost_multiple=2.0)
    assert double.trades["symbol"].tolist() == ["A", "B", "C"]  # the same trades, dearer
    assert (double.trades["ret"] / BPS).tolist() == pytest.approx([20.0, -30.0, 5.0])
    assert simulate_day_trades(q.iloc[:0], LABEL_COST, RULES, [DAY]).trades.empty


def test_random_controls_move_the_stock_or_the_day() -> None:
    p = predictions(
        [
            (DAY, "11:00", "A", 50.0, 40.0),
            (DAY, "11:00", "B", 0.0, 0.0),
            (DAY, "11:00", "C", 0.0, 0.0),
            (NEXT, "11:00", "A", 0.0, 40.0),
            (NEXT, "12:00", "A", 0.0, -999.0),  # another clock time: never drawn for "time"
        ]
    )
    sim = simulate_day_trades(qualify(p), LABEL_COST, RULES, [DAY, NEXT])
    got = random_controls(sim.trades, p, LABEL_COST, samples=300)
    assert got["stock"].actual == pytest.approx(40.0)
    assert got["stock"].rank == pytest.approx(2 / 3, abs=0.1)  # A is drawn a third of the time
    assert got["time"].median == pytest.approx(40.0)
    assert not got["time"].passed  # equal is not better
    assert random_controls(sim.trades.iloc[:0], p, LABEL_COST) == {}


def test_paired_test() -> None:
    days = pd.Index(CAL.sessions(date(2027, 1, 4), date(2027, 6, 30)))
    rng = np.random.default_rng(1)
    b = pd.Series(rng.normal(0, 0.01, len(days)), index=days)
    same = paired_test(2 * b, b)  # the same Sharpe at twice the size
    assert same.mean_bps == pytest.approx(0.0, abs=1e-9)
    better = paired_test(b + 0.01, b)
    assert better.mean_bps == pytest.approx(100.0)
    assert better.prob_not_better == 0.0
    assert np.isnan(paired_test(b * 0, b).tstat)
    with pytest.raises(ValueError, match="share"):
        paired_test(b.iloc[1:], b)


def test_risk() -> None:
    days = pd.Index(CAL.sessions(date(2027, 1, 4), date(2027, 3, 31)))
    steady = risk(pd.Series(0.001, index=days), samples=50)
    assert steady.log_growth == pytest.approx(252 * np.log(1.001))
    assert (steady.max_drawdown, steady.prob_half_lost, steady.prob_loss) == (0.0, 0.0, 0.0)
    assert steady.year_median == pytest.approx(1.001**252 - 1)
    ruin = pd.Series(0.0, index=days)
    ruin.iloc[5] = -0.6
    got = risk(ruin, samples=200)
    assert got.max_drawdown == pytest.approx(-0.6)
    assert got.worst_day == pytest.approx(-0.6)
    assert got.worst_month == pytest.approx(-0.6)
    assert got.prob_half_lost > 0.9  # one such day in 60: nearly every year has one
    with pytest.raises(ValueError, match="block"):
        risk(ruin.iloc[:3])


def test_rules_are_checked() -> None:
    assert dataclasses.replace(RULES, weight=0.1).entries_per_session == 10
    assert dataclasses.replace(RULES, weight=0.48).entries_per_session == 2
    with pytest.raises(ValueError, match="weight"):
        dataclasses.replace(RULES, weight=0.0)
