"""What paper leaves out on an ex-date: found from the order book, written down, confirmed, left out."""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path

import pandas as pd
import pytest

from tests.live.conftest import utc
from walkforward.engine.orders import Side
from walkforward.live.brokers.base import BrokerPosition
from walkforward.live.ex_dates import (
    SPLITS_FILE,
    ExDate,
    MissedSplit,
    confirm,
    held_into,
    inside,
    missed,
    note_splits,
    read_splits,
    returns_without,
    shown,
    write_split,
)
from walkforward.live.oms import Correction, FillRecord, OrderManager, corrected

MON, TUE, WED = date(2027, 1, 4), date(2027, 1, 5), date(2027, 1, 6)
NOW = datetime(2027, 1, 5, 21, 30, tzinfo=UTC)


class Book(OrderManager):
    """An order book given by its fills and corrections."""

    def __init__(self, trades: list[tuple[date, float]], entries: list[Correction] | None = None) -> None:
        self.entries = entries or []
        self.raw = [
            FillRecord(str(i), "AAA", Side.BUY if q > 0 else Side.SELL, abs(q), 100.0, 100.0, utc(d, 9, 30))
            for i, (d, q) in enumerate(trades)
        ]

    def corrections(self) -> list[Correction]:
        return self.entries

    def fills(self, since: object = None, *, adding: object = None) -> list[FillRecord]:
        return corrected(self.raw, self.entries)


def actions(*rows: tuple[date, str, float]) -> pd.DataFrame:
    return pd.DataFrame(
        [{"symbol": "AAA", "ex_date": d, "kind": k, "ratio": v, "amount": v} for d, k, v in rows]
    )


SPLIT = ExDate("AAA", TUE, "split", 10.0, 4.0)


def test_a_stock_counts_if_it_was_held_over_the_night() -> None:
    """Also if it is sold at the ex-date's open; not if it is bought there."""
    pays = actions((TUE, "dividend", 0.5), (WED, "dividend", 0.5), (TUE, "spinoff", 1.0))
    assert held_into(Book([(MON, 10), (TUE, -10)]), pays, WED) == [ExDate("AAA", TUE, "dividend", 10.0, 0.5)]
    assert held_into(Book([(TUE, 10)]), pays, TUE) == []
    assert [e.day for e in held_into(Book([(MON, 10)]), pays, WED)] == [TUE, WED]
    assert held_into(Book([(MON, 10)]), pays, MON) == []  # not yet


def test_the_shares_are_those_of_the_day_after_an_earlier_split_was_entered() -> None:
    entry = Correction("split", "AAA", utc(TUE, 0, 0), "listed", ratio=2.0, id=1)
    book = Book([(MON, 10)], [entry])
    found = held_into(book, actions((TUE, "split", 2.0), (WED, "dividend", 1.0)), WED)
    assert [(e.day, e.shares) for e in found] == [(TUE, 10.0), (WED, 20.0)]
    assert shown(book, {"AAA": 20.0}, found[0])  # entered: Alpaca has booked it


def test_whether_alpaca_has_booked_it() -> None:
    held, sold = Book([(MON, 10)]), Book([(MON, 10), (TUE, -10)])
    assert shown(held, {"AAA": 10.0}, SPLIT) is False
    assert shown(held, {"AAA": 40.0}, SPLIT) is True
    assert shown(held, {"AAA": 7.0}, SPLIT) is None  # something else happened
    assert shown(held, {"AAA": 39.5}, SPLIT) is True  # a fraction was paid in cash
    small = ExDate("AAA", TUE, "split", 0.3, 2.0)
    assert shown(Book([(MON, 0.3)]), {"AAA": 0.4}, small) is None
    assert shown(sold, {}, SPLIT) is False
    assert shown(sold, {"AAA": 30.0}, SPLIT) is True


def test_a_later_new_symbol_does_not_hide_the_entry() -> None:
    renamed = Correction("symbol", "AAA", utc(WED, 0, 0), "listed", "NEW", id=2)
    entered = Correction("split", "AAA", utc(TUE, 0, 0), "listed", ratio=4.0, id=1)
    assert shown(Book([(MON, 10)], [entered, renamed]), {"NEW": 40.0}, SPLIT) is True
    assert shown(Book([(MON, 10)], [renamed]), {"NEW": 10.0}, SPLIT) is False
    assert shown(Book([(MON, 10)], [renamed]), {"NEW": 40.0}, SPLIT) is True


def test_the_amount_by_hand() -> None:
    """10 shares at 400 split 4:1 and open at 101: 30 shares are missing, $3,030. 1:10, open at 3,990: nine
    of ten shares are too many, $35,910."""
    loss = missed(SPLIT, 101.0)
    assert loss == MissedSplit("AAA", "2027-01-05", 4.0, 10.0, 3030.0, 3030.0)
    assert loss.text().endswith("a false loss of $3,030.00")
    gain = missed(ExDate("AAA", TUE, "split", 10.0, 0.1), 3990.0)
    assert gain.amount == pytest.approx(-35_910)
    assert "a false gain of $35,910.00" in gain.text()


def note(folder: Path, book: Book, there: dict[str, BrokerPosition], opens: dict[str, float]) -> MissedSplit:
    note_splits(book, there, [SPLIT], folder, lambda symbols, day: opens, NOW)
    [split] = read_splits(folder).values()
    return split


def test_without_the_open_the_amount_is_estimated(tmp_path: Path) -> None:
    held = {"AAA": BrokerPosition("AAA", 10, 100.0, 1_020.0)}
    book = Book([(MON, 10)])
    first = note(tmp_path, book, held, {})
    assert (first.amount, first.estimated) == (3060.0, True)  # 30 shares at the broker's 102
    assert "(estimated)" in first.text()
    assert note(tmp_path, book, held, {}) == first
    no_price = {"AAA": BrokerPosition("AAA", 10, 100.0, 0.0)}
    assert note(tmp_path, book, no_price, {}) == first  # not replaced by the worse estimate, 750
    better = note(tmp_path, book, held, {"AAA": 101.0})
    assert (better.amount, better.computed, better.estimated) == (3030.0, 3030.0, False)
    sold = Book([(MON, 10), (TUE, -10)])
    (tmp_path / "b").mkdir()
    assert note(tmp_path / "b", sold, {}, {}).amount == 750.0  # bought at 100: 25 a new share


def test_a_split_booked_later_waits_for_a_person_again(tmp_path: Path) -> None:
    book, opens = Book([(MON, 10)]), {"AAA": 100.0}
    old = {"AAA": BrokerPosition("AAA", 10, 100.0, 1_000.0)}
    split = note(tmp_path, book, old, opens)
    write_split(tmp_path, confirm(split, None, "seen"), NOW)
    assert note(tmp_path, book, old, opens).confirmed
    other = {"AAA": BrokerPosition("AAA", 7, 100.0, 700.0)}
    assert note(tmp_path, book, other, opens).confirmed  # not this split's doing
    new = {"AAA": BrokerPosition("AAA", 40, 25.0, 4_000.0)}
    late = note(tmp_path, book, new, opens)
    assert (late.booked, late.confirmed, late.amount) == (True, False, 3000.0)
    assert "confirm --amount 0" in late.alert("s", paper=True, champion=True)
    assert "--amount 0 --reason" in late.alert("s", paper=True, champion=True)
    for wrong in (None, 3000.0):
        with pytest.raises(ValueError, match="only --amount 0"):
            confirm(late, wrong, "seen")
    write_split(tmp_path, confirm(late, 0.0, "booked"), NOW)
    assert note(tmp_path, book, new, opens).confirmed
    again = note(tmp_path, book, old, opens)  # the entry was undone
    assert (again.booked, again.confirmed, again.amount) == (False, False, 3000.0)


def test_a_person_confirms_within_limits_and_the_last_entry_counts(tmp_path: Path) -> None:
    assert read_splits(tmp_path) == {}
    split = missed(SPLIT, 100.0)
    write_split(tmp_path, split, NOW)
    for wrong in (-5.0, 4500.01, 1e9, float("nan"), float("inf")):
        with pytest.raises(ValueError, match=r"between 0 and 1\.5 times"):
            confirm(split, wrong, "seen")
    with pytest.raises(ValueError, match="reason"):
        confirm(split, None, " ")
    zero = confirm(split, 0.0, "a mistake")
    write_split(tmp_path, zero, NOW)
    write_split(tmp_path, confirm(zero, 4500.0, "seen"), NOW)  # measured by the computed one, not by 0
    [last] = read_splits(tmp_path).values()
    assert (last.amount, last.computed, last.confirmed, last.reason) == (4500.0, 3000.0, True, "seen")
    assert confirm(last, None, "seen").amount == 3000.0
    gain = missed(ExDate("AAA", TUE, "split", 10.0, 0.1), 1000.0)
    assert confirm(gain, -9100.0, "seen").amount == -9100.0
    assert [p.name for p in tmp_path.iterdir()] == [SPLITS_FILE]
    assert len((tmp_path / SPLITS_FILE).read_text(encoding="utf-8").splitlines()) == 3


def test_only_the_return_of_the_ex_date_changes() -> None:
    """100,000 -> 92,000 -> 92,920: a false loss of 8,000 on the 5th, then really +1%."""
    equity = pd.Series({"2027-01-04": 100_000.0, "2027-01-05": 92_000.0, "2027-01-06": 92_920.0})
    split = MissedSplit("AAA", "2027-01-05", 10.0, 10.0, 8_000.0, 8_000.0)
    assert returns_without(equity, [split]).to_list() == pytest.approx([0.0, 0.01])
    assert returns_without(equity.drop("2027-01-05"), [split]).to_list() == pytest.approx([0.0092])
    assert returns_without(equity, []).to_list() == pytest.approx([-0.08, 0.01])
    assert inside(equity.iloc[1:], [split]) == []  # the first day of a series has no return
    assert returns_without(equity.iloc[1:], [split]).to_list() == pytest.approx([0.01])
    assert inside(equity.iloc[:0], [split]) == []
