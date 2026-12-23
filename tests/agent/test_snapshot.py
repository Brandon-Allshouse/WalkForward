"""The research snapshot: nothing after the cutoff reaches data/research (SPEC §9.4)."""

from __future__ import annotations

import json
import sqlite3
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from walkforward.agent.snapshot import ResearchSnapshot, SnapshotReport, cut_features, snapshot_now
from walkforward.config import load_system_config
from walkforward.data.manifest import Manifest, Partition, file_sha256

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
                "symbol": ["DEAD", "HALT", GOES],
                "last_session": [date(2026, 4, 1), BEFORE, AFTER],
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
    assert endings["symbol"].tolist() == ["DEAD", "FIRST"]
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
        }
    )
    assert snapshot_now(system, date(2026, 12, 17)).cutoff == CUTOFF
    assert (market / "research" / "bars" / "sip" / "1Day" / "symbol=SPY").exists()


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
