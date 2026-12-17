"""The research snapshot: nothing after the cutoff reaches data/research (SPEC §9.4)."""

from __future__ import annotations

import json
import sqlite3
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from walkforward.agent.snapshot import ResearchSnapshot, cut_features
from walkforward.data.manifest import Manifest, Partition, file_sha256

CUTOFF = date(2026, 6, 17)
COLS = ["open", "high", "low", "close", "volume", "vwap", "trade_count"]


def bars(stamps: list[str], symbol: str = "AAA") -> pd.DataFrame:
    ts = pd.DatetimeIndex(pd.to_datetime(stamps, utc=True), name="timestamp")
    idx = pd.MultiIndex.from_arrays([ts, [symbol] * len(ts)], names=["timestamp", "symbol"])
    return pd.DataFrame(np.ones((len(ts), len(COLS))), index=idx, columns=COLS)


def put(root: Path, manifest: Manifest, dataset: str, period: str, frame: pd.DataFrame) -> Path:
    path = root / "bars" / dataset / "symbol=AAA" / f"{period}.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(path)
    manifest.record_partition(
        Partition(dataset, "AAA", period, file_sha256(path), len(frame), path.stat().st_size)
    )
    return path


def store(root: Path, name: str, end: str, built_at: str = "2026-12-16T09:00") -> Path:
    """A feature store: daily rows; one row's 3-day label resolves after the cutoff."""
    ts = pd.DatetimeIndex(
        pd.to_datetime(
            ["2026-06-12 13:30", "2026-06-16 13:30", "2026-06-17 13:30", "2026-06-18 13:30"], utc=True
        ),
        name="timestamp",
    )
    ends = pd.to_datetime(
        ["2026-06-15 20:00", "2026-06-17 20:00", "2026-06-22 20:00", "2026-06-23 20:00"], utc=True
    )
    frame = pd.DataFrame(
        {
            "symbol": "AAA",
            "ret_5m": [1.0, 2.0, 3.0, 4.0],
            "label_3d": [0.1, 0.2, 0.3, 0.4],
            "label_end_3d": ends,
            "label_tb_3d": [1.0, 1.0, -1.0, 1.0],
        },
        index=ts,
    )
    folder = root / "features" / name
    (folder / "symbols").mkdir(parents=True)
    frame.to_parquet(folder / "symbols" / "AAA.parquet")
    frame.set_index("symbol", append=True).to_parquet(folder / "panel.parquet")
    manifest = {"feature_set": name, "end": end, "rows": 4, "data_hash": "d", "built_at": built_at}
    (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return folder


@pytest.fixture
def src(tmp_path: Path) -> Path:
    root = tmp_path / "data"
    m = Manifest(root / "manifest.sqlite")
    put(root, m, "iex/1Min", "2026-05", bars(["2026-05-04 14:30"]))
    put(root, m, "iex/1Min", "2026-06", bars(["2026-06-16 14:30", "2026-06-17 19:59", "2026-06-18 14:30"]))
    put(root, m, "iex/1Min", "2026-07", bars(["2026-07-01 14:30"]))
    put(root, m, "iex/1Day", "all", bars(["2026-06-16 04:00", "2026-06-17 04:00", "2026-06-18 04:00"]))
    m.add_coverage("iex/1Min", ["AAA"], date(2026, 5, 1), date(2026, 7, 1))
    tables = {
        "actions/actions.parquet": pd.DataFrame(
            {
                "symbol": ["AAA", "AAA"],
                "ex_date": [date(2026, 6, 1), date(2026, 6, 20)],
                "kind": ["split"] * 2,
            }
        ),
        "universe/universe.parquet": pd.DataFrame(
            {
                "effective_date": [date(2026, 6, 1), date(2026, 7, 1)],
                "decision_date": [date(2026, 5, 29), date(2026, 6, 30)],
                "symbol": ["AAA", "AAA"],
            }
        ),
        "reference/sp500_changes.parquet": pd.DataFrame(
            {"date": [date(2026, 6, 17), date(2026, 6, 18)], "added": ["AAA", "BBB"]}
        ),
        "reference/alpaca_assets.parquet": pd.DataFrame({"symbol": ["AAA"], "tradable": [True]}),
    }
    for rel, frame in tables.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        frame.to_parquet(root / rel)
    (root / "reference" / "alpaca_assets.meta.json").write_text("{}", encoding="utf-8")
    store(root, "intraday_v1-aaa", "2026-06-16")
    store(root, "late_v1-bbb", "2026-07-10")  # built past the cutoff
    return root


def read_sessions(path: Path) -> list[str]:
    ts = pd.DatetimeIndex(pd.read_parquet(path).index.get_level_values("timestamp"))
    return sorted({d.isoformat() for d in ts.tz_convert("America/New_York").date})


def test_snapshot_holds_nothing_after_the_cutoff(src: Path, tmp_path: Path) -> None:
    dest = src / "research"
    report = ResearchSnapshot(src, dest, CUTOFF).run()
    bar_root = dest / "bars" / "iex"
    assert read_sessions(bar_root / "1Min" / "symbol=AAA" / "2026-05.parquet") == ["2026-05-04"]
    assert read_sessions(bar_root / "1Min" / "symbol=AAA" / "2026-06.parquet") == ["2026-06-16", "2026-06-17"]
    assert not (bar_root / "1Min" / "symbol=AAA" / "2026-07.parquet").exists()
    assert read_sessions(bar_root / "1Day" / "symbol=AAA" / "all.parquet") == ["2026-06-16", "2026-06-17"]
    assert (report.copied, report.truncated, report.skipped) == (1, 2, 1)
    # the manifest describes the copies: their hashes, and coverage clipped at the cutoff
    m = Manifest(dest / "manifest.sqlite")
    june = next(p for p in m.partitions("iex/1Min") if p.period == "2026-06")
    assert june.sha256 == file_sha256(bar_root / "1Min" / "symbol=AAA" / "2026-06.parquet")
    assert june.rows == 2
    assert m.coverage("iex/1Min", "AAA") == [(date(2026, 5, 1), CUTOFF)]
    # dated tables cut; undated ones copied with their metadata
    assert pd.read_parquet(dest / "actions" / "actions.parquet")["ex_date"].tolist() == [date(2026, 6, 1)]
    assert pd.read_parquet(dest / "universe" / "universe.parquet")["effective_date"].tolist() == [
        date(2026, 6, 1)
    ]
    assert pd.read_parquet(dest / "reference" / "sp500_changes.parquet")["added"].tolist() == ["AAA"]
    assert (dest / "reference" / "alpaca_assets.meta.json").exists()
    assert report.tables == 4
    # feature stores: one cut, one built past the cutoff left out
    assert report.feature_sets == ["intraday_v1-aaa"]
    assert report.left_out == ["late_v1-bbb"]
    assert not (dest / "features" / "late_v1-bbb").exists()
    manifest = json.loads(
        (dest / "features" / "intraday_v1-aaa" / "manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["snapshot_cutoff"] == CUTOFF.isoformat()
    assert manifest["source_built_at"] == "2026-12-16T09:00"
    assert manifest["data_hash"] != "d"
    assert json.loads((dest / "SNAPSHOT.json").read_text(encoding="utf-8")) == {"cutoff": CUTOFF.isoformat()}
    assert "left out (built past the cutoff): late_v1-bbb" in report.line()


def test_rerun_copies_only_what_changed(src: Path) -> None:
    dest = src / "research"
    ResearchSnapshot(src, dest, CUTOFF).run()
    again = ResearchSnapshot(src, dest, CUTOFF).run()
    assert (again.copied, again.unchanged) == (0, 1)
    assert again.feature_sets == []  # same build: not rewritten
    # the source's May partition is refetched (new hash): copied again
    m = Manifest(src / "manifest.sqlite")
    put(src, m, "iex/1Min", "2026-05", bars(["2026-05-04 14:30", "2026-05-05 14:30"]))
    third = ResearchSnapshot(src, dest, CUTOFF).run()
    assert third.copied == 1
    assert read_sessions(dest / "bars" / "iex" / "1Min" / "symbol=AAA" / "2026-05.parquet") == [
        "2026-05-04",
        "2026-05-05",
    ]
    # a rebuilt feature store is copied again
    (src / "features" / "intraday_v1-aaa").rename(src / "old")
    store(src, "intraday_v1-aaa", "2026-06-16", built_at="2026-12-17T09:00")
    assert ResearchSnapshot(src, dest, CUTOFF).run().feature_sets == ["intraday_v1-aaa"]


def test_a_later_cutoff_drops_partitions_it_no_longer_covers(src: Path) -> None:
    dest = src / "research"
    ResearchSnapshot(src, dest, date(2026, 7, 2)).run()
    july = dest / "bars" / "iex" / "1Min" / "symbol=AAA" / "2026-07.parquet"
    assert july.exists()
    ResearchSnapshot(src, dest, CUTOFF).run()  # an earlier cutoff (config change): July goes
    assert not july.exists()
    with sqlite3.connect(dest / "manifest.sqlite") as con:
        periods = {r[0] for r in con.execute("SELECT period FROM partitions WHERE dataset='iex/1Min'")}
    assert periods == {"2026-05", "2026-06"}


def test_labels_resolving_after_the_cutoff_are_blanked(src: Path) -> None:
    frame = pd.read_parquet(src / "features" / "intraday_v1-aaa" / "panel.parquet")
    out = cut_features(frame, CUTOFF)
    assert len(out) == 3  # 06-18 row gone
    # rows 06-12 and 06-16 resolve by the cutoff day; 06-17's 3-day label ends 06-22: blanked,
    # and the triple-barrier label of the same horizon with it
    assert out["label_3d"].isna().tolist() == [False, False, True]
    assert out["label_tb_3d"].isna().tolist() == [False, False, True]
    assert out["label_end_3d"].isna().tolist() == [False, False, True]
    assert out["ret_5m"].tolist() == [1.0, 2.0, 3.0]  # features stay


def test_a_label_without_an_end_column_is_refused() -> None:
    ts = pd.DatetimeIndex(pd.to_datetime(["2026-06-16 13:30"], utc=True), name="timestamp")
    with pytest.raises(ValueError, match="no end column"):
        cut_features(pd.DataFrame({"label_close": [0.1]}, index=ts), CUTOFF)


def test_never_over_the_main_data_folder(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="main data folder"):
        ResearchSnapshot(tmp_path, tmp_path, CUTOFF)


def test_sparse_source(tmp_path: Path) -> None:
    # a partition listed but missing on disk, coverage that starts after the cutoff, no tables and
    # no feature stores: nothing to copy, nothing fails
    root = tmp_path / "data"
    m = Manifest(root / "manifest.sqlite")
    m.record_partition(Partition("iex/1Min", "AAA", "2026-05", "x", 1, 1))
    m.add_coverage("iex/1Min", ["AAA"], date(2026, 7, 1), date(2026, 7, 31))
    report = ResearchSnapshot(root, tmp_path / "research", CUTOFF).run()
    assert (report.copied, report.truncated, report.tables, report.feature_sets) == (0, 0, 0, [])
    assert Manifest(tmp_path / "research" / "manifest.sqlite").coverage("iex/1Min", "AAA") == []


def test_per_symbol_files_with_an_unnamed_time_index() -> None:
    # the intraday store writes its per-symbol files with an unnamed DatetimeIndex (2026-12-17)
    ts = pd.DatetimeIndex(pd.to_datetime(["2026-06-17 13:44", "2026-06-18 13:44"], utc=True))
    ends = pd.to_datetime(["2026-06-17 14:00", "2026-06-18 14:00"], utc=True)
    frame = pd.DataFrame({"label_15m": [0.1, 0.2], "label_end_15m": ends}, index=ts)
    assert cut_features(frame, CUTOFF)["label_15m"].tolist() == [0.1]
    with pytest.raises(ValueError, match="time index"):
        cut_features(pd.DataFrame({"x": [1]}), CUTOFF)
