"""Tests for the data-quality report: each check, the allowlist, and the outputs."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from tests.data.conftest import daily_bars, minute_bars, set_cell
from walkforward.config import QualityThresholds
from walkforward.data.bars import Timeframe
from walkforward.data.calendar import MarketCalendar
from walkforward.data.quality import AllowEntry, QualityReport, check_bars, load_allowlist

CAL = MarketCalendar()
WEEK = CAL.sessions(date(2024, 1, 2), date(2024, 1, 10))  # 7 sessions
TH = QualityThresholds()


def run(
    bars: pd.DataFrame, symbols: list[str], tf: Timeframe = Timeframe.DAY1, **kw: object
) -> QualityReport:
    sessions = kw.pop("sessions", WEEK)
    return check_bars(
        bars,
        dataset="sip/1Day",
        calendar=CAL,
        timeframe=tf,
        start=sessions[0],  # type: ignore[index]
        end=sessions[-1],  # type: ignore[index]
        expected_sessions=sessions,  # type: ignore[arg-type]
        symbols=symbols,
        action_dates=kw.pop("actions", {}),  # type: ignore[arg-type]
        thresholds=TH,
        allowlist=kw.pop("allowlist", ()),  # type: ignore[arg-type]
    )


def flat(symbol: str = "SPY", price: float = 100.0) -> pd.DataFrame:
    return daily_bars(symbol, dict.fromkeys(WEEK, price))


def checks(report: QualityReport) -> list[tuple[str, str, str, date | None]]:
    return [(i.severity, i.check, i.symbol, i.session) for i in report.issues]


def test_clean_data() -> None:
    r = run(flat(), ["SPY"])
    assert r.clean
    assert r.issues == []
    assert r.bars == 7


def test_bad_prices() -> None:
    bars = flat()
    set_cell(bars, 1, "high", 50.0)  # high below close
    set_cell(bars, 2, "close", float("nan"))
    set_cell(bars, 3, "low", 0.0)
    set_cell(bars, 4, "volume", -1.0)
    set_cell(bars, 5, "low", 200.0)  # low above close
    r = run(bars, ["SPY"])
    bad = [i.session for i in r.errors if i.check == "bad_price"]
    assert bad == WEEK[1:6]


def test_missing_sessions_leading_gap_and_no_data() -> None:
    bars = daily_bars("SPY", {d: 100.0 for d in WEEK if d not in (WEEK[0], WEEK[3])})
    r = run(bars, ["SPY", "GONE"])
    assert ("warning", "no_early_data", "SPY", None) in checks(r)
    assert ("error", "missing_session", "SPY", WEEK[3]) in checks(r)
    assert ("error", "missing_session", "GONE", None) in checks(r)
    assert not r.clean


def test_jumps_flagged_unless_corporate_action() -> None:
    closes = dict.fromkeys(WEEK, 100.0)
    closes[WEEK[3]] = 50.0  # -50% close to close, and the next day +100%
    bars = daily_bars("SPY", closes)
    r = run(bars, ["SPY"])
    jumps = sorted({i.session for i in r.errors if i.check == "jump" and i.session is not None})
    assert jumps == [WEEK[3], WEEK[4]]
    r2 = run(bars, ["SPY"], actions={"SPY": {WEEK[3], WEEK[4]}})
    assert r2.clean


def test_intraday_missing_bars_and_jumps() -> None:
    d = date(2024, 11, 29)  # half-day: 210 bars
    bars = minute_bars("SPY", d, skip=[5, 6, 7])
    set_cell(bars, 100, "close", 120.0)  # +20% bar (high raised so the bar is valid)
    set_cell(bars, 100, "high", 120.0)
    r = run(bars, ["SPY"], Timeframe.MIN1, sessions=[d])
    warn = [i for i in r.warnings if i.check == "missing_bars"]
    assert warn[0].count == 3
    assert "2024-11-29 (3)" in warn[0].detail
    assert [i.check for i in r.errors] == ["jump"]  # one flag per session/kind even if two bars move


def test_intraday_overnight_gap() -> None:
    d1, d2 = date(2024, 1, 2), date(2024, 1, 3)
    bars = pd.concat([minute_bars("SPY", d1, 100.0), minute_bars("SPY", d2, 140.0)])
    r = run(bars, ["SPY"], Timeframe.MIN1, sessions=[d1, d2])
    assert [(i.check, i.session) for i in r.errors] == [("jump", d2)]
    assert "open vs prior close" in r.errors[0].detail


def test_duplicates() -> None:
    bars = flat()
    dup = pd.concat([bars, bars.iloc[[2]]])
    r = run(dup, ["SPY"])
    assert ("error", "duplicate", "SPY", WEEK[2]) in checks(r)


def test_single_bar_and_empty_expected() -> None:
    assert run(daily_bars("SPY", {WEEK[0]: 1.0}), ["SPY"], sessions=[WEEK[0]]).clean
    r = check_bars(
        daily_bars("SPY", {WEEK[0]: 1.0}).iloc[:0],
        dataset="x",
        calendar=CAL,
        timeframe=Timeframe.DAY1,
        start=WEEK[0],
        end=WEEK[0],
        expected_sessions=[],
        symbols=["SPY"],
        action_dates={},
        thresholds=TH,
    )
    assert r.clean


def test_allowlist(tmp_path: Path) -> None:
    closes = dict.fromkeys(WEEK, 100.0)
    closes[WEEK[-1]] = 60.0
    path = tmp_path / "allow.yaml"
    path.write_text(
        "entries:\n  - {symbol: SPY, date: "
        + WEEK[-1].isoformat()
        + ", check: jump, reason: verified crash}\n"
    )
    entries = load_allowlist(path)
    assert entries == [AllowEntry("SPY", WEEK[-1], "jump", "verified crash")]
    r = run(daily_bars("SPY", closes), ["SPY"], allowlist=entries)
    assert r.clean
    assert r.allowed[0].allowed_reason == "verified crash"
    assert load_allowlist(tmp_path / "missing.yaml") == []
    (tmp_path / "empty.yaml").write_text("")
    assert load_allowlist(tmp_path / "empty.yaml") == []
    (tmp_path / "bad.yaml").write_text("entries:\n  - {symbol: SPY, date: 2024-01-02, check: jump}\n")
    with pytest.raises(ValueError, match="reason"):
        load_allowlist(tmp_path / "bad.yaml")


def test_allowlist_dataset_scope_and_wildcard(tmp_path: Path) -> None:
    sessions = [d for d in WEEK if d != WEEK[3]]
    bars = daily_bars("SPY", dict.fromkeys(sessions, 100.0))
    path = tmp_path / "allow.yaml"
    path.write_text(
        "entries:\n"
        f"  - {{symbol: '*', date: {WEEK[3]}, check: missing_session, dataset: iex/1Min, reason: vendor gap}}\n"
    )
    entries = load_allowlist(path)
    assert entries[0].dataset == "iex/1Min"
    # Report dataset is sip/1Day: an iex-scoped entry must not excuse it.
    assert not run(bars, ["SPY"], allowlist=entries).clean
    scoped = check_bars(
        bars,
        dataset="iex/1Min",
        calendar=CAL,
        timeframe=Timeframe.DAY1,
        start=WEEK[0],
        end=WEEK[-1],
        expected_sessions=WEEK,
        symbols=["SPY"],
        action_dates={},
        thresholds=TH,
        allowlist=entries,
    )
    assert scoped.clean
    assert scoped.allowed[0].allowed_reason == "vendor gap"


def test_repo_allowlist_loads() -> None:
    root = Path(__file__).resolve().parents[2]
    for entry in load_allowlist(root / "configs" / "data_quality_allowlist.yaml"):
        assert entry.reason


def test_outputs() -> None:
    closes = dict.fromkeys(WEEK, 100.0)
    closes[WEEK[3]] = 10.0
    r = run(daily_bars("SPY", closes), ["SPY", "GONE"])
    md = r.to_markdown(max_rows=1)
    assert "NOT CLEAN" in md
    # Errors: close-to-close and open-vs-prior-close on the drop and the rebound, plus GONE missing.
    assert len(r.errors) == 5
    assert "and 4 more" in md
    data = json.loads(r.to_json())
    assert data["clean"] is False
    assert data["counts"]["errors"] == len(r.errors)
    assert data["issues"][0]["session"] is None or isinstance(data["issues"][0]["session"], str)
    clean_md = run(flat(), ["SPY"]).to_markdown()
    assert "**CLEAN**" in clean_md
    assert "None." in clean_md
