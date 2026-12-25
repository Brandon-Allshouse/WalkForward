"""Strategy lookup by config name."""

from __future__ import annotations

import pytest

from walkforward.strategies.base import StrategyEnv
from walkforward.strategies.registry import STRATEGIES, build_strategy, strategy_class
from walkforward.strategies.rsi2 import Rsi2Reversion


def test_every_strategy_builds_with_defaults() -> None:
    needs = {
        "model": {"predictions": "preds.parquet"},  # the model strategy needs a model's predictions
        "calendar_window": {"effect": "turn_of_month"},  # the effect has no default
    }
    skip = {"live_model"}  # needs a saved model version (tested in test_live_model.py)
    for key in STRATEGIES:
        if key in skip:
            continue
        s = build_strategy(key, needs.get(key, {}), StrategyEnv())
        assert s.name == key
    assert set(STRATEGIES) == {
        "buy_hold",
        "orb",
        "vwap_reversion",
        "rsi2",
        "overnight",
        "xs_reversal",
        "xs_reversal_blend",
        "xs_reversal_entry",
        "xs_reversal_moc",
        "xs_reversal_residual",
        "xs_reversal_results",
        "xs_reversal_staggered",
        "xs_reversal_volume",
        "model",
        "opening_gap",
        "cash",
        "earnings_drift",
        "earnings_drift_moc",
        "joint_fall",
        "live_model",
        "calendar_window",
        "intraday_momentum",
        "big_move_momentum",
        "month_end_switch",
        "muni_new_year",
        "overnight_persistence",
        "overnight_reversal",
        "range_breakout",
        "short_term_momentum",
        "weakest_funds",
    }


def test_lookup_and_params() -> None:
    assert strategy_class("rsi2") is Rsi2Reversion
    s = build_strategy("rsi2", {"entry_below": 5})
    assert isinstance(s, Rsi2Reversion)
    assert s.p.entry_below == 5
    assert build_strategy("rsi2", {}) is not build_strategy("rsi2", {})  # fresh state each time
    with pytest.raises(ValueError, match="unknown strategy"):
        strategy_class("nope")
    with pytest.raises(ValueError, match="entry_below"):
        build_strategy("rsi2", {"entry_below": 500})
