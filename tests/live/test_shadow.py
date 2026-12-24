"""Shadow replay, paper-vs-simulated tracking and the parity check."""

from __future__ import annotations

import dataclasses
from collections.abc import Sequence
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from tests.data.mock_api import MockApi, make_context
from tests.live.conftest import CAL, daily_frame, minute_frame
from walkforward.config import BuyAfterSells, RunConfig, SleeveConfig
from walkforward.data.bars import Feed, Timeframe
from walkforward.engine.backtest import Backtest, BacktestResult
from walkforward.engine.dataview import MARKET_VOLUME
from walkforward.engine.orders import Rejection, Side
from walkforward.live import shadow
from walkforward.live.brokers.base import LiveOrderKind, LiveTif, OrderState
from walkforward.live.oms import FillRecord, StoredOrder
from walkforward.live.shadow import (
    EarlyLots,
    OrderChanges,
    ShadowSummary,
    Tracking,
    add_market_volume,
    check_parity,
    compare,
    daily_equity,
    historical_features,
    order_changes,
    replay,
    save_result,
    split_early,
    summarize,
)
from walkforward.research.runner import run_backtest
from walkforward.strategies.base import StrategyEnv
from walkforward.strategies.buy_hold import BuyAndHold, BuyAndHoldParams

LATE = datetime(2016, 7, 1, 12, tzinfo=UTC)


def buy_hold_run(**kw: object) -> RunConfig:
    return RunConfig.model_validate(
        {
            "name": "bh",
            "strategy": "buy_hold",
            "params": {"weight": 0.5},
            "symbols": "SPY",
            "start": date(2016, 3, 1),
            **kw,
        }
    )


@pytest.fixture
def ctx(tmp_path: Path):  # type: ignore[no-untyped-def]
    context = make_context(tmp_path, MockApi(), now=lambda: LATE)
    context.cache.get_bars(["SPY", "QQQ"], date(2016, 1, 4), date(2016, 6, 30), Timeframe.DAY1, feed=Feed.SIP)
    context.actions.ensure(["SPY", "QQQ"], date(2016, 1, 4), date(2016, 6, 30))
    yield context
    context.close()


def test_replay_refuses_a_research_only_hold(ctx) -> None:  # type: ignore[no-untyped-def]
    run = buy_hold_run(portfolio={"max_holding_days": 7})
    with pytest.raises(ValueError, match="research only"):
        replay(ctx, ctx.config, run, Feed.SIP, date(2016, 6, 1), date(2016, 6, 30))
    with pytest.raises(ValueError, match="trading can't take a long_hold"):
        replay(
            ctx, ctx.config, buy_hold_run(long_hold={"max_holding_days": 60}), Feed.SIP,
            date(2016, 6, 1), date(2016, 6, 30),
        )  # fmt: skip


def test_replay_can_add_purchases_up_like_paper(ctx, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    used = []

    def recorded(resolved, inputs):  # type: ignore[no-untyped-def]
        used.append(resolved.portfolio)
        return run_backtest(resolved, inputs)

    monkeypatch.setattr(shadow, "run_backtest", recorded)
    span = (Feed.SIP, date(2016, 6, 1), date(2016, 6, 30))
    replay(ctx, ctx.config, buy_hold_run(), *span)
    replay(ctx, ctx.config, buy_hold_run(), *span, gross_counts_pending=True)
    net = buy_hold_run(portfolio={"net_pending_sells": True})  # its own rule stays
    replay(ctx, ctx.config, net, *span, gross_counts_pending=True)
    assert [(p.gross_counts_pending, p.net_pending_sells) for p in used] == [
        (False, False), (True, False), (False, True)
    ]  # fmt: skip


def test_replay_of_a_sleeve_that_buys_after_its_sells_counts_them_first(ctx, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    used = []

    def recorded(resolved, inputs):  # type: ignore[no-untyped-def]
        used.append(resolved.portfolio)
        return run_backtest(resolved, inputs)

    monkeypatch.setattr(shadow, "run_backtest", recorded)
    span = (Feed.SIP, date(2016, 6, 1), date(2016, 6, 30))
    off = SleeveConfig.model_validate(
        {"name": "x", "strategy_config": "x.yaml", "feed": "sip", "start": "2016-06-01",
         "order_type": "marketable_limit"}
    )  # fmt: skip
    on = off.model_copy(update={"buy_after_sells": BuyAfterSells()})
    paper_rule = buy_hold_run(portfolio={"gross_counts_pending": True})
    replay(ctx, ctx.config, buy_hold_run(), *span, sleeve=off, gross_counts_pending=True)
    replay(ctx, ctx.config, buy_hold_run(), *span, sleeve=on, gross_counts_pending=True)
    replay(ctx, ctx.config, paper_rule, *span, sleeve=on)
    assert [(p.gross_counts_pending, p.net_pending_sells) for p in used] == [
        (True, False), (False, True), (False, True)
    ]  # fmt: skip


def test_a_challengers_replay_buys_like_the_champions_sleeve(ctx, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    used = []

    def recorded(resolved, inputs):  # type: ignore[no-untyped-def]
        used.append((resolved.portfolio.gross_counts_pending, resolved.portfolio.net_pending_sells))
        return used

    monkeypatch.setattr(shadow, "run_backtest", recorded)
    monkeypatch.setattr(shadow, "load_inputs", lambda ctx, resolved: None)
    monkeypatch.setattr(shadow, "one_venue", lambda run, feed: False)
    base = {"name": "x", "strategy_config": "x.yaml", "feed": "sip", "start": "2016-06-01"}
    base["order_type"] = "marketable_limit"
    rules: list[dict[str, object]] = [{}, {"buy_after_sells": {}}, {"risk": {"net_pending_sells": True}}]
    refuses, waits, nets = (SleeveConfig.model_validate({**base, **rule}) for rule in rules)
    span = (Feed.SIP, date(2016, 6, 1), date(2016, 6, 30))
    plain = buy_hold_run()
    own = buy_hold_run(portfolio={"net_pending_sells": True})  # the paper account doesn't know this option
    minutes = plain.model_copy(update={"timeframe": Timeframe.MIN1})  # nothing waits in an intraday sleeve
    replay(ctx, ctx.config, own, *span)
    for run, champion in ((plain, refuses), (own, refuses), (plain, waits), (plain, nets), (minutes, waits)):
        replay(ctx, ctx.config, run, *span, buys_like=champion)
    assert used == [(False, True), (True, False), (True, False), (False, True), (False, True), (True, False)]


def test_replay_and_summary(ctx, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    result = replay(
        ctx, ctx.config, buy_hold_run(), Feed.SIP, date(2016, 6, 1), date(2016, 6, 30), starting_cash=50_000
    )
    eq = daily_equity(result)
    assert eq.index[0] == date(2016, 6, 1)
    assert eq.index[-1] == date(2016, 6, 30)
    assert result.portfolio.starting_cash == 50_000
    assert len(result.fills) == 1  # one buy, held
    s = summarize("bh", result)
    assert s.sessions == len(eq)
    assert s.day_pnl == pytest.approx(0.0)  # flat prices
    assert "bh (shadow)" in s.line()
    save_result(tmp_path / "out", result)
    assert (tmp_path / "out" / "equity.csv").read_text().startswith("session,equity")
    assert ShadowSummary("x", 1, 1.0, None, 0.0, 0).line().startswith("x (shadow): equity 1, total")


def test_historical_features_and_parity(ctx) -> None:  # type: ignore[no-untyped-def]
    damaged = ctx.root / "universe" / "us_broad" / "endings.parquet"
    damaged.parent.mkdir(parents=True, exist_ok=True)
    damaged.write_bytes(b"not a table")  # the parity check doesn't need how tickers ended
    run = RunConfig.model_validate(
        {"name": "rsi", "strategy": "rsi2", "params": {"trend_sma": 5, "exit_sma": 0}, "symbols": "SPY,QQQ",
         "start": date(2016, 5, 2)}
    )  # fmt: skip
    hist = historical_features(ctx, ctx.config, run, Feed.SIP, date(2016, 5, 2), date(2016, 6, 30))
    assert {"close", "rsi"} <= set(hist.columns)
    last = hist.index.get_level_values("timestamp").max()
    live = hist.xs(last, level="timestamp", drop_level=False).reset_index()
    fields = ["timestamp", "symbol", "close", "rsi"]
    assert check_parity(live[fields], hist, 1e-9).ok
    bad = live[fields].copy()
    bad["close"] = bad["close"] + [0.01] + [0.0] * (len(bad) - 1)
    result = check_parity(bad, hist, 1e-9)
    assert not result.ok
    assert "close: live" in result.line()
    assert result.compared == 4


def test_parity_missing_rows_and_empty() -> None:
    days = CAL.sessions(date(2027, 1, 4), date(2027, 1, 6))
    hist = daily_frame({"A": [1.0, 2.0, 3.0], "B": [1.0, 1.0, 1.0]}, days)
    t = hist.index.get_level_values("timestamp")[-1]
    live = pd.DataFrame({"timestamp": [t, t], "symbol": ["A", "Z"], "close": [3.0, 1.0]})
    p = check_parity(live, hist, 0.0)
    assert any("live missed B" in m for m in p.mismatches)
    assert any("Z: not in history" in m for m in p.mismatches)
    gone = pd.DataFrame({"timestamp": [t + pd.Timedelta(days=30)], "symbol": ["A"], "close": [1.0]})
    assert "no historical bars" in check_parity(gone, hist, 0.0).line()
    assert check_parity(pd.DataFrame(), hist, 0.0).line().startswith("parity: 0 live values")
    nan = pd.DataFrame({"timestamp": [t], "symbol": ["A"], "close": [np.nan]})
    hist_nan = hist.copy()
    hist_nan["close"] = np.nan
    assert check_parity(nan, hist_nan, 0.0).mismatches == ["2027-01-06 05:00:00+00:00: live missed B"]
    many = pd.DataFrame({"timestamp": [t] * 7, "symbol": [f"S{i}" for i in range(7)], "close": [0.0] * 7})
    assert "more)" in check_parity(many, hist, 0.0).line()


def test_compare_paper_with_simulation() -> None:
    days = CAL.sessions(date(2027, 1, 4), date(2027, 1, 8))
    bars = daily_frame({"A": [10.0] * 5}, days)
    sim = Backtest(
        BuyAndHold(BuyAndHoldParams(symbol="A", weight=0.1), StrategyEnv(symbols=("A",))), bars, calendar=CAL
    ).run()
    sim_fill = sim.fills.iloc[0]
    fill_day = pd.Timestamp(sim.fills.index[0]).tz_convert("America/New_York").date()
    at = datetime(fill_day.year, fill_day.month, fill_day.day, 15, tzinfo=UTC)
    paper = [
        FillRecord(
            "c1", "A", Side.BUY, float(sim_fill["quantity"]), float(sim_fill["price"]) * 1.001, 10.0, at
        ),
        FillRecord("c2", "Z", Side.BUY, 1, 5.0, 5.0, at),
    ]
    eq = daily_equity(sim)
    paper_eq: dict[date, float] = {d: float(v) - 3.0 for d, v in zip(eq.index, eq.to_numpy(), strict=True)}
    paper_eq[date(2030, 1, 1)] = 1.0  # not simulated: ignored
    t = compare(sim, paper, paper_eq)
    assert len(t.sessions) == len(eq)
    assert t.sessions["gap"].tolist() == pytest.approx([-3.0] * len(eq))
    assert t.mean_fill_diff_bps == pytest.approx(10.0)
    assert t.unmatched_paper == 1
    extra = len(sim.fills) - 1  # later 1-share rebalances of the simulation have no paper twin
    assert t.unmatched_sim == extra
    line = t.line()
    assert "gap -3" in line
    assert "+10.0 bps" in line
    assert f"1 paper / {extra} simulated" in line


def test_compare_values_the_paper_account_at_the_close_where_known() -> None:
    days = CAL.sessions(date(2027, 1, 4), date(2027, 1, 6))
    sim = Backtest(
        BuyAndHold(BuyAndHoldParams(symbol="A", weight=0.1), StrategyEnv(symbols=("A",))),
        daily_frame({"A": [10.0] * 3}, days),
        calendar=CAL,
    ).run()
    curve = daily_equity(sim)
    sim_eq = [float(v) for v in curve]
    broker = {d: v + 5.0 for d, v in zip(days, sim_eq, strict=True)}  # after-hours prices
    t = compare(sim, [], broker, at_close={days[-1]: sim_eq[-1] + 1.0})
    assert t.sessions["gap"].tolist() == pytest.approx([5.0, 5.0, 1.0])
    assert t.sessions["at_close"].tolist() == [False, False, True]  # old rows stay as they were
    assert t.sessions["broker_equity"].tolist() == pytest.approx(list(broker.values()))
    assert f"at the official close (broker at the day's end: {broker[days[-1]]:,.0f})" in t.line()
    assert "at the broker's prices at the day's end" in compare(sim, [], broker).line()


def test_compare_with_no_fills_on_one_side() -> None:
    # 2026-12-17 incident: a side with no fills (model sleeve: no paper fills; reversal: no
    # simulated fills that day) made the outer join fail on index names.
    days = CAL.sessions(date(2027, 1, 4), date(2027, 1, 8))
    bars = daily_frame({"A": [10.0] * 5}, days)
    sim = Backtest(
        BuyAndHold(BuyAndHoldParams(symbol="A", weight=0.1), StrategyEnv(symbols=("A",))), bars, calendar=CAL
    ).run()
    curve = daily_equity(sim)
    eq: dict[date, float] = {d: float(v) for d, v in zip(curve.index, curve.to_numpy(), strict=True)}
    no_paper = compare(sim, [], eq)
    assert no_paper.fills.empty
    assert no_paper.unmatched_paper == 0
    assert no_paper.unmatched_sim == len(sim.fills)
    assert no_paper.mean_fill_diff_bps is None
    flat = dataclasses.replace(sim, fills=sim.fills.iloc[0:0])
    at = datetime(2027, 1, 5, 15, tzinfo=UTC)
    no_sim = compare(flat, [FillRecord("c1", "A", Side.BUY, 1, 10.0, 10.0, at)], eq)
    assert no_sim.unmatched_paper == 1
    assert no_sim.unmatched_sim == 0
    assert compare(flat, [], eq).fills.empty


def test_tracking_empty() -> None:
    empty = Tracking(pd.DataFrame(), pd.DataFrame())
    assert empty.line() == "tracking: nothing to compare yet"
    assert empty.mean_fill_diff_bps is None
    zero = Tracking(
        pd.DataFrame({"a": [1]}), pd.DataFrame({"paper_qty": [0.0], "paper_price": [9.0], "diff_bps": [1.0]})
    )
    assert zero.mean_fill_diff_bps is None


# ---------------------------------------------------------------- one venue's bars: the market's volume
DAYS = CAL.sessions(date(2016, 5, 2), date(2016, 6, 10))  # 29 sessions
START, END = DAYS[22], DAYS[24]


def cache_venue(ctx, first: date = DAYS[0], volume: float = 2e6) -> None:  # type: ignore[no-untyped-def]
    """IEX bars of SPY: daily volume 2 million against the market's 100 million (scale 50), and minute bars of
    1,000 shares on the replayed sessions."""
    days = [d for d in DAYS if d >= first]
    daily = daily_frame({"SPY": [200.0] * len(days)}, days)
    daily["volume"] = volume
    minutes = pd.concat([minute_frame("SPY", d, [200.0] * 30) for d in (START, DAYS[23], END)])
    minutes["volume"] = 1000.0
    ctx.cache._write(Feed.IEX, Timeframe.DAY1, daily)
    ctx.cache.manifest.add_coverage("iex/1Day", ["SPY"], first, END)
    ctx.cache._write(Feed.IEX, Timeframe.MIN1, minutes)
    ctx.cache.manifest.add_coverage("iex/1Min", ["SPY"], START, END)


def minute_run() -> RunConfig:
    return buy_hold_run(timeframe="1Min", feed="iex", params={"weight": 0.1})


def test_replay_on_one_venue_pays_for_the_markets_volume(ctx) -> None:  # type: ignore[no-untyped-def]
    """50 shares of $200 are 5% of an IEX bar of 1,000 shares (4 + 4 x 5 = 24 bps), but 0.1% of the market's
    50,000: 4 bps, the half-spread alone."""
    cache_venue(ctx)
    result = replay(ctx, ctx.config, minute_run(), Feed.IEX, START, END, starting_cash=100_000)
    first = result.fills.iloc[0]
    assert first["quantity"] == 50
    assert first["price"] == pytest.approx(200 * 1.0004)
    assert "market volume" not in summarize("bh", result).line()


def test_replay_says_when_the_markets_volume_is_unknown(ctx) -> None:  # type: ignore[no-untyped-def]
    cache_venue(ctx, first=DAYS[10])  # 12 earlier sessions, 20 needed
    result = replay(ctx, ctx.config, minute_run(), Feed.IEX, START, END, starting_cash=100_000)
    assert result.fills.iloc[0]["price"] == pytest.approx(200 * 1.0024)  # the venue's own volume
    note = "market volume unknown for 3 of 3 symbol-sessions"
    assert note in summarize("bh", result).line()
    assert note in compare(result, [], {START: 100_000.0}).line()


def test_market_volume_uses_earlier_sessions_only(ctx) -> None:  # type: ignore[no-untyped-def]
    """Truncation: another volume on a session changes the scale from the next one on, never its own."""
    cache_venue(ctx)

    def volumes() -> pd.Series:
        bars = ctx.cache.get_bars(["SPY"], START, END, Timeframe.MIN1, feed=Feed.IEX, offline=True).copy()
        assert add_market_volume(ctx, bars, Feed.IEX, START, END) == (0, 3)
        days = pd.DatetimeIndex(bars.index.get_level_values("timestamp")).tz_convert("America/New_York").date
        return pd.Series(bars[MARKET_VOLUME].groupby(days).first())

    before = volumes()
    assert before.tolist() == pytest.approx([50_000.0] * 3)
    changed = daily_frame({"SPY": [200.0]}, [DAYS[23]])
    changed["volume"] = 1e6  # the venue had half its usual share: the scale of that day is 100
    ctx.cache._write(Feed.IEX, Timeframe.DAY1, changed)
    after = volumes()
    assert after.tolist()[:2] == before.tolist()[:2]
    assert after.tolist()[2] == pytest.approx(1000 * (19 * 50 + 100) / 20)


def test_market_volume_leaves_the_warm_up_out(ctx) -> None:  # type: ignore[no-untyped-def]
    cache_venue(ctx)
    bars = ctx.cache.get_bars(["SPY"], START, END, Timeframe.MIN1, feed=Feed.IEX, offline=True).copy()
    assert add_market_volume(ctx, bars, Feed.IEX, END, END) == (0, 1)
    assert int(bars[MARKET_VOLUME].notna().sum()) == 30


def test_market_volume_does_not_wait_for_todays_daily_bars(ctx, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """The evening job has no daily bars of the last session yet, and its scale doesn't need them. With the
    session before missing too, only the last one is unknown; the earlier ones keep theirs. A gap blanks the
    20 sessions after it and no more: DAYS[2] is in the window of DAYS[22] alone, DAYS[1] in none."""
    cache_venue(ctx)
    bars = ctx.cache.get_bars(["SPY"], START, END, Timeframe.MIN1, feed=Feed.IEX, offline=True).copy()
    real, uncached = ctx.cache.missing, [END]

    def missing(symbols, start, end, timeframe, feed):  # type: ignore[no-untyped-def]
        if feed is Feed.SIP and (days := [d for d in uncached if start <= d <= end]):
            return {"SPY": days}
        return real(symbols, start, end, timeframe, feed)

    monkeypatch.setattr(ctx.cache, "missing", missing)
    assert add_market_volume(ctx, bars, Feed.IEX, START, END) == (0, 3)
    uncached.insert(0, DAYS[23])
    assert add_market_volume(ctx, bars, Feed.IEX, START, END) == (1, 3)
    assert bars[MARKET_VOLUME].notna().sum() == 60
    uncached[:] = [DAYS[5]]
    assert add_market_volume(ctx, bars, Feed.IEX, START, END) == (3, 3)
    uncached[:] = [DAYS[2]]
    assert add_market_volume(ctx, bars, Feed.IEX, START, END) == (1, 3)
    assert bars[MARKET_VOLUME].iloc[:30].isna().all()
    assert bars[MARKET_VOLUME].iloc[30:].to_numpy() == pytest.approx(50_000)
    uncached[:] = [DAYS[1]]
    assert add_market_volume(ctx, bars, Feed.IEX, START, END) == (0, 3)
    uncached[:] = [START]  # its own volume isn't needed, the next two sessions need it
    assert add_market_volume(ctx, bars, Feed.IEX, START, END) == (2, 3)
    assert bars[MARKET_VOLUME].iloc[:30].to_numpy() == pytest.approx(50_000)


# ---------------------------------------------------------------- lots decided before the start
def stored(cid: str, symbol: str, session: date, side: Side = Side.BUY) -> StoredOrder:
    at = datetime(session.year, session.month, session.day, 21, tzinfo=UTC)
    return StoredOrder(
        cid, "s", "v", session, at, symbol, side, 10, LiveOrderKind.LIMIT, LiveTif.DAY, 11.0, None, 10.0,
        "strategy", OrderState.FILLED, "b", 10, 10.0, "",
    )  # fmt: skip


def paper_fill(
    cid: str, symbol: str, day: date, qty: float, price: float, side: Side = Side.BUY
) -> FillRecord:
    at = datetime(day.year, day.month, day.day, 15, tzinfo=UTC)
    return FillRecord(cid, symbol, side, qty, price, 10.0, at)


def test_lots_from_before_the_start_are_left_out() -> None:
    """Decided on 01-04, filled on the start, 01-05: 10 A at 10. Sold on 01-07 with 5 bought later: 10 of the 15
    are the early lot (realized 10 x (12 - 10) = 20), 5 stay. B, bought and sold before the start, is in the
    starting equity already."""
    d4, d5, d6, d7 = CAL.sessions(date(2027, 1, 4), date(2027, 1, 7))
    orders = [
        stored("b1", "B", d4), stored("b2", "B", d4, Side.SELL), stored("a1", "A", d4), stored("a2", "A", d5),
        stored("a3", "A", d6, Side.SELL),
    ]  # fmt: skip
    fills = [
        paper_fill("b1", "B", d4, 10, 10.0),
        paper_fill("b2", "B", d4, 10, 15.0, Side.SELL),
        paper_fill("a1", "A", d5, 10, 10.0),
        paper_fill("a2", "A", d6, 5, 11.0),
        paper_fill("a3", "A", d7, 15, 12.0, Side.SELL),
    ]
    kept, early = split_early(fills, orders, d5)
    assert [(f.client_order_id, f.quantity) for f in kept] == [("a2", 5), ("a3", 5)]
    assert early == EarlyLots(4, 20.0)  # b1, b2, a1 and the early part of a3
    assert split_early(fills, orders, d4) == (fills, EarlyLots())
    t = Tracking(pd.DataFrame([{"paper_equity": 10.0, "sim_equity": 9.0, "gap": 1.0}]), pd.DataFrame(),
                 early_fills=early.fills, early_pnl=early.realized)  # fmt: skip
    assert "left out: 4 fills of lots decided before the start (realized +20, part of the gap)" in t.line()


def test_order_changes_between_paper_and_final_bars() -> None:
    days = CAL.sessions(date(2027, 1, 4), date(2027, 1, 8))
    bars = daily_frame({"A": [10.0] * 5}, days)
    strategy = BuyAndHold(BuyAndHoldParams(symbol="A", weight=0.1), StrategyEnv(symbols=("A",)))
    sim = Backtest(strategy, bars, calendar=CAL).run()
    day = days[0]  # the simulation decides its purchase of A
    bar = pd.Timestamp(day, tz="America/New_York")

    def changes(
        sim: BacktestResult,
        orders: list[StoredOrder],
        fills: list[FillRecord],
        session: date,
        decided: Sequence[pd.Timestamp] = (bar,),
    ) -> list[str]:
        result = order_changes(sim, orders, fills, session, decided, intraday=False)
        assert result.skipped == 0
        return result.changed

    assert changes(sim, [stored("1", "A", day)], [], day) == []
    assert changes(sim, [], [], day) == ["buy A: only on final bars"]
    both = [stored("1", "A", day), stored("2", "Z", day), stored("3", "Y", day, Side.SELL)]
    assert changes(sim, both, [], day) == ["buy Z: only live"]
    # refused by the simulation's limits: decided by both
    refused = [Rejection(pd.Timestamp(day, tz="America/New_York"), "Z", "order exceeds limits", 1, 0)]
    assert changes(dataclasses.replace(sim, rejections=refused), both, [], day) == []
    # held before by one side only: the order depends on the position, no signal changed
    held = [paper_fill("0", "Z", date(2026, 12, 31), 5, 10.0)]
    assert changes(sim, both, held, day) == []
    # no decision on that bar (halted, or missed): counted, no difference
    assert order_changes(sim, [], [], day, [], intraday=False) == OrderChanges([], 1)
    # a day late, paper buys what the replay got that morning: the replay holds it already
    late = [stored("1", "A", days[1])]
    assert changes(sim, late, [], days[1], [pd.Timestamp(days[1], tz="America/New_York")]) == []


# ---------------------------------------------------------------- which parity differences alert
def session_frame(preds: list[float], flags: list[float], closes: list[float]) -> pd.DataFrame:
    f = minute_frame("A", date(2027, 1, 5), closes)
    return f.assign(pred=preds, flag=flags)


@pytest.mark.parametrize(
    ("column", "factor", "add", "alerts"),
    [
        ("close", 1.0004, 0.0, False),  # 4 bps, limit 5
        ("close", 1.0006, 0.0, True),
        ("volume", 0.5, 0.0, False),  # counted only
        ("volume", float("nan"), 0.0, True),  # no value at all
        ("pred", 1.0, 0.0002, False),  # 0.2 of the signal's standard deviation, 0.001; limit 0.25
        ("pred", 1.0, 0.0003, True),
        ("flag", 1.0, 1.0, True),
        ("pred", float("nan"), 0.0, True),  # no value on one side
    ],
)
def test_parity_alerts_only_on_what_matters(column: str, factor: float, add: float, alerts: bool) -> None:
    hist = session_frame([0.001, -0.001, 0.001, -0.001], [0.0] * 4, [100.0] * 4)
    live = hist.reset_index()
    values = live[column].astype(float).to_numpy(copy=True)
    values[1] = values[1] * factor + add
    live[column] = values
    result = check_parity(live, hist, 1e-9, alert_bps=5.0, alert_sd=0.25)
    assert len(result.mismatches) == 1  # never hidden
    assert bool(result.alerts) is alerts
    line = result.line()
    assert "1 of 36 values differ" in line
    assert ("none enough to matter" in line) is not alerts
    assert ("1 that matter: " in line) is alerts


def test_a_signal_with_one_bar_has_only_the_relative_limit() -> None:
    hist = session_frame([0.001], [0.0], [100.0])
    live = hist.reset_index()
    live["pred"] = 0.001 * 1.0004
    assert not check_parity(live, hist, 1e-9, alert_bps=5.0, alert_sd=0.25).alerts
    live["pred"] = 0.001 * 1.0006
    assert check_parity(live, hist, 1e-9, alert_bps=5.0, alert_sd=0.25).alerts
