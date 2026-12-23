"""Live runner with a simulated broker: daily and intraday sleeves, guards, recovery (SPEC §13)."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest

from tests.live.conftest import CAL, Clock, FakeData, alerter_for, daily_frame, minute_frame, system_for, utc
from walkforward.config import LiveOrderType, RunConfig, SystemConfig
from walkforward.engine.orders import Side
from walkforward.live.brokers.base import LiveOrderKind, LiveTif, OrderRequest, OrderState
from walkforward.live.brokers.sim import Failure, SimLiveBroker
from walkforward.live.oms import OrderIntent
from walkforward.live.runner import HALT_KEY, LAST_TICK_KEY, DayReport, SleeveRunner, open_fills
from walkforward.strategies.base import StrategyEnv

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


def test_stale_daily_data_skips_decision(daily) -> None:  # type: ignore[no-untyped-def]
    make, *_ = daily
    runner = make()
    runner.startup()
    assert runner.decide(date(2027, 1, 19)) == 0  # no bars for that session in the data
    assert "no bars for 2027-01-19" in (runner.paper.logs_dir / "alerts.log").read_text(encoding="utf-8")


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
