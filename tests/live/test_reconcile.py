"""Reconciliation: first start, matching state, each mismatch kind, crash recovery, guards."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from walkforward.engine.orders import Side
from walkforward.live.brokers.base import LiveOrderKind, LiveTif, OrderRequest, OrderState
from walkforward.live.brokers.sim import Failure, SimLiveBroker
from walkforward.live.oms import OrderIntent, OrderManager
from walkforward.live.reconcile import Severity, clock_drift_seconds, is_stale, reconcile

T0 = datetime(2027, 1, 4, 14, 20, tzinfo=UTC)


def make(tmp_path: Path, broker: SimLiveBroker) -> OrderManager:
    return OrderManager(tmp_path / "oms.sqlite", broker, sleeve="s", strategy_version="v1", now=lambda: T0)


def intent(symbol: str = "A", qty: float = 10) -> OrderIntent:
    return OrderIntent(
        date(2027, 1, 4), T0, symbol, Side.BUY, qty, LiveOrderKind.LIMIT, LiveTif.DAY, 100.0, 100.0
    )


def test_first_start_needs_flat_account(tmp_path: Path) -> None:
    broker = SimLiveBroker(cash=50_000)
    broker.submit(OrderRequest("manual", "X", Side.BUY, 1, LiveOrderKind.MARKET, LiveTif.DAY))
    broker.fill("manual", 1, 10)
    report = reconcile(make(tmp_path / "a", broker), broker, T0)
    assert not report.ok
    assert report.mismatches[0].kind == "first_start"
    flat = SimLiveBroker(cash=50_000)
    m = make(tmp_path / "b", flat)
    report = reconcile(m, flat, T0)
    assert report.ok
    assert report.summary().startswith("reconciled: 0 positions")
    assert m.get_value("baseline_cash") == "50000"
    assert m.events("baseline")


def test_matching_state_passes_and_cash_tracks(tmp_path: Path) -> None:
    broker = SimLiveBroker(cash=10_000)
    m = make(tmp_path, broker)
    reconcile(m, broker, T0)
    o = m.submit(intent())
    broker.fill(o.client_order_id, 10, 100)
    m.submit(intent("B"))  # still working
    report = reconcile(m, broker, T0)
    assert report.ok, report.summary()
    assert report.mismatches == []
    assert report.positions == {"A": 10}


def test_position_unknown_and_missing_orders(tmp_path: Path) -> None:
    broker = SimLiveBroker()
    m = make(tmp_path, broker)
    reconcile(m, broker, T0)
    o = m.submit(intent())
    broker.fill(o.client_order_id, 10, 100)
    broker.quantities["A"] = 7  # someone sold 3 shares outside the OMS
    broker.submit(OrderRequest("outsider", "C", Side.BUY, 1, LiveOrderKind.MARKET, LiveTif.DAY))
    w = m.submit(intent("B"))
    del broker.orders[w.client_order_id]  # the broker lost a working order
    report = reconcile(m, broker, T0)
    kinds = {(x.kind, x.key) for x in report.mismatches}
    assert ("position", "A") in kinds
    assert ("unknown_order", "outsider") in kinds
    assert ("missing_order", w.client_order_id) in kinds
    assert not report.ok
    assert "position A: expected 10" in report.summary()


def during(monkeypatch: pytest.MonkeyPatch, broker: SimLiveBroker, call: str, do: list[object]) -> None:
    """Each time the broker is asked for `call`, the next entry of `do` happens just before the answer."""
    real = getattr(broker, call)

    def answer(*args: object) -> object:
        if do:
            do.pop(0)()  # type: ignore[operator]
        return real(*args)

    monkeypatch.setattr(broker, call, answer)


@pytest.mark.parametrize("call", ["account", "positions", "open_orders"])
@pytest.mark.parametrize("shares", [4, 10])
def test_a_fill_between_the_answers_is_no_mismatch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, call: str, shares: float
) -> None:
    broker = SimLiveBroker(cash=10_000)
    m = make(tmp_path, broker)
    reconcile(m, broker, T0)
    o = m.submit(intent())
    during(monkeypatch, broker, call, [lambda: broker.fill(o.client_order_id, shares, 99)])
    report = reconcile(m, broker, T0)
    assert report.mismatches == []
    if call == "open_orders" and shares == 4:  # after the positions, and still open: the first look agrees
        assert (report.positions, report.cash) == ({}, 10_000)
        assert m.events("reconcile_again") == []
    else:
        assert (report.positions, report.cash) == ({"A": shares}, 10_000 - 99 * shares)
        assert len(m.events("reconcile_again")) == 1


def test_a_real_mismatch_halts_after_the_second_look_while_orders_fill(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """3 shares of A were sold elsewhere; B fills during the first look, C during the second."""
    broker = SimLiveBroker(cash=10_000)
    m = make(tmp_path, broker)
    reconcile(m, broker, T0)
    a, b, c = (m.submit(intent(s)) for s in "ABC")
    broker.fill(a.client_order_id, 10, 100)
    broker.quantities["A"] = 7
    fills = [lambda: broker.fill(b.client_order_id, 10, 100), lambda: broker.fill(c.client_order_id, 10, 100)]
    during(monkeypatch, broker, "positions", list(fills))
    report = reconcile(m, broker, T0)
    assert not report.ok
    assert "position A: expected 10.0, broker has 7" in report.summary()
    assert "position B" not in report.summary()
    assert "position B" in m.events("reconcile_again")[0][2]["summary"]
    assert len(m.events("reconcile_again")) == 1  # no third look


def test_the_second_look_sends_nothing(tmp_path: Path) -> None:
    """An order without an answer goes out again in the first look, as before, and not in the second."""
    broker = SimLiveBroker(cash=10_000)
    m = make(tmp_path, broker)
    reconcile(m, broker, T0)
    broker.fail_next = [Failure.TIMEOUT_BEFORE, Failure.TIMEOUT_BEFORE]
    lost = m.submit(intent())
    assert broker.submit_calls == 1
    report = reconcile(m, broker, T0)
    assert broker.submit_calls == 2
    assert [(x.kind, x.key) for x in report.mismatches] == [("missing_order", lost.client_order_id)]


def test_a_suspended_order_missing_in_the_list_neither_halts_nor_stays_for_ever(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    broker = SimLiveBroker(cash=10_000)
    clock = [T0]
    m = OrderManager(tmp_path / "oms.sqlite", broker, sleeve="s", strategy_version="v1", now=lambda: clock[0])
    reconcile(m, broker, T0)
    o = m.submit(intent())
    broker.orders[o.client_order_id].trouble = "suspended"
    monkeypatch.setattr(broker, "open_orders", lambda: [])
    assert reconcile(m, broker, T0).mismatches == []
    assert m.orders(open_only=True) != []
    clock[0] = T0 + timedelta(days=1)
    assert reconcile(m, broker, clock[0]).mismatches == []
    assert m.orders(open_only=True) == []
    broker.fill(o.client_order_id, 10, 100)  # it traded after all: the shares show it
    assert not reconcile(m, broker, clock[0]).ok


@pytest.mark.parametrize(
    ("kind", "tif"),
    [
        (LiveOrderKind.STOP, LiveTif.DAY),
        (LiveOrderKind.STOP, LiveTif.GTC),
        (LiveOrderKind.LIMIT, LiveTif.GTC),
    ],
)
def test_a_suspended_stop_missing_in_the_list_halts_while_it_counts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: LiveOrderKind, tif: LiveTif
) -> None:
    """The position may have no protection. A day stop is closed the next day, one without an end never is."""
    broker, clock = SimLiveBroker(cash=10_000), [T0]
    m = OrderManager(tmp_path / "oms.sqlite", broker, sleeve="s", strategy_version="v1", now=lambda: clock[0])
    reconcile(m, broker, T0)
    o = m.submit(replace(intent(), side=Side.SELL, kind=kind, tif=tif, stop_price=90.0))
    broker.orders[o.client_order_id].trouble = "suspended"
    monkeypatch.setattr(broker, "open_orders", lambda: [])
    assert "missing_order" in reconcile(m, broker, T0).summary()
    clock[0] = T0 + timedelta(days=1)
    assert reconcile(m, broker, clock[0]).ok is (tif is LiveTif.DAY)
    assert bool(m.orders(open_only=True)) is (tif is LiveTif.GTC)


def test_a_suspended_order_for_the_opening_ends_with_its_day_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    broker, clock = SimLiveBroker(cash=10_000), [T0]
    told: list[str] = []
    m = OrderManager(
        tmp_path / "oms.sqlite", broker, sleeve="s", strategy_version="v1", now=lambda: clock[0],
        on_trouble=lambda order, why: told.append(why),
    )  # fmt: skip
    reconcile(m, broker, T0)
    o = m.submit(replace(intent(), kind=LiveOrderKind.LIMIT, tif=LiveTif.OPG))
    broker.orders[o.client_order_id].trouble = "suspended"
    monkeypatch.setattr(broker, "open_orders", lambda: [])
    for _ in range(3):
        assert reconcile(m, broker, T0).ok
    assert told == ["suspended"]  # once, not at every check
    assert m.orders(open_only=True)
    clock[0] = T0 + timedelta(days=1)
    assert reconcile(m, broker, clock[0]).ok
    assert not m.orders(open_only=True)


def test_a_stopped_order_missing_in_the_list_is_told(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """`stopped` alone is no trouble; missing in the list it is, and so is closing it."""
    broker, clock = SimLiveBroker(cash=10_000), [T0]
    told: list[str] = []
    m = OrderManager(
        tmp_path / "oms.sqlite", broker, sleeve="s", strategy_version="v1", now=lambda: clock[0],
        on_trouble=lambda order, why: told.append(f"{order.state.value}: {why}"),
    )  # fmt: skip
    reconcile(m, broker, T0)
    m.submit(intent())
    look = broker.get_order
    monkeypatch.setattr(broker, "get_order", lambda cid: (v := look(cid)) and replace(v, detail="stopped"))
    assert reconcile(m, broker, T0).ok
    assert told == []
    monkeypatch.setattr(broker, "open_orders", lambda: [])
    for days in (0, 0, 1, 1):
        clock[0] = T0 + timedelta(days=days)
        assert reconcile(m, broker, clock[0]).mismatches == []
    assert [t.split(":")[0] for t in told] == ["accepted", "expired"]


def test_a_lost_order_missing_in_the_list_still_halts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    broker = SimLiveBroker(cash=10_000)
    m = make(tmp_path, broker)
    reconcile(m, broker, T0)
    m.submit(intent())
    monkeypatch.setattr(broker, "open_orders", lambda: [])
    assert "missing_order" in reconcile(m, broker, T0).summary()


def test_cash_difference_only_warns(tmp_path: Path) -> None:
    broker = SimLiveBroker(cash=10_000)
    m = make(tmp_path, broker)
    reconcile(m, broker, T0)
    broker.cash += 12.5  # a dividend
    report = reconcile(m, broker, T0)
    assert report.ok
    assert [(x.kind, x.severity) for x in report.mismatches] == [("cash", Severity.WARN)]


def test_sell_fees_are_allowed_one_way(tmp_path: Path) -> None:
    # 2026-12-17: Alpaca deducted ~$2.25 of regulatory fees on ORB's sales; the ledger has no fees
    broker = SimLiveBroker(cash=100_000)
    m = make(tmp_path, broker)
    reconcile(m, broker, T0)
    buy = m.submit(intent(qty=500))
    broker.fill(buy.client_order_id, 500, 100)
    sell = m.submit(
        OrderIntent(date(2027, 1, 4), T0, "A", Side.SELL, 500, LiveOrderKind.LIMIT, LiveTif.DAY, 100.0, 100.0)
    )
    broker.fill(sell.client_order_id, 500, 100)  # $50,000 sold: up to $2.50 of fees at 0.5 bps
    broker.cash -= 2.25 + 1.0  # fees, plus the $1 general tolerance
    assert reconcile(m, broker, T0, sell_fee_bps=0.5).mismatches == []
    assert reconcile(m, broker, T0).mismatches != []  # without the allowance: a warning
    broker.cash -= 0.5  # beyond fees and tolerance
    assert [x.kind for x in reconcile(m, broker, T0, sell_fee_bps=0.5).mismatches] == ["cash"]
    broker.cash += 3.75 + 1.5  # the broker has more than we expect: never explained by fees
    assert [x.kind for x in reconcile(m, broker, T0, sell_fee_bps=0.5).mismatches] == ["cash"]


def test_crash_mid_order_reconciles_after_restart(tmp_path: Path) -> None:
    broker = SimLiveBroker()
    m = make(tmp_path, broker)
    reconcile(m, broker, T0)
    o = m.create(intent())
    # The process dies after recording "submitted" but before hearing back.
    with m._tx() as db:
        m._transition(db, o, OrderState.SUBMITTED)
    broker.submit(o.request())  # the request had reached the broker
    broker.fill(o.client_order_id, 10, 100)
    m.close()
    m2 = make(tmp_path, broker)
    report = reconcile(m2, broker, T0)  # sync finds the order and its fill: consistent
    assert report.ok, report.summary()
    assert report.positions == {"A": 10}
    assert m2.expected_positions() == {"A": 10}


def test_clock_drift_and_stale() -> None:
    broker = SimLiveBroker(now=T0)
    assert clock_drift_seconds(broker, T0 + timedelta(seconds=3)) == 3
    assert is_stale(None, T0, 60)
    assert is_stale(T0 - timedelta(seconds=61), T0, 60)
    assert not is_stale(T0 - timedelta(seconds=60), T0, 60)


def test_an_order_held_back_by_the_kill_switch_is_reported(tmp_path: Path) -> None:
    broker = SimLiveBroker()
    m = OrderManager(
        tmp_path / "oms.sqlite",
        broker,
        sleeve="s",
        strategy_version="v1",
        now=lambda: T0,
        hold=lambda o: "stopped",
    )
    reconcile(m, broker, T0)
    broker.fail_next = [Failure.TIMEOUT_BEFORE]
    o = m.submit(intent())
    report = reconcile(m, broker, T0)
    [mismatch] = report.mismatches
    assert (mismatch.kind, mismatch.key) == ("held_order", o.client_order_id)
    assert not report.ok
    assert "no such order (stopped)" in report.summary()
