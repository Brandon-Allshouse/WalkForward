"""Hand-computed accounting tests for the portfolio."""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from walkforward.engine.orders import ExitReason, Fill, Side
from walkforward.engine.portfolio import Portfolio

D = date(2024, 1, 2)
T0 = pd.Timestamp("2024-01-02 14:31", tz="UTC")
T1 = pd.Timestamp("2024-01-02 14:32", tz="UTC")


def fill(
    side: Side, qty: float, price: float, ref: float, commission: float = 0.0, t: pd.Timestamp = T0
) -> Fill:
    return Fill(1, "X", t, side, qty, price, ref, commission)


def test_round_trip_hand_computed() -> None:
    p = Portfolio(cash=100_000.0)
    p.apply_fill(fill(Side.BUY, 100, 10.01, 10.0, commission=1.0), D)
    assert p.cash == pytest.approx(100_000 - 1001 - 1)
    assert p.costs_paid == pytest.approx(1.0 + 1.0)  # $1 slippage + $1 commission
    assert p.positions["X"].avg_price == pytest.approx(10.01)
    point = p.mark(T0, {"X": 11.0})
    assert point.equity == pytest.approx(98_998 + 1100)
    assert point.equity == pytest.approx(point.cash + point.long_value)
    p.apply_fill(fill(Side.SELL, 40, 11.99, 12.0, t=T1), D)
    assert p.realized_pnl == pytest.approx(40 * (11.99 - 10.01))
    assert p.quantity("X") == 60
    p.apply_fill(fill(Side.SELL, 60, 11.99, 12.0, t=T1), D)
    assert "X" not in p.positions
    assert p.realized_pnl == pytest.approx(100 * (11.99 - 10.01))
    assert p.cash == pytest.approx(100_000 - 1002 + 100 * 11.99)
    assert p.equity() == pytest.approx(p.cash)
    # Equity change = realized P&L - commission (slippage is inside the prices).
    assert p.equity() - 100_000 == pytest.approx(p.realized_pnl - 1.0)


def test_adding_averages_cost() -> None:
    p = Portfolio(cash=10_000.0)
    p.apply_fill(fill(Side.BUY, 10, 10.0, 10.0), D)
    p.apply_fill(fill(Side.BUY, 30, 14.0, 14.0), D)
    assert p.positions["X"].avg_price == pytest.approx(13.0)
    assert p.positions["X"].opened_at == T0


def test_flip_long_to_short_opens_new_position() -> None:
    p = Portfolio(cash=10_000.0)
    p.apply_fill(fill(Side.BUY, 10, 10.0, 10.0), D)
    p.apply_fill(fill(Side.SELL, 25, 12.0, 12.0, t=T1), date(2024, 1, 3))
    pos = p.positions["X"]
    assert pos.quantity == -15
    assert pos.avg_price == 12.0
    assert pos.opened_at == T1
    assert pos.opened_session == date(2024, 1, 3)
    assert p.realized_pnl == pytest.approx(20.0)
    p.mark(T1, {"X": 11.0})
    assert p.short_value() == pytest.approx(-165.0)
    assert p.gross_exposure() == pytest.approx(165.0)
    p.apply_fill(fill(Side.BUY, 5, 11.0, 11.0), D)  # cover part of the short
    assert p.realized_pnl == pytest.approx(25.0)


def test_split_and_dividends() -> None:
    p = Portfolio(cash=0.0, starting_cash=1.0)
    p.apply_fill(fill(Side.BUY, 10, 400.0, 400.0), D)
    p.mark(T0, {"X": 400.0})
    before = p.equity()
    p.apply_split("X", 4.0)
    assert p.quantity("X") == 40
    assert p.positions["X"].avg_price == 100.0
    assert p.equity() == pytest.approx(before)  # a split doesn't change value
    assert p.apply_dividend("X", 0.5) == pytest.approx(20.0)
    assert p.dividends == pytest.approx(20.0)
    p.apply_split("Y", 2.0)  # no position: nothing happens
    with pytest.raises(ValueError, match="ratio"):
        p.apply_split("X", 0.0)


def test_short_pays_dividend_and_charges() -> None:
    p = Portfolio(cash=1000.0)
    p.apply_fill(fill(Side.SELL, 10, 50.0, 50.0), D)
    assert p.apply_dividend("X", 1.0) == pytest.approx(-10.0)
    p.charge(2.5)
    assert p.costs_paid == pytest.approx(2.5)
    with pytest.raises(ValueError, match="non-negative"):
        p.charge(-1.0)


def test_frames() -> None:
    p = Portfolio(cash=100.0)
    assert p.equity_frame().empty
    assert p.fills_frame().empty
    p.apply_fill(Fill(1, "X", T0, Side.BUY, 1, 10.0, 10.0, 0.0, ExitReason.FORCED_INTRADAY_CLOSE), D)
    p.mark(T0, {"X": 10.0})
    eq = p.equity_frame()
    assert eq["equity"].iloc[0] == pytest.approx(100.0)
    assert eq["gross"].iloc[0] == pytest.approx(10.0)
    fills = p.fills_frame()
    assert fills["reason"].iloc[0] == "forced_intraday_close"
    assert fills.index[0] == T0
