"""Live runner with a simulated broker: daily and intraday sleeves, guards, recovery (SPEC §13)."""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Iterable
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pandas as pd
import pytest

from tests.live.conftest import CAL, Clock, FakeData, alerter_for, daily_frame, minute_frame, system_for, utc
from walkforward.config import LiveOrderType, RunConfig, SystemConfig
from walkforward.engine.dataview import DataView
from walkforward.engine.orders import Order, OrderType, Side
from walkforward.live.brokers.base import (
    BrokerOrder,
    BrokerUnavailableError,
    DuplicateOrderError,
    LiveOrderKind,
    LiveTif,
    OrderRequest,
    OrderState,
)
from walkforward.live.brokers.sim import Failure, SimLiveBroker
from walkforward.live.driver import Step
from walkforward.live.oms import OrderIntent, StoredOrder
from walkforward.live.runner import HALT_KEY, LAST_TICK_KEY, DayReport, SleeveRunner, open_fills
from walkforward.monitoring.alerts import Alert, Alerter
from walkforward.strategies.base import Context, Decision, Strategy, StrategyEnv
from walkforward.strategies.model_strategy import trade_predictions

SESSIONS = CAL.sessions(date(2027, 1, 4), date(2027, 1, 15))
CLOSES: dict[str, list[float]] = {  # 1-day returns differ so the two worst are clear on each session
    "AAA": [50, 49, 47, 48, 50, 51, 52, 50, 49, 48],
    "BBB": [80, 81, 83, 82, 80, 79, 80, 81, 83, 84],
    "CCC": [20, 20.5, 20.2, 19.5, 19.9, 20.1, 20.3, 20.0, 19.8, 20.2],
    "DDD": [100, 101, 102, 100, 99, 101, 103, 104, 102, 101],
}


def sleeve_cfg(system: SystemConfig, name: str):  # type: ignore[no-untyped-def]
    return next(s for s in system.paper.sleeves if s.name == name)


@pytest.fixture
def daily(tmp_path: Path, xs_run: RunConfig):  # type: ignore[no-untyped-def]
    system = system_for(tmp_path)
    clock = Clock(utc(SESSIONS[2], 16, 20))
    universe = pd.DataFrame(
        {"effective_date": [SESSIONS[0]] * 4, "symbol": sorted(CLOSES), "rank": [1, 2, 3, 4]}
    )
    env = StrategyEnv(symbols=tuple(sorted(CLOSES)), calendar=CAL, universe=universe, exclusion_days=2)
    data = FakeData(daily_frame(CLOSES, SESSIONS), env, clock)
    broker = SimLiveBroker(cash=100_000, now=clock.now)

    def make() -> SleeveRunner:
        return SleeveRunner(
            sleeve_cfg(system, "xs_reversal_long"), xs_run, system, broker, data, alerter_for(tmp_path, clock),
            CAL, now=clock,
        )  # fmt: skip

    return make, clock, broker, system


def at(clock: Clock, broker: SimLiveBroker, when) -> None:  # type: ignore[no-untyped-def]
    clock.now = when
    broker.now = when


def alerts(runner: SleeveRunner) -> str:
    path = runner.paper.logs_dir / "alerts.log"
    return path.read_text(encoding="utf-8") if path.exists() else ""


def closes_on(i: int) -> dict[str, float]:
    return {s: float(v[i]) for s, v in CLOSES.items()}


def test_daily_cycle_decide_submit_fill_reconcile(daily) -> None:  # type: ignore[no-untyped-def]
    make, clock, broker, _ = daily
    runner = make()
    assert runner.startup()
    # Session 2: 1-day returns AAA -4.1%, CCC -1.5% are the worst two -> buy 10% each (capped from 50%).
    assert runner.decide(SESSIONS[2]) == 2
    new = runner.oms.orders(open_only=True)
    assert {o.symbol for o in new} == {"AAA", "CCC"}
    aaa = next(o for o in new if o.symbol == "AAA")
    assert aaa.state is OrderState.NEW
    assert aaa.tif is LiveTif.DAY  # day limits, not the opening auction (system.yaml, 2026-12-17)
    assert aaa.kind is LiveOrderKind.LIMIT
    assert aaa.quantity == 212  # floor(10,000 / 47)
    assert aaa.limit_price == pytest.approx(48.41)  # 47 * 1.03 rounded up to the cent
    assert aaa.decision_price == 47
    # Deciding again is idempotent (same decision -> same orders).
    assert runner.decide(SESSIONS[2]) == 0
    # Next morning: reconcile, risk-check and send; the open fills them.
    at(clock, broker, utc(SESSIONS[3], 9, 20))
    assert runner.submit_pending() == 2
    broker.process(closes_on(2))
    at(clock, broker, utc(SESSIONS[3], 9, 45))
    runner.check_fills()
    assert runner.oms.expected_positions() == {"AAA": 212, "CCC": 495}
    assert not runner.halted()
    at(clock, broker, utc(SESSIONS[3], 16, 30))
    broker.prices.update(closes_on(3))
    report = runner.end_of_day(SESSIONS[3])
    assert report.fills == 2
    assert report.open_positions == 2
    assert report.slippage_bps == pytest.approx(0.0)
    assert "2 fills" in report.line()
    assert (runner.dir / "signals" / f"{SESSIONS[2]}.parquet").exists()
    assert (runner.dir / "equity.jsonl").exists()
    runner.close()


@pytest.mark.parametrize("failures", [1, 3, 4])
def test_decision_is_repeated_when_the_data_cannot_be_read(daily, monkeypatch, failures: int) -> None:  # type: ignore[no-untyped-def]
    # 2026-12-22: the bar cache's database couldn't be opened at 16:20, and the day's decision was lost
    make, _, _, system = daily
    runner = make()
    assert runner.startup()
    waits: list[float] = []
    runner.sleep = waits.append
    read, calls = runner.data.window, []

    def flaky(*args):  # type: ignore[no-untyped-def]
        calls.append(args)
        if len(calls) <= failures:
            raise sqlite3.OperationalError("unable to open database file")
        return read(*args)

    monkeypatch.setattr(runner.data, "window", flaky)
    assert system.paper.decision_attempts == 4
    if failures == 4:  # still unreadable: reported by the scheduler, nothing stored
        with pytest.raises(sqlite3.OperationalError):
            runner.decide(SESSIONS[2])
        assert runner.oms.orders() == []
        assert runner.oms.get_value(LAST_TICK_KEY) is None
    else:
        assert runner.decide(SESSIONS[2]) == 2
    assert len(calls) == min(failures + 1, 4)
    assert waits == [system.paper.decision_retry_seconds] * min(failures, 3)
    runner.close()


def test_window_that_misses_the_session_is_read_again(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Late bars: the read works but ends the day before. It counts as failed, so it is repeated."""
    make, _, _, system = daily
    runner = make()
    assert runner.startup()
    waits: list[float] = []
    runner.sleep = waits.append
    full, late = runner.data.bars, {"tries": 2}
    days = pd.DatetimeIndex(full.index.get_level_values("timestamp")).tz_convert("America/New_York").date
    read = runner.data.window

    def window(*args):  # type: ignore[no-untyped-def]
        late["tries"] -= 1
        runner.data.bars = full if late["tries"] < 0 else full[days < SESSIONS[2]]
        return read(*args)

    monkeypatch.setattr(runner.data, "window", window)
    assert runner.decide(SESSIONS[2]) == 2
    assert waits == [system.paper.decision_retry_seconds] * 2
    assert "no bars" not in alerts(runner)
    runner.close()


def test_partly_missing_bars_are_reported_and_decided_on(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    make, *_ = daily
    runner = make()
    assert runner.startup()
    full = runner.data.bars
    days = pd.DatetimeIndex(full.index.get_level_values("timestamp")).tz_convert("America/New_York").date
    symbol = full.index.get_level_values("symbol")
    runner.data.bars = full[(days < SESSIONS[2]) | (symbol != "BBB")]  # 1 of 4
    assert runner.decide(SESSIONS[2]) == 2
    assert f"no bar for {SESSIONS[2]}" in alerts(runner)
    assert "1 of 4 symbols: BBB" in alerts(runner)
    # Past members don't count, however many there are.
    env = runner.data.env
    assert env.universe is not None
    runner.data.env = replace(env, symbols=(*env.symbols, *(f"OLD{i}" for i in range(90))))
    # Below the share it stays quiet, unless the sleeve holds the symbol.
    monkeypatch.setattr("walkforward.live.runner.MISSING_BARS_SHARE", 0.5)
    runner.data.bars = full[(days < SESSIONS[3]) | (symbol != "BBB")]
    runner.decide(SESSIONS[3])
    assert f"no bar for {SESSIONS[3]}" not in alerts(runner)
    monkeypatch.setattr(runner.oms, "expected_positions", lambda: {"BBB": 5.0, "GONE": 1.0})
    runner.data.bars = full[(days < SESSIONS[4]) | (symbol != "BBB")]
    runner.decide(SESSIONS[4])
    assert "1 of 4 symbols: BBB; held: BBB, GONE" in alerts(runner)
    runner.close()


@pytest.mark.parametrize("stop", ["first order", "second order", "state", "last tick"])
def test_decision_interrupted_while_storing_is_completed(daily, monkeypatch, stop: str) -> None:  # type: ignore[no-untyped-def]
    """The strategy's state must not say "rebalanced today" while orders are missing."""
    make, *_ = daily
    runner = make()
    assert runner.startup()
    create, value = runner.oms.create, runner.oms.set_value
    calls: list[str] = []

    def flaky_create(intent: OrderIntent):  # type: ignore[no-untyped-def]
        calls.append(intent.symbol)
        if len(calls) == {"first order": 1, "second order": 2}.get(stop):
            raise sqlite3.OperationalError("database is locked")
        return create(intent)

    def flaky_value(key: str, new: str) -> None:
        if stop == "last tick" and key == LAST_TICK_KEY:
            raise sqlite3.OperationalError("database is locked")
        value(key, new)

    def no_state(*_: object) -> None:
        raise OSError("disk full")

    with monkeypatch.context() as m:
        m.setattr(runner.oms, "create", flaky_create)
        m.setattr(runner.oms, "set_value", flaky_value)
        if stop == "state":
            m.setattr("walkforward.live.driver.StrategyDriver.save_state", no_state)
        with pytest.raises((sqlite3.OperationalError, OSError)):
            runner.decide(SESSIONS[2])
    assert runner.oms.get_value(LAST_TICK_KEY) is None
    runner.close()
    again = make()  # the process restarts
    assert again.startup()
    again.decide(SESSIONS[2])
    stored = again.oms.orders()
    assert sorted((o.symbol, o.quantity, o.state) for o in stored) == [
        ("AAA", 212, OrderState.NEW),
        ("CCC", 495, OrderState.NEW),
    ]
    assert pd.Timestamp(again.oms.get_value(LAST_TICK_KEY)).date() == SESSIONS[2]
    again.close()


@pytest.mark.parametrize("cash", [100_000, 90_000])
def test_repeat_on_more_complete_bars_leaves_one_basket(daily, monkeypatch, cash: float) -> None:  # type: ignore[no-untyped-def]
    """First try without AAA's bar: CCC and DDD stored, then a failure. Second try with it: AAA and CCC."""
    make, _, broker, _ = daily
    runner = make()
    assert runner.startup()
    full = runner.data.bars
    days = pd.DatetimeIndex(full.index.get_level_values("timestamp")).tz_convert("America/New_York").date
    runner.data.bars = full[(days < SESSIONS[2]) | (full.index.get_level_values("symbol") != "AAA")]

    def no_state(*_: object) -> None:
        raise OSError("disk full")

    with monkeypatch.context() as m:
        m.setattr("walkforward.live.driver.StrategyDriver.save_state", no_state)
        with pytest.raises(OSError, match="disk full"):
            runner.decide(SESSIONS[2])
    assert {o.symbol for o in runner.oms.orders(open_only=True)} == {"CCC", "DDD"}
    runner.data.bars = full
    broker.cash = cash
    runner.decide(SESSIONS[2])
    states = {o.symbol: (o.quantity, o.state) for o in runner.oms.orders()}
    assert states["CCC"] == (495, OrderState.NEW)  # its id is taken: it keeps the first size
    assert states["DDD"][1] is OrderState.CANCELLED
    assert states["AAA"] == (cash // 10 // 47, OrderState.NEW)
    assert ("CCC 495 instead of 445" in alerts(runner)) is (cash == 90_000)
    runner.close()


class Scripted(Strategy):
    """A given decision per session; `asks` makes it skip what it has an order for, as rsi2 does."""

    name = "scripted"
    horizon = "swing"

    def __init__(self, decisions: dict[date, Decision], asks: bool = False) -> None:
        self.p: dict[str, Any] = {"decisions": decisions, "asks": asks}  # `p` is not saved with the state

    def on_bar(self, ctx: Context, data: DataView) -> Decision:
        decision: Decision = self.p["decisions"].get(ctx.session)
        if self.p["asks"] and isinstance(decision, list):
            return [o for o in decision if not ctx.orders_for(o.symbol)]
        return decision


def holding(daily, monkeypatch, decisions: dict[date, Decision], max_days: int = 5):  # type: ignore[no-untyped-def]
    """A sleeve that holds AAA 212 and CCC 495 since the open of session 3, before that evening's decision."""
    make, clock, broker, _ = daily
    basket: Decision = [Order("AAA", Side.BUY, 212), Order("CCC", Side.BUY, 495)]
    script = Scripted({SESSIONS[2]: basket, **decisions})
    monkeypatch.setattr("walkforward.live.runner.build_strategy", lambda *_: script)
    runner = make()
    runner.pcfg = runner.pcfg.model_copy(update={"max_holding_days": max_days})
    assert runner.startup()
    assert runner.decide(SESSIONS[2]) == 2
    morning(runner, clock, broker, 3)
    assert broker.quantities == {"AAA": 212, "CCC": 495}
    return runner, clock, broker, script


def morning(runner: SleeveRunner, clock: Clock, broker: SimLiveBroker, i: int) -> int:
    """Orders sent and filled at session `i`'s open (its price: the close before)."""
    at(clock, broker, utc(SESSIONS[i], 9, 20))
    broker.prices.update(closes_on(i - 1))
    broker.last_equity = broker.account().equity
    sent = runner.submit_pending()
    broker.process(closes_on(i - 1))
    at(clock, broker, utc(SESSIONS[i], 9, 45))
    runner.check_fills()
    return sent


def evening(runner: SleeveRunner, clock: Clock, broker: SimLiveBroker, i: int) -> int:
    at(clock, broker, utc(SESSIONS[i], 16, 20))
    broker.prices.update(closes_on(i))
    return runner.decide(SESSIONS[i])


def waiting(runner: SleeveRunner) -> list[tuple[str, Side, float, date]]:
    orders = [o for o in runner.oms.orders(open_only=True) if o.state is OrderState.NEW]
    return sorted((o.symbol, o.side, o.quantity, o.session) for o in orders)


def test_made_up_evening_leaves_one_order_per_stock(daily, xs_run: RunConfig) -> None:  # type: ignore[no-untyped-def]
    """The real reversal strategy, rebalancing every 3 sessions, held at most 2: session 4 forces both
    positions out, session 5 picks BBB and CCC. Session 4's evening is missed and made up on session 5:
    forced AAA and CCC, then sell AAA, buy BBB and forced CCC. Two of the five used to be refused (short)."""
    make, clock, broker, _ = daily
    runner = make()
    runner.run = xs_run.model_copy(update={"params": {**xs_run.params, "hold_sessions": 3}})
    runner.pcfg = runner.pcfg.model_copy(update={"max_holding_days": 2})
    assert runner.startup()
    assert runner.decide(SESSIONS[2]) == 2
    morning(runner, clock, broker, 3)
    assert evening(runner, clock, broker, 3) == 0
    evening(runner, clock, broker, 5)
    s5 = SESSIONS[5]
    assert [(s, side, day) for s, side, _, day in waiting(runner)] == [
        ("AAA", Side.SELL, s5),
        ("BBB", Side.BUY, s5),
        ("CCC", Side.SELL, s5),
    ]
    assert len(runner.oms.orders()) == 2 + 5
    assert len(runner.oms.events("replaced")) == 2
    assert morning(runner, clock, broker, 6) == 3
    assert not runner.oms.events("veto")
    assert set(broker.quantities) == {"BBB"}
    runner.close()


def test_older_part_sale_does_not_block_the_due_exit(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """A made-up sale of 40, then the exit of all 212: sent in that order, the exit would sell 40 more than
    is held, be refused, and leave 172 shares past the holding limit."""
    sale: Decision = [Order("AAA", Side.SELL, 40), Order("DDD", Side.BUY, 5)]
    runner, clock, broker, _ = holding(daily, monkeypatch, {SESSIONS[3]: sale}, max_days=2)
    evening(runner, clock, broker, 4)
    assert waiting(runner) == [
        ("AAA", Side.SELL, 212, SESSIONS[4]),
        ("CCC", Side.SELL, 495, SESSIONS[4]),
        ("DDD", Side.BUY, 5, SESSIONS[3]),  # nothing newer about DDD: the state counts on this order
    ]
    assert morning(runner, clock, broker, 5) == 3
    assert broker.quantities == {"DDD": 5}
    assert not runner.oms.events("veto")
    runner.close()


@pytest.mark.parametrize("newer", [Side.BUY, Side.SELL])
def test_newer_order_replaces_an_unsent_purchase(daily, monkeypatch, newer: Side) -> None:  # type: ignore[no-untyped-def]
    """Order lists: a purchase is not doubled, and one of a stock that is to be sold now is not sent."""
    runner, clock, broker, _ = holding(
        daily,
        monkeypatch,
        {SESSIONS[3]: [Order("AAA", Side.BUY, 20)], SESSIONS[4]: [Order("AAA", newer, 5)]},
    )
    evening(runner, clock, broker, 4)
    assert waiting(runner) == [("AAA", newer, 5, SESSIONS[4])]
    assert morning(runner, clock, broker, 5) == 1
    assert broker.quantities["AAA"] == 212 + newer.sign * 5
    runner.close()


def test_unsent_orders_survive_an_evening_without_a_decision(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """The morning is missed; the next evening changes nothing (None), so the exit still goes out."""
    runner, clock, broker, _ = holding(daily, monkeypatch, {SESSIONS[4]: [Order("AAA", Side.SELL, 212)]})
    assert evening(runner, clock, broker, 4) == 1
    assert evening(runner, clock, broker, 5) == 0
    assert waiting(runner) == [("AAA", Side.SELL, 212, SESSIONS[4])]
    morning(runner, clock, broker, 6)
    assert broker.quantities == {"CCC": 495}
    runner.close()


def late(runner: SleeveRunner) -> dict[str, tuple[float | None, float]]:
    """Limit and reference price of the unsent orders."""
    orders = [o for o in runner.oms.orders(open_only=True) if o.state is OrderState.NEW]
    return {o.symbol: (o.limit_price, o.decision_price) for o in orders}


@pytest.mark.parametrize("restart", [False, True])
def test_a_late_order_gets_the_limit_of_the_newest_close(daily, monkeypatch, restart: bool) -> None:  # type: ignore[no-untyped-def]
    """Decided on session 3, the morning after is missed. AAA rises 48 -> 50 before its sale and BBB falls
    82 -> 80 before its purchase: at the old limits (46.56 and 84.46) the price collar of 5% refused both."""
    orders: Decision = [Order("AAA", Side.SELL, 212), Order("BBB", Side.BUY, 5)]
    runner, clock, broker, _ = holding(daily, monkeypatch, {SESSIONS[3]: orders})
    assert evening(runner, clock, broker, 3) == 2
    assert late(runner) == {"AAA": (46.56, 48), "BBB": (84.46, 82)}
    ids = {o.client_order_id for o in runner.oms.orders(open_only=True)}
    assert evening(runner, clock, broker, 4) == 0
    assert late(runner) == {"AAA": (48.5, 50), "BBB": (82.4, 80)}
    # the same orders with their ids; `order_changes` and the scheduler go by an order's session
    assert {o.client_order_id for o in runner.oms.orders(open_only=True)} == ids
    assert waiting(runner) == [("AAA", Side.SELL, 212, SESSIONS[3]), ("BBB", Side.BUY, 5, SESSIONS[3])]
    if restart:  # the new price is stored, not only remembered
        runner.close()
        runner = daily[0]()
        at(clock, broker, utc(SESSIONS[5], 9, 0))
        assert runner.startup()
    assert morning(runner, clock, broker, 5) == 2
    assert broker.quantities == {"CCC": 495, "BBB": 5}
    assert not runner.oms.events("veto")
    assert len(runner.oms.events("repriced")) == 2
    runner.close()


def test_an_order_in_time_keeps_its_limit(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, _ = holding(daily, monkeypatch, {SESSIONS[3]: [Order("AAA", Side.SELL, 212)]})
    evening(runner, clock, broker, 3)
    evening(runner, clock, broker, 3)  # repeated by hand
    assert morning(runner, clock, broker, 4) == 1
    assert not runner.oms.events("repriced")
    assert not runner.oms.events("too_late")
    runner.close()


def test_a_purchase_goes_out_one_session_late_at_most_and_an_exit_always(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    orders: Decision = [Order("AAA", Side.SELL, 212), Order("BBB", Side.BUY, 5)]
    runner, clock, broker, _ = holding(daily, monkeypatch, {SESSIONS[3]: orders})
    for i in (3, 4, 5):  # two mornings are missed
        evening(runner, clock, broker, i)
    assert waiting(runner) == [("AAA", Side.SELL, 212, SESSIONS[3])]
    assert late(runner)["AAA"] == (49.47, 51)
    assert [d["symbol"] for _, _, d in runner.oms.events("too_late")] == ["BBB"]
    assert "buy 5 BBB" in alerts(runner)
    assert morning(runner, clock, broker, 6) == 1
    assert broker.quantities == {"CCC": 495}
    runner.close()


def test_without_the_evening_only_exits_go_out(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """A morning and the evening after it are missed: nobody knows a newer close than the orders' own."""
    orders: Decision = [Order("AAA", Side.SELL, 212), Order("BBB", Side.BUY, 5)]
    runner, clock, broker, _ = holding(daily, monkeypatch, {SESSIONS[3]: orders})
    evening(runner, clock, broker, 3)
    assert morning(runner, clock, broker, 5) == 1
    assert broker.quantities == {"CCC": 495}
    assert [d["symbol"] for _, _, d in runner.oms.events("too_late")] == ["BBB"]
    assert "buy 5 BBB" in alerts(runner)
    runner.close()


def renewed_closes(runner: SleeveRunner, monkeypatch, i: int, factor: float) -> None:  # type: ignore[no-untyped-def]
    """AAA and BBB trade at `factor` times their price from session `i` on. The shares held stay the same."""
    for symbol in ("AAA", "BBB"):
        old = CLOSES[symbol]
        monkeypatch.setitem(CLOSES, symbol, [*old[:i], *(v * factor for v in old[i:])])
    assert isinstance(runner.data, FakeData)
    runner.data.bars = daily_frame(CLOSES, SESSIONS)


def without_bars(runner: SleeveRunner, i: int, *symbols: str) -> None:
    assert isinstance(runner.data, FakeData)
    bars = runner.data.bars
    days = pd.DatetimeIndex(bars.index.get_level_values("timestamp")).tz_convert("America/New_York").date
    gone = (days == SESSIONS[i]) & bars.index.get_level_values("symbol").isin(symbols)
    runner.data.bars = bars[~gone]


def held_exits(runner: SleeveRunner) -> list[str]:
    rows = [json.loads(line) for line in alerts(runner).splitlines()]
    return [r["body"] for r in rows if r["level"] == "critical" and "late exit not repriced" in r["title"]]


def restarted(runner: SleeveRunner, daily, i: int) -> SleeveRunner:  # type: ignore[no-untyped-def]
    make, clock, broker, _ = daily
    runner.close()
    again: SleeveRunner = make()
    at(clock, broker, utc(SESSIONS[i], 9, 0))
    assert again.startup()
    return again


@pytest.mark.parametrize("restart", [False, True])
@pytest.mark.parametrize("factor", [0.5, 2.0, 10.0])  # split 2:1, reverse splits 1:2 and 1:10
def test_no_late_exit_is_sent_after_a_split_the_close_shows(  # type: ignore[no-untyped-def]
    daily, monkeypatch, factor: float, restart: bool
) -> None:
    """The morning is missed, the split comes with the next session, and the broker still shows the old number
    of shares: at a new limit the exit of 212 AAA would sell ten times the position after a 1:10."""
    orders: Decision = [Order("AAA", Side.SELL, 212), Order("BBB", Side.BUY, 5)]
    runner, clock, broker, _ = holding(daily, monkeypatch, {SESSIONS[3]: orders})
    evening(runner, clock, broker, 3)
    renewed_closes(runner, monkeypatch, 4, factor)
    evening(runner, clock, broker, 4)
    assert late(runner) == {"AAA": (46.56, 48)}
    assert not runner.oms.events("repriced")
    assert [d["symbol"] for _, _, d in runner.oms.events("too_late")] == ["BBB"]
    assert "buy 5 BBB" in alerts(runner)
    [body] = held_exits(runner)
    assert f"sell 212 AAA (close 48 -> {50 * factor:g})" in body
    if restart:
        runner = restarted(runner, daily, 5)
    assert morning(runner, clock, broker, 5) == 0
    assert broker.quantities == {"AAA": 212, "CCC": 495}
    assert [d["rule"] for _, _, d in runner.oms.events("veto")] == ["price_collar"]
    runner.close()


def test_without_a_bar_tonight_no_order_gets_a_new_limit(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """`step.prices` then holds an older close, which would look like an unchanged price."""
    orders: Decision = [Order("AAA", Side.SELL, 212), Order("BBB", Side.BUY, 5)]
    runner, clock, broker, _ = holding(daily, monkeypatch, {SESSIONS[3]: orders})
    evening(runner, clock, broker, 3)
    without_bars(runner, 4, "AAA", "BBB")
    evening(runner, clock, broker, 4)
    assert late(runner) == {"AAA": (46.56, 48)}
    assert [d["symbol"] for _, _, d in runner.oms.events("too_late")] == ["BBB"]
    [body] = held_exits(runner)
    assert "sell 212 AAA (no price tonight)" in body
    assert morning(runner, clock, broker, 5) == 1  # the exit still goes out
    assert broker.quantities == {"CCC": 495}
    runner.close()


@pytest.mark.parametrize("restart", [False, True])
def test_the_newest_known_close_guards_an_exit_after_a_restart(daily, monkeypatch, restart: bool) -> None:  # type: ignore[no-untyped-def]
    """A 1:10 on session 4 and no bar on session 5: session 4's close still counts."""
    runner, clock, broker, _ = holding(daily, monkeypatch, {SESSIONS[3]: [Order("AAA", Side.SELL, 212)]})
    evening(runner, clock, broker, 3)
    renewed_closes(runner, monkeypatch, 4, 10.0)
    without_bars(runner, 5, "AAA")
    evening(runner, clock, broker, 4)
    evening(runner, clock, broker, 5)
    if restart:
        runner = restarted(runner, daily, 6)
    assert morning(runner, clock, broker, 6) == 0
    assert broker.quantities == {"AAA": 212, "CCC": 495}
    runner.close()


def test_an_older_evenings_close_does_not_judge_a_newer_order(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Left by a `flatten` in the session after the evening, 20% lower: its own price is the newer one."""
    runner, clock, broker, _ = holding(daily, monkeypatch, {SESSIONS[3]: [Order("AAA", Side.SELL, 212)]})
    evening(runner, clock, broker, 3)
    evening(runner, clock, broker, 4)
    runner.oms.create(
        OrderIntent(
            SESSIONS[5], utc(SESSIONS[5], 10), "AAA", Side.SELL, 212, LiveOrderKind.LIMIT, LiveTif.DAY, 40.0,
            limit_price=38.8,
        )
    )  # fmt: skip
    runner = restarted(runner, daily, 6)
    assert morning(runner, clock, broker, 6) == 1
    assert broker.quantities == {"CCC": 495}
    runner.close()


@pytest.mark.parametrize("factor", [1.0, 10.0])
def test_an_order_already_sent_is_left_alone_in_the_evening(daily, monkeypatch, factor: float) -> None:  # type: ignore[no-untyped-def]
    """The fill check was missed, so the orders still work at the broker."""
    orders: Decision = [Order("AAA", Side.SELL, 212), Order("BBB", Side.BUY, 5)]
    runner, clock, broker, _ = holding(daily, monkeypatch, {SESSIONS[3]: orders})
    evening(runner, clock, broker, 3)
    at(clock, broker, utc(SESSIONS[4], 9, 20))
    assert runner.submit_pending() == 2
    renewed_closes(runner, monkeypatch, 4, factor)
    evening(runner, clock, broker, 4)
    working = {o.symbol: (o.limit_price, o.state) for o in runner.oms.orders(open_only=True)}
    assert working == {"AAA": (46.56, OrderState.ACCEPTED), "BBB": (84.46, OrderState.ACCEPTED)}
    assert not runner.oms.events("repriced")
    assert not runner.oms.events("too_late")
    assert held_exits(runner) == []
    runner.close()


def split(symbol: str, day: date, ratio: float) -> dict[str, Any]:
    return {"symbol": symbol, "ex_date": day, "kind": "split", "ratio": ratio, "detail": "reverse_splits"}


def critical(runner: SleeveRunner, title: str) -> list[str]:
    rows = [json.loads(line) for line in alerts(runner).splitlines()]
    return [r["body"] for r in rows if r["level"] == "critical" and title in r["title"]]


TWO_ORDERS: Decision = [Order("AAA", Side.SELL, 212), Order("BBB", Side.BUY, 5)]


@pytest.mark.parametrize("symbol", ["AAA", "BBB"])
def test_an_order_is_not_sent_on_the_morning_of_a_split(daily, monkeypatch, symbol: str) -> None:  # type: ignore[no-untyped-def]
    """In time, and no close shows the split yet. The broker still has the old number of shares."""
    runner, clock, broker, _ = holding(daily, monkeypatch, {SESSIONS[3]: TWO_ORDERS})
    evening(runner, clock, broker, 3)
    runner.data.actions = [split(symbol, SESSIONS[4], 0.1)]
    assert morning(runner, clock, broker, 4) == 1  # the other order goes out
    assert broker.quantities == ({"AAA": 212, "CCC": 495, "BBB": 5} if symbol == "AAA" else {"CCC": 495})
    [body] = critical(runner, "order not sent: split or new symbol")
    text = "sell 212 AAA" if symbol == "AAA" else "buy 5 BBB"
    assert f"{text} (split, 0.1 new shares for one old, {SESSIONS[4]})" in body
    assert waiting(runner) == []  # cancelled
    assert [d["symbol"] for _, _, d in runner.oms.events("share_change")] == [symbol]
    runner.close()


def test_a_new_symbol_stops_the_order_too_but_not_a_dividend(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, _ = holding(daily, monkeypatch, {SESSIONS[3]: TWO_ORDERS})
    evening(runner, clock, broker, 3)
    renamed = {**split("AAA", SESSIONS[4], 1.0), "kind": "other", "detail": "name_changes AAA -> NEW"}
    paid = {**split("BBB", SESSIONS[4], 1.0), "kind": "dividend", "detail": "cash_dividends"}
    unit = {**split("BBB", SESSIONS[4], 2.2), "kind": "other", "detail": "unit_splits"}  # not of its shares
    runner.data.actions = [renamed, paid, unit]
    assert morning(runner, clock, broker, 4) == 1
    assert broker.quantities == {"AAA": 212, "CCC": 495, "BBB": 5}
    [body] = critical(runner, "order not sent")
    assert f"sell 212 AAA (new symbol, {SESSIONS[4]})" in body
    runner.close()


@pytest.mark.parametrize("ratio", [1.02, 2.0])
def test_more_shares_do_not_stop_an_exit(daily, monkeypatch, ratio: float) -> None:  # type: ignore[no-untyped-def]
    """It can't sell too many. The fraction of a small stock dividend may even be paid in cash, so that the
    number never changes and the exit would be stopped every morning."""
    runner, clock, broker, _ = holding(daily, monkeypatch, {SESSIONS[3]: TWO_ORDERS})
    evening(runner, clock, broker, 3)
    runner.data.actions = [split("AAA", SESSIONS[4], ratio), split("BBB", SESSIONS[4], ratio)]
    assert morning(runner, clock, broker, 4) == 1
    assert broker.quantities == {"CCC": 495}
    [body] = critical(runner, "order not sent")
    assert "buy 5 BBB" in body
    assert "sell" not in body
    assert "exit after a split" in alerts(runner)
    assert f"sell 212 AAA (split, {ratio:g} new shares for one old, {SESSIONS[4]})" in alerts(runner)
    runner.close()


def every_evening(daily, monkeypatch, action: dict[str, Any], jump: float) -> list[int]:  # type: ignore[no-untyped-def]
    """The exit is decided again each evening; how many orders each of the next five mornings sent."""
    exits: dict[date, Decision] = {SESSIONS[i]: [Order("AAA", Side.SELL, 212)] for i in range(3, 8)}
    runner, clock, broker, _ = holding(daily, monkeypatch, exits, max_days=9)
    evening(runner, clock, broker, 3)
    renewed_closes(runner, monkeypatch, 4, jump)
    runner.data.actions = [action]
    sent = []
    for i in range(4, 9):
        sent.append(morning(runner, clock, broker, i))
        assert runner.halted() is None
        if "AAA" not in broker.quantities:
            break
        evening(runner, clock, broker, i)
    assert len(critical(runner, "order not sent")) == len([n for n in sent if n == 0])
    assert len(critical(runner, "exit sent in spite of")) == sum(sent)
    runner.close()
    return sent


def test_a_stopped_exit_goes_out_after_three_sessions(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Our number, the broker's and the symbol still agree: the change did not touch this position."""
    renamed = {**split("AAA", SESSIONS[4], 1.0), "kind": "other", "detail": "name_changes AAA -> NEW"}
    assert every_evening(daily, monkeypatch, renamed, 1.0) == [0, 0, 0, 1]


def test_a_reverse_split_that_never_showed_in_the_price_ends_too(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    assert every_evening(daily, monkeypatch, split("AAA", SESSIONS[4], 0.1), 1.0) == [0, 0, 0, 1]


def test_a_reverse_split_without_a_newer_close_stays_stopped(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """No bar since: the price can't show whether the split happened. The runner starts again in between."""
    exits: dict[date, Decision] = {SESSIONS[i]: [Order("AAA", Side.SELL, 212)] for i in range(3, 9)}
    runner, clock, broker, _ = holding(daily, monkeypatch, exits, max_days=9)
    evening(runner, clock, broker, 3)
    for i in range(4, 8):
        without_bars(runner, i, "AAA")
    runner.data.actions = [split("AAA", SESSIONS[4], 0.1)]
    for i in range(4, 9):
        if i == 7:
            runner = restarted(runner, daily, 7)
            runner.pcfg = runner.pcfg.model_copy(update={"max_holding_days": 9})
        assert morning(runner, clock, broker, i) == 0
        evening(runner, clock, broker, i)  # session 8 has a bar again, at the old price
    assert morning(runner, clock, broker, 9) == 1
    assert len(critical(runner, "exit sent in spite of")) == 1
    runner.close()


def test_an_error_about_one_stock_stops_neither_the_others_nor_the_alert(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    orders: Decision = [Order("BBB", Side.BUY, 5), Order("AAA", Side.SELL, 212), Order("CCC", Side.SELL, 495)]
    runner, clock, broker, _ = holding(daily, monkeypatch, {SESSIONS[3]: orders})
    evening(runner, clock, broker, 3)
    runner.data.actions = [split("BBB", SESSIONS[4], 0.1), split("AAA", SESSIONS[4], 0.1)]
    monkeypatch.setattr(runner, "_exit_after", lambda *_: 1 / 0)
    assert morning(runner, clock, broker, 4) == 1  # CCC
    assert broker.quantities == {"AAA": 212}
    [body] = critical(runner, "order not sent")
    assert "buy 5 BBB" in body
    assert "sell 212 AAA" in body
    assert body.count("could not be judged: ZeroDivisionError") == 1  # the exit; a purchase isn't judged
    runner.close()


def test_an_order_that_cannot_be_cancelled_is_not_sent(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, _ = holding(daily, monkeypatch, {SESSIONS[3]: TWO_ORDERS})
    evening(runner, clock, broker, 3)
    runner.data.actions = [split("BBB", SESSIONS[4], 0.1)]

    def locked(*_: object) -> None:
        raise sqlite3.OperationalError("database is locked")

    with monkeypatch.context() as m:
        m.setattr(runner.oms, "cancel", locked)
        at(clock, broker, utc(SESSIONS[4], 9, 20))
        assert runner.submit_pending() == 1
    assert waiting(runner) == [("BBB", Side.BUY, 5, SESSIONS[3])]
    assert "buy 5 BBB" in critical(runner, "order not sent")[0]
    runner.close()


def test_a_reverse_split_that_the_price_shows_is_never_sent(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Ten times the price and still the old number: the broker is late, and the exit would sell ten times the
    position. It ends once the broker has entered the split: then the books differ and the sleeve halts."""
    assert every_evening(daily, monkeypatch, split("AAA", SESSIONS[4], 0.1), 10.0) == [0] * 5


def test_a_new_exit_is_not_sent_while_the_broker_has_the_old_shares(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Reverse split on session 4, exit decided that evening from the broker's old number. Our books agreed
    with the broker all day: both are old. So what counts is a split since the position was opened."""
    runner, clock, broker, _ = holding(daily, monkeypatch, {SESSIONS[4]: [Order("AAA", Side.SELL, 212)]})
    renewed_closes(runner, monkeypatch, 4, 10.0)
    at(clock, broker, utc(SESSIONS[4], 12))
    assert runner.reconcile(clock.now).ok
    evening(runner, clock, broker, 4)
    assert late(runner)["AAA"][1] == 500  # the collar has no objection
    runner.data.actions = [split("AAA", SESSIONS[4], 0.1)]
    assert morning(runner, clock, broker, 5) == 0
    assert broker.quantities == {"AAA": 212, "CCC": 495}
    assert len(critical(runner, "order not sent")) == 1
    runner.close()


def test_a_split_before_the_shares_were_counted_does_not_matter(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """AAA was bought on session 3, BBB is decided on session 4: splits up to then are in the numbers."""
    orders: Decision = [Order("AAA", Side.SELL, 212), Order("BBB", Side.BUY, 5)]
    runner, clock, broker, _ = holding(daily, monkeypatch, {SESSIONS[4]: orders})
    evening(runner, clock, broker, 4)
    runner.data.actions = [split("AAA", SESSIONS[3], 0.1), split("BBB", SESSIONS[4], 0.1)]
    asked = len(runner.data.asked)
    assert morning(runner, clock, broker, 5) == 2
    [(symbols, start, end, _)] = runner.data.asked[asked:]  # one query
    assert (symbols, end) == (["AAA", "BBB"], SESSIONS[5])
    assert start == SESSIONS[3] + timedelta(days=1)
    assert critical(runner, "order not sent") == []
    runner.close()


def test_a_late_purchase_with_a_small_split_is_not_sent(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """5:4 is inside the band of `_renew_unsent`."""
    runner, clock, broker, _ = holding(daily, monkeypatch, {SESSIONS[3]: [Order("BBB", Side.BUY, 5)]})
    evening(runner, clock, broker, 3)
    renewed_closes(runner, monkeypatch, 4, 0.8)
    evening(runner, clock, broker, 4)
    assert len(runner.oms.events("repriced")) == 1
    runner.data.actions = [split("BBB", SESSIONS[4], 1.25)]
    assert morning(runner, clock, broker, 5) == 0
    assert "BBB" not in broker.quantities
    runner.close()


@pytest.mark.parametrize("factor", [1.0, 0.5, 10.0])
def test_without_an_answer_every_order_goes_out(daily, monkeypatch, factor: float) -> None:  # type: ignore[no-untyped-def]
    """On the morning of an unnoticed split a purchase is too small (2:1) or doesn't fill (1:10)."""
    buy: Decision = [Order("AAA", Side.SELL, 212), Order("BBB", Side.BUY, 100)]
    runner, clock, broker, _ = holding(daily, monkeypatch, {SESSIONS[3]: buy})
    evening(runner, clock, broker, 3)
    runner.data.actions_fail = TimeoutError("no answer in 10 s")
    at(clock, broker, utc(SESSIONS[4], 9, 20))
    assert runner.submit_pending() == 2
    assert waiting(runner) == []
    [body] = critical(runner, "split check failed")
    assert "TimeoutError: no answer in 10 s" in body
    assert "sell 212 AAA, buy 100 BBB" in body
    broker.process({"AAA": 48.0, "BBB": 82 * factor})
    assert broker.quantities == ({"CCC": 495} if factor > 1 else {"CCC": 495, "BBB": 100})
    at(clock, broker, utc(SESSIONS[4], 9, 45))
    runner.check_fills()
    assert broker.open_orders() == []
    runner.close()


@pytest.mark.parametrize(("second", "left"), [(0, 10.0), (56, 4.0)])
def test_the_split_check_ends_by_the_last_start_of_the_job(  # type: ignore[no-untyped-def]
    daily, monkeypatch, second: int, left: float
) -> None:
    runner, clock, broker, _ = holding(daily, monkeypatch, {SESSIONS[3]: TWO_ORDERS})
    evening(runner, clock, broker, 3)
    at(clock, broker, utc(SESSIONS[4], 9, 26, second))
    assert runner.submit_pending() == 2
    assert runner.data.asked[-1][3] == left
    runner.close()


def test_a_sleeve_leaves_time_for_those_after_it(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, _ = holding(daily, monkeypatch, {SESSIONS[3]: TWO_ORDERS})
    evening(runner, clock, broker, 3)
    at(clock, broker, utc(SESSIONS[4], 9, 26, 48))
    assert runner.submit_pending(sleeves_after=1) == 2
    assert runner.data.asked[-1][3] == 6.0
    runner.close()


def test_after_the_last_start_nobody_is_asked(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, _ = holding(daily, monkeypatch, {SESSIONS[3]: TWO_ORDERS})
    evening(runner, clock, broker, 3)
    asked = len(runner.data.asked)
    at(clock, broker, utc(SESSIONS[4], 9, 27))
    assert runner.submit_pending() == 2
    assert len(runner.data.asked) == asked
    assert "no time left" in critical(runner, "split check failed")[0]
    runner.close()


@pytest.mark.parametrize("fails", [False, True])
def test_the_split_alert_waits_for_the_orders_and_is_sent_again(daily, monkeypatch, fails: bool) -> None:  # type: ignore[no-untyped-def]
    """Without a network an alert can take longer than the orders have."""
    runner, clock, broker, _ = holding(daily, monkeypatch, {SESSIONS[3]: TWO_ORDERS})
    evening(runner, clock, broker, 3)
    working: list[int] = []

    class Down:
        name = "down"

        def send(self, alert: Alert) -> None:
            working.append(len(broker.open_orders()))
            raise httpx.ConnectError("no network")

    monkeypatch.setattr(Alerter, "_start_resending", lambda self: None)
    runner.alerter.remote = [Down()]
    unsent = runner.paper.logs_dir / "unsent.json"
    runner.alerter.keep_unsent(unsent)
    runner.data.actions = [split("BBB", SESSIONS[4], 0.1)]
    runner.data.actions_fail = TimeoutError("no answer in 10 s") if fails else None
    at(clock, broker, utc(SESSIONS[4], 9, 20))
    assert runner.submit_pending() == (2 if fails else 1)
    assert working == [2 if fails else 1]  # the orders were out before
    [row] = json.loads(unsent.read_text(encoding="utf-8"))
    assert ("split check failed" if fails else "order not sent") in row["title"]
    assert "buy 5 BBB" in row["body"]
    runner.close()


def test_a_strategys_own_limit_is_not_moved(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    own = Order("AAA", Side.SELL, 212, OrderType.LIMIT, limit_price=49.0)
    runner, clock, broker, _ = holding(daily, monkeypatch, {SESSIONS[3]: [own]})
    evening(runner, clock, broker, 3)
    evening(runner, clock, broker, 4)
    assert late(runner) == {"AAA": (49.0, 48)}
    runner.close()


@pytest.mark.parametrize("shorting", [False, True])
def test_doubled_orders_already_stored_are_sent_once(daily, monkeypatch, shorting: bool) -> None:  # type: ignore[no-untyped-def]
    """Left by an older version or a stop in the middle of a decision. Where shorting is allowed, the risk
    check lets both through and the account goes short by the whole position."""
    runner, clock, broker, _ = holding(daily, monkeypatch, {})
    runner.pcfg = runner.pcfg.model_copy(update={"shorting_enabled": shorting})
    broker.allow_short = shorting
    for i in (3, 4):
        runner.oms.create(
            OrderIntent(
                SESSIONS[i], utc(SESSIONS[i], 0), "AAA", Side.SELL, 212, LiveOrderKind.LIMIT, LiveTif.DAY, 47.0,
                limit_price=46.0,
            )
        )  # fmt: skip
    assert morning(runner, clock, broker, 5) == 1
    assert broker.quantities == {"CCC": 495}
    assert not runner.oms.events("veto")
    runner.close()


def test_evening_decision_beats_a_leftover_flatten_order(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """A flatten at 11:00 stores its sale and dies on a 503. The 16:20 decision carries midnight as its time
    but is the newer one. The old order (limit 45.59 against a close of 48) would be refused."""
    runner, clock, broker, _ = holding(daily, monkeypatch, {SESSIONS[3]: [Order("AAA", Side.SELL, 212)]})

    def down(_: str) -> None:
        raise BrokerUnavailableError("503")

    at(clock, broker, utc(SESSIONS[3], 11, 0))
    with monkeypatch.context() as m:
        m.setattr(broker, "asset", down)
        with pytest.raises(BrokerUnavailableError):
            runner.flatten("test")
    (left,) = runner.oms.orders(open_only=True)
    assert (left.symbol, left.state, left.limit_price) == ("AAA", OrderState.NEW, 45.59)
    evening(runner, clock, broker, 3)
    (due,) = runner.oms.orders(open_only=True)
    assert due.decision_time == utc(SESSIONS[3], 0)
    assert due.limit_price == 46.56  # 48 less 3%
    assert morning(runner, clock, broker, 4) == 1
    assert broker.quantities == {"CCC": 495}
    assert not runner.oms.events("veto")
    runner.close()


def test_order_at_the_broker_is_not_touched_by_a_newer_one(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Partly filled and still working: only unsent orders are replaced; the risk check counts the rest."""
    runner, clock, broker, _ = holding(daily, monkeypatch, {SESSIONS[4]: [Order("AAA", Side.SELL, 162)]})
    evening(runner, clock, broker, 3)
    sent = runner.oms.submit(
        OrderIntent(
            SESSIONS[3], utc(SESSIONS[3], 0), "AAA", Side.SELL, 100, LiveOrderKind.LIMIT, LiveTif.GTC, 48.0,
            limit_price=47.0,
        )
    )  # fmt: skip
    broker.fill(sent.client_order_id, 50, 48.0)
    runner.oms.sync()
    evening(runner, clock, broker, 4)
    old = runner.oms.get(sent.client_order_id)
    assert old is not None
    assert old.state is OrderState.PARTIALLY_FILLED
    assert waiting(runner) == [("AAA", Side.SELL, 162, SESSIONS[4])]
    morning(runner, clock, broker, 5)
    assert [d["rule"] for _, _, d in runner.oms.events("veto")] == ["short"]
    assert broker.quantities["AAA"] == 112
    runner.close()


@pytest.mark.parametrize(
    "decision",
    [
        [Order("AAA", Side.SELL, 40)],
        [Order("AAA", Side.BUY, 5)],
        [Order("AAA", Side.SELL, 212, OrderType.LIMIT, limit_price=99.0)],
        {"AAA": 0.05, "CCC": 0.1},
    ],
)
def test_holding_limit_beats_a_smaller_order(daily, monkeypatch, decision: Decision) -> None:  # type: ignore[no-untyped-def]
    """As in the engine: the exit at the holding limit replaces the strategy's order in that stock."""
    runner, clock, broker, _ = holding(daily, monkeypatch, {SESSIONS[3]: decision}, max_days=1)
    evening(runner, clock, broker, 3)
    assert waiting(runner) == [
        ("AAA", Side.SELL, 212, SESSIONS[3]),
        ("CCC", Side.SELL, 495, SESSIONS[3]),
    ]
    assert {o.reason for o in runner.oms.orders(open_only=True)} == {"forced_holding_limit"}
    morning(runner, clock, broker, 4)
    assert broker.quantities == {}
    runner.close()


def test_repeat_keeps_orders_of_a_strategy_that_asks_for_them(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Interrupted after the orders were stored. The repeat must not show the strategy its own first try:
    it would order nothing, and what is no longer ordered is cancelled."""
    runner, clock, broker, script = holding(
        daily, monkeypatch, {SESSIONS[3]: [Order("AAA", Side.SELL, 212), Order("BBB", Side.BUY, 5)]}
    )
    script.p["asks"] = True

    def no_state(*_: object) -> None:
        raise OSError("disk full")

    with monkeypatch.context() as m:
        m.setattr("walkforward.live.driver.StrategyDriver.save_state", no_state)
        with pytest.raises(OSError, match="disk full"):
            evening(runner, clock, broker, 3)
    evening(runner, clock, broker, 3)
    assert waiting(runner) == [("AAA", Side.SELL, 212, SESSIONS[3]), ("BBB", Side.BUY, 5, SESSIONS[3])]
    runner.close()


def test_unfilled_day_limits_cancelled(daily, tmp_path: Path, xs_run: RunConfig) -> None:  # type: ignore[no-untyped-def]
    # 2026-12-17: Alpaca paper expired most opening-auction (OPG) orders even inside their limits, so
    # the reversal sleeve sends day limits; what hasn't filled by the fill check is cancelled, as the
    # backtest fills at the next open or not at all
    _, clock, broker, system = daily
    cfg = sleeve_cfg(system, "xs_reversal_long").model_copy(
        update={"order_type": LiveOrderType.MARKETABLE_LIMIT}
    )
    universe = pd.DataFrame(
        {"effective_date": [SESSIONS[0]] * 4, "symbol": sorted(CLOSES), "rank": [1, 2, 3, 4]}
    )
    env = StrategyEnv(symbols=tuple(sorted(CLOSES)), calendar=CAL, universe=universe, exclusion_days=2)
    data = FakeData(daily_frame(CLOSES, SESSIONS), env, clock)
    runner = SleeveRunner(cfg, xs_run, system, broker, data, alerter_for(tmp_path, clock), CAL, now=clock)
    assert runner.startup()
    assert runner.decide(SESSIONS[2]) == 2
    assert {o.tif for o in runner.oms.orders(open_only=True)} == {LiveTif.DAY}
    at(clock, broker, utc(SESSIONS[3], 9, 20))
    assert runner.submit_pending() == 2
    prices = closes_on(2)
    broker.process({"AAA": prices["AAA"], "CCC": prices["CCC"] * 1.10})  # CCC opens past its 3% limit
    at(clock, broker, utc(SESSIONS[3], 9, 45))
    runner.check_fills()
    assert runner.oms.expected_positions() == {"AAA": 212}
    assert runner.oms.orders(open_only=True) == []  # CCC cancelled, not left working all day
    runner.close()


def test_daily_restart_keeps_strategy_state_and_rebalances(daily) -> None:  # type: ignore[no-untyped-def]
    make, clock, broker, _ = daily
    runner = make()
    runner.startup()
    runner.decide(SESSIONS[2])
    at(clock, broker, utc(SESSIONS[3], 9, 20))
    runner.submit_pending()
    broker.process(closes_on(2))
    runner.close()
    # The process restarts: state comes back from disk; the next decision rebalances.
    at(clock, broker, utc(SESSIONS[3], 16, 20))
    again = make()
    assert again.startup()
    assert again.oms.get_value(LAST_TICK_KEY)
    assert again.decide(SESSIONS[3]) >= 1
    sides = {(o.symbol, o.side) for o in again.oms.orders(open_only=True)}
    # Session 3 worst: CCC (-3.5%), DDD (-2.0%) -> sell AAA, keep CCC, buy DDD.
    assert ("AAA", Side.SELL) in sides
    assert ("DDD", Side.BUY) in sides
    again.close()


def test_equity_is_also_recorded_at_the_official_close(daily) -> None:  # type: ignore[no-untyped-def]
    """The broker's figure at 16:30 uses after-hours prices. Both are kept, each under its own name."""
    make, clock, broker, _ = daily
    runner = make()
    runner.startup()
    runner.decide(SESSIONS[2])
    at(clock, broker, utc(SESSIONS[3], 9, 20))
    runner.submit_pending()
    broker.process(closes_on(2))
    at(clock, broker, utc(SESSIONS[3], 16, 30))
    broker.prices.update({"AAA": 60.0, "CCC": 30.0})  # after hours
    official = {"AAA": 48.0, "CCC": 19.5}

    def last_row() -> dict[str, Any]:
        row: dict[str, Any] = json.loads((runner.dir / "equity.jsonl").read_text().splitlines()[-1])
        return row

    report = runner.end_of_day(SESSIONS[3], closes=lambda symbols, day: official)
    row = last_row()
    assert row["equity"] == report.equity == pytest.approx(broker.cash + 212 * 60 + 495 * 30)
    assert row["equity_at_close"] == pytest.approx(broker.cash + 212 * 48 + 495 * 19.5)
    runner.end_of_day(SESSIONS[3], closes=lambda symbols, day: {"AAA": 48.0})  # one price is missing
    assert "equity_at_close" not in last_row()
    at(clock, broker, utc(SESSIONS[4], 9))  # by hand the next day: these may not be that day's positions
    runner.end_of_day(SESSIONS[3], closes=lambda symbols, day: official)
    assert "equity_at_close" not in last_row()


def test_stale_daily_data_skips_decision(daily) -> None:  # type: ignore[no-untyped-def]
    make, *_ = daily
    runner = make()
    runner.startup()
    waits: list[float] = []
    runner.sleep = waits.append
    assert runner.decide(date(2027, 1, 19)) == 0  # no bars for that session in the data
    assert len(waits) == runner.paper.decision_attempts - 1
    assert alerts(runner).count("no bars for 2027-01-19") == 1
    assert "wf paper decide" in alerts(runner)
    assert runner.oms.get_value(LAST_TICK_KEY) is None  # `wf paper decide` still sees it as undecided
    assert runner.oms.orders() == []


def test_deciding_twice_is_not_reported_as_stale_data(daily) -> None:  # type: ignore[no-untyped-def]
    make, *_ = daily
    runner = make()
    runner.startup()
    assert runner.decide(SESSIONS[2]) == 2
    assert runner.decide(SESSIONS[2]) == 0
    assert "no bars" not in alerts(runner)


def test_startup_refuses_unknown_positions(daily) -> None:  # type: ignore[no-untyped-def]
    make, _, broker, _ = daily
    broker.submit(OrderRequest("manual", "ZZZ", Side.BUY, 5, LiveOrderKind.MARKET, LiveTif.DAY))
    broker.fill("manual", 5, 10)
    runner = make()
    assert not runner.startup()
    assert "first_start" in (runner.halted() or "")
    assert runner.decide(SESSIONS[2]) == 0
    runner.resume()
    assert runner.halted() is None


def test_startup_halts_on_clock_drift_and_outage(daily) -> None:  # type: ignore[no-untyped-def]
    make, clock, broker, _ = daily
    broker.now = clock.now - timedelta(seconds=30)
    runner = make()
    assert not runner.startup()
    assert "clock" in (runner.halted() or "")
    runner.resume()

    class Down(SimLiveBroker):
        def clock(self):  # type: ignore[no-untyped-def]
            from walkforward.live.brokers.base import BrokerUnavailableError

            raise BrokerUnavailableError("down")

    runner.broker = Down()
    assert not runner.startup()
    assert not runner.recover()  # still down
    runner.broker = broker
    broker.now = clock.now
    assert runner.recover()  # back: ready without a restart
    assert runner.can_trade()
    assert runner.recover()


def test_end_of_day_slippage_is_weighted_by_dollars(daily) -> None:  # type: ignore[no-untyped-def]
    """100 shares at $10 bought 100 bps dearer, 10 at $300 at the price: (1,010 x 100) / 4,010 = 25.2 bps."""
    make, clock, broker, _ = daily
    runner = make()
    runner.startup()
    for symbol, qty, decided, paid in (("AAA", 100, 10.0, 10.1), ("BBB", 10, 300.0, 300.0)):
        order = runner.oms.submit(
            OrderIntent(
                SESSIONS[2], clock.now, symbol, Side.BUY, qty, LiveOrderKind.LIMIT, LiveTif.DAY, decided,
                limit_price=decided * 1.03,
            )
        )  # fmt: skip
        broker.fill(order.client_order_id, qty, paid)
    runner.oms.sync()
    report = runner.end_of_day(clock.now.date())
    assert report.slippage_bps == pytest.approx(1010 * 100 / 4010)
    assert "+25.2 bps against the last close" in report.line()  # a daily sleeve decides the evening before


def test_daily_fills_are_split_at_the_open(daily) -> None:  # type: ignore[no-untyped-def]
    """AAA decided 10.00, open 10.20 (+200), filled half at 10.20 and half at 10.302 (+50 against the open).
    BBB sold: decided 300, open 297 (+100), filled 298.485 (-50). Means +150 and 0; standard error
    sqrt((50^2 + 50^2) / 1) / sqrt(2) = 50. CCC has no opening price."""
    make, clock, broker, _ = daily
    runner = make()
    runner.startup()
    orders = {}
    for symbol, side, decided in (("AAA", Side.BUY, 10.0), ("BBB", Side.BUY, 300.0), ("CCC", Side.BUY, 5.0)):
        orders[symbol] = runner.oms.submit(
            OrderIntent(
                SESSIONS[2], clock.now, symbol, side, 10, LiveOrderKind.LIMIT, LiveTif.DAY, decided,
                limit_price=decided * 1.1,
            )
        ).client_order_id  # fmt: skip
    broker.fill(orders["AAA"], 5, 10.2)
    runner.oms.sync()
    broker.fill(orders["AAA"], 5, 10.302)
    broker.fill(orders["CCC"], 10, 5.0)
    runner.oms.sync()
    fills = runner.oms.fills()
    sale = replace(
        fills[0], client_order_id="x", symbol="BBB", side=Side.SELL, price=298.485, decision_price=300.0
    )
    split = open_fills([*fills, sale], {"AAA": 10.2, "BBB": 297.0})
    assert split is not None
    assert (split.orders, split.without_open) == (2, 1)
    assert split.overnight_bps == pytest.approx(150)
    assert split.open_bps == pytest.approx(0, abs=1e-9)
    assert split.open_se == pytest.approx(50)
    assert "standard error 50.0" in split.line()
    asked = []

    def opens(symbols: list[str], session: date) -> dict[str, float]:
        asked.append((symbols, session))
        return {"AAA": 10.2}

    day = clock.now.date()
    line = runner.end_of_day(day, opens).line()
    assert asked == [(["AAA", "CCC"], day)]
    assert (
        "1 order: overnight move +200.0 bps (the market, not a cost), filled +50.0 bps against the open, "
        "1 without an opening price" in line
    )
    assert "slippage" not in line
    # no opening price at all: the old figure, with its name
    assert "bps against the last close" in runner.end_of_day(day, lambda s, d: {}).line()


def test_kill_switch_blocks_and_cancels(daily) -> None:  # type: ignore[no-untyped-def]
    make, clock, broker, system = daily
    runner = make()
    runner.startup()
    runner.decide(SESSIONS[2])
    (system.paper.state_dir / "STOP").write_text("")
    at(clock, broker, utc(SESSIONS[3], 9, 20))
    assert runner.submit_pending() == 0
    assert runner.oms.orders(open_only=True) == []  # stored orders cancelled
    assert runner.submit_pending() == 0  # alert only once
    log = (runner.paper.logs_dir / "alerts.log").read_text(encoding="utf-8")
    assert log.count("kill switch") == 1
    (system.paper.state_dir / "STOP").unlink()
    assert runner.can_trade()


@pytest.mark.parametrize("whose", ["", "xs_reversal_long"])
def test_an_unresolved_order_waits_for_the_switch_and_the_halt(daily, whose: str) -> None:  # type: ignore[no-untyped-def]
    """As after a restore: the book says `submitted`, the broker never heard of it."""
    make, clock, broker, system = daily
    runner = make()
    runner.startup()
    runner.decide(SESSIONS[2])
    at(clock, broker, utc(SESSIONS[3], 9, 20))
    broker.fail_next = [Failure.TIMEOUT_BEFORE, Failure.TIMEOUT_BEFORE]
    runner.submit_pending()
    calls = broker.submit_calls
    stop = system.paper.state_dir / whose / "STOP"
    stop.write_text("")
    again = make()  # the service starts with the restored book
    assert not again.startup()
    again.submit_pending()
    again.check_fills()
    again.end_of_day(SESSIONS[3])
    assert broker.submit_calls == calls
    assert {o.state for o in again.oms.orders()} == {OrderState.SUBMITTED}
    assert "held_order" in alerts(again)
    stop.unlink()  # `resume --all`: the sleeve is still halted
    again.reconcile(clock.now)
    again.check_fills()
    again.oms.sync()
    assert not again.recover()
    assert broker.submit_calls == calls
    again.resume()
    assert again.recover()
    assert broker.submit_calls == calls + 2


def test_an_unanswered_entry_is_not_sent_again_under_the_ban(daily) -> None:  # type: ignore[no-untyped-def]
    """And the sleeve goes on: halted, it could not close its positions either."""
    make, clock, broker, _ = daily
    runner = make()
    runner.startup()
    runner.decide(SESSIONS[2])
    at(clock, broker, utc(SESSIONS[3], 9, 20))
    broker.fail_next = [Failure.TIMEOUT_BEFORE, Failure.TIMEOUT_BEFORE]
    runner.submit_pending()
    runner.close()
    calls = broker.submit_calls
    again = make()
    again.risk.no_entries = "the approved cost table is broken"
    assert again.startup()
    assert again.can_trade()
    assert broker.submit_calls == calls
    assert {o.state for o in again.oms.orders()} == {OrderState.SUBMITTED}
    assert "held_order" in alerts(again)  # a warning
    again.risk.no_entries = None
    again.oms.sync()
    assert broker.submit_calls == calls + 2
    again.close()


def test_an_entry_held_by_the_ban_does_not_halt_the_sleeve_after_the_close(daily) -> None:  # type: ignore[no-untyped-def]
    make, clock, broker, _ = daily
    runner = make()
    runner.startup()
    runner.decide(SESSIONS[2])
    at(clock, broker, utc(SESSIONS[3], 9, 20))
    broker.fail_next = [Failure.TIMEOUT_BEFORE, Failure.TIMEOUT_BEFORE]
    runner.submit_pending()
    calls = broker.submit_calls
    runner.risk.no_entries = "the approved cost table is broken"
    at(clock, broker, utc(SESSIONS[3], 16, 30))
    runner.end_of_day(SESSIONS[3])
    assert runner.can_trade()
    at(clock, broker, utc(SESSIONS[4], 9, 20))
    runner.oms.sync()
    assert runner.can_trade()
    assert broker.submit_calls == calls
    assert not runner.oms.orders(open_only=True)  # a day order of yesterday
    runner.close()


@pytest.mark.parametrize(("side", "held"), [(Side.SELL, 5), (Side.BUY, -5)])
def test_an_unanswered_exit_is_sent_again_under_the_ban(daily, side: Side, held: int) -> None:  # type: ignore[no-untyped-def]
    make, clock, broker, _ = daily
    runner = make()
    runner.startup()
    at(clock, broker, utc(SESSIONS[3], 10, 0))
    broker.quantities["AAA"], broker.prices["AAA"] = held, 47.0
    broker.fail_next = [Failure.TIMEOUT_BEFORE]
    runner.oms.submit(
        OrderIntent(SESSIONS[3], clock.now, "AAA", side, 5, LiveOrderKind.LIMIT, LiveTif.DAY, 47.0, 47.0)
    )
    calls = broker.submit_calls
    runner.risk.no_entries = "the approved cost table is broken"
    runner.oms.sync()
    assert broker.submit_calls == calls + 1
    runner.close()


def test_an_order_that_never_arrived_is_closed_the_next_day_with_an_alert(daily) -> None:  # type: ignore[no-untyped-def]
    make, clock, broker, _ = daily
    runner = make()
    runner.startup()
    runner.decide(SESSIONS[2])
    at(clock, broker, utc(SESSIONS[3], 9, 20))
    broker.fail_next = [Failure.TIMEOUT_BEFORE, Failure.TIMEOUT_BEFORE]
    runner.submit_pending()
    at(clock, broker, utc(SESSIONS[4], 9, 20))
    assert runner.reconcile(clock.now).ok
    assert broker.submit_calls == 2
    assert not runner.halted()
    assert "order never reached the broker" in alerts(runner)
    assert "buy 212 AAA" in alerts(runner)


HALF_DAY = date(2027, 11, 26)


def unanswered_exits(daily: Any) -> tuple[SleeveRunner, dict[str, StoredOrder], int]:
    """The daily loss limit trips at 10:00 with two positions, and neither exit reaches the broker."""
    make, clock, broker, _ = daily
    broker.allow_short = True  # a double sale must show
    runner = make()
    runner.startup()
    runner.decide(SESSIONS[2])
    at(clock, broker, utc(SESSIONS[3], 9, 20))
    runner.submit_pending()
    broker.process(closes_on(2))
    broker.last_equity = 200_000
    broker.fail_next = [Failure.TIMEOUT_BEFORE, Failure.TIMEOUT_BEFORE]
    at(clock, broker, utc(SESSIONS[3], 10))
    runner.check_fills()
    assert "daily loss limit" in (runner.halted() or "")
    exits = {o.symbol: o for o in runner.unclear}
    assert set(exits) == {"AAA", "CCC"}
    assert "the fate of the order in AAA is unclear, check Alpaca's website" in alerts(runner)
    at(clock, broker, utc(SESSIONS[3], 10, 5))
    return runner, exits, broker.submit_calls


def settle(runner: SleeveRunner, broker: SimLiveBroker) -> None:
    broker.process(closes_on(2))
    runner.oms.sync()


def test_an_exit_without_an_answer_is_sent_again_despite_the_halt(daily) -> None:  # type: ignore[no-untyped-def]
    _, _, broker, _ = daily
    runner, exits, calls = unanswered_exits(daily)
    runner.reconcile(runner.now())
    assert broker.submit_calls == calls + 2
    assert {o.client_order_id for o in exits.values()} <= set(broker.orders)
    for o in exits.values():  # the first request arrives after all
        with pytest.raises(DuplicateOrderError):
            broker.submit(o.request())
    settle(runner, broker)
    assert broker.quantities == runner.oms.expected_positions() == {}
    assert runner.halted()


@pytest.mark.parametrize("filled", [False, True])
@pytest.mark.parametrize("between", [False, True])
def test_an_exit_that_arrives_late_is_not_doubled(daily, monkeypatch, between: bool, filled: bool) -> None:  # type: ignore[no-untyped-def]
    """Before the lookup, or between the lookup and the second request (then refused as a duplicate)."""
    _, _, broker, _ = daily
    runner, exits, _ = unanswered_exits(daily)
    submit = broker.submit

    def arrive(request: OrderRequest) -> None:
        submit(request)
        if filled:
            broker.fill(request.client_order_id, request.quantity, 40)

    def late(request: OrderRequest) -> BrokerOrder:
        arrive(request)
        view: BrokerOrder = submit(request)
        return view

    if between:
        monkeypatch.setattr(broker, "submit", late)
    else:
        for o in exits.values():
            arrive(o.request())
    runner.oms.sync()
    settle(runner, broker)
    assert len(broker.orders) == 4  # two entries, two exits
    assert broker.quantities == runner.oms.expected_positions() == {}


@pytest.mark.parametrize("left", [0, 100])
def test_an_exit_larger_than_the_position_is_not_sent_again(daily, left: int) -> None:  # type: ignore[no-untyped-def]
    """AAA was sold by hand on the website, all or in part: not even after a resume or by `flatten`."""
    _, _, broker, _ = daily
    runner, exits, calls = unanswered_exits(daily)
    broker.quantities["AAA"] = left
    runner.oms.sync()
    assert broker.submit_calls == calls + 1  # CCC
    assert "more than close" in runner.oms.held_back[exits["AAA"].client_order_id]
    assert runner.flatten("by hand") == 1  # CCC at a new price
    assert [o.symbol for o in runner.unclear] == ["AAA"]
    runner.resume()
    runner.reconcile(runner.now())
    settle(runner, broker)
    assert exits["AAA"].client_order_id not in broker.orders
    assert broker.quantities.get("AAA", 0) == left
    assert "held_order" in (runner.halted() or "")


@pytest.mark.parametrize("ours", [False, True])
def test_other_working_orders_count_against_the_position(daily, ours: bool) -> None:  # type: ignore[no-untyped-def]
    _, clock, broker, _ = daily
    runner, exits, calls = unanswered_exits(daily)
    aaa = exits["AAA"]
    if ours:
        runner.oms.submit(replace(exit_intent(aaa), decision_time=clock.now, reason="other"))
    else:
        broker.submit(replace(aaa.request(), client_order_id="website", quantity=1))
    runner.oms.sync()
    assert broker.submit_calls == calls + 2  # the other order and CCC
    assert aaa.client_order_id in runner.oms.held_back


def exit_intent(o: StoredOrder, quantity: float = 1) -> OrderIntent:
    return OrderIntent(
        o.session, o.decision_time, o.symbol, o.side, quantity, o.kind, o.tif, o.decision_price, o.limit_price
    )


def test_only_orders_of_flatten_are_exempt_from_the_halt(daily) -> None:  # type: ignore[no-untyped-def]
    """A holding-limit exit from before the halt has the same side and may have the same reason."""
    _, clock, broker, _ = daily
    runner, exits, _ = unanswered_exits(daily)
    broker.fail_next = [Failure.TIMEOUT_BEFORE]
    other = runner.oms.submit(replace(exit_intent(exits["AAA"]), decision_time=clock.now, symbol="BBB"))
    broker.quantities["BBB"] = 5
    runner.oms.sync()
    assert other.client_order_id not in broker.orders
    assert set(runner.oms.held_back) == {other.client_order_id}


def test_a_short_position_is_bought_back_once(daily) -> None:  # type: ignore[no-untyped-def]
    make, clock, broker, _ = daily
    runner = make()
    runner.startup()
    at(clock, broker, utc(SESSIONS[3], 10))
    broker.quantities["AAA"], broker.prices["AAA"] = -50, 47
    broker.fail_next = [Failure.TIMEOUT_BEFORE]
    assert runner.flatten("by hand") == 0
    runner.halt("test")
    broker.quantities["AAA"] = -49
    runner.oms.sync()
    assert broker.orders == {}
    broker.quantities["AAA"] = -50
    runner.oms.sync()
    settle(runner, broker)
    assert broker.quantities == {}


def test_a_repeated_flatten_closes_the_rest_under_the_kill_switch(daily) -> None:  # type: ignore[no-untyped-def]
    _, clock, broker, system = daily
    runner, _, calls = unanswered_exits(daily)
    (system.paper.state_dir / "STOP").write_text("")
    runner.reconcile(clock.now)
    assert broker.submit_calls == calls  # the kill switch holds them back, a person doesn't
    broker.fail_next = [Failure.TIMEOUT_BEFORE, Failure.UNAVAILABLE]
    assert runner.flatten("by hand") == 0
    assert len(runner.unclear) == 2
    at(clock, broker, utc(SESSIONS[3], 11))
    assert runner.flatten("by hand") == 2
    assert runner.unclear == []
    assert runner.flatten("by hand") == 0  # again in the same minute: the new exits keep working
    assert len(broker.open_orders()) == 2
    settle(runner, broker)
    assert broker.quantities == runner.oms.expected_positions() == {}


@pytest.mark.parametrize("call", ["get_order", "positions", "open_orders"])
@pytest.mark.parametrize("nth", [1, 2])
def test_a_broker_error_on_the_way_never_doubles_an_exit(daily, monkeypatch, call: str, nth: int) -> None:  # type: ignore[no-untyped-def]
    _, _, broker, _ = daily
    runner, _, _ = unanswered_exits(daily)
    real, seen = getattr(broker, call), []

    def fails(*args):  # type: ignore[no-untyped-def]
        seen.append(args)
        if len(seen) == nth:
            raise BrokerUnavailableError("down")
        return real(*args)

    monkeypatch.setattr(broker, call, fails)
    with pytest.raises(BrokerUnavailableError):
        runner.flatten("by hand")
    runner.oms.sync()
    settle(runner, broker)
    assert broker.quantities == runner.oms.expected_positions() == {}


@pytest.mark.parametrize("failure", [Failure.TIMEOUT_BEFORE, Failure.TIMEOUT_AFTER, Failure.UNAVAILABLE])
def test_a_second_lost_answer_is_followed_up(daily, failure: Failure) -> None:  # type: ignore[no-untyped-def]
    _, _, broker, _ = daily
    runner, _, _ = unanswered_exits(daily)
    broker.fail_next = [failure, failure]
    runner.oms.sync()
    runner.oms.sync()
    settle(runner, broker)
    assert broker.quantities == runner.oms.expected_positions() == {}


@pytest.mark.parametrize(
    ("day", "last", "over"),
    [(SESSIONS[3], (15, 59), (16, 0)), (HALF_DAY, (12, 59), (13, 0)), (date(2027, 1, 9), None, (12, 0))],
)
def test_nothing_is_sent_again_after_the_close(daily, day, last, over) -> None:  # type: ignore[no-untyped-def]
    make, clock, broker, _ = daily
    runner = make()
    runner.startup()
    at(clock, broker, utc(day, 9, 20))
    broker.fail_next = [Failure.TIMEOUT_BEFORE] * 2
    buy = OrderIntent(day, clock.now, "AAA", Side.BUY, 5, LiveOrderKind.LIMIT, LiveTif.DAY, 47.0, 48.0)
    runner.oms.submit(buy)
    at(clock, broker, utc(day, *over))
    report = runner.reconcile(clock.now)
    assert broker.submit_calls == 1
    assert "the session is over" in report.summary()
    if last is not None:
        runner.resume()
        at(clock, broker, utc(day, *last))
        runner.oms.sync()
        assert broker.submit_calls == 2


def two_runners(daily: Any) -> tuple[SleeveRunner, SleeveRunner]:
    """AAA and CCC are held at 10:00. The service's runner, and a second one for what a person types."""
    make, clock, broker, _ = daily
    broker.allow_short = True
    service = make()
    service.startup()
    service.decide(SESSIONS[2])
    at(clock, broker, utc(SESSIONS[3], 9, 20))
    service.submit_pending()
    broker.process(closes_on(2))
    at(clock, broker, utc(SESSIONS[3], 10))
    service.reconcile(clock.now)
    return service, make()


def stop(system: SystemConfig, when: datetime, sleeve: str = "") -> None:
    """`paper halt` at `when` (by the clock that dates the file)."""
    path = system.paper.state_dir / sleeve / "STOP"
    path.write_text("")
    os.utime(path, (when.timestamp(), when.timestamp()))


def working(broker: SimLiveBroker) -> set[str]:
    return {o.symbol for o in broker.open_orders()}


def test_a_halt_leaves_the_exits_of_a_person_working(daily) -> None:  # type: ignore[no-untyped-def]
    _, clock, broker, system = daily
    service, person = two_runners(daily)
    stop(system, clock.now)
    at(clock, broker, utc(SESSIONS[3], 10, 1))
    broker.fail_next = [Failure.TIMEOUT_AFTER, Failure.TIMEOUT_BEFORE]
    assert person.flatten("by hand") == 1
    service.reconcile(clock.now)  # CCC's exit is held back under the STOP file
    assert "held_order" in (service.halted() or "")
    assert working(broker) == {"AAA"}


def test_a_halt_while_an_exit_is_on_its_way_leaves_it_alone(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    _, clock, broker, system = daily
    service, person = two_runners(daily)
    stop(system, clock.now)
    submit = broker.submit

    def slow(request: OrderRequest) -> BrokerOrder:
        if request.symbol == "CCC":  # AAA is working by now
            service.reconcile(clock.now)
        view: BrokerOrder = submit(request)
        return view

    monkeypatch.setattr(broker, "submit", slow)
    assert person.flatten("by hand") == 2
    assert service.halted()
    assert working(broker) == {"AAA", "CCC"}


@pytest.mark.parametrize("sleeve", ["", "xs_reversal_long"])
@pytest.mark.parametrize("restart", [False, True])
def test_the_kill_switch_keeps_exits_made_after_it(daily, sleeve: str, restart: bool) -> None:  # type: ignore[no-untyped-def]
    make, clock, broker, system = daily
    service, person = two_runners(daily)
    stop(system, clock.now, sleeve)
    at(clock, broker, utc(SESSIONS[3], 10, 1))
    assert person.flatten("by hand") == 2
    if restart:
        service = make()
        service.startup()
    assert not service.can_trade()
    assert working(broker) == {"AAA", "CCC"}
    assert "not cancelled: sell 212 AAA, sell 495 CCC" in alerts(service)


@pytest.mark.parametrize(("first", "second"), [("", "xs_reversal_long"), ("xs_reversal_long", ""), ("", "")])
@pytest.mark.parametrize("noted", [False, True])
def test_a_later_halt_cancels_the_exits_too(daily, first: str, second: str, noted: bool) -> None:  # type: ignore[no-untyped-def]
    """Either STOP file, or `paper halt` twice; whether or not the runner had seen the first one."""
    _, clock, broker, system = daily
    service, person = two_runners(daily)
    stop(system, clock.now, first)
    if noted:
        assert not service.can_trade()
    at(clock, broker, utc(SESSIONS[3], 10, 1))
    assert person.flatten("by hand") == 2
    at(clock, broker, utc(SESSIONS[3], 10, 3))
    stop(system, clock.now, second)
    assert not service.can_trade()
    assert working(broker) == set()
    assert "cancelled too: sell 212 AAA, sell 495 CCC" in alerts(service)


def test_removing_the_newer_of_two_stop_files_changes_nothing(daily) -> None:  # type: ignore[no-untyped-def]
    _, clock, _, system = daily
    service, _ = two_runners(daily)
    stop(system, clock.now - timedelta(minutes=5), "xs_reversal_long")
    stop(system, clock.now)
    assert not service.can_trade()
    (system.paper.state_dir / "STOP").unlink()
    assert not service.can_trade()
    assert alerts(service).count("kill switch") == 1


def test_a_second_halt_counts_after_a_file_time_in_the_future(daily) -> None:  # type: ignore[no-untyped-def]
    _, clock, broker, system = daily
    service, person = two_runners(daily)
    stop(system, clock.now + timedelta(hours=1))
    assert not service.can_trade()
    at(clock, broker, utc(SESSIONS[3], 10, 1))
    assert person.flatten("by hand") == 2
    at(clock, broker, utc(SESSIONS[3], 10, 3))
    assert not service.can_trade()  # the same file: nothing new
    assert working(broker) == {"AAA", "CCC"}
    stop(system, clock.now)
    assert not service.can_trade()
    assert working(broker) == set()


@pytest.mark.parametrize(("ahead", "kept"), [(20, True), (40, False)])
def test_the_clocks_of_the_file_and_the_container_may_differ(daily, ahead: int, kept: bool) -> None:  # type: ignore[no-untyped-def]
    """The file seems some seconds newer than the exits: they are kept, the lesser harm."""
    _, clock, broker, system = daily
    service, person = two_runners(daily)
    stop(system, clock.now + timedelta(seconds=ahead))
    assert person.flatten("by hand") == 2
    assert not service.can_trade()
    assert working(broker) == ({"AAA", "CCC"} if kept else set())


def test_flatten_sends_what_an_error_left_unsent_in_the_same_minute(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    _, _, broker, _ = daily
    _, person = two_runners(daily)
    asset = broker.asset

    def down(symbol: str) -> None:
        raise BrokerUnavailableError("down")

    monkeypatch.setattr(broker, "asset", down)
    with pytest.raises(BrokerUnavailableError):
        person.flatten("by hand")
    monkeypatch.setattr(broker, "asset", asset)
    assert person.flatten("by hand") == 2
    assert person.not_closed == []
    settle(person, broker)
    assert broker.quantities == {}


def test_flatten_names_a_position_whose_old_exit_is_slow_to_cancel(daily) -> None:  # type: ignore[no-untyped-def]
    _, clock, broker, _ = daily
    _, person = two_runners(daily)
    person.sleep = lambda seconds: None
    broker.fail_next = [Failure.TIMEOUT_BEFORE]
    assert person.flatten("by hand") == 1
    broker.cancel_delay_polls = 1000
    at(clock, broker, utc(SESSIONS[3], 10, 5))
    assert person.flatten("by hand") == 0
    assert [t.split(":")[0] for t in person.not_closed] == ["AAA", "CCC"]
    assert "cancel" in person.not_closed[0]
    assert "not everything could be closed" in alerts(person)
    broker.cancel_delay_polls = 0


@pytest.mark.parametrize("how", ["veto", "rejected"])
def test_flatten_names_a_position_whose_exit_was_refused(daily, how: str) -> None:  # type: ignore[no-untyped-def]
    _, _, broker, _ = daily
    _, person = two_runners(daily)
    if how == "veto":
        broker.untradable.add("AAA")
    else:
        broker.fail_next = [Failure.REJECT]
    assert person.flatten("by hand") == 1
    [text] = person.not_closed
    assert text.startswith("AAA: 212 shares")
    assert "AAA: 212 shares" in alerts(person)
    assert person.unclear == []


def test_the_check_after_the_open_keeps_the_exits_of_flatten(daily) -> None:  # type: ignore[no-untyped-def]
    service, person = two_runners(daily)
    assert person.flatten("by hand") == 2
    before = {o.client_order_id for o in service.oms.orders(open_only=True)}
    service.check_fills()
    working = {o.client_order_id for o in service.oms.orders(open_only=True)}
    assert len(before) == 2
    assert working == before


def test_an_exit_that_filled_at_once_is_fine(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    _, _, broker, _ = daily
    _, person = two_runners(daily)
    submit = broker.submit

    def fills(request: OrderRequest) -> BrokerOrder:
        submit(request)
        view: BrokerOrder = broker.fill(request.client_order_id, request.quantity, 40)
        return view

    monkeypatch.setattr(broker, "submit", fills)
    assert person.flatten("by hand") == 2
    assert person.not_closed == []


def test_new_exits_count_the_orders_of_the_website(daily) -> None:  # type: ignore[no-untyped-def]
    _, _, broker, _ = daily
    _, person = two_runners(daily)
    limit = (LiveOrderKind.LIMIT, LiveTif.DAY, 47.0)
    broker.submit(OrderRequest("website", "AAA", Side.SELL, 12, *limit))
    assert person.flatten("by hand") == 1  # CCC
    [text] = person.not_closed
    assert text.startswith("AAA: 212 shares")
    assert "other open orders" in text
    broker.cancel("website")
    assert person.flatten("by hand") == 1  # in the same minute
    assert person.not_closed == []


def test_risk_veto_cancels_order(daily) -> None:  # type: ignore[no-untyped-def]
    make, clock, broker, _ = daily
    runner = make()
    runner.startup()
    runner.decide(SESSIONS[2])
    broker.untradable.add("AAA")  # halted overnight
    at(clock, broker, utc(SESSIONS[3], 9, 20))
    assert runner.submit_pending() == 1
    vetoes = runner.oms.events("veto")
    assert [e[2]["rule"] for e in vetoes] == ["not_tradable"]


def test_capacity_vetoes_are_counted_not_alerted(daily, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    # ORB's 11th breakout hits the gross cap every busy day: an alert per order was noise
    make, clock, broker, _ = daily
    runner = make()
    runner.paper = runner.paper.model_copy(update={"quiet_veto_rules": ["not_tradable"]})
    runner.startup()
    runner.decide(SESSIONS[2])
    broker.untradable.add("AAA")
    at(clock, broker, utc(SESSIONS[3], 9, 20))
    assert runner.submit_pending() == 1
    log = tmp_path / "logs" / "alerts.log"
    assert "order vetoed" not in (log.read_text(encoding="utf-8") if log.exists() else "")
    at(clock, broker, utc(SESSIONS[3], 16, 30))
    assert "orders refused by risk checks: 1 not_tradable" in runner.end_of_day(SESSIONS[3]).line()
    runner.close()


def test_refusals_under_the_ban_are_counted_not_alerted(daily) -> None:  # type: ignore[no-untyped-def]
    make, clock, broker, _ = daily
    runner = make()
    runner.risk.no_entries = "the approved cost table is broken"
    runner.startup()
    runner.decide(SESSIONS[2])
    at(clock, broker, utc(SESSIONS[3], 9, 20))
    assert runner.submit_pending() == 0
    assert "order vetoed" not in alerts(runner)
    at(clock, broker, utc(SESSIONS[3], 16, 30))
    assert "orders refused by risk checks: 2 no_entries" in runner.end_of_day(SESSIONS[3]).line()
    runner.close()


def test_rejection_is_alerted(daily) -> None:  # type: ignore[no-untyped-def]
    make, clock, broker, _ = daily
    runner = make()
    runner.startup()
    runner.decide(SESSIONS[2])
    at(clock, broker, utc(SESSIONS[3], 9, 20))
    broker.fail_next = [Failure.REJECT]
    assert runner.submit_pending() == 1
    assert "order rejected" in (runner.paper.logs_dir / "alerts.log").read_text(encoding="utf-8")


def test_daily_loss_limit_flattens_and_halts(daily) -> None:  # type: ignore[no-untyped-def]
    make, clock, broker, _ = daily
    runner = make()
    runner.startup()
    runner.decide(SESSIONS[2])
    at(clock, broker, utc(SESSIONS[3], 9, 20))
    runner.submit_pending()
    broker.process(closes_on(2))
    broker.last_equity = 200_000  # equity is far below yesterday's: the 5% limit trips
    at(clock, broker, utc(SESSIONS[3], 9, 45))
    runner.check_fills()
    assert "daily loss limit" in (runner.halted() or "")
    sells = [o for o in runner.oms.orders(open_only=True) if o.side is Side.SELL]
    assert {o.symbol for o in sells} == {"AAA", "CCC"}
    assert all(o.reason == "strategy" for o in sells)


def test_the_loss_limit_sends_nothing_under_the_kill_switch(daily) -> None:  # type: ignore[no-untyped-def]
    _, clock, broker, system = daily
    service, _ = two_runners(daily)
    broker.last_equity = 200_000
    stop(system, clock.now)
    service.check_fills()
    assert working(broker) == set()
    (system.paper.state_dir / "STOP").unlink()
    service.check_fills()
    assert working(broker) == {"AAA", "CCC"}


def test_holding_limit_forces_exit(daily, xs_run: RunConfig) -> None:  # type: ignore[no-untyped-def]
    make, clock, broker, _ = daily
    runner = make()
    runner.startup()
    runner.decide(SESSIONS[2])
    at(clock, broker, utc(SESSIONS[3], 9, 20))
    runner.submit_pending()
    broker.process(closes_on(2))
    runner.oms.sync()
    runner.pcfg = runner.pcfg.model_copy(update={"max_holding_days": 1})
    step_orders = runner._holding_exits(type("S", (), {"session": SESSIONS[3], "orders": []})())
    assert {(o.symbol, o.reason.value) for o in step_orders} == {
        ("AAA", "forced_holding_limit"),
        ("CCC", "forced_holding_limit"),
    }
    assert runner.opened_sessions() == {"AAA": SESSIONS[3], "CCC": SESSIONS[3]}


def test_a_research_only_hold_is_refused(daily, xs_run: RunConfig, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    _, clock, broker, system = daily
    longer = xs_run.model_copy(update={"portfolio": {**xs_run.portfolio, "max_holding_days": 6}})
    with pytest.raises(ValueError, match="research only"):
        SleeveRunner(
            sleeve_cfg(system, "xs_reversal_long"), longer, system, broker, FakeData(pd.DataFrame(), StrategyEnv(), clock),
            alerter_for(tmp_path, clock), CAL, now=clock,
        )  # fmt: skip


def test_reconcile_mismatch_halts(daily) -> None:  # type: ignore[no-untyped-def]
    make, clock, broker, _ = daily
    runner = make()
    runner.startup()
    broker.submit(OrderRequest("outside", "BBB", Side.BUY, 1, LiveOrderKind.MARKET, LiveTif.DAY))
    report = runner.reconcile(clock.now)
    assert not report.ok
    assert runner.halted()
    runner.halt("again")  # already halted: no second alert
    assert (runner.oms.get_value(HALT_KEY) or "").startswith("reconciliation")


def test_day_report_lines() -> None:
    assert DayReport("x", SESSIONS[0], notes=["broker unavailable"]).line() == "x: broker unavailable"
    assert DayReport("x", SESSIONS[0]).line() == "x: no data"
    r = DayReport("x", SESSIONS[0], equity=1000, day_pnl=-5, fills=0, open_positions=0, notes=["halted"])
    assert r.line() == "x: equity 1,000, day -5, 0 fills, 0 positions\n  - halted"


# ---------------------------------------------------------------- intraday
DAY = date(2027, 1, 5)


@pytest.fixture
def intraday(tmp_path: Path, orb_run: RunConfig):  # type: ignore[no-untyped-def]
    system = system_for(tmp_path)
    closes = [100.0] * 30 + [100.2] * 360  # breakout at bar 30 (10:00)
    bars = minute_frame("SPY", DAY, closes)
    clock = Clock(utc(DAY, 9, 30))
    env = StrategyEnv(symbols=("SPY",), calendar=CAL)
    data = FakeData(bars, env, clock)
    broker = SimLiveBroker(cash=100_000, now=clock.now)
    runner = SleeveRunner(
        sleeve_cfg(system, "orb_probe"),
        orb_run,
        system,
        broker,
        data,
        alerter_for(tmp_path, clock),
        CAL,
        now=clock,
    )
    return runner, clock, broker, closes


def run_minutes(
    runner: SleeveRunner, clock: Clock, broker: SimLiveBroker, closes: list[float], minutes: Iterable[int]
) -> None:
    open_, _ = CAL.open_close(DAY)
    for m in minutes:
        now = (open_ + pd.Timedelta(minutes=m + 1, seconds=10)).to_pydatetime()
        at(clock, broker, now)
        runner.cycle()
        nxt = m + 1 if m + 1 < len(closes) else m
        broker.process({"SPY": closes[nxt]})


@pytest.mark.parametrize(("side", "quantity", "held"), [(Side.BUY, 99, 0), (Side.SELL, 50, 50)])
def test_repeated_intraday_step_keeps_its_own_orders(intraday, side: Side, quantity: int, held: int) -> None:  # type: ignore[no-untyped-def]
    """The same bar is decided again and finds its order working. A second risk check would count it
    twice (99 shares: 19.8% of equity against 11%; the exit: short) and cancel it."""
    runner, clock, broker, _ = intraday
    at(clock, broker, utc(DAY, 10, 1, 10))
    assert runner.startup()
    bar = pd.Timestamp(utc(DAY, 10, 0))
    if held:
        broker.quantities["SPY"], broker.avg_price["SPY"], broker.prices["SPY"] = held, 100.0, 100.2
    order = Order("SPY", side, quantity, OrderType.LIMIT, limit_price=100.0)
    snapshot = pd.DataFrame({"timestamp": [bar]}, index=pd.Index(["SPY"], name="symbol"))
    step = Step(bar, DAY, [order], [], {"SPY": 100.2}, snapshot)
    runner._prices.update(step.prices)
    (sent,) = runner._act(step, clock.now)
    assert sent.state.is_open
    (again,) = runner._act(replace(step, cancels=[sent.client_order_id]), clock.now)
    assert again == sent  # not cancelled, not sent a second time
    assert broker.submit_calls == 1
    assert len(runner.oms.orders()) == 1
    assert not runner.oms.events("veto")


class Predicted(Strategy):
    """The live model's trading rules on given predictions: BBB, then CCC, at 10:00."""

    name = "predicted"
    horizon = "intraday"

    def __init__(self) -> None:
        self.entered: dict[str, pd.Timestamp] = {}

    def prepare(self, bars: pd.DataFrame) -> pd.DataFrame:
        at_ten = bars.index.get_level_values("timestamp") == pd.Timestamp(utc(DAY, 10, 0))
        pred = bars.index.get_level_values("symbol").map({"BBB": 0.02, "CCC": 0.01}).to_numpy(float)
        return pd.DataFrame({"pred": np.where(at_ten, pred, np.nan)}, index=bars.index)

    def on_bar(self, ctx: Context, data: DataView) -> list[Order]:
        return trade_predictions(ctx, data, self.entered, 0.0, 15, 10, 0.03)


def test_broker_error_inside_a_step_keeps_the_entry_times(intraday, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """BBB bought, then a 503 on the second order: the next poll decides the 10:00 bar again and must know
    when BBB was bought, or it sells it at once (no entry time counts as due)."""
    runner, clock, broker, _ = intraday
    monkeypatch.setattr("walkforward.live.runner.build_strategy", lambda *_: Predicted())
    flat = [100.0] * 390
    runner.data.bars = pd.concat([minute_frame(s, DAY, flat) for s in ("BBB", "CCC")]).sort_index()
    at(clock, broker, utc(DAY, 10, 0, 10))
    assert runner.startup()
    runner.cycle()
    asset, asked = broker.asset, []

    def flaky(symbol: str):  # type: ignore[no-untyped-def]
        asked.append(symbol)
        if len(asked) == 2:
            raise BrokerUnavailableError("503")
        return asset(symbol)

    monkeypatch.setattr(broker, "asset", flaky)
    at(clock, broker, utc(DAY, 10, 1, 10))
    runner.cycle()
    assert asked == ["BBB", "CCC"]
    assert "broker error" in alerts(runner)
    broker.process({"BBB": 100.0})
    for minute in (2, 3, 4):
        at(clock, broker, utc(DAY, 10, minute, 10))
        runner.cycle()
        broker.process({"BBB": 100.0})
    sent = [(o.symbol, o.side) for o in runner.oms.orders() if o.state is not OrderState.NEW]
    assert sent == [("BBB", Side.BUY)]
    assert broker.quantities == {"BBB": 30}
    for minute in (15, 16):
        at(clock, broker, utc(DAY, 10, minute, 10))
        runner.cycle()
    exits = [o for o in runner.oms.orders() if o.side is Side.SELL]
    assert [(o.symbol, o.decision_time) for o in exits] == [("BBB", utc(DAY, 10, 15))]  # 15 minutes later


def test_intraday_orb_enters_and_exits_flat(intraday) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, closes = intraday
    at(clock, broker, utc(DAY, 9, 29))
    assert runner.startup()
    run_minutes(runner, clock, broker, closes, range(0, 45))
    fills = runner.oms.fills()
    assert [(f.side, f.symbol) for f in fills] == [(Side.BUY, "SPY")]
    buy = runner.oms.orders()[0]
    assert buy.kind is LiveOrderKind.LIMIT
    assert buy.tif is LiveTif.DAY
    assert buy.limit_price == pytest.approx(100.31)  # 100.2 + 10 bps, rounded up
    assert buy.quantity == 99  # 10% of 100k at 100.2
    # The protective stop at the range low is working at the broker.
    assert any(o.kind is LiveOrderKind.STOP for o in runner.oms.orders(open_only=True))
    # Late in the day: ORB exits 10 minutes before the close.
    run_minutes(runner, clock, broker, closes, range(370, 389))
    assert broker.positions() == {}
    assert runner.oms.orders(open_only=True) == []
    _, close = CAL.open_close(DAY)
    at(clock, broker, (close + pd.Timedelta(minutes=30)).to_pydatetime())
    report = runner.end_of_day(DAY)
    assert report.fills == 2
    assert not report.notes


def test_intraday_flatten_by_clock_and_chase(intraday) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, closes = intraday
    at(clock, broker, utc(DAY, 9, 29))
    runner.startup()
    run_minutes(runner, clock, broker, closes, range(0, 35))
    assert broker.positions()
    # 15:55: the engine-style flatten fires; the exit doesn't fill (price fell through the limit).
    at(clock, broker, utc(DAY, 15, 55, 5))
    runner.cycle()
    exits = [o for o in runner.oms.orders(open_only=True) if o.side is Side.SELL]
    assert len(exits) == 1
    assert exits[0].reason == "forced_intraday_close"
    broker.process({"SPY": 99.0})  # limit 100.49 is above 99: no fill
    assert broker.positions()
    # A minute later the unfilled exit is cancelled and re-sent at the new price.
    broker.prices["SPY"] = 99.0
    at(clock, broker, utc(DAY, 15, 56, 5))
    runner.cycle()
    exits = [o for o in runner.oms.orders(open_only=True) if o.side is Side.SELL]
    assert len(exits) == 1
    broker.process({"SPY": 99.0})
    assert broker.positions() == {}


@pytest.mark.parametrize(("session", "hour"), [(DAY, 15), (date(2026, 12, 24), 12)])  # 13:00: a half day
def test_polls_at_their_second_flatten_before_the_close(intraday, session: date, hour: int) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, _ = intraday
    closes = [100.0] * 30 + [100.2] * 360
    runner.data.bars = minute_frame("SPY", session, closes)
    second = runner.paper.poll_second
    at(clock, broker, utc(session, 9, 29))
    assert runner.startup()
    for minute in (0, 1, 2):  # the breakout bar of 10:00 is decided at 10:01
        at(clock, broker, utc(session, 10, minute, second))
        runner.cycle()
        broker.process({"SPY": 100.2})
    assert broker.positions()
    at(clock, broker, utc(session, hour, 53, second))
    runner.cycle()  # up to here the strategy decides, not the clock
    assert runner.oms.events("flatten") == []
    at(clock, broker, utc(session, hour, 54, second))
    runner.cycle()
    [first] = [o for o in runner.oms.orders(open_only=True) if o.side is Side.SELL]
    assert first.reason == "forced_intraday_close"
    # Not filled: the next poll replaces it, with a new order for the new minute.
    at(clock, broker, utc(session, hour, 55, second))
    runner.cycle()
    [exit_] = runner.oms.orders(open_only=True)
    assert exit_.client_order_id != first.client_order_id
    broker.process({"SPY": 100.2})
    assert broker.positions() == {}


def test_intraday_not_flat_at_close_alerts(intraday) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, closes = intraday
    at(clock, broker, utc(DAY, 9, 29))
    runner.startup()
    run_minutes(runner, clock, broker, closes, range(0, 35))
    _, close = CAL.open_close(DAY)
    at(clock, broker, (close + pd.Timedelta(minutes=30)).to_pydatetime())
    runner.cycle()  # after the close: nothing to do
    report = runner.end_of_day(DAY)
    assert any("NOT FLAT" in n for n in report.notes)


@pytest.mark.parametrize("price", [95.0, 100.2, 105.0])
def test_positions_left_over_a_close_are_sold_at_the_next_open(intraday, price: float) -> None:  # type: ignore[no-untyped-def]
    """The computer slept over the close: the old day's bars must not price the exit (after a gap down it
    would never fill), and the exit follows the price every minute."""
    runner, clock, broker, closes = intraday
    after = CAL.next_session(DAY)
    runner.data.bars = pd.concat([runner.data.bars, minute_frame("SPY", after, [price] * 390)]).sort_index()
    at(clock, broker, utc(DAY, 9, 29))
    assert runner.startup()
    run_minutes(runner, clock, broker, closes, range(0, 60))
    assert broker.quantities == {"SPY": 99}
    broker.expire_open()  # the protective stop was for the day
    known = len(runner.oms.orders())
    broker.prices["SPY"] = price
    for minute in (30, 31):  # not filled at first: priced anew a minute later
        at(clock, broker, utc(after, 9, minute, 8))
        runner.cycle()
        [exit_] = runner.oms.orders(open_only=True)
        assert (exit_.side, exit_.quantity, exit_.reason) == (Side.SELL, 99, "forced_intraday_close")
        assert exit_.limit_price == pytest.approx(price * 0.999, abs=0.01)
    assert len(runner.oms.orders()) == known + 2
    broker.process({"SPY": price})
    assert broker.positions() == {}
    assert alerts(runner).count("held over a close") == 1
    at(clock, broker, utc(after, 9, 32, 8))
    runner.cycle()  # the sleeve goes on as usual
    assert runner._latest_bar() == pd.Timestamp(utc(after, 9, 31))
    assert len(runner.oms.orders()) == known + 2


@pytest.fixture
def held_over(intraday):  # type: ignore[no-untyped-def]
    """99 SPY bought on DAY and still held at 09:30 of the next session, with DAY's stop still working."""
    runner, clock, broker, closes = intraday
    after = CAL.next_session(DAY)
    runner.data.bars = pd.concat([runner.data.bars, minute_frame("SPY", after, [100.2] * 390)]).sort_index()
    at(clock, broker, utc(DAY, 9, 29))
    assert runner.startup()
    run_minutes(runner, clock, broker, closes, range(0, 60))
    assert broker.quantities == {"SPY": 99}
    broker.prices["SPY"] = 100.2

    def poll(minute: int) -> list[StoredOrder]:
        at(clock, broker, utc(after, 9, minute, 8))
        runner.cycle()
        working: list[StoredOrder] = runner.oms.orders(open_only=True)
        return working

    return runner, broker, poll


def test_a_partly_filled_exit_of_a_held_over_position_is_finished(held_over) -> None:  # type: ignore[no-untyped-def]
    runner, broker, poll = held_over
    broker.expire_open()
    [first] = poll(30)
    broker.fill(first.client_order_id, 40, 100.2)
    [rest] = poll(31)
    assert (rest.side, rest.quantity) == (Side.SELL, 59)
    broker.fill(rest.client_order_id, 59, 100.2)
    assert poll(32) == []
    assert broker.quantities == {}
    assert runner.halted() is None
    assert sum(f.quantity for f in runner.oms.fills() if f.side is Side.SELL) == 99


def test_a_stop_still_working_is_cancelled_before_a_held_over_position_is_sold(held_over) -> None:  # type: ignore[no-untyped-def]
    runner, broker, poll = held_over
    broker.hold_for_orders = True  # the broker refuses to sell shares that the stop still holds
    broker.cancel_delay_polls = 2
    [stop] = [o for o in broker.open_orders() if o.side is Side.SELL]
    [exit_] = poll(30)
    assert runner.oms.get(stop.client_order_id).state is OrderState.CANCELLED
    assert [o.client_order_id for o in broker.open_orders()] == [exit_.client_order_id]
    assert (exit_.kind, exit_.quantity) == (LiveOrderKind.LIMIT, 99)
    broker.process({"SPY": 100.2})
    broker.process({"SPY": 50.0})  # far below the stop: nothing left to sell
    assert poll(31) == []
    assert broker.quantities == {}
    assert runner.halted() is None


def test_an_untradable_held_over_position_waits_without_a_halt(held_over) -> None:  # type: ignore[no-untyped-def]
    runner, broker, poll = held_over
    broker.expire_open()
    broker.untradable.add("SPY")
    for minute in (30, 31, 32):
        assert poll(minute) == []
    assert runner.halted() is None
    text = alerts(runner)
    assert text.count("not everything could be closed") == 1
    assert text.count("held over a close") == 1
    broker.untradable.clear()
    [exit_] = poll(33)  # tradable again: sold by the next poll
    broker.process({"SPY": 100.2})
    assert exit_.quantity == 99
    assert broker.quantities == {}


def test_a_rest_within_the_reconciliation_tolerance_is_no_position(held_over, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Such a rest of yesterday's position must neither stop the sleeve nor date today's purchase back."""
    runner, _, _ = held_over
    [bought] = runner.oms.fills()
    after = CAL.next_session(DAY)
    sold = replace(bought, side=Side.SELL, quantity=99 - 5e-7)
    monkeypatch.setattr(runner.oms, "fills", lambda: [bought, sold])
    assert runner.opened_sessions() == {}
    again = replace(bought, client_order_id="today", at=utc(after, 10, 1))
    monkeypatch.setattr(runner.oms, "fills", lambda: [bought, sold, again])
    assert runner.opened_sessions() == {"SPY": after}


def test_a_fill_noticed_after_the_night_belongs_to_the_session_of_its_order(held_over) -> None:  # type: ignore[no-untyped-def]
    """The broker's fill time was unusable, so the fill carries the time of the wake-up."""
    runner, broker, poll = held_over
    broker.expire_open()
    after = CAL.next_session(DAY)
    with runner.oms._tx() as db:
        db.execute("UPDATE fills SET at = ?", (utc(after, 9, 30).isoformat(),))
    assert runner.opened_sessions() == {"SPY": DAY}
    [exit_] = poll(30)
    assert (exit_.side, exit_.quantity) == (Side.SELL, 99)


def test_a_large_gap_trips_the_loss_limit_and_one_exit_stays(held_over) -> None:  # type: ignore[no-untyped-def]
    """The runbook's case for `paper flatten`: a halted sleeve doesn't price its exit anew."""
    runner, broker, poll = held_over
    broker.expire_open()
    broker.prices["SPY"] = 60.0  # 4% of the account
    [exit_] = poll(30)
    assert "daily loss limit" in runner.halted()
    broker.prices["SPY"] = 55.0
    assert poll(31) == [exit_]
    assert runner.flatten("flattened by hand") == 1
    broker.process({"SPY": 55.0})
    assert broker.quantities == {}


def test_positions_left_over_a_close_stay_under_the_kill_switch(intraday) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, closes = intraday
    at(clock, broker, utc(DAY, 9, 29))
    assert runner.startup()
    run_minutes(runner, clock, broker, closes, range(0, 60))
    broker.expire_open()
    runner.paper.state_dir.mkdir(parents=True, exist_ok=True)
    (runner.paper.state_dir / "STOP").touch()
    at(clock, broker, utc(CAL.next_session(DAY), 9, 30, 8))
    runner.cycle()
    assert broker.quantities == {"SPY": 99}
    assert runner.oms.orders(open_only=True) == []


def test_intraday_stale_bars_block_entries(intraday) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, closes = intraday
    at(clock, broker, utc(DAY, 9, 29))
    runner.startup()
    run_minutes(runner, clock, broker, closes, range(0, 25))
    # The runner was down from 09:55 to 10:30: the 10:00 breakout bar is now old news.
    run_minutes(runner, clock, broker, closes, [60])
    assert runner.oms.fills() == []
    assert runner.oms.events("stale_bar")


def test_intraday_stale_feed_alerts(intraday) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, closes = intraday
    at(clock, broker, utc(DAY, 9, 29))
    runner.startup()
    data = runner.data
    assert isinstance(data, FakeData)
    data.bars = data.bars.iloc[:5]  # the feed stops after 09:34
    run_minutes(runner, clock, broker, closes, range(0, 12))
    assert "stale data" in (runner.paper.logs_dir / "alerts.log").read_text(encoding="utf-8")


def test_intraday_outside_hours_and_holidays(intraday) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, _ = intraday
    at(clock, broker, utc(date(2027, 1, 1), 11, 0))
    runner.cycle()
    at(clock, broker, utc(DAY, 8, 0))
    runner.cycle()
    assert runner.oms.events("decision") == []


def test_intraday_broker_error_is_alerted(intraday) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, _ = intraday
    at(clock, broker, utc(DAY, 9, 29))
    runner.startup()
    from walkforward.live.brokers.base import BrokerUnavailableError

    def boom() -> None:
        raise BrokerUnavailableError("api down")

    setattr(runner.oms, "sync", boom)  # noqa: B010
    at(clock, broker, utc(DAY, 10, 0, 10))
    runner.cycle()
    assert "broker error" in (runner.paper.logs_dir / "alerts.log").read_text(encoding="utf-8")


def test_intraday_exit_waits_for_the_stop_cancel(intraday) -> None:  # type: ignore[no-untyped-def]
    """Alpaca cancels asynchronously, and an open stop holds the shares: the exit must wait for it."""
    runner, clock, broker, closes = intraday
    broker.hold_for_orders = True
    broker.cancel_delay_polls = 2  # pending_cancel for two reads
    naps: list[float] = []
    runner.sleep = naps.append
    at(clock, broker, utc(DAY, 9, 29))
    runner.startup()
    run_minutes(runner, clock, broker, closes, range(0, 45))
    assert any(o.kind is LiveOrderKind.STOP for o in runner.oms.orders(open_only=True))
    run_minutes(runner, clock, broker, closes, range(370, 389))  # strategy exit at 15:50
    assert broker.positions() == {}
    assert not [o for o in runner.oms.orders() if o.state is OrderState.REJECTED]
    assert naps  # it waited for the cancel
    assert not runner.oms.events("cancel_unconfirmed")
    assert not runner.oms.events("veto")  # without the wait: "would go short" (stop + exit both open)
    exit_ = next(o for o in runner.oms.orders() if o.side is Side.SELL and o.kind is LiveOrderKind.LIMIT)
    assert exit_.state is OrderState.FILLED
    assert exit_.decision_time == utc(DAY, 15, 50)  # first try, not a minute late


def test_intraday_unconfirmed_cancel_retries_next_bar(intraday) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, closes = intraday
    broker.hold_for_orders = True
    broker.cancel_delay_polls = 1_000  # the cancel stays pending past the wait
    runner.sleep = lambda s: None
    at(clock, broker, utc(DAY, 9, 29))
    runner.startup()
    run_minutes(runner, clock, broker, closes, range(0, 45))
    run_minutes(runner, clock, broker, closes, range(380, 381))  # 15:50: strategy exit
    assert runner.oms.events("cancel_unconfirmed")
    assert broker.positions()  # no exit sent, and nothing rejected or vetoed
    assert not [o for o in runner.oms.orders() if o.state is OrderState.REJECTED]
    assert not runner.oms.events("veto")
    for o in broker.orders.values():  # the broker finally cancels
        o.cancel_polls = 1
    broker.cancel_delay_polls = 0
    run_minutes(runner, clock, broker, closes, range(381, 389))
    assert broker.positions() == {}
    assert not [o for o in runner.oms.orders() if o.state is OrderState.REJECTED]


def test_poll_minutes_steps_only_on_the_decision_grid(intraday) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, closes = intraday
    runner.cfg = runner.cfg.model_copy(update={"poll_minutes": 15})
    open_, _ = CAL.open_close(DAY)
    due = [
        m
        for m in range(0, 61)
        if runner._poll_due((open_ + pd.Timedelta(minutes=m, seconds=30)).to_pydatetime(), open_)
    ]
    assert due == [0, 1, 15, 16, 30, 31, 45, 46, 60]
    at(clock, broker, utc(DAY, 9, 29))
    runner.startup()
    run_minutes(runner, clock, broker, closes, range(0, 10))  # 09:31-09:40: only the first two minutes step
    assert runner._latest_bar() == pd.Timestamp(utc(DAY, 9, 30))
    assert not any("stale" in line for line in alerts_text(runner))  # no stale alarm between polls
    run_minutes(runner, clock, broker, closes, range(14, 15))  # 09:45: due again, catches up every bar
    assert runner._latest_bar() == pd.Timestamp(utc(DAY, 9, 44))
    runner.cfg = runner.cfg.model_copy(update={"poll_minutes": 1})
    assert runner._poll_due(utc(DAY, 10, 7, 30), open_)


def alerts_text(runner: SleeveRunner) -> list[str]:
    path = runner.paper.logs_dir / "alerts.log"
    return path.read_text(encoding="utf-8").splitlines() if path.exists() else []
