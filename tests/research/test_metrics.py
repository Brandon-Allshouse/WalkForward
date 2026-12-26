"""Metrics against hand-computed values (SPEC §13: Sharpe, drawdown, CAGR, accounting)."""

from __future__ import annotations

import math
from datetime import date

import numpy as np
import pandas as pd
import pytest

from tests.engine.conftest import Scripted, daily, once, sessions
from walkforward.config import CostConfig, PortfolioConfig
from walkforward.data.bars import daily_timestamp
from walkforward.engine.backtest import Backtest
from walkforward.engine.costs import DefaultCostModel
from walkforward.engine.dataview import DataView
from walkforward.engine.orders import Order, Side
from walkforward.research import metrics
from walkforward.strategies.base import Context, Decision

NY = "America/New_York"


def ts(day: date, hhmm: str = "10:00") -> pd.Timestamp:
    return pd.Timestamp(f"{day.isoformat()} {hhmm}", tz=NY).tz_convert("UTC")


def fills(rows: list[tuple[pd.Timestamp, int, str, str, float, float, float, float]]) -> pd.DataFrame:
    """(timestamp, order_id, symbol, side, quantity, price, commission, slippage_cost)."""
    return pd.DataFrame(
        [
            {
                "timestamp": t,
                "order_id": oid,
                "symbol": sym,
                "side": side,
                "quantity": q,
                "price": p,
                "reference_price": p,
                "commission": c,
                "slippage_cost": s,
                "reason": "strategy",
            }
            for t, oid, sym, side, q, p, c, s in rows
        ]
    ).set_index("timestamp")


D = sessions(date(2024, 1, 2), 10)


# ---------------------------------------------------------------- returns and ratios
def test_sharpe_sortino_volatility_by_hand() -> None:
    r = pd.Series([0.01, -0.01, 0.02])
    mean, sd = (
        0.02 / 3,
        math.sqrt(((0.01 - 0.02 / 3) ** 2 + (-0.01 - 0.02 / 3) ** 2 + (0.02 - 0.02 / 3) ** 2) / 2),
    )
    assert metrics.sharpe_ratio(r, 1) == pytest.approx(mean / sd)
    assert metrics.sharpe_ratio(r, 252) == pytest.approx(mean / sd * math.sqrt(252))
    assert metrics.annual_volatility(r, 252) == pytest.approx(sd * math.sqrt(252))
    downside = math.sqrt(0.01**2 / 3)
    assert metrics.sortino_ratio(r, 1) == pytest.approx(mean / downside)


def test_ratio_edge_cases() -> None:
    assert metrics.sharpe_ratio(pd.Series([0.01]), 252) == 0.0
    assert metrics.sharpe_ratio(pd.Series([0.01, 0.01, 0.01]), 252) == 0.0  # no variation
    assert metrics.sortino_ratio(pd.Series([0.01]), 252) == 0.0
    assert metrics.sortino_ratio(pd.Series([0.01, 0.02]), 252) == math.inf  # no down days
    assert metrics.sortino_ratio(pd.Series([0.0, 0.0]), 252) == 0.0
    assert metrics.annual_volatility(pd.Series([0.01]), 252) == 0.0


def test_drawdown_and_duration() -> None:
    eq = pd.Series([100.0, 120.0, 90.0, 100.0, 130.0, 117.0])
    assert metrics.max_drawdown(eq) == pytest.approx(-0.25)
    assert metrics.drawdown(eq).tolist() == pytest.approx([0, 0, -0.25, -1 / 6, 0, -0.1])
    assert metrics.max_drawdown_duration(eq) == 2
    assert metrics.max_drawdown(pd.Series(dtype=float)) == 0.0
    assert metrics.drawdown(pd.Series(dtype=float)).empty
    assert metrics.max_drawdown_duration(pd.Series([1.0, 2.0, 3.0])) == 0


def test_cagr() -> None:
    assert metrics.cagr(100, 121, 504, 252) == pytest.approx(0.10)
    assert metrics.cagr(100, 50, 0, 252) == 0.0
    assert metrics.cagr(100, 0, 10, 252) == -1.0
    assert metrics.cagr(0, 10, 10, 252) == 0.0


def test_moments() -> None:
    skew, kurt = metrics.moments(pd.Series([-1.0, 0.0, 1.0]))
    assert skew == pytest.approx(0.0)
    assert kurt == pytest.approx(1.5)  # m4 / m2^2 = (2/3) / (2/3)^2
    assert metrics.moments(pd.Series([1.0])) == (0.0, 3.0)
    assert metrics.moments(pd.Series([2.0, 2.0])) == (0.0, 3.0)


def test_session_equity_and_daily_returns() -> None:
    eq = pd.DataFrame(
        {"equity": [100.0, 101.0, 103.0, 99.0]},
        index=pd.DatetimeIndex([ts(D[0], "10:00"), ts(D[0], "15:59"), ts(D[1], "10:00"), ts(D[1], "15:59")]),
    )
    daily_eq = metrics.session_equity(eq)
    assert list(daily_eq.index) == [D[0], D[1]]
    assert daily_eq.tolist() == [101.0, 99.0]
    r = metrics.daily_returns(daily_eq, 100.0)
    assert r.tolist() == pytest.approx([0.01, 99 / 101 - 1])
    assert metrics.session_equity(pd.Series(dtype=float)).empty
    assert metrics.daily_returns(pd.Series(dtype=float), 1.0).empty


def test_monthly_returns() -> None:
    days = [date(2024, 1, 31), date(2024, 2, 1), date(2024, 2, 29), date(2024, 3, 1)]
    eq = pd.Series([110.0, 121.0, 99.0, 99.0], index=days)
    table = metrics.monthly_returns(eq, 100.0)
    assert table.loc[2024, 1] == pytest.approx(0.10)
    assert table.loc[2024, 2] == pytest.approx(99 / 110 - 1)
    assert table.loc[2024, 3] == pytest.approx(0.0)
    assert table.isna().loc[2024, 4]
    assert [int(c) for c in table.columns] == list(range(1, 13))
    assert metrics.monthly_returns(pd.Series(dtype=float), 1.0).empty


# ---------------------------------------------------------------- trades
def test_round_trips_fifo_partial_exits_and_commissions() -> None:
    f = fills(
        [
            (ts(D[0]), 1, "X", "buy", 100, 10.0, 1.0, 0.4),
            (ts(D[1]), 2, "X", "sell", 60, 12.0, 0.6, 0.0),
            (ts(D[3]), 3, "X", "sell", 40, 9.0, 0.0, 0.0),
        ]
    )
    t = metrics.round_trips(f, calendar=None)
    assert len(t) == 2
    first, second = t.iloc[0], t.iloc[1]
    assert (first.quantity, first.entry_price, first.exit_price) == (60, 10.0, 12.0)
    assert first.pnl == pytest.approx(60 * 2 - 60 * (0.01 + 0.01))  # entry + exit commission per share
    assert first.costs == pytest.approx(60 * (0.014 + 0.01))
    assert second.pnl == pytest.approx(-40 - 40 * 0.01)
    assert (first.horizon, second.horizon) == ("overnight", "swing")
    assert (first.sessions_held, second.sessions_held) == (1, 3)
    assert first.side == "long"
    assert first.hours_held == pytest.approx(24.0)


def test_partial_fills_of_one_order_are_one_trade() -> None:
    f = fills(
        [
            (ts(D[0], "10:00"), 1, "X", "buy", 50, 10.0, 0, 0),
            (ts(D[0], "10:01"), 1, "X", "buy", 50, 11.0, 0, 0),
            (ts(D[0], "11:00"), 2, "X", "sell", 100, 12.0, 0, 0),
        ]
    )
    t = metrics.round_trips(f, calendar=None)
    assert len(t) == 1
    assert t.iloc[0].entry_price == pytest.approx(10.5)
    assert t.iloc[0].pnl == pytest.approx(150.0)
    assert t.iloc[0].horizon == "intraday"
    assert t.iloc[0].entry_time == ts(D[0], "10:00")


def test_split_rescales_open_lots() -> None:
    f = fills([(ts(D[0]), 1, "X", "buy", 100, 100.0, 0, 0), (ts(D[2]), 2, "X", "sell", 200, 51.0, 0, 0)])
    actions = pd.DataFrame(
        [
            {"symbol": "X", "ex_date": D[1], "kind": "split", "ratio": 2.0, "amount": 0.0},
            {"symbol": "Y", "ex_date": D[1], "kind": "dividend", "ratio": 1.0, "amount": 1.0},
        ]
    )
    t = metrics.round_trips(f, actions)
    assert t.iloc[0].quantity == 200
    assert t.iloc[0].entry_price == pytest.approx(50.0)
    assert t.iloc[0].pnl == pytest.approx(200.0)


def test_an_ended_ticker_is_settled_before_the_split_of_that_day() -> None:
    """As in the engine: the old shares are settled at their last close, then the split counts."""
    out = (ts(D[2]), 2, "X", "sell", 1000, 10.0, 0, 0)
    f = fills([(ts(D[0]), 1, "X", "buy", 1000, 10.0, 0, 0), out])
    split = {"symbol": "X", "ex_date": D[2], "kind": "split", "amount": 0.0}
    for ratio in (2.0, 0.1):
        actions = pd.DataFrame([split | {"ratio": ratio}])
        settled = metrics.round_trips(f.assign(reason=["strategy", "delisted"]), actions)
        assert settled[["quantity", "pnl"]].to_numpy().tolist() == [[1000.0, 0.0]]
    # an ordinary sale on that day comes after the split, also under a ticker that is used again
    again = [(ts(D[2], "10:00"), 3, "X", "buy", 100, 5.0, 0, 0), (ts(D[3]), 4, "X", "sell", 100, 6.0, 0, 0)]
    f = fills([(ts(D[0]), 1, "X", "buy", 1000, 10.0, 0, 0), out, *again])
    actions = pd.DataFrame([split | {"ratio": 2.0}])
    t = metrics.round_trips(f.assign(reason=["strategy", "delisted", "strategy", "strategy"]), actions)
    assert t["pnl"].tolist() == [0.0, 100.0]
    before = actions.assign(ex_date=[D[1]])  # a split before it counts first
    f = fills([(ts(D[0]), 1, "X", "buy", 500, 20.0, 0, 0), out])
    t = metrics.round_trips(f.assign(reason=["strategy", "delisted"]), before)
    assert t["pnl"].tolist() == [0.0]


def test_shorts_and_flips() -> None:
    f = fills(
        [
            (ts(D[0]), 1, "S", "sell", 10, 50.0, 0, 0),
            (ts(D[1]), 2, "S", "buy", 10, 45.0, 0, 0),
            (ts(D[2]), 3, "L", "buy", 10, 10.0, 0, 0),
            (ts(D[3]), 4, "L", "sell", 15, 11.0, 0, 0),  # closes 10, opens a 5-share short
        ]
    )
    t = metrics.round_trips(f)
    short = t[t.symbol == "S"].iloc[0]
    assert (short.side, short.pnl) == ("short", pytest.approx(50.0))
    long = t[t.symbol == "L"].iloc[0]
    assert (long.quantity, long.pnl) == (10, pytest.approx(10.0))
    assert len(t) == 2  # the 5-share short is still open


def test_round_trips_empty_and_unclosed() -> None:
    assert list(metrics.round_trips(pd.DataFrame()).columns) == list(metrics.TRADE_COLUMNS)
    only_entry = fills([(ts(D[0]), 1, "X", "buy", 1, 1.0, 0, 0)])
    assert metrics.round_trips(only_entry).empty


def test_unknown_session_falls_back_to_business_days() -> None:
    saturday = date(2024, 1, 6)
    f = fills([(ts(D[0]), 1, "X", "buy", 1, 1.0, 0, 0), (ts(saturday), 2, "X", "sell", 1, 2.0, 0, 0)])
    t = metrics.round_trips(f)
    assert t.iloc[0].sessions_held == int(np.busday_count(D[0], saturday))


def test_pnl_by_hour() -> None:
    trades = pd.DataFrame(
        {"entry_time": [ts(D[0], "09:45"), ts(D[0], "09:50"), ts(D[0], "14:00")], "pnl": [1.0, 2.0, -5.0]}
    )
    out = metrics.pnl_by_hour(trades)
    assert out.to_dict() == {9: 3.0, 14: -5.0}
    assert metrics.pnl_by_hour(pd.DataFrame()).empty


# ---------------------------------------------------------------- all metrics
def test_compute_metrics_by_hand() -> None:
    eq = pd.DataFrame(
        {"equity": [100.0, 110.0, 99.0, 121.0], "gross": [0.0, 50.0, 50.0, 0.0]},
        index=pd.DatetimeIndex([daily_timestamp(d) for d in D[:4]]),
    )
    trades = pd.DataFrame(
        {
            "pnl": [10.0, -5.0, 6.0],
            "horizon": ["intraday", "overnight", "swing"],
            "hours_held": [1.0, 20.0, 50.0],
            "sessions_held": [0, 1, 3],
        }
    )
    m = metrics.compute_metrics(
        eq,
        trades,
        starting_equity=100.0,
        total_costs=3.0,
        dividends=1.0,
        traded_value=200.0,
        forced_exits=1,
        periods=252,
    )
    assert m.total_return == pytest.approx(0.21)
    assert m.net_pnl == pytest.approx(21.0)
    assert m.max_drawdown == pytest.approx(-0.1)
    assert m.max_drawdown_sessions == 1
    assert m.cagr == pytest.approx(1.21 ** (252 / 4) - 1)
    assert m.calmar == pytest.approx(m.cagr / 0.1)
    assert m.trades == 3
    assert m.win_rate == pytest.approx(2 / 3)
    assert m.avg_win == pytest.approx(8.0)
    assert m.avg_loss == pytest.approx(-5.0)
    assert m.profit_factor == pytest.approx(16 / 5)
    assert (m.pnl_intraday, m.pnl_overnight, m.pnl_swing) == (10.0, -5.0, 6.0)
    assert m.exposure == pytest.approx((0 + 50 / 110 + 50 / 99 + 0) / 4)
    assert m.time_in_market == pytest.approx(0.5)
    assert m.turnover == pytest.approx(200.0 / eq["equity"].mean() / (4 / 252))
    assert m.trades_per_day == pytest.approx(0.75)
    assert m.avg_holding_hours == pytest.approx(71 / 3)
    assert m.avg_holding_sessions == pytest.approx(4 / 3)
    assert (m.start, m.end, m.sessions) == (str(D[0]), str(D[3]), 4)
    d = m.to_dict()
    assert d["total_costs"] == 3.0
    assert d["forced_exits"] == 1


def test_compute_metrics_degenerate() -> None:
    empty = metrics.compute_metrics(pd.DataFrame({"equity": []}), pd.DataFrame(), starting_equity=100.0)
    assert (empty.sessions, empty.total_return, empty.trades, empty.exposure) == (0, 0.0, 0, 0.0)
    assert math.isnan(empty.win_rate)
    assert math.isnan(empty.profit_factor)
    assert empty.to_dict()["win_rate"] is None
    flat = pd.DataFrame(
        {"equity": [100.0, 100.0]}, index=pd.DatetimeIndex([daily_timestamp(d) for d in D[:2]])
    )
    winners = pd.DataFrame({"pnl": [1.0], "horizon": ["swing"], "hours_held": [1.0], "sessions_held": [2]})
    m = metrics.compute_metrics(flat, winners, starting_equity=100.0)
    assert m.profit_factor == math.inf
    assert m.to_dict()["profit_factor"] is None
    assert math.isnan(m.calmar)
    assert m.exposure == 0.0  # no gross column


def test_metrics_for_reconciles_with_the_account() -> None:
    """Closed-trade P&L + open position value change = equity change (no dividends, no borrow)."""
    bars = daily("X", D[:6], [10.0, 11.0, 12.0, 11.5, 13.0, 12.0], [10.5, 11.5, 12.5, 12.0, 13.5, 12.5])
    orders = once(Order("X", Side.BUY, 100), Order("X", Side.BUY, 50))
    state = {"n": 0}

    def script(ctx: Context, data: DataView) -> Decision:
        state["n"] += 1
        if state["n"] == 1:
            return orders(ctx, data)
        if state["n"] == 3:
            return [Order("X", Side.SELL, 120)]
        return None

    r = Backtest(
        Scripted(script),
        bars,
        cost_model=DefaultCostModel(CostConfig()),
        portfolio=PortfolioConfig(max_position_fraction=1.0),
    ).run()
    m, trades = metrics.metrics_for(r)
    open_qty = r.portfolio.quantity("X")
    avg = r.portfolio.positions["X"].avg_price
    unrealized = open_qty * (r.portfolio.last_price["X"] - avg)
    assert trades["pnl"].sum() + unrealized == pytest.approx(r.final_equity - 100_000.0)
    assert m.net_pnl == pytest.approx(r.final_equity - 100_000.0)
    assert m.open_positions == 1
    assert m.total_costs == pytest.approx(r.portfolio.costs_paid)
    assert m.trades == 2  # order 3 closes all of order 1 and 20 shares of order 2 (FIFO)
