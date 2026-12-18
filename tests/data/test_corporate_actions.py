"""Tests for the corporate-action store: fetch only gaps, never past today, offline errors."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from walkforward.data.corporate_actions import ActionStore, CacheMissError, normalize_actions
from walkforward.data.manifest import Manifest
from walkforward.data.sources.base import ACTION_COLUMNS, ActionKind, empty_actions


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
