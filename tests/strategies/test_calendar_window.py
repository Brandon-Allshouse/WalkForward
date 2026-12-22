"""Calendar windows: turn of month, pre-holiday, pre-FOMC; dates by hand from the NYSE calendar."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from tests.engine.conftest import CAL, daily, minutes, sessions
from walkforward.config import PortfolioConfig
from walkforward.engine.backtest import Backtest
from walkforward.strategies.base import StrategyEnv
from walkforward.strategies.calendar_window import (
    REPO_ROOT,
    CalendarWindow,
    CalendarWindowParams,
    load_fomc,
    merge_windows,
    pre_holiday_sessions,
    resolve_data_path,
    turn_of_month_sessions,
    windows_for,
)

NY = "America/New_York"
FOMC_FILE = "configs/calendar/fomc_statements.yaml"


def ny(t: pd.Timestamp) -> str:
    return t.tz_convert(NY).strftime("%Y-%m-%d %H:%M")


def utc(text: str) -> pd.Timestamp:
    return pd.Timestamp(text, tz=NY).tz_convert("UTC")


def test_turn_of_month_by_hand() -> None:
    # Jan 2024 ends Wed 31st: session -2 is Tue 30th; Feb 1 (Thu), 2 (Fri), 5 (Mon) are +1..+3.
    # Dec 2023 ends Fri 29th: session -2 is Thu 28th; Jan 1 is a holiday, so +1..+3 are Jan 2, 3, 4.
    out = turn_of_month_sessions(CAL, date(2024, 1, 1), date(2024, 2, 29), 1, 3)
    assert out == [(date(2023, 12, 28), date(2024, 1, 4)), (date(2024, 1, 30), date(2024, 2, 5))]
    # two sessions before, one after
    assert turn_of_month_sessions(CAL, date(2024, 2, 1), date(2024, 2, 1), 2, 1) == [
        (date(2024, 1, 29), date(2024, 2, 1))
    ]


def test_pre_holidays_2024_by_hand() -> None:
    got = pre_holiday_sessions(CAL, date(2024, 1, 1), date(2024, 12, 31))
    assert got == [
        date(2024, 1, 12),  # Fri before Martin Luther King Jr. Day (Mon 15th)
        date(2024, 2, 16),  # Presidents' Day, Mon 19th
        date(2024, 3, 28),  # Good Friday, 29th
        date(2024, 5, 24),  # Memorial Day, Mon 27th
        date(2024, 6, 18),  # Juneteenth, Wed 19th
        date(2024, 7, 3),  # Independence Day, Thu 4th (a half-day)
        date(2024, 8, 30),  # Labor Day, Mon Sep 2nd
        date(2024, 11, 27),  # Thanksgiving, Thu 28th
        date(2024, 12, 24),  # Christmas, Wed 25th (a half-day)
        date(2024, 12, 31),  # New Year's Day 2025
    ]
    # an unscheduled closure is a holiday too (national day of mourning, Thu 2025-01-09)
    assert date(2025, 1, 8) in pre_holiday_sessions(CAL, date(2025, 1, 1), date(2025, 1, 31))


def test_windows_use_the_calendar_close() -> None:
    tom = windows_for(CalendarWindowParams(effect="turn_of_month"), CAL, date(2024, 2, 1), date(2024, 2, 1))
    assert [(ny(a), ny(b)) for a, b in tom] == [("2024-01-30 15:59", "2024-02-05 15:59")]
    pre = windows_for(CalendarWindowParams(effect="pre_holiday"), CAL, date(2024, 7, 1), date(2024, 7, 31))
    # the pre-holiday session closes at 13:00: the exit fills on its 12:59 bar
    assert [(ny(a), ny(b)) for a, b in pre] == [("2024-07-02 15:59", "2024-07-03 12:59")]
    two = CalendarWindowParams(effect="pre_holiday", fill_minutes_before_close=2)
    assert ny(windows_for(two, CAL, date(2024, 7, 1), date(2024, 7, 31))[0][0]) == "2024-07-02 15:58"


def test_fomc_windows(tmp_path: Path) -> None:
    f = tmp_path / "fomc.yaml"
    f.write_text(
        "statements:\n"
        '  - {date: 2024-01-31, time: "14:00", url: "https://example.invalid/a"}\n'
        '  - {date: 2024-03-20, time: "14:00", url: "https://example.invalid/b"}\n',
        encoding="utf-8",
    )
    p = CalendarWindowParams(effect="fomc", fomc_file=str(f))
    w = windows_for(p, CAL, date(2024, 1, 1), date(2024, 2, 28))
    assert [(ny(a), ny(b)) for a, b in w] == [("2024-01-30 15:59", "2024-01-31 13:55")]
    with pytest.raises(ValueError, match="fomc_file"):
        windows_for(CalendarWindowParams(effect="fomc"), CAL, date(2024, 1, 1), date(2024, 2, 28))
    f.write_text('statements:\n  - {date: 2024-01-28, time: "14:00", url: "u"}\n', encoding="utf-8")
    with pytest.raises(ValueError, match="not a session"):
        windows_for(p, CAL, date(2024, 1, 1), date(2024, 2, 28))


def test_the_fomc_data_file() -> None:
    """The committed file from federalreserve.gov: 8 scheduled statements a year (7 in 2020: the March
    17-18 meeting was cancelled), all on sessions, released at 14:00 ET, each with its source URL."""
    rows = load_fomc(FOMC_FILE)
    years = pd.Series([r.date.year for r in rows]).value_counts().sort_index()
    assert years.to_dict() == {y: (7 if y == 2020 else 8) for y in range(2016, 2027)}
    assert all(CAL.is_session(r.date) and r.time == "14:00" for r in rows)
    assert all(
        r.url.startswith("https://www.federalreserve.gov/newsevents/pressreleases/monetary") for r in rows
    )
    assert all(r.url.endswith(r.date.strftime("%Y%m%d") + "a.htm") for r in rows)
    assert rows[0].date == date(2016, 1, 27)
    assert date(2020, 3, 18) not in {r.date for r in rows}


def test_resolve_data_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert resolve_data_path(tmp_path / "x.yaml") == tmp_path / "x.yaml"  # absolute
    monkeypatch.chdir(tmp_path)
    assert resolve_data_path(FOMC_FILE) == REPO_ROOT / FOMC_FILE  # not in the working directory
    (tmp_path / "here.yaml").write_text("x", encoding="utf-8")
    assert resolve_data_path("here.yaml") == Path("here.yaml")


def test_merge_windows() -> None:
    a, b, c, d = (utc(f"2024-01-0{i} 15:59") for i in (2, 3, 4, 5))
    assert merge_windows([(c, d), (a, b)]) == [(a, b), (c, d)]
    assert merge_windows([(a, c), (b, d)]) == [(a, d)]  # overlapping
    assert merge_windows([(a, b), (b, c)]) == [(a, c)]  # touching: no sell and rebuy


def turn_bars() -> pd.DataFrame:
    days = CAL.sessions(date(2024, 1, 26), date(2024, 2, 7))
    return pd.concat([minutes("SPY", d, 100.0 + k) for k, d in enumerate(days)])


def test_backtest_fills_at_the_window_edges() -> None:
    s = CalendarWindow(CalendarWindowParams(effect="turn_of_month", weight=0.10), StrategyEnv(calendar=CAL))
    r = Backtest(s, turn_bars(), portfolio=PortfolioConfig()).run()
    fills = r.portfolio.fills
    assert [(ny(f.timestamp), f.side.value) for f in fills] == [
        ("2024-01-30 15:59", "buy"),  # decided on the 15:58 bar of session -2
        ("2024-02-05 15:59", "sell"),  # session +3
    ]
    assert fills[0].quantity == 98  # floor(10% of $100k / $102): Jan 30 is the bars' 3rd session
    assert r.forced_exits.empty


def test_starting_inside_a_window_buys_at_once() -> None:
    days = CAL.sessions(date(2024, 2, 1), date(2024, 2, 6))
    bars = pd.concat([minutes("SPY", d, 100.0) for d in days])
    s = CalendarWindow(CalendarWindowParams(effect="turn_of_month"), StrategyEnv(calendar=CAL))
    fills = Backtest(s, bars).run().portfolio.fills
    assert [ny(f.timestamp) for f in fills] == ["2024-02-01 09:31", "2024-02-05 15:59"]


def test_truncation_never_changes_earlier_decisions() -> None:
    """Lookahead check: cutting the bars at any session leaves every earlier fill unchanged."""
    full = turn_bars()
    params = CalendarWindowParams(effect="turn_of_month", weight=0.10)
    ref = [
        (f.timestamp, f.side, f.quantity)
        for f in Backtest(CalendarWindow(params), full).run().portfolio.fills
    ]
    for cut in CAL.sessions(date(2024, 1, 29), date(2024, 2, 6)):
        ts = pd.DatetimeIndex(full.index.get_level_values("timestamp")).tz_convert(NY).date
        bars = full[ts <= cut]
        got = [
            (f.timestamp, f.side, f.quantity)
            for f in Backtest(CalendarWindow(params), bars).run().portfolio.fills
        ]
        end = CAL.open_close(cut)[1]
        assert got == [x for x in ref if x[0] < end]


def test_no_bar_no_order_and_daily_bars_rejected() -> None:
    s = CalendarWindow(CalendarWindowParams(effect="pre_holiday"))
    with pytest.raises(ValueError, match="intraday"):
        s.prepare(daily("SPY", sessions(date(2024, 1, 2), 3), [1.0, 1.0, 1.0]))
    assert s.required_symbols() == ["SPY"]
    empty = turn_bars().iloc[:0]
    s.prepare(empty)
    assert s.windows == []
    other = pd.concat([minutes("QQQ", d, 100.0) for d in CAL.sessions(date(2024, 1, 29), date(2024, 1, 31))])
    spy = minutes("SPY", date(2024, 1, 29), 100.0)
    tom = CalendarWindow(CalendarWindowParams(effect="turn_of_month"), StrategyEnv(calendar=CAL))
    r = Backtest(tom, pd.concat([spy, other]).sort_index()).run()  # SPY has no bars from the 30th
    assert r.portfolio.fills == []
