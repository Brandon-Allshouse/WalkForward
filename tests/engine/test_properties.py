"""Property-based tests (SPEC §13): invariants that must hold for any prices and any decisions.

Each example builds random bars and a strategy that makes random (but seeded) decisions,
runs the engine, then re-derives cash and positions from the fill log *independently* of
the portfolio and checks, at every bar:
- cash + positions = equity (replayed accounting matches the equity curve)
- no leverage: cash never negative and gross exposure never above 100% (beyond price drift)
- costs are never negative
- no position is held longer than the maximum holding period
- intraday strategies are flat from the flatten time (5 minutes before each session's close,
  half-days included)
All of it with and without the sells-first rebalance (`portfolio.net_pending_sells`).
"""

from __future__ import annotations

import random
from collections import defaultdict
from datetime import date

import pandas as pd
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from tests.engine.conftest import CAL, Scripted, bars_from, daily
from walkforward.config import PortfolioConfig
from walkforward.data.bars import NY, Timeframe
from walkforward.engine.backtest import Backtest, BacktestResult
from walkforward.engine.dataview import DataView
from walkforward.engine.orders import Order, OrderType, Side
from walkforward.strategies.base import Context, Decision, Horizon

INTRADAY_SESSIONS = [
    date(2024, 11, 26),
    date(2024, 11, 27),
    date(2024, 11, 29),
    date(2024, 12, 2),
]  # 29th: half-day
DAILY_SESSIONS = CAL.sessions(date(2024, 1, 2), date(2024, 3, 29))
MAX_MOVE = 0.02  # bars move at most 2%, so limits can drift only a little between decision and fill


def path(rng: random.Random, n: int, start: float) -> list[float]:
    out, p = [], start
    for _ in range(n):
        p *= 1 + rng.uniform(-MAX_MOVE, MAX_MOVE)
        out.append(max(round(p, 2), 15.0))
    return out


def make_bars(
    seed: int, symbols: int, intraday: bool, thin: bool = False, tf: Timeframe = Timeframe.MIN15
) -> pd.DataFrame:
    rng = random.Random(seed)
    frames = []
    for i in range(symbols):
        stamps = [t for d in INTRADAY_SESSIONS for t in CAL.bar_starts(d, tf)] if intraday else None
        n = len(stamps) if stamps is not None else len(DAILY_SESSIONS)
        closes = path(rng, n, rng.uniform(30, 200))
        opens = [closes[0], *closes[:-1]]
        # Thin bars force partial fills; liquid bars never bind (max order 400 shares, max target
        # 10% of $100k at >= $15 is < 700 shares, and 10% of 1e5 is 10,000).
        vol = rng.choice([500.0, 5_000.0]) if thin else 1e5
        if stamps is not None:
            frames.append(bars_from(f"S{i}", stamps, opens, closes, volume=vol))
        else:
            frames.append(daily(f"S{i}", DAILY_SESSIONS, opens, closes, volume=vol))
    return pd.concat(frames)


def random_strategy(seed: int, horizon: Horizon) -> Scripted:
    rng = random.Random(seed + 1)

    def script(ctx: Context, data: DataView) -> Decision:
        roll = rng.random()
        if roll < 0.5:
            return None
        if roll < 0.75:
            return {s: rng.uniform(-0.1, 0.3) for s in data.symbols if rng.random() < 0.6}
        orders: list[Order] = []
        for s in data.symbols:
            bar = data.latest(s)
            if bar is None or rng.random() < 0.5:
                continue
            side = rng.choice([Side.BUY, Side.SELL])
            qty = float(rng.randint(1, 400))
            kind = rng.choice([OrderType.MARKET, OrderType.LIMIT, OrderType.STOP])
            if kind is OrderType.MARKET:
                orders.append(Order(s, side, qty))
            elif kind is OrderType.LIMIT:
                orders.append(Order(s, side, qty, kind, limit_price=bar.close * rng.uniform(0.98, 1.02)))
            else:
                orders.append(Order(s, side, qty, kind, stop_price=bar.close * rng.uniform(0.98, 1.02)))
        return orders

    return Scripted(script, horizon=horizon)


def check_invariants(r: BacktestResult, horizon: Horizon, liquid: bool = True) -> None:
    """`liquid=False` skips the timing checks: a forced exit can't trade more than the volume cap."""
    session_index = {d: i for i, d in enumerate(CAL.sessions(date(2024, 1, 1), date(2024, 12, 31)))}
    fills = sorted(r.portfolio.fills, key=lambda f: (f.timestamp, f.order_id))
    cash = r.portfolio.starting_cash
    qty: dict[str, float] = defaultdict(float)
    opened: dict[str, date] = {}
    for f in fills:
        assert f.slippage_cost >= 0
        assert f.commission >= 0
    i = 0
    stamps = pd.DatetimeIndex(r.equity.index)
    for k, ts in enumerate(stamps):
        point = r.equity.iloc[k]
        while i < len(fills) and fills[i].timestamp <= ts:
            f = fills[i]
            before = qty[f.symbol]
            cash -= f.signed_quantity * f.price + f.commission
            qty[f.symbol] = before + f.signed_quantity
            if abs(qty[f.symbol]) < 1e-9:
                del qty[f.symbol]
                opened.pop(f.symbol, None)
            elif before == 0 or before * qty[f.symbol] < 0:
                opened[f.symbol] = f.timestamp.tz_convert(NY).date()
            i += 1
        session = ts.tz_convert(NY).date()
        # Accounting: replayed cash matches (no dividends/borrow in these runs).
        assert point["cash"] == pytest.approx(cash, abs=1e-6)
        long_short = point["long_value"] + point["short_value"]
        assert point["equity"] == pytest.approx(cash + long_short, abs=1e-6)
        # No leverage.
        assert point["cash"] >= -1e-6
        assert point["gross"] <= point["equity"] * (1 + 4 * MAX_MOVE) + 1e-6
        if not liquid:
            continue
        # Holding period.
        for sym, d in opened.items():
            assert session_index[session] - session_index[d] <= 5, (sym, d, session)
        if horizon == "intraday":
            # Never carried into a new session, and flat from the flatten time.
            assert all(d == session for d in opened.values()), (ts, opened)
            _, close = CAL.open_close(session)
            if ts >= close - pd.Timedelta(minutes=5):
                assert not qty, (ts, dict(qty))


@settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    seed=st.integers(0, 10**6),
    symbols=st.integers(1, 3),
    thin=st.booleans(),
    tf=st.sampled_from([Timeframe.MIN5, Timeframe.MIN15]),
    net=st.booleans(),
)
def test_intraday_invariants(seed: int, symbols: int, thin: bool, tf: Timeframe, net: bool) -> None:
    bars = make_bars(seed, symbols, intraday=True, thin=thin, tf=tf)
    pcfg = PortfolioConfig(net_pending_sells=net)
    r = Backtest(random_strategy(seed, "intraday"), bars, portfolio=pcfg).run()
    check_invariants(r, "intraday", liquid=not thin)


@settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    seed=st.integers(0, 10**6),
    symbols=st.integers(1, 3),
    horizon=st.sampled_from(["swing", "overnight"]),
    thin=st.booleans(),
    net=st.booleans(),
)
def test_daily_invariants(seed: int, symbols: int, horizon: Horizon, thin: bool, net: bool) -> None:
    bars = make_bars(seed, symbols, intraday=False, thin=thin)
    pcfg = PortfolioConfig(net_pending_sells=net)
    r = Backtest(random_strategy(seed, horizon), bars, portfolio=pcfg).run()
    check_invariants(r, horizon, liquid=not thin)
