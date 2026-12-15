"""Tests for the default cost model against hand-computed values."""

from __future__ import annotations

import pytest

from walkforward.config import CostConfig
from walkforward.engine.costs import DefaultCostModel, fill_price
from walkforward.engine.orders import Side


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
