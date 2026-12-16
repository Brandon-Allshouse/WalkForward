"""Reconciliation: first start, matching state, each mismatch kind, crash recovery, guards."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from walkforward.engine.orders import Side
from walkforward.live.brokers.base import LiveOrderKind, LiveTif, OrderRequest, OrderState
from walkforward.live.brokers.sim import SimLiveBroker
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


def test_cash_difference_only_warns(tmp_path: Path) -> None:
    broker = SimLiveBroker(cash=10_000)
    m = make(tmp_path, broker)
    reconcile(m, broker, T0)
    broker.cash += 12.5  # a dividend
    report = reconcile(m, broker, T0)
    assert report.ok
    assert [(x.kind, x.severity) for x in report.mismatches] == [("cash", Severity.WARN)]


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
