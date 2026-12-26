"""Behavioral tests for the backtest loop (SPEC §4, §13)."""

from __future__ import annotations

import hashlib
from datetime import date
from typing import Any

import numpy as np
import pandas as pd
import pytest

from tests.engine.conftest import CAL, Scripted, bars_from, daily, minutes, once, sessions
from walkforward.config import CostConfig, ExecutionConfig, PortfolioConfig
from walkforward.data.adjustments import adjustment_factors
from walkforward.data.bars import Timeframe
from walkforward.data.sources.base import ACTION_COLUMNS
from walkforward.engine.backtest import STALE_NOTE, Backtest, BacktestResult, Ending
from walkforward.engine.costs import DefaultCostModel
from walkforward.engine.dataview import DataView, LookaheadError
from walkforward.engine.orders import ExitReason, Order, OrderStatus, OrderType, Side, TimeInForce
from walkforward.strategies.base import Context, Decision
from walkforward.strategies.buy_hold import BuyAndHold

DAYS = sessions(date(2024, 1, 2), 12)
FREE = DefaultCostModel(CostConfig(half_spread_bps=0.0))


def run(strategy: Scripted | BuyAndHold, bars: pd.DataFrame, **kw: object) -> object:
    return Backtest(strategy, bars, **kw).run()  # type: ignore[arg-type]


def test_hand_computed_accounting() -> None:
    bars = daily("X", DAYS[:3], [10.0, 11.0, 12.0], [10.5, 11.5, 12.5])
    r = Backtest(Scripted(once(Order("X", Side.BUY, 100))), bars).run()
    (fill,) = r.portfolio.fills
    assert fill.timestamp == pd.Timestamp(DAYS[1].isoformat(), tz="America/New_York").tz_convert("UTC")
    assert fill.price == pytest.approx(11.0044)  # day-1 open + 4 bps
    assert r.equity["equity"].tolist() == pytest.approx([100_000.0, 100_049.56, 100_149.56])
    assert r.portfolio.costs_paid == pytest.approx(0.44)
    assert r.total_return == pytest.approx(0.0014956)
    assert r.bars == 3
    assert r.forced_exits.empty


def test_strategy_cannot_read_the_future() -> None:
    bars = daily("X", DAYS[:3], [10.0, 11.0, 12.0])

    def peek(ctx: Context, data: DataView) -> Decision:
        data.at("X", pd.Timestamp(DAYS[2].isoformat(), tz="America/New_York"))
        return None

    with pytest.raises(LookaheadError):
        Backtest(Scripted(peek), bars).run()


def test_knowing_tomorrow_does_not_help_because_fills_are_next_bar() -> None:
    """Prices move only between bars (open == close). An oracle that knows the next close
    still fills at the next open, which is already that close: it can't profit."""
    prices = [100.0, 110.0] * 5
    bars = daily("X", DAYS[:10], prices)
    future = dict(zip(DAYS[:10], prices, strict=True))

    def oracle(ctx: Context, data: DataView) -> Decision:
        i = DAYS.index(ctx.session)
        if i + 1 >= 10:
            return None
        going_up = future[DAYS[i + 1]] > future[DAYS[i]]
        return {"X": 0.1 if going_up else 0.0}

    r = Backtest(Scripted(oracle), bars, cost_model=FREE).run()
    # Buys 10% at 110 after each rise, sells at 100 after each fall: 4 completed cycles lose
    # 100, 99, 98, 97 shares x $10 = $3,940 (the 5th buy is still open at 110). Filled at the
    # decision bar's close instead (a lookahead bug), the same decisions would gain that much.
    assert r.final_equity == pytest.approx(100_000 - 3_940)
    assert r.total_return < 0


def test_doubling_costs_strictly_lowers_pnl() -> None:
    prices = [100.0, 101.0, 99.0, 102.0, 98.0, 103.0, 97.0, 104.0]
    bars = daily("X", DAYS[:8], prices, [p + 0.5 for p in prices])

    def flip(ctx: Context, data: DataView) -> Decision:
        return {"X": 0.0 if ctx.position("X") else 0.1}

    equity = []
    for mult in (1.0, 2.0):
        model = DefaultCostModel(CostConfig(multiplier=mult, commission_per_share=0.005))
        equity.append(Backtest(Scripted(flip), bars, cost_model=model).run().final_equity)
    assert equity[1] < equity[0]


def test_holding_limit_forces_exit_after_five_sessions() -> None:
    bars = daily("X", DAYS[:10], [10.0] * 10)
    r = Backtest(Scripted(once(Order("X", Side.BUY, 10))), bars).run()
    buy, sell = r.portfolio.fills
    assert buy.timestamp.tz_convert("America/New_York").date() == DAYS[1]
    assert sell.timestamp.tz_convert("America/New_York").date() == DAYS[6]  # 5 sessions later
    assert sell.reason.value == "forced_holding_limit"
    assert len(r.forced_exits) == 1


def test_benchmark_exempt_from_holding_and_position_limits() -> None:
    bars = daily("SPY", DAYS[:10], [100.0] * 10)
    r = Backtest(BuyAndHold("SPY"), bars).run()
    assert len(r.portfolio.fills) == 1
    assert r.portfolio.quantity("SPY") == 999  # 100% of equity, whole shares, after 4 bps
    assert r.rejections == []


@pytest.mark.parametrize(
    ("session", "flatten_utc"),
    [(date(2024, 1, 2), "2024-01-02 20:55"), (date(2024, 11, 29), "2024-11-29 17:55")],  # full day, half-day
)
def test_intraday_flattened_five_minutes_before_close(session: date, flatten_utc: str) -> None:
    bars = minutes("X", session, 50.0)
    r = Backtest(Scripted(once(Order("X", Side.BUY, 10)), horizon="intraday"), bars).run()
    _, sell = r.portfolio.fills
    assert sell.timestamp == pd.Timestamp(flatten_utc, tz="UTC")
    assert sell.reason.value == "forced_intraday_close"
    assert r.portfolio.positions == {}


def test_no_new_intraday_exposure_near_the_close() -> None:
    session = date(2024, 1, 2)
    bars = minutes("X", session, 50.0)
    late = pd.Timestamp("2024-01-02 20:54", tz="UTC")

    def buy_late(ctx: Context, data: DataView) -> Decision:
        return [Order("X", Side.BUY, 10)] if ctx.timestamp == late else None

    r = Backtest(Scripted(buy_late, horizon="intraday"), bars).run()
    assert r.portfolio.fills == []
    assert r.rejections[0].detail == "new intraday exposure too close to the close"


def test_forced_exit_of_halted_symbol_fills_at_its_next_bar() -> None:
    d1, d2 = date(2024, 1, 2), date(2024, 1, 3)
    day1 = minutes("X", d1, 50.0)
    day1 = day1[
        day1.index.get_level_values("timestamp") < pd.Timestamp("2024-01-02 20:50", tz="UTC")
    ]  # halted
    other = minutes("Y", d1, 10.0)
    bars = pd.concat([day1, other, minutes("X", d2, 51.0)])
    r = Backtest(Scripted(once(Order("X", Side.BUY, 10)), horizon="intraday"), bars).run()
    sell = r.portfolio.fills[-1]
    assert sell.reason.value == "forced_intraday_close"
    assert sell.timestamp == pd.Timestamp("2024-01-03 14:30", tz="UTC")


def test_intraday_strategy_rejects_daily_bars() -> None:
    with pytest.raises(ValueError, match="intraday bars"):
        Backtest(Scripted(lambda c, d: None, horizon="intraday"), daily("X", DAYS[:2], [1.0, 1.0]))


def test_position_gross_and_short_limits() -> None:
    syms = [f"S{i}" for i in range(12)]
    bars = pd.concat([daily(s, DAYS[:3], [100.0] * 3) for s in syms])
    r = Backtest(Scripted(once()), bars).run()  # no-op baseline
    assert r.rejections == []

    def big(ctx: Context, data: DataView) -> Decision:
        return {"S0": 0.5, "S1": -0.1} if ctx.session == DAYS[0] else None

    r = Backtest(Scripted(big), bars).run()
    assert r.portfolio.quantity("S0") == 100  # capped at 10%: $10k / $100
    assert r.portfolio.quantity("S1") == 0
    details = {x.detail for x in r.rejections}
    assert {"target above max position", "short target with shorting disabled"} <= details

    def spread(ctx: Context, data: DataView) -> Decision:
        return dict.fromkeys(syms, 0.1) if ctx.session == DAYS[0] else None

    r = Backtest(Scripted(spread), bars).run()
    gross = r.equity["gross"].iloc[-1] / r.equity["equity"].iloc[-1]
    assert gross <= 1.0
    assert any("max gross" in x.detail for x in r.rejections)


def test_order_list_limits() -> None:
    bars = daily("X", DAYS[:3], [100.0] * 3)
    r = Backtest(
        Scripted(once(Order("X", Side.BUY, 1000), Order("X", Side.SELL, 5), Order("NOPE", Side.BUY, 1))), bars
    ).run()
    assert r.portfolio.quantity("X") == 100
    details = [x.detail for x in r.rejections]
    assert "order reduced to fit limits" in details
    assert "order exceeds limits" in details  # selling shares we don't hold, shorting off
    assert "unknown symbol" in details


def test_targets_without_price_and_closing_unlisted_positions() -> None:
    a = daily("A", DAYS[:4], [10.0] * 4)
    b = daily("B", DAYS[2:4], [20.0] * 2)

    def script(ctx: Context, data: DataView) -> Decision:
        if ctx.session == DAYS[0]:
            return {"A": 0.05, "B": 0.05}  # B has no price yet
        if ctx.session == DAYS[2]:
            return {}  # close everything
        return None

    r = Backtest(Scripted(script), pd.concat([a, b])).run()
    assert any(x.detail == "no price yet" for x in r.rejections)
    assert r.portfolio.positions == {}


def test_split_dividend_and_order_cancel_in_backtest() -> None:
    bars = daily("X", DAYS[:5], [400.0, 400.0, 100.0, 100.0, 100.0])
    actions = pd.DataFrame(
        [
            {
                "id": "1",
                "symbol": "X",
                "ex_date": DAYS[2],
                "kind": "split",
                "ratio": 4.0,
                "amount": 0.0,
                "detail": "",
            },
            {
                "id": "2",
                "symbol": "X",
                "ex_date": DAYS[3],
                "kind": "dividend",
                "ratio": 1.0,
                "amount": 1.0,
                "detail": "",
            },
            {
                "id": "3",
                "symbol": "X",
                "ex_date": DAYS[3],
                "kind": "spinoff",
                "ratio": 1.0,
                "amount": 0.0,
                "detail": "",
            },
        ],
        columns=list(ACTION_COLUMNS),
    )
    gtc = Order("X", Side.SELL, 5, OrderType.LIMIT, limit_price=1000.0, tif=TimeInForce.GTC)

    def script(ctx: Context, data: DataView) -> Decision:
        if ctx.session == DAYS[0]:
            return [Order("X", Side.BUY, 10)]
        return [gtc] if ctx.session == DAYS[1] else None  # resting order, cancelled by the split

    r = Backtest(Scripted(script), bars, cost_model=FREE, actions=actions).run()
    assert r.portfolio.quantity("X") == 40
    assert r.portfolio.dividends == pytest.approx(40.0)
    assert r.final_equity == pytest.approx(100_000 + 40.0)  # split is value-neutral; dividend is cash
    assert gtc.status is OrderStatus.CANCELLED


def test_short_borrow_fee() -> None:
    bars = daily("X", DAYS[:4], [100.0] * 4)
    pcfg = PortfolioConfig(shorting_enabled=True)
    r = Backtest(Scripted(once(Order("X", Side.SELL, 100))), bars, portfolio=pcfg, cost_model=FREE).run()
    assert r.portfolio.quantity("X") == -100
    # Short $10k carried into 2 new sessions: 2 x 10,000 x 0.5% / 252.
    assert r.portfolio.costs_paid == pytest.approx(2 * 10_000 * 0.005 / 252)


def test_deterministic() -> None:
    bars = pd.concat(
        [minutes("X", date(2024, 1, 2), lambda i: 100 + (i % 7)), minutes("Y", date(2024, 1, 2), 20.0)]
    )

    def script(ctx: Context, data: DataView) -> Decision:
        closes = data.values("X", n=3)
        return {"X": 0.1 if len(closes) == 3 and closes[-1] > closes[0] else 0.0, "Y": 0.05}

    a = Backtest(Scripted(script, horizon="intraday"), bars).run()
    b = Backtest(Scripted(script, horizon="intraday"), bars).run()
    pd.testing.assert_frame_equal(a.equity, b.equity)
    pd.testing.assert_frame_equal(a.fills, b.fills)


def test_prepared_features_are_visible_and_cut() -> None:
    bars = daily("X", DAYS[:4], [10.0, 11.0, 12.0, 13.0])
    seen: list[list[float]] = []

    class WithFeature(Scripted):
        def prepare(self, bars: pd.DataFrame) -> pd.DataFrame:
            return pd.DataFrame({"ret": bars["close"].groupby(level="symbol").pct_change()}, index=bars.index)

    def script(ctx: Context, data: DataView) -> Decision:
        seen.append(data.values("X", "ret").tolist())
        return None

    Backtest(WithFeature(script), bars).run()
    assert len(seen[1]) == 2
    assert seen[-1][-1] == pytest.approx(13 / 12 - 1)


def test_empty_bars_and_messages() -> None:
    empty = daily("X", DAYS[:1], [1.0]).iloc[:0]
    r = Backtest(Scripted(lambda c, d: None), empty).run()
    assert r.bars == 0
    assert r.equity.empty

    def chatty(ctx: Context, data: DataView) -> Decision:
        ctx.log(f"{ctx.minutes_to_close():.0f} min to close")
        return None

    r = Backtest(
        Scripted(chatty, horizon="intraday"),
        bars_from("X", [pd.Timestamp("2024-01-02 20:58", tz="UTC")], [1.0]),
    ).run()
    assert r.messages[0].endswith("2 min to close")
    assert CAL.is_session(DAYS[0])
    assert Timeframe.MIN1.is_intraday


def test_strategy_cancel_requests() -> None:
    """A strategy can cancel its own open orders; engine-forced exits ignore cancel requests."""
    bars = daily("X", DAYS[:5], [10.0, 11.0, 12.0, 13.0, 14.0])
    seen: list[int] = []

    def script(ctx: Context, data: DataView) -> Decision:
        if not seen:
            seen.append(1)
            return [Order("X", Side.BUY, 10, OrderType.LIMIT, limit_price=1.0, tif=TimeInForce.GTC)]
        for o in ctx.open_orders:
            ctx.cancel(o.id)
        ctx.cancel(999)  # unknown ids are ignored
        return None

    r = Backtest(Scripted(script), bars).run()
    (order,) = r.orders
    assert order.status is OrderStatus.CANCELLED


def test_forced_exits_cannot_be_cancelled() -> None:
    bars = daily("X", DAYS[:9], [10.0] * 9)

    def script(ctx: Context, data: DataView) -> Decision:
        ctx.cancel_all()
        for o in ctx.open_orders:  # even asking by id does nothing to a forced exit
            ctx.cancel(o.id)
        return [Order("X", Side.BUY, 10)] if ctx.position("X") == 0 and ctx.session == DAYS[0] else None

    r = Backtest(Scripted(script), bars).run()
    assert len(r.forced_exits) == 1


def test_pending_entries_are_cancelled_at_the_flatten_point() -> None:
    """Regression (found by the property test): a limit entry sent before the flatten window
    must not fill inside it, after the engine's flatten check has already run."""
    day = DAYS[0]
    # 5-minute bars at 100; the 15:55 bar dips to 95, which would fill a 96 limit buy.
    bars = minutes("X", day, 100.0, tf=Timeframe.MIN5)
    last = bars.index[-1]
    bars.loc[last, ["open", "low"]] = [95.0, 95.0]

    def script(ctx: Context, data: DataView) -> Decision:
        if ctx.timestamp.tz_convert("America/New_York").strftime("%H:%M") == "15:45":
            return [Order("X", Side.BUY, 10, OrderType.LIMIT, limit_price=96.0)]
        return None

    r = Backtest(Scripted(script, horizon="intraday"), bars).run()
    assert r.portfolio.fills == []
    (order,) = r.orders
    assert order.status is OrderStatus.CANCELLED


def test_rebalance_band_skips_small_resizes_only() -> None:
    bars = daily("X", DAYS[:4], [100.0, 100.0, 103.0, 100.0])
    pcfg = PortfolioConfig(min_rebalance_fraction=0.005)
    r = Backtest(Scripted(lambda c, d: {"X": 0.1}), bars, portfolio=pcfg, cost_model=FREE).run()
    assert [f.quantity for f in r.portfolio.fills] == [100.0]  # later 1-3 share trims skipped
    without = Backtest(Scripted(lambda c, d: {"X": 0.1}), bars, cost_model=FREE).run()
    assert len(without.portfolio.fills) > 1
    calls: list[int] = []

    def then_close(ctx: Context, data: DataView) -> Decision:
        calls.append(1)
        return {"X": 0.1} if len(calls) < 2 else {}

    closes = Backtest(Scripted(then_close), bars, portfolio=pcfg).run()
    assert closes.portfolio.quantity("X") == 0  # closing is never skipped


def test_market_volume_reaches_the_broker() -> None:
    """One venue's bars with `market_volume`: the engine keeps the column, so fills use the market's
    liquidity (a 90-share order on 40-share bars fills at once instead of over three bars)."""
    day = sessions(date(2024, 1, 2), 1)[0]
    bars = minutes("X", day, 100.0, volume=40.0)
    full = ExecutionConfig(participation_rate=1.0)

    def buys(frame: pd.DataFrame) -> list[float]:
        r = Backtest(
            Scripted(once(Order("X", Side.BUY, 90)), horizon="intraday"),
            frame,
            cost_model=FREE,
            execution=full,
        ).run()
        return [f.quantity for f in r.portfolio.fills if f.side is Side.BUY]

    assert buys(bars) == [40, 40, 10]  # capped at each bar's 40 shares
    assert buys(bars.assign(market_volume=2_000.0)) == [90]


# ---------------------------------------------------------------- sells-first rebalance (net_pending_sells)
HALF = {"max_position_fraction": 0.5, "min_rebalance_fraction": 0.0}


def _rotate(ctx: Context, data: DataView) -> Decision:
    """Day 0: A and C at 50% each (fully invested). Day 1: rotate A into B, keep C."""
    if ctx.session == DAYS[0]:
        return {"A": 0.5, "C": 0.5}
    if ctx.session == DAYS[1]:
        return {"B": 0.5, "C": 0.5}
    return None


def _rotation_bars(a_volume_day2: float = 1e6, a_halted_day2: bool = False) -> pd.DataFrame:
    """A, B, C flat at 100 for four sessions; A's bar on the rebalance's fill day can be thin or missing."""
    a_days = [d for d in DAYS[:4] if not (a_halted_day2 and d == DAYS[2])]
    return pd.concat(
        [
            *(daily("A", [d], [100.0], volume=a_volume_day2 if d == DAYS[2] else 1e6) for d in a_days),
            daily("B", DAYS[:4], [100.0] * 4),
            daily("C", DAYS[:4], [100.0] * 4),
        ]
    )


def _rotation(
    net: bool, a_volume_day2: float = 1e6, a_halted_day2: bool = False, **limits: float
) -> BacktestResult:
    pcfg = PortfolioConfig.model_validate({**HALF, "net_pending_sells": net, **limits})
    bars = _rotation_bars(a_volume_day2, a_halted_day2)
    return Backtest(Scripted(_rotate), bars, cost_model=FREE, portfolio=pcfg).run()


def test_rebalance_buys_are_rejected_before_the_sells_fill_by_default() -> None:
    """The mechanism behind the champion's ~70% invested: fully invested, a rebalance that sells A and
    buys B of the same size has its buy checked against today's gross (100%), so B is rejected."""
    r = _rotation(net=False)
    assert r.portfolio.quantity("A") == 0  # the sell went through...
    assert r.portfolio.quantity("B") == 0  # ...the buy did not
    assert r.portfolio.quantity("C") == 500
    assert r.portfolio.cash == pytest.approx(50_000.0)  # half the account idle until the next rebalance
    (rej,) = [x for x in r.rejections if x.symbol == "B"]
    assert (rej.detail, rej.requested, rej.allowed) == ("order exceeds limits", 500.0, 0.0)


def test_net_pending_sells_lets_the_rebalance_stay_invested() -> None:
    r = _rotation(net=True)
    assert r.portfolio.quantity("A") == 0
    assert r.portfolio.quantity("B") == 500  # $50k of A sold at 100 buys 500 B at 100
    assert r.portfolio.quantity("C") == 500
    assert r.portfolio.cash == pytest.approx(0.0)
    assert r.rejections == []
    day2 = [(f.symbol, f.side, f.quantity) for f in r.portfolio.fills if f.timestamp.day == DAYS[2].day]
    assert day2 == [("A", Side.SELL, 500), ("B", Side.BUY, 500)]  # same bar, the sell first


def test_net_pending_sells_a_sell_that_does_not_fill_frees_nothing() -> None:
    """A halted on the rebalance's fill bar: its sell can't fill, so B's buy (accepted at the decision)
    gets no cash at the fill; nothing is bought on leverage."""
    r = _rotation(net=True, a_halted_day2=True)
    assert r.portfolio.quantity("A") == 500
    assert r.portfolio.quantity("B") == 0
    assert (r.equity["gross"] <= r.equity["equity"] + 1e-6).all()


def test_net_pending_sells_partial_sell_trims_the_buy_and_gross_cap_holds() -> None:
    """Gross capped at 80% (40% + 40%, $20k cash). A's volume caps its sell at 10% of 2,000 = 200 shares:
    the fill-time room is 80k - 80k = 0 plus what the sale raised: 200 x (100 - 45 bps participation
    penalty, 10% of the bar is 9 points over the 1% threshold at 5 bps each) = $19,910, so B gets 199
    shares, not 400 (and the $20k of cash stays idle: spending it would break the 80% cap)."""
    r = _rotation(net=True, a_volume_day2=2_000.0, max_position_fraction=0.4, max_gross_exposure=0.8)
    day2 = [(f.symbol, f.quantity) for f in r.portfolio.fills if f.timestamp.day == DAYS[2].day]
    assert day2 == [("A", 200), ("B", 199)]
    assert r.portfolio.cash >= 20_000.0 - 1e-6
    assert (r.equity["gross"] <= 0.8 * r.equity["equity"] + 1e-6).all()


def test_net_pending_sells_order_lists_check_sells_first_and_count_pending_orders() -> None:
    bars = pd.concat([daily(s, DAYS[:4], [100.0] * 4) for s in ("A", "B", "C")])
    pcfg = PortfolioConfig(max_position_fraction=1.0, net_pending_sells=True)

    def script(ctx: Context, data: DataView) -> Decision:
        if ctx.session == DAYS[0]:
            return [Order("A", Side.BUY, 1000)]  # fully invested in A
        if ctx.session == DAYS[1]:
            # The buy comes first in the list; the sell is still checked (and counted) first.
            return [
                Order("B", Side.BUY, 400),
                Order("A", Side.SELL, 600),
                Order("C", Side.BUY, 200, OrderType.LIMIT, limit_price=50.0, tif=TimeInForce.GTC),
            ]
        if ctx.session == DAYS[2]:
            return [Order("B", Side.BUY, 300)]  # C's resting limit still claims 200 x $100 of room
        return None

    r = Backtest(Scripted(script), bars, cost_model=FREE, portfolio=pcfg).run()
    sent = [o for o in r.orders if o.submitted_at is not None]
    # Day 1: A 1,000 -> 400 after its sell frees $60k: B 400 ($40k) and C 200 ($20k) fit, in list order.
    assert [(o.symbol, o.quantity) for o in sent[1:4]] == [("B", 400), ("A", 600), ("C", 200)]
    assert r.portfolio.quantity("A") == 400
    assert r.portfolio.quantity("B") == 400
    # Day 2: A $40k + B $40k + C's resting $20k limit = 100% gross: no room for 300 more B.
    assert [(x.symbol, x.detail) for x in r.rejections] == [("B", "order exceeds limits")]
    # Default: day 1's buys see 100% gross and are rejected; day 2's B buy gets the idle cash instead.
    off = Backtest(
        Scripted(script), bars, cost_model=FREE, portfolio=PortfolioConfig(max_position_fraction=1.0)
    ).run()
    assert off.portfolio.quantity("B") == 300
    assert {x.symbol for x in off.rejections} == {"B", "C"}


def test_net_pending_sells_ignored_by_benchmarks_and_needs_long_only() -> None:
    bars = daily("SPY", DAYS[:3], [100.0] * 3)
    pcfg = PortfolioConfig(net_pending_sells=True)
    r = Backtest(BuyAndHold("SPY"), bars, cost_model=FREE, portfolio=pcfg).run()
    assert r.portfolio.quantity("SPY") > 0
    with pytest.raises(ValueError, match="long-only"):
        PortfolioConfig(net_pending_sells=True, shorting_enabled=True)


# ---------------------------------------------------------------- purchases added up as on paper
def _reshuffle(**portfolio: Any) -> BacktestResult:
    """Made-up data: every second day another four of eight names, a quarter of the equity each."""
    rng = np.random.default_rng(3)
    names = list("ABCDEFGH")
    paths = {s: 50 * np.exp(np.cumsum(rng.normal(0, 0.02, len(DAYS)))) for s in names}
    bars = pd.concat([daily(s, DAYS, [round(float(p), 2) for p in paths[s]]) for s in names])
    picks = {d: sorted(rng.choice(names, 4, replace=False)) for d in DAYS[::2]}

    def script(ctx: Context, data: DataView) -> Decision:
        return {str(s): 0.25 for s in picks[ctx.session]} if ctx.session in picks else None

    pcfg = PortfolioConfig.model_validate({"max_position_fraction": 0.25, **portfolio})
    return Backtest(Scripted(script), bars, cost_model=FREE, portfolio=pcfg).run()


def test_the_default_fills_are_those_from_before_the_option() -> None:
    """Pinned with the code before `gross_counts_pending`."""
    fills = [
        f"{f.timestamp:%m%d} {f.symbol} {f.side.value} {f.quantity:g}" for f in _reshuffle().portfolio.fills
    ]
    assert (len(fills), hashlib.sha256("|".join(fills).encode()).hexdigest()[:16]) == (33, "ab40ed93b5f89c76")
    off = _reshuffle(gross_counts_pending=False).portfolio.fills
    assert [(f.symbol, f.quantity, f.price) for f in off] == [
        (f.symbol, f.quantity, f.price) for f in _reshuffle().portfolio.fills
    ]


# The champion's rebalance of 2026-12-21 (closes) that was sent on 2026-12-22: BABA and BKNG held.
CLOSES = {
    "ACN": 218.71, "BABA": 84.72, "BKNG": 151.25, "CRM": 155.35, "HD": 327.56, "INSM": 170.12, "KO": 92.78,
    "LLY": 1314.47, "MU": 800.0, "PG": 173.06, "SNDK": 91.85, "TJX": 136.33,
}  # fmt: skip
SENT = {"ACN": 45, "CRM": 64, "HD": 30, "INSM": 59, "KO": 108, "LLY": 7, "MU": 12, "PG": 58}


def _rebalance_of_1222(**portfolio: Any) -> BacktestResult:
    def script(ctx: Context, data: DataView) -> Decision:
        if ctx.session == DAYS[0]:
            return [Order("BABA", Side.BUY, 61), Order("BKNG", Side.BUY, 68)]
        if ctx.session == DAYS[1]:
            return {s: 0.1 for s in CLOSES if s not in ("BABA", "BKNG")}
        return None

    bars = pd.concat([daily(s, DAYS[:4], [p] * 4) for s, p in CLOSES.items()])
    pcfg = PortfolioConfig(starting_cash=100_392.06, max_position_fraction=0.11, **portfolio)
    return Backtest(Scripted(script), bars, cost_model=FREE, portfolio=pcfg).run()


def test_gross_counts_pending_refuses_what_paper_refused_on_2026_12_22() -> None:
    """BABA and BKNG ($15,453, 15.4%) count until they are sold; eight purchases fit up to 93.6%; SNDK would
    make it 1.036x, and after it TJX 1.035x: refused whole."""
    r = _rebalance_of_1222(gross_counts_pending=True)
    assert {s: p.quantity for s, p in r.portfolio.positions.items()} == SENT
    assert [(x.symbol, x.requested, x.allowed) for x in r.rejections] == [
        ("SNDK", 109, 0.0),
        ("TJX", 73, 0.0),
    ]
    assert "gross" in r.rejections[0].detail
    # By default each purchase is checked alone, against 85% of free room.
    held = {s: p.quantity for s, p in _rebalance_of_1222().portfolio.positions.items()}
    assert held == {**SENT, "SNDK": 109, "TJX": 73}


def test_gross_counts_pending_never_trims_and_skips_only_what_does_not_fit() -> None:
    def script(ctx: Context, data: DataView) -> Decision:
        if ctx.session == DAYS[0]:
            return [Order("A", Side.BUY, 500)]
        if ctx.session == DAYS[1]:
            return [Order("B", Side.BUY, 400), Order("A", Side.SELL, 500), Order("C", Side.BUY, 200),
                    Order("D", Side.BUY, 100)]  # fmt: skip
        return None

    bars = pd.concat([daily(s, DAYS[:4], [100.0] * 4) for s in "ABCD"])
    pcfg = PortfolioConfig(max_position_fraction=1.0, gross_counts_pending=True)
    r = Backtest(Scripted(script), bars, cost_model=FREE, portfolio=pcfg).run()
    # 50% held (the sale changes nothing) + 40%: C's 20% doesn't fit, D's 10% makes exactly 100%.
    assert {s: p.quantity for s, p in r.portfolio.positions.items()} == {"B": 400, "D": 100}
    assert [(x.symbol, x.requested, x.allowed) for x in r.rejections] == [("C", 200, 0.0)]


def test_gross_counts_pending_counts_older_working_orders_and_the_position_limit() -> None:
    def script(ctx: Context, data: DataView) -> Decision:
        if ctx.session == DAYS[0]:  # never fills, but claims its room at the last price, as on paper
            return [Order("A", Side.BUY, 300, OrderType.LIMIT, limit_price=50.0, tif=TimeInForce.GTC)]
        if ctx.session == DAYS[1]:
            return [Order("A", Side.BUY, 300), Order("B", Side.BUY, 500), Order("C", Side.BUY, 210)]
        return None

    bars = pd.concat([daily(s, DAYS[:4], [100.0] * 4) for s in "ABC"])
    pcfg = PortfolioConfig(max_position_fraction=0.5, gross_counts_pending=True)
    r = Backtest(Scripted(script), bars, cost_model=FREE, portfolio=pcfg).run()
    assert [(x.symbol, x.requested, x.allowed) for x in r.rejections] == [("A", 300, 0.0), ("C", 210, 0.0)]
    assert "position" in r.rejections[0].detail  # 30% waiting + 30% > 50%
    assert "gross" in r.rejections[1].detail
    assert r.portfolio.quantity("B") == 500


def test_gross_counts_pending_ignored_by_benchmarks() -> None:
    bars = daily("SPY", DAYS[:3], [100.0] * 3)
    r = Backtest(
        BuyAndHold("SPY"), bars, cost_model=FREE, portfolio=PortfolioConfig(gross_counts_pending=True)
    ).run()
    assert r.portfolio.quantity("SPY") == 1000


# ---------------------------------------------------------------- tickers that stop trading
def dying(reused: bool = False) -> pd.DataFrame:
    """X stops after the 4th session at $20 (and maybe comes back at $80 as another company); SPY trades on."""
    frames = [daily("SPY", DAYS[:8], [100.0] * 8), daily("X", DAYS[:4], [10.0, 10.0, 10.0, 20.0])]
    if reused:
        frames.append(daily("X", DAYS[6:8], [80.0, 80.0]))
    return pd.concat(frames).sort_index()


@pytest.mark.parametrize(("loss", "price"), [(0.0, 20.0), (0.3, 14.0), (1.0, 0.0)])
def test_a_dead_ticker_is_settled_at_its_last_close_less_the_loss(loss: float, price: float) -> None:
    strategy = Scripted(once(Order("X", Side.BUY, 100)))
    r = Backtest(strategy, dying(), cost_model=FREE, endings={"X": [Ending(DAYS[3], loss)]}).run()
    out = r.portfolio.fills[-1]
    assert (out.reason, out.side, out.quantity) == (ExitReason.DELISTED, Side.SELL, 100)
    assert out.price == pytest.approx(price)
    assert out.timestamp == pd.Timestamp(DAYS[4].isoformat(), tz="America/New_York").tz_convert("UTC")
    assert not r.portfolio.positions
    # nothing is known on the last session itself: the loss is booked on the next one
    equity = r.equity["equity"].tolist()
    assert equity[3] == pytest.approx(101_000)
    assert equity[4:] == pytest.approx([100_000 + 100 * (price - 10)] * 4)


def test_a_short_gains_nothing_from_a_failure() -> None:
    r = Backtest(
        Scripted(once(Order("X", Side.SELL, 100))),
        dying(),
        portfolio=PortfolioConfig(shorting_enabled=True),
        cost_model=DefaultCostModel(CostConfig(half_spread_bps=0.0, borrow_fee_annual=0.0)),
        endings={"X": [Ending(DAYS[3], 1.0)]},
    ).run()
    assert r.portfolio.fills[-1].price == 20.0
    assert r.final_equity == pytest.approx(99_000)


def test_an_open_order_does_not_reach_the_next_company_with_the_ticker() -> None:
    """The exit is sent on the last session and can't fill before the ticker is reused at $80."""

    def trade(ctx: Context, data: DataView) -> Decision:
        if ctx.session == DAYS[0]:
            return [Order("X", Side.BUY, 100)]
        if ctx.session == DAYS[3]:
            return [Order("X", Side.SELL, 100, tif=TimeInForce.GTC)]
        return None

    def final(endings: dict[str, list[Ending]] | None) -> float:
        return (
            Backtest(Scripted(trade), dying(reused=True), cost_model=FREE, endings=endings).run().final_equity
        )

    assert final(None) == pytest.approx(107_000)  # the fault: "sold" at the new company's price
    r = Backtest(
        Scripted(trade), dying(reused=True), cost_model=FREE, endings={"X": [Ending(DAYS[3], 0.0)]}
    ).run()
    assert r.final_equity == pytest.approx(101_000)
    assert [f.reason for f in r.portfolio.fills] == [ExitReason.STRATEGY, ExitReason.DELISTED]


def test_an_old_ending_leaves_the_first_sessions_orders_alone() -> None:
    """X died years ago and its ticker was reused: day-1 orders in the new X must live."""
    r = Backtest(
        Scripted(once(Order("X", Side.BUY, 100))),
        dying(),
        cost_model=FREE,
        endings={"X": [Ending(date(2020, 1, 2), 1.0)]},
    ).run()
    assert [f.quantity for f in r.portfolio.fills] == [100]
    assert r.portfolio.quantity("X") == 100


def test_endings_before_the_run_or_without_a_position_change_nothing() -> None:
    strategy = once(Order("SPY", Side.BUY, 10))
    plain = Backtest(Scripted(strategy), dying()).run()
    ended = Backtest(
        Scripted(once(Order("SPY", Side.BUY, 10))),
        dying(),
        endings={"X": [Ending(date(2020, 1, 2), 1.0), Ending(DAYS[3], 1.0)], "OLD": [Ending(DAYS[2], 1.0)]},
    ).run()
    pd.testing.assert_frame_equal(plain.equity, ended.equity)
    assert plain.portfolio.fills_frame().equals(ended.portfolio.fills_frame())


def stale(volume: float | None = None, held: int = 100, **kw: Any) -> list[str]:
    """The warnings of a run that holds X, whose last trade is on the 4th of 8 sessions. `volume`: X has
    bars of this volume on the 5th to 8th, as Alpaca repeats a dead ticker's last price."""
    bars = dying()
    if volume is not None:
        bars = pd.concat([bars, daily("X", DAYS[4:8], [20.0] * 4, volume=volume)]).sort_index()
    trade = once(Order("X", Side.BUY, held)) if held else once(Order("SPY", Side.BUY, 1))
    messages = Backtest(Scripted(trade), bars, cost_model=FREE, **kw).run().messages
    return [m for m in messages if STALE_NOTE in m]


def test_a_position_without_a_trade_for_long_is_named_once() -> None:
    # before the 7th session X has missed the 5th and 6th: more than one
    (note,) = stale(stale_after_sessions=1)
    assert note.startswith(str(DAYS[6]))
    assert f"X {STALE_NOTE} since {DAYS[3]}" in note
    assert stale(volume=0.0, stale_after_sessions=1) == [note]  # a bar without volume is no trade
    assert stale(volume=5000.0, stale_after_sessions=1) == []
    assert len(stale(stale_after_sessions=2)) == 1
    assert stale(stale_after_sessions=3) == []  # three missed before the last session: not more than three


def test_no_warning_without_the_setting_a_position_or_after_a_settled_ending() -> None:
    assert stale() == []
    assert stale(held=0, stale_after_sessions=1) == []
    assert stale(stale_after_sessions=1, endings={"X": [Ending(DAYS[3], 0.0)]}) == []


# ---------------------------------------------------------------- holds of up to seven sessions (research only)
def action(symbol: str, day: date, kind: str, ratio: float = 1.0, amount: float = 0.0) -> tuple[object, ...]:
    return (f"{symbol}{day}{kind}", symbol, day, kind, ratio, amount, "")


def test_a_research_run_may_hold_seven_sessions() -> None:
    bars = daily("X", DAYS[:10], [10.0] * 10)
    r = Backtest(
        Scripted(once(Order("X", Side.BUY, 10))), bars, portfolio=PortfolioConfig(max_holding_days=7)
    ).run()
    buy, sell = r.portfolio.fills
    assert [f.timestamp.tz_convert("America/New_York").date() for f in (buy, sell)] == [DAYS[1], DAYS[8]]
    assert sell.reason is ExitReason.FORCED_HOLDING_LIMIT


def test_the_holding_limit_counts_from_the_first_purchase() -> None:
    """Adding to a position doesn't restart its clock, so a name wanted all the time is still sold."""
    bars = daily("X", DAYS[:10], [10.0] * 10)

    def add(ctx: Context, data: DataView) -> Decision:
        return [Order("X", Side.BUY, 10)] if ctx.session in (DAYS[0], DAYS[4]) else None

    r = Backtest(Scripted(add), bars, portfolio=PortfolioConfig(max_holding_days=7)).run()
    out = r.portfolio.fills[-1]
    assert (out.quantity, out.timestamp.tz_convert("America/New_York").date()) == (20, DAYS[8])


def test_seven_session_hold_with_split_and_dividends_hand_computed() -> None:
    """100 shares at $50: +$1 a share, a 2:1 split, +$0.60 on the new shares, sold by the limit at $30."""
    prices = [50.0, 50.0, 52.0, 51.0, 26.0, 27.0, 28.0, 29.0, 30.0, 31.0]
    actions = pd.DataFrame(
        [
            action("X", DAYS[1], "dividend", amount=9.0),  # bought at this open: not entitled
            action("X", DAYS[3], "dividend", amount=1.0),
            action("X", DAYS[4], "split", ratio=2.0),
            action("X", DAYS[6], "dividend", amount=0.6),
            action("X", DAYS[8], "dividend", amount=0.5),  # sold at this open: held overnight, entitled
            action("X", DAYS[9], "dividend", amount=9.0),  # sold the day before
        ],
        columns=list(ACTION_COLUMNS),
    )
    r = Backtest(
        Scripted(once(Order("X", Side.BUY, 100))),
        daily("X", DAYS[:10], prices),
        portfolio=PortfolioConfig(max_holding_days=7),
        cost_model=FREE,
        actions=actions,
    ).run()
    assert r.portfolio.dividends == pytest.approx(100 * 1.0 + 200 * 0.6 + 200 * 0.5)  # 320
    # price gain on the holding plus the dividends so far
    want = [0, 0, 200, 100 + 100, 200 + 100, 400 + 100, 600 + 220, 800 + 220, 1000 + 320, 1000 + 320]
    assert r.equity["equity"].tolist() == pytest.approx([100_000 + x for x in want])


def test_drift_is_left_alone_and_a_rebalance_trades_only_the_difference() -> None:
    bars = daily("X", DAYS[:6], [100.0, 100.0, 120.0, 120.0, 120.0, 120.0])

    def twice(ctx: Context, data: DataView) -> Decision:
        return {"X": 0.1} if ctx.session in (DAYS[0], DAYS[3]) else None

    r = Backtest(Scripted(twice), bars, cost_model=FREE).run()
    # 100 shares; at $120 equity is 102,000 and 10% of it 85 shares: only 15 are sold.
    assert [(f.side, f.quantity) for f in r.portfolio.fills] == [(Side.BUY, 100), (Side.SELL, 15)]
    assert r.equity["gross"].tolist() == pytest.approx([0, 10_000, 12_000, 12_000, 10_200, 10_200])


def test_the_benchmark_gets_the_same_dividends_as_a_strategy() -> None:
    bars = daily("SPY", DAYS[:7], [100.0] * 7)
    paid = pd.DataFrame([action("SPY", DAYS[3], "dividend", amount=2.0)], columns=list(ACTION_COLUMNS))
    held = Backtest(
        Scripted(once(Order("SPY", Side.BUY, 1000))),
        bars,
        portfolio=PortfolioConfig(max_position_fraction=1.0),
        cost_model=FREE,
        actions=paid,
    ).run()
    spy = Backtest(BuyAndHold("SPY"), bars, cost_model=FREE, actions=paid).run()
    assert spy.equity["equity"].tolist() == held.equity["equity"].tolist()
    assert spy.final_equity == pytest.approx(102_000)
    assert spy.portfolio.quantity("SPY") == 1020  # reinvested at the next open


# ---------------------------------------------------------------- holds of weeks to months (research only)
LONG = sessions(date(2024, 1, 2), 30)


def limit(days: int, **kw: Any) -> PortfolioConfig:
    """As `ResolvedRun.limits` does it: validation refuses more than seven sessions."""
    return PortfolioConfig(**kw).model_copy(update={"max_holding_days": days})


def event(symbol: str, day: date, kind: str, detail: str = "", **kw: float) -> tuple[object, ...]:
    return (*action(symbol, day, kind, **kw)[:-1], detail)


def frame(*rows: tuple[object, ...]) -> pd.DataFrame:
    return pd.DataFrame(list(rows), columns=list(ACTION_COLUMNS))


def strict(script: Any, bars: pd.DataFrame, days: int = 12, **kw: Any) -> BacktestResult:
    return Backtest(
        Scripted(script), bars,
        **{"portfolio": limit(days), "cost_model": FREE, "endings": {}, "stale_after_sessions": 3,
           "strict_holds": True, **kw},
    ).run()  # fmt: skip


def test_a_twelve_session_hold_hand_computed() -> None:
    """101 shares at $50. $1 a share: +$101. A 3:2 split makes 151.5 shares; the half is paid at 60 / 1.5 = $40:
    +$20. $0.50 on 151 shares: +$75.50. Sold by the limit at the open of the 12th session after the purchase."""
    prices = [50.0] * 3 + [60.0] * 5 + [40.0] * 5 + [42.0] * 17
    actions = frame(
        event("X", LONG[5], "dividend", amount=1.0),
        event("X", LONG[8], "split", ratio=1.5),
        event("X", LONG[11], "dividend", amount=0.5),
        event("X", LONG[14], "dividend", amount=9.0),  # sold the day before
    )
    r = strict(once(Order("X", Side.BUY, 101)), daily("X", LONG, prices), actions=actions)
    buy, half, out = r.portfolio.fills
    day = [f.timestamp.tz_convert("America/New_York").date() for f in (buy, half, out)]
    assert day == [LONG[1], LONG[8], LONG[13]]
    assert (half.quantity, half.price, half.reason) == (0.5, 40.0, ExitReason.CASH_IN_LIEU)
    assert (out.quantity, out.price, out.reason) == (151.0, 42.0, ExitReason.FORCED_HOLDING_LIMIT)
    assert r.portfolio.dividends == pytest.approx(101 + 75.5)
    assert r.final_equity == pytest.approx(100_000 - 101 * 50 + 101 + 20 + 75.5 + 151 * 42)
    # the marks on the way: $60 with the dividend, then the same worth after the split
    assert r.equity["equity"].iloc[7] == pytest.approx(100_000 + 1010 + 101)
    assert r.equity["equity"].iloc[8] == pytest.approx(100_000 + 1010 + 101)


def split_run(
    script: Any, ratio: float, before: float, *, days: int = 7, **kw: Any
) -> tuple[BacktestResult, list[tuple[str, float, float, str]]]:
    """A normal run over 30 sessions, X splitting at `LONG[4]` with its value unchanged, and its fills."""
    bars = daily("X", LONG, [before] * 4 + [before / ratio] * 26)
    cfg = PortfolioConfig(max_holding_days=days, **kw)
    actions = frame(event("X", LONG[4], "split", ratio=ratio))
    r = Backtest(Scripted(script), bars, portfolio=cfg, cost_model=FREE, actions=actions).run()
    return r, [(f.side.value, f.quantity, f.price, f.reason.value) for f in r.portfolio.fills]


@pytest.mark.parametrize(
    ("ratio", "before", "part", "price", "whole"),
    [
        (1.5, 30.0, 0.5, 20.0, 151),  # 3:2 on 101 shares: 151.5
        (1.0085, 20.17, 0.8585, 20.0, 101),  # a stock dividend of 0.85%: 101.8585
        (0.05, 2.0, 0.05, 40.0, 5),  # 1:20: 5.05
    ],
)
@pytest.mark.parametrize("side", [Side.BUY, Side.SELL])
def test_a_split_never_leaves_a_fraction(
    ratio: float, before: float, part: float, price: float, whole: int, side: Side
) -> None:
    """A long is paid the fraction, a short pays it; the rest leaves whole, and nothing is won or lost."""
    r, fills = split_run(once(Order("X", side, 101)), ratio, before, shorting_enabled=True)
    back = "sell" if side is Side.BUY else "buy"
    assert [(s, why) for s, _, _, why in fills] == [
        (side.value, "strategy"), (back, "cash_in_lieu"), (back, "forced_holding_limit")
    ]  # fmt: skip
    assert fills[1][1:3] == pytest.approx((part, price))
    assert fills[2][1:3] == pytest.approx((whole, price))
    assert r.portfolio.positions == {}
    borrowed = r.portfolio.costs_paid  # a short's fee; trades are free and the value never changes
    assert (borrowed > 0) == (side is Side.SELL)
    assert r.portfolio.cash == pytest.approx(100_000 - borrowed)


def test_a_reverse_split_to_less_than_a_share_pays_the_whole_holding() -> None:
    r, fills = split_run(once(Order("X", Side.BUY, 101)), 0.005, 2.0)  # 1:200: 0.505 at $400
    assert [f[3] for f in fills] == ["strategy", "cash_in_lieu"]
    assert fills[1][1:3] == pytest.approx((0.505, 400.0))
    assert r.portfolio.positions == {}
    assert r.portfolio.cash == pytest.approx(100_000)


@pytest.mark.parametrize("exit_by", ["strategy", "forced_holding_limit"])
def test_a_stock_can_be_bought_again_after_an_odd_split(exit_by: str) -> None:
    """Sold by an ordinary order or by the limit. Its second hold starts afresh and gets its full time."""

    def script(ctx: Context, data: DataView) -> Decision:
        day = LONG.index(ctx.session)
        if day == 0:
            return [Order("X", Side.BUY, 101)]
        if day == 4 and exit_by == "strategy":
            return {"X": 0.0}
        if day == 10:
            assert ctx.position("X") == 0
            return [Order("X", Side.BUY, 77)]
        return None

    r, fills = split_run(script, 1.5, 30.0, days=5)
    assert fills == [
        ("buy", 101, 30.0, "strategy"), ("sell", 0.5, 20.0, "cash_in_lieu"), ("sell", 151, 20.0, exit_by),
        ("buy", 77, 20.0, "strategy"), ("sell", 77, 20.0, "forced_holding_limit"),
    ]  # fmt: skip
    day = [f.timestamp.tz_convert("America/New_York").date() for f in r.portfolio.fills]
    assert day == [LONG[1], LONG[4], LONG[5 if exit_by == "strategy" else 6], LONG[11], LONG[16]]


@pytest.mark.parametrize("side", [Side.BUY, Side.SELL])
@pytest.mark.parametrize("dividend_first", [True, False])
def test_a_fraction_is_never_paid_the_days_dividend_twice(dividend_first: bool, side: Side) -> None:
    """101 shares at $30, then a 3:2 split and $3 for each old share ($2 for each new one) on one day: $18.
    In both orders $303 of dividends (101 x 3 = 151.5 x 2) and half a share at 20 - 2 = $18."""
    split = event("X", LONG[4], "split", ratio=1.5)
    paid = event("X", LONG[4], "dividend", amount=3.0 if dividend_first else 2.0)
    r = Backtest(
        Scripted(once(Order("X", side, 101))),
        daily("X", LONG, [30.0] * 4 + [18.0] * 26),
        portfolio=PortfolioConfig(shorting_enabled=True),
        cost_model=FREE,
        actions=frame(*((paid, split) if dividend_first else (split, paid))),
    ).run()
    half = r.portfolio.fills[1]
    assert (half.quantity, half.price) == pytest.approx((0.5, 18.0))
    assert r.portfolio.dividends == pytest.approx(side.sign * 303)
    borrowed = r.portfolio.costs_paid  # a short's fee
    assert r.portfolio.cash == pytest.approx(100_000 - borrowed)


@pytest.mark.parametrize("dividend_at", [0, 1, 2])
def test_two_splits_on_one_day_pay_one_fraction(dividend_at: int) -> None:
    """101 shares at $30, a 3:2 and a 5:4 split: 189.375 shares at $16. $3.75 for each old share is $2 for each
    new one ($2.50 between the splits): $378.75, and 0.375 of a share at 16 - 2 = $14. 189 stay, at $14."""
    rows = [event("X", LONG[4], "split", ratio=q) for q in (1.5, 1.25)]
    rows.insert(dividend_at, event("X", LONG[4], "dividend", amount=(3.75, 2.5, 2.0)[dividend_at]))
    bars = daily("X", LONG, [30.0] * 4 + [14.0] * 26)
    r = Backtest(Scripted(once(Order("X", Side.BUY, 101))), bars, cost_model=FREE, actions=frame(*rows)).run()
    _, part, out = r.portfolio.fills
    assert (part.quantity, part.price) == pytest.approx((0.375, 14.0))
    assert part.reason is ExitReason.CASH_IN_LIEU
    assert out.quantity == 189
    assert r.portfolio.dividends == pytest.approx(378.75)
    assert r.portfolio.cash == pytest.approx(100_000)


def test_two_splits_that_make_whole_shares_pay_nothing() -> None:
    """101 shares, 3:2 and then 2:1: 151.5 on the way, 303 at the end."""
    actions = frame(*(event("X", LONG[4], "split", ratio=q) for q in (1.5, 2.0)))
    bars = daily("X", LONG, [30.0] * 4 + [10.0] * 26)
    r = Backtest(Scripted(once(Order("X", Side.BUY, 101))), bars, cost_model=FREE, actions=actions).run()
    assert [(f.quantity, f.reason.value) for f in r.portfolio.fills] == [
        (101, "strategy"), (303, "forced_holding_limit")
    ]  # fmt: skip


def test_splits_that_leave_whole_shares_and_fractional_accounts_pay_nothing() -> None:
    for ratio, shares, fractional in (
        (1.5, 100, False),
        (2.0, 101, False),
        (0.05, 100, False),
        (1.5, 101, True),
    ):
        _, fills = split_run(once(Order("X", Side.BUY, shares)), ratio, 30.0, fractional_shares=fractional)
        assert fills == [
            ("buy", shares, 30.0, "strategy"),
            ("sell", pytest.approx(shares * ratio), pytest.approx(30 / ratio), "forced_holding_limit"),
        ]


@pytest.mark.parametrize(
    ("row", "message"),
    [
        (event("X", LONG[4], "spinoff"), "spin-off: the new company's shares are missing"),
        (event("X", LONG[4], "other", "rights_distributions"), "rights_distributions: its effect"),
        (event("X", LONG[4], "other"), "unknown action"),
        (event("X", date(2024, 1, 6), "dividend", amount=1.0), "dividend on a day without bars"),  # Saturday
        (event("X", date(2024, 1, 6), "split", ratio=2.0), "split on a day without bars"),
    ],
)
def test_strict_holds_refuse_what_the_books_cannot_show(row: tuple[object, ...], message: str) -> None:
    bars = daily("X", LONG, [30.0] * 30)
    with pytest.raises(ValueError, match=message):
        strict(once(Order("X", Side.BUY, 100)), bars, actions=frame(row))
    # not held on that day: nothing to book
    late = event("X", LONG[20], str(row[3]), str(row[6]))
    strict(once(Order("X", Side.BUY, 100)), bars, actions=frame(late))
    strict(lambda ctx, data: None, bars, actions=frame(row))


def test_strict_holds_accept_what_changes_nothing() -> None:
    rows = [
        event("X", LONG[4], "other", "name_changes X -> X"),
        event("X", LONG[5], "other", "stock_mergers"),  # X buys another company
        event("X", LONG[1], "spinoff"),  # bought at this open: not entitled
    ]
    r = strict(once(Order("X", Side.BUY, 100)), daily("X", LONG, [30.0] * 30), actions=frame(*rows))
    assert r.final_equity == pytest.approx(100_000)


@pytest.mark.parametrize("amount", [50.0, 60.0])
def test_strict_holds_refuse_a_dividend_that_the_adjusted_prices_leave_out(amount: float) -> None:
    """`adjustment_factors` can't take $50 or more off a $50 close, while the account would be paid."""
    bars, buy = daily("X", LONG, [50.0] * 30), Order("X", Side.BUY, 100)
    big = frame(event("X", LONG[5], "dividend", amount=amount))
    assert adjustment_factors(big, pd.Series([50.0] * 30, index=LONG), LONG[-1]).skipped
    with pytest.raises(ValueError, match=f"{LONG[5]} X dividend {amount:g} at or above the last price 50"):
        strict(once(buy), bars, actions=big)
    strict(lambda ctx, data: None, bars, actions=big)  # not held
    assert strict(once(Order("X", Side.BUY, 100)), bars, actions=big, strict_holds=False).final_equity > 1e5
    fine = frame(event("X", LONG[5], "dividend", amount=49.0))
    assert strict(once(Order("X", Side.BUY, 100)), bars, actions=fine).final_equity == pytest.approx(104_900)


def test_strict_holds_refuse_a_dead_stock_without_an_ending() -> None:
    bars = pd.concat([daily("SPY", LONG, [100.0] * 30), daily("X", LONG[:6], [20.0] * 6)]).sort_index()
    buy = Order("X", Side.BUY, 100)
    with pytest.raises(ValueError, match=f"X no trade since {LONG[5]}, still held at the end"):
        strict(once(buy), bars)
    later = frame(event("X", LONG[8], "spinoff"))  # after its life: settled before, so not ours
    r = strict(once(Order("X", Side.BUY, 100)), bars, actions=later, endings={"X": [Ending(LONG[5], 0.3)]})
    assert r.final_equity == pytest.approx(100_000 - 100 * 20 * 0.3)
    # three sessions without a trade at the end are within `stale_after_sessions`
    days = pd.DatetimeIndex(bars.index.get_level_values("timestamp")).tz_convert("America/New_York").date
    strict(once(Order("X", Side.BUY, 100)), bars[days <= LONG[8]])


def test_strict_holds_need_the_endings() -> None:
    bars = daily("X", LONG, [30.0] * 30)
    for missing in ("endings", "stale_after_sessions"):
        with pytest.raises(ValueError, match="needs the endings table"):
            strict(once(), bars, 12, **{missing: None})


def test_long_holds_never_depend_on_the_future() -> None:
    """Truncation: with the bars and actions cut after session k, everything up to k is the same."""
    days = sessions(date(2023, 1, 3), 120)
    rng = np.random.default_rng(11)
    names = ["A", "B", "C", "D"]
    walks = {s: list(40 * np.cumprod(1 + rng.normal(0, 0.03, len(days)))) for s in names}
    bars = pd.concat([daily(s, days, walks[s]) for s in names]).sort_index()
    rows = [event(s, days[20 + 9 * i], "dividend", amount=0.5) for i, s in enumerate(names)]
    rows += [event("A", days[33], "split", ratio=1.5), event("B", days[60], "split", ratio=1 / 3)]
    of_bar = pd.DatetimeIndex(bars.index.get_level_values("timestamp")).tz_convert("America/New_York").date

    def losers(ctx: Context, data: DataView) -> Decision:
        """Each day buy the stock that fell most over ten closes, if it isn't held."""
        moves = {}
        for s in names:
            close = data.values(s, "close", 10)
            if len(close) == 10 and not ctx.position(s):
                moves[s] = close[-1] / close[0]
        return [Order(min(moves, key=lambda s: moves[s]), Side.BUY, 101)] if moves else None

    def until(k: int) -> BacktestResult:
        cut = frame(*[r for r in rows if r[2] <= days[k]])  # type: ignore[operator]
        return strict(losers, bars[of_bar <= days[k]], days=25, actions=cut)

    full = until(len(days) - 1)
    held = full.portfolio.fills_frame()
    assert {"forced_holding_limit", "cash_in_lieu"} <= set(held["reason"])
    for k in (30, 47, 61, 95):
        part = until(k)
        end = part.equity.index[-1]
        pd.testing.assert_frame_equal(part.equity, full.equity[:end])
        pd.testing.assert_frame_equal(part.portfolio.fills_frame(), held[:end])
