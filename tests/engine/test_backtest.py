"""Behavioral tests for the backtest loop (SPEC §4, §13)."""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from tests.engine.conftest import CAL, Scripted, bars_from, daily, minutes, once, sessions
from walkforward.config import CostConfig, ExecutionConfig, PortfolioConfig
from walkforward.data.bars import Timeframe
from walkforward.data.sources.base import ACTION_COLUMNS
from walkforward.engine.backtest import Backtest, BacktestResult
from walkforward.engine.costs import DefaultCostModel
from walkforward.engine.dataview import DataView, LookaheadError
from walkforward.engine.orders import Order, OrderStatus, OrderType, Side, TimeInForce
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
