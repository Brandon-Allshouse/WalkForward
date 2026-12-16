"""Broker interface types."""

from __future__ import annotations

import pytest

from walkforward.engine.orders import Side
from walkforward.live.brokers.base import LiveOrderKind, LiveTif, OrderRequest, OrderState


def test_states() -> None:
    assert OrderState.FILLED.is_terminal
    assert not OrderState.FILLED.is_open
    for s in (OrderState.NEW, OrderState.SUBMITTED, OrderState.ACCEPTED, OrderState.PARTIALLY_FILLED):
        assert s.is_open
    assert {s for s in OrderState if s.is_terminal} == {
        OrderState.FILLED,
        OrderState.CANCELLED,
        OrderState.REJECTED,
        OrderState.EXPIRED,
    }


def test_request_validation() -> None:
    OrderRequest("c", "SPY", Side.BUY, 1, LiveOrderKind.MARKET, LiveTif.DAY)
    with pytest.raises(ValueError, match="positive"):
        OrderRequest("c", "SPY", Side.BUY, 0, LiveOrderKind.MARKET, LiveTif.DAY)
    with pytest.raises(ValueError, match="limit_price"):
        OrderRequest("c", "SPY", Side.BUY, 1, LiveOrderKind.LIMIT, LiveTif.DAY)
    with pytest.raises(ValueError, match="1-48"):
        OrderRequest("x" * 49, "SPY", Side.BUY, 1, LiveOrderKind.MARKET, LiveTif.DAY)


def test_stop_request_needs_stop_price() -> None:
    with pytest.raises(ValueError, match="stop_price"):
        OrderRequest("c", "SPY", Side.SELL, 1, LiveOrderKind.STOP, LiveTif.DAY)
    assert (
        OrderRequest("c", "SPY", Side.SELL, 1, LiveOrderKind.STOP, LiveTif.DAY, stop_price=1.0).stop_price
        == 1.0
    )
