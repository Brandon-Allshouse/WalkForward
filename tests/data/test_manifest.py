"""Tests for the cache manifest: interval arithmetic, coverage, partitions and snapshot hashes."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from walkforward.data.manifest import (
    Manifest,
    Partition,
    file_sha256,
    gaps,
    merge_intervals,
    runs,
    uncovered,
)

D = date


def test_merge_intervals_overlap_and_touching() -> None:
    merged = merge_intervals(
        [
            (D(2024, 1, 10), D(2024, 1, 12)),
            (D(2024, 1, 1), D(2024, 1, 5)),
            (D(2024, 1, 6), D(2024, 1, 7)),
            (D(2024, 1, 11), D(2024, 1, 11)),
        ]
    )
    assert merged == [(D(2024, 1, 1), D(2024, 1, 7)), (D(2024, 1, 10), D(2024, 1, 12))]
    assert merge_intervals([]) == []
    with pytest.raises(ValueError, match="after end"):
        merge_intervals([(D(2024, 1, 2), D(2024, 1, 1))])


def test_uncovered() -> None:
    days = [D(2024, 1, d) for d in (2, 3, 4, 5, 8)]
    assert uncovered(days, [(D(2024, 1, 3), D(2024, 1, 4))]) == [D(2024, 1, 2), D(2024, 1, 5), D(2024, 1, 8)]


def test_gaps() -> None:
    iv = [(D(2024, 1, 5), D(2024, 1, 10)), (D(2024, 1, 20), D(2024, 1, 25))]
    assert gaps(D(2024, 1, 1), D(2024, 1, 31), iv) == [
        (D(2024, 1, 1), D(2024, 1, 4)),
        (D(2024, 1, 11), D(2024, 1, 19)),
        (D(2024, 1, 26), D(2024, 1, 31)),
    ]
    assert gaps(D(2024, 1, 6), D(2024, 1, 9), iv) == []
    assert gaps(D(2024, 1, 8), D(2024, 1, 12), iv) == [(D(2024, 1, 11), D(2024, 1, 12))]
    assert gaps(D(2024, 2, 1), D(2024, 2, 2), iv) == [(D(2024, 2, 1), D(2024, 2, 2))]
    assert gaps(D(2023, 12, 1), D(2023, 12, 2), iv) == [(D(2023, 12, 1), D(2023, 12, 2))]


def test_runs_follow_sessions_not_calendar_days() -> None:
    sessions = [D(2024, 1, 4), D(2024, 1, 5), D(2024, 1, 8), D(2024, 1, 9), D(2024, 1, 10)]
    # Fri 5th -> Mon 8th is one run; 10th after a missing 9th starts a new run.
    assert runs([D(2024, 1, 5), D(2024, 1, 8), D(2024, 1, 10)], sessions) == [
        (D(2024, 1, 5), D(2024, 1, 8)),
        (D(2024, 1, 10), D(2024, 1, 10)),
    ]
    assert runs([], sessions) == []
    assert runs([D(2024, 1, 6)], sessions) == [(D(2024, 1, 6), D(2024, 1, 6))]


def test_coverage_roundtrip_and_merge(manifest: Manifest) -> None:
    manifest.add_coverage("sip/1Day", ["SPY", "QQQ"], D(2024, 1, 2), D(2024, 1, 5))
    manifest.add_coverage("sip/1Day", ["SPY"], D(2024, 1, 6), D(2024, 1, 10))
    manifest.add_coverage("sip/1Day", ["SPY"], D(2024, 2, 1), D(2024, 2, 2))
    assert manifest.coverage("sip/1Day", "SPY") == [
        (D(2024, 1, 2), D(2024, 1, 10)),
        (D(2024, 2, 1), D(2024, 2, 2)),
    ]
    many = manifest.coverage_many("sip/1Day", ["QQQ", "IWM"])
    assert many == {"QQQ": [(D(2024, 1, 2), D(2024, 1, 5))], "IWM": []}
    assert manifest.coverage("iex/1Min", "SPY") == []


def test_coverage_many_equals_one_by_one_for_any_number_of_symbols(manifest: Manifest) -> None:
    names = [f"S{i}" for i in range(300)] + ["BRK.B", "O'X", 'Q"Z']
    manifest.add_coverage("sip/1Day", names, D(2024, 1, 2), D(2024, 1, 5))
    manifest.add_coverage("sip/1Day", names[::2], D(2023, 1, 2), D(2023, 1, 5))
    manifest.add_coverage("iex/1Min", names, D(2020, 1, 2), D(2020, 1, 3))
    asked = names[50:] + [f"NONE{i}" for i in range(40_000)]  # over SQLite's 32,766 variables
    many = manifest.coverage_many("sip/1Day", iter([*asked, names[60]]))
    assert set(many) == set(asked)
    assert all(many[s] == manifest.coverage("sip/1Day", s) for s in names[50:])
    assert many["S50"] == [(D(2023, 1, 2), D(2023, 1, 5)), (D(2024, 1, 2), D(2024, 1, 5))]
    assert not any(many[s] for s in asked[len(names) - 50 :])
    assert manifest.coverage_many("sip/1Day", []) == {}


def test_partitions_bytes_and_snapshot_hash(manifest: Manifest) -> None:
    empty_hash = manifest.snapshot_hash("sip/1Min")
    manifest.record_partition(Partition("sip/1Min", "SPY", "2024-01", "a" * 64, 10, 1000))
    manifest.record_partition(Partition("sip/1Min", "QQQ", "2024-01", "b" * 64, 5, 500))
    assert manifest.dataset_bytes("sip/1Min") == 1500
    assert manifest.dataset_bytes("iex/1Min") == 0
    assert [p.symbol for p in manifest.partitions("sip/1Min")] == ["QQQ", "SPY"]
    assert [p.symbol for p in manifest.partitions("sip/1Min", ["SPY"])] == ["SPY"]
    h1 = manifest.snapshot_hash("sip/1Min")
    assert h1 != empty_hash
    assert manifest.snapshot_hash("sip/1Min", ["SPY"]) != h1
    manifest.record_partition(Partition("sip/1Min", "SPY", "2024-01", "c" * 64, 11, 1100))  # rewrite
    assert manifest.snapshot_hash("sip/1Min") != h1
    assert manifest.dataset_bytes("sip/1Min") == 1600


def test_datasets_and_summary(manifest: Manifest) -> None:
    assert manifest.summary() == []
    manifest.add_coverage("sip/1Day", ["SPY", "QQQ"], D(2024, 1, 2), D(2024, 1, 5))
    manifest.record_partition(Partition("sip/1Day", "SPY", "all", "a" * 64, 4, 400))
    manifest.add_coverage("actions", ["SPY"], D(2024, 1, 1), D(2024, 1, 31))
    assert manifest.datasets() == ["actions", "sip/1Day"]
    summary = {r["dataset"]: r for r in manifest.summary()}
    assert summary["sip/1Day"] == {
        "dataset": "sip/1Day",
        "symbols": 2,
        "first": "2024-01-02",
        "last": "2024-01-05",
        "partitions": 1,
        "rows": 4,
        "bytes": 400,
    }
    assert summary["actions"]["partitions"] == 0


def test_file_sha256(tmp_path: Path) -> None:
    f = tmp_path / "x.bin"
    f.write_bytes(b"abc")
    assert file_sha256(f) == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


def test_forget_removes_one_dataset_only(manifest: Manifest) -> None:
    day = date(2024, 1, 2)
    for dataset in ("sip/1Day", "iex/1Day"):
        manifest.add_coverage(dataset, ["A"], day, day)
        manifest.record_partition(Partition(dataset, "A", "all", "h", 1, 10))
    manifest.add_coverage("iex/1Min", ["A"], day, day)  # asked, nothing stored
    assert manifest.stored_datasets() == ["iex/1Day", "sip/1Day"]
    manifest.add_coverage("notes/sip/1Day", ["A"], day, day)
    assert manifest.forget(lambda: ["sip/1Day"], lambda d: f"notes/{d}") == ["sip/1Day"]
    assert manifest.stored_datasets() == ["iex/1Day"]
    assert manifest.datasets() == ["iex/1Day", "iex/1Min"]
    assert manifest.coverage("sip/1Day", "A") == []
    assert manifest.dataset_bytes("sip/1Day") == 0


def test_forget_undoes_everything_on_an_error(manifest: Manifest) -> None:
    day = date(2024, 1, 2)
    manifest.add_coverage("sip/1Day", ["A"], day, day)

    def broken(_: str) -> str:
        raise RuntimeError("stop")

    with pytest.raises(RuntimeError):
        manifest.forget(lambda: ["sip/1Day"], broken)
    assert manifest.coverage("sip/1Day", "A") == [(day, day)]
