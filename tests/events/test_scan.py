"""The opening scan over a fake cache: membership, flags, manifest, skips, the research-period end."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from tests.events.conftest import DAYS
from tests.events.test_opening import CAL, at
from walkforward.config import config_hash
from walkforward.data.bars import Feed, Timeframe
from walkforward.data.corporate_actions import CacheMissError
from walkforward.events.relative import RelativeGapConfig
from walkforward.events.scan import SCAN_VERSION, OpeningScan, ScanReport
from walkforward.events.store import events_path, load_events, load_manifest


def test_scan_symbol(scan_env) -> None:  # type: ignore[no-untyped-def]
    system, ctx, cache = scan_env
    scan = OpeningScan(ctx, system, end=DAYS[-1], minutes=3)
    assert scan.symbols() == ["A", "B", "C", "SPYX"]
    rows = scan.scan_symbol("A")
    assert len(rows) == len(DAYS)
    assert rows["member"].tolist() == [d < date(2027, 1, 11) for d in DAYS]  # point-in-time membership
    assert at(rows, date(2027, 1, 12), "flagged")
    assert at(rows, date(2027, 1, 14), "flagged")  # the split the prices don't show (gap_open +100%)
    assert at(rows, date(2027, 1, 14), "gap_open") == pytest.approx(0.0)  # recomputed without the bogus split
    assert at(rows, date(2027, 1, 15), "rvol") == pytest.approx(1.0)  # and it doesn't rescale the volume base
    assert rows["flagged"].sum() == 2
    assert rows["gap_k"].iloc[1] == pytest.approx(0.04)  # 10.4 against yesterday's 10.0
    assert rows["rvol"].iloc[2] == pytest.approx(1.0)
    # 2 earlier sessions needed (lookback): the daily history starts the session before the scan
    assert rows["market_scale"].isna().tolist()[:2] == [True, False]
    assert rows["market_scale"].iloc[1:].tolist() == pytest.approx([40.0] * (len(DAYS) - 1))
    assert scan.scan_symbol("B").empty
    minute_call = next(c for c in cache.calls if c[0] == "A" and c[3] is Timeframe.MIN1)
    assert minute_call[1:] == (DAYS[0], DAYS[-1], Timeframe.MIN1, Feed.IEX)
    daily_call = next(c for c in cache.calls if c[0] == "A" and c[3] is Timeframe.DAY1)
    assert daily_call[1] == CAL.previous_session(DAYS[0])  # the first session's previous close
    assert daily_call[4] is Feed.SIP  # official closes


def test_run_writes_table_and_manifest(scan_env) -> None:  # type: ignore[no-untyped-def]
    system, ctx, _ = scan_env
    logged: list[str] = []
    report = OpeningScan(ctx, system, end=DAYS[-1], minutes=3, log=logged.append).run()
    assert report.path == events_path(system.events.store_dir, 3)
    assert report.symbols == 2  # A and SPYX (B has no bars, C isn't cached)
    assert report.skipped == ["C (CacheMissError)"]
    assert "skipped 1: C (CacheMissError)" in report.line()
    assert any(line.startswith("[1/4] A:") for line in logged)
    table = load_events(system.events.store_dir, 3)
    assert table.index.names == ["symbol", "session"]
    assert len(table) == 2 * len(DAYS)
    manifest = load_manifest(system.events.store_dir, 3)
    assert (manifest["minutes"], manifest["lookback"], manifest["feed"], manifest["end"]) == (
        3,
        2,
        "iex",
        DAYS[-1].isoformat(),
    )
    assert manifest["rows"] == len(table)
    assert json.loads((system.events.store_dir / "opening_3m.json").read_text(encoding="utf-8"))[
        "skipped"
    ] == ["C (CacheMissError)"]


def test_missing_table_and_nothing_cached(scan_env, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    system, ctx, cache = scan_env
    with pytest.raises(FileNotFoundError, match="wf events scan --minutes 5"):
        load_events(tmp_path / "none", 5)
    assert load_manifest(tmp_path / "none", 5) == {}
    cache.get_bars = lambda *a, **k: (_ for _ in ()).throw(CacheMissError("nothing"))
    with pytest.raises(ValueError, match="no rows"):
        OpeningScan(ctx, system, end=DAYS[-1]).run()


def test_no_universe_yet(scan_env, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    system, ctx, _ = scan_env
    (tmp_path / "universe" / "universe.parquet").unlink()
    assert OpeningScan(ctx, system, end=DAYS[-1]).symbols() == ["SPYX"]


def test_report_line() -> None:
    assert (
        ScanReport(Path("x.parquet"), 1200, 3, [], 4.0).line()
        == "opening scan: 1,200 rows, 3 symbols -> x.parquet (4 s)"
    )


def test_run_with_relative_gaps(scan_env) -> None:  # type: ignore[no-untyped-def]
    """The relative gaps come from the reference ETF's own rows; the manifest records version and settings."""
    system, ctx, _ = scan_env
    plain = OpeningScan(ctx, system, end=DAYS[-1], minutes=3)
    plain.run()
    assert load_manifest(system.events.store_dir, 3)["version"] == 1  # no relative gaps: the old format
    assert "resid_sec" not in load_events(system.events.store_dir, 3).columns
    rel = RelativeGapConfig(market="SPYX", beta_lookback=2, sectors={})
    OpeningScan(ctx, system, end=DAYS[-1], minutes=3, relative=rel).run()
    table = load_events(system.events.store_dir, 3)
    a = table.xs("A", level="symbol")
    assert (a["sector"] == "SPYX").all()
    assert a["resid_mkt"].iloc[1:].tolist() == pytest.approx([0.0] * (len(DAYS) - 1))  # same gap as SPYX
    manifest = load_manifest(system.events.store_dir, 3)
    assert manifest["version"] == SCAN_VERSION == 2
    assert manifest["relative"] == {"market": "SPYX", "beta_lookback": 2, "hash": config_hash(rel)}
