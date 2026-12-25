"""The research snapshot: nothing after the cutoff reaches data/research (SPEC §9.4)."""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import time
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from walkforward.agent.snapshot import (
    ResearchSnapshot,
    SnapshotReport,
    cut_features,
    reserve_left_out,
    snapshot_now,
)
from walkforward.config import ReserveConfig, load_system_config
from walkforward.data.lost_files import LostFilesError
from walkforward.data.manifest import Manifest, Partition, file_sha256
from walkforward.data.reserve import ReserveError, companies, draw, freeze, is_drawn, load_assignment

CUTOFF = date(2026, 6, 17)
COLS = ["open", "high", "low", "close", "volume", "vwap", "trade_count"]


def bars(stamps: list[str], symbol: str = "AAA") -> pd.DataFrame:
    ts = pd.DatetimeIndex(pd.to_datetime(stamps, utc=True), name="timestamp")
    idx = pd.MultiIndex.from_arrays([ts, [symbol] * len(ts)], names=["timestamp", "symbol"])
    return pd.DataFrame(np.ones((len(ts), len(COLS))), index=idx, columns=COLS)


def put(
    root: Path, manifest: Manifest, dataset: str, period: str, frame: pd.DataFrame, symbol: str = "AAA"
) -> Path:
    path = root / "bars" / dataset / f"symbol={symbol}" / f"{period}.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(path)
    manifest.record_partition(
        Partition(dataset, symbol, period, file_sha256(path), len(frame), path.stat().st_size)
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
                "id": ["1", "2"],
                "symbol": ["AAA", "AAA"],
                "ex_date": [date(2026, 6, 1), date(2026, 6, 20)],
                "kind": ["split"] * 2,
                "detail": ["forward_splits"] * 2,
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
            {
                "date": [date(2026, 6, 17), date(2026, 6, 18)],
                "added": ["AAA", "BBB"],
                "reason": ["Bought by X (now Y)."] * 2,
            }
        ),
        "reference/alpaca_assets.parquet": pd.DataFrame({"symbol": ["AAA"], "tradable": [True]}),
        # Not copied either: a listing per day, bill rates (only main tests need them), measured spreads
        "reference/assets_daily/2026-06-16.parquet": pd.DataFrame({"symbol": ["AAA"], "shortable": [True]}),
        "reference/bill_rates.parquet": pd.DataFrame({"bill_13w": [4.0]}),
        "costs/spreads_sip/2026-06-16.parquet": pd.DataFrame({"symbol": ["AAA"]}),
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
    # dated tables cut; the listings of today are left out
    assert pd.read_parquet(dest / "actions" / "actions.parquet")["ex_date"].tolist() == [date(2026, 6, 1)]
    assert pd.read_parquet(dest / "universe" / "universe.parquet")["effective_date"].tolist() == [
        date(2026, 6, 1)
    ]
    assert pd.read_parquet(dest / "reference" / "sp500_changes.parquet")["added"].tolist() == ["AAA"]
    assert pd.read_parquet(dest / "reference" / "sp500_changes.parquet")["reason"].tolist() == [""]
    assert [p.name for p in (dest / "reference").iterdir()] == ["sp500_changes.parquet"]
    assert not (dest / "costs").exists()
    assert report.tables == 3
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


@pytest.mark.parametrize("name", ["manifest.sqlite", "universe/universe.parquet"])
def test_a_missing_source_file_never_empties_the_copy(src: Path, name: str) -> None:
    dest = src / "research"
    ResearchSnapshot(src, dest, CUTOFF).run()
    before = {p: p.read_bytes() for p in dest.rglob("*") if p.is_file()}
    (src / name).unlink()
    with pytest.raises(FileNotFoundError, match="stays as it is"):
        ResearchSnapshot(src, dest, CUTOFF).run()
    assert {p: p.read_bytes() for p in dest.rglob("*") if p.is_file()} == before
    assert not (src / name).exists()  # nor is an empty one made in the main folder


@pytest.mark.parametrize("name", ["bars", "features"])
def test_never_through_a_link(src: Path, name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    dest = src / "research"
    ResearchSnapshot(src, dest, CUTOFF).run()
    before = sorted(p for p in (src / name).rglob("*"))
    resolve = Path.resolve  # links need special rights on Windows: pretend that the folder is one

    def linked(self: Path, strict: bool = False) -> Path:
        return resolve(src / name) if self == dest / name else resolve(self, strict)

    monkeypatch.setattr(Path, "resolve", linked)
    with pytest.raises(ValueError, match="is a link"):
        ResearchSnapshot(src, dest, CUTOFF).run()
    assert sorted(p for p in (src / name).rglob("*")) == before


def test_a_copied_store_gains_the_symbols_known_later(src: Path) -> None:
    original = src / "features" / "intraday_v1-aaa"
    aaa = pd.read_parquet(original / "symbols" / "AAA.parquet")
    aaa.to_parquet(original / "symbols" / "BBB.parquet")
    dest = src / "research"
    copied = dest / "features" / "intraday_v1-aaa" / "symbols"
    ResearchSnapshot(src, dest, CUTOFF).run()
    assert [p.stem for p in copied.glob("*.parquet")] == ["AAA"]
    universe = pd.read_parquet(src / "universe" / "universe.parquet")
    row = {"effective_date": [date(2026, 7, 1)], "decision_date": [date(2026, 6, 30)], "symbol": ["BBB"]}
    pd.concat([universe, pd.DataFrame(row)]).to_parquet(src / "universe" / "universe.parquet")
    ResearchSnapshot(src, dest, date(2026, 7, 2)).run()
    assert sorted(p.stem for p in copied.glob("*.parquet")) == ["AAA", "BBB"]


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


# ---------------------------------------------------------------- which rows and files exist
BEFORE, AFTER = date(2026, 6, 16), date(2026, 6, 18)
SESSIONS = [f"2026-0{m}-{d:02d}" for m, d in ((4, 1), (5, 1), (6, 16), (6, 17), (6, 18), (9, 1))]
STAYS, GOES = "STAY", "GONE"  # members alike to the cutoff; GONE is bought in July


def daily(days: list[str], symbol: str, close: float, volume: float = 1.0) -> pd.DataFrame:
    frame = bars([f"{d} 04:00" for d in days], symbol)
    return frame.assign(close=close, volume=volume)


def members(rows: list[tuple[str, date]]) -> pd.DataFrame:
    """`(symbol, decision date)` rows; effective the day after."""
    return pd.DataFrame(
        {
            "effective_date": [date.fromordinal(d.toordinal() + 1) for _, d in rows],
            "decision_date": [d for _, d in rows],
            "rank": range(1, len(rows) + 1),
            "symbol": [s for s, _ in rows],
            "life_start": [date(2016, 1, 4)] * len(rows),
        }
    )


@pytest.fixture
def market(tmp_path: Path) -> Path:
    """A survivor, a stock that is bought after the cutoff, one that enters later, companies renamed later."""
    root = tmp_path / "data"
    m = Manifest(root / "manifest.sqlite")
    files = {
        STAYS: daily(SESSIONS, STAYS, 10.0),
        GOES: daily(SESSIONS[:5], GOES, 10.0),
        "LATE": daily(SESSIONS, "LATE", 3.0),  # small until it enters a band in July
        "OLD": daily(SESSIONS[:5], "OLD", 20.0),  # renamed NEW in July
        "NEW": daily(SESSIONS, "NEW", 20.0),
        "LONE": daily(SESSIONS, "LONE", 30.0),  # was PAST; the vendor dropped PAST's bars
        "FIRST": daily(SESSIONS[:1], "FIRST", 20.0),  # NEW's company until April
        "SPUN": daily(SESSIONS[:5], "SPUN", 41.0),  # shared KEPT's bars long ago, another company since
        "KEPT": daily(SESSIONS, "KEPT", 40.0),
        # out of the top 100 before minute bars begin; the minute bars are there because it came back in July
        "BACK": daily(SESSIONS, "BACK", 50.0),
        "HALT": daily(SESSIONS[:3], "HALT", 5.0),  # stopped on the eve of the cutoff
        "DEAD": pd.concat(  # stopped in April; empty bars bridge the gap to the ticker's next user
            [daily(SESSIONS[:1], "DEAD", 6.0), daily(SESSIONS[1:4], "DEAD", 6.0, 0.0)]
        ),
        "SPY": daily(SESSIONS, "SPY", 500.0),
        "SMH": daily(SESSIONS, "SMH", 200.0),
    }
    for symbol, frame in files.items():
        put(root, m, "sip/1Day", "all", frame, symbol)
    m.add_coverage("sip/1Day", files, date(2016, 1, 4), date(2026, 12, 1))
    m.add_coverage("actions", files, date(2016, 1, 4), date(2026, 12, 1))
    for symbol in (STAYS, GOES, "NEW", "LATE", "BACK", "SPY"):
        put(root, m, "iex/1Min", "2026-05", bars(["2026-05-04 14:30"], symbol), symbol)
        m.add_coverage("iex/1Min", [symbol], date(2026, 5, 1), date(2026, 12, 1))
    put(root, m, "sip/1Min", "2026-05", bars(["2026-05-04 14:30"], "SMH"), "SMH")
    now, spring = date(2026, 5, 29), date(2026, 3, 31)
    current = [STAYS, GOES, "NEW", "LONE", "KEPT", "HALT"]
    band = members(
        [
            ("NEW", spring),
            ("DEAD", spring),
            *((s, now) for s in current),
            *((s, AFTER) for s in (STAYS, "LATE")),
        ]
    )
    top = members([("BACK", date(2020, 1, 31)), *((s, now) for s in (STAYS, GOES, "NEW")), ("BACK", AFTER)])
    changes = [("NEW", "1"), ("OLD", "1"), ("LONE", "2"), (STAYS, "3")]  # STAY only changes its CUSIP
    noon = pd.Timestamp("2026-06-16 16:00", tz="UTC")
    ciks = {s: f"{i:010d}" for i, s in enumerate([*current, "LATE", "DEAD"], start=1)}
    tickers = pd.DataFrame(
        {
            "ticker": list(ciks),
            "cik": list(ciks.values()),
            "name": [f"{s} as named today" for s in ciks],
            "valid_from": None,
            "valid_to": [date(2026, 7, 1) if s == GOES else BEFORE if s == "HALT" else None for s in ciks],
            "source": ["override" if s == GOES else "search" for s in ciks],
            "resolved_at": "2026-12-21",
        }
    )
    filings = pd.DataFrame(
        {
            "cik": list(ciks.values()),
            **dict.fromkeys(("filing_date", "tradable_session"), BEFORE),
            **dict.fromkeys(("available_at", "first_seen_at"), noon),
        }
    )
    tables = {
        "universe/universe.parquet": top,
        **{f"universe/us_broad/{b}.parquet": band for b in ("large", "mid", "small")},
        "universe/us_broad/renames.parquet": pd.DataFrame(
            [
                ("FIRST", "NEW", date(2026, 3, 1), date(2026, 4, 1)),
                ("OLD", "NEW", date(2026, 4, 2), AFTER),
                ("SPUN", "KEPT", date(2016, 1, 4), AFTER),
            ],
            columns=["dropped", "kept", "start", "end"],
        ),
        "universe/us_broad/endings.parquet": pd.DataFrame(
            {
                "symbol": [
                    "DEAD",
                    "HALT",
                    GOES,
                    "BACK",
                ],  # BACK: in the top 100 only, under an earlier ticker
                "last_session": [date(2026, 4, 1), BEFORE, AFTER, date(2026, 4, 1)],
                "cause": "deal",
                "loss": 0.0,
            }
        ),
        "universe/us_broad/inherited_actions.parquet": pd.DataFrame(
            {"symbol": ["NEW", STAYS, GOES, STAYS], "ex_date": [BEFORE, BEFORE, BEFORE, AFTER]}
        ),
        "universe/us_broad/action_fixes.parquet": pd.DataFrame({"symbol": ["LATE"], "ex_date": [BEFORE]}),
        "actions/actions.parquet": pd.DataFrame(
            {
                "id": [*(i for _, i in changes), "4", "5"],
                "symbol": [*(s for s, _ in changes), "OLD", "LATE"],
                "ex_date": [date(2026, 7, 1)] * len(changes) + [BEFORE] * 2,
                "detail": ["name_changes"] * len(changes) + ["cash_dividends"] * 2,
            }
        ),
        "earnings/tickers.parquet": tickers,
        "earnings/filings.parquet": filings,
        "earnings_broad/tickers.parquet": tickers,
        "earnings_broad/filings.parquet": filings,
        "insiders/purchases.parquet": pd.DataFrame(
            {
                "ticker": ["PAST", GOES],
                "issuer_cik": [ciks["LONE"], ciks[GOES]],
                "event_date": BEFORE,
                "knowledge_date": noon,
            }
        ),
        "reference/symbol_directory.parquet": pd.DataFrame(
            {"symbol": [STAYS, "NEW", "SMH"], "etf": [False, False, True]}
        ),
        "reference/alpaca_assets.parquet": pd.DataFrame({"symbol": [STAYS, "NEW"]}),
    }
    for rel, frame in tables.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        frame.to_parquet(root / rel)
    (root / "universe" / "us_broad" / "directories").mkdir()
    return root


@pytest.fixture(autouse=True)
def listed_by_the_cutoff(monkeypatch: pytest.MonkeyPatch) -> None:
    """The archived directories: LONE appears only in the copy made after the cutoff."""

    def copies(folder: Path) -> list[tuple[date, pd.DataFrame]]:
        old = pd.DataFrame({"symbol": [STAYS, GOES, "OLD", "PAST", "KEPT"]})
        return [(BEFORE, old), (AFTER, pd.DataFrame({"symbol": ["LONE"]}))] if folder.exists() else []

    monkeypatch.setattr("walkforward.agent.snapshot.read_directories", copies)


def take(root: Path) -> tuple[Path, SnapshotReport]:
    dest = root / "research"
    return dest, ResearchSnapshot(root, dest, CUTOFF, core=["SPY"]).run()


def everything_about(dest: Path, symbol: str) -> dict[str, object]:
    """All a reader can find on a symbol: files, rows (its own name and number left out), coverage."""
    out: dict[str, object] = {}
    cik = ""
    for path in sorted(dest.rglob("*.parquet")):
        rel = path.relative_to(dest).as_posix()
        table = pd.read_parquet(path)
        if rel.startswith("bars/"):
            if f"symbol={symbol}/" in rel:
                out[rel.replace(symbol, "X")] = table.reset_index(drop=True).to_csv()
            continue
        key = next((c for c in ("symbol", "ticker", "cik") if c in table), None)
        if key is None or rel.startswith("insiders/"):
            continue
        mine = table[table[key] == (cik if key == "cik" else symbol)]
        out[rel] = mine.drop(columns=["rank", "cik", key], errors="ignore").to_csv(index=False)
        if key == "ticker":
            cik = str(mine["cik"].iloc[0])
            filings = pd.read_parquet(path.with_name("filings.parquet"))
            out[f"{rel} filings"] = filings[filings["cik"] == cik].drop(columns="cik").to_csv(index=False)
    with sqlite3.connect(dest / "manifest.sqlite") as con:
        for name, columns in (("coverage", "dataset, start, end"), ("partitions", "dataset, period, rows")):
            query = f"SELECT {columns} FROM {name} WHERE symbol=? ORDER BY 1, 2"
            out[name] = con.execute(query, (symbol,)).fetchall()
    return out


def test_a_stock_that_vanishes_later_looks_like_one_that_survives(market: Path) -> None:
    dest, _ = take(market)
    gone = everything_about(dest, GOES)
    assert gone == everything_about(dest, STAYS)
    assert gone["bars/sip/1Day/symbol=X/all.parquet"]
    assert gone["earnings/tickers.parquet filings"] != "\n"
    # the lists of today, which only the survivor is on, are not there
    assert not (dest / "reference").exists()


def test_a_later_entrant_or_name_is_nowhere(market: Path) -> None:
    dest, report = take(market)
    hidden = {"LATE", "NEW", "LONE"}
    for path in dest.rglob("*"):
        assert not {part.removeprefix("symbol=") for part in path.parts} & hidden, path
        if path.suffix == ".parquet":
            table = pd.read_parquet(path).reset_index()
            for col in {"symbol", "ticker"} & set(table.columns):
                assert not set(table[col]) & hidden, path
    raw = (dest / "manifest.sqlite").read_bytes()
    assert not [s for s in hidden if s.encode() in raw]
    # their members' rows stand under the ticker of the day, with that ticker's bars
    band = pd.read_parquet(dest / "universe" / "us_broad" / "small.parquet")
    assert band["symbol"].tolist() == ["FIRST", "DEAD", STAYS, GOES, "OLD", "PAST", "KEPT", "HALT"]
    assert band["life_start"].tolist()[0] == date(2026, 3, 1)
    assert (report.renamed, report.unmapped) == (3 * 3 + 1, 0)
    past = pd.read_parquet(dest / "bars" / "sip" / "1Day" / "symbol=PAST" / "all.parquet")
    assert set(past.index.get_level_values("symbol")) == {"PAST"}
    assert past["close"].tolist() == [30.0] * 4
    assert (dest / "bars" / "iex" / "1Min" / "symbol=OLD" / "2026-05.parquet").exists()  # filed under NEW
    assert Manifest(dest / "manifest.sqlite").coverage("sip/1Day", "PAST") == [(date(2016, 1, 4), CUTOFF)]
    # ... and its company, with the end of the ticker given up before the cutoff
    tickers = pd.read_parquet(dest / "earnings_broad" / "tickers.parquet").set_index("ticker")
    assert tickers.at["OLD", "cik"] == tickers.at["FIRST", "cik"]
    assert (tickers.at["FIRST", "valid_to"], tickers.at["OLD", "valid_to"]) == (date(2026, 4, 1), None)
    actions = pd.read_parquet(dest / "actions" / "actions.parquet")
    assert actions["symbol"].tolist() == ["OLD"]
    inherited = pd.read_parquet(dest / "universe" / "us_broad" / "inherited_actions.parquet")
    assert inherited["symbol"].tolist() == [STAYS, GOES]


def test_files_tell_nothing_of_a_comeback_a_halt_or_a_reused_ticker(market: Path) -> None:
    dest, _ = take(market)
    # BACK's minute bars exist because it is a member again since; its daily bars it had anyway
    assert not (dest / "bars" / "iex" / "1Min" / "symbol=BACK").exists()
    assert read_sessions(dest / "bars" / "sip" / "1Day" / "symbol=BACK" / "all.parquet")[-1] == "2026-06-17"
    # HALT may only be halted on the cutoff; DEAD and the given-up FIRST were over
    endings = pd.read_parquet(dest / "universe" / "us_broad" / "endings.parquet")
    assert endings["symbol"].tolist() == ["BACK", "DEAD", "FIRST"]
    tickers = pd.read_parquet(dest / "earnings" / "tickers.parquet")
    assert set(tickers["ticker"]) == {STAYS, GOES, "OLD"}  # the top 100's own store
    broad = pd.read_parquet(dest / "earnings_broad" / "tickers.parquet").set_index("ticker")
    assert broad.at["HALT", "valid_to"] is None
    assert set(broad["name"]) == set(broad["source"]) == {""}
    # no empty bars up to the ticker's next user
    assert read_sessions(dest / "bars" / "sip" / "1Day" / "symbol=DEAD" / "all.parquet") == ["2026-04-01"]
    # funds: the core, and those with SIP minutes
    held = {p.name.removeprefix("symbol=") for p in (dest / "bars" / "sip" / "1Day").iterdir()}
    assert {"SPY", "SMH"} <= held
    assert "SPUN" not in held


def test_a_second_run_removes_what_an_older_snapshot_left(market: Path) -> None:
    dest = market / "research"
    stale = [
        "reference/alpaca_assets.parquet",
        "reference/symbol_directory.meta.json",
        "bars/sip/1Day/symbol=LATE/all.parquet",
        "bars/iex/1Min/symbol=STAY/2026-07.parquet",
        "earnings/manifest.json",
    ]
    for rel in stale:
        (dest / rel).parent.mkdir(parents=True, exist_ok=True)
        (dest / rel).write_text("old", encoding="utf-8")
    old = Manifest(dest / "manifest.sqlite")
    old.record_partition(Partition("sip/1Day", "LATE", "all", "x", 1, 1))
    old.add_coverage("gone/1Day", ["LATE"], date(2026, 1, 1), CUTOFF)
    (dest / "context").mkdir()
    (dest / "context" / "weekly_digest.md").write_text("kept", encoding="utf-8")
    report = take(market)[1]
    assert report.removed == len(stale)
    assert not [rel for rel in stale if (dest / rel).exists()]
    assert not (dest / "bars" / "sip" / "1Day" / "symbol=LATE").exists()
    assert b"LATE" not in (dest / "manifest.sqlite").read_bytes()
    assert (dest / "context" / "weekly_digest.md").exists()
    assert take(market)[1].removed == 0
    # a table that is gone takes its copy along, and the bars of PAST, whose name came from it
    (market / "insiders" / "purchases.parquet").unlink()
    assert take(market)[1].removed == 2
    assert not (dest / "insiders").exists()


def test_a_later_name_without_an_earlier_one_is_dropped_and_counted(market: Path) -> None:
    (market / "insiders" / "purchases.parquet").unlink()
    dest, report = take(market)
    assert report.unmapped == 3  # LONE, in three bands
    band = pd.read_parquet(dest / "universe" / "us_broad" / "small.parquet")
    assert not {"LONE", "PAST"} & set(band["symbol"])
    assert "3 dropped" in report.line()
    # filings that name no other ticker do not help either
    pd.DataFrame(
        {"ticker": ["LONE"], "issuer_cik": ["0000000004"], "event_date": BEFORE, "knowledge_date": pd.NaT}
    ).to_parquet(market / "insiders" / "purchases.parquet")
    assert take(market)[1].unmapped == 3


def test_renames_without_bars_go_by_the_table(market: Path) -> None:
    for symbol in ("NEW", "OLD"):
        (market / "bars" / "sip" / "1Day" / f"symbol={symbol}" / "all.parquet").unlink()
    dest, _ = take(market)
    band = pd.read_parquet(dest / "universe" / "us_broad" / "small.parquet")
    assert {"OLD", "FIRST"} <= set(band["symbol"])
    assert "NEW" not in set(band["symbol"])


def test_feature_stores_hold_known_symbols_only(src: Path) -> None:
    dest = src / "research"
    folder = src / "features" / "intraday_v1-aaa"
    other = pd.read_parquet(folder / "symbols" / "AAA.parquet").assign(symbol="LATE")
    other.to_parquet(folder / "symbols" / "LATE.parquet")
    both = pd.concat([pd.read_parquet(folder / "symbols" / "AAA.parquet"), other])
    both.set_index("symbol", append=True).to_parquet(folder / "panel.parquet")
    # left by earlier snapshots and by the agent: only its store on known symbols, by the cutoff, stays
    for name, end, symbol, ours in (
        ("late_v1-bbb", "2026-06-16", "AAA", True),
        ("own-ok", "2026-06-16", "AAA", False),
        ("own-late", "2026-06-18", "AAA", False),
        ("own-other", "2026-06-16", "LATE", False),
    ):
        made = store(dest, name, end)
        (made / "symbols" / "AAA.parquet").rename(made / "symbols" / f"{symbol}.parquet")
        if ours:
            path = made / "manifest.json"
            manifest = {**json.loads(path.read_text(encoding="utf-8")), "snapshot_cutoff": "2026-06-16"}
            path.write_text(json.dumps(manifest), encoding="utf-8")
    (dest / "features" / "notes").mkdir()
    ResearchSnapshot(src, dest, CUTOFF).run()
    assert sorted(p.name for p in (dest / "features").iterdir()) == ["intraday_v1-aaa", "notes", "own-ok"]
    copy = dest / "features" / "intraday_v1-aaa"
    assert [p.stem for p in (copy / "symbols").iterdir()] == ["AAA"]
    panel = pd.read_parquet(copy / "panel.parquet")
    assert set(panel.index.get_level_values("symbol")) == {"AAA"}
    assert json.loads((copy / "manifest.json").read_text(encoding="utf-8"))["symbols"] == 1
    # a copy made before this rule holds the other symbol: it is cut again although the build is the same
    other.to_parquet(copy / "symbols" / "LATE.parquet")
    assert ResearchSnapshot(src, dest, CUTOFF).run().feature_sets == ["intraday_v1-aaa"]
    assert not (copy / "symbols" / "LATE.parquet").exists()


def test_snapshot_now_uses_the_configured_funds_and_gap(market: Path) -> None:
    system = load_system_config()
    system = system.model_copy(
        update={
            "data": system.data.model_copy(update={"root": market}),
            "agent": system.agent.model_copy(update={"research_dir": market / "research"}),
            "reserve": ReserveConfig(),
        }
    )
    # without the reserve's table it stops, before it touches the folder
    with pytest.raises(ReserveError, match="a person draws it once"):
        snapshot_now(system, date(2026, 12, 17))
    assert not (market / "research").exists()
    freeze(market, system.reserve, date(2026, 12, 22))
    assert snapshot_now(system, date(2026, 12, 17)).cutoff == CUTOFF
    dest = market / "research"
    assert (dest / "bars" / "sip" / "1Day" / "symbol=SPY").exists()
    # nor does it ever go back to a snapshot without the rule
    before = {p: p.read_bytes() for p in dest.rglob("*") if p.is_file()}
    for rel in ("universe/us_broad/mid", "universe/us_broad/small", "insiders/purchases"):
        (market / f"{rel}.parquet").unlink()
    (market / system.reserve.table).unlink()
    with pytest.raises(ReserveError, match="a person draws it once"):
        snapshot_now(system, date(2026, 12, 17))
    assert {p: p.read_bytes() for p in dest.rglob("*") if p.is_file()} == before


def test_lost_prices_leave_the_snapshot_as_it_is(market: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The manifest lists files that are gone (a restore): the copy would be emptied without an error."""
    system = load_system_config()
    system = system.model_copy(
        update={
            "data": system.data.model_copy(update={"root": market}),
            "agent": system.agent.model_copy(update={"research_dir": market / "research"}),
            "reserve": ReserveConfig(),
        }
    )
    freeze(market, system.reserve, date(2026, 12, 22))
    snapshot_now(system, date(2026, 12, 17))
    before = {p: p.read_bytes() for p in (market / "research").rglob("*") if p.is_file()}
    shutil.rmtree(market / "bars")
    monkeypatch.setattr("time.sleep", lambda _: None)
    with pytest.raises(LostFilesError, match="stays as it is"):
        snapshot_now(system, date(2026, 12, 17))
    assert {p: p.read_bytes() for p in (market / "research").rglob("*") if p.is_file()} == before


def test_event_tables_hold_nothing_after_the_cutoff(tmp_path: Path) -> None:
    """Filings, insider purchases, bands and endings are cut by every date; a later end is blanked."""
    src, dest = tmp_path / "data", tmp_path / "data" / "research"
    Manifest(src / "manifest.sqlite")
    before, after = date(2026, 6, 16), date(2026, 6, 18)
    evening = pd.Timestamp("2026-06-17 20:30", tz="America/New_York").tz_convert("UTC")  # already the 18th
    noon = pd.Timestamp("2026-06-16 16:00", tz="UTC")
    filings = pd.DataFrame(
        {
            "cik": ["1", "1", "1"],
            "accession": ["kept", "trades later", "evening"],
            "filing_date": [before, CUTOFF, CUTOFF],
            "available_at": [noon, noon, evening],
            "tradable_session": [before, after, CUTOFF],
        }
    )
    tickers = pd.DataFrame(
        {
            "ticker": ["AAA", "AAA", "BBB", "BBB", "AAA"],
            "cik": ["1", "2", "3", "4", "5"],
            "name": "",
            "valid_from": [None, before, None, before, after],
            "valid_to": [date(2026, 6, 15), after, before, None, None],
        }
    )
    band = pd.DataFrame(
        {
            "symbol": ["AAA", "BBB"],
            "decision_date": [before, before],
            "effective_date": [CUTOFF, CUTOFF],
        }
    )
    band = pd.concat([band, band.assign(symbol="CCC", effective_date=after).head(1)])
    spring = date(2026, 5, 1)
    dated = pd.DataFrame({"symbol": ["AAA"] * 2, "ex_date": [before, after]})
    tables = {
        "universe/universe.parquet": band,
        "earnings/filings.parquet": filings,
        "earnings_broad/filings.parquet": filings,
        "earnings/tickers.parquet": tickers,
        "earnings_broad/tickers.parquet": tickers,
        **{f"universe/us_broad/{b}.parquet": band for b in ("large", "mid", "small")},
        "universe/us_broad/endings.parquet": pd.DataFrame(
            {"symbol": ["AAA"] * 3, "last_session": [spring, before, after]}
        ),
        "universe/us_broad/inherited_actions.parquet": dated,
        "universe/us_broad/action_fixes.parquet": dated,
        "insiders/purchases.parquet": pd.DataFrame(
            {"event_date": [before, before, None], "knowledge_date": [noon, evening, noon]}
        ),
    }
    for rel, frame in tables.items():
        (src / rel).parent.mkdir(parents=True, exist_ok=True)
        frame.to_parquet(src / rel)
    assert ResearchSnapshot(src, dest, CUTOFF).run().tables == len(tables)
    for rel in tables:
        out = pd.read_parquet(dest / rel)
        if rel.endswith("tickers.parquet"):
            assert out["cik"].tolist() == ["1", "2", "3", "4"]
            # an end days before the cutoff stays only where the next company already has the ticker
            ends = [None if pd.isna(v) else v for v in out["valid_to"]]
            assert ends == [date(2026, 6, 15), None, None, None]
        elif rel.startswith("universe/") and "decision_date" in out:
            assert out["symbol"].tolist() == ["AAA", "BBB"]
        else:
            assert len(out) == 1, rel
    kept = pd.read_parquet(dest / "earnings" / "filings.parquet")
    assert kept["accession"].tolist() == ["kept"]
    assert kept["first_seen_at"].isna().all()
    # filings without a ticker table belong to nobody known
    (src / "earnings" / "tickers.parquet").unlink()
    ResearchSnapshot(src, dest, CUTOFF).run()
    assert not (dest / "earnings").exists()


# ---------------------------------------------------------------- the reserve
RULE = ReserveConfig(text="t", keep_open_months=2, daily_feature_sessions=5, intraday_feature_sessions=3)
MONTHS = [date(2025 + (m > 12), (m - 1) % 12 + 1, 1) for m in range(7, 19)]  # July 2025 to June 2026
DAYS = [d.date() for d in pd.bdate_range("2025-07-01", "2026-06-16")]
CLOSED = [c for c in (f"{i:010d}" for i in range(1, 99)) if is_drawn(c, RULE)]
FREE = [c for c in (f"{i:010d}" for i in range(1, 99)) if not is_drawn(c, RULE)]
# FREEM is open; the others are reserved: SHUTM never gets large, RISER does in April 2026, LEFT was large
# in October 2025 (and again in May 2026: too late), UNSEEN was never on a list, SPY is a fund
CIKS = {"FREEM": FREE[0], "SHUTM": CLOSED[0], "RISER": CLOSED[1], "LEFT": CLOSED[2], "UNSEEN": CLOSED[3]}
OPEN = {
    "SHUTM": (date.max, date.min),
    "UNSEEN": (date.max, date.min),
    "RISER": (date(2026, 4, 1), date.max),
    "LEFT": (date(2025, 10, 1), date(2025, 12, 31)),
}


def feature_store(root: Path, name: str, symbols: list[str], built_at: str, kind: str = "daily") -> Path:
    """One row a session and symbol, with a label that ends a week later."""
    ts = pd.DatetimeIndex([pd.Timestamp(f"{d} 13:30", tz="UTC") for d in DAYS], name="timestamp")
    folder = root / "features" / name
    (folder / "symbols").mkdir(parents=True)
    frames = []
    for symbol in symbols:
        columns = {"symbol": symbol, "x": 1.0, "label_1w": 0.1, "label_end_1w": ts + pd.Timedelta(days=7)}
        frames.append(pd.DataFrame(columns, index=ts))
        frames[-1].to_parquet(folder / "symbols" / f"{symbol}.parquet")
    pd.concat(frames).set_index("symbol", append=True).to_parquet(folder / "panel.parquet")
    manifest = {"end": DAYS[-1].isoformat(), "kind": kind, "data_hash": "d", "built_at": built_at}
    (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return folder


@pytest.fixture
def split(tmp_path: Path) -> Path:
    """Open and reserved companies, each with the same bars, events and feature rows on every session."""
    root = tmp_path / "data"
    m = Manifest(root / "manifest.sqlite")
    listed = ["FREEM", "SHUTM", "RISER", "LEFT"]
    for symbol in (*listed, "SPY"):
        put(root, m, "sip/1Day", "all", bars([f"{d} 05:00" for d in DAYS], symbol), symbol)
        for month in MONTHS[-4:]:
            put(root, m, "iex/1Min", f"{month:%Y-%m}", bars([f"{month} 14:30"], symbol), symbol)
        m.add_coverage("sip/1Day", [symbol], DAYS[0], DAYS[-1])
        m.add_coverage("iex/1Min", [symbol], MONTHS[-4], DAYS[-1])

    def on(rows: list[tuple[str, date]]) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "symbol": [s for s, _ in rows],
                "effective_date": [d for _, d in rows],
                "decision_date": [d for _, d in rows],
            }
        )

    risen = [("RISER", d) for d in MONTHS[9:]]
    large = on([*(("FREEM", d) for d in MONTHS[6:]), *risen, ("LEFT", MONTHS[3]), ("LEFT", MONTHS[10])])
    mid = on([(s, d) for s in listed for d in MONTHS])
    everything = [(s, d) for s in listed for d in DAYS]
    noon = pd.to_datetime([f"{d} 16:00" for _, d in everything], utc=True)
    dated = pd.DataFrame({"symbol": [s for s, _ in everything], "ex_date": [d for _, d in everything]})
    filings = pd.DataFrame(
        {
            "cik": [CIKS[s] for s, _ in everything],
            "filing_date": dated["ex_date"],
            "tradable_session": dated["ex_date"],
            "available_at": noon,
            "first_seen_at": noon,
        }
    )
    tickers = pd.DataFrame({"ticker": listed, "cik": [CIKS[s] for s in listed], "name": "", "source": ""})
    tickers = tickers.assign(valid_from=None, valid_to=None, resolved_at="")
    bought = [(s, d) for s in CIKS for d in DAYS]
    tables = {
        "universe/universe.parquet": large,
        "universe/us_broad/large.parquet": large,
        "universe/us_broad/mid.parquet": mid,
        "universe/us_broad/small.parquet": mid,
        "universe/us_broad/endings.parquet": pd.DataFrame(
            {"symbol": ["LEFT", "FREEM"], "last_session": [MONTHS[7]] * 2, "cause": "deal", "loss": 0.0}
        ),
        "universe/us_broad/inherited_actions.parquet": dated,
        "universe/us_broad/action_fixes.parquet": dated,
        "actions/actions.parquet": dated.assign(id=range(len(dated)), detail="cash_dividends"),
        **{f"{e}/tickers.parquet": tickers for e in ("earnings", "earnings_broad")},
        **{f"{e}/filings.parquet": filings for e in ("earnings", "earnings_broad")},
        "insiders/purchases.parquet": pd.DataFrame(
            {
                "ticker": [s for s, _ in bought],
                "issuer_cik": [CIKS[s] for s, _ in bought],
                "event_date": [d for _, d in bought],
                "knowledge_date": pd.to_datetime([f"{d} 16:00" for _, d in bought], utc=True),
            }
        ),
    }
    for rel, frame in tables.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        frame.to_parquet(root / rel)
    feature_store(root, "daily", listed, "2026-12-01T09:00")
    feature_store(root, "minutes", listed, "2026-12-01T09:00", "intraday")
    freeze(root, RULE, date(2026, 12, 22))
    return root


def without_reserve(root: Path, cutoff: date = CUTOFF) -> tuple[Path, SnapshotReport]:
    dest = root / "research"
    reserve = load_assignment(root, RULE)
    return dest, ResearchSnapshot(root, dest, cutoff, core=["SPY"], reserve=reserve).run()


def closed_rows(dest: Path) -> list[tuple[str, str, date]]:
    """Every dated row of a reserved company in the folder, on a day on which it is closed."""
    symbols = {cik: s for s, cik in CIKS.items()}
    found = []
    for path in sorted(dest.rglob("*.parquet")):
        table = pd.read_parquet(path).reset_index()
        name = next((c for c in ("symbol", "ticker", "cik") if c in table), "")
        days = [
            c for c in map(str, table) if c in ("timestamp", "ex_date", "last_session") or c.endswith("_date")
        ]
        for day in days:
            values = pd.to_datetime(table[day], utc=True).dt.date
            for who, when in zip(table[name], values, strict=True):
                start, end = OPEN.get(symbols.get(who, who), (date.min, date.max))
                if not start <= when <= end:
                    found.append((path.relative_to(dest).as_posix(), who, when))
    return found


def test_the_reserve_is_in_no_table(split: Path) -> None:
    ResearchSnapshot(split, split / "research", CUTOFF, core=["SPY"]).run()  # as before the reserve
    assert len({rel for rel, *_ in closed_rows(split / "research")}) >= 20  # the check sees them
    mine = feature_store(split / "research", "own", ["FREEM"], "2026-12-20T09:00+00:00")
    (split / "research" / "extracts").mkdir()
    (split / "research" / "extracts" / "x.parquet").write_text("?", encoding="utf-8")
    dest, report = without_reserve(split)
    (dest / "extracts" / "x.parquet").unlink()
    assert closed_rows(dest) == []
    # nor is a company that was never open named anywhere, in a file name or in the manifest
    assert not [p for p in dest.rglob("*") if "SHUTM" in p.as_posix()]
    assert not [p for p in dest.rglob("*") if p.is_file() and b"SHUTM" in p.read_bytes()]
    # the agent's own store was built from data that is closed now
    assert not mine.exists()
    assert report.unmanaged == 1
    # what it left out, by hand: 12 months of three reserved companies in a band, LEFT's return to large
    assert (report.reserved["mid"], report.reserved["small"], report.reserved["large"]) == (36, 36, 1)
    assert (report.reserved_symbols, report.unassigned) == (1, 0)
    risen = sum(d < date(2026, 4, 1) for d in DAYS)
    left = sum(not date(2025, 10, 1) <= d <= date(2025, 12, 31) for d in DAYS)
    assert report.reserved["actions"] == risen + left  # SHUTM isn't known at all
    assert report.reserved["purchases"] == risen + left + 2 * len(DAYS)
    assert report.reserved["sip/1Day rows"] == risen + left
    # RISER's March; LEFT was closed before minute bars begin and has none, like SHUTM
    assert report.reserved["iex/1Min files"] == 1
    assert report.skipped == 9  # four minute files of each, and SHUTM's daily one
    assert "1 tickers left out" in report.line()
    assert "1 data files in other folders" in report.line()


def test_the_open_half_and_open_months_stay_whole(split: Path) -> None:
    dest, _ = without_reserve(split)
    assert read_sessions(dest / "bars/sip/1Day/symbol=FREEM/all.parquet") == [d.isoformat() for d in DAYS]
    riser = read_sessions(dest / "bars/sip/1Day/symbol=RISER/all.parquet")
    assert (riser[0], riser[-1]) == ("2026-04-01", "2026-06-16")
    left = read_sessions(dest / "bars/sip/1Day/symbol=LEFT/all.parquet")
    assert (left[0], left[-1]) == ("2025-10-01", "2025-12-31")
    minutes = sorted(p.stem for p in (dest / "bars/iex/1Min/symbol=RISER").iterdir())
    assert minutes == ["2026-04", "2026-05", "2026-06"]
    band = pd.read_parquet(dest / "universe/us_broad/mid.parquet")
    assert band["symbol"].tolist() == ["FREEM"] * 12  # RISER's months in mid belong to neither half
    large = pd.read_parquet(dest / "universe/us_broad/large.parquet")
    assert large.groupby("symbol").size().to_dict() == {"FREEM": 6, "LEFT": 1, "RISER": 3}
    # asked for from the start, like the bars of a stock that wasn't listed yet
    assert Manifest(dest / "manifest.sqlite").coverage("sip/1Day", "RISER") == [(DAYS[0], DAYS[-1])]


def test_feature_rows_wait_for_their_windows(split: Path) -> None:
    dest, report = without_reserve(split)
    assert report.feature_sets == ["daily", "minutes"]
    # April opened on the 1st; Good Friday (the 3rd) is no session: 5 sessions later is the 9th, 3 the 7th
    for name, first in (("daily", "2026-04-09"), ("minutes", "2026-04-07")):
        panel = pd.read_parquet(dest / "features" / name / "panel.parquet")
        riser = panel.xs("RISER", level="symbol")
        assert riser.index[0].date().isoformat() == first
        file = pd.read_parquet(dest / "features" / name / "symbols" / "RISER.parquet")
        assert file.index.tolist() == riser.index.tolist()
        # a label that ends after LEFT was closed again is blank
        left = panel.xs("LEFT", level="symbol")
        assert left.index[-1].date() == date(2025, 12, 31)
        assert left.index[left["label_1w"].notna()][-1].date() == date(2025, 12, 24)
    assert without_reserve(split)[1].feature_sets == []


def test_nothing_shows_who_gets_large_later(split: Path) -> None:
    dest, _ = without_reserve(split, date(2026, 3, 17))
    assert not [p for p in dest.rglob("*") if "RISER" in p.as_posix() or "SHUTM" in p.as_posix()]
    assert not [p for p in dest.rglob("*") if p.is_file() and b"RISER" in p.read_bytes()]
    ciks = {CIKS["RISER"], CIKS["SHUTM"]}
    for rel, column in (("insiders/purchases", "issuer_cik"), ("earnings_broad/filings", "cik")):
        assert not set(pd.read_parquet(dest / f"{rel}.parquet")[column]) & ciks


def test_changes_of_the_index_name_open_companies_only(split: Path) -> None:
    rows = [
        (date(2025, 9, 30), "LEFT", "FREEM"),  # the day before it opens
        (date(2025, 10, 1), "LEFT", "SHUTM"),
        (date(2025, 12, 31), "", "LEFT"),  # its last open day
        (date(2026, 1, 2), "SHUTM", "LEFT"),  # nobody left: no row
        (date(2026, 4, 1), "RISER", "NOBODY"),  # a ticker without a half
    ]
    table = pd.DataFrame(rows, columns=["date", "added", "removed"]).assign(reason="x")
    path = split / "reference" / "sp500_changes.parquet"
    path.parent.mkdir()
    table.to_parquet(path)
    dest, report = without_reserve(split)
    out = pd.read_parquet(dest / "reference" / "sp500_changes.parquet")
    assert out[["added", "removed"]].to_numpy().tolist() == [
        ["", "FREEM"], ["LEFT", ""], ["", "LEFT"], ["RISER", ""]
    ]  # fmt: skip
    assert report.reserved["sp500_changes names"] == 5


def test_a_closed_companys_end_is_not_told(split: Path) -> None:
    """LEFT is open from October to December 2025; its ticker passed on twice, once after that."""
    spring, autumn, winter = date(2025, 8, 1), date(2025, 11, 3), date(2026, 2, 2)
    mapped = [
        ("LEFT", "1", None, spring),  # over before it opened
        ("LEFT", "2", date(2025, 8, 2), autumn),
        ("LEFT", CIKS["LEFT"], date(2025, 11, 4), winter),
        ("LEFT", "4", date(2026, 2, 3), None),
        ("FREEM", CIKS["FREEM"], spring, winter),
    ]
    table = pd.DataFrame(mapped, columns=["ticker", "cik", "valid_from", "valid_to"])
    table = table.assign(name="", source="", resolved_at="")
    table.to_parquet(split / "earnings_broad" / "tickers.parquet")
    actions = pd.read_parquet(split / "actions" / "actions.parquet")
    actions["detail"] = "spin_offs new=SHUTM rate=0.05/1"
    actions.to_parquet(split / "actions" / "actions.parquet")
    m = Manifest(split / "manifest.sqlite")
    m.add_coverage("gone/1Day", ["LEFT", "FREEM"], date(2025, 7, 1), winter)
    m.add_coverage("gone/1Day", ["LEFT"], date(2026, 3, 2), date(2026, 4, 1))
    m.record_partition(Partition("gone/1Day", "LEFT", "all", "x", 1, 1))
    dest, _ = without_reserve(split)
    out = pd.read_parquet(dest / "earnings_broad" / "tickers.parquet")
    dates = [[None if pd.isna(d) else d for d in row] for row in out[["valid_from", "valid_to"]].to_numpy()]
    assert dict(zip(out["cik"], dates, strict=True)) == {
        "2": [None, autumn], CIKS["LEFT"]: [date(2025, 11, 4), None], CIKS["FREEM"]: [spring, winter]
    }  # fmt: skip
    assert set(pd.read_parquet(dest / "actions" / "actions.parquet")["detail"]) == {"spin_offs rate=0.05/1"}
    after = Manifest(dest / "manifest.sqlite")
    assert after.coverage("gone/1Day", "LEFT") == [(date(2025, 7, 1), CUTOFF)]  # as if asked to the end
    assert after.coverage("gone/1Day", "FREEM") == [(date(2025, 7, 1), winter)]


def test_a_name_change_does_not_tell_the_other_ticker(split: Path) -> None:
    """Often only one side of a change has a row in the snapshot; the other company may be closed."""
    path = split / "actions" / "actions.parquet"
    actions = pd.read_parquet(path)
    actions["kind"] = "other"
    actions["detail"] = [f"name_changes {s} -> SHUTM" for s in actions["symbol"]]
    actions.to_parquet(path)
    folder = split / "universe" / "us_broad"
    actions.to_parquet(folder / "inherited_actions.parquet")
    dest, _ = without_reserve(split)
    for table in (dest / "actions" / "actions.parquet", dest / "universe/us_broad/inherited_actions.parquet"):
        out = pd.read_parquet(table)
        assert len(out)
        assert set(out["detail"]) == {"name_changes"}


def test_a_purchase_under_a_second_number_goes_by_its_ticker(split: Path) -> None:
    """FREE[1] is a number no table knows, in the open half."""
    opened, eve = date(2026, 4, 1), date(2026, 3, 31)
    rows = [
        ("SHUTM", opened, opened, False),  # never open
        (" shutm", opened, opened, False),
        ("RISER", eve, opened, False),  # bought the day before it opens, known the day after
        ("RISER", opened, date(2026, 4, 2), True),
        ("LEFT", date(2025, 12, 31), date(2026, 1, 2), False),  # known after it was closed again
        ("FREEM", opened, opened, True),
        ("ELSE", opened, opened, True),  # without a half: the number decides
        (None, opened, opened, True),
    ]
    pd.DataFrame(
        {
            "ticker": [r[0] for r in rows],
            "issuer_cik": FREE[1],
            "event_date": [r[1] for r in rows],
            "knowledge_date": pd.to_datetime([f"{r[2]} 16:00" for r in rows], utc=True),
            "kept": [r[3] for r in rows],
        }
    ).to_parquet(split / "insiders" / "purchases.parquet")
    dest, report = without_reserve(split)
    out = pd.read_parquet(dest / "insiders" / "purchases.parquet")
    assert (out["kept"].tolist(), report.reserved["purchases"]) == ([True] * 4, 4)


def test_the_agents_new_stores_stay(split: Path) -> None:
    dest, _ = without_reserve(split)
    since = json.loads((dest / "SNAPSHOT.json").read_text(encoding="utf-8"))["reserve"]["since"]
    mine = feature_store(dest, "own", ["FREEM"], "2099-01-01T09:00+00:00")
    without_reserve(split)
    assert mine.exists()
    assert json.loads((dest / "SNAPSHOT.json").read_text(encoding="utf-8"))["reserve"]["since"] == since


def test_a_member_without_a_half_is_closed_and_counted(split: Path) -> None:
    whole = companies(split)
    known = [g for g in whole if ("ticker", "FREEM") not in g]
    reserve = draw(known, date(2026, 12, 22), RULE)
    dest = split / "research"
    report = ResearchSnapshot(split, dest, CUTOFF, core=["SPY"], reserve=reserve).run()
    assert report.unassigned == 1
    assert "extend" in report.line()
    assert read_sessions(dest / "bars/sip/1Day/symbol=FREEM/all.parquet")[0] == "2026-01-01"
    assert pd.read_parquet(dest / "universe/us_broad/mid.parquet").empty


def test_a_later_name_keeps_its_half(market: Path) -> None:
    """OLD's company is on the lists as NEW, a name it took after the cutoff."""
    reserve = draw(companies(market), date(2026, 12, 22), ReserveConfig())
    table = reserve.table
    company = table.loc[table["value"] == "NEW", "company"].iloc[0]
    assert set(table.loc[table["company"] == company, "value"]) >= {"OLD", "NEW", "FIRST"}
    dest = market / "research"
    ResearchSnapshot(market, dest, CUTOFF, core=["SPY"], reserve=reserve).run()
    assert not [p for p in dest.rglob("*") if p.name in ("symbol=NEW", "symbol=LATE")]


def age(path: Path, days: float) -> None:
    """Make a file, or all files of a folder, that many days old."""
    when = time.time() - days * 86400
    for file in [path] if path.is_file() else [p for p in path.rglob("*") if p.is_file()]:
        os.utime(file, (when, when))


def test_stores_begun_before_the_reserve_go_without_a_manifest_too(split: Path) -> None:
    """RISER opens in April 2026; an unfinished build holds its rows from July 2025."""
    begun = feature_store(split / "research", "begun", ["RISER"], "2026-12-20T09:00+00:00")
    (begun / "manifest.json").unlink()
    loose = split / "research" / "features" / "extract.parquet"
    pd.read_parquet(begun / "panel.parquet").to_parquet(loose)
    assert closed_rows(split / "research")
    dest, report = without_reserve(split)  # new or old: the first run removes both
    assert not begun.exists()
    assert not loose.exists()
    assert (report.removed, report.unfinished) == (3, 0)
    assert closed_rows(dest) == []


def test_a_store_is_as_old_as_its_oldest_file(split: Path) -> None:
    dest, _ = without_reserve(split)
    # taken up again: a new manifest and panel over a symbol file from before the reserve
    reused = feature_store(dest, "reused", ["FREEM", "RISER"], "2099-01-01T09:00+00:00")
    age(reused / "symbols" / "RISER.parquet", 1)
    # the same without a manifest, although its other files are new
    running = feature_store(dest, "running", ["FREEM", "RISER"], "2099-01-01T09:00+00:00")
    (running / "manifest.json").unlink()
    age(running / "symbols" / "RISER.parquet", 1)
    without_reserve(split)
    assert not reused.exists()
    assert not running.exists()


def test_an_unfinished_build_stays_until_nobody_writes_to_it(split: Path) -> None:
    dest, _ = without_reserve(split)
    running = feature_store(dest, "running", ["FREEM"], "")
    (running / "manifest.json").unlink()
    (dest / "features" / "notes.txt").write_text("new", encoding="utf-8")
    (dest / "features" / "empty").mkdir()
    report = without_reserve(split)[1]
    assert (report.unfinished, report.removed) == (2, 0)
    assert "2 unfinished stores, loose files or links in features/ were left" in report.line()
    assert running.exists()
    # the next snapshot: nothing was written since the last one
    marker = dest / "SNAPSHOT.json"
    os.utime(marker, (time.time() + 60, time.time() + 60))
    report = without_reserve(split)[1]
    assert (report.unfinished, report.removed) == (0, 3)
    assert [p.name for p in sorted((dest / "features").iterdir())] == ["daily", "empty", "minutes"]


def test_a_link_among_the_stores_is_left_and_counted(split: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = feature_store(split / "research", "link", ["RISER"], "2026-12-20T09:00+00:00")
    resolve = Path.resolve  # links need special rights on Windows: pretend that the folder is one

    def linked(self: Path, strict: bool = False) -> Path:
        return resolve(split / "elsewhere") if self == target else resolve(self, strict)

    monkeypatch.setattr(Path, "resolve", linked)
    assert without_reserve(split)[1].unfinished == 1
    assert (target / "panel.parquet").exists()


def test_the_marker_tells_whether_the_reserve_is_out(split: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    dest = split / "research"
    pinned = RULE.model_copy(update={"founding_sha256": load_assignment(split, RULE).founding_sha256})
    assert reserve_left_out(dest, pinned) == (
        False, f"no complete snapshot in {dest}: SNAPSHOT.json is missing"
    )  # fmt: skip
    ResearchSnapshot(split, dest, CUTOFF, core=["SPY"]).run()
    assert "without the reserve rule" in reserve_left_out(dest, pinned)[1]
    # a first run that stops halfway doesn't count
    with monkeypatch.context() as broken:
        broken.setattr(ResearchSnapshot, "_features", lambda self, report: 1 / 0)
        with pytest.raises(ZeroDivisionError):
            without_reserve(split)
    assert not reserve_left_out(dest, pinned)[0]
    without_reserve(split)
    assert reserve_left_out(dest, pinned) == (True, "")
    assert "names no reserve" in reserve_left_out(dest, RULE)[1]
    other = RULE.model_copy(update={"founding_sha256": "0"})
    assert "another reserve" in reserve_left_out(dest, other)[1]
    undated = json.dumps({"reserve": {"founding_sha256": pinned.founding_sha256, "since": "soon"}})
    for broken_text in ("{", "[]", '{"reserve": {}}', '{"reserve": 1}', undated):
        (dest / "SNAPSHOT.json").write_text(broken_text, encoding="utf-8")
        assert reserve_left_out(dest, pinned) == (False, f"{dest / 'SNAPSHOT.json'} can't be read")
    # and the next snapshot counts as the first one again
    assert without_reserve(split)[1].cutoff == CUTOFF
    assert reserve_left_out(dest, pinned)[0]


@pytest.mark.parametrize(
    "text",
    [
        '{"end": "2026-0',
        '{"built_at": "2099-01-01"}',
        '{"end": "soon"}',
        "[]",
        '{"end": "2026-06-16", "built_at": "x"}',
    ],
)
def test_a_damaged_store_manifest_counts_as_missing(split: Path, text: str) -> None:
    dest, _ = without_reserve(split)
    own = feature_store(dest, "own", ["FREEM"], "2099-01-01T09:00+00:00")
    for store_ in (own, dest / "features" / "daily"):
        (store_ / "manifest.json").write_text(text, encoding="utf-8")
    report = without_reserve(split)[1]
    assert own.exists()
    assert report.unfinished == 1
    assert report.feature_sets == ["daily"]  # a copy is made again


def test_a_marker_without_a_real_date_starts_over(split: Path) -> None:
    dest, _ = without_reserve(split)
    own = feature_store(dest, "own", ["FREEM"], "2099-01-01T09:00+00:00")
    marker = json.loads((dest / "SNAPSHOT.json").read_text(encoding="utf-8"))
    marker["reserve"]["since"] = "soon"
    (dest / "SNAPSHOT.json").write_text(json.dumps(marker), encoding="utf-8")
    without_reserve(split)
    assert not own.exists()  # as on the first run


def test_progress_is_reported_per_file(src: Path) -> None:
    """The bars take most of the nightly 12 minutes, a changed feature set some of the rest."""
    steps: list[int] = []
    dest = src.parent / "research"
    snap = ResearchSnapshot(src, dest, CUTOFF, progress=lambda: steps.append(1))
    first = snap.run()
    files = first.copied + first.truncated
    assert files
    assert len(steps) > files  # and the feature set's files
    steps.clear()
    again = ResearchSnapshot(src, dest, CUTOFF, progress=lambda: steps.append(1)).run()
    assert len(steps) >= again.unchanged + again.truncated  # also for files that stay as they are
