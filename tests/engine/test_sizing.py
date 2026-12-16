"""Shared target sizing: hand-computed cases."""

from __future__ import annotations

import pytest

from walkforward.config import PortfolioConfig
from walkforward.engine.orders import Side
from walkforward.engine.sizing import clip_targets, rebalance_orders


def test_clip_caps_position_and_drops_shorts() -> None:
    pcfg = PortfolioConfig(max_position_fraction=0.10)
    weights, issues = clip_targets({"A": 0.25, "B": -0.05, "C": 0.05}, pcfg)
    assert weights == {"A": 0.10, "B": 0.0, "C": 0.05}
    assert [(i.symbol, i.detail) for i in issues] == [
        ("A", "target above max position"),
        ("B", "short target with shorting disabled"),
    ]


def test_clip_scales_gross_and_benchmark_skips_position_cap() -> None:
    pcfg = PortfolioConfig(max_position_fraction=1.0, max_gross_exposure=1.0)
    weights, issues = clip_targets({"A": 0.8, "B": 0.4}, pcfg)
    assert weights == pytest.approx({"A": 0.8 / 1.2, "B": 0.4 / 1.2})
    assert issues[-1].symbol == "*"
    bench, issues = clip_targets({"SPY": 1.0}, PortfolioConfig(max_position_fraction=0.1), benchmark=True)
    assert bench == {"SPY": 1.0}
    assert issues == []


def test_clip_keeps_shorts_when_enabled() -> None:
    weights, issues = clip_targets({"A": -0.05}, PortfolioConfig(shorting_enabled=True))
    assert weights == {"A": -0.05}
    assert issues == []


def test_rebalance_hand_computed() -> None:
    pcfg = PortfolioConfig()
    prices = {"A": 100.0, "B": 50.0, "C": 10.0}
    # equity 10,000: A 10% -> 10 shares (hold 4, buy 6); B not targeted -> sell all 3; C 5% -> 50 shares.
    orders, issues = rebalance_orders({"A": 0.1, "C": 0.05}, {"A": 4, "B": 3}, 10_000, prices.get, pcfg)
    assert [(o.symbol, o.side, o.quantity) for o in orders] == [
        ("A", Side.BUY, 6),
        ("B", Side.SELL, 3),
        ("C", Side.BUY, 50),
    ]
    assert issues == []


def test_rebalance_whole_shares_truncate_and_skip_tiny() -> None:
    pcfg = PortfolioConfig(min_rebalance_fraction=0.01)
    # 9.99 shares -> 9; holding 9 already: nothing to do.
    orders, _ = rebalance_orders({"A": 0.0999}, {"A": 9}, 10_000, {"A": 100.0}.get, pcfg)
    assert orders == []
    # Holding 8, want 9: one share = 1% of equity is not < 1%, so it trades; holding 9.5 -> skip by band.
    orders, _ = rebalance_orders({"A": 0.0999}, {"A": 8}, 10_000, {"A": 100.0}.get, pcfg)
    assert [(o.side, o.quantity) for o in orders] == [(Side.BUY, 1)]
    orders, _ = rebalance_orders({"A": 0.10}, {"A": 9.5}, 10_000, {"A": 100.0}.get, pcfg)
    assert orders == []


def test_rebalance_fractional_and_missing_price() -> None:
    pcfg = PortfolioConfig(fractional_shares=True)
    orders, issues = rebalance_orders({"A": 0.1, "X": 0.1}, {}, 1_000, {"A": 30.0}.get, pcfg)
    assert [o.symbol for o in orders] == ["A"]
    assert orders[0].quantity == pytest.approx(100 / 30)
    assert [(i.symbol, i.detail) for i in issues] == [("X", "no price yet")]
    # A held symbol without a price is left alone (no issue: nothing was targeted).
    no_prices: dict[str, float] = {}
    orders, issues = rebalance_orders({}, {"X": 5}, 1_000, no_prices.get, pcfg)
    assert orders == []
    assert issues == []


def test_rebalance_ignores_flat_positions() -> None:
    orders, _ = rebalance_orders({}, {"A": 0.0}, 1_000, {"A": 10.0}.get, PortfolioConfig())
    assert orders == []
