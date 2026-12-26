"""Tests for the corporate-action store: fetch only gaps, never past today, offline errors."""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import pandas as pd
import pytest

from tests.data.conftest import daily_bars, store_actions
from walkforward.data.added_actions import from_records
from walkforward.data.adjustments import adjustment_factors, apply_factors
from walkforward.data.bars import session_dates
from walkforward.data.cache import BarCache
from walkforward.data.calendar import MarketCalendar
from walkforward.data.corporate_actions import (
    FIX_COLUMNS,
    MISLISTED,
    MISSING,
    MOVED,
    UNTOLD,
    WITHDRAWN,
    ActionStore,
    CacheMissError,
    InheritedActionStore,
    normalize_actions,
    share_changes,
)
from walkforward.data.lost_files import LostFilesError
from walkforward.data.manifest import Manifest
from walkforward.data.ratelimit import RateLimiter
from walkforward.data.sources.alpaca import AlpacaActionSource, AlpacaHttp
from walkforward.data.sources.base import (
    ACTION_COLUMNS,
    STOCK_DIVIDEND,
    ActionKind,
    ActionSource,
    SourceError,
    empty_actions,
)


class FakeActions:
    def __init__(self, rows: list[dict[str, object]]) -> None:
        self.rows = rows
        self.calls = 0
        self.requests: list[tuple[tuple[str, ...], date, date]] = []

    def fetch_actions(self, symbols: Sequence[str], start: date, end: date) -> pd.DataFrame:
        self.calls += 1
        self.requests.append((tuple(symbols), start, end))
        rows = [r for r in self.rows if r["symbol"] in symbols and start <= r["ex_date"] <= end]  # type: ignore[operator]
        return pd.DataFrame(rows, columns=list(ACTION_COLUMNS)) if rows else empty_actions()


def row(symbol: str, ex: date, kind: str = ActionKind.DIVIDEND.value, i: str = "1") -> dict[str, object]:
    return {"id": i, "symbol": symbol, "ex_date": ex, "kind": kind, "ratio": 1.0, "amount": 0.5, "detail": ""}


TODAY = date(2024, 6, 30)


def store(tmp_path: Path, source: FakeActions | None, per_request: int = 100) -> ActionStore:
    return ActionStore(
        tmp_path,
        Manifest(tmp_path / "m.sqlite"),
        source,
        symbols_per_request=per_request,
        today=lambda: TODAY,
    )


def test_fetches_once_then_reads_from_disk(tmp_path: Path) -> None:
    src = FakeActions(
        [row("A", date(2024, 2, 1)), row("B", date(2024, 3, 1), i="2"), row("A", date(2025, 1, 1), i="3")]
    )
    s = store(tmp_path, src)
    assert s.ensure(["A", "B"], date(2024, 1, 1), date(2024, 12, 31)) == 1
    assert src.requests == [(("A", "B"), date(2024, 1, 1), TODAY)]  # clamped to today
    assert s.ensure(["A", "B"], date(2024, 1, 1), date(2024, 12, 31)) == 0
    df = s.read()
    assert sorted(df["symbol"]) == ["A", "B"]
    assert isinstance(df["ex_date"].iloc[0], date)
    assert s.read(["B"])["ex_date"].tolist() == [date(2024, 3, 1)]
    assert s.manifest.partitions("actions")[0].rows == 2


def test_fetches_only_missing_range_and_batches(tmp_path: Path) -> None:
    src = FakeActions([row("A", date(2024, 2, 1)), row("A", date(2023, 6, 1), i="9")])
    s = store(tmp_path, src, per_request=1)
    s.ensure(["A"], date(2024, 1, 1), date(2024, 3, 31))
    s.ensure(["A", "B"], date(2023, 1, 1), date(2024, 3, 31))
    assert sorted(src.requests[1:]) == [
        (("A",), date(2023, 1, 1), date(2023, 12, 31)),
        (("B",), date(2023, 1, 1), date(2024, 3, 31)),
    ]
    assert len(s.read(["A"])) == 2


def test_missing_and_offline(tmp_path: Path) -> None:
    s = store(tmp_path, None)
    assert s.read().empty
    assert s.missing(["A"], date(2025, 1, 1), date(2025, 2, 1)) == {}  # entirely after today
    with pytest.raises(CacheMissError, match="no source"):
        s.ensure(["A"], date(2024, 1, 1), date(2024, 2, 1))
    assert s.ensure([], date(2024, 1, 1), date(2024, 2, 1)) == 0


def test_duplicate_rows_are_merged(tmp_path: Path) -> None:
    src = FakeActions([row("A", date(2024, 2, 1))])
    s = store(tmp_path, src)
    s.ensure(["A"], date(2024, 1, 1), date(2024, 2, 15))
    store_actions(s, pd.DataFrame([row("A", date(2024, 2, 1))], columns=list(ACTION_COLUMNS)))
    store_actions(s, empty_actions())
    assert len(s.read()) == 1


def test_actions_are_read_from_disk_once_until_the_file_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    loads: list[Path] = []
    real = pd.read_parquet

    def read_parquet(path: Path) -> pd.DataFrame:
        loads.append(path)
        return real(path)

    monkeypatch.setattr(pd, "read_parquet", read_parquet)
    s, other = store(tmp_path, None), store(tmp_path, None)  # `other`: as if another process
    inherited = InheritedActionStore(s, empty_actions())
    columns = list(ACTION_COLUMNS)
    store_actions(
        s, pd.DataFrame([row("A", date(2024, 2, 1)), row("B", date(2024, 2, 1), i="2")], columns=columns)
    )
    for symbol in ("A", "B", "A"):
        assert s.read([symbol])["symbol"].tolist() == [symbol]
    assert len(loads) == 1
    for mine in (s.read(), s.read(["A"])):
        mine.loc[:, "symbol"] = "changed"  # a caller's changes stay its own
        mine["amount"] = 9.0
    assert s.read()["symbol"].tolist() == ["A", "B"]
    assert s.read(["A"])["amount"].tolist() == [0.5]
    assert len(loads) == 1
    assert len(inherited.read()) == 2
    store_actions(s, pd.DataFrame([row("A", date(2024, 3, 1), i="3")], columns=columns))  # its own refresh
    assert len(s.read(["A"])) == 2
    store_actions(other, pd.DataFrame([row("A", date(2024, 4, 1), i="4")], columns=columns))  # and another's
    assert len(s.read(["A"])) == 3
    assert len(inherited.read(["A"])) == 3
    s.path.unlink()  # gone, but listed in the manifest: never read as "no actions"
    for gone in (s, inherited):
        with pytest.raises(LostFilesError):
            gone.read()


def test_cached_unit_splits_read_as_other(tmp_path: Path) -> None:
    """Rows cached before unit splits were mapped to `other` are corrected on read (PANW 2026-02-11)."""
    legacy = row("PANW", date(2024, 2, 11), ActionKind.SPLIT.value, "u") | {
        "ratio": 2.2005,
        "detail": "unit_splits",
    }
    real = row("NVDA", date(2024, 6, 10), ActionKind.SPLIT.value, "s") | {
        "ratio": 10.0,
        "detail": "forward_splits",
    }
    s = store(tmp_path, FakeActions([legacy, real]))
    s.ensure(["PANW", "NVDA"], date(2024, 1, 1), date(2024, 6, 30))
    got = s.read().set_index("symbol")["kind"].to_dict()
    assert got == {"PANW": ActionKind.OTHER.value, "NVDA": ActionKind.SPLIT.value}
    assert normalize_actions(empty_actions()).empty
    no_detail = pd.DataFrame({"kind": [ActionKind.SPLIT.value]})
    assert normalize_actions(no_detail) is no_detail


def test_inherited_actions_are_read_but_never_written_to_the_cache(tmp_path: Path) -> None:
    plain = store(tmp_path, FakeActions([row("BALL", date(2024, 2, 1)), row("X", date(2024, 2, 1), i="2")]))
    moved = pd.DataFrame([row("BALL", date(2017, 5, 17), "split", "3")], columns=list(ACTION_COLUMNS))
    both = InheritedActionStore(plain, moved)
    assert both.ensure(["BALL", "X"], date(2024, 1, 1), date(2024, 12, 31)) == 1
    assert both.read(iter(["BALL"]))["ex_date"].tolist() == [date(2017, 5, 17), date(2024, 2, 1)]
    assert both.read(["X"]).equals(plain.read(["X"]))
    assert len(both.read()) == 3
    assert len(plain.read()) == 2


def test_stock_dividends_cached_one_too_high_are_corrected_once(tmp_path: Path) -> None:
    """CBSH 2020-12-01: a 5% stock dividend was cached as 2.05. Merging writes the corrected row back."""
    old = row("CBSH", date(2020, 12, 1), "split", "a") | {"ratio": 2.05, "detail": "stock_dividends"}
    new = row("CBSH", date(2021, 12, 1), "split", "b") | {"ratio": 1.05, "detail": STOCK_DIVIDEND}
    s = store(tmp_path, FakeActions([]))
    store_actions(s, pd.DataFrame([old, new], columns=list(ACTION_COLUMNS)))
    assert s.read()["ratio"].tolist() == [1.05, 1.05]
    store_actions(s, pd.DataFrame([row("X", date(2021, 1, 4), i="c")], columns=list(ACTION_COLUMNS)))
    assert s.read(["CBSH"])["ratio"].tolist() == [1.05, 1.05]


def test_a_split_filed_twice_counts_once() -> None:
    filed = [
        row("CIG", date(2024, 5, 24), "split", "a") | {"ratio": 1.3, "detail": "forward_splits"},
        row("CIG", date(2024, 5, 24), "split", "b") | {"ratio": 2.3, "detail": "stock_dividends"},
        row("MDRR", date(2024, 7, 3), "split", "c") | {"ratio": 5.0, "detail": "forward_splits"},
        row("MDRR", date(2024, 7, 3), "split", "d") | {"ratio": 0.1, "detail": "reverse_splits"},
        row("X", date(2024, 7, 3), i="e") | {"amount": 0.1},
        row("X", date(2024, 7, 3), i="f") | {"amount": 0.1},
    ]
    assert normalize_actions(pd.DataFrame(filed))["id"].tolist() == ["a", "c", "d", "e", "f"]


def test_fixes_drop_foreign_rows_and_flag_misfiled_splits(tmp_path: Path) -> None:
    rows = [row("COR", date(2020, 1, 2), i="1"), row("COR", date(2020, 1, 2), i="2")]
    rows.append(row("NVS", date(2019, 4, 9), "split", "3") | {"ratio": 0.2, "detail": "reverse_splits"})
    plain = store(tmp_path, FakeActions([]))
    store_actions(plain, pd.DataFrame(rows, columns=list(ACTION_COLUMNS)))
    kind = rows[0]["kind"]
    fixes = pd.DataFrame(
        [("1", "COR", date(2020, 1, 2), kind, "drop"), ("3", "NVS", date(2019, 4, 9), "split", "flag")],
        columns=list(FIX_COLUMNS),
    )
    got = InheritedActionStore(plain, empty_actions(), fixes).read().set_index("id")["kind"].to_dict()
    assert got == {"2": kind, "3": ActionKind.OTHER.value}
    assert len(plain.listed()) == 3


def test_progress_is_reported_per_request(tmp_path: Path) -> None:
    src = FakeActions([row("A", date(2024, 2, 1))])
    s = store(tmp_path, src, per_request=1)
    steps: list[int] = []
    s.progress = lambda: steps.append(src.calls)
    s.ensure(["A", "B"], date(2024, 1, 1), date(2024, 6, 1))
    assert steps == [1, 2]


def test_share_changes_are_splits_and_new_symbols() -> None:
    kinds = {
        "a": ("split", "reverse_splits"),
        "b": ("split", STOCK_DIVIDEND),
        "c": ("other", "name_changes A -> B"),
        "h": ("other", "name_changes A -> A"),  # a new CUSIP or company name
        "i": ("other", "name_changes"),  # stored before the symbols were
        "d": ("other", "unit_splits"),
        "e": ("other", "cash_mergers"),
        "f": ("dividend", "cash_dividends"),
        "g": ("spinoff", "spin_offs new=X rate=1/4"),
    }
    day = date(2024, 2, 1)
    rows = [row("A", day, i=i) | {"kind": kind, "detail": detail} for i, (kind, detail) in kinds.items()]
    rows = [r | {"ratio": 0.1 if r["id"] == "a" else 1.05} for r in rows]
    rows.append(row("A", day, i="j") | {"kind": "split", "detail": "forward_splits", "ratio": 1.0})
    assert share_changes(pd.DataFrame(rows))["id"].tolist() == ["a", "b", "c", "i"]
    assert share_changes(empty_actions()).empty


# ---------------------------------------------------------------- entries that come late, change or go
class Clock:
    def __init__(self) -> None:
        self.hours = 0.0
        self.day = date(2024, 6, 20)

    def __call__(self) -> datetime:
        return datetime(2024, 6, 20, tzinfo=UTC) + timedelta(hours=self.hours)


def settling(tmp_path: Path, src: ActionSource | None, clock: Clock) -> ActionStore:
    return ActionStore(
        tmp_path,
        Manifest(tmp_path / "m.sqlite"),
        src,
        today=lambda: clock.day,
        settle_days=10,
        recheck_hours=4,
        retry_minutes=30,
        now=clock,
    )


def noted(tmp_path: Path) -> list[tuple[str, str, str]]:
    path = tmp_path / "actions" / "changes.jsonl"
    if not path.exists():
        return []
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return [(r["change"], r["symbol"], r["ex_date"]) for r in rows]


START = date(2024, 1, 1)


def test_an_entry_made_later_the_same_day_is_found_after_the_pause_and_only_once(tmp_path: Path) -> None:
    clock, src = Clock(), FakeActions([row("A", date(2024, 2, 1))])
    s = settling(tmp_path, src, clock)
    assert s.ensure(["A", "B"], START, clock.day) == 1
    src.rows.append(row("A", date(2024, 6, 20), i="late"))
    clock.hours = 3.9
    assert s.ensure(["A", "B"], START, clock.day) == 0  # polls in between ask nothing
    assert s.ensure(["A", "B"], date(2024, 6, 20), date(2024, 12, 31)) == 0
    clock.hours = 4
    assert s.ensure(["A", "B"], START, clock.day) == 1
    assert src.requests[-1] == (("A", "B"), date(2024, 6, 10), date(2024, 6, 20))  # 10 days back, no more
    assert s.read()["id"].tolist() == ["1", "late"]
    assert noted(tmp_path) == [("late", "A", "2024-06-20")]
    before = s.path.stat().st_mtime_ns
    clock.hours = 8
    assert s.ensure(["A", "B"], START, clock.day) == 1
    assert s.read()["id"].tolist() == ["1", "late"]
    assert s.path.stat().st_mtime_ns == before  # nothing new: the file isn't written again
    assert len(noted(tmp_path)) == 1


def test_an_entry_three_days_late_comes_with_the_next_days_request(tmp_path: Path) -> None:
    """A new process (nothing remembered) and a new day: one request for both, not two."""
    clock, src = Clock(), FakeActions([])
    settling(tmp_path, src, clock).ensure(["A"], START, clock.day)
    src.rows.append(row("A", date(2024, 6, 20), "split", "s") | {"ratio": 4.0, "detail": "forward_splits"})
    clock.day = date(2024, 6, 23)
    s = settling(tmp_path, src, clock)
    assert s.ensure(["A"], START, clock.day) == 1
    assert src.requests[-1] == (("A",), date(2024, 6, 13), date(2024, 6, 23))
    assert s.read()["ratio"].tolist() == [4.0]
    assert noted(tmp_path) == [("late", "A", "2024-06-20")]
    assert s.manifest.coverage("actions", "A") == [(START, date(2024, 6, 23))]


def test_a_changed_entry_is_replaced_and_a_missing_one_kept(tmp_path: Path) -> None:
    """Missing can mean withdrawn, or an answer that is cut off: a split must not go for that."""
    clock = Clock()
    src = FakeActions(
        [
            row("A", date(2024, 6, 18), i="amount"),
            row("A", date(2024, 6, 19), i="moved"),
            row("A", date(2024, 6, 20), i="moved far"),
            row("A", date(2024, 6, 20), "split", i="missing"),
        ]
    )
    s = settling(tmp_path, src, clock)
    s.ensure(["A"], START, clock.day)
    assert noted(tmp_path) == []  # a first answer isn't late
    src.rows = [
        row("A", date(2024, 6, 18), i="amount") | {"amount": 0.7},
        row("A", date(2024, 6, 12), i="moved"),
        row("A", date(2024, 5, 2), i="moved far"),  # out of the days asked for: as if missing
    ]
    for clock.hours in (5, 10):
        s.ensure(["A"], START, clock.day)
        got = s.read()
        assert list(zip(got["id"], got["ex_date"], got["amount"], strict=True)) == [
            ("moved", date(2024, 6, 12), 0.5),
            ("amount", date(2024, 6, 18), 0.7),
            ("moved far", date(2024, 6, 20), 0.5),
            ("missing", date(2024, 6, 20), 0.5),
        ]
        assert [n[0] for n in noted(tmp_path)] == ["changed", "changed", "gone", "gone"]  # once each
    lines = (tmp_path / "actions" / "changes.jsonl").read_text(encoding="utf-8").splitlines()
    before = {r["id"]: r["before"] for r in map(json.loads, lines) if r["change"] == "changed"}
    assert [r["amount"] for r in before["amount"]] == [0.5]
    assert [r["ex_date"] for r in before["moved"]] == ["2024-06-19"]
    src.rows = []
    clock.hours = 15
    s.ensure(["A"], START, clock.day)
    assert len(s.read()) == 4


def test_a_row_stored_under_two_dates_is_replaced_by_one(tmp_path: Path) -> None:
    clock = Clock()
    src = FakeActions([row("A", date(2024, 6, 18), "split", "s")])
    s = settling(tmp_path, src, clock)
    s.ensure(["A"], START, clock.day)
    both = [row("A", date(2024, 6, d), "split", "s") for d in (12, 18)]
    pd.DataFrame(both, columns=list(ACTION_COLUMNS)).to_parquet(s.path, index=False)
    assert len(s.read()) == 2
    clock.hours = 5
    s.ensure(["A"], START, clock.day)
    assert s.read()["ex_date"].tolist() == [date(2024, 6, 18)]


def test_a_row_that_another_process_stored_meanwhile_is_not_stored_twice(tmp_path: Path) -> None:
    clock, src = Clock(), FakeActions([])
    s = settling(tmp_path, src, clock)
    s.ensure(["A"], START, clock.day)
    s.ensure(["B"], date(2024, 1, 2), clock.day)  # other days: a request of its own, after A's
    src.rows = [row("A", date(2024, 6, 18), i="late"), row("B", date(2024, 6, 18), i="b")]
    ask = src.fetch_actions

    def meanwhile(symbols: Sequence[str], start: date, end: date) -> pd.DataFrame:
        if "B" in symbols:
            other = pd.DataFrame([src.rows[0]], columns=list(ACTION_COLUMNS))
            store_actions(settling(tmp_path, None, clock), other)
        return ask(symbols, start, end)

    src.fetch_actions = meanwhile  # type: ignore[method-assign]
    assert len(s.recheck(START, write=True).added) == 2
    assert s.read()["id"].tolist() == ["late", "b"]


def test_each_writer_has_its_own_file_and_leaves_none_behind(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    used: list[str] = []
    real = pd.DataFrame.to_parquet

    def write(self: pd.DataFrame, path: Path, **kw: bool) -> None:
        used.append(Path(path).name)
        real(self, path, **kw)  # type: ignore[call-overload]
        if len(used) == 3:
            raise OSError("disk full")

    monkeypatch.setattr(pd.DataFrame, "to_parquet", write)
    for i in "12":
        rows = pd.DataFrame([row(i, date(2024, 6, 18), i=i)], columns=list(ACTION_COLUMNS))
        store_actions(store(tmp_path, None), rows)
    s = store(tmp_path, None)
    with pytest.raises(OSError, match="disk full"):
        store_actions(s, pd.DataFrame([row("3", date(2024, 6, 18), i="3")], columns=list(ACTION_COLUMNS)))
    assert len(set(used)) == 3
    assert len(s.read()) == 2
    assert not list(s.path.parent.glob("*.tmp"))


def test_an_entry_is_stored_only_from_its_ex_date_on(tmp_path: Path) -> None:
    clock, src = Clock(), FakeActions([row("A", date(2024, 6, 21), "split")])
    s = settling(tmp_path, src, clock)
    s.ensure(["A"], START, date(2024, 12, 31))
    assert s.read().empty  # Alpaca lists it already; nothing may use it, and it can still change
    clock.day = date(2024, 6, 21)
    s.ensure(["A"], START, date(2024, 12, 31))
    assert s.read()["ex_date"].tolist() == [date(2024, 6, 21)]


def test_a_late_entry_changes_nothing_before_its_ex_date(tmp_path: Path) -> None:
    """Truncation: prices as of any day before the late split are the same with and without it."""
    clock, src = Clock(), FakeActions([row("A", date(2024, 6, 4))])
    s = settling(tmp_path, src, clock)
    s.ensure(["A"], START, clock.day)
    days = [date(2024, 6, d) for d in (3, 4, 5, 17, 18, 20)]
    bars = daily_bars("A", dict(zip(days, (100.0, 100.0, 100.0, 100.0, 50.0, 50.0), strict=True)))
    before = s.read()
    src.rows.append(row("A", date(2024, 6, 18), "split", "s") | {"ratio": 2.0, "detail": "forward_splits"})
    clock.hours = 4
    s.ensure(["A"], START, clock.day)

    def closes(actions: pd.DataFrame, as_of: date) -> list[float]:
        seen = bars[session_dates(pd.DatetimeIndex(bars.index.get_level_values("timestamp"))) <= as_of]
        return apply_factors(seen, BarCache.factors(seen, actions, as_of))["close"].tolist()

    for day in days[:4]:
        assert closes(s.read(), day) == closes(before, day)
    assert closes(before, days[-1])[3:] == [100.0, 50.0, 50.0]  # a crash that never was
    assert closes(s.read(), days[-1])[3:] == [50.0, 50.0, 50.0]


def test_offline_reads_and_older_ranges_are_as_before(tmp_path: Path) -> None:
    clock, src = Clock(), FakeActions([row("A", date(2024, 6, 20))])
    settling(tmp_path, src, clock).ensure(["A"], START, clock.day)
    offline = settling(tmp_path, None, clock)
    clock.hours = 100
    assert offline.missing(["A"], START, clock.day) == {}
    assert offline.ensure(["A"], START, clock.day) == 0  # due, but asked for once: no CacheMissError
    assert len(offline.read(["A"])) == 1
    s = settling(tmp_path, src, clock)
    assert s.ensure(["A"], START, date(2024, 6, 9)) == 0  # ends before the newest days: a backtest's range
    assert InheritedActionStore(s, empty_actions()).ensure(["A"], START, clock.day) == 1
    assert s.ensure(["A"], START, clock.day) == 0  # both share what was asked


def test_the_newest_days_are_asked_again_if_the_last_answer_ended_earlier(tmp_path: Path) -> None:
    clock, src = Clock(), FakeActions([])
    s = settling(tmp_path, src, clock)
    assert s.ensure(["A"], START, clock.day) == 1
    s2 = settling(tmp_path, src, clock)
    assert s2.ensure(["A"], START, date(2024, 6, 19)) == 1  # a sleeve's history ends the session before
    assert s2.ensure(["A"], START, clock.day) == 1
    assert s2.ensure(["A"], START, date(2024, 6, 19)) == 0


def test_a_failed_repeat_is_said_once_a_day_and_stops_nothing(tmp_path: Path) -> None:
    clock, src = Clock(), FakeActions([row("A", date(2024, 6, 18))])
    s = settling(tmp_path, src, clock)
    s.symbols_per_request = 1
    s.ensure(["A", "B"], START, clock.day)
    said: list[str] = []
    s.alert = lambda title, body: said.append(f"{title}: {body}")
    good, tries = src.fetch_actions, []

    def down(symbols: Sequence[str], start: date, end: date) -> pd.DataFrame:
        tries.append(symbols)
        raise OSError("down")

    src.fetch_actions = down  # type: ignore[method-assign]
    clock.hours = 4
    for clock.hours, tried in ((4, 1), (4.4, 1), (4.5, 2)):  # no new try for 30 minutes
        assert s.ensure(["A", "B"], START, clock.day) == 0
        assert tries == [["A"]] * tried  # after a failure the others aren't tried
    assert [x.split(".")[0] for x in said] == ["corporate actions not asked again: OSError: down"]
    assert len(s.read()) == 1
    clock.hours = 28
    s.ensure(["A"], START, clock.day)
    assert len(said) == 2  # still failing the next day
    with pytest.raises(OSError, match="down"):
        s.ensure(["A", "C"], START, clock.day)  # C was never asked for
    clock.day = date(2024, 6, 21)
    with pytest.raises(OSError, match="down"):
        s.ensure(["A"], START, clock.day)  # nor was this day
    src.fetch_actions = good  # type: ignore[method-assign]
    assert s.ensure(["A"], START, clock.day) == 1


def test_a_fault_in_our_own_code_is_not_taken_for_a_missing_answer(tmp_path: Path) -> None:
    clock, src = Clock(), FakeActions([])
    s = settling(tmp_path, src, clock)
    s.ensure(["A"], START, clock.day)
    clock.hours = 4
    src.fetch_actions = lambda *_: {}["rate"]  # type: ignore
    with pytest.raises(KeyError):
        s.ensure(["A"], START, clock.day)


def test_an_entry_listed_again_under_a_new_id_replaces_the_old_one(tmp_path: Path) -> None:
    clock = Clock()
    src = FakeActions(
        [
            row("A", date(2024, 6, 4), "split", "s1") | {"ratio": 0.05},
            row("A", date(2024, 6, 12), i="d1"),
            row("B", date(2024, 6, 12), i="regular"),
            row("C", date(2024, 6, 4), "split", "c1") | {"ratio": 0.05},
        ]
    )
    s = settling(tmp_path, src, clock)
    s.settle_days = 30
    s.ensure(["A", "B", "C"], START, clock.day)
    src.rows = [
        row("A", date(2024, 6, 17), "split", "s2") | {"ratio": 0.05},  # moved, under a new id
        row("A", date(2024, 6, 12), i="d2") | {"amount": 0.7},
        row("B", date(2024, 6, 12), i="regular"),
        row("B", date(2024, 6, 12), i="special")
        | {"detail": "cash_dividends special"},  # the first is still listed: two payments
        row("C", date(2024, 6, 17), "split", "c2") | {"ratio": 0.1},  # another split; c1 may just be missing
    ]
    clock.hours = 4
    s.ensure(["A", "B", "C"], START, clock.day)
    assert sorted(s.read()["id"]) == ["c1", "c2", "d2", "regular", "s2", "special"]
    lines = (tmp_path / "actions" / "changes.jsonl").read_text(encoding="utf-8").splitlines()
    notes = [(r["change"], r["id"]) for r in map(json.loads, lines)]
    assert sorted(n for n in notes if n[0] != "late") == [
        ("gone", "c1"),
        ("replaced", "d1"),
        ("replaced", "s1"),
    ]
    assert len(notes) == 7


D12, D17 = date(2024, 6, 12), date(2024, 6, 17)
REVERSE = {"ratio": 0.1}


def answers(
    tmp_path: Path, *steps: list[dict[str, object]], hours: float = 4
) -> tuple[ActionStore, list[str]]:
    """Each answer goes to a new process, `hours` after the one before. Also returns the alerts."""
    clock, said = Clock(), []
    for i, rows in enumerate(steps):
        clock.hours = hours * i
        s = settling(tmp_path, FakeActions(rows), clock)
        s.alert = lambda title, body: said.append(f"{title}: {body}")
        s.ensure(["A"], START, clock.day)
    return s, said


def test_a_split_listed_beside_its_successor_goes_once_it_is_missing_twice(tmp_path: Path) -> None:
    """1:10 moved from the 12th to the 17th under a new id, both listed for a while. Real move: none."""
    old, new = row("A", D12, "split", "a") | REVERSE, row("A", D17, "split", "c") | REVERSE
    days = [date(2024, 6, 11), D12, D17]
    closes = pd.Series([10.0, 10.0, 100.0], index=days)
    s, said = answers(tmp_path / "once", [old], [old, new], [new])
    assert s.read()["id"].tolist() == ["a", "c"]  # one answer can be incomplete
    assert said == []
    s, said = answers(tmp_path / "twice", [old], [old, new], [new], [new])
    assert s.read()["id"].tolist() == ["c"]
    assert adjustment_factors(s.read(), closes, D17).price.tolist() == pytest.approx([10.0, 10.0, 1.0])
    assert noted(tmp_path / "twice") == [
        ("late", "A", "2024-06-17"), ("gone", "A", "2024-06-12"), ("replaced", "A", "2024-06-12"),
    ]  # fmt: skip
    ((alert,),) = (said,)
    assert alert.startswith(f"{WITHDRAWN}: A split of 2024-06-12 (0.1), instead 2024-06-17 (0.1)")
    s, said = answers(tmp_path / "first", [old, new], [new], [new])  # both in the first answer
    assert (s.read()["id"].tolist(), len(said)) == (["c"], 1)


def test_a_dividend_listed_beside_its_correction_goes_once_it_is_missing_twice(tmp_path: Path) -> None:
    old, new = row("A", D12, i="a"), row("A", D12, i="c") | {"amount": 0.7}
    s, said = answers(tmp_path, [old], [old, new], [new], [new])
    assert s.read()["amount"].tolist() == [0.7]
    assert len(said) == 1


def test_a_real_repeat_stays_and_comes_back(tmp_path: Path) -> None:
    one, two = row("A", D12, "split", "1") | REVERSE, row("A", D17, "split", "2") | REVERSE
    both, part = [one, two], [two]
    s, said = answers(tmp_path / "not in a row", both, part, both, part, both)
    assert (len(s.read()), said) == (2, [])
    s, said = answers(tmp_path / "at once", both, part, part, hours=1.9)  # two services, one faulty hour
    assert (len(s.read()), said) == (2, [])
    s, said = answers(tmp_path / "nothing there", both, [], [], [])  # no successor in the answers
    assert (len(s.read()), said) == (2, [])
    s, said = answers(tmp_path / "missing twice", both, part, part, both)
    assert (len(s.read()), len(said)) == (2, 1)  # wrongly taken out and said; back when listed again


@pytest.mark.parametrize(
    "other",
    [
        row("A", D12, i="c") | {"detail": "cash_dividends special", "amount": 0.7},  # two payments
        row("A", D12, i="c"),  # the same twice: `read` counts it once already
        row("A", D12, "split", "c") | REVERSE,
        row("A", D17, i="c") | {"amount": 0.7},
    ],
)
def test_what_is_no_successor(tmp_path: Path, other: dict[str, object]) -> None:
    old = row("A", D12, i="a")
    s, said = answers(tmp_path, [old, other], [other], [other], [other])
    assert sorted(s.listed()["id"]) == ["a", "c"]
    assert [x for x in said if not x.startswith(MISLISTED)] == []


def test_splits_far_apart_are_two(tmp_path: Path) -> None:
    clock = Clock()
    rows = [row("A", d, "split", i) | REVERSE for d, i in ((date(2024, 6, 1), "1"), (D17, "2"))]
    src = FakeActions(rows)
    s = settling(tmp_path, src, clock)
    s.ensure(["A"], START, clock.day)
    src.rows = rows[1:]
    for _ in range(3):
        clock.hours += 4
        s._store(src.fetch_actions(["A"], START, clock.day), (["A"], START, clock.day))
    assert len(s.read()) == 2  # 16 days; the store asks for 10 again


def test_a_dividend_moved_to_another_day_is_only_said(tmp_path: Path) -> None:
    old, new = row("A", D12, i="a"), row("A", date(2024, 6, 13), i="c")
    s, said = answers(tmp_path, [old], [new], [new], [new], [new])
    assert s.read()["id"].tolist() == ["a", "c"]  # a fund can pay the same amount again
    ((alert,),) = (said,)
    assert alert.startswith(f"{MOVED}: A dividend of 2024-06-12 (0.5), listed 2024-06-13 (0.5)")


def asked_by(
    tmp_path: Path, rows: list[dict[str, object]], hours: float, said: list[str] | None = None
) -> ActionStore:
    """One request by a new process; without `said` it is one that sends no alerts."""
    clock = Clock()
    clock.hours = hours
    s = settling(tmp_path, FakeActions(rows), clock)
    if said is not None:
        s.alert = lambda title, body: said.append(f"{title}: {body}")
    s.ensure(["A"], START, clock.day)
    return s


def test_what_a_process_without_alerts_finds_is_told_by_the_next_with_one(tmp_path: Path) -> None:
    split = row("A", D12, "split", "a") | REVERSE, row("A", D17, "split", "c") | REVERSE
    paid = row("A", D12, i="d"), row("A", date(2024, 6, 13), i="e")
    said: list[str] = []
    asked_by(tmp_path, [*split, paid[0]], 0, said)
    now = [split[1], paid[1]]
    asked_by(tmp_path, now, 4, said)
    assert asked_by(tmp_path, now, 8).listed()["id"].tolist() == ["d", "e", "c"]
    assert said == []
    waiting = tmp_path / "actions" / UNTOLD
    with waiting.open("a", encoding="utf-8") as out:
        out.write('["half a li\n')
    asked_by(tmp_path, now, 12, said)
    asked_by(tmp_path, now, 16, said)
    assert [x.split(":")[0] for x in said] == [WITHDRAWN, MOVED]
    assert not waiting.exists()


def test_a_crash_while_passing_on_sends_again(tmp_path: Path) -> None:
    """Nothing is lost: neither what was being sent, nor what another process adds meanwhile."""
    store = asked_by(tmp_path, [row("A", D12, "split", "a") | REVERSE], 0)
    waiting = tmp_path / "actions" / UNTOLD
    waiting.write_text('["one", ""]\n', encoding="utf-8")

    def crash(title: str, body: str) -> None:
        with waiting.open("a", encoding="utf-8") as out:
            out.write('["two", ""]\n')
        raise RuntimeError("stopped")

    store.alert = crash
    with pytest.raises(RuntimeError):
        store._pass_on()
    said: list[str] = []
    store.alert = lambda title, body: said.append(title)
    store._pass_on()
    store._pass_on()
    assert said == ["one", "two"]


def test_alerts_that_cant_be_left_or_read_stop_nothing(tmp_path: Path) -> None:
    old, new = row("A", D12, "split", "a") | REVERSE, row("A", D17, "split", "c") | REVERSE
    asked_by(tmp_path, [old, new], 0)
    asked_by(tmp_path, [new], 4)
    (tmp_path / "actions" / UNTOLD).mkdir()
    assert asked_by(tmp_path, [new], 8).read()["id"].tolist() == ["c"]
    said: list[str] = []
    asked_by(tmp_path, [new], 12, said)
    assert said == []


def test_an_old_first_answer_is_not_the_one_before(tmp_path: Path) -> None:
    """Back from an older version, which kept no memory: the row may have been listed in between."""
    old, new = row("A", D12, "split", "a") | REVERSE, row("A", D17, "split", "c") | REVERSE
    asked_by(tmp_path, [old, new], 0)
    asked_by(tmp_path, [new], 4)
    week = 7 * 24
    assert len(asked_by(tmp_path, [new], 5 + week).read()) == 2
    assert len(asked_by(tmp_path, [new], 9 + week).read()) == 1


def test_the_time_between_the_two_answers(tmp_path: Path) -> None:
    old, new = row("A", D12, "split", "a") | REVERSE, row("A", D17, "split", "c") | REVERSE
    asked_by(tmp_path, [old, new], 0)
    asked_by(tmp_path, [new], 100)
    assert len(asked_by(tmp_path, [new], 4).read()) == 2  # the clock was set back: counted from now
    assert len(asked_by(tmp_path, [new], 5.9).read()) == 2
    assert len(asked_by(tmp_path, [new], 6).read()) == 1


def test_a_damaged_memory_of_missing_rows_starts_anew(tmp_path: Path) -> None:
    old, new = row("A", D12, "split", "a") | REVERSE, row("A", D17, "split", "c") | REVERSE
    answers(tmp_path, [old, new], [new])
    memory = tmp_path / "actions" / MISSING
    for damage in ("{", "[]", '{"a": 1}', '{"[1]": ["never", false]}'):
        memory.write_text(damage, encoding="utf-8")
        s, said = answers(tmp_path, [new])
        assert (len(s.read()), said) == (2, [])
    memory.unlink()
    memory.mkdir()  # can't be written: nothing is taken out, nothing stops
    s, said = answers(tmp_path, [new], [new], [new])
    assert (len(s.read()), said) == (2, [])


def test_a_note_that_cant_be_written_stops_nothing(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    clock, src = Clock(), FakeActions([])
    s = settling(tmp_path, src, clock)
    s.ensure(["A"], START, clock.day)
    (tmp_path / "actions" / "changes.jsonl").mkdir(parents=True)
    src.rows = [row("A", date(2024, 6, 18))]
    clock.hours = 4
    assert s.ensure(["A"], START, clock.day) == 1
    assert len(s.read()) == 1
    assert "changes.jsonl not written" in caplog.text


def test_an_unfinished_entry_stops_a_first_request_but_no_repeat(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"corporate_actions": {"cash_dividends": entries}})

    http = AlpacaHttp(
        "k", "s", limiter=RateLimiter(1000), retries=0, sleep=lambda _: None,
        transport=httpx.MockTransport(handler),
    )  # fmt: skip
    entries: list[dict[str, object]] = [{"id": "d1", "symbol": "A", "ex_date": "2024-06-12", "rate": 0.5}]
    clock = Clock()
    said: list[str] = []
    s = settling(tmp_path, AlpacaActionSource(http, back_days=10, ahead_days=1100), clock)
    s.alert = lambda title, body: said.append(body)
    s.ensure(["A"], START, clock.day)
    entries.append({"id": "d2", "symbol": "A", "ex_date": clock.day.isoformat(), "rate": None})
    clock.hours = 4
    s.ensure(["A"], START, clock.day)
    assert len(said) == 1
    assert "d2 of A has no rate" in said[0]
    assert s.read()["id"].tolist() == ["d1"]
    with pytest.raises(SourceError, match="d2 of A has no rate"):
        s.ensure(["NEW"], START, clock.day)


def dividend(
    symbol: str, day: date, amount: float, i: str, detail: str = "cash_dividends"
) -> dict[str, object]:
    return row(symbol, day, i=i) | {"amount": amount, "detail": detail}


def test_wrong_dividends_are_left_out_when_reading(tmp_path: Path) -> None:
    day = date(2024, 6, 12)
    stock = {"ratio": 1.05, "detail": STOCK_DIVIDEND}
    rows = [
        dividend("AGAIN", day, 0.51856, "1"),
        dividend("AGAIN", day, 0.51856, "2"),
        dividend("AGAIN", day, 0.5185600001, "3"),
        dividend("AGAIN", date(2024, 6, 13), 0.51856, "4"),
        dividend("LABELS", day, 0.15, "5"),
        dividend("LABELS", day, 0.15, "6", "cash_dividends special"),
        dividend("LABELS", day, 0.2, "7"),
        dividend("SHARES", day, 1.05, "8"),  # the share ratio as dollars
        dividend("SHARES", day, 0.25, "9"),  # paid beside the stock dividend
        row("SHARES", day, "split", "10") | stock,
        dividend("SHARES", date(2024, 6, 13), 1.05, "11"),
        dividend("SPLIT", day, 1.05, "12"),
        row("SPLIT", day, "split", "13") | {"ratio": 1.05, "detail": "forward_splits"},
        dividend("ROUND", day, 1.0323297, "14", "cash_dividends foreign"),
        dividend("ROUND", day, 1.04, "15", "cash_dividends foreign"),
        dividend("ROUND", day, 1.032329, "16", "cash_dividends foreign"),
        dividend("ROUND", day, 1.0345, "17", "cash_dividends foreign"),  # 0.2% more: no rounding
        dividend("TINY", day, 0.001519, "18"),
        dividend("TINY", day, 0.0015186, "19"),
    ]
    s = settling(tmp_path, None, Clock())
    store_actions(s, pd.DataFrame(rows, columns=list(ACTION_COLUMNS)))
    band = InheritedActionStore(s, empty_actions())
    for store in (s, band):
        left = {2, 3, 8, 14, 18}
        assert {int(i) for i in store.read()["id"]} == set(range(1, 20)) - left
        assert len(store.listed()) == len(pd.read_parquet(s.path)) == 19
        old = store.replace_added(empty_actions(), MarketCalendar(), rule=None)
        assert len(old.read()) == 19
    closes = pd.Series([100.0, 95.0], index=[date(2024, 6, 11), day])
    got = s.read(["SHARES"])
    factor = adjustment_factors(got[got["ex_date"] == day], closes, day).price.iloc[0]
    assert factor == pytest.approx((1 - 0.25 / 100) / 1.05)


def test_one_payment_listed_for_old_and_new_shares_counts_once(tmp_path: Path) -> None:
    """As Alpaca listed FSK on 2020-06-16: $0.15 for each old share is $0.60 after a reverse split 1:4."""
    day = date(2024, 6, 12)
    reverse, forward = {"ratio": 0.25}, {"ratio": 2.0, "detail": "forward_splits"}
    rows = [
        row("REV", day, "split", "1") | reverse,
        dividend("REV", day, 0.6, "2"),
        dividend("REV", day, 0.15, "3"),
        row("FWD", day, "split", "4") | forward,
        dividend("FWD", day, 0.0334, "5"),
        dividend("FWD", day, 0.01671, "6"),  # half, but for a rounding
        row("LABEL", day, "split", "7") | reverse,
        dividend("LABEL", day, 0.15, "8"),
        dividend("LABEL", day, 0.6, "9", "cash_dividends special"),
        row("OTHER", day, "split", "10") | reverse,
        dividend("OTHER", day, 0.15, "11"),
        dividend("OTHER", day, 0.61, "12"),  # 1.7% more: another payment
        row("LATER", date(2024, 6, 13), "split", "13") | reverse,
        dividend("LATER", day, 0.15, "14"),
        dividend("LATER", day, 0.6, "15"),
        row("ONE", day, "split", "16") | reverse,
        dividend("ONE", day, 0.6, "17"),
        row("UNIT", day, "split", "18") | {"ratio": 1.0},
        dividend("UNIT", day, 0.15, "19"),
        dividend("UNIT", day, 0.1502, "20"),
        row("TWO", day, "split", "21") | {"ratio": 0.5},
        row("TWO", day, "split", "22") | {"ratio": 0.2},
        dividend("TWO", day, 0.1, "23"),
        dividend("TWO", day, 1.0, "24"),  # both splits together 1:10
        row("CASH", day, "split", "25") | {"ratio": 1.01, "detail": STOCK_DIVIDEND},
        dividend("CASH", day, 1.01, "26"),  # the share ratio as dollars, so $1.00 is no part of it
        dividend("CASH", day, 1.0, "27"),
    ]
    s = settling(tmp_path, None, Clock())
    store_actions(s, pd.DataFrame(rows, columns=list(ACTION_COLUMNS)))
    assert {int(i) for i in s.read()["id"]} == set(range(1, 28)) - {2, 6, 24, 26}
    for store in (s, InheritedActionStore(s, empty_actions())):  # a run recorded which rule it used
        first = store.replace_added(empty_actions(), MarketCalendar(), rule="2026-12-25")
        assert {int(i) for i in first.read()["id"]} == set(range(1, 28)) - {26}
        with pytest.raises(ValueError, match="no rule '2027-01-01'"):
            store.replace_added(empty_actions(), MarketCalendar(), rule="2027-01-01").read()
    closes = pd.Series([4.2, 16.7], index=[date(2024, 6, 11), day])
    assert 4.2 * adjustment_factors(s.read(["REV"]), closes, day).price.iloc[0] == pytest.approx(16.2)


def test_a_payment_listed_for_old_and_new_shares_is_said(tmp_path: Path) -> None:
    day, clock = date(2024, 6, 12), Clock()
    split = row("REV", day, "split", "s") | {"ratio": 0.25}
    s = settling(
        tmp_path, FakeActions([split, dividend("REV", day, 0.15, "a"), dividend("REV", day, 0.6, "b")]), clock
    )
    said: list[tuple[str, str]] = []
    s.alert = lambda title, body: said.append((title, body))
    s.ensure(["REV"], START, clock.day)
    ((title, body),) = said
    assert title == MISLISTED
    assert body.startswith("REV 2024-06-12: $0.6. If")


def test_a_wrong_row_does_not_hide_the_added_one(tmp_path: Path) -> None:
    """Alpaca lists the ratio 1.05 as $1.05; $1.00 was really paid, within the 10% that count as the same."""
    day = date(2024, 6, 12)
    split = row("A", day, "split", "s") | {"ratio": 1.05, "detail": STOCK_DIVIDEND}
    s = settling(tmp_path, None, Clock())
    store_actions(s, pd.DataFrame([split, dividend("A", day, 1.05, "d")], columns=list(ACTION_COLUMNS)))
    added = from_records([("A", day, "dividend", 1.0, 1.0)])
    new = s.replace_added(added, MarketCalendar())
    got = new.read()
    assert got[got["kind"] == "dividend"]["amount"].tolist() == [1.0]
    assert len(new.added_in(["A"])) == 1
    old = s.replace_added(added, MarketCalendar(), rule=None)
    assert old.read()["amount"].max() == 1.05
    assert old.added_in(["A"]).empty


def test_a_wrong_dividend_that_another_process_stored_is_said_too(tmp_path: Path) -> None:
    src = FakeActions([dividend("TWIN", date(2024, 6, 12), 0.04, n) for n in "12"])
    said: list[str] = []
    for _ in range(2):  # a manual fetch, then the runner
        clock = Clock()
        s = settling(tmp_path, src, clock)
        s.alert = lambda title, body: said.append(title)
        s.ensure(["TWIN"], START, clock.day)
    assert said == [MISLISTED] * 2


def test_a_new_wrong_dividend_is_said_once(tmp_path: Path) -> None:
    clock = Clock()
    said: list[tuple[str, str]] = []
    pairs = [("OLD", date(2024, 6, 9)), ("TWIN", date(2024, 6, 12)), ("KNOWN", date(2024, 6, 12))]
    src = FakeActions([dividend(name, day, 0.04, f"{name}{n}") for name, day in pairs for n in "12"])
    s = settling(tmp_path, src, clock)
    s.added = from_records([("KNOWN", date(2024, 6, 12), "dividend", 1.0, 0.04, "instead")] * 2)
    s.calendar = MarketCalendar()
    s.alert = lambda title, body: said.append((title, body))
    names = ["OLD", "TWIN", "KNOWN"]
    for clock.hours in (0, 4):
        s.ensure(names, START, clock.day)
    ((title, body),) = said
    assert title == MISLISTED
    assert body.startswith("TWIN 2024-06-12: $0.04. If")
    assert s.read()["symbol"].value_counts().to_dict() == {"KNOWN": 2, "TWIN": 1, "OLD": 1}
    src.rows.append(dividend("OLD", date(2024, 6, 19), 0.3, "single"))
    clock.hours = 8
    s.ensure(names, START, clock.day)
    assert len(said) == 1


def test_a_clock_that_is_set_back_doesnt_stop_the_repeats(tmp_path: Path) -> None:
    clock, src = Clock(), FakeActions([])
    s = settling(tmp_path, src, clock)
    clock.hours = 10
    s.ensure(["A"], START, clock.day)
    clock.hours = 9
    assert s.ensure(["A"], START, clock.day) == 1
    assert s.ensure(["A"], START, clock.day) == 0


def test_recheck_adds_only_what_is_missing_on_days_once_fetched(tmp_path: Path) -> None:
    clock = Clock()
    src = FakeActions([row("A", date(2024, 3, 1), i="kept"), row("A", date(2024, 3, 5), i="gone")])
    s = settling(tmp_path, src, clock)
    s.ensure(["A"], START, date(2024, 6, 20))
    s.ensure(["B"], START, date(2024, 4, 30))
    src.rows = [
        row("A", date(2024, 3, 1), i="kept") | {"amount": 0.7},
        row("A", date(2024, 3, 20), i="a"),
        row("B", date(2024, 4, 30), i="b"),
        row("B", date(2024, 5, 2), i="not fetched yet"),
        row("A", date(2024, 2, 20), i="before the start"),
    ]
    coverage = [s.manifest.coverage("actions", x) for x in "AB"]
    for write in (False, True):
        found = InheritedActionStore(s, empty_actions()).recheck(date(2024, 3, 1), write=write)
        assert sorted(found.added["id"]) == ["a", "b"]
        assert found.changed["id"].tolist() == ["kept"]
        assert found.gone["id"].tolist() == ["gone"]
        assert len(s.read()) == (4 if write else 2)
    assert s.read()["amount"].tolist() == [0.5] * 4  # reported, not touched
    assert not s.recheck(date(2024, 3, 1), write=True).added.size
    assert len(s.read()) == 4
    assert noted(tmp_path) == [("late", "A", "2024-03-20"), ("late", "B", "2024-04-30")]
    assert [s.manifest.coverage("actions", x) for x in "AB"] == coverage
    with pytest.raises(CacheMissError, match="source"):
        settling(tmp_path, None, clock).recheck(START, write=False)
