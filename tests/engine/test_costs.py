"""Tests for the default cost model against hand-computed values."""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from tests.engine.conftest import CAL, daily, sessions
from walkforward.config import CostConfig, ExecutionConfig, PortfolioConfig, TieredCosts
from walkforward.engine.backtest import Backtest
from walkforward.engine.costs import (
    DefaultCostModel,
    DollarVolume,
    TieredCostModel,
    build_cost_model,
    fill_price,
    trailing_dollar_volume,
)
from walkforward.engine.orders import Side
from walkforward.strategies.buy_hold import BuyAndHold


def test_spread_only_below_participation_threshold() -> None:
    m = DefaultCostModel()
    assert m.slippage_bps("SPY", 100, 400.0, 1e6) == pytest.approx(4.0)  # 0.01% of volume


def test_participation_penalty() -> None:
    m = DefaultCostModel()
    # 3% of volume: 2 percentage points above the 1% threshold x 5 bps = 10 bps extra.
    assert m.slippage_bps("SPY", 30_000, 400.0, 1e6) == pytest.approx(14.0)
    assert m.slippage_bps("SPY", 1, 400.0, 0.0) == pytest.approx(4.0 + 5.0 * 99)  # no volume: 100%


def test_multiplier_scales_everything() -> None:
    m = DefaultCostModel(CostConfig(commission_per_share=0.01, multiplier=2.0))
    assert m.slippage_bps("SPY", 100, 400.0, 1e6) == pytest.approx(8.0)
    assert m.commission(100) == pytest.approx(2.0)
    assert m.borrow_fee(252_000) == pytest.approx(10.0)  # 252k x 0.5% / 252 x 2


def test_defaults_commission_and_borrow() -> None:
    m = DefaultCostModel()
    assert m.commission(1000) == 0.0
    assert m.borrow_fee(-252_000) == pytest.approx(5.0)


def test_fill_price_direction() -> None:
    assert fill_price(Side.BUY, 100.0, 4.0) == pytest.approx(100.04)
    assert fill_price(Side.SELL, 100.0, 4.0) == pytest.approx(99.96)


# ---------------------------------------------------------------- costs by liquidity and price
TABLE = TieredCosts.model_validate(
    {
        "price_floors": [10, 0],
        "tiers": [
            {"min_dollar_volume": 10e6, "half_spread_bps": [10, 20], "impact_bps": 16},
            {"min_dollar_volume": 0, "half_spread_bps": [40, 80], "impact_bps": 45},
        ],
        "lookback_sessions": 2,
        "open_spread_multiplier": 1.5,
        "open_impact_multiplier": 2.0,
    }
)
DAYS = sessions(date(2024, 1, 2), 5)
MIDDAY = pd.Timestamp("2024-01-04 12:00", tz="America/New_York")


def tiered(volume: float = 20e6, **costs: object) -> TieredCostModel:
    """X averaged `volume` dollars a day up to the second session (2024-01-03)."""
    known = [d.toordinal() for d in DAYS[:2]]
    dv = DollarVolume({"X": pd.Series(known).to_numpy()}, {"X": pd.Series([volume, volume]).to_numpy()})
    return TieredCostModel(CostConfig.model_validate({"tiered": TABLE, **costs}), dv, CAL)


def test_tiered_spread_and_impact_by_hand() -> None:
    # $20m a day, $50: 10 bps. 2,000 shares = $100k = 0.5% of the day: 16 x sqrt(0.5) = 11.3137.
    assert tiered().slippage_bps("X", 2000, 50.0, 1e9, MIDDAY) == pytest.approx(10 + 11.313708)
    # $1m a day: 40 bps and 45 x sqrt(1) for a $10k order.
    assert tiered(1e6).slippage_bps("X", 200, 50.0, 1e9, MIDDAY) == pytest.approx(85.0)
    # below the $10 floor: the dearer column
    assert tiered().slippage_bps("X", 0, 9.99, 1e9, MIDDAY) == pytest.approx(20.0)
    assert tiered().slippage_bps("X", 0, 10.0, 1e9, MIDDAY) == pytest.approx(10.0)


def test_tiered_multiplier_override_and_participation() -> None:
    assert tiered(multiplier=2.0).slippage_bps("X", 2000, 50.0, 1e9, MIDDAY) == pytest.approx(42.627417)
    own = tiered(half_spread_by_symbol={"X": 1.0})
    assert own.slippage_bps("X", 0, 50.0, 1e9, MIDDAY) == pytest.approx(1.0)
    # 3% of the bar's volume: 2 points over the threshold x 5 bps, on top of spread and impact
    assert tiered().slippage_bps("X", 2000, 50.0, 2000 / 0.03, MIDDAY) == pytest.approx(31.313708)


def test_tiered_open_costs_more_only_at_the_sessions_opening_price() -> None:
    dear = 10 * 1.5 + 11.313708 * 2
    for start in ("2024-01-04 00:00", "2024-01-04 09:30"):  # a daily bar, the first minute bar
        ts = pd.Timestamp(start, tz="America/New_York").tz_convert("UTC")
        assert tiered().slippage_bps("X", 2000, 50.0, 1e9, ts, at_bar_open=True) == pytest.approx(dear)
        assert tiered().slippage_bps("X", 2000, 50.0, 1e9, ts) == pytest.approx(21.313708)
    assert tiered().slippage_bps("X", 2000, 50.0, 1e9, MIDDAY, at_bar_open=True) == pytest.approx(21.313708)


def test_tiered_unknown_volume_is_the_dearest_tier() -> None:
    m = tiered()
    assert m.slippage_bps("NEW", 1, 50.0, 1e9, MIDDAY) == pytest.approx(40 + 45 * 10)
    first = pd.Timestamp("2024-01-02 12:00", tz="America/New_York")  # nothing known before it
    assert m.slippage_bps("X", 1, 50.0, 1e9, first) == pytest.approx(40 + 45 * 10)


def test_trailing_dollar_volume_by_hand() -> None:
    bars = daily("X", [DAYS[1], DAYS[2], DAYS[4]], [10.0, 20.0, 30.0], volume=100.0)
    days, means = trailing_dollar_volume(bars, DAYS, 2)
    assert list(days) == [d.toordinal() for d in DAYS[1:]]
    # 1000, then (1000 + 2000) / 2, a session without a bar counts as 0, then (0 + 3000) / 2
    assert list(means) == [1000.0, 1500.0, 1000.0, 1500.0]
    dv = DollarVolume({"X": days}, {"X": means})
    assert dv.before("X", DAYS[1]) == 0.0
    assert dv.before("X", DAYS[2]) == 1000.0  # the session's own volume is never used
    assert dv.before("X", DAYS[3]) == 1500.0
    empty = trailing_dollar_volume(bars.iloc[:0], DAYS, 2)
    assert len(empty[0]) == len(empty[1]) == 0


def test_trailing_dollar_volume_has_no_lookahead() -> None:
    closes = [10.0, 20.0, 30.0, 40.0, 50.0]
    full = trailing_dollar_volume(daily("X", DAYS, closes), DAYS, 3)
    for k in range(1, 5):
        cut = trailing_dollar_volume(daily("X", DAYS[:k], closes[:k]), DAYS[:k], 3)
        assert list(cut[1]) == list(full[1][:k])


def test_a_table_is_never_silently_ignored() -> None:
    config = CostConfig(tiered=TABLE)
    with pytest.raises(ValueError, match="TieredCostModel"):
        DefaultCostModel(config)
    with pytest.raises(ValueError, match="TieredCostModel"):
        DefaultCostModel(CostConfig.model_validate({"tiers_file": "x.yaml"}))
    with pytest.raises(ValueError, match="dollar volumes"):
        build_cost_model(config, None, CAL)
    with pytest.raises(ValueError, match=r"costs\.tiered"):
        TieredCostModel(CostConfig(), DollarVolume({}, {}), CAL)
    with pytest.raises(ValueError, match="timestamp"):
        tiered().slippage_bps("X", 1, 50.0, 1e9)
    assert type(build_cost_model(CostConfig(), None, CAL)) is DefaultCostModel


def test_backtest_charges_the_opening_cost_of_the_tier() -> None:
    bars = daily("X", DAYS, [100.0] * 5, volume=1e6)  # $100m a day
    dv = DollarVolume(*({"X": a} for a in trailing_dollar_volume(bars, DAYS, 2)))
    result = Backtest(
        BuyAndHold("X"),
        bars,
        calendar=CAL,
        portfolio=PortfolioConfig(starting_cash=10_000),
        execution=ExecutionConfig(),
        cost_model=TieredCostModel(CostConfig(tiered=TABLE), dv, CAL),
    ).run()
    fill = result.fills.iloc[0]
    pct = 100 * fill["quantity"] * 100.0 / 100e6
    # the broker prices the order's full size, before cutting it to the cash
    order = result.orders[0].quantity
    expected = 10 * 1.5 + 16 * (100 * order * 100.0 / 100e6) ** 0.5 * 2
    assert pct <= 100 * order * 100.0 / 100e6
    assert fill["price"] == pytest.approx(100 * (1 + expected / 1e4))


BY_TIME = TABLE.model_dump() | {
    "time_of_day": [
        {"after_open": 0, "half_spread_bps": [[50, 60], [70, 80]]},
        {"after_open": 15, "half_spread_bps": [[20, 30], [40, 50]]},
        {"before_close": 30, "half_spread_bps": [[5, 6], [7, 8]]},
    ]
}


@pytest.mark.parametrize(
    ("when", "price", "expected"),
    [
        ("2024-01-04 09:30", 50.0, 50.0),  # not multiplied by 1.5: the bucket is the open's own spread
        ("2024-01-04 09:44", 50.0, 50.0),
        ("2024-01-04 09:45", 50.0, 20.0),
        ("2024-01-04 09:45", 5.0, 30.0),
        ("2024-01-04 15:29", 50.0, 20.0),
        ("2024-01-04 15:30", 50.0, 5.0),
        ("2024-07-03 12:29", 50.0, 20.0),  # closes at 13:00
        ("2024-07-03 12:30", 50.0, 5.0),
        ("2024-01-04 00:00", 50.0, 50.0),  # a daily bar: no time known, the open's
    ],
)
def test_half_spread_by_time_of_day(when: str, price: float, expected: float) -> None:
    m = tiered(tiered=BY_TIME)
    stamp = pd.Timestamp(when, tz="America/New_York").tz_convert("UTC")
    assert m.slippage_bps("X", 0, price, 1e9, stamp, at_bar_open=True) == pytest.approx(expected)


def test_time_of_day_uses_the_tier_and_keeps_a_symbols_own_spread() -> None:
    stamp = pd.Timestamp("2024-01-04 09:30", tz="America/New_York")
    assert tiered(1e6, tiered=BY_TIME).slippage_bps("X", 0, 50.0, 1e9, stamp) == pytest.approx(70.0)
    own = tiered(tiered=BY_TIME, half_spread_by_symbol={"X": 2.0}, multiplier=2.0)
    assert own.slippage_bps("X", 0, 50.0, 1e9, stamp, at_bar_open=True) == pytest.approx(2 * 2 * 1.5)
    assert own.slippage_bps("X", 0, 50.0, 1e9, MIDDAY) == pytest.approx(4.0)


def test_time_of_day_is_opt_in_and_checked() -> None:
    assert "time_of_day" not in TABLE.model_dump(mode="json")  # stored runs keep their hashes
    assert TieredCosts.model_validate(BY_TIME).model_dump()["time_of_day"] is not None
    row = [[1, 2], [3, 4]]

    def table(*buckets: dict[str, object]) -> None:
        TieredCosts.model_validate(TABLE.model_dump() | {"time_of_day": list(buckets)})

    with pytest.raises(ValueError, match="exactly one"):
        table({"half_spread_bps": row})
    with pytest.raises(ValueError, match="after_open: 0"):
        table({"after_open": 5, "half_spread_bps": row})
    with pytest.raises(ValueError, match="after_open: 0"):
        table({"before_close": 5, "half_spread_bps": row}, {"after_open": 0, "half_spread_bps": row})
    with pytest.raises(ValueError, match="time order"):
        table({"after_open": 0, "half_spread_bps": row}, {"after_open": 0, "half_spread_bps": row})
    with pytest.raises(ValueError, match="time order"):
        table(
            {"after_open": 0, "half_spread_bps": row},
            {"before_close": 5, "half_spread_bps": row},
            {"before_close": 30, "half_spread_bps": row},
        )
    with pytest.raises(ValueError, match="one row per tier"):
        table({"after_open": 0, "half_spread_bps": [[1, 2]]})
