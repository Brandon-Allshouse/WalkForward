"""Tests for order and fill types."""

from __future__ import annotations

import pandas as pd
import pytest

from walkforward.engine.orders import ExitReason, Fill, Order, OrderStatus, OrderType, Side

T = pd.Timestamp("2024-01-02 14:31", tz="UTC")


def test_order_validation() -> None:
    with pytest.raises(ValueError, match="positive"):
        Order("SPY", Side.BUY, 0)
    with pytest.raises(ValueError, match="limit_price"):
        Order("SPY", Side.BUY, 1, OrderType.LIMIT)
    with pytest.raises(ValueError, match="stop_price"):
        Order("SPY", Side.SELL, 1, OrderType.STOP, stop_price=-1)
    o = Order("SPY", Side.BUY, 10)
    o.filled = 4
    assert o.remaining == 6


def test_side_and_status() -> None:
    assert Side.BUY.sign == 1
    assert Side.SELL.sign == -1
    assert OrderStatus.NEW.is_open
    assert OrderStatus.PARTIALLY_FILLED.is_open
    assert not OrderStatus.FILLED.is_open
    assert not OrderStatus.EXPIRED.is_open


def test_fill_costs() -> None:
    buy = Fill(1, "SPY", T, Side.BUY, 100, 10.004, 10.0, 1.5)
    assert buy.signed_quantity == 100
    assert buy.slippage_cost == pytest.approx(0.4)
    assert buy.total_cost == pytest.approx(1.9)
    sell = Fill(2, "SPY", T, Side.SELL, 100, 9.996, 10.0, 0.0, ExitReason.FORCED_HOLDING_LIMIT)
    assert sell.signed_quantity == -100
    assert sell.slippage_cost == pytest.approx(0.4)
