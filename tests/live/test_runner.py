"""Live runner with a simulated broker: daily and intraday sleeves, guards, recovery (SPEC §13)."""

from __future__ import annotations

import json
import math
import os
import sqlite3
from collections.abc import Iterable
from contextlib import suppress
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pandas as pd
import pytest

from tests.live.conftest import CAL, Clock, FakeData, alerter_for, daily_frame, minute_frame, system_for, utc
from walkforward.config import BuyAfterSells, LiveOrderType, RunConfig, SystemConfig
from walkforward.engine.dataview import DataView
from walkforward.engine.orders import Order, OrderType, Side
from walkforward.live import correct
from walkforward.live.brokers.base import (
    BrokerOrder,
    BrokerPosition,
    BrokerTimeoutError,
    BrokerUnavailableError,
    DuplicateOrderError,
    LiveOrderKind,
    LiveTif,
    OrderRequest,
    OrderState,
)
from walkforward.live.brokers.sim import Failure, SimLiveBroker
from walkforward.live.correct import by_hand, show, write
from walkforward.live.driver import Step
from walkforward.live.oms import OrderIntent, StoredOrder
from walkforward.live.runner import (
    DUST_KEY,
    HALT_KEY,
    LAST_TICK_KEY,
    LOSS_KEY,
    NOT_WORKING,
    DayReport,
    SleeveRunner,
    _shows_split,
    open_fills,
)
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


def test_a_strategy_that_opens_nothing_is_told_once_a_session(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    exits: Decision = [Order("AAA", Side.SELL, 212)]
    runner, clock, broker, script = holding(daily, monkeypatch, {SESSIONS[3]: exits})
    title = "the strategy opens nothing"
    assert critical(runner, title) == []
    script.problem = "model x: other values"
    assert evening(runner, clock, broker, 3) == 1  # its exits go out all the same
    runner._steps(SESSIONS[3], clock())  # as the next poll of an intraday sleeve
    assert critical(runner, title) == ["model x: other values"]

    def locked(*_: object) -> None:
        raise OSError("locked")

    monkeypatch.setattr(runner.alerter, "critical", locked)
    morning(runner, clock, broker, 4)
    evening(runner, clock, broker, 4)  # an alert that fails stops nothing
    runner.close()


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


def at_the_open(daily, monkeypatch, orders: Decision = TWO_ORDERS):  # type: ignore[no-untyped-def]
    """09:20 of session 4, with the orders of the evening before stored."""
    runner, clock, broker, _ = holding(daily, monkeypatch, {SESSIONS[3]: orders})
    evening(runner, clock, broker, 3)
    at(clock, broker, utc(SESSIONS[4], 9, 20))
    return runner, clock, broker


def states(runner: SleeveRunner) -> dict[str, OrderState]:
    return {o.symbol: o.state for o in runner.oms.orders(session=SESSIONS[3])}


def lost(broker: SimLiveBroker, monkeypatch, *, arrives: bool) -> None:  # type: ignore[no-untyped-def]
    """The next order's answer is lost, and so is the network right after it."""
    submit = broker.submit

    def answer_lost(request: OrderRequest) -> BrokerOrder:
        if arrives:
            submit(request)
        monkeypatch.setattr(broker, "get_order", down)
        raise BrokerTimeoutError("read timed out")

    monkeypatch.setattr(broker, "submit", answer_lost)


def down(*_: object) -> Any:
    raise BrokerUnavailableError("no network")


@pytest.mark.parametrize("arrives", [True, False])
def test_a_lost_answer_is_looked_up_before_the_order_is_sent_again(daily, monkeypatch, arrives: bool) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker = at_the_open(daily, monkeypatch)
    calls = broker.submit_calls
    with monkeypatch.context() as m:
        lost(broker, m, arrives=arrives)
        with pytest.raises(BrokerUnavailableError):
            runner.submit_pending()
    assert states(runner) == {"AAA": OrderState.SUBMITTED, "BBB": OrderState.NEW}
    assert broker.submit_calls == calls + arrives
    at(clock, broker, utc(SESSIONS[4], 9, 21))
    assert runner.submit_pending(again=True) == (1 if arrives else 2)
    assert runner.unfinished is None
    assert states(runner) == dict.fromkeys(("AAA", "BBB"), OrderState.ACCEPTED)
    assert broker.submit_calls == calls + 2  # one each
    assert len(broker.open_orders()) == 2
    assert runner.submit_pending(again=True) == 0
    broker.process(closes_on(3))
    assert broker.quantities == {"CCC": 495, "BBB": 5}
    runner.close()


@pytest.mark.parametrize("what", ["split", "price", "stop", "halt"])
def test_an_order_without_an_answer_gets_every_check_again(daily, monkeypatch, what: str) -> None:  # type: ignore[no-untyped-def]
    """Known to be on nobody's desk: it isn't sent again now, nor after the open."""
    runner, clock, broker = at_the_open(daily, monkeypatch, [Order("BBB", Side.BUY, 5)])
    broker.fail_next = [Failure.TIMEOUT_BEFORE]
    assert runner.submit_pending() == 0
    assert "BBB" in (runner.unfinished or "")
    calls = broker.submit_calls
    at(clock, broker, utc(SESSIONS[4], 9, 21))
    if what == "split":
        runner.data.actions = [split("BBB", SESSIONS[4], 0.1)]
    elif what == "price":
        runner._prices["BBB"] = 60.0
    elif what == "stop":
        (runner.paper.state_dir / "STOP").write_text("")
    else:
        runner.halt("test")
    assert runner.submit_pending(again=True) == 0
    assert runner.unfinished is None
    if what == "split":
        assert "buy 5 BBB" in critical(runner, "order not sent: split or new symbol")[0]
    if what in ("split", "price"):
        assert runner.halted() is None
        runner.data.actions = []
        assert runner.submit_pending(again=True) == 0
        again = SleeveRunner(
            runner.cfg, runner.run, runner.system, broker, runner.data, runner.alerter, CAL, now=clock
        )  # the refusal survives a restart
        assert again.startup()
        at(clock, broker, utc(SESSIONS[4], 9, 31))
        again.check(clock.now)
        assert again.halted() is None
        again.close()
    at(clock, broker, utc(SESSIONS[4], 9, 45))
    runner.check_fills()
    assert broker.submit_calls == calls
    assert broker.open_orders() == []
    runner.close()


def test_a_refused_order_that_did_arrive_is_cancelled(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, _, broker = at_the_open(daily, monkeypatch, [Order("BBB", Side.BUY, 5)])
    broker.fail_next = [Failure.TIMEOUT_BEFORE]
    runner.submit_pending()
    [order] = runner.oms.orders(session=SESSIONS[3])
    runner.data.actions = [split("BBB", SESSIONS[4], 0.1)]
    real, looks = broker.get_order, []

    def late(cid: str) -> BrokerOrder | None:  # it shows up between two looks
        looks.append(cid)
        if len(looks) == 2:
            broker.submit(order.request())
        found: BrokerOrder | None = real(cid)
        return found

    monkeypatch.setattr(broker, "get_order", late)
    runner.submit_pending(again=True)
    assert broker.open_orders() == []
    assert states(runner) == {"BBB": OrderState.CANCELLED}
    runner.close()


def test_without_a_connection_the_rest_waits_for_the_next_try(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Each further order could hold up every other job for 15 seconds."""
    runner, _, broker = at_the_open(daily, monkeypatch)
    calls = broker.submit_calls
    broker.fail_next = [Failure.UNAVAILABLE]
    assert runner.submit_pending() == 0
    assert broker.submit_calls == calls + 1
    assert states(runner) == {"AAA": OrderState.SUBMITTED, "BBB": OrderState.NEW}
    assert runner.submit_pending(again=True) == 2
    runner.close()


def test_one_order_without_an_answer_does_not_stop_the_others(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker = at_the_open(daily, monkeypatch)
    broker.fail_next = [Failure.TIMEOUT_BEFORE]
    assert runner.submit_pending() == 1
    assert states(runner) == {"AAA": OrderState.SUBMITTED, "BBB": OrderState.ACCEPTED}
    assert "AAA" in (runner.unfinished or "")
    at(clock, broker, utc(SESSIONS[4], 9, 26))
    broker.fail_next = [Failure.TIMEOUT_BEFORE]
    assert runner.submit_pending(again=True) == 0
    at(clock, broker, utc(SESSIONS[4], 9, 31))
    runner.check(clock.now)  # as before: after the open the check sends it once more
    assert states(runner)["AAA"] is OrderState.ACCEPTED
    runner.close()


def test_unanswered_orders_do_not_hold_up_the_open(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker = at_the_open(daily, monkeypatch)

    def slow(request: OrderRequest) -> BrokerOrder:
        at(clock, broker, utc(SESSIONS[4], 9, 27, 5))
        raise BrokerTimeoutError("read timed out")

    monkeypatch.setattr(broker, "submit", slow)
    assert runner.submit_pending() == 0
    assert states(runner) == {"AAA": OrderState.SUBMITTED, "BBB": OrderState.NEW}
    runner.close()


def test_a_later_try_sends_nothing_from_0927(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Its checks began in time, but the answers took too long."""
    runner, clock, broker = at_the_open(daily, monkeypatch)
    calls = broker.submit_calls
    account = broker.account

    def slow() -> Any:
        at(clock, broker, utc(SESSIONS[4], 9, 27))
        return account()

    monkeypatch.setattr(broker, "account", slow)
    assert runner.submit_pending(again=True) == 0
    assert "09:27" in (runner.unfinished or "")
    assert broker.submit_calls == calls
    assert set(states(runner).values()) == {OrderState.NEW}
    assert critical(runner, "") == []
    runner.close()


@pytest.mark.parametrize("sent", [0, 1])
def test_the_split_alert_tells_only_what_happened(daily, monkeypatch, sent: int) -> None:  # type: ignore[no-untyped-def]
    """'All orders go out unchecked' is wrong if none did."""
    runner, _, broker = at_the_open(daily, monkeypatch)
    runner.data.actions_fail = TimeoutError("no answer")
    submit, calls = broker.submit, []

    def breaks(request: OrderRequest) -> BrokerOrder:
        calls.append(request)
        if len(calls) > sent:
            raise BrokerUnavailableError("no network")
        view: BrokerOrder = submit(request)
        return view

    with monkeypatch.context() as m:
        m.setattr(broker, "submit", breaks)
        assert runner.submit_pending() == sent
    assert len(critical(runner, "split check failed")) == sent
    runner.data.actions_fail = None
    assert runner.submit_pending(again=True) == 2 - sent
    runner.close()


def test_a_stopped_order_is_told_although_the_try_failed(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """It is cancelled: no later try would name it."""
    runner, _, broker = at_the_open(daily, monkeypatch)
    runner.data.actions = [split("BBB", SESSIONS[4], 0.1)]
    broker.fail_next = [Failure.UNAVAILABLE]
    assert runner.submit_pending() == 0
    assert len(critical(runner, "order not sent: split or new symbol")) == 1
    assert runner.submit_pending(again=True) == 1
    assert len(critical(runner, "order not sent: split or new symbol")) == 1
    runner.close()


def test_a_split_order_that_could_not_be_cancelled_waits_for_tomorrow(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Also if the next try gets no answer about splits, when everything else goes out unchecked."""
    runner, _, broker = at_the_open(daily, monkeypatch)
    runner.data.actions = [split("BBB", SESSIONS[4], 0.1)]
    broker.fail_next = [Failure.UNAVAILABLE]

    def locked(*_: object) -> None:
        raise sqlite3.OperationalError("database is locked")

    with monkeypatch.context() as m:
        m.setattr(runner.oms, "cancel", locked)
        runner.submit_pending()
    runner.data.actions_fail = TimeoutError("no answer")
    assert runner.submit_pending(again=True) == 1
    assert states(runner) == {"AAA": OrderState.ACCEPTED, "BBB": OrderState.NEW}
    runner.close()


def refused(daily, monkeypatch) -> Any:  # type: ignore[no-untyped-def]
    """09:21: an order without an answer, unknown to the broker, has been refused by the split check."""
    runner, clock, broker = at_the_open(daily, monkeypatch, [Order("BBB", Side.BUY, 5)])
    broker.fail_next = [Failure.TIMEOUT_BEFORE]
    runner.submit_pending()
    [order] = runner.oms.orders(session=SESSIONS[3])
    at(clock, broker, utc(SESSIONS[4], 9, 21))
    runner.data.actions = [split("BBB", SESSIONS[4], 0.1)]
    assert runner.submit_pending(again=True) == 0
    assert states(runner) == {"BBB": OrderState.SUBMITTED}
    return runner, clock, broker, order


@pytest.mark.parametrize("restart", [False, True])
def test_a_refused_order_that_arrives_late_is_cancelled(daily, monkeypatch, restart: bool) -> None:  # type: ignore[no-untyped-def]
    """Within a minute, so before the open."""
    runner, clock, broker, order = refused(daily, monkeypatch)
    broker.submit(order.request())
    at(clock, broker, utc(SESSIONS[4], 9, 22))
    if restart:
        runner.close()
        runner = daily[0]()
        assert runner.startup()
    else:
        runner.watch(clock.now)
    assert broker.open_orders() == []
    assert states(runner) == {"BBB": OrderState.CANCELLED}
    assert critical(runner, "refused order") == []
    runner.close()


@pytest.mark.parametrize("filled", [3, 5])
def test_a_refused_order_that_has_filled_is_named(daily, monkeypatch, filled: int) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, order = refused(daily, monkeypatch)
    broker.submit(order.request())
    broker.fill(order.client_order_id, filled, 82.0)
    at(clock, broker, utc(SESSIONS[4], 9, 36))
    for _ in range(2):  # told once
        runner.check(clock.now)
    [text] = critical(runner, "refused order was filled")
    assert f"buy 5 BBB: {filled} shares" in text
    assert ("Any rest is being cancelled" in text) == (filled < 5)
    assert broker.open_orders() == []
    assert states(runner) == {"BBB": OrderState.CANCELLED if filled < 5 else OrderState.FILLED}
    assert runner.halted() is None
    runner.close()


def test_a_refused_order_whose_cancel_fails_is_cancelled_a_minute_later(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, order = refused(daily, monkeypatch)
    broker.submit(order.request())
    with monkeypatch.context() as m:
        m.setattr(broker, "cancel", down)
        runner.watch(clock.now)
    assert len(critical(runner, "cancel failed")) == 1
    assert len(broker.open_orders()) == 1
    with monkeypatch.context() as m:
        m.setattr(broker, "get_order", down)
        runner.watch(clock.now)  # not even an answer: looked for again, no alert every minute
    assert len(critical(runner, "")) == 2  # the split and the failed cancel
    runner.watch(clock.now)
    assert broker.open_orders() == []
    runner.close()


@pytest.mark.parametrize("restart", [False, True])
def test_a_cancel_that_keeps_failing_is_told_once_an_order(daily, monkeypatch, restart: bool) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, order = refused(daily, monkeypatch)
    broker.submit(order.request())
    tries: list[str] = []

    def fails(broker_id: str) -> Any:
        tries.append(broker_id)
        return down()

    with monkeypatch.context() as m:
        m.setattr(broker, "cancel", fails)
        runner.watch(clock.now)
        if restart:
            runner.close()
            runner = daily[0]()
            runner.startup()
        runner.watch(clock.now)
        runner.watch(clock.now)
    assert len(tries) >= 3
    assert len(critical(runner, "cancel failed")) == 1
    runner.watch(clock.now)
    assert broker.open_orders() == []
    runner.close()


def test_an_error_in_the_search_for_refused_orders_does_not_skip_the_stop_file(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """It is not hidden either: the scheduler alerts it."""
    runner, clock, *_ = refused(daily, monkeypatch)
    (runner.paper.state_dir / "STOP").write_text("")

    def locked() -> None:
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(runner.oms, "cancel_refused", locked)
    with pytest.raises(sqlite3.OperationalError, match="locked"):
        runner.watch(clock.now)
    assert len(critical(runner, "kill switch")) == 1
    runner.close()


def test_a_later_try_stops_at_0927_between_two_orders(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker = at_the_open(daily, monkeypatch)
    submit = broker.submit

    def slow(request: OrderRequest) -> BrokerOrder:
        at(clock, broker, utc(SESSIONS[4], 9, 27, 5))
        view: BrokerOrder = submit(request)
        return view

    monkeypatch.setattr(broker, "submit", slow)
    at(clock, broker, utc(SESSIONS[4], 9, 26, 30))
    assert runner.submit_pending(again=True) == 1
    assert states(runner) == {"AAA": OrderState.ACCEPTED, "BBB": OrderState.NEW}
    assert "09:27" in (runner.unfinished or "")
    runner.close()


def test_the_first_check_after_an_unfinished_try_does_not_wait(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, _, broker = at_the_open(daily, monkeypatch)
    broker.fail_next = [Failure.TIMEOUT_BEFORE]
    runner.submit_pending()
    assert runner._last_reconcile is None
    runner.submit_pending(again=True)
    assert runner.unfinished is None
    assert runner._last_reconcile == runner.now()
    runner.close()


def test_a_veto_is_told_even_if_the_cancel_fails(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, _, broker = at_the_open(daily, monkeypatch, [Order("BBB", Side.BUY, 5)])
    broker.untradable.add("BBB")

    def locked(*_: object) -> None:
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(runner.oms, "cancel", locked)
    with pytest.raises(sqlite3.OperationalError):
        runner.submit_pending()
    assert "order vetoed" in alerts(runner)
    runner.close()


def test_a_resent_order_counts_once_for_the_limits(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Neither its own value nor the orders per minute twice."""
    runner, _, broker = at_the_open(daily, monkeypatch, [Order("BBB", Side.BUY, 100)])
    account = broker.account
    monkeypatch.setattr(broker, "account", lambda: replace(account(), buying_power=100 * 82 * 1.5))
    broker.fail_next = [Failure.TIMEOUT_BEFORE]
    runner.submit_pending()
    sent = len(runner.risk._sent)
    assert runner.submit_pending(again=True) == 1
    assert len(runner.risk._sent) == sent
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
    assert runner.clock_drift is None  # the halt has its own alert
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


@pytest.mark.parametrize(("ahead", "ok"), [(5.0, True), (-5.0, True), (5.1, False), (-5.1, False)])
def test_the_clock_halts_only_beyond_its_limit(daily, ahead: float, ok: bool) -> None:  # type: ignore[no-untyped-def]
    make, clock, broker, _ = daily
    broker.now = clock.now - timedelta(seconds=ahead)
    runner = make()
    assert runner.startup() is ok
    assert (runner.halted() is None) is ok
    assert runner.clock_drift == (ahead if ok else None)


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
    assert broker.submit_calls == calls  # before the open only after the checks
    assert again.submit_pending() == 2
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
    at(clock, broker, utc(SESSIONS[3], 9, 31))  # before the open they wait for the checks
    again.oms.sync()
    assert broker.submit_calls == calls  # and after it, too
    again.check(clock.now)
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
    order = runner.oms.submit(
        OrderIntent(SESSIONS[3], clock.now, "AAA", side, 5, LiveOrderKind.LIMIT, LiveTif.DAY, 47.0, 47.0)
    )
    runner._mark_flattened(order)  # an ordinary one is given up at the fill check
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
    runner.watch(clock.now)  # the next minute's look confirms it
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
    assert runner.flatten("by hand", by_hand=True) == 1  # CCC at a new price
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


def test_a_short_position_is_bought_back_once(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    make, clock, broker, _ = daily
    runner = make()
    runner.startup()
    at(clock, broker, utc(SESSIONS[3], 10))
    broker.quantities["AAA"], broker.prices["AAA"] = -50, 47
    broker.fail_next = [Failure.TIMEOUT_BEFORE]
    assert runner.flatten("by hand", by_hand=True) == 0
    runner.halt("test")
    monkeypatch.setattr(runner.oms, "expected_positions", lambda: {"AAA": broker.quantities.get("AAA", 0)})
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
    assert runner.flatten("by hand", by_hand=True) == 0
    assert len(runner.unclear) == 2
    at(clock, broker, utc(SESSIONS[3], 11))
    assert runner.flatten("by hand", by_hand=True) == 2
    assert runner.unclear == []
    assert (
        runner.flatten("by hand", by_hand=True) == 0
    )  # again in the same minute: the new exits keep working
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
        runner.flatten("by hand", by_hand=True)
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
    """A stop, which is sent again all day; an ordinary order is given up at the fill check."""
    make, clock, broker, _ = daily
    runner = make()
    runner.startup()
    at(clock, broker, utc(day, 9, 20))
    broker.fail_next = [Failure.TIMEOUT_BEFORE] * 2
    buy = OrderIntent(day, clock.now, "AAA", Side.BUY, 5, LiveOrderKind.STOP, LiveTif.DAY, 47.0, None, 48.0)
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
    assert person.flatten("by hand", by_hand=True) == 1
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
    assert person.flatten("by hand", by_hand=True) == 2
    assert service.halted()
    assert working(broker) == {"AAA", "CCC"}


@pytest.mark.parametrize("sleeve", ["", "xs_reversal_long"])
@pytest.mark.parametrize("restart", [False, True])
def test_the_kill_switch_keeps_exits_made_after_it(daily, sleeve: str, restart: bool) -> None:  # type: ignore[no-untyped-def]
    make, clock, broker, system = daily
    service, person = two_runners(daily)
    stop(system, clock.now, sleeve)
    at(clock, broker, utc(SESSIONS[3], 10, 1))
    assert person.flatten("by hand", by_hand=True) == 2
    if restart:
        service = make()
        service.startup()
    assert not service.can_trade()
    assert working(broker) == {"AAA", "CCC"}
    assert "only close positions: sell 212 AAA, sell 495 CCC" in alerts(service)


def test_a_second_halt_leaves_the_exits_too(daily) -> None:  # type: ignore[no-untyped-def]
    """One rule for every STOP file, whenever it was written: orders that only close a position stay."""
    _, clock, broker, system = daily
    service, person = two_runners(daily)
    stop(system, clock.now)
    assert not service.can_trade()
    at(clock, broker, utc(SESSIONS[3], 10, 1))
    assert person.flatten("by hand", by_hand=True) == 2
    at(clock, broker, utc(SESSIONS[3], 10, 3))
    stop(system, clock.now)
    assert not service.can_trade()
    assert working(broker) == {"AAA", "CCC"}


def test_removing_the_newer_of_two_stop_files_changes_nothing(daily) -> None:  # type: ignore[no-untyped-def]
    _, clock, _, system = daily
    service, _ = two_runners(daily)
    stop(system, clock.now - timedelta(minutes=5), "xs_reversal_long")
    stop(system, clock.now)
    assert not service.can_trade()
    (system.paper.state_dir / "STOP").unlink()
    assert not service.can_trade()
    assert alerts(service).count("kill switch") == 1


def test_flatten_sends_what_an_error_left_unsent_in_the_same_minute(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    _, _, broker, _ = daily
    _, person = two_runners(daily)
    asset = broker.asset

    def down(symbol: str) -> None:
        raise BrokerUnavailableError("down")

    monkeypatch.setattr(broker, "asset", down)
    with pytest.raises(BrokerUnavailableError):
        person.flatten("by hand", by_hand=True)
    monkeypatch.setattr(broker, "asset", asset)
    assert person.flatten("by hand", by_hand=True) == 2
    assert person.not_closed == []
    settle(person, broker)
    assert broker.quantities == {}


def test_flatten_names_a_position_whose_old_exit_is_slow_to_cancel(daily) -> None:  # type: ignore[no-untyped-def]
    _, clock, broker, _ = daily
    _, person = two_runners(daily)
    person.sleep = lambda seconds: None
    broker.fail_next = [Failure.TIMEOUT_BEFORE]
    assert person.flatten("by hand", by_hand=True) == 1
    broker.cancel_delay_polls = 1000
    at(clock, broker, utc(SESSIONS[3], 10, 5))
    assert person.flatten("by hand", by_hand=True) == 0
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
    assert person.flatten("by hand", by_hand=True) == 1
    [text] = person.not_closed
    assert text.startswith("AAA: 212 shares")
    assert "AAA: 212 shares" in alerts(person)
    assert person.unclear == []


def test_the_check_after_the_open_keeps_the_exits_of_flatten(daily) -> None:  # type: ignore[no-untyped-def]
    service, person = two_runners(daily)
    assert person.flatten("by hand", by_hand=True) == 2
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
    assert person.flatten("by hand", by_hand=True) == 2
    assert person.not_closed == []


def test_new_exits_count_the_orders_of_the_website(daily) -> None:  # type: ignore[no-untyped-def]
    _, clock, broker, _ = daily
    _, person = two_runners(daily)
    limit = (LiveOrderKind.LIMIT, LiveTif.DAY, 47.0)
    broker.submit(OrderRequest("website", "AAA", Side.SELL, 12, *limit))
    assert person.flatten("by hand", by_hand=True) == 2  # AAA without the 12
    assert selling(broker, "AAA") == 212
    [text] = person.not_closed
    assert text.startswith("AAA: 212 shares")
    assert "an open order on Alpaca's website counts first" in text
    broker.cancel("website")
    at(clock, broker, clock.now + timedelta(minutes=1))
    assert person.flatten("by hand", by_hand=True) == 2
    assert selling(broker, "AAA") == 212
    assert person.not_closed == []


def selling(broker: SimLiveBroker, symbol: str) -> float:
    """Shares in all open sales of the stock."""
    return sum(
        o.quantity - o.filled_quantity
        for o in broker.open_orders()
        if (o.symbol, o.side) == (symbol, Side.SELL)
    )


def on_the_website(broker: SimLiveBroker, symbol: str, side: Side, quantity: float) -> None:
    """A person's own order, far from the price. `math.inf`: in dollars, as the adapter shows it."""
    price = broker.prices[symbol] * (2 if side is Side.SELL else 0.5)
    broker.submit(OrderRequest("website", symbol, side, quantity, LiveOrderKind.LIMIT, LiveTif.DAY, price))


@pytest.mark.parametrize("quantity", [math.inf, 212, 500], ids=["dollars", "all", "more"])
def test_flatten_keeps_the_stop_if_it_can_send_no_exit(daily, quantity: float) -> None:  # type: ignore[no-untyped-def]
    _, clock, broker, _ = daily
    service, person = two_runners(daily)
    guard = order(broker, service, "AAA", Side.SELL, 212, stop_price=40.0)
    other = order(broker, service, "CCC", Side.SELL, 495, stop_price=15.0)
    entry = order(broker, service, "AAA", Side.BUY, 5)
    on_the_website(broker, "AAA", Side.SELL, quantity)
    for _ in range(2):  # repeating it changes nothing
        assert person.flatten("by hand", by_hand=True) == 1  # CCC
        assert guard in open_ids(broker)
        assert not {other, entry} & open_ids(broker)
        [text] = person.not_closed
        assert text.startswith("AAA: 212 shares")
        assert "website may sell all of it" in text
        assert "a stop of ours that works stays" in text
        at(clock, broker, clock.now + timedelta(minutes=1))
    broker.cancel("website")
    assert person.flatten("by hand", by_hand=True) == 2
    assert guard not in open_ids(broker)
    assert selling(broker, "AAA") == 212
    assert person.not_closed == []


@pytest.mark.parametrize("quantity", [1, 211])
def test_flatten_sells_what_the_website_order_leaves(daily, quantity: float) -> None:  # type: ignore[no-untyped-def]
    _, clock, broker, _ = daily
    service, person = two_runners(daily)
    guard = order(broker, service, "AAA", Side.SELL, 212, stop_price=40.0)
    on_the_website(broker, "AAA", Side.SELL, quantity)
    broker.hold_for_orders = True  # Alpaca refuses a sale of shares that another order holds
    assert person.flatten("by hand", by_hand=True) == 2
    assert guard not in open_ids(broker)
    assert selling(broker, "AAA") == 212
    broker.process({"AAA": broker.prices["AAA"]})  # the exit fills, the website's order doesn't
    assert broker.quantities["AAA"] == quantity
    at(clock, broker, clock.now + timedelta(minutes=1))
    person.flatten("by hand", by_hand=True)
    assert selling(broker, "AAA") == quantity  # never more than the position


@pytest.mark.parametrize("quantity", [math.inf, 212, 100], ids=["dollars", "all", "a part"])
def test_a_website_order_that_comes_while_the_stop_is_cancelled(daily, monkeypatch, quantity) -> None:  # type: ignore[no-untyped-def]
    """The exit is only for what it leaves, if anything, and the position is named."""
    _, _, broker, _ = daily
    service, person = two_runners(daily)
    guard = order(broker, service, "AAA", Side.SELL, 212, stop_price=40.0)
    cancel = broker.cancel

    def then_a_website_order(cid: str) -> None:
        cancel(cid)
        if cid == guard:
            on_the_website(broker, "AAA", Side.SELL, quantity)

    monkeypatch.setattr(broker, "cancel", then_a_website_order)
    person.flatten("by hand", by_hand=True)
    exits = [o.quantity for o in person.oms.orders() if o.symbol == "AAA" and person._flattened_at(o)]
    assert exits == ([112] if quantity == 100 else [])
    assert person.not_closed[0].startswith("AAA: 212 shares")


def test_a_website_order_that_comes_after_the_last_look_stops_the_exit(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    _, clock, broker, _ = daily
    _, person = two_runners(daily)
    look, looks = person._left_by_website, []

    def then_a_website_order(there: Any) -> dict[str, float]:
        looks.append(look(there))
        if len(looks) == 2:  # the last look before the exit
            on_the_website(broker, "AAA", Side.SELL, 100)
        return looks[-1]

    monkeypatch.setattr(person, "_left_by_website", then_a_website_order)
    person.flatten("by hand", by_hand=True)
    assert selling(broker, "AAA") == 100  # not 312 of 212 shares
    assert person.not_closed[0].startswith("AAA: 212 shares")
    at(clock, broker, clock.now + timedelta(minutes=1))
    person.flatten("by hand", by_hand=True)
    assert selling(broker, "AAA") == 212


def test_an_unsent_sale_beside_a_website_order_is_cancelled(daily) -> None:  # type: ignore[no-untyped-def]
    """It protects nothing, and sent later it could sell the shares a second time."""
    _, clock, broker, _ = daily
    service, person = two_runners(daily)
    when = clock.now - timedelta(minutes=5)
    limit = (LiveOrderKind.LIMIT, LiveTif.DAY, 48.0, 47.0)
    new = service.oms.create(OrderIntent(SESSIONS[3], when, "AAA", Side.SELL, 212, *limit))
    on_the_website(broker, "AAA", Side.SELL, math.inf)
    assert person.flatten("by hand", by_hand=True) == 1  # CCC
    after = person.oms.get(new.client_order_id)
    assert after is not None
    assert after.state is OrderState.CANCELLED


def test_a_purchase_on_the_website_is_in_no_exits_way(daily) -> None:  # type: ignore[no-untyped-def]
    _, _, broker, _ = daily
    _, person = two_runners(daily)
    on_the_website(broker, "AAA", Side.BUY, math.inf)
    assert person.flatten("by hand", by_hand=True) == 2
    assert selling(broker, "AAA") == 212
    assert person.not_closed == []


def test_an_older_sale_kept_beside_a_website_order_is_still_named(daily) -> None:  # type: ignore[no-untyped-def]
    """It may be far from the price: the loss exit must not count as done."""
    _, _, broker, _ = daily
    service, person = two_runners(daily)
    sale = order(broker, service, "AAA", Side.SELL, 212, limit_price=90.0)
    on_the_website(broker, "AAA", Side.SELL, math.inf)
    assert person.flatten("by hand", by_hand=True) == 1
    assert sale in open_ids(broker)
    assert "AAA: 212 shares" in person.not_closed[0]


@pytest.mark.parametrize("quantity", [math.inf, 1], ids=["dollars", "one share"])
def test_the_loss_exit_beside_a_website_order(daily, quantity: float) -> None:  # type: ignore[no-untyped-def]
    """The position keeps its stop or gets an exit, also in the checks after the halt."""
    _, clock, broker, _ = daily
    service, _ = two_runners(daily)
    guard = order(broker, service, "AAA", Side.SELL, 212, stop_price=40.0)
    on_the_website(broker, "AAA", Side.SELL, quantity)
    broker.last_equity = 200_000
    trip(service, clock)
    assert "daily loss limit" in (service.halted() or "")
    before = open_ids(broker)
    assert (guard in before) == math.isinf(quantity)
    assert quantity == math.inf or selling(broker, "AAA") == 212
    at(clock, broker, clock.now + timedelta(minutes=1))
    service.watch(clock.now)
    assert open_ids(broker) == before  # the exit keeps its place in the queue
    broker.cancel("website")
    at(clock, broker, clock.now + timedelta(minutes=1))
    service.watch(clock.now)
    assert guard not in open_ids(broker)
    assert selling(broker, "AAA") == 212
    assert not service._loss_pending()


def test_the_close_of_the_day_keeps_a_stop_beside_a_website_order(intraday) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, closes = holding_with_a_stop(intraday)
    [guard] = open_ids(broker)
    on_the_website(broker, "SPY", Side.SELL, math.inf)
    run_minutes(runner, clock, broker, closes, range(380, 386))
    assert guard in open_ids(broker)
    assert "SPY: 99 shares have no working exit" in alerts(runner)
    broker.cancel("website")
    run_minutes(runner, clock, broker, closes, range(386, 389))
    assert broker.quantities == {}
    assert broker.open_orders() == []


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
    assert not runner.halted()
    at(clock, broker, utc(SESSIONS[3], 9, 46))
    runner.watch(clock.now)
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
    service.check(clock.now)
    assert working(broker) == set()
    assert not service.halted()
    assert alerts(service).count("loss limit reached under the kill switch") == 1
    (system.paper.state_dir / "STOP").unlink()
    trip(service, clock)
    assert working(broker) == {"AAA", "CCC"}


def order(broker: SimLiveBroker, runner: SleeveRunner, symbol: str, side: Side, qty: float, **kw: Any) -> str:
    """A working order of the sleeve: a buy or sell limit, or with `stop_price` a stop."""
    kind = LiveOrderKind.STOP if "stop_price" in kw else LiveOrderKind.LIMIT
    if kind is LiveOrderKind.LIMIT:
        kw.setdefault("limit_price", broker.prices[symbol])
    day, when = SESSIONS[3], runner.now() - timedelta(minutes=kw.pop("age", 5))
    price = broker.prices[symbol]
    return runner.oms.submit(
        OrderIntent(day, when, symbol, side, qty, kind, LiveTif.DAY, price, **kw)
    ).client_order_id


def open_ids(broker: SimLiveBroker) -> set[str]:
    return {o.client_order_id for o in broker.open_orders()}


@pytest.mark.parametrize("how", ["halt", "STOP"])
def test_a_halt_cancels_entries_and_keeps_what_only_closes(daily, how: str) -> None:  # type: ignore[no-untyped-def]
    make, clock, broker, system = daily
    service, _ = two_runners(daily)
    broker.prices["BBB"] = 82.0
    guard = order(broker, service, "AAA", Side.SELL, 212, stop_price=40.0)
    trim = order(broker, service, "CCC", Side.SELL, 100)
    order(broker, service, "BBB", Side.BUY, 5)  # an entry
    order(broker, service, "AAA", Side.BUY, 5)  # adds to a position
    if how == "halt":
        service.halt("reconciliation mismatch: test")
    else:
        stop(system, clock.now)
        service.check(clock.now)
        assert "only close positions: sell 212 AAA, sell 100 CCC" in alerts(service)
    assert open_ids(broker) == {guard, trim}
    again = make()  # a restart changes nothing
    again.startup()
    again.check(clock.now)
    assert open_ids(broker) == {guard, trim}
    broker.process({"AAA": 39.0})  # and the stop still protects
    again.oms.sync()
    assert "AAA" not in broker.quantities


def test_a_stop_for_more_than_the_position_is_cancelled(daily) -> None:  # type: ignore[no-untyped-def]
    """The mismatch is about this very stock (a reverse split, a sale on the website): it would oversell."""
    _, clock, broker, _ = daily
    service, _ = two_runners(daily)
    order(broker, service, "AAA", Side.SELL, 212, stop_price=40.0)
    ccc = order(broker, service, "CCC", Side.SELL, 495, stop_price=15.0)
    broker.quantities["AAA"], broker.prices["AAA"] = 21.2, 470.0
    service.check(clock.now)
    assert "position AAA" in (service.halted() or "")
    assert open_ids(broker) == {ccc}
    assert "exit cancelled" in alerts(service)
    broker.quantities["CCC"] = 100  # later, while halted: the next check sees it
    broker.last_equity = broker.account().equity
    service.check(clock.now)
    assert open_ids(broker) == set()


@pytest.mark.parametrize("website", [False, True])
def test_kept_orders_together_never_exceed_the_position(daily, website: bool) -> None:  # type: ignore[no-untyped-def]
    """A stop and an exit for the same shares: the newest stays; an order from the website counts first."""
    _, _, broker, _ = daily
    service, _ = two_runners(daily)
    order(broker, service, "AAA", Side.SELL, 212, stop_price=40.0, age=9)
    if website:
        request = OrderRequest("web", "AAA", Side.SELL, 200, LiveOrderKind.LIMIT, LiveTif.DAY, 47.0)
        broker.submit(request)
        keep = "web"
    else:
        keep = order(broker, service, "AAA", Side.SELL, 200)
    service.halt("test")
    assert open_ids(broker) == {keep}


def test_a_stop_filling_during_the_check_is_kept(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    _, _, broker, _ = daily
    service, _ = two_runners(daily)
    guard = order(broker, service, "AAA", Side.SELL, 212, stop_price=40.0)
    positions = broker.positions

    def then_a_fill() -> Any:
        seen = positions()
        if broker.orders[guard].filled == 0:
            broker.fill(guard, 200, 40.0)
        return seen

    monkeypatch.setattr(broker, "positions", then_a_fill)
    service.halt("test")
    service.can_trade()
    assert open_ids(broker) == {guard}


def test_a_failed_cancel_is_tried_again_while_halted(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    _, clock, broker, _ = daily
    service, _ = two_runners(daily)
    order(broker, service, "AAA", Side.BUY, 5)
    cancel = broker.cancel

    def down(cid: str) -> None:
        raise BrokerUnavailableError("down")

    monkeypatch.setattr(broker, "cancel", down)
    service.halt("test")
    assert len(broker.open_orders()) == 1
    assert "cancel failed" in alerts(service)
    monkeypatch.setattr(broker, "cancel", cancel)
    service.check(clock.now)
    assert broker.open_orders() == []


def trip(runner: SleeveRunner, clock: Clock) -> None:
    """The loss limit of a daily sleeve: seen by one check, confirmed by the next minute's look."""
    runner.check(clock.now)
    runner.watch(clock.now)


def test_one_low_reading_does_not_trip_the_loss_limit(daily) -> None:  # type: ignore[no-untyped-def]
    _, clock, broker, _ = daily
    service, _ = two_runners(daily)
    normal = broker.last_equity
    broker.last_equity = 200_000
    service.check(clock.now)
    broker.last_equity = normal
    at(clock, broker, utc(SESSIONS[3], 10, 1))
    service.watch(clock.now)
    assert not service.halted()
    broker.last_equity = 200_000
    at(clock, broker, utc(SESSIONS[3], 10, 15))
    service.check(clock.now)  # a new first look
    assert not service.halted()
    naps: list[float] = []

    def nap(seconds: float) -> None:
        naps.append(seconds)
        broker.last_equity = normal

    service.sleep = nap
    at(clock, broker, utc(SESSIONS[3], 11))  # the computer slept: the old look no longer counts alone
    service.watch(clock.now)
    assert naps == [5.0]
    assert not service.halted()


def test_a_slow_runner_still_trips_the_loss_limit(daily) -> None:  # type: ignore[no-untyped-def]
    """Every look comes more than three minutes after the last one: each would only be a first look."""
    _, clock, broker, _ = daily
    service, _ = two_runners(daily)
    service.sleep = lambda seconds: None
    broker.last_equity = 200_000
    service.check(clock.now)
    assert not service.halted()
    at(clock, broker, utc(SESSIONS[3], 10, 4))
    service.watch(clock.now)
    assert "daily loss limit" in (service.halted() or "")


def test_the_loss_limit_before_the_open_is_confirmed_at_once(daily) -> None:  # type: ignore[no-untyped-def]
    """The orders go out only once, at 09:20: there is no next minute to wait for."""
    _, clock, broker, _ = daily
    service, _ = two_runners(daily)
    naps: list[float] = []
    service.sleep = naps.append
    broker.last_equity = 200_000
    at(clock, broker, utc(SESSIONS[4], 9, 20))
    assert service.submit_pending() == 0
    assert "daily loss limit" in (service.halted() or "")
    assert naps == [5.0]


def test_a_slow_cancel_keeps_the_loss_exit_pending(daily) -> None:  # type: ignore[no-untyped-def]
    _, clock, broker, _ = daily
    service, _ = two_runners(daily)
    service.sleep = lambda seconds: None
    order(broker, service, "AAA", Side.SELL, 212, stop_price=40.0)
    broker.last_equity = 200_000
    broker.cancel_delay_polls = 1000
    trip(service, clock)
    sales = [o for o in service.oms.orders() if o.side is Side.SELL and o.limit_price]
    assert [o.symbol for o in sales] == ["CCC"]
    broker.cancel_delay_polls = 0
    broker.last_equity = broker.account().equity  # a bounce
    at(clock, broker, utc(SESSIONS[3], 10, 1))
    service.watch(clock.now)
    settle(service, broker)
    assert broker.quantities == service.oms.expected_positions() == {}


def test_a_resume_ends_an_unfinished_loss_exit(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    _, clock, broker, _ = daily
    service, _ = two_runners(daily)
    broker.untradable.update({"AAA", "CCC"})
    broker.last_equity = 200_000
    trip(service, clock)
    broker.untradable.clear()
    broker.last_equity = broker.account().equity
    service.resume()
    service.halt("another reason")
    at(clock, broker, utc(SESSIONS[3], 10, 1))
    service.watch(clock.now)
    assert broker.open_orders() == []


def test_a_loss_trip_on_a_later_day_has_its_own_alert(daily) -> None:  # type: ignore[no-untyped-def]
    _, clock, broker, _ = daily
    service, _ = two_runners(daily)
    broker.last_equity = 200_000
    trip(service, clock)
    broker.expire_open()
    before = len(service.oms.orders())
    at(clock, broker, utc(SESSIONS[4], 10))
    trip(service, clock)
    assert alerts(service).count("loss limit reached while halted") == 1
    assert (service.halted() or "").count("daily loss limit") == 1
    assert len(service.oms.orders()) == before + 2


def after_a_change(daily: Any, price: float, *actions: dict[str, Any]) -> tuple[SleeveRunner, FakeData]:
    """The day after the purchase AAA (212 shares, last close $47) opens at `price`; the broker still shows the old number of shares.
    The account is down 1% beside it, so a halving of AAA (5% of the account) is more than the limit."""
    _, clock, broker, _ = daily
    service, _ = two_runners(daily)
    at(clock, broker, utc(SESSIONS[4], 10))
    broker.last_closes = {"AAA": 47.0, "CCC": broker.prices["CCC"]}
    broker.prices["AAA"] = 47.0
    broker.last_equity = broker.account().equity / 0.99
    broker.prices["AAA"] = price
    data: Any = service.data
    data.asked.clear()  # the question of 09:20
    data.actions = list(actions)
    return service, data


def test_a_listed_split_is_no_loss(daily) -> None:  # type: ignore[no-untyped-def]
    _, clock, broker, _ = daily
    service, data = after_a_change(daily, 23.5, split("AAA", SESSIONS[4], 2.0))
    guard = order(broker, service, "AAA", Side.SELL, 212, stop_price=10.0)
    trip(service, clock)
    assert not service.halted()
    assert open_ids(broker) == {guard}
    assert data.asked == [(["AAA", "CCC"], SESSIONS[4], SESSIONS[4], service.paper.split_check_seconds)]
    assert critical(service, "split listed")[0].startswith("AAA (2 new shares for one old)")
    trip(service, clock)
    assert len(data.asked) == 1
    broker.last_equity *= 1.2  # a real loss beside it: CCC goes, AAA is left alone
    trip(service, clock)
    assert "daily loss limit" in (service.halted() or "")
    assert working(broker) == {"AAA", "CCC"}
    assert guard in open_ids(broker)
    assert "a split is listed" in alerts(service)


@pytest.mark.parametrize("answer", ["nothing", "ratio of 1", "another day", "no answer"])
def test_without_a_listed_split_the_limit_trips(daily, answer: str) -> None:  # type: ignore[no-untyped-def]
    _, clock, broker, _ = daily
    rows = {
        "ratio of 1": [split("AAA", SESSIONS[4], 1.0)],
        "another day": [split("AAA", SESSIONS[3], 2.0), split("AAA", SESSIONS[5], 2.0)],
    }
    service, data = after_a_change(daily, 23.5, *rows.get(answer, []))
    if answer == "no answer":
        data.actions_fail = TimeoutError("no answer in 10 s")
    trip(service, clock)
    assert len(data.asked) == 1
    assert "daily loss limit" in (service.halted() or "")
    assert working(broker) == {"AAA", "CCC"}


def test_after_a_reverse_split_the_loss_exits_leave_the_stock_alone(daily) -> None:  # type: ignore[no-untyped-def]
    """The broker has the new price and the old 212 shares; 21 are left. A sale of 212 would be a short."""
    _, clock, broker, _ = daily
    service, _ = after_a_change(daily, 470.0, split("AAA", SESSIONS[4], 0.1))
    broker.last_equity = 300_000
    trip(service, clock)
    assert "daily loss limit" in (service.halted() or "")
    assert working(broker) == {"CCC"}
    assert "AAA: 212 shares have no working exit" in alerts(service)


def test_a_split_the_price_does_not_show_yet_hides_no_loss(daily) -> None:  # type: ignore[no-untyped-def]
    """Before the open the broker has the old price too: at twice the shares AAA would count double."""
    _, clock, broker, _ = daily
    service, _ = after_a_change(daily, 47.0, split("AAA", SESSIONS[4], 2.0))
    broker.last_equity = broker.account().equity / 0.94
    trip(service, clock)
    assert "daily loss limit" in (service.halted() or "")
    assert working(broker) == {"CCC"}  # AAA's number is in doubt all the same


def test_shares_already_changed_by_the_broker_are_not_counted_twice(daily) -> None:  # type: ignore[no-untyped-def]
    _, clock, broker, _ = daily
    service, _ = after_a_change(daily, 23.5, split("AAA", SESSIONS[4], 2.0))
    broker.quantities["AAA"] = 424
    broker.last_equity = 200_000
    trip(service, clock)
    assert "daily loss limit" in (service.halted() or "")
    assert working(broker) == {"CCC"}  # our book has the old number: in doubt


@pytest.mark.parametrize(("ratio", "price", "sold"), [(0.1, 470.0, {"CCC"}), (2.0, 23.5, {"AAA", "CCC"})])
def test_flatten_by_hand_leaves_a_reverse_split_alone(daily, ratio, price, sold) -> None:  # type: ignore[no-untyped-def]
    """After a 2:1 it sells the old number: a rest is left, but never too much is sold."""
    _, _, broker, _ = daily
    service, data = after_a_change(daily, price, split("AAA", SESSIONS[4], ratio))
    assert service.flatten("test", by_hand=True) == len(sold)
    assert working(broker) == sold
    assert len(data.asked) == 1
    assert len(service.not_closed) == 2 - len(sold)
    assert all("a split is listed, 0.1 new shares" in text for text in service.not_closed)


def test_flatten_by_hand_sells_without_an_answer(daily) -> None:  # type: ignore[no-untyped-def]
    _, _, broker, _ = daily
    service, data = after_a_change(daily, 470.0, split("AAA", SESSIONS[4], 0.1))
    data.actions_fail = TimeoutError("no answer in 10 s")
    assert service.flatten("test", by_hand=True) == 2
    assert working(broker) == {"AAA", "CCC"}


def test_a_stock_bought_again_on_the_split_day_has_the_new_number(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    _, clock, _broker, _ = daily
    service, _ = after_a_change(daily, 23.5, split("AAA", SESSIONS[4], 2.0))
    trip(service, clock)
    assert set(service._split_stocks()) == {"AAA"}
    monkeypatch.setattr(service, "opened_sessions", lambda: {"AAA": SESSIONS[4], "CCC": SESSIONS[3]})
    assert service._split_stocks() == {}


@pytest.mark.parametrize("entered", [False, True])
def test_a_reverse_split_cancels_our_orders_larger_than_the_new_number(daily, entered: bool) -> None:  # type: ignore[no-untyped-def]
    """212 shares become 21.2: a stop for 212 would sell ten times the position, if the broker lets it."""
    _, _clock, broker, _ = daily
    service, _ = after_a_change(daily, 470.0, split("AAA", SESSIONS[4], 0.1))
    order(broker, service, "AAA", Side.SELL, 212, stop_price=400.0)
    fits = order(broker, service, "AAA", Side.SELL, 21, stop_price=390.0, age=6)
    other = order(broker, service, "CCC", Side.SELL, 495, stop_price=10.0)
    if entered:
        broker.quantities["AAA"] = 21.2
    service._ask_splits()
    assert open_ids(broker) == {fits, other}
    [text] = critical(service, "split listed")
    assert "Cancelled, as larger than the new number: sell 212 AAA" in text


def test_a_failed_cancel_after_a_reverse_split_is_named(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    _, _, broker, _ = daily
    service, _ = after_a_change(daily, 470.0, split("AAA", SESSIONS[4], 0.1))
    order(broker, service, "AAA", Side.SELL, 212, stop_price=400.0)

    def down(cid: str) -> None:
        raise BrokerUnavailableError("down")

    monkeypatch.setattr(broker, "cancel", down)
    service._ask_splits()
    [text] = critical(service, "split listed")
    assert "NOT cancelled, do it on Alpaca's website: sell 212 AAA" in text


def test_the_split_alert_goes_out_even_if_the_broker_fails_then(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    _, _, broker, _ = daily
    service, _ = after_a_change(daily, 470.0, split("AAA", SESSIONS[4], 0.1))
    first = [broker.positions()]

    def positions() -> Any:
        if first:
            return first.pop()
        raise BrokerUnavailableError("down")

    monkeypatch.setattr(broker, "positions", positions)
    service._ask_splits()
    [text] = critical(service, "split listed")
    assert "Its orders could not be checked (down)" in text


def test_more_shares_leave_the_stop_working(daily) -> None:  # type: ignore[no-untyped-def]
    _, _, broker, _ = daily
    service, _ = after_a_change(daily, 23.5, split("AAA", SESSIONS[4], 2.0))
    guard = order(broker, service, "AAA", Side.SELL, 212, stop_price=10.0)
    service._ask_splits()
    assert open_ids(broker) == {guard}


def test_exits_without_an_answer_warn_once_a_day(daily) -> None:  # type: ignore[no-untyped-def]
    _, clock, broker, _ = daily
    service, data = after_a_change(daily, 47.0)
    data.actions_fail = TimeoutError("no answer in 10 s")
    broker.last_equity = 200_000
    trip(service, clock)
    assert working(broker) == {"AAA", "CCC"}
    assert alerts(service).count("splits could not be checked") == 1
    service.flatten("again")
    assert alerts(service).count("splits could not be checked") == 1
    assert service.splits_unchecked()


def test_flatten_by_hand_says_where_to_close_a_reverse_split(daily) -> None:  # type: ignore[no-untyped-def]
    service, _ = after_a_change(daily, 470.0, split("AAA", SESSIONS[4], 0.1))
    service.flatten("test", by_hand=True)
    [text] = service.not_closed
    assert "close it on Alpaca's website, with the number after the split" in text
    assert not service.splits_unchecked()


def test_a_stop_file_ends_an_unfinished_loss_exit(daily) -> None:  # type: ignore[no-untyped-def]
    """When the file is gone, the limit is judged by the equity of that time."""
    _, clock, broker, system = daily
    service, exit_ = in_doubt(daily)
    stop(system, clock.now)
    at(clock, broker, utc(SESSIONS[3], 10, 1))
    service.watch(clock.now)
    assert not service._loss_pending()
    (system.paper.state_dir / "STOP").unlink()
    normal, broker.last_equity = broker.last_equity, broker.account().equity
    at(clock, broker, utc(SESSIONS[3], 10, 15))
    trip(service, clock)
    assert not service._loss_pending()
    assert open_ids(broker) == {exit_}
    broker.last_equity = normal
    at(clock, broker, utc(SESSIONS[3], 10, 30))
    trip(service, clock)
    assert service._loss_pending()


def test_an_unfinished_loss_exit_goes_on_the_next_day_with_one_alert(daily) -> None:  # type: ignore[no-untyped-def]
    _, clock, broker, _ = daily
    service, _ = in_doubt(daily)
    broker.expire_open()
    broker.last_equity = broker.account().equity
    for minute in (0, 1):
        at(clock, broker, utc(SESSIONS[4], 10, minute))
        service.watch(clock.now)
    assert working(broker) == {"CCC"}
    assert alerts(service).count("loss exit goes on") == 1
    broker.quantities["AAA"] = 212
    at(clock, broker, utc(SESSIONS[4], 10, 2))
    service.watch(clock.now)
    assert service.oms.get_value(LOSS_KEY) == f"{SESSIONS[4]} done"


def test_the_alert_of_the_next_day_survives_a_broker_error(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    _, clock, broker, _ = daily
    service, _ = in_doubt(daily)
    broker.expire_open()

    def down(symbol: str) -> None:
        raise BrokerUnavailableError("down")

    monkeypatch.setattr(broker, "asset", down)
    at(clock, broker, utc(SESSIONS[4], 10))
    with pytest.raises(BrokerUnavailableError):
        service.watch(clock.now)
    assert alerts(service).count("loss exit goes on") == 1


def test_a_trip_that_never_halted_does_not_wait_for_the_next_halt(daily) -> None:  # type: ignore[no-untyped-def]
    """The runner died between storing the trip and halting."""
    make, clock, broker, _ = daily
    two_runners(daily)
    again = make()
    again.oms.set_value(LOSS_KEY, f"{SESSIONS[3]} pending")
    again.startup()
    again.watch(clock.now)
    again.halt("another reason")
    again.watch(clock.now)
    assert broker.open_orders() == []


def test_a_halt_survives_a_filled_order_without_a_position(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """The fill is not in our book yet, nor the position there any more."""
    _, _, broker, _ = daily
    service, _ = two_runners(daily)
    order(broker, service, "AAA", Side.SELL, 212)
    [seen] = broker.open_orders()
    monkeypatch.setattr(broker, "open_orders", lambda: [replace(seen, filled_quantity=212.0)])
    broker.quantities.pop("AAA")
    service.halt("test")
    assert service.halted() == "test"


def test_the_checks_of_a_daily_sleeve_report_a_blocked_account(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    _, clock, broker, _ = daily
    service, _ = two_runners(daily)
    account = broker.account
    monkeypatch.setattr(broker, "account", lambda: replace(account(), trading_blocked=True))
    service.check(clock.now)
    assert alerts(service).count("Alpaca has blocked the account") == 1
    service._block_noted = False
    service.watch(clock.now)
    assert alerts(service).count("Alpaca has blocked the account") == 2


def test_a_leftover_under_a_dollar_needs_no_protection(intraday) -> None:  # type: ignore[no-untyped-def]
    runner, _, broker, _ = holding_with_a_stop(intraday)
    broker.expire_open()
    runner.oms.sync()
    broker.quantities["SPY"] = 0.005
    runner._name_unprotected(DAY)
    assert "not fully protected" not in alerts(runner)
    broker.quantities["SPY"] = 0.05
    runner._name_unprotected(DAY)
    assert "not fully protected" in alerts(runner)


def in_doubt(daily: Any) -> tuple[SleeveRunner, str]:
    """AAA's shares are in doubt, so a loss trip stays unfinished; returns CCC's exit."""
    _, clock, broker, _ = daily
    service, _ = two_runners(daily)
    broker.quantities["AAA"] = 300
    broker.last_equity = 200_000
    trip(service, clock)
    assert service._loss_pending()
    [exit_] = open_ids(broker)
    return service, exit_


def test_an_unfinished_loss_exit_keeps_its_place_for_five_minutes(daily) -> None:  # type: ignore[no-untyped-def]
    _, clock, broker, _ = daily
    service, exit_ = in_doubt(daily)
    broker.fill(exit_, 100, broker.prices["CCC"])  # the rest stays in place too
    for minute in range(1, 6):
        at(clock, broker, utc(SESSIONS[3], 10, minute))
        service.watch(clock.now)
        assert open_ids(broker) == {exit_}
    at(clock, broker, utc(SESSIONS[3], 10, 6))
    service.watch(clock.now)
    [later] = broker.open_orders()
    assert later.client_order_id != exit_
    assert later.quantity == 395


@pytest.mark.parametrize("side", [Side.SELL, Side.BUY])
def test_an_unfinished_loss_exit_follows_a_price_beyond_its_limit(daily, side: Side) -> None:  # type: ignore[no-untyped-def]
    _, clock, broker, _ = daily
    service, _ = two_runners(daily)
    broker.quantities["AAA"] = 300
    if side is Side.BUY:
        broker.quantities["CCC"] = -495
        service.oms.expected_positions = lambda: {"AAA": 212.0, "CCC": -495.0}  # type: ignore[method-assign]
    broker.last_equity = 200_000
    trip(service, clock)
    [first] = broker.open_orders()
    assert first.side is side
    [stored] = service.oms.orders(open_only=True)
    limit = stored.limit_price
    assert limit is not None
    broker.prices["CCC"] = limit
    at(clock, broker, utc(SESSIONS[3], 10, 1))
    service.watch(clock.now)
    assert open_ids(broker) == {first.client_order_id}  # still at a price that fills
    broker.prices["CCC"] = limit - side.sign * -0.02
    at(clock, broker, utc(SESSIONS[3], 10, 2))
    service.watch(clock.now)
    [later] = broker.open_orders()
    assert later.client_order_id != first.client_order_id


def test_an_exit_whose_cancel_is_still_open_is_not_a_good_one(daily) -> None:  # type: ignore[no-untyped-def]
    _, clock, broker, _ = daily
    service, exit_ = in_doubt(daily)
    service.sleep = lambda seconds: None
    broker.cancel_delay_polls = 3
    service.oms.cancel(exit_)
    at(clock, broker, utc(SESSIONS[3], 10, 1))
    service.watch(clock.now)
    [later] = [o for o in broker.open_orders() if o.detail not in NOT_WORKING]
    assert later.client_order_id != exit_


def test_a_person_repeating_flatten_gets_new_prices(daily) -> None:  # type: ignore[no-untyped-def]
    _, clock, broker, _ = daily
    service, exit_ = in_doubt(daily)
    at(clock, broker, utc(SESSIONS[3], 10, 1))
    service.flatten("test", by_hand=True)
    assert exit_ not in open_ids(broker)


def test_an_unfinished_loss_exit_of_25_funds_stays_within_the_call_limit(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Alpaca allows 200 calls a minute, our limit is 190. Counted as the real client makes them."""
    _, clock, broker, _ = daily
    service, _ = two_runners(daily)
    held = {f"F{i:02d}": 5.0 for i in range(25)}
    broker.quantities = {"AAA": 300, **held}
    broker.prices |= dict.fromkeys(held, 10.0)
    service.oms.expected_positions = lambda: {"AAA": 212.0, **held}  # type: ignore[method-assign]
    service.risk.limits = service.risk.limits.model_copy(update={"max_orders_per_minute": 100})
    broker.last_equity = 200_000
    trip(service, clock)
    assert len(broker.open_orders()) == 25
    calls: list[str] = []

    def counted(name: str, cost: int) -> None:
        real = getattr(broker, name)

        def call(*args: Any) -> Any:
            calls.extend([name] * cost)
            return real(*args)

        monkeypatch.setattr(broker, name, call)

    for name in ("submit", "get_order", "open_orders", "positions", "account", "asset"):
        counted(name, 1)
    counted("cancel", 2)
    at(clock, broker, utc(SESSIONS[3], 10, 1))
    service.watch(clock.now)
    assert len(calls) < 150


def test_an_exit_without_an_answer_is_not_sent_again_for_a_stock_in_doubt(daily) -> None:  # type: ignore[no-untyped-def]
    _, clock, broker, _ = daily
    runner, exits, calls = unanswered_exits(daily)
    broker.quantities["AAA"] = 300  # more than our 212: the exit alone would fit
    runner.oms.sync()
    assert broker.submit_calls == calls + 1  # CCC
    assert "in doubt" in runner.oms.held_back[exits["AAA"].client_order_id]
    at(clock, broker, utc(SESSIONS[3], 10, 6))
    runner.watch(clock.now)
    assert "AAA" not in working(broker)


def test_a_persons_exit_in_its_risk_check_survives_the_stop(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """The service looks in between the storing of the exit and its sending."""
    _, clock, broker, system = daily
    service, person = two_runners(daily)
    stop(system, clock.now)
    asset = broker.asset

    def meanwhile(symbol: str) -> Any:
        service.can_trade()
        return asset(symbol)

    monkeypatch.setattr(broker, "asset", meanwhile)
    assert person.flatten("by hand", by_hand=True) == 2
    assert working(broker) == {"AAA", "CCC"}


def test_an_exit_left_unsent_for_minutes_is_cancelled(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    _, clock, broker, system = daily
    service, person = two_runners(daily)
    stop(system, clock.now)

    def down(symbol: str) -> None:
        raise BrokerUnavailableError("down")

    monkeypatch.setattr(broker, "asset", down)
    with pytest.raises(BrokerUnavailableError):
        person.flatten("by hand", by_hand=True)
    service.can_trade()
    assert len(service.oms.orders(open_only=True)) == 1
    at(clock, broker, utc(SESSIONS[3], 10, 3))
    service.can_trade()
    assert service.oms.orders(open_only=True) == []


@pytest.mark.parametrize("what", ["fill check", "STOP", "halt", "loss", "restart"])
def test_a_rejected_rest_does_not_stop_the_other_orders(daily, monkeypatch, what: str) -> None:  # type: ignore[no-untyped-def]
    """BBB's purchase trades 2 of 5 shares, then Alpaca rejects the rest. DDD's purchase and AAA's sale still
    work. Before, every one of these checks ended with an error."""
    orders = [Order("BBB", Side.BUY, 5), Order("DDD", Side.BUY, 3), Order("AAA", Side.SELL, 212)]
    runner, clock, broker = at_the_open(daily, monkeypatch, orders)
    assert runner.submit_pending() == 3
    [bad] = [o for o in broker.orders.values() if o.request.symbol == "BBB"]
    at(clock, broker, utc(SESSIONS[4], 9, 31))
    broker.fill(bad.request.client_order_id, 2, 82.0)
    runner.oms.sync()
    bad.state = OrderState.REJECTED
    at(clock, broker, utc(SESSIONS[4], 9, 45))
    sale, buy = ("AAA", Side.SELL, 212), ("DDD", Side.BUY, 3)
    if what == "fill check":
        runner.check_fills()
        left = set()
    elif what == "STOP":
        (runner.dir / "STOP").touch()
        runner.watch(clock.now)
        left = {sale}
    elif what == "halt":
        runner.halt("test")
        left = {sale}
    elif what == "loss":
        broker.last_equity = 200_000
        runner.check(clock.now)
        at(clock, broker, utc(SESSIONS[4], 9, 46))
        runner.watch(clock.now)
        assert "daily loss" in (runner.halted() or "")
        left = {sale, ("BBB", Side.SELL, 2), ("CCC", Side.SELL, 495)}  # every position, at today's price
    else:
        runner.close()
        runner = daily[0]()
        assert runner.startup()
        left = {sale, buy}
    assert {(o.symbol, o.side, o.quantity) for o in broker.open_orders()} == left
    [got] = [o for o in runner.oms.orders(session=SESSIONS[3]) if o.symbol == "BBB"]
    assert (got.state, got.filled_quantity) == (OrderState.REJECTED, 2)
    log = alerts(runner)
    assert log.count("order in trouble") == 1
    assert "buy 5 BBB: Alpaca rejected it after accepting it, so nothing more of it trades. 2 shares" in log
    runner.close()


SALE_AND_PURCHASE = [Order("AAA", Side.SELL, 212), Order("BBB", Side.BUY, 5)]


def stopped_overnight(daily: Any, monkeypatch: Any, how: str = "halt", **decisions: Any) -> Any:
    """AAA's sale and BBB's purchase are decided on session 3; before they can go out the sleeve is stopped."""
    script: dict[date, Decision] = {SESSIONS[3]: SALE_AND_PURCHASE, **decisions.get("more", {})}
    runner, clock, broker, _ = holding(daily, monkeypatch, script)
    assert evening(runner, clock, broker, 3) == 2
    if how == "STOP":
        (runner.dir / "STOP").touch()
        runner.can_trade()
    elif how == "clock":
        runner.close()
        runner = daily[0]()
        broker.now = clock.now - timedelta(seconds=6)
        assert not runner.startup()
        broker.now = clock.now
    else:
        runner.halt("test")
    return runner, clock, broker


def resumed(runner: SleeveRunner) -> None:
    (runner.dir / "STOP").unlink(missing_ok=True)
    runner.resume()
    runner.recover()


@pytest.mark.parametrize("how", ["halt", "STOP", "clock"])
def test_a_stop_before_the_morning_holds_the_sale_back(daily, monkeypatch, how: str) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker = stopped_overnight(daily, monkeypatch, how)
    calls = broker.submit_calls
    assert states(runner) == {"AAA": OrderState.NEW, "BBB": OrderState.CANCELLED}
    assert runner.submit_pending() == 0
    log = alerts(runner)
    assert log.count("sales held back") == 1
    assert f"sell 212 AAA. Not sent while the {'kill switch' if how == 'STOP' else 'halt'} lasts" in log
    assert f"before 09:20 ET on {SESSIONS[4]}" in log
    assert broker.submit_calls == calls
    resumed(runner)
    at(clock, broker, utc(SESSIONS[4], 9, 20))
    assert runner.submit_pending() == 1
    assert states(runner) == {"AAA": OrderState.ACCEPTED, "BBB": OrderState.CANCELLED}
    assert "sales not made" not in alerts(runner)
    runner.close()


@pytest.mark.parametrize("ended", [False, True])
def test_a_sale_held_back_past_its_morning_is_decided_anew(daily, monkeypatch, ended: bool) -> None:  # type: ignore[no-untyped-def]
    """Whether the halt ends too late or not at all. The next decision sells what is held then."""
    again = {SESSIONS[4]: [Order("AAA", Side.SELL, 212)]}
    runner, clock, broker = stopped_overnight(daily, monkeypatch, more=again)
    [old] = runner.oms.orders(open_only=True)
    at(clock, broker, utc(SESSIONS[4], 9, 26))
    runner.watch(clock.now)
    assert states(runner)["AAA"] is OrderState.NEW
    at(clock, broker, utc(SESSIONS[4], 9, 27))
    if ended:
        resumed(runner)
    runner.watch(clock.now)
    runner.watch(clock.now)
    assert states(runner)["AAA"] is OrderState.CANCELLED
    assert alerts(runner).count("sales not made") == 1
    assert broker.quantities["AAA"] == 212
    resumed(runner)
    assert evening(runner, clock, broker, 4) == 1
    [new] = runner.oms.orders(open_only=True)
    assert (new.symbol, new.session, new.quantity) == ("AAA", SESSIONS[4], 212)
    assert new.client_order_id != old.client_order_id
    at(clock, broker, utc(SESSIONS[5], 9, 20))
    broker.last_equity = broker.account().equity
    assert runner.submit_pending() == 1
    runner.close()


def test_a_sale_held_back_that_no_longer_fits_the_position_is_cancelled(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, _, broker = stopped_overnight(daily, monkeypatch)
    broker.quantities["AAA"] = 112  # 100 sold on the website
    runner.can_trade()
    assert states(runner)["AAA"] is OrderState.CANCELLED
    runner.close()


def test_a_sale_held_back_passes_the_checks_of_its_morning(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker = stopped_overnight(daily, monkeypatch)
    resumed(runner)
    broker.untradable.add("AAA")
    at(clock, broker, utc(SESSIONS[4], 9, 20))
    assert runner.submit_pending() == 0
    assert states(runner)["AAA"] is OrderState.CANCELLED
    assert "order vetoed (not_tradable)" in alerts(runner)
    runner.close()


@pytest.mark.parametrize("stock", ["AAA", "CCC"])
def test_a_sale_held_back_keeps_nobody_from_correcting_the_book(daily, monkeypatch, stock: str) -> None:  # type: ignore[no-untyped-def]
    """100 shares were sold on the website. AAA's own waiting sale has the old number: it is cancelled."""
    runner, clock, broker = stopped_overnight(daily, monkeypatch)
    broker.quantities[stock] -= 100
    entry = by_hand(stock, Side.SELL, 100, 50.0, clock.now, "sold on the website")
    assert ("is cancelled" in show(runner.oms, broker, entry)) is (stock == "AAA")
    assert states(runner)["AAA"] is OrderState.NEW
    write(runner.oms, broker, entry)
    assert states(runner)["AAA"] is (OrderState.CANCELLED if stock == "AAA" else OrderState.NEW)
    runner.close()


def test_a_correction_that_fails_after_the_waiting_sale_is_cancelled_says_so(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker = stopped_overnight(daily, monkeypatch)
    broker.quantities["AAA"] -= 100
    entry = by_hand("AAA", Side.SELL, 100, 50.0, clock.now, "sold on the website")

    def busy(*args: object) -> int:
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(runner.oms, "add_correction", busy)
    with pytest.raises(ValueError, match=r"nothing written.*already cancelled"):
        write(runner.oms, broker, entry)
    assert states(runner)["AAA"] is OrderState.CANCELLED
    runner.close()


def test_a_sale_rejected_without_an_answer_is_told(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker = at_the_open(daily, monkeypatch, [Order("AAA", Side.SELL, 212)])
    broker.fail_next = [Failure.TIMEOUT_AFTER]
    with monkeypatch.context() as m:
        m.setattr(broker, "get_order", lambda cid: None)
        runner.submit_pending()
    [sale] = [o for o in broker.orders.values() if o.request.side is Side.SELL]
    sale.state = OrderState.REJECTED
    at(clock, broker, utc(SESSIONS[4], 9, 31))
    runner.check(clock.now)
    assert alerts(runner).count("order in trouble") == 1
    runner.close()


def test_flatten_replaces_a_sale_held_back(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker = stopped_overnight(daily, monkeypatch)
    at(clock, broker, utc(SESSIONS[4], 9, 15))
    assert runner.flatten("by hand", by_hand=True) == 2
    left = [(o.symbol, o.side, o.quantity) for o in broker.open_orders()]
    assert sorted(left) == [("AAA", Side.SELL, 212), ("CCC", Side.SELL, 495)]
    assert states(runner)["AAA"] is OrderState.CANCELLED
    runner.close()


def test_the_loss_limit_holds_no_sale_back(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """It sells every position itself, at once."""
    runner, _, broker = at_the_open(daily, monkeypatch, SALE_AND_PURCHASE)
    runner.sleep = lambda seconds: None
    broker.last_equity = 200_000
    assert runner.submit_pending() == 0
    left = [(o.symbol, o.side, o.quantity) for o in broker.open_orders()]
    assert sorted(left) == [("AAA", Side.SELL, 212), ("CCC", Side.SELL, 495)]
    assert "sales held back" not in alerts(runner)
    assert "sales not made" not in alerts(runner)
    runner.close()


def test_sales_stopped_while_they_go_out_are_named_together(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Their morning has begun, so they don't wait: cancelled at the next minute, in one alert."""
    both = [Order("AAA", Side.SELL, 212), Order("CCC", Side.SELL, 495), Order("BBB", Side.BUY, 5)]
    runner, clock, broker = at_the_open(daily, monkeypatch, both)
    calls, asset = broker.submit_calls, broker.asset

    def person_stops(symbol: str) -> Any:
        (runner.dir / "STOP").touch()
        return asset(symbol)

    monkeypatch.setattr(broker, "asset", person_stops)
    assert runner.submit_pending() == 0
    at(clock, broker, utc(SESSIONS[4], 9, 21))
    runner.watch(clock.now)
    runner.watch(clock.now)
    assert broker.submit_calls == calls
    assert set(states(runner).values()) == {OrderState.CANCELLED}
    log = alerts(runner)
    assert log.count("sales not made") == 1
    assert "sell 212 AAA, sell 495 CCC, cancelled because of" in log
    assert "sales held back" not in log
    runner.close()


@pytest.mark.parametrize("what", ["submit", "loss", "hand"])
def test_a_stop_in_the_middle_of_sending(daily, monkeypatch, what: str) -> None:  # type: ignore[no-untyped-def]
    make, clock, broker, system = daily
    if what == "submit":
        service = make()
        service.startup()
        service.decide(SESSIONS[2])
        at(clock, broker, utc(SESSIONS[3], 9, 20))
    else:
        service, _ = two_runners(daily)
    calls = broker.submit_calls
    asset = broker.asset

    def person_stops(symbol: str) -> Any:
        stop(system, clock.now)
        return asset(symbol)

    monkeypatch.setattr(broker, "asset", person_stops)
    if what == "submit":
        assert service.submit_pending() == 0
    elif what == "loss":
        broker.last_equity = 200_000
        trip(service, clock)
    else:
        assert service.flatten("by hand", by_hand=True) == 2
    assert broker.submit_calls == calls + (2 if what == "hand" else 0)


def test_a_halt_without_an_answer_about_positions_cancels_at_the_next_look(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    _, clock, broker, _ = daily
    service, _ = two_runners(daily)
    order(broker, service, "AAA", Side.BUY, 5)
    positions = broker.positions

    def down() -> Any:
        raise BrokerUnavailableError("down")

    monkeypatch.setattr(broker, "positions", down)
    service.halt("test")
    assert "cancel failed" in alerts(service)
    assert len(broker.open_orders()) == 1  # what it closes or opens isn't known
    monkeypatch.setattr(broker, "positions", positions)
    service.watch(clock.now)
    assert broker.open_orders() == []


def test_an_order_too_large_does_not_cost_a_good_stop(daily) -> None:  # type: ignore[no-untyped-def]
    _, _, broker, _ = daily
    service, _ = two_runners(daily)
    guard = order(broker, service, "AAA", Side.SELL, 212, stop_price=40.0, age=9)
    order(broker, service, "AAA", Side.SELL, 300)
    service.halt("test")
    assert open_ids(broker) == {guard}


def test_the_loss_limit_is_checked_during_the_session_for_a_daily_sleeve(daily) -> None:  # type: ignore[no-untyped-def]
    _, clock, broker, _ = daily
    service, _ = two_runners(daily)
    at(clock, broker, utc(SESSIONS[3], 14))
    service.check(clock.now)
    assert not service.halted()
    broker.last_equity = broker.account().equity / 0.951  # 4.9% down: inside the 5%
    service.check(clock.now)
    assert not service.halted()
    broker.last_equity = broker.account().equity / 0.949
    trip(service, clock)
    assert "daily loss limit" in (service.halted() or "")
    assert working(broker) == {"AAA", "CCC"}
    exits = open_ids(broker)
    at(clock, broker, utc(SESSIONS[3], 14, 15))
    service.check(clock.now)  # one exit a session, not priced anew
    assert open_ids(broker) == exits
    settle(service, broker)
    assert broker.quantities == service.oms.expected_positions() == {}


def test_the_loss_limit_works_while_halted_but_leaves_a_doubtful_stock_alone(daily) -> None:  # type: ignore[no-untyped-def]
    _, clock, broker, _ = daily
    service, _ = two_runners(daily)
    broker.quantities["AAA"] = 300  # our book: 212
    guard = order(broker, service, "AAA", Side.SELL, 212, stop_price=40.0)
    order(broker, service, "CCC", Side.SELL, 495, stop_price=15.0)
    service.check(clock.now)
    assert "daily loss" not in (service.halted() or "")
    broker.last_equity = 200_000
    trip(service, clock)
    assert "position AAA" in (service.halted() or "")
    assert "daily loss limit" in (service.halted() or "")
    assert "loss limit reached while halted" in alerts(service)
    assert "our book has 212 shares, Alpaca 300" in alerts(service)
    [aaa] = [o for o in broker.open_orders() if o.symbol == "AAA"]
    assert aaa.client_order_id == guard  # its stop stays
    [ccc] = [o for o in service.oms.orders(open_only=True) if o.symbol == "CCC"]
    assert (ccc.kind, ccc.quantity) == (LiveOrderKind.LIMIT, 495)  # instead of the stop, not beside it


def test_a_loss_exit_cut_short_by_the_broker_is_repeated_after_a_restart(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """The stop is cancelled, then the broker fails; when it is back, the price has bounced."""
    make, clock, broker, _ = daily
    service, _ = two_runners(daily)
    order(broker, service, "AAA", Side.SELL, 212, stop_price=40.0)
    broker.last_equity = 200_000
    service.check(clock.now)
    asset = broker.asset

    def down(symbol: str) -> None:
        raise BrokerUnavailableError("down")

    monkeypatch.setattr(broker, "asset", down)
    with pytest.raises(BrokerUnavailableError):
        service.watch(clock.now)
    assert service.halted()
    assert broker.open_orders() == []
    monkeypatch.setattr(broker, "asset", asset)
    broker.last_equity = broker.account().equity
    at(clock, broker, utc(SESSIONS[3], 10, 1))
    again = make()
    again.startup()
    again.watch(clock.now)
    assert working(broker) == {"AAA", "CCC"}
    exits = open_ids(broker)
    at(clock, broker, utc(SESSIONS[3], 10, 2))
    again.watch(clock.now)  # done: one exit each, not priced anew
    assert open_ids(broker) == exits
    settle(again, broker)
    assert broker.quantities == {}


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


def test_a_mismatch_halts_a_daily_sleeve_under_the_kill_switch_too(daily) -> None:  # type: ignore[no-untyped-def]
    """Only a halted sleeve takes a correction (`paper correct`); a STOP file must not stand in the way."""
    _, clock, broker, _ = daily
    service, _ = two_runners(daily)
    (service.dir / "STOP").touch()
    service.check(clock.now)
    assert service.halted() is None
    broker.quantities["AAA"] = 112  # 100 sold on the website
    service.check(clock.now)
    assert "mismatch" in (service.halted() or "")


def test_a_mismatch_halts_an_intraday_sleeve_under_the_kill_switch_too(intraday) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, closes = holding_with_a_stop(intraday)
    (runner.dir / "STOP").touch()
    broker.quantities["SPY"] = 50
    run_minutes(runner, clock, broker, closes, range(60, 80))
    assert "mismatch" in (runner.halted() or "")


def resumed_without_an_answer(intraday: Any, monkeypatch: Any) -> tuple[Any, Any, Any, Any]:
    """99 SPY and a stop; after `resume` the broker's clock doesn't answer, so the startup check can't pass."""
    runner, clock, broker, closes = holding_with_a_stop(intraday)
    runner.halt("a person looks")
    runner.resume()

    def down() -> datetime:
        raise BrokerUnavailableError("down")

    monkeypatch.setattr(broker, "clock", down)
    assert not runner.recover()
    run_minutes(runner, clock, broker, closes, [375])
    assert not runner.can_trade()
    assert runner.halted() is None
    return runner, clock, broker, closes


def test_a_sleeve_not_checked_since_resume_still_closes_in_time(intraday, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, closes = resumed_without_an_answer(intraday, monkeypatch)
    assert broker.quantities == {"SPY": 99}
    run_minutes(runner, clock, broker, closes, range(376, 389))
    assert broker.quantities == {}
    assert runner.halted() is None


def test_a_sleeve_not_checked_since_resume_leaves_a_doubtful_stock_alone(intraday, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, closes = resumed_without_an_answer(intraday, monkeypatch)
    calls = broker.submit_calls
    broker.quantities["SPY"] = 50  # the next comparison of the books is due after the close
    run_minutes(runner, clock, broker, closes, range(376, 389))
    assert runner.halted() is None
    assert broker.submit_calls == calls
    assert "SPY: 50 shares have no working exit" in alerts(runner)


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


def test_a_large_gap_trips_the_loss_limit_and_the_exit_follows_the_price(held_over) -> None:  # type: ignore[no-untyped-def]
    """Halted by its loss, the sleeve still gets rid of the shares held over the night."""
    runner, broker, poll = held_over
    runner.sleep = lambda seconds: None
    broker.expire_open()
    broker.prices["SPY"] = 60.0  # 4% of the account
    [exit_] = poll(30)
    assert "daily loss limit" in (runner.halted() or "")
    broker.prices["SPY"] = 55.0
    [later] = poll(31)
    assert later.limit_price < exit_.limit_price
    broker.process({"SPY": 55.0})
    assert broker.quantities == {}


def test_a_reverse_split_of_a_held_over_stock_is_left_alone(held_over) -> None:  # type: ignore[no-untyped-def]
    """Nothing is sent and the strategy doesn't go on: it would sell the old number too."""
    runner, broker, poll = held_over
    after = CAL.next_session(DAY)
    broker.expire_open()
    broker.prices["SPY"] = 1002.0
    runner.data.actions = [split("SPY", after, 0.1)]
    seen = len(runner.data.calls)
    for minute in range(30, 40):
        assert poll(minute) == []
    assert not runner.halted()
    assert len(runner.data.calls) == seen
    assert [a[:3] for a in runner.data.asked] == [(["SPY"], after, after)]
    assert len(critical(runner, "split listed")) == 1


def test_without_an_answer_a_held_over_stock_is_sold_and_asked_about_again(held_over) -> None:  # type: ignore[no-untyped-def]
    """Each question can hold up all sleeves for ten seconds: one in five minutes at most."""
    runner, _, poll = held_over
    runner.data.actions_fail = TimeoutError("no answer in 10 s")
    counts = []
    for minute in range(30, 41):
        [exit_] = poll(minute)
        assert (exit_.side, exit_.quantity) == (Side.SELL, 99)
        counts.append(len(runner.data.asked))
    assert counts == [1] * 5 + [2] * 5 + [3]


def test_nobody_is_asked_about_a_stock_bought_today(intraday) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, closes = holding_with_a_stop(intraday)
    run_minutes(runner, clock, broker, closes, range(60, 390))
    assert broker.quantities == {}
    data: Any = runner.data
    assert data.asked == []


def holding_with_a_stop(intraday: Any) -> tuple[SleeveRunner, Clock, SimLiveBroker, Any]:
    """99 SPY and the strategy's protective stop, at 10:30."""
    runner, clock, broker, closes = intraday
    at(clock, broker, utc(DAY, 9, 29))
    assert runner.startup()
    run_minutes(runner, clock, broker, closes, range(0, 60))
    assert broker.quantities == {"SPY": 99}
    assert [o.kind for o in runner.oms.orders(open_only=True)] == [LiveOrderKind.STOP]
    return runner, clock, broker, closes


@pytest.mark.parametrize(
    ("change", "named"),
    [({}, False), ({"detail": "suspended"}, True), ({"quantity": math.inf}, True)],
    ids=["working", "suspended", "in dollars"],
)
def test_what_may_not_sell_the_whole_position_is_no_protection(intraday, monkeypatch, change, named) -> None:  # type: ignore[no-untyped-def]
    runner, _, broker, _ = holding_with_a_stop(intraday)
    [guard] = broker.open_orders()
    monkeypatch.setattr(broker, "open_orders", lambda: [replace(guard, **change)])
    runner._name_unprotected(DAY)
    assert ("not fully protected" in alerts(runner)) is named


def test_an_order_in_dollars_leaves_our_stop_in_place_at_a_halt(intraday, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, _, broker, _ = holding_with_a_stop(intraday)
    [stop] = broker.open_orders()
    for quantity, kept in ((math.inf, 1), (1.0, 0)):  # a number of shares counts first, as before
        web = replace(stop, client_order_id="website", quantity=quantity)
        monkeypatch.setattr(broker, "open_orders", lambda web=web: [stop, web])
        assert len(runner._cancel_entries("halt")) == kept
        assert ("exit cancelled" in alerts(runner)) is not bool(kept)


def test_a_day_order_sent_after_the_close_counts_for_the_next_session(daily) -> None:  # type: ignore[no-untyped-def]
    make, clock, _, _ = daily
    runner = make()
    friday = date(2026, 12, 18)
    morning, evening = utc(friday, 9, 20), utc(friday, 18, 0)
    clock.now = utc(friday, 20, 0)
    assert not runner.oms.day_over(morning)
    clock.now = utc(date(2026, 12, 21), 9, 0)
    assert runner.oms.day_over(morning)
    assert not runner.oms.day_over(evening)
    clock.now = utc(date(2026, 12, 22), 9, 0)
    assert runner.oms.day_over(evening)
    runner.close()


@pytest.mark.parametrize("restart", [False, True])
def test_a_halted_intraday_sleeve_keeps_its_stop_and_closes_in_time(intraday, restart: bool) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, closes = holding_with_a_stop(intraday)
    broker.hold_for_orders = True
    broker.cancel_delay_polls = 2
    runner.sleep = lambda seconds: None
    [guard] = open_ids(broker)
    runner.halt("reconciliation mismatch: another stock")
    if restart:
        runner.ready = False  # as `startup` leaves a halted sleeve
    decisions = len(runner.oms.events("decision"))
    run_minutes(runner, clock, broker, closes, range(60, 120))
    assert open_ids(broker) == {guard}
    run_minutes(runner, clock, broker, closes, range(380, 389))
    assert broker.quantities == runner.oms.expected_positions() == {}
    assert broker.open_orders() == []
    sells = [f for f in runner.oms.fills() if f.side is Side.SELL]
    assert sum(f.quantity for f in sells) == 99
    assert len(runner.oms.events("decision")) == decisions
    assert "another stock" in (runner.halted() or "")


@pytest.mark.parametrize(
    ("left", "slow", "named"), [(0, False, True), (50, False, True), (99, False, False), (99, True, True)]
)
@pytest.mark.parametrize("how", ["halt", "STOP"])
def test_a_position_without_full_protection_is_named_once(
    intraday: Any, how: str, left: int, slow: bool, named: bool
) -> None:
    """Halted before the stop went out, after a part fill, or while the stop's cancel is on its way."""
    runner, clock, broker, closes = holding_with_a_stop(intraday)
    [guard] = open_ids(broker)
    if slow:
        broker.cancel_delay_polls = 1000
    if left < 99 or slow:
        broker.cancel(guard)
    if 0 < left < 99:
        broker.submit(OrderRequest("web", "SPY", Side.SELL, left, LiveOrderKind.STOP, LiveTif.DAY, None, 90))
    if how == "halt":
        runner.halt("clock")
    else:
        runner.paper.state_dir.mkdir(parents=True, exist_ok=True)
        (runner.paper.state_dir / "STOP").touch()
    run_minutes(runner, clock, broker, closes, range(60, 64))
    assert alerts(runner).count("not fully protected") == int(named)
    if named:
        assert f"SPY: 99 shares, protected {0 if slow else left}" in alerts(runner)


@pytest.mark.parametrize("bounce", [False, True])
def test_an_intraday_sleeve_reads_a_loss_twice(intraday, bounce: bool) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, closes = holding_with_a_stop(intraday)
    normal, naps = broker.last_equity, []
    broker.last_equity = 200_000

    def nap(seconds: float) -> None:
        naps.append(seconds)
        if bounce:
            broker.last_equity = normal

    runner.sleep = nap
    run_minutes(runner, clock, broker, closes, [60])
    assert naps[0] == 5.0
    assert bool(runner.halted()) is not bounce


def test_a_stop_file_during_the_second_look_leaves_the_stop_working(intraday) -> None:  # type: ignore[no-untyped-def]
    """No exit may go out any more, so the protective stop must not be cancelled for one."""
    runner, clock, broker, closes = holding_with_a_stop(intraday)
    [guard] = open_ids(broker)
    broker.last_equity = 200_000

    def person_stops(seconds: float) -> None:
        runner.dir.mkdir(parents=True, exist_ok=True)
        (runner.dir / "STOP").touch()

    runner.sleep = person_stops
    run_minutes(runner, clock, broker, closes, [60, 61])
    assert open_ids(broker) == {guard}
    (runner.dir / "STOP").unlink()
    runner.sleep = lambda seconds: None
    run_minutes(runner, clock, broker, closes, [62])  # still halted by its loss: now it sells
    assert broker.quantities == {}


@pytest.mark.parametrize("how", ["halt", "STOP", "doubt"])
def test_a_halted_sleeve_sells_what_it_held_over_the_night(held_over, how: str) -> None:  # type: ignore[no-untyped-def]
    runner, broker, poll = held_over
    broker.expire_open()
    runner.halt("test")
    if how == "STOP":
        runner.paper.state_dir.mkdir(parents=True, exist_ok=True)
        (runner.paper.state_dir / "STOP").touch()
    if how == "doubt":
        broker.quantities["SPY"] = 150
    first, second = poll(30), poll(31)
    if how != "halt":
        assert first == second == []
        return
    assert [(o.side, o.quantity) for o in first + second] == [(Side.SELL, 99)] * 2
    assert first != second  # priced anew every minute
    broker.process({"SPY": 100.2})
    assert poll(32) == []
    assert broker.quantities == {}


def test_a_halted_sleeve_sells_nothing_at_the_close_if_the_shares_are_in_doubt(intraday) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, closes = holding_with_a_stop(intraday)
    [guard] = open_ids(broker)
    broker.quantities["SPY"] = 150
    run_minutes(runner, clock, broker, closes, range(60, 80))
    assert "position SPY" in (runner.halted() or "")
    run_minutes(runner, clock, broker, closes, range(380, 389))
    assert broker.quantities == {"SPY": 150}
    assert open_ids(broker) == {guard}
    assert alerts(runner).count("our book has 99 shares, Alpaca 150: nothing sent") == 1


def test_a_fill_between_two_readings_is_no_disagreement(intraday, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, _, broker, _ = holding_with_a_stop(intraday)
    [guard] = open_ids(broker)
    positions = broker.positions

    def after_a_fill() -> Any:
        if broker.orders[guard].filled == 0:
            broker.fill(guard, 40, 99.0)
        return positions()

    monkeypatch.setattr(broker, "positions", after_a_fill)
    assert runner._disagreements() == {}


def test_the_kill_switch_keeps_the_stop_and_sends_nothing_at_the_close(intraday) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, closes = holding_with_a_stop(intraday)
    [guard] = open_ids(broker)
    calls = broker.submit_calls
    runner.paper.state_dir.mkdir(parents=True, exist_ok=True)
    (runner.paper.state_dir / "STOP").touch()
    run_minutes(runner, clock, broker, closes, [60, 61, *range(380, 389)])
    assert broker.submit_calls == calls
    assert open_ids(broker) == {guard}
    assert broker.quantities == {"SPY": 99}
    assert alerts(runner).count("kill switch") == 1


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


# ---------------------------------------------------------------- fractional shares and a blocked account
def leftover(runner: SleeveRunner, broker: SimLiveBroker, shares: float = 0.001) -> None:
    """SPY's position is sold but for a rest, at DAY's prices; the books agree."""
    broker.expire_open()
    sell = OrderIntent(
        DAY, utc(DAY, 11), "SPY", Side.SELL, 99 - shares, LiveOrderKind.LIMIT, LiveTif.DAY, 100.2, 100.2
    )
    order = runner.oms.submit(sell)
    broker.fill(order.client_order_id, 99 - shares, 100.2)
    runner.oms.sync()
    assert broker.quantities["SPY"] == pytest.approx(shares)


def test_a_leftover_under_a_dollar_does_not_stop_an_intraday_sleeve(held_over) -> None:  # type: ignore[no-untyped-def]
    runner, broker, poll = held_over
    leftover(runner, broker)
    after = CAL.next_session(DAY)
    assert runner.opened_sessions() == {"SPY": DAY}
    assert poll(31) == []
    assert runner._latest_bar() == pd.Timestamp(utc(after, 9, 30))  # the strategy has seen today's bar
    assert runner.account_view().positions == {}
    assert runner.flatten("by hand") == 0
    assert runner.not_closed == []
    # Reconciliation still counts it: our book and the broker must agree.
    assert runner.reconcile(runner.now()).positions == {"SPY": pytest.approx(0.001)}
    for _ in range(2):
        report = runner.end_of_day(after)
        assert report.notes == ["leftovers under $1: SPY"]
    text = alerts(runner)
    assert text.count("leftover under $1") == 1
    assert "held over a close" not in text
    assert "not flat" not in text
    del broker.quantities["SPY"]
    assert not runner.reconcile(runner.now()).ok
    runner.end_of_day(after)
    assert runner.oms.get_value(DUST_KEY) == "[]"  # gone: a new one would be reported


def test_a_rest_worth_a_dollar_is_still_sold(held_over) -> None:  # type: ignore[no-untyped-def]
    runner, broker, poll = held_over
    leftover(runner, broker, 0.01)  # $1.002
    [exit_] = poll(31)
    assert (exit_.side, exit_.quantity) == (Side.SELL, pytest.approx(0.01))
    broker.process({"SPY": 100.2})
    assert broker.quantities == {}


def test_a_tiny_fraction_in_a_sleeve_with_whole_shares_is_a_leftover_too(held_over) -> None:  # type: ignore[no-untyped-def]
    """After a stock dividend, say. Alpaca refuses its sale, every minute anew."""
    runner, broker, poll = held_over
    assert not runner.pcfg.fractional_shares
    leftover(runner, broker, 0.004)
    calls = broker.submit_calls
    for minute in (31, 32, 33):
        assert poll(minute) == []
    assert broker.submit_calls == calls
    for _ in range(2):
        runner.end_of_day(CAL.next_session(DAY))
    assert alerts(runner).count("leftover under $1") == 1


def test_a_fraction_that_fell_under_a_dollar_today_is_not_sent_but_named_once(held_over) -> None:  # type: ignore[no-untyped-def]
    """$1.002 at the last close, $0.98 now: perhaps a false price, so it is no leftover yet."""
    runner, broker, poll = held_over
    leftover(runner, broker, 0.01)
    broker.last_closes, broker.prices["SPY"] = {"SPY": 100.2}, 98.0
    calls = broker.submit_calls
    for minute in (31, 32, 33):
        assert poll(minute) == []
    assert broker.submit_calls == calls
    assert alerts(runner).count("not everything could be closed") == 1
    broker.prices["SPY"] = 101.0
    [exit_] = poll(34)
    assert exit_.quantity == pytest.approx(0.01)


@pytest.mark.parametrize("last_close", [47.0, None])
def test_a_false_price_does_not_make_a_position_a_leftover(daily, last_close: float | None) -> None:  # type: ignore[no-untyped-def]
    """212.5 shares at $0.004 look like $0.85. The loss exit must not count as finished."""
    _, clock, broker, _ = daily
    service, _ = two_runners(daily)
    service.oms.expected_positions = lambda: dict(broker.quantities)  # type: ignore[method-assign]
    broker.quantities["AAA"] = 212.5
    if last_close:
        broker.last_closes = {"AAA": last_close}
    right, broker.prices["AAA"] = broker.prices["AAA"], 0.004
    trip(service, clock)
    assert service._loss_pending()
    assert working(broker) == {"CCC"}
    assert "AAA: 212.5 shares have no working exit" in alerts(service)
    broker.prices["AAA"] = right
    at(clock, broker, utc(SESSIONS[3], 10, 1))
    service.watch(clock.now)
    assert working(broker) == {"AAA", "CCC"}
    assert not service._loss_pending()


def test_a_leftover_without_a_price_now_goes_by_the_last_close(held_over) -> None:  # type: ignore[no-untyped-def]
    runner, broker, _ = held_over
    leftover(runner, broker)
    there = broker.positions()["SPY"]
    assert runner._dust({"SPY": replace(there, market_value=0.0, last_close=100.2)}) == {"SPY"}
    assert runner._dust({"SPY": replace(there, market_value=0.0, last_close=2000.0)}) == set()
    assert runner._dust({"SPY": replace(there, market_value=0.0, avg_entry_price=0.0)}) == set()


def test_a_leftover_does_not_count_for_the_holding_limit(held_over, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, broker, _ = held_over
    after = CAL.next_session(DAY)
    runner.pcfg = runner.pcfg.model_copy(update={"max_holding_days": 1})
    step = type("S", (), {"session": DAY, "orders": []})()
    assert len(runner._holding_exits(step)) == 1
    leftover(runner, broker)
    assert runner._holding_exits(step) == []
    # A purchase later starts a new holding period instead of adding to the old one.
    bought, sold = runner.oms.fills()
    again = replace(bought, client_order_id="today", at=utc(after, 10, 1))
    monkeypatch.setattr(runner.oms, "fills", lambda: [bought, sold, again])
    assert runner.opened_sessions() == {"SPY": after}


def test_what_alpaca_refuses_for_fractions_is_not_sent(daily) -> None:  # type: ignore[no-untyped-def]
    make, clock, broker, _ = daily
    runner = make()
    assert runner.startup()
    runner._prices["AAA"] = 47.0
    at(clock, broker, utc(SESSIONS[3], 9, 20))

    def send(quantity: float, tif: LiveTif) -> StoredOrder | None:
        order = runner.oms.create(
            OrderIntent(
                SESSIONS[3], clock.now, "AAA", Side.BUY, quantity, LiveOrderKind.LIMIT, tif, 47.0, 47.0,
                reason=f"{quantity} {tif}",
            )
        )  # fmt: skip
        clock.now += timedelta(minutes=1)
        sent: StoredOrder | None = runner._send(order)
        return sent

    assert send(0.02, LiveTif.DAY) is None  # $0.94
    assert "not sent" not in alerts(runner)  # in the event log only
    assert send(1.5, LiveTif.GTC) is None
    assert "a fraction of a share can't be a gtc order" in alerts(runner)
    assert broker.submit_calls == 0
    assert len(runner.oms.events("not_sent")) == 2
    sent = send(0.03, LiveTif.DAY)
    assert sent is not None
    assert sent.quantity == 0.03
    runner.close()


def test_fractions_with_auction_orders_are_refused_at_the_start(daily, xs_run: RunConfig) -> None:  # type: ignore[no-untyped-def]
    make, clock, broker, system = daily
    runner = make()
    cfg = runner.cfg.model_copy(update={"order_type": LiveOrderType.LIMIT_ON_OPEN})
    run = xs_run.model_copy(update={"portfolio": {**xs_run.portfolio, "fractional_shares": True}})

    def start(cfg, run) -> SleeveRunner:  # type: ignore[no-untyped-def]
        return SleeveRunner(cfg, run, system, broker, runner.data, runner.alerter, CAL, now=clock)

    with pytest.raises(ValueError, match="doesn't work with fractional shares"):
        start(cfg, run)
    start(cfg, xs_run).close()  # whole shares may
    start(runner.cfg, run).close()
    runner.close()


def test_a_blocked_account_stops_entries_with_one_alert(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    make, clock, broker, _ = daily
    runner = make()
    assert runner.startup()
    assert runner.decide(SESSIONS[2]) == 2
    account, blocked = broker.account, [True]
    monkeypatch.setattr(broker, "account", lambda: replace(account(), trading_blocked=blocked[0]))
    at(clock, broker, utc(SESSIONS[3], 9, 20))
    assert runner.submit_pending() == 0
    assert broker.submit_calls == 0
    runner.check_fills()
    assert alerts(runner).count("Alpaca has blocked the account") == 1
    assert "vetoed" not in alerts(runner)
    broker.quantities["AAA"], broker.prices["AAA"] = 5, 47.0
    assert runner.flatten("by hand") == 1  # an exit is still tried
    blocked[0] = False
    runner.end_of_day(SESSIONS[3])
    blocked[0] = True
    runner.end_of_day(SESSIONS[3])  # a new block is a new alert
    assert alerts(runner).count("Alpaca has blocked the account") == 2
    runner.close()


def test_an_unanswered_entry_is_not_sent_again_to_a_blocked_account(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    make, clock, broker, _ = daily
    runner = make()
    assert runner.startup()
    runner.decide(SESSIONS[2])
    at(clock, broker, utc(SESSIONS[3], 9, 20))
    broker.fail_next = [Failure.TIMEOUT_BEFORE, Failure.TIMEOUT_BEFORE]
    runner.submit_pending()
    calls = broker.submit_calls
    account = broker.account
    monkeypatch.setattr(broker, "account", lambda: replace(account(), trading_blocked=True))
    runner._check_loss()
    runner.oms.sync()
    assert broker.submit_calls == calls
    assert runner.reconcile(clock.now).ok  # a warning, no halt
    runner.close()


def test_an_intraday_sleeve_reports_a_block_within_a_minute(held_over, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, broker, poll = held_over
    broker.expire_open()
    account = broker.account
    monkeypatch.setattr(broker, "account", lambda: replace(account(), trading_blocked=True))
    [exit_] = poll(30)  # the exit goes out first
    assert exit_.side is Side.SELL
    poll(31)
    assert alerts(runner).count("Alpaca has blocked the account") == 1


# ---------------------------------------------------------------- corrections of the order book
def test_after_a_correction_age_split_check_and_exit_use_the_new_count(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """AAA splits 2:1 on session 5. Entered, the position keeps its age, and the listed split no longer
    stops or marks its exit."""
    sell: Decision = [Order("AAA", Side.SELL, 424)]
    runner, clock, broker, _ = holding(daily, monkeypatch, {SESSIONS[5]: sell}, max_days=9)
    runner.data.actions = [split("AAA", SESSIONS[5], 2.0)]
    broker.quantities["AAA"] = 424
    at(clock, broker, utc(SESSIONS[5], 12, 0))
    runner.reconcile(clock.now)
    assert runner.halted()
    entry = correct.split(runner.oms, broker, "AAA", 2, 1, SESSIONS[5], "listed")
    correct.write(runner.oms, broker, entry)
    assert runner.halted()
    runner.resume()
    assert runner.recover()
    assert runner.opened_sessions() == {"AAA": SESSIONS[3], "CCC": SESSIONS[3]}
    assert evening(runner, clock, broker, 5) == 1
    known = alerts(runner)
    assert morning(runner, clock, broker, 6) == 1
    assert "after a split" not in alerts(runner)[len(known) :]
    assert broker.quantities == {"CCC": 495}


def test_a_sale_by_hand_is_no_fill_of_the_strategy(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, _ = holding(daily, monkeypatch, {})
    del broker.quantities["AAA"]
    broker.cash += 212 * 48.0
    at(clock, broker, utc(SESSIONS[4], 12, 0))
    runner.reconcile(clock.now)
    entry = correct.by_hand("AAA", Side.SELL, 212, 48.0, clock.now, "website")
    correct.write(runner.oms, broker, entry)
    assert runner.opened_sessions() == {"CCC": SESSIONS[3]}
    at(clock, broker, utc(SESSIONS[4], 16, 30))
    report = runner.end_of_day(SESSIONS[4])
    assert (report.fills, report.slippage_bps, report.open_positions) == (0, None, 1)


def test_after_resume_nothing_is_sent_before_the_startup_check(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """A halt is over, the books still differ: the next job checks first and halts the sleeve again."""
    runner, clock, broker, _ = holding(daily, monkeypatch, {})
    broker.quantities["AAA"] = 424
    at(clock, broker, utc(SESSIONS[4], 12, 0))
    runner.reconcile(clock.now)
    runner.resume()
    assert not runner.can_trade()
    assert not runner.recover()  # what every job does first
    assert runner.halted()
    broker.quantities["AAA"] = 212
    runner.resume()
    assert runner.recover()
    assert runner.can_trade()


def test_a_halt_by_another_process_counts_too(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """`paper eod` by hand may halt the sleeve, and a person resumes it."""
    runner, *_ = holding(daily, monkeypatch, {})
    assert runner.can_trade()
    runner.oms.set_value(HALT_KEY, "found by `paper eod`")
    assert not runner.recover()
    runner.oms.set_value(HALT_KEY, "")
    assert not runner.can_trade()
    assert runner.recover()


def test_a_split_entered_today_counts_once_and_its_exit_goes_out(daily) -> None:  # type: ignore[no-untyped-def]
    """Our book and Alpaca agree again, on the new number: no longer a sign that Alpaca shows the old one."""
    _, clock, broker, _ = daily
    service, _ = after_a_change(daily, 23.5, split("AAA", SESSIONS[4], 2.0))
    trip(service, clock)
    assert not service.halted()
    assert critical(service, "split listed")
    broker.quantities["AAA"] = 424
    service.reconcile(clock.now)
    assert "mismatch" in (service.halted() or "")
    correct.write(service.oms, broker, correct.split(service.oms, broker, "AAA", 2, 1, SESSIONS[4], "x"))
    service.resume()
    assert service.recover()
    trip(service, clock)
    assert not service.halted()
    broker.last_equity = broker.account().equity / 0.94  # 5% too much if AAA counts twice
    trip(service, clock)
    assert "daily loss limit" in (service.halted() or "")
    assert {o.symbol: o.quantity for o in broker.open_orders()}["AAA"] == 424
    assert working(broker) == {"AAA", "CCC"}


def test_a_new_symbol_entered_today_does_not_settle_a_split(daily) -> None:  # type: ignore[no-untyped-def]
    _, clock, broker, _ = daily
    service, _ = after_a_change(daily, 23.5, split("NEW", SESSIONS[4], 2.0))
    broker.quantities["NEW"] = broker.quantities.pop("AAA")
    broker.prices["NEW"], broker.last_closes["NEW"] = 23.5, 47.0
    service.reconcile(clock.now)
    correct.write(service.oms, broker, correct.new_symbol("AAA", "NEW", SESSIONS[4], "x"))
    service.resume()
    assert service.recover()
    broker.last_equity *= 1.2
    trip(service, clock)
    assert "daily loss limit" in (service.halted() or "")
    assert working(broker) == {"CCC"}


def test_after_a_split_and_a_sale_on_the_website_the_rest_is_protected(daily) -> None:  # type: ignore[no-untyped-def]
    """The runbook's way: 424 after the split, 212 sold by hand. The 212 left are new shares."""
    _, clock, broker, _ = daily
    service, _ = after_a_change(daily, 23.5, split("AAA", SESSIONS[4], 2.0))
    trip(service, clock)
    service.halt("a person looks")
    first = correct.split(service.oms, broker, "AAA", 2, 1, SESSIONS[4], "x", more=True)
    for enter in (correct.show, correct.write):  # 212: the old number, or what the sale left?
        with pytest.raises(correct.CorrectionError, match=r"from before the split.*--sold-meanwhile"):
            enter(service.oms, broker, first, more=True)
    assert service.oms.corrections() == []
    correct.show(service.oms, broker, first, more=True, sold=True)
    correct.write(service.oms, broker, first, more=True, sold=True)
    correct.write(service.oms, broker, correct.by_hand("AAA", Side.SELL, 212, 23.5, clock.now, "x"))
    service.resume()
    assert service.recover()
    broker.last_equity = broker.account().equity / 0.94
    trip(service, clock)
    assert working(broker) == {"AAA", "CCC"}


# ---------------------------------------------------------------- purchases that wait for the sales
SWAP: list[Order] = [
    Order("AAA", Side.SELL, 212), Order("CCC", Side.SELL, 495), Order("BBB", Side.BUY, 120), Order("DDD", Side.BUY, 99),
]  # fmt: skip
SOLD_AT = {"AAA": 48.0, "CCC": 19.5}
WAITS = {"BBB": OrderState.NEW, "DDD": OrderState.NEW}


def another(
    runner: SleeveRunner, broker: SimLiveBroker, clock: Clock, *, switch: bool = True
) -> SleeveRunner:
    """The runner after a restart, with a 20% gross limit that the two stocks held fill."""
    cfg = runner.cfg.model_copy(
        update={
            "buy_after_sells": BuyAfterSells() if switch else None,
            "risk": runner.cfg.risk.model_copy(update={"max_gross_exposure": 0.2}),
        }
    )
    runner.close()
    new = SleeveRunner(
        cfg, runner.run, runner.system, broker, runner.data, runner.alerter, CAL,
        now=clock, sleep=lambda _: None,
    )  # fmt: skip
    new.startup()
    return new


def full_book(daily, monkeypatch, *, switch: bool = True, orders: list[Order] = SWAP):  # type: ignore[no-untyped-def]
    """09:20 of session 4 has sent the sales; two purchases don't fit beside what is still held."""
    runner, clock, broker, script = holding(daily, monkeypatch, {SESSIONS[3]: orders})
    assert evening(runner, clock, broker, 3) == len(orders)
    broker.last_equity = broker.account().equity
    at(clock, broker, utc(SESSIONS[4], 9, 20))
    runner = another(runner, broker, clock, switch=switch)
    runner.submit_pending()
    assert runner.unfinished is None
    return runner, clock, broker, script


def poll(
    runner: SleeveRunner, clock: Clock, broker: SimLiveBroker, hour: int, minute: int, day: int = 4
) -> None:
    """The scheduler's minute job for a daily sleeve."""
    at(clock, broker, utc(SESSIONS[day], hour, minute, 8))
    last = runner._last_reconcile
    if (hour, minute) >= (9, 30) and (last is None or clock.now - last >= timedelta(minutes=15)):
        runner.check(clock.now)
    else:
        runner.watch(clock.now)


def bought(broker: SimLiveBroker) -> list[str]:
    return [o.request.symbol for o in broker.orders.values() if o.request.side is Side.BUY][
        2:
    ]  # after the first two


def not_bought(runner: SleeveRunner) -> list[str]:
    return [line for line in alerts(runner).splitlines() if " not made" in line]


def test_without_the_switch_a_purchase_that_does_not_fit_is_refused_at_once(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, _ = full_book(daily, monkeypatch, switch=False)
    assert states(runner) == {
        "AAA": OrderState.ACCEPTED, "CCC": OrderState.ACCEPTED,
        "BBB": OrderState.CANCELLED, "DDD": OrderState.CANCELLED,
    }  # fmt: skip
    broker.process(SOLD_AT)
    for minute in range(30, 45):
        poll(runner, clock, broker, 9, minute)
    runner.check_fills()
    assert bought(broker) == []
    assert not not_bought(runner)
    runner.close()


def test_purchases_wait_for_the_sales_and_go_out_from_0931(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, _ = full_book(daily, monkeypatch)
    assert states(runner) == {"AAA": OrderState.ACCEPTED, "CCC": OrderState.ACCEPTED, **WAITS}
    assert runner.unsent(SESSIONS[4]) == []  # no reason for another try before the open
    assert {o.symbol for o in runner.waiting()} == {"BBB", "DDD"}
    assert len(runner.oms.events("waits")) == 2
    broker.process(SOLD_AT)
    poll(runner, clock, broker, 9, 30)
    assert bought(broker) == []
    poll(runner, clock, broker, 9, 31)
    assert bought(broker) == ["BBB", "DDD"]  # the decision's order
    assert broker.orders[
        next(o.client_order_id for o in runner.oms.orders() if o.symbol == "BBB")
    ].request.limit_price
    broker.process({"BBB": 82.0, "DDD": 100.0})
    at(clock, broker, utc(SESSIONS[4], 9, 45))
    runner.check_fills()
    assert broker.quantities == {"BBB": 120, "DDD": 99}
    assert runner.halted() is None
    assert not not_bought(runner)
    assert runner.oms.events("veto") == []
    runner.close()


def test_a_waiting_purchase_uses_only_the_room_that_filled_sales_made(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """And never goes above the limit as the risk check measures it."""
    runner, clock, broker, _ = full_book(daily, monkeypatch)
    submit = broker.submit

    def measured(request: OrderRequest) -> BrokerOrder:
        closes = closes_on(3)
        held = sum(q * closes[s] for s, q in broker.quantities.items())
        working = sum(
            (o.quantity - o.filled_quantity) * closes[o.symbol]
            for o in broker.open_orders()
            if o.side is Side.BUY
        )
        assert held + working + request.quantity * closes[request.symbol] <= 0.2 * broker.account().equity
        view: BrokerOrder = submit(request)
        return view

    monkeypatch.setattr(broker, "submit", measured)
    sale = next(o for o in runner.oms.orders() if o.symbol == "AAA" and o.side is Side.SELL)
    ccc = next(o for o in runner.oms.orders() if o.symbol == "CCC" and o.side is Side.SELL)
    broker.fill(sale.client_order_id, 100, 48.0)
    poll(runner, clock, broker, 9, 31)
    assert bought(broker) == []  # 4,800 freed, 9,840 wanted
    broker.fill(sale.client_order_id, 112, 48.0)
    poll(runner, clock, broker, 9, 32)
    assert bought(broker) == ["BBB"]
    broker.process({"BBB": 82.0})
    broker.fill(ccc.client_order_id, 200, 19.5)
    poll(runner, clock, broker, 9, 33)
    assert bought(broker) == ["BBB"]
    broker.fill(ccc.client_order_id, 295, 19.5)
    poll(runner, clock, broker, 9, 34)
    assert bought(broker) == ["BBB", "DDD"]
    runner.close()


def test_the_last_new_purchase_is_at_0940_and_0945_cancels_the_rest(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, _ = full_book(daily, monkeypatch)
    poll(runner, clock, broker, 9, 31)
    broker.process({"AAA": 48.0})
    poll(runner, clock, broker, 9, 40)
    assert bought(broker) == ["BBB"]
    broker.process({"BBB": 82.0, "CCC": 19.5})
    for minute in (41, 44):
        poll(runner, clock, broker, 9, minute)
    assert bought(broker) == ["BBB"]
    assert not not_bought(runner)
    at(clock, broker, utc(SESSIONS[4], 9, 45))
    runner.check_fills()
    assert states(runner)["DDD"] is OrderState.CANCELLED
    [line] = not_bought(runner)
    assert "WARN" in line.upper()
    assert "buy 99 DDD" in alerts(runner)
    assert "BBB" not in alerts(runner)[alerts(runner).index("1 purchase not made") :]
    [(_, _, veto)] = runner.oms.events("veto")  # for the daily summary
    assert veto["rule"] == "gross"
    poll(runner, clock, broker, 9, 46)
    assert bought(broker) == ["BBB"]
    assert len(not_bought(runner)) == 1
    runner.close()


def test_an_order_for_the_last_minutes_sends_nothing_after_them(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """A slow first order: the second would go out after the last minute."""
    runner, clock, broker, _ = full_book(daily, monkeypatch)
    broker.process(SOLD_AT)
    submit = broker.submit

    def slow(request: OrderRequest) -> BrokerOrder:
        clock.now += timedelta(seconds=55)
        view: BrokerOrder = submit(request)
        return view

    monkeypatch.setattr(broker, "submit", slow)
    poll(runner, clock, broker, 9, 40)
    assert bought(broker) == ["BBB"]
    assert states(runner)["DDD"] is OrderState.NEW
    runner.close()


@pytest.mark.parametrize("what", ["position", "price_collar", "not_tradable", "order_value"])
def test_only_the_limits_that_sales_relieve_make_an_order_wait(daily, monkeypatch, what: str) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, _ = holding(daily, monkeypatch, {SESSIONS[3]: [Order("BBB", Side.BUY, 120)]})
    evening(runner, clock, broker, 3)
    at(clock, broker, utc(SESSIONS[4], 9, 20))
    runner = another(runner, broker, clock)
    if what == "not_tradable":
        broker.untradable.add("BBB")
    elif what == "price_collar":
        runner._prices["BBB"] = 60.0
    else:
        limit = {"position": {"max_position_fraction": 0.05}, "order_value": {"max_order_value": 100.0}}[what]
        runner.risk.limits = runner.risk.limits.model_copy(update=limit)
    assert runner.submit_pending() == 0
    assert states(runner) == {"BBB": OrderState.CANCELLED}
    assert f"order vetoed ({what})" in alerts(runner)
    runner.close()


def test_a_purchase_waits_for_buying_power(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, _ = holding(daily, monkeypatch, {SESSIONS[3]: [Order("BBB", Side.BUY, 5)]})
    evening(runner, clock, broker, 3)
    at(clock, broker, utc(SESSIONS[4], 9, 20))
    runner = another(runner, broker, clock)
    runner.risk.limits = runner.risk.limits.model_copy(update={"max_gross_exposure": 1.0})
    account = broker.account
    with monkeypatch.context() as m:
        m.setattr(broker, "account", lambda: replace(account(), buying_power=100.0))
        assert runner.submit_pending() == 0
        assert states(runner) == {"BBB": OrderState.NEW}
        assert "vetoed" not in alerts(runner)  # it is not refused yet
        poll(runner, clock, broker, 9, 31)
        assert states(runner) == {"BBB": OrderState.NEW}
    poll(runner, clock, broker, 9, 32)
    assert states(runner) == {"BBB": OrderState.ACCEPTED}
    runner.close()


@pytest.mark.parametrize("what", ["stop", "halt", "blocked", "split", "no_entries", "resumed"])
def test_every_check_runs_again_before_a_waiting_purchase(daily, monkeypatch, what: str) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, _ = full_book(daily, monkeypatch)
    broker.process(SOLD_AT)
    account = broker.account
    if what == "stop":
        (runner.paper.state_dir / "STOP").write_text("")
    elif what in ("halt", "resumed"):
        runner.halt("test")
        if what == "resumed":
            runner.resume()
    elif what == "blocked":
        monkeypatch.setattr(broker, "account", lambda: replace(account(), trading_blocked=True))
    elif what == "no_entries":
        runner.risk.no_entries = "the cost table is broken"
    else:
        runner.data.actions = [split(s, SESSIONS[4], 0.1) for s in ("BBB", "DDD")]
    for minute in range(31, 41):
        poll(runner, clock, broker, 9, minute)
    assert bought(broker) == []
    assert states(runner)["BBB"] is states(runner)["DDD"] is OrderState.CANCELLED
    if what == "split":
        assert "order not sent: split or new symbol" in alerts(runner)
    if what == "blocked":
        assert "Alpaca has blocked the account" in alerts(runner)
    runner.close()


def test_a_stop_file_between_two_waiting_purchases_stops_the_second(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, _ = full_book(daily, monkeypatch)
    broker.process(SOLD_AT)
    submit = broker.submit

    def then_stop(request: OrderRequest) -> BrokerOrder:
        (runner.paper.state_dir / "STOP").write_text("")
        view: BrokerOrder = submit(request)
        return view

    monkeypatch.setattr(broker, "submit", then_stop)
    poll(runner, clock, broker, 9, 31)
    assert bought(broker) == ["BBB"]
    poll(runner, clock, broker, 9, 32)
    assert bought(broker) == ["BBB"]
    assert states(runner)["DDD"] is OrderState.CANCELLED
    runner.close()


def test_a_loss_beyond_the_limit_stops_waiting_purchases_at_the_first_look(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, _ = full_book(daily, monkeypatch)
    poll(runner, clock, broker, 9, 30)
    broker.process(SOLD_AT)
    broker.last_equity = 200_000
    poll(runner, clock, broker, 9, 31)
    assert bought(broker) == []
    assert runner.halted() is None  # confirmed a minute later, as always
    poll(runner, clock, broker, 9, 32)
    assert "daily loss limit" in (runner.halted() or "")
    assert bought(broker) == []
    assert states(runner)["DDD"] is OrderState.CANCELLED
    runner.close()


def test_splits_without_an_answer_hold_the_waiting_purchases_back(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, _ = full_book(daily, monkeypatch)
    broker.process(SOLD_AT)
    runner.data.actions_fail = TimeoutError("no answer in 10 s")
    poll(runner, clock, broker, 9, 31)
    assert bought(broker) == []
    assert "split check failed" not in alerts(runner)
    runner.data.actions_fail = None
    poll(runner, clock, broker, 9, 32)
    assert bought(broker) == ["BBB", "DDD"]
    runner.close()


@pytest.mark.parametrize("arrives", [True, False])
def test_no_answer_stops_the_waiting_purchases_until_resolved(daily, monkeypatch, arrives: bool) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, _ = full_book(daily, monkeypatch)
    broker.process(SOLD_AT)
    with monkeypatch.context() as m:
        lost(broker, m, arrives=arrives)
        poll(runner, clock, broker, 9, 31)
        assert states(runner)["BBB"] is OrderState.SUBMITTED
        poll(runner, clock, broker, 9, 32)
        assert states(runner)["DDD"] is OrderState.NEW
        assert "failed" not in alerts(runner)
    get = broker.get_order
    bbb = next(o.client_order_id for o in runner.oms.orders() if o.symbol == "BBB")
    with monkeypatch.context() as m:  # Alpaca answers, but doesn't take the order either
        m.setattr(broker, "get_order", lambda cid: None if cid == bbb else get(cid))
        m.setattr(broker, "submit", lambda _: down())
        poll(runner, clock, broker, 9, 33)
    assert states(runner)["DDD"] is OrderState.NEW
    poll(runner, clock, broker, 9, 34)
    assert bought(broker) == ["BBB", "DDD"]  # one each
    runner.close()


def test_an_order_without_an_answer_counts_as_working(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, _ = full_book(daily, monkeypatch)
    broker.process({"AAA": 48.0})
    broker.fail_next = [Failure.UNAVAILABLE]
    poll(runner, clock, broker, 9, 31)
    order = next(o for o in runner.oms.orders() if o.symbol == "DDD")
    assert [o.symbol for o in runner._risk_ctx(order.client_order_id).open_orders] == ["CCC", "BBB"]
    runner.close()


def test_a_restart_before_the_deadline_goes_on(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, _ = full_book(daily, monkeypatch)
    broker.process({"AAA": 48.0})
    poll(runner, clock, broker, 9, 31)
    broker.process({"BBB": 82.0, "CCC": 19.5})
    at(clock, broker, utc(SESSIONS[4], 9, 33))
    runner = another(runner, broker, clock)
    assert [o.symbol for o in runner.waiting()] == ["DDD"]
    poll(runner, clock, broker, 9, 33)
    assert bought(broker) == ["BBB", "DDD"]
    assert "vetoed" not in alerts(runner)
    runner.close()


@pytest.mark.parametrize("switch", [True, False])
@pytest.mark.parametrize("back", [(4, 9, 45), (4, 11, 0), (4, 16, 20), (5, 9, 20), (5, 9, 35), (6, 9, 20)])
def test_after_the_deadline_a_waiting_purchase_never_goes_out(daily, monkeypatch, back, switch: bool) -> None:  # type: ignore[no-untyped-def]
    """A restart then, with the switch still on or not."""
    runner, clock, broker, _ = full_book(daily, monkeypatch)
    broker.process(SOLD_AT)
    day, *when = back
    at(clock, broker, utc(SESSIONS[day], *when))
    runner = another(runner, broker, clock, switch=switch)
    assert states(runner)["BBB"] is states(runner)["DDD"] is OrderState.CANCELLED
    assert len(not_bought(runner)) == 1
    runner.submit_pending()
    poll(runner, clock, broker, 9, 35, day=day)
    assert bought(broker) == []
    runner.close()


@pytest.mark.parametrize("job", ["watch", "check", "decide", "submit"])
def test_a_computer_asleep_over_the_deadline_sends_nothing_old(daily, monkeypatch, job: str) -> None:  # type: ignore[no-untyped-def]
    """The same process wakes up: whichever job comes first cancels them, also under a halt."""
    runner, clock, broker, _ = full_book(daily, monkeypatch)
    broker.process(SOLD_AT)
    if job == "watch":
        at(clock, broker, utc(SESSIONS[4], 10, 0))
        runner.watch(clock.now)
    elif job == "check":
        at(clock, broker, utc(SESSIONS[4], 10, 0))
        monkeypatch.setattr(broker, "account", down)
        with pytest.raises(BrokerUnavailableError):
            runner.check(clock.now)
    elif job == "decide":
        evening(runner, clock, broker, 4)
    else:
        at(clock, broker, utc(SESSIONS[5], 9, 20))
        assert runner.submit_pending() == 0
    assert waiting(runner) == []
    assert bought(broker) == []
    assert len(not_bought(runner)) == 1
    runner.close()


def test_a_network_down_until_after_the_fill_check_buys_nothing(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, _ = full_book(daily, monkeypatch)
    broker.process(SOLD_AT)
    poll(runner, clock, broker, 9, 30)
    for name in ("get_order", "account", "positions", "open_orders", "submit"):
        monkeypatch.setattr(broker, name, down)
    for minute in range(31, 45):
        with suppress(BrokerUnavailableError):  # the quarter-hour check, alerted by the scheduler
            poll(runner, clock, broker, 9, minute)
    at(clock, broker, utc(SESSIONS[4], 9, 45))
    with pytest.raises(BrokerUnavailableError):
        runner.check_fills()
    assert waiting(runner) == []
    assert "no network" in alerts(runner)  # why
    assert len(not_bought(runner)) == 1
    runner.close()


def test_a_second_try_before_the_open_keeps_what_waits(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, _ = full_book(daily, monkeypatch)
    at(clock, broker, utc(SESSIONS[4], 9, 22))
    assert runner.submit_pending(again=True) == 0
    assert runner.unfinished is None
    assert {o.symbol for o in runner.waiting()} == {"BBB", "DDD"}
    assert len(runner.oms.events("waits")) == 2  # noted once
    runner.close()


def test_a_shortened_session_and_a_late_open_follow_the_calendar(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, _, _, _ = full_book(daily, monkeypatch)
    short = date(2026, 12, 24)  # closes at 13:00, opens as always
    assert [m for m in range(20, 60) if runner._buying_time(utc(short, 9, m, 8))] == list(range(31, 41))
    assert not runner._buying_time(utc(date(2026, 12, 25), 9, 35))
    real = CAL.open_close(SESSIONS[4])
    late = (real[0] + pd.Timedelta(minutes=5), real[1])
    monkeypatch.setattr(runner.calendar, "open_close", lambda _: late)
    # the fill check at 09:45 ends it in any case
    assert [m for m in range(20, 60) if runner._buying_time(utc(SESSIONS[4], 9, m, 8))] == list(range(36, 45))
    runner.close()


def test_waiting_purchases_stay_far_below_the_request_limit(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Alpaca allows 200 a minute for an account, we allow ourselves 190."""
    runner, clock, broker, _ = full_book(daily, monkeypatch)
    count, inside = [0], [False]
    for name in ("get_order", "account", "positions", "open_orders", "submit", "asset", "clock", "cancel"):
        real = getattr(broker, name)

        def counted(*a: Any, real: Any = real) -> Any:
            if inside[0]:  # the simulated broker calling itself
                return real(*a)
            count[0], inside[0] = count[0] + 1, True
            try:
                return real(*a)
            finally:
                inside[0] = False

        monkeypatch.setattr(broker, name, counted)
    poll(runner, clock, broker, 9, 30)
    count[0] = 0
    asked = len(runner.data.asked)
    poll(runner, clock, broker, 9, 31)  # nothing filled: both checked and refused again
    assert count[0] == 2 + 2 + 2 * 3  # two open sales, equity and positions, three for each purchase
    assert len(runner.data.asked) == asked + 1
    broker.process(SOLD_AT)
    count[0] = 0
    poll(runner, clock, broker, 9, 32)
    assert count[0] == 2 + 1 + 2 * 4  # sent as well; splits are known by now
    assert 10 + 2 + 10 * 4 < 190 / 3  # the champion's ten sales and ten purchases, by the same count
    runner.close()


def silent_at_0940(daily, monkeypatch, *, arrives: bool = False):  # type: ignore[no-untyped-def]
    """BBB goes out in the last minute, and neither the answer nor a look for it gets through."""
    runner, clock, broker, script = full_book(daily, monkeypatch)
    broker.process(SOLD_AT)
    with monkeypatch.context() as m:
        lost(broker, m, arrives=arrives)
        poll(runner, clock, broker, 9, 40)
    assert states(runner)["BBB"] is OrderState.SUBMITTED
    assert states(runner)["DDD"] is OrderState.NEW
    return runner, clock, broker, script


@pytest.mark.parametrize("restart", [True, False])
@pytest.mark.parametrize("back", [(9, 41), (9, 44), (9, 45), (10, 0), (14, 0)])
def test_a_waiting_purchase_without_an_answer_is_not_sent_again_after_the_deadline(  # type: ignore[no-untyped-def]
    daily, monkeypatch, back: tuple[int, int], restart: bool
) -> None:
    runner, clock, broker, _ = silent_at_0940(daily, monkeypatch)
    calls = broker.submit_calls
    if restart:
        at(clock, broker, utc(SESSIONS[4], *back))
        runner = another(runner, broker, clock)
    poll(runner, clock, broker, *back)
    runner.reconcile(clock.now)
    at(clock, broker, utc(SESSIONS[4], 14, 30))
    runner.check(clock.now)
    assert broker.submit_calls == calls
    assert runner.halted() is None
    assert states(runner)["BBB"] is OrderState.SUBMITTED  # it may still turn up
    assert states(runner)["DDD"] is OrderState.CANCELLED
    [line] = not_bought(runner)  # one alert for both
    assert "2 purchases not made or not confirmed" in line
    assert "buy 120 BBB (no answer" in line
    runner.close()


@pytest.mark.parametrize("arrives", [True, False])
def test_an_outage_over_the_fill_check_sends_nothing_afterwards(daily, monkeypatch, arrives: bool) -> None:  # type: ignore[no-untyped-def]
    """What did reach Alpaca is cancelled when it turns up."""
    runner, clock, broker, _ = silent_at_0940(daily, monkeypatch, arrives=arrives)
    calls = broker.submit_calls
    with monkeypatch.context() as m:
        for name in ("get_order", "account", "positions", "open_orders", "submit"):
            m.setattr(broker, name, down)
        at(clock, broker, utc(SESSIONS[4], 9, 45))
        with pytest.raises(BrokerUnavailableError):
            runner.check_fills()
    poll(runner, clock, broker, 10, 0)
    assert broker.submit_calls == calls
    assert broker.open_orders() == []
    assert states(runner)["BBB"] is (OrderState.CANCELLED if arrives else OrderState.SUBMITTED)
    assert runner.halted() is None
    assert len(not_bought(runner)) == 1
    runner.close()


def test_a_purchase_that_did_arrive_in_the_last_minute_is_an_ordinary_one(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Found at 09:41: no false alarm about a refused order."""
    runner, clock, broker, _ = silent_at_0940(daily, monkeypatch, arrives=True)
    broker.process({"BBB": 82.0})
    poll(runner, clock, broker, 9, 41)
    at(clock, broker, utc(SESSIONS[4], 9, 45))
    runner.check_fills()
    assert broker.quantities == {"BBB": 120}
    assert "refused order was filled" not in alerts(runner)
    [line] = not_bought(runner)
    assert "1 purchase not made" in line
    runner.close()


def test_flatten_by_hand_does_not_send_a_silent_purchase_again(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """`wf paper flatten` syncs in a process of its own, which starts no job."""
    runner, clock, broker, _ = silent_at_0940(daily, monkeypatch)
    calls = broker.submit_calls
    at(clock, broker, utc(SESSIONS[4], 11, 0))
    runner.flatten("by hand", by_hand=True)
    runner.oms.sync()
    assert broker.submit_calls == calls
    runner.close()


def test_a_refused_order_without_an_answer_does_not_block_the_basket(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, _ = full_book(daily, monkeypatch)
    broker.process(SOLD_AT)

    other = OrderIntent(
        SESSIONS[3], utc(SESSIONS[3], 0, 0), "AAA", Side.BUY, 1, LiveOrderKind.LIMIT, LiveTif.DAY, 48.0, 49.0, None,
    )  # fmt: skip
    stored = runner.oms.create(other)
    broker.fail_next = [Failure.UNAVAILABLE]
    runner.oms.send(stored.client_order_id)
    runner._refuse(next(o for o in runner.oms.orders() if o.client_order_id == stored.client_order_id))
    poll(runner, clock, broker, 9, 31)
    assert bought(broker) == ["BBB", "DDD"]
    assert other.symbol in [o.symbol for o in runner._risk_ctx("").open_orders]  # still counted
    runner.close()


def test_splits_are_asked_once_after_the_open_and_again_after_a_failure(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker, _ = full_book(daily, monkeypatch)
    asked = len(runner.data.asked)
    runner.data.actions_fail = TimeoutError("no answer in 10 s")
    poll(runner, clock, broker, 9, 31)
    poll(runner, clock, broker, 9, 32)
    assert len(runner.data.asked) == asked + 2
    runner.data.actions_fail = None
    poll(runner, clock, broker, 9, 33)
    assert len(runner.data.asked) == asked + 3
    broker.process({"AAA": 48.0})
    poll(runner, clock, broker, 9, 34)
    broker.process({"BBB": 82.0, "CCC": 19.5})
    poll(runner, clock, broker, 9, 35)  # fewer stocks than were asked about
    assert bought(broker) == ["BBB", "DDD"]
    assert len(runner.data.asked) == asked + 3
    runner.close()


def test_the_switch_is_for_daily_sleeves(tmp_path: Path, orb_run: RunConfig) -> None:
    system = system_for(tmp_path)
    cfg = sleeve_cfg(system, "orb_probe").model_copy(update={"buy_after_sells": BuyAfterSells()})
    clock = Clock(utc(SESSIONS[0], 9, 0))
    data = FakeData(daily_frame(CLOSES, SESSIONS), StrategyEnv(symbols=("AAA",), calendar=CAL), clock)
    with pytest.raises(ValueError, match="daily"):
        SleeveRunner(
            cfg, orb_run, system, SimLiveBroker(), data, alerter_for(tmp_path, clock), CAL, now=clock
        )


def test_a_waiting_purchase_that_turns_up_unfilled_before_the_fill_check_is_named(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Given up at 09:41, on Alpaca's desk at 09:42, cancelled at once: 09:45 tells it with the others."""
    runner, clock, broker, _ = silent_at_0940(daily, monkeypatch)
    poll(runner, clock, broker, 9, 41)
    order = next(o for o in runner.oms.orders() if o.symbol == "BBB")
    broker.submit(order.request())
    poll(runner, clock, broker, 9, 42)
    assert states(runner)["BBB"] is OrderState.CANCELLED
    assert not not_bought(runner)
    at(clock, broker, utc(SESSIONS[4], 9, 45))
    runner.check_fills()
    poll(runner, clock, broker, 9, 46)
    [line] = not_bought(runner)
    assert "2 purchases not made" in line
    assert "buy 120 BBB (arrived late" in line
    runner.close()


# ---------------------------------------------------------------- ordinary orders without an answer
SELL_AAA: list[Order] = [Order("AAA", Side.SELL, 212)]
BUY_BBB: list[Order] = [Order("BBB", Side.BUY, 5)]


def silent_at_0920(daily, monkeypatch, orders: list[Order], *, arrives: bool = False, max_days: int = 5):  # type: ignore[no-untyped-def]
    """An order went out at 09:20; neither its answer nor a look for it got through."""
    runner, clock, broker, _ = holding(daily, monkeypatch, {SESSIONS[3]: orders}, max_days)
    evening(runner, clock, broker, 3)
    broker.last_equity = broker.account().equity
    at(clock, broker, utc(SESSIONS[4], 9, 20))
    with monkeypatch.context() as m:
        lost(broker, m, arrives=arrives)
        with pytest.raises(BrokerUnavailableError):
            runner.submit_pending()
    assert [o.state for o in runner.oms.orders(session=SESSIONS[3])] == [OrderState.SUBMITTED]
    return runner, clock, broker


def told(runner: SleeveRunner, level: str, title: str = "without an answer") -> list[str]:
    rows = map(json.loads, alerts(runner).splitlines())
    return [r["body"] for r in rows if r["level"] == level and title in r["title"]]


@pytest.mark.parametrize("restart", [True, False])
@pytest.mark.parametrize("back", [(9, 45), (9, 46), (10, 0), (15, 59), (16, 30)])
@pytest.mark.parametrize("orders", [SELL_AAA, BUY_BBB])
def test_an_order_without_an_answer_is_given_up_at_the_fill_check(  # type: ignore[no-untyped-def]
    daily, monkeypatch, orders: list[Order], back: tuple[int, int], restart: bool
) -> None:
    runner, clock, broker = silent_at_0920(daily, monkeypatch, orders)
    calls = broker.submit_calls
    at(clock, broker, utc(SESSIONS[4], *back))
    if restart:
        runner.close()
        runner = SleeveRunner(
            runner.cfg, runner.run, runner.system, broker, runner.data, runner.alerter, CAL, now=clock
        )
        assert runner.startup()
    if back == (9, 45):
        runner.check_fills()
    elif back == (16, 30):
        runner.end_of_day(SESSIONS[4])
    else:
        poll(runner, clock, broker, *back)
    at(clock, broker, utc(SESSIONS[4], 16, 35))  # after the close: no halt either
    assert runner.reconcile(clock.now).ok
    assert broker.submit_calls == calls
    assert runner.halted() is None
    if orders is SELL_AAA:
        [body] = told(runner, "critical")
        assert "sell 212 AAA" in body
        assert "stays held" in body
        assert "Nothing has to be done" in body
        assert f"evening of {SESSIONS[7]}" in body  # opened in session 3, at most five sessions
    else:
        [body] = told(runner, "warn")
        assert "buy 5 BBB" in body
        assert not told(runner, "critical", "")
    runner.close()


@pytest.mark.parametrize("filled", [True, False])
def test_an_order_that_did_arrive_is_an_ordinary_one(daily, monkeypatch, filled: bool) -> None:  # type: ignore[no-untyped-def]
    """Asleep to 10:00. Filled at the open: nothing to tell. Still open: cancelled, as 09:45 would have."""
    runner, clock, broker = silent_at_0920(daily, monkeypatch, SELL_AAA, arrives=True)
    if filled:
        broker.process({"AAA": 48.0})
    poll(runner, clock, broker, 10, 0)
    assert broker.open_orders() == []
    assert states(runner)["AAA"] is (OrderState.FILLED if filled else OrderState.CANCELLED)
    assert ("AAA" in broker.quantities) is not filled
    assert runner.halted() is None
    assert told(runner, "critical", "") == []
    runner.close()


def test_an_outage_over_the_fill_check_gives_up_when_the_network_is_back(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Not found then, it may still turn up: it is cancelled at once."""
    runner, clock, broker = silent_at_0920(daily, monkeypatch, SELL_AAA)
    [order] = runner.oms.orders(session=SESSIONS[3])
    with monkeypatch.context() as m:
        for name in ("get_order", "account", "positions", "open_orders", "submit"):
            m.setattr(broker, name, down)
        at(clock, broker, utc(SESSIONS[4], 9, 45))
        with pytest.raises(BrokerUnavailableError):
            runner.check_fills()
        with suppress(BrokerUnavailableError):
            poll(runner, clock, broker, 9, 46)
        assert not told(runner, "critical")
    calls = broker.submit_calls
    poll(runner, clock, broker, 9, 51)
    assert broker.submit_calls == calls
    assert len(told(runner, "critical")) == 1
    broker.submit(order.request())  # it was on its way all the time
    runner.reconcile(clock.now)
    assert broker.open_orders() == []
    assert states(runner)["AAA"] is OrderState.CANCELLED
    assert runner.halted() is None
    runner.close()


def test_the_holding_limit_sells_again_what_was_given_up(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Held since session 3, two sessions at most: the evening of session 4 decides the exit again."""
    runner, clock, broker = silent_at_0920(daily, monkeypatch, SELL_AAA, max_days=2)
    poll(runner, clock, broker, 10, 0)
    [body] = told(runner, "critical")
    assert f"evening of {SESSIONS[4]}" in body
    evening(runner, clock, broker, 4)
    assert ("AAA", Side.SELL, 212, SESSIONS[4]) in waiting(runner)
    morning(runner, clock, broker, 5)
    assert "AAA" not in broker.quantities
    assert runner.halted() is None
    runner.close()


def test_exits_of_flatten_and_stops_are_never_given_up(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker = silent_at_0920(daily, monkeypatch, SELL_AAA)
    [order] = runner.oms.orders(session=SESSIONS[3])
    at(clock, broker, utc(SESSIONS[4], 10, 0))
    assert runner._past_fill_check(order)
    assert not runner._past_fill_check(replace(order, stop_price=45.0))
    assert not runner._past_fill_check(replace(order, tif=LiveTif.GTC))
    runner._mark_flattened(order)
    assert not runner._past_fill_check(order)
    calls = broker.submit_calls
    poll(runner, clock, broker, 10, 0)
    assert broker.submit_calls == calls + 1
    runner.close()


def test_intraday_orders_are_not_given_up(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker = silent_at_0920(daily, monkeypatch, SELL_AAA)
    [order] = runner.oms.orders(session=SESSIONS[3])
    at(clock, broker, utc(SESSIONS[4], 10, 0))
    runner.intraday = True
    assert not runner._past_fill_check(order)
    calls = broker.submit_calls
    runner.oms.sync()
    assert broker.submit_calls == calls + 1
    runner.close()


@pytest.mark.parametrize("what", ["risk", "split", "stop", "fine"])
@pytest.mark.parametrize("minute", [30, 44])
def test_a_resend_after_the_open_passes_every_check(daily, monkeypatch, minute: int, what: str) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker = silent_at_0920(daily, monkeypatch, BUY_BBB)
    if what == "risk":
        runner.risk.limits = runner.risk.limits.model_copy(update={"max_order_value": 1.0})
    elif what == "split":
        runner.data.actions = [split("BBB", SESSIONS[4], 0.1)]
    elif what == "stop":
        (runner.paper.state_dir / "STOP").write_text("")
    calls = broker.submit_calls
    poll(runner, clock, broker, 9, minute)
    assert broker.submit_calls == calls + (what == "fine")
    if what == "risk":
        assert "order vetoed (order_value)" in alerts(runner)
    if what == "split":
        assert "order not sent: split or new symbol" in alerts(runner)
    if what != "stop":
        assert runner.halted() is None
    runner.close()


@pytest.mark.parametrize("orders", [SELL_AAA, BUY_BBB])
def test_a_resend_without_an_answer_about_splits(daily, monkeypatch, orders: list[Order]) -> None:  # type: ignore[no-untyped-def]
    """A sale goes out with an alert, as at 09:20; a purchase waits for the next minute."""
    runner, clock, broker = silent_at_0920(daily, monkeypatch, orders)
    runner.data.actions_fail = TimeoutError("no answer in 10 s")
    calls = broker.submit_calls
    poll(runner, clock, broker, 9, 30)
    sale = orders is SELL_AAA
    assert broker.submit_calls == calls + sale
    assert bool(told(runner, "critical", "split check failed")) is sale
    runner.data.actions_fail = None
    poll(runner, clock, broker, 9, 31)
    assert broker.submit_calls == calls + 1
    runner.close()


def test_a_resend_waits_while_a_loss_is_looked_at_twice(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker = silent_at_0920(daily, monkeypatch, BUY_BBB)
    calls = broker.submit_calls
    broker.last_equity = 200_000
    poll(runner, clock, broker, 9, 30)
    assert runner.halted() is None
    assert broker.submit_calls == calls
    runner.close()


# ---------------------------------------------------------------- closing what was given up
def sell_out(
    runner: SleeveRunner, clock: Clock, broker: SimLiveBroker, how: str, hour: int, minute: int
) -> None:
    """The loss limit trips (two looks), or a person asks."""
    if how == "loss":
        broker.last_equity = 200_000
        poll(runner, clock, broker, hour, minute)
        poll(runner, clock, broker, hour, minute + 1)
        assert "daily loss limit" in (runner.halted() or "")
    else:
        at(clock, broker, utc(SESSIONS[4], hour, minute))
        assert runner.flatten("by hand", by_hand=True) == 2


def sold(broker: SimLiveBroker, symbol: str) -> float:
    return sum(
        o.filled for o in broker.orders.values() if o.request.symbol == symbol and o.request.side is Side.SELL
    )


@pytest.mark.parametrize("how", ["loss", "hand"])
@pytest.mark.parametrize("when", [(9, 31), (10, 0), (11, 15)])
@pytest.mark.parametrize("late", [False, True])
def test_a_lost_sale_is_closed_the_same_day_and_never_twice(  # type: ignore[no-untyped-def]
    daily, monkeypatch, how: str, when: tuple[int, int], late: bool
) -> None:
    """Under its own id: Alpaca takes an id once, so the first request may arrive (`late`) and sells nothing."""
    runner, clock, broker = silent_at_0920(daily, monkeypatch, SELL_AAA)
    broker.allow_short = True  # a double sale must show
    [order] = runner.oms.orders(session=SESSIONS[3])
    if when > (9, 45):
        poll(runner, clock, broker, 9, 45)
        assert len(told(runner, "critical")) == 1
    broker.prices["AAA"] = 40.0  # far below the old limit
    sell_out(runner, clock, broker, how, *when)
    if late:
        with pytest.raises(DuplicateOrderError):
            broker.submit(order.request())
    broker.process({"AAA": 40.0, "CCC": 19.5})
    runner.reconcile(clock.now)
    assert broker.quantities == runner.oms.expected_positions() == {}
    assert sold(broker, "AAA") == 212
    assert "unclear" not in alerts(runner)
    assert "refused order was filled" not in alerts(runner)
    if how == "loss":
        poll(runner, clock, broker, 13, 0)
        assert runner.oms.get_value(LOSS_KEY) == f"{SESSIONS[4]} done"
    runner.close()


def test_a_lost_trim_is_replaced_by_the_whole_exit(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker = silent_at_0920(daily, monkeypatch, [Order("AAA", Side.SELL, 50)])
    broker.allow_short = True
    poll(runner, clock, broker, 9, 45)
    sell_out(runner, clock, broker, "hand", 11, 30)
    broker.process({"AAA": 48.0, "CCC": 19.5})
    runner.reconcile(clock.now)
    assert broker.quantities == {}
    assert sold(broker, "AAA") == 212
    runner.close()


def test_a_lost_sale_that_gets_no_answer_again_is_repeated_by_the_loss_exit(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker = silent_at_0920(daily, monkeypatch, SELL_AAA)
    broker.allow_short = True
    poll(runner, clock, broker, 9, 45)
    broker.last_equity = 200_000
    poll(runner, clock, broker, 11, 15)
    broker.fail_next = [Failure.TIMEOUT_BEFORE]
    poll(runner, clock, broker, 11, 16)
    assert runner.oms.get_value(LOSS_KEY) == f"{SESSIONS[4]} pending"
    poll(runner, clock, broker, 11, 17)
    broker.process({"AAA": 48.0, "CCC": 19.5})
    poll(runner, clock, broker, 11, 18)
    assert broker.quantities == {}
    assert sold(broker, "AAA") == 212
    runner.close()


@pytest.mark.parametrize("hour", [9, 10])
def test_a_lost_purchase_does_not_keep_a_position_open(daily, monkeypatch, hour: int) -> None:  # type: ignore[no-untyped-def]
    """A top-up of AAA: it can't make a short position, and is cancelled if it turns up."""
    runner, clock, broker = silent_at_0920(daily, monkeypatch, [Order("AAA", Side.BUY, 2)])
    [order] = runner.oms.orders(session=SESSIONS[3])
    if hour == 10:
        poll(runner, clock, broker, 9, 45)
    sell_out(runner, clock, broker, "loss", hour, 31)
    broker.process({"AAA": 48.0, "CCC": 19.5})
    poll(runner, clock, broker, hour, 33)
    assert broker.quantities == {}
    assert runner.oms.get_value(LOSS_KEY) == f"{SESSIONS[4]} done"
    broker.submit(order.request())
    poll(runner, clock, broker, hour, 34)
    assert broker.open_orders() == []
    assert len(told(runner, "warn")) == 1
    runner.close()


@pytest.mark.parametrize("orders", [SELL_AAA, BUY_BBB])
def test_an_order_told_as_given_up_is_told_only_once(daily, monkeypatch, orders: list[Order]) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker = silent_at_0920(daily, monkeypatch, orders)
    poll(runner, clock, broker, 9, 45)
    at(clock, broker, utc(SESSIONS[5], 9, 20))
    assert runner.reconcile(clock.now).ok
    assert runner.oms.orders(open_only=True) == []
    assert "never reached the broker" not in alerts(runner)
    runner.close()


@pytest.mark.parametrize("what", ["late", "stop", "halt", "silent"])
def test_sending_again_stops_between_two_orders(daily, monkeypatch, what: str) -> None:  # type: ignore[no-untyped-def]
    two = [Order("BBB", Side.BUY, 5), Order("DDD", Side.BUY, 5)]
    runner, clock, broker, _ = holding(daily, monkeypatch, {SESSIONS[3]: two})
    evening(runner, clock, broker, 3)
    broker.last_equity = broker.account().equity
    at(clock, broker, utc(SESSIONS[4], 9, 20))
    broker.fail_next = [Failure.TIMEOUT_BEFORE] * 2
    runner.submit_pending()
    assert set(states(runner).values()) == {OrderState.SUBMITTED}
    submit, calls = broker.submit, broker.submit_calls

    def then(request: OrderRequest) -> BrokerOrder:
        if what == "late":
            clock.now += timedelta(minutes=1)
        elif what == "stop":
            (runner.paper.state_dir / "STOP").write_text("")
        elif what == "halt":
            runner.oms.set_value(HALT_KEY, "by another process")
        else:
            broker.fail_next = [Failure.TIMEOUT_BEFORE]
        view: BrokerOrder = submit(request)
        return view

    monkeypatch.setattr(broker, "submit", then)
    poll(runner, clock, broker, 9, 44)
    assert broker.submit_calls == calls + 1
    runner.close()


def test_a_refused_order_that_turns_up_after_the_fill_check_is_cancelled_within_a_minute(  # type: ignore[no-untyped-def]
    daily, monkeypatch
) -> None:
    runner, clock, broker = silent_at_0920(daily, monkeypatch, BUY_BBB)
    [order] = runner.oms.orders(session=SESSIONS[3])
    poll(runner, clock, broker, 9, 45)
    broker.submit(order.request())
    poll(runner, clock, broker, 9, 46)
    assert broker.open_orders() == []
    runner.close()


def test_a_sale_without_an_answer_goes_out_again_under_the_entry_ban(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker = silent_at_0920(daily, monkeypatch, SELL_AAA)
    runner.risk.no_entries = "the cost table is broken"
    calls = broker.submit_calls
    poll(runner, clock, broker, 9, 31)
    assert broker.submit_calls == calls + 1
    assert states(runner) == {"AAA": OrderState.ACCEPTED}
    assert runner.halted() is None
    runner.close()


def test_the_alert_for_a_lost_purchase_leaves_the_next_decision_open(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    runner, clock, broker = silent_at_0920(daily, monkeypatch, BUY_BBB)
    poll(runner, clock, broker, 9, 45)
    assert "may order it again at its next decision, this evening at the earliest" in told(runner, "warn")[0]
    runner.close()


def test_flatten_after_the_close_leaves_a_lost_sale_given_up(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Nothing can be sent any more: without its mark the order would halt the sleeve at the next reconcile."""
    runner, clock, broker = silent_at_0920(daily, monkeypatch, SELL_AAA)
    poll(runner, clock, broker, 9, 45)
    calls = broker.submit_calls
    at(clock, broker, utc(SESSIONS[4], 16, 10))
    runner.flatten("by hand", by_hand=True)
    assert "AAA is unclear" in " ".join(runner.not_closed)
    assert not [
        o for o in broker.orders.values() if o.request.symbol == "AAA" and o.request.side is Side.SELL
    ]
    assert broker.submit_calls == calls + 1  # CCC only
    at(clock, broker, utc(SESSIONS[4], 16, 30))
    report = runner.reconcile(clock.now)
    assert "held_order" not in report.summary()
    assert runner.halted() is None
    runner.close()


def test_a_process_killed_while_it_takes_a_lost_sale_over(daily, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Marked as an exit, still marked as refused: the next try sells it."""
    runner, clock, broker = silent_at_0920(daily, monkeypatch, SELL_AAA)
    broker.allow_short = True
    poll(runner, clock, broker, 9, 45)
    at(clock, broker, utc(SESSIONS[4], 11, 30))

    class Killed(BaseException):
        pass

    def killed(_: StoredOrder) -> None:
        raise Killed

    with monkeypatch.context() as m:
        m.setattr(runner.oms, "allow_again", killed)
        with pytest.raises(Killed):
            runner.flatten("by hand", by_hand=True)
    at(clock, broker, utc(SESSIONS[4], 11, 32))
    assert runner.flatten("by hand", by_hand=True) == 2
    broker.process({"AAA": 48.0, "CCC": 19.5})
    assert broker.quantities == {}
    assert sold(broker, "AAA") == 212
    runner.close()


@pytest.mark.parametrize("which", ["intraday", "daily"])
def test_flatten_asks_nothing_more_without_a_lost_order(request, monkeypatch, which: str) -> None:  # type: ignore[no-untyped-def]
    """An intraday sleeve, or a daily one with nothing lost: looking for lost orders costs no request."""
    if which == "intraday":
        runner, _, broker, _ = request.getfixturevalue("intraday")
    else:
        make, clock, broker, _ = request.getfixturevalue("daily")
        runner = make()
        at(clock, broker, utc(SESSIONS[3], 10, 0))
    monkeypatch.setattr(broker, "positions", down)
    runner._take_over({})
    runner.close()


@pytest.mark.parametrize(
    ("price", "last_close", "entry", "ratio", "shows"),
    [
        (50.0, 100.0, 100.0, 2.0, True),
        (100.0, 100.0, 100.0, 2.0, False),
        (50.0, 50.0, 100.0, 2.0, True),  # Alpaca has divided the last close, but not the shares
        (1000.0, 1000.0, 100.0, 0.1, True),
        (100.0, 100.0, 0.0, 2.0, False),
    ],
)
def test_a_split_shows_in_the_price_or_in_the_last_close(
    price: float, last_close: float, entry: float, ratio: float, shows: bool
) -> None:
    assert _shows_split(BrokerPosition("AAA", 10, entry, 10 * price, last_close), ratio) is shows
