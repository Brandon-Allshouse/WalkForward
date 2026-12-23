"""Corrections of a sleeve's order book: splits, new symbols, trades by hand, cash for a fraction, undo."""

from __future__ import annotations

import sqlite3
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest

from walkforward.engine.orders import Side
from walkforward.live.brokers.base import LiveOrderKind, LiveTif, OrderRequest
from walkforward.live.brokers.sim import Failure, SimLiveBroker
from walkforward.live.correct import (
    CorrectionError,
    by_hand,
    listed_split,
    new_symbol,
    plan,
    refresh,
    show,
    split,
    undo,
    write,
)  # fmt: skip
from walkforward.live.oms import Correction, FillRecord, OrderIntent, OrderManager, corrected
from walkforward.live.reconcile import reconcile
from walkforward.live.runner import HALT_KEY

T0 = datetime(2027, 1, 4, 14, 30, tzinfo=UTC)  # Monday 09:30 in New York
EX = date(2027, 1, 6)
NOW = datetime(2027, 1, 6, 20, 0, tzinfo=UTC)


class Book:
    """One sleeve on a simulated account that bought 212 A at 100 on 2027-01-04, and is halted."""

    def __init__(self, tmp_path: Path) -> None:
        self.now = T0
        self.broker = SimLiveBroker()
        self.path = tmp_path / "oms.sqlite"
        self.oms = OrderManager(
            self.path, self.broker, sleeve="s", strategy_version="v", now=lambda: self.now
        )
        reconcile(self.oms, self.broker, T0)
        self.trade("A", Side.BUY, 212, 100.0)
        self.now = NOW
        self.oms.set_value(HALT_KEY, "reconciliation mismatch")

    def trade(self, symbol: str, side: Side, quantity: float, price: float) -> None:
        o = self.oms.submit(
            OrderIntent(
                self.now.date(),
                self.now,
                symbol,
                side,
                quantity,
                LiveOrderKind.LIMIT,
                LiveTif.DAY,
                price,
                price,
            )
        )
        self.broker.fill(o.client_order_id, quantity, price)
        self.oms.sync()

    def broker_shows(self, cash: float = 0.0, **quantities: float) -> None:
        self.broker.quantities = dict(quantities)
        self.broker.cash += cash

    def enter(self, c: Correction, more: bool = False) -> int:
        return write(self.oms, self.broker, c, more)

    def ok(self) -> bool:
        report = reconcile(self.oms, self.broker, self.now)
        return report.ok and not report.mismatches  # positions and cash


@pytest.fixture
def book(tmp_path: Path) -> Book:
    return Book(tmp_path)


def raw(book: Book) -> list[tuple[object, ...]]:
    return [tuple(r) for r in book.oms._db.execute("SELECT * FROM fills").fetchall()]


@pytest.mark.parametrize(("new", "old", "shares"), [(2, 1, 424), (1, 4, 53), (3, 2, 318)])
def test_a_split_changes_shares_but_neither_cost_nor_cash(
    book: Book, new: int, old: int, shares: int
) -> None:
    before = raw(book)
    book.broker_shows(A=shares)
    assert not book.ok()
    book.enter(split(book.oms, book.broker, "A", new, old, EX, "2 for 1"))
    [fill] = book.oms.fills()
    assert fill.quantity == pytest.approx(shares)
    assert fill.quantity * fill.price == pytest.approx(21_200)
    assert fill.slippage_bps == pytest.approx(0.0)
    assert fill.at == T0
    assert book.ok()
    assert raw(book) == before  # the recorded fill stays as it was
    assert book.oms.get_value(HALT_KEY)  # a person resumes
    [(at, _, event)] = book.oms.events("correction")
    assert (at, event["reason"], event["symbol"]) == (NOW, "2 for 1", "A")


def test_what_was_traded_after_the_split_is_not_changed(book: Book) -> None:
    book.broker_shows(A=424)
    book.now = datetime(2027, 1, 6, 14, 30, tzinfo=UTC)  # on the ex-date
    book.trade("A", Side.BUY, 6, 50.0)
    book.enter(split(book.oms, book.broker, "A", 2, 1, EX, "x"))
    assert [f.quantity for f in book.oms.fills()] == [424, 6]


def test_a_fraction_paid_in_cash(book: Book) -> None:
    book.broker_shows(A=21, cash=190.0)  # 1:10 of 212 is 21.2, and 0.2 shares were paid out
    with pytest.raises(CorrectionError, match=r"0\.2 shares are missing.*--cash-paid"):
        split(book.oms, book.broker, "A", 1, 10, EX, "x")
    book.enter(split(book.oms, book.broker, "A", 1, 10, EX, "x", cash_paid=190.0))
    assert book.oms.expected_positions() == {"A": pytest.approx(21)}
    assert book.ok()
    paid = book.oms.fills()[-1]
    assert paid.side is Side.SELL
    assert paid.by_hand
    assert paid.quantity == pytest.approx(0.2)
    assert paid.quantity * paid.price == pytest.approx(190)


def test_cash_without_a_missing_fraction_or_for_whole_shares_is_refused(book: Book) -> None:
    book.broker_shows(A=424)
    with pytest.raises(CorrectionError, match="no fraction"):
        split(book.oms, book.broker, "A", 2, 1, EX, "x", cash_paid=5.0)
    book.broker_shows(A=420)
    with pytest.raises(CorrectionError, match=r"our book would have 424 .* Alpaca has 420"):
        split(book.oms, book.broker, "A", 2, 1, EX, "x", cash_paid=5.0)


def test_a_new_symbol(book: Book) -> None:
    book.broker_shows(B=212)
    book.enter(new_symbol("A", "B", EX, "renamed"))
    assert book.oms.expected_positions() == {"B": 212}
    assert book.ok()


def test_a_reverse_split_with_a_new_symbol(book: Book) -> None:
    book.broker_shows(B=53)
    book.enter(split(book.oms, book.broker, "A", 1, 4, EX, "x", to="B"))
    assert book.oms.expected_positions() == {"B": 53}
    assert book.ok()


@pytest.mark.parametrize(("sold", "left"), [(212, {}), (100, {"A": 112})])
def test_a_sale_by_hand(book: Book, sold: float, left: dict[str, float]) -> None:
    book.broker_shows(cash=sold * 90.0, **left)
    book.enter(by_hand("A", Side.SELL, sold, 90.0, NOW - timedelta(hours=2), "sold on the website"))
    assert book.oms.expected_positions() == left
    assert book.ok()
    assert book.oms.fills()[-1].slippage_bps == 0.0


def test_a_purchase_by_hand_then_a_split(book: Book) -> None:
    book.broker_shows(A=222, cash=-1000.0)
    book.enter(by_hand("A", Side.BUY, 10, 100.0, T0 + timedelta(hours=3), "bought"))
    assert book.ok()
    book.broker_shows(A=444)
    book.enter(split(book.oms, book.broker, "A", 2, 1, EX, "x"))
    assert [f.quantity for f in book.oms.fills()] == [424, 20]
    assert book.ok()


def test_wrong_numbers_are_refused_and_nothing_is_written(book: Book) -> None:
    book.broker_shows(A=424)
    wrong = [
        by_hand("A", Side.BUY, 200, 100.0, NOW, "x"),
        new_symbol("A", "B", EX, "x"),
        new_symbol("C", "A", EX, "x"),
    ]
    with pytest.raises(CorrectionError, match="Alpaca has 424"):
        split(book.oms, book.broker, "A", 4, 1, EX, "x")
    for c in wrong:
        with pytest.raises(CorrectionError, match=r"Alpaca has|changes no position"):
            book.enter(c)
    assert book.oms.corrections() == []
    assert book.oms.events("correction") == []


def test_only_a_halted_sleeve_without_open_orders(book: Book) -> None:
    book.broker_shows(A=424)
    c = split(book.oms, book.broker, "A", 2, 1, EX, "x")
    book.oms.set_value(HALT_KEY, "")
    with pytest.raises(CorrectionError, match="not halted"):
        book.enter(c)
    book.oms.set_value(HALT_KEY, "x")
    order = book.oms.create(
        OrderIntent(NOW.date(), NOW, "Z", Side.BUY, 1, LiveOrderKind.LIMIT, LiveTif.DAY, 1.0, 1.0)
    )  # stored, not sent
    with pytest.raises(CorrectionError, match="open order"):
        book.enter(c)
    book.oms.cancel(order.client_order_id)
    book.broker.submit(OrderRequest("website", "Z", Side.BUY, 1, LiveOrderKind.LIMIT, LiveTif.DAY, 1.0))
    with pytest.raises(CorrectionError, match="open order"):
        book.enter(c)
    book.broker.cancel("website")
    book.enter(c)


def test_a_split_of_a_stock_our_book_does_not_hold(book: Book) -> None:
    book.broker_shows(A=212, C=0.5)
    with pytest.raises(CorrectionError, match="our book would have 0 shares"):
        split(book.oms, book.broker, "C", 1, 2, EX, "x", cash_paid=5.0)


def test_dates_reason_and_numbers_are_checked(book: Book) -> None:
    book.broker_shows(A=424)
    with pytest.raises(CorrectionError, match="future"):
        book.enter(split(book.oms, book.broker, "A", 2, 1, date(2027, 1, 7), "x"))
    with pytest.raises(CorrectionError, match="reason"):
        book.enter(split(book.oms, book.broker, "A", 2, 1, EX, " "))
    for new, old in ((0, 1), (1, 1), (-2, 1)):
        with pytest.raises(CorrectionError, match="split"):
            split(book.oms, book.broker, "A", new, old, EX, "x")
    with pytest.raises(CorrectionError, match="above 0"):
        by_hand("A", Side.SELL, 0, 1.0, NOW, "x")
    with pytest.raises(CorrectionError, match="above 0"):
        by_hand("A", Side.SELL, 1, float("nan"), NOW, "x")


def test_undo_restores_the_book_and_keeps_both_rows(book: Book) -> None:
    before = book.oms.fills()
    book.broker_shows(A=424)
    first = book.enter(split(book.oms, book.broker, "A", 2, 1, EX, "x"))
    second = book.enter(undo(book.oms, first, "wrong day"))
    assert book.oms.fills() == before
    assert [c.id for c in book.oms.corrections()] == [first, second]
    assert book.oms.counted_since() == {}
    assert len(book.oms.events("correction")) == 2
    for again in (first, second, 99):  # already undone, itself an undo, unknown
        with pytest.raises(CorrectionError, match="undo"):
            undo(book.oms, again, "x")
    book.enter(split(book.oms, book.broker, "A", 2, 1, EX, "right"))
    assert book.ok()


def test_a_change_between_showing_and_writing_is_noticed(book: Book) -> None:
    """The runner has its own connection: what it writes meanwhile counts, or the correction fails."""
    book.broker_shows(A=424)
    c = split(book.oms, book.broker, "A", 2, 1, EX, "x")
    runner = OrderManager(book.path, book.broker, sleeve="s", strategy_version="v")
    real = book.broker.positions

    def positions():  # type: ignore[no-untyped-def]
        shown = real()
        runner.set_value(HALT_KEY, "")  # after our look at the broker
        return shown

    book.broker.positions = positions  # type: ignore[method-assign]
    with pytest.raises(CorrectionError, match="not halted"):
        book.enter(c)
    assert runner.corrections() == []
    runner.close()


def test_the_preview_shows_shares_and_cash(book: Book) -> None:
    book.broker_shows(cash=212 * 90.0)
    text = plan(
        book.oms, book.broker.positions(), book.broker.open_orders(), book.broker.account().cash,
        by_hand("A", Side.SELL, 212, 91.0, NOW, "x"),
    )  # fmt: skip
    assert "A: our book 212 -> 0 shares, Alpaca 0" in text
    assert "212.00 more than Alpaca" in text  # the price was wrong by a dollar a share
    assert book.oms.corrections() == []


def test_corrections_apply_in_the_order_they_happened() -> None:
    def entry(i: int, day: int, **kw: object) -> Correction:
        base = {"symbol": "A", "to_symbol": "A", "ratio": 1.0, "quantity": 0.0, "price": 0.0, "undoes": None}
        at = datetime(2027, 1, day, 5, tzinfo=UTC)
        return Correction(id=i, at=NOW, kind="split", effective=at, reason="x", **{**base, **kw})  # type: ignore[arg-type]

    fill = FillRecord("c", "A", Side.BUY, 10, 100.0, 99.0, T0, 98.0)
    renamed, halved = entry(1, 7, to_symbol="B"), entry(2, 6, ratio=2.0)  # entered in the wrong order
    [out] = corrected([fill], [renamed, halved])
    assert (out.symbol, out.quantity, out.price, out.decision_price, out.stop_price) == (
        "B",
        20,
        50,
        49.5,
        49,
    )
    assert out.slippage_bps == pytest.approx(fill.slippage_bps)
    assert out.as_traded() == fill
    assert corrected([fill], []) == [fill]


def test_only_a_split_that_alpaca_lists() -> None:
    row = {"symbol": "A", "ex_date": EX, "kind": "split", "ratio": 0.1, "detail": "reverse_splits"}
    found = pd.DataFrame([row])
    listed_split(found, 1, 10, EX)
    for new, old, day in ((1, 5, EX), (1, 10, date(2027, 1, 5))):
        with pytest.raises(CorrectionError, match="Alpaca lists"):
            listed_split(found, new, old, day)
    with pytest.raises(CorrectionError, match="Alpaca lists: nothing"):
        listed_split(found.iloc[:0], 1, 10, EX)


# ---------------------------------------------------------------- two events in one stock
def doubled(book: Book) -> None:
    """The split of 2:1 is entered while Alpaca already shows what came after it."""
    with pytest.raises(CorrectionError, match="Alpaca has"):
        split(book.oms, book.broker, "A", 2, 1, EX, "x")
    entry = split(book.oms, book.broker, "A", 2, 1, EX, "x", more=True)
    with pytest.raises(CorrectionError, match="Alpaca has"):
        book.enter(entry)
    assert "not finished" in show(book.oms, book.broker, entry, more=True)
    book.enter(entry, more=True)
    assert book.oms.get_value(HALT_KEY)
    assert not book.ok()  # `resume` would halt again


@pytest.mark.parametrize(("sold", "left"), [(50, {"A": 374}), (424, {})])
def test_a_split_and_then_a_sale_on_the_website(book: Book, sold: float, left: dict[str, float]) -> None:
    book.broker_shows(cash=sold * 52.0, **left)
    doubled(book)
    with pytest.raises(CorrectionError, match="Alpaca has"):  # the last entry must match
        book.enter(by_hand("A", Side.SELL, sold - 1, 52.0, NOW - timedelta(hours=1), "x"))
    book.enter(by_hand("A", Side.SELL, sold, 52.0, NOW - timedelta(hours=1), "x"))
    assert book.oms.expected_positions() == left
    assert book.ok()


def test_a_sale_before_the_split_counts_in_old_shares(book: Book) -> None:
    book.broker_shows(A=324, cash=50 * 101.0)
    doubled(book)
    book.enter(by_hand("A", Side.SELL, 50, 101.0, T0 + timedelta(hours=3), "x"))
    assert book.ok()


def test_a_new_symbol_and_then_a_sale(book: Book) -> None:
    book.broker_shows(cash=212 * 90.0)
    entry = new_symbol("A", "B", EX, "renamed")
    with pytest.raises(CorrectionError, match="Alpaca has 0"):
        book.enter(entry)
    book.enter(entry, more=True)
    book.enter(by_hand("B", Side.SELL, 212, 90.0, NOW, "sold"))
    assert book.oms.expected_positions() == {}
    assert book.ok()


def test_a_fraction_paid_out_and_then_the_rest_sold(book: Book) -> None:
    book.broker_shows(cash=190.0 + 21 * 1000.0)
    entry = split(book.oms, book.broker, "A", 1, 10, EX, "x", cash_paid=190.0, more=True)
    assert entry.quantity == pytest.approx(-0.2)
    book.enter(entry, more=True)
    book.enter(by_hand("A", Side.SELL, 21, 1000.0, NOW, "x"))
    assert book.ok()


# ---------------------------------------------------------------- rounded up
def test_a_reverse_split_rounded_up(book: Book) -> None:
    book.broker_shows(A=22)  # 21.2, and Alpaca gave a whole share for the fraction
    with pytest.raises(CorrectionError, match=r"0\.8 .*--rounded-up"):
        split(book.oms, book.broker, "A", 1, 10, EX, "x")
    with pytest.raises(CorrectionError, match="--rounded-up"):
        split(book.oms, book.broker, "A", 1, 10, EX, "x", cash_paid=5.0)
    book.enter(split(book.oms, book.broker, "A", 1, 10, EX, "x", rounded_up=True))
    assert book.oms.expected_positions() == {"A": pytest.approx(22)}
    assert book.ok()  # no cash moved
    book.oms.set_value(HALT_KEY, "x")
    assert book.oms.fills()[-1].as_traded().by_hand


def test_rounding_up_gives_less_than_one_share_and_only_if_it_did(book: Book) -> None:
    book.broker_shows(A=23)
    with pytest.raises(CorrectionError, match="Alpaca has 23"):
        split(book.oms, book.broker, "A", 1, 10, EX, "x", rounded_up=True)
    book.broker_shows(A=53)
    with pytest.raises(CorrectionError, match="no fraction"):
        split(book.oms, book.broker, "A", 1, 4, EX, "x", rounded_up=True)
    book.broker_shows(A=21)
    with pytest.raises(CorrectionError, match="--cash-paid"):
        split(book.oms, book.broker, "A", 1, 10, EX, "x", rounded_up=True)


# ---------------------------------------------------------------- care
def test_a_sale_dated_before_the_purchase_is_pointed_out(book: Book) -> None:
    book.broker_shows(cash=212 * 90.0)
    early = by_hand("A", Side.SELL, 212, 90.0, T0 - timedelta(hours=1), "x")
    assert "check --at" in show(book.oms, book.broker, early)
    assert "check --at" not in show(book.oms, book.broker, replace(early, effective=NOW))


def test_a_busy_order_book_says_that_nothing_is_written(book: Book) -> None:
    book.broker_shows(A=424)
    entry = split(book.oms, book.broker, "A", 2, 1, EX, "x")
    book.oms._db.execute("PRAGMA busy_timeout = 50")
    other = sqlite3.connect(book.path, isolation_level=None)
    other.execute("BEGIN IMMEDIATE")
    with pytest.raises(CorrectionError, match="nothing written, try again"):
        book.enter(entry)
    other.execute("ROLLBACK")
    other.close()
    book.enter(entry)


def test_looking_at_orders_sends_none(book: Book) -> None:
    """`sync` may send an unanswered exit again; the correction only reads."""
    book.broker.fail_next = [Failure.TIMEOUT_BEFORE]
    order = book.oms.submit(
        OrderIntent(NOW.date(), NOW, "A", Side.SELL, 212, LiveOrderKind.LIMIT, LiveTif.DAY, 100.0, 99.0)
    )
    calls = book.broker.submit_calls
    refresh(book.oms, book.broker)
    assert book.broker.submit_calls == calls
    assert [o.client_order_id for o in book.oms.orders(open_only=True)] == [order.client_order_id]


def test_a_split_stays_known_under_a_later_symbol(book: Book) -> None:
    assert book.oms.split_on(EX) == set()
    book.broker_shows(A=424)
    book.enter(split(book.oms, book.broker, "A", 2, 1, EX, "x"))
    assert book.oms.split_on(EX) == {"A"}
    assert book.oms.split_on(EX - timedelta(days=1)) == set()
    book.broker_shows(B=424)
    book.enter(new_symbol("A", "B", EX, "x"))
    assert book.oms.split_on(EX) == {"B"}


def test_a_split_not_booked_yet_is_refused_under_either_symbol(book: Book) -> None:
    book.broker_shows(A=212)
    for to in ("", "B"):  # with a new symbol too, Alpaca still shows the old one
        entry = split(book.oms, book.broker, "A", 2, 1, EX, "x", to=to, more=True)
        with pytest.raises(CorrectionError, match="from before the split"):
            book.enter(entry, more=True)
    assert book.oms.corrections() == []


def test_one_split_per_stock_and_day(book: Book) -> None:
    book.broker_shows(A=374)
    first = split(book.oms, book.broker, "A", 2, 1, EX, "x", more=True)
    book.enter(first, more=True)
    with pytest.raises(CorrectionError, match="already entered"):
        book.enter(split(book.oms, book.broker, "A", 2, 1, EX, "x", more=True), more=True)
    book.enter(undo(book.oms, 1, "typo"))
    book.enter(first, more=True)  # taken back, it may be entered again
