"""Strategy lookup by config name (`strategy:` in `configs/strategies/*.yaml`).

`gated_<name>` is strategy `<name>` behind a regime gate (`strategies/regime_gate.py`).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from walkforward.strategies.base import ParamStrategy, StrategyEnv
from walkforward.strategies.big_move_momentum import BigMoveMomentum
from walkforward.strategies.buy_hold import BuyAndHold
from walkforward.strategies.calendar_window import CalendarWindow
from walkforward.strategies.cash import Cash
from walkforward.strategies.earnings_drift import EarningsDrift
from walkforward.strategies.earnings_drift_moc import EarningsDriftMoc
from walkforward.strategies.intraday_momentum import IntradayMomentum
from walkforward.strategies.joint_fall import JointFall
from walkforward.strategies.live_model import LiveModelStrategy
from walkforward.strategies.model_strategy import ModelStrategy
from walkforward.strategies.month_end_switch import MonthEndSwitch
from walkforward.strategies.muni_new_year import MuniNewYear
from walkforward.strategies.opening_gap import OpeningGap
from walkforward.strategies.orb import OpeningRangeBreakout
from walkforward.strategies.overnight import OvernightDrift
from walkforward.strategies.overnight_persistence import OvernightPersistence
from walkforward.strategies.overnight_reversal import OvernightReversal
from walkforward.strategies.range_breakout import RangeBreakout
from walkforward.strategies.regime_gate import gated_class, inner_key, is_gated
from walkforward.strategies.rsi2 import Rsi2Reversion
from walkforward.strategies.short_term_momentum import ShortTermMomentum
from walkforward.strategies.vwap_reversion import VwapReversion
from walkforward.strategies.weakest_funds import WeakestFunds
from walkforward.strategies.xs_reversal import XsReversal
from walkforward.strategies.xs_reversal_blend import XsReversalBlend
from walkforward.strategies.xs_reversal_entry import XsReversalEntry
from walkforward.strategies.xs_reversal_moc import XsReversalMoc
from walkforward.strategies.xs_reversal_residual import XsReversalResidual
from walkforward.strategies.xs_reversal_results import XsReversalResults
from walkforward.strategies.xs_reversal_staggered import XsReversalStaggered
from walkforward.strategies.xs_reversal_volume import XsReversalVolume

STRATEGIES: dict[str, type[ParamStrategy[Any]]] = {
    "big_move_momentum": BigMoveMomentum,
    "buy_hold": BuyAndHold,
    "calendar_window": CalendarWindow,
    "cash": Cash,
    "earnings_drift": EarningsDrift,
    "earnings_drift_moc": EarningsDriftMoc,
    "intraday_momentum": IntradayMomentum,
    "joint_fall": JointFall,
    "live_model": LiveModelStrategy,
    "month_end_switch": MonthEndSwitch,
    "muni_new_year": MuniNewYear,
    "orb": OpeningRangeBreakout,
    "opening_gap": OpeningGap,
    "vwap_reversion": VwapReversion,
    "rsi2": Rsi2Reversion,
    "overnight": OvernightDrift,
    "overnight_persistence": OvernightPersistence,
    "overnight_reversal": OvernightReversal,
    "range_breakout": RangeBreakout,
    "short_term_momentum": ShortTermMomentum,
    "weakest_funds": WeakestFunds,
    "xs_reversal": XsReversal,
    "xs_reversal_blend": XsReversalBlend,
    "xs_reversal_entry": XsReversalEntry,
    "xs_reversal_moc": XsReversalMoc,
    "xs_reversal_residual": XsReversalResidual,
    "xs_reversal_results": XsReversalResults,
    "xs_reversal_staggered": XsReversalStaggered,
    "xs_reversal_volume": XsReversalVolume,
    "model": ModelStrategy,
}


def strategy_class(key: str) -> type[ParamStrategy[Any]]:
    if is_gated(key):
        inner = strategy_class(inner_key(key))
        if inner.benchmark or is_gated(inner_key(key)):
            raise ValueError(f"{key!r}: benchmarks and gated strategies can't be gated")
        return gated_class(inner)
    try:
        return STRATEGIES[key]
    except KeyError:
        raise ValueError(f"unknown strategy {key!r}; known: {sorted(STRATEGIES)}") from None


def build_strategy(key: str, params: Mapping[str, Any], env: StrategyEnv | None = None) -> ParamStrategy[Any]:
    """A fresh strategy instance (strategies keep state, so never reuse one across runs)."""
    return strategy_class(key).from_params(params, env)
