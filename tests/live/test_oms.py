"""Order manager: every transition, idempotent submission, fills, persistence (SPEC §13)."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from walkforward.engine.orders import Side
from walkforward.live.brokers.base import BrokerOrder, BrokerTimeoutError, LiveOrderKind, LiveTif, OrderState
from walkforward.live.brokers.sim import Failure, SimLiveBroker
from walkforward.live.oms import (
    ALLOWED,
    IllegalTransitionError,
    OrderIntent,
    OrderManager,
    client_order_id,
)

S = OrderState
T0 = datetime(2027, 1, 4, 14, 20, tzinfo=UTC)


def intent(symbol: str = "A", side: Side = Side.BUY, qty: float = 10, at: datetime = T0) -> OrderIntent:
    return OrderIntent(
        date(2027, 1, 4), at, symbol, side, qty, LiveOrderKind.LIMIT, LiveTif.DAY, 100.0, 101.0
    )


@pytest.fixture
def broker() -> SimLiveBroker:
    return SimLiveBroker()


def oms(tmp_path: Path, broker: SimLiveBroker) -> OrderManager:
    return OrderManager(tmp_path / "oms.sqlite", broker, sleeve="s", strategy_version="v1", now=lambda: T0)


def test_client_order_id_is_deterministic() -> None:
    a = client_order_id("s", "v1", T0, "A", Side.BUY)
    assert a == client_order_id("s", "v1", T0.astimezone(), "A", Side.BUY)  # same instant, other tz
    assert a != client_order_id("s", "v1", T0, "A", Side.SELL)
    assert a != client_order_id("s", "v2", T0, "A", Side.BUY)
    assert a.startswith("wf-")
    assert len(a) <= 48


def test_happy_path_transitions_and_fills(tmp_path: Path, broker: SimLiveBroker) -> None:
    m = oms(tmp_path, broker)
    o = m.submit(intent())
    assert o.state is S.ACCEPTED
    assert o.broker_id
    broker.fill(o.client_order_id, 4, 100.5)
    m.sync()
    broker.fill(o.client_order_id, 6, 101.0)
    m.sync()
    done = m.get(o.client_order_id)
    assert done is not None
    assert done.state is S.FILLED
    assert m.transitions(o.client_order_id) == [
        (None, S.NEW),
        (S.NEW, S.SUBMITTED),
        (S.SUBMITTED, S.ACCEPTED),
        (S.ACCEPTED, S.PARTIALLY_FILLED),
        (S.PARTIALLY_FILLED, S.FILLED),
    ]
    fills = m.fills()
    assert [f.quantity for f in fills] == [4, 6]
    assert [f.price for f in fills] == pytest.approx([100.5, 101.0])
    assert fills[0].slippage_bps == pytest.approx(50.0)  # bought 0.5% above the 100 decision price
    assert m.expected_positions() == {"A": 10}
    assert m.fills(since=T0) == fills
    m.close()


def test_same_decision_is_not_stored_twice(tmp_path: Path, broker: SimLiveBroker) -> None:
    m = oms(tmp_path, broker)
    first = m.submit(intent())
    again = m.submit(intent())
    assert again.client_order_id == first.client_order_id
    assert broker.submit_calls == 1
    assert len(m.orders()) == 1


def test_orders_come_in_storing_order(tmp_path: Path, broker: SimLiveBroker) -> None:
    """Even when the clock stands still or is set back."""
    m = oms(tmp_path, broker)
    symbols = list("QCXAMB")
    for i, s in enumerate(symbols):
        m.now = lambda i=i: T0 - timedelta(seconds=i // 2)  # type: ignore[misc]
        m.create(intent(s))
    m.cancel(m.orders()[0].client_order_id)
    assert [o.symbol for o in m.orders()] == symbols
    assert [o.symbol for o in m.orders(open_only=True)] == symbols[1:]


def test_timeout_after_accept_never_double_submits(tmp_path: Path, broker: SimLiveBroker) -> None:
    m = oms(tmp_path, broker)
    broker.fail_next = [Failure.TIMEOUT_AFTER]
    o = m.submit(intent())
    assert o.state is S.ACCEPTED  # found by client_order_id after the timeout
    m.sync()
    m.send(o.client_order_id)
    assert broker.submit_calls == 1
    assert len(broker.orders) == 1


def test_timeout_before_is_resolved_by_sync(tmp_path: Path, broker: SimLiveBroker) -> None:
    m = oms(tmp_path, broker)
    broker.fail_next = [Failure.TIMEOUT_BEFORE]
    o = m.submit(intent())
    assert o.state is S.SUBMITTED  # unknown outcome: not resent blindly
    assert m.events("submit_unresolved")
    changed = m.sync()  # looks it up (absent), then resends with the same id
    assert [c.state for c in changed] == [S.ACCEPTED]
    assert broker.submit_calls == 2
    assert len(broker.orders) == 1


def with_clock(tmp_path: Path, broker: SimLiveBroker, **kw: Any) -> tuple[OrderManager, list[datetime]]:
    now = [T0]
    return (
        OrderManager(
            tmp_path / "oms.sqlite", broker, sleeve="s", strategy_version="v1", now=lambda: now[0], **kw
        ),
        now,
    )


def test_a_held_order_is_not_sent_again_until_released(tmp_path: Path, broker: SimLiveBroker) -> None:
    why: list[str | None] = ["stopped"]
    m = OrderManager(
        tmp_path / "oms.sqlite", broker, sleeve="s", strategy_version="v1", now=lambda: T0,
        hold=lambda order: why[0],
    )  # fmt: skip
    broker.fail_next = [Failure.TIMEOUT_BEFORE, Failure.TIMEOUT_AFTER]
    lost = m.submit(intent("A"))
    arrived = m.submit(intent("B"))
    assert arrived.state is S.ACCEPTED
    for _ in range(3):
        assert m.sync() == []
    assert broker.submit_calls == 2
    assert m.get(lost.client_order_id) == lost  # still `submitted`
    assert m.held_back == {lost.client_order_id: "stopped"}
    assert [e[2]["client_order_id"] for e in m.events("resend_held")] == [lost.client_order_id]  # noted once
    broker.fill(arrived.client_order_id, 10, 100)
    assert [o.state for o in m.sync()] == [S.FILLED]  # orders the broker knows are followed as before
    why[0] = None
    assert [o.state for o in m.sync()] == [S.ACCEPTED]
    assert m.held_back == {}
    assert broker.submit_calls == 3


def test_an_unknown_order_is_sent_again_only_on_the_day_it_was_sent(
    tmp_path: Path, broker: SimLiveBroker
) -> None:
    """The day counts from the sending, not from `session`: a daily order is decided the evening before."""
    closed: list[str] = []
    m, now = with_clock(tmp_path, broker, on_never_arrived=lambda o: closed.append(o.symbol))
    evening = datetime(2027, 1, 4, 21, 20, tzinfo=UTC)  # 16:20 in New York on Monday
    stored = m.create(intent("A", at=evening))
    now[0] = datetime(2027, 1, 5, 14, 20, tzinfo=UTC)  # sent on Tuesday, 09:20
    broker.fail_next = [Failure.TIMEOUT_BEFORE, Failure.TIMEOUT_BEFORE]
    m.send(stored.client_order_id)
    now[0] = datetime(2027, 1, 6, 4, 59, tzinfo=UTC)  # 23:59 in New York, already Wednesday in UTC
    m.sync()
    assert broker.submit_calls == 2
    now[0] = datetime(2027, 1, 6, 14, 20, tzinfo=UTC)  # Wednesday
    [after] = m.sync()
    assert broker.submit_calls == 2
    assert (after.state, closed) == (S.CANCELLED, ["A"])
    assert after.detail == "never reached the broker: not known there a day later"
    assert m.sync() == []


def test_just_after_midnight_the_fate_is_still_open(tmp_path: Path, broker: SimLiveBroker) -> None:
    m, now = with_clock(tmp_path, broker)
    now[0] = datetime(2027, 1, 5, 4, 59, tzinfo=UTC)
    broker.fail_next = [Failure.TIMEOUT_BEFORE]
    o = m.submit(intent())
    now[0] += timedelta(minutes=2)
    assert m.sync() == []
    assert m.get(o.client_order_id) == o
    assert "earlier day" in m.held_back[o.client_order_id]
    now[0] += timedelta(hours=1)
    assert [c.state for c in m.sync()] == [S.CANCELLED]


def test_an_old_good_till_cancelled_order_stays_open_for_a_person(
    tmp_path: Path, broker: SimLiveBroker
) -> None:
    """Were it to arrive after all, it would work for months: never closed here, never sent again."""
    m, now = with_clock(tmp_path, broker)
    broker.fail_next = [Failure.TIMEOUT_BEFORE]
    o = m.submit(replace(intent(), tif=LiveTif.GTC))
    now[0] += timedelta(days=3)
    assert m.sync() == []
    assert m.get(o.client_order_id) == o
    assert set(m.held_back) == {o.client_order_id}
    assert broker.submit_calls == 1


def test_the_broker_is_asked_once_more_before_closing(
    tmp_path: Path, broker: SimLiveBroker, monkeypatch: pytest.MonkeyPatch
) -> None:
    m, now = with_clock(tmp_path, broker)
    broker.fail_next = [Failure.TIMEOUT_BEFORE]
    o = m.submit(intent())
    broker.submit(o.request())  # it did arrive, but the first look misses it
    broker.fill(o.client_order_id, 10, 100)
    look, answers = broker.get_order, [None]
    monkeypatch.setattr(broker, "get_order", lambda cid: answers.pop() if answers else look(cid))
    now[0] += timedelta(days=1)
    assert [c.state for c in m.sync()] == [S.FILLED]
    assert m.expected_positions() == {"A": 10}


def test_only_an_unsent_order_gets_a_new_price(tmp_path: Path, broker: SimLiveBroker) -> None:
    m = oms(tmp_path, broker)
    o = m.create(intent())
    new = m.reprice(o.client_order_id, 95.95, 95.0)
    assert new == replace(o, limit_price=95.95, decision_price=95.0)
    (event,) = m.events("repriced")
    assert (event[2]["old_limit"], event[2]["old_price"], event[2]["limit"]) == (101.0, 100.0, 95.95)
    with pytest.raises(ValueError, match="limit"):
        m.reprice(o.client_order_id, -1.0, 95.0)
    sent = m.send(o.client_order_id)
    view = broker.get_order(o.client_order_id)
    assert view is not None
    assert m.reprice(o.client_order_id, 90.9, 90.0) == sent  # at the broker: left as it is
    assert len(m.events("repriced")) == 1


def test_outage_defers_and_rejection_is_final(tmp_path: Path, broker: SimLiveBroker) -> None:
    m = oms(tmp_path, broker)
    broker.fail_next = [Failure.UNAVAILABLE]
    o = m.submit(intent())
    assert o.state is S.SUBMITTED
    assert m.events("submit_deferred")
    assert m.send(o.client_order_id).state is S.ACCEPTED
    broker.fail_next = [Failure.REJECT]
    r = m.submit(intent("B"))
    assert r.state is S.REJECTED
    assert "simulated rejection" in r.detail
    assert m.send(r.client_order_id).state is S.REJECTED  # terminal: nothing sent
    assert broker.submit_calls == 3


def test_duplicate_at_broker_adopts_existing(tmp_path: Path, broker: SimLiveBroker) -> None:
    m = oms(tmp_path, broker)
    o = m.create(intent())
    broker.submit(o.request())  # e.g. a previous process sent it and crashed before recording
    after = m.send(o.client_order_id)
    assert after.state is S.ACCEPTED
    assert len(broker.orders) == 1


def test_crash_recovery_resumes_from_disk(tmp_path: Path, broker: SimLiveBroker) -> None:
    m = oms(tmp_path, broker)
    broker.fail_next = [Failure.TIMEOUT_BEFORE]
    o = m.submit(intent())
    m.close()  # process dies with the order unresolved
    m2 = oms(tmp_path, broker)
    assert m2.get(o.client_order_id).state is S.SUBMITTED  # type: ignore[union-attr]
    m2.sync()
    broker.fill(o.client_order_id, 10, 100)
    m2.sync()
    assert m2.expected_positions() == {"A": 10}


def test_cancel_paths(tmp_path: Path, broker: SimLiveBroker) -> None:
    m = oms(tmp_path, broker)
    new = m.create(intent("N"))
    assert m.cancel(new.client_order_id).state is S.CANCELLED
    sent = m.submit(intent("A"))
    assert m.cancel(sent.client_order_id).state is S.CANCELLED
    assert m.cancel(sent.client_order_id).state is S.CANCELLED  # idempotent
    m.submit(intent("B"))
    m.submit(intent("C"))
    assert m.cancel_all() == 2
    assert m.orders(open_only=True) == []
    with pytest.raises(KeyError):
        m.cancel("nope")


def test_one_failed_cancel_does_not_keep_the_others_working(tmp_path: Path, monkeypatch: Any) -> None:
    broker = SimLiveBroker()
    m = oms(tmp_path, broker)
    first = m.submit(intent("A"))
    m.submit(intent("B"))
    cancel = broker.cancel

    def bad_for_a(cid: str) -> None:
        if cid == first.client_order_id:
            raise BrokerTimeoutError("no answer")
        cancel(cid)

    monkeypatch.setattr(broker, "cancel", bad_for_a)
    with pytest.raises(BrokerTimeoutError, match="no answer"):
        m.cancel_all()
    assert [o.symbol for o in m.orders(open_only=True)] == ["A"]


def test_expiry_and_partial_then_cancel(tmp_path: Path, broker: SimLiveBroker) -> None:
    m = oms(tmp_path, broker)
    a = m.submit(intent("A"))
    b = m.submit(intent("B"))
    broker.fill(b.client_order_id, 3, 99)
    broker.expire_open()
    m.sync()
    assert m.get(a.client_order_id).state is S.EXPIRED  # type: ignore[union-attr]
    got = m.get(b.client_order_id)
    assert got is not None
    assert got.state is S.EXPIRED
    assert got.filled_quantity == 3
    assert m.orders(session=date(2027, 1, 4), open_only=True) == []


@pytest.mark.parametrize("filled", [0, 3])
def test_a_rejection_after_the_acceptance_is_booked_and_told_once(
    tmp_path: Path, broker: SimLiveBroker, filled: float
) -> None:
    m = oms(tmp_path, broker)
    told: list[tuple[str, float, str]] = []
    m.on_trouble = lambda order, why: told.append((order.symbol, order.filled_quantity, why))
    a, b = m.submit(intent()), m.submit(intent("B"))
    if filled:
        broker.fill(a.client_order_id, filled, 99)
        m.sync()
    broker.orders[a.client_order_id].state = S.REJECTED
    broker.fill(b.client_order_id, 10, 100)
    m.sync()
    m.sync()
    got = [m.get(o.client_order_id) for o in (a, b)]
    assert [(o.state, o.filled_quantity) for o in got if o] == [(S.REJECTED, filled), (S.FILLED, 10)]
    assert m.expected_positions() == ({"A": 3, "B": 10} if filled else {"B": 10})
    assert told == [("A", filled, "Alpaca rejected it after accepting it, so nothing more of it trades")]


def test_a_suspended_order_stays_open_and_is_told_once(tmp_path: Path, broker: SimLiveBroker) -> None:
    m = oms(tmp_path, broker)
    told: list[str] = []
    m.on_trouble = lambda order, why: told.append(why)
    a = m.submit(intent())
    broker.orders[a.client_order_id].trouble = "suspended"
    m.sync()
    m.sync()
    assert told == ["suspended"]
    assert m.get(a.client_order_id).state is S.ACCEPTED  # type: ignore[union-attr]
    broker.fill(a.client_order_id, 10, 100)  # it trades after all
    m.sync()
    assert m.expected_positions() == {"A": 10}


def test_a_fill_after_the_end_in_our_book_is_booked(tmp_path: Path, broker: SimLiveBroker) -> None:
    """We have it as cancelled with 0 shares, the broker as filled: the shares are real."""
    m = oms(tmp_path, broker)
    o = m.submit(intent())
    with m._tx() as db:
        m._transition(db, o, S.CANCELLED)
    after = m.apply(broker.fill(o.client_order_id, 10, 100))
    assert after.state is S.CANCELLED
    assert m.expected_positions() == {"A": 10}
    assert len(m.events("order_trouble")) == 1


def test_illegal_transitions_raise(tmp_path: Path, broker: SimLiveBroker) -> None:
    m = oms(tmp_path, broker)
    o = m.submit(intent())
    broker.fill(o.client_order_id, 10, 100)
    m.sync()
    filled = broker.get_order(o.client_order_id)
    assert filled is not None
    stale = BrokerOrder(o.client_order_id, "x", "A", Side.BUY, 10, S.ACCEPTED, 10, 100)
    done = m.get(o.client_order_id)
    assert done is not None
    with pytest.raises(IllegalTransitionError), m._tx() as db:
        m._transition(db, done, S.ACCEPTED)
    assert m.apply(stale).state is S.FILLED  # the broker's word raises nothing: it is told
    assert m.events("order_trouble")[0][2]["why"] == "Alpaca calls it accepted, in our book it is filled"
    assert all(not ALLOWED[s] for s in S if s.is_terminal)
    assert S.NEW not in set().union(*ALLOWED.values())  # nothing goes back to new


def test_transitional_status_keeps_partial(tmp_path: Path, broker: SimLiveBroker) -> None:
    m = oms(tmp_path, broker)
    o = m.submit(intent())
    broker.fill(o.client_order_id, 2, 100)
    m.sync()
    view = BrokerOrder(o.client_order_id, o.broker_id or "", "A", Side.BUY, 10, S.ACCEPTED, 2, 100)
    assert m.apply(view).state is S.PARTIALLY_FILLED
    assert m.sync() == []  # nothing changed


def test_missing_accepted_order_is_logged(tmp_path: Path, broker: SimLiveBroker) -> None:
    m = oms(tmp_path, broker)
    o = m.submit(intent())
    del broker.orders[o.client_order_id]
    assert m.sync() == []
    assert m.events("order_missing_at_broker")[0][2] == {"client_order_id": o.client_order_id}


def test_kv_and_events(tmp_path: Path, broker: SimLiveBroker) -> None:
    m = oms(tmp_path, broker)
    assert m.get_value("halted") is None
    m.set_value("halted", "loss limit")
    assert m.get_value("halted") == "loss limit"
    m.log_event("note", x=1)
    assert m.events()[-1][1:] == ("note", {"x": 1})


def test_invalid_intent_is_not_stored(tmp_path: Path, broker: SimLiveBroker) -> None:
    m = oms(tmp_path, broker)
    with pytest.raises(ValueError, match="positive"):
        m.create(intent(qty=0))
    assert m.orders() == []


def test_usable_from_another_thread(tmp_path: Path, broker: SimLiveBroker) -> None:
    """The scheduler opens it on the main thread and uses it from its worker thread."""
    import threading

    m = oms(tmp_path, broker)
    m.set_value("k", "v")
    seen: list[str | None] = []
    worker = threading.Thread(target=lambda: seen.append(m.get_value("k")))
    worker.start()
    worker.join()
    assert seen == ["v"]


def test_orders_fills_and_events_are_logged(
    tmp_path: Path, broker: SimLiveBroker, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("INFO", logger="walkforward.live.oms")
    m = oms(tmp_path, broker)
    o = m.submit(intent())  # decision price 100.0
    broker.fill(o.client_order_id, 10, 100.5)
    m.sync()
    text = caplog.text
    assert f"s {o.client_order_id[:11]} buy 10 A: new -> submitted" in text
    assert "-> filled" in text
    assert "s fill: buy 10 A @ 100.5000 (decision 100.0, slippage +50.0 bps)" in text
    sell = m.submit(intent("B", Side.SELL))
    broker.fill(sell.client_order_id, 10, 99.0)
    m.sync()
    assert "sell 10 B @ 99.0000 (decision 100.0, slippage +100.0 bps)" in caplog.text  # + = worse

    caplog.clear()
    broker.fail_next = [Failure.REJECT]
    m.submit(intent("C"))
    assert any(r.levelname == "WARNING" and "-> rejected" in r.message for r in caplog.records)

    caplog.clear()
    m.log_event("decision", orders=[])  # every minute: database only
    m.log_event("decision", orders=["buy 1 A"])
    m.log_event("reconcile", ok=False, summary="mismatch")
    messages = [(r.levelname, r.message) for r in caplog.records]
    assert messages == [
        ("INFO", 'decision: {"orders": ["buy 1 A"]}'),
        ("WARNING", 'reconcile: {"ok": false, "summary": "mismatch"}'),
    ]
    assert len(m.events("decision")) == 2


# ---------------------------------------------------------------- the time of a fill
def _view(m: OrderManager, cid: str, qty: float, price: float, **kw: object) -> BrokerOrder:
    """The broker's answer for an order of 10 shares with `qty` filled at an average `price`."""
    o = m.get(cid)
    assert o is not None
    state = OrderState.FILLED if qty >= o.quantity else OrderState.PARTIALLY_FILLED
    fields: dict[str, object] = {"state": state, "filled_quantity": qty, "filled_avg_price": price, **kw}
    return BrokerOrder(cid, "b", o.symbol, o.side, o.quantity, **fields)  # type: ignore[arg-type]


def test_a_fill_has_the_brokers_time_and_parts_keep_their_own(tmp_path: Path, broker: SimLiveBroker) -> None:
    """4 shares after 61 s, noticed after 5 minutes; the other 6 after 6:20, noticed after 15 minutes."""
    clock = [T0]
    m = OrderManager(tmp_path / "t.sqlite", broker, sleeve="s", strategy_version="v", now=lambda: clock[0])
    cid = m.submit(intent()).client_order_id
    first, second = T0 + timedelta(seconds=61), T0 + timedelta(minutes=6, seconds=20)
    clock[0] = T0 + timedelta(minutes=5)
    m.apply(_view(m, cid, 4, 100.0, filled_at=first))
    m.apply(_view(m, cid, 4, 100.0, filled_at=first))  # seen again: no second fill
    clock[0] = T0 + timedelta(minutes=15)
    m.apply(_view(m, cid, 10, 100.6, filled_at=second))
    assert [(f.quantity, f.at) for f in m.fills()] == [(4, first), (6, second)]
    assert m.fills()[1].price == pytest.approx(101.0)  # (10 x 100.6 - 4 x 100) / 6
    assert m.expected_positions() == {"A": 10}
    m.close()


@pytest.mark.parametrize("filled_at", [None, T0 - timedelta(days=1), T0 + timedelta(days=1)])
def test_a_missing_or_impossible_fill_time_is_ours(
    tmp_path: Path, broker: SimLiveBroker, filled_at: datetime | None
) -> None:
    clock = [T0]
    m = OrderManager(tmp_path / "t.sqlite", broker, sleeve="s", strategy_version="v", now=lambda: clock[0])
    cid = m.submit(intent()).client_order_id
    clock[0] = T0 + timedelta(minutes=5)
    # `updated_at` moves with cancels too, so it is never used
    m.apply(_view(m, cid, 10, 100.0, filled_at=filled_at, updated_at=T0 + timedelta(minutes=1)))
    assert [f.at for f in m.fills()] == [clock[0]]
    m.close()


def test_a_stops_slippage_counts_from_the_stop_price(tmp_path: Path, broker: SimLiveBroker) -> None:
    """Placed at 105, triggered at 100, filled at 99.9: the 10 bps are the cost, not the move from 105."""
    m = OrderManager(tmp_path / "oms.sqlite", broker, sleeve="s", strategy_version="v1", now=lambda: T0)
    stop = replace(
        intent("A"), side=Side.SELL, kind=LiveOrderKind.STOP, limit_price=None, stop_price=100.0,
        decision_price=105.0,
    )  # fmt: skip
    for order, price in ((stop, 99.9), (replace(intent("B"), decision_price=100.0), 100.1)):
        o = m.submit(order)
        broker.fill(o.client_order_id, 10, price)
    m.sync()
    sold, bought = m.fills()
    assert sold.decision_price == 105.0  # what was recorded stays
    assert sold.slippage_bps == pytest.approx(10.0)
    assert bought.slippage_bps == pytest.approx(10.0)
