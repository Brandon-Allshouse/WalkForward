"""Tests for the corporate-action store: fetch only gaps, never past today, offline errors."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from walkforward.data.corporate_actions import (
    FIX_COLUMNS,
    ActionStore,
    CacheMissError,
    InheritedActionStore,
    normalize_actions,
    share_changes,
)
from walkforward.data.manifest import Manifest
from walkforward.data.sources.base import ACTION_COLUMNS, STOCK_DIVIDEND, ActionKind, empty_actions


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
    s._merge(pd.DataFrame([row("A", date(2024, 2, 1))], columns=list(ACTION_COLUMNS)))
    s._merge(empty_actions())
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
    s._merge(pd.DataFrame([row("A", date(2024, 2, 1)), row("B", date(2024, 2, 1), i="2")], columns=columns))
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
    s._merge(pd.DataFrame([row("A", date(2024, 3, 1), i="3")], columns=columns))  # its own refresh
    assert len(s.read(["A"])) == 2
    other._merge(pd.DataFrame([row("A", date(2024, 4, 1), i="4")], columns=columns))  # and another's
    assert len(s.read(["A"])) == 3
    assert len(inherited.read(["A"])) == 3
    s.path.unlink()
    assert s.read().empty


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
    s._merge(pd.DataFrame([old, new], columns=list(ACTION_COLUMNS)))
    assert s.read()["ratio"].tolist() == [1.05, 1.05]
    s._merge(pd.DataFrame([row("X", date(2021, 1, 4), i="c")], columns=list(ACTION_COLUMNS)))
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
    plain._merge(pd.DataFrame(rows, columns=list(ACTION_COLUMNS)))
    kind = rows[0]["kind"]
    fixes = pd.DataFrame(
        [("1", "COR", date(2020, 1, 2), kind, "drop"), ("3", "NVS", date(2019, 4, 9), "split", "flag")],
        columns=list(FIX_COLUMNS),
    )
    got = InheritedActionStore(plain, empty_actions(), fixes).read().set_index("id")["kind"].to_dict()
    assert got == {"2": kind, "3": ActionKind.OTHER.value}
    assert len(plain.read()) == 3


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
