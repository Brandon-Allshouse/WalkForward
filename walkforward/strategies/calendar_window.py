"""Calendar effects on one ETF (journal 2026-12-21-calendar-effects): hold it only inside dated windows.

Each window is a span of fill times: the strategy buys so that the fill lands on the first bar starting
at or after the window's entry time and sells for the first bar at or after its exit time. Between
windows it is in cash. Times are set by the market calendar (half-days included), never hard-coded:

- `turn_of_month`: from the close of session `-(days_before + 1)` to the close of session `+days_after`,
  where session -1 is the month's last session and +1 the next month's first (Lakonishok and Smidt 1988:
  `days_before` 1, `days_after` 3 hold sessions -1, +1, +2, +3).
- `pre_holiday`: the session before a market holiday (a weekday that is not a session falls between it
  and the next session), from the previous session's close to its own close (Ariel 1990).
- `fomc`: from the close of the session before a scheduled FOMC statement to `fomc_exit_minutes` before
  its release time (Lucca and Moench 2015), dates and times from a cited data file
  (`configs/calendar/fomc_statements.yaml`, from federalreserve.gov).

"Close" is the fill at the open of the bar `fill_minutes_before_close` before the session's close (the
last minute bar for 1, as `overnight`). The calendar and the FOMC schedule are published in advance, so
the windows use no market data; adjacent windows merge (no sell and rebuy at the same time).
"""

from __future__ import annotations

from bisect import bisect_right
from datetime import date, time, timedelta
from itertools import pairwise
from pathlib import Path
from typing import Literal

import pandas as pd
import yaml
from pydantic import BaseModel, ConfigDict, Field

from walkforward.data.bars import NY
from walkforward.data.calendar import MarketCalendar
from walkforward.engine.dataview import DataView
from walkforward.strategies.base import (
    Context,
    Decision,
    ParamStrategy,
    StrategyEnv,
    StrategyParams,
    bar_length,
    entry_order,
    exit_order,
    session_of,
)

Effect = Literal["turn_of_month", "pre_holiday", "fomc"]
Window = tuple[pd.Timestamp, pd.Timestamp]  # entry fill time, exit fill time (UTC)
MARGIN_DAYS = 20  # calendar days around the bars' range when building windows


class CalendarWindowParams(StrategyParams):
    effect: Effect
    symbol: str = "SPY"
    weight: float = Field(default=0.10, gt=0, le=1)
    fill_minutes_before_close: int = Field(default=1, ge=1)
    days_before: int = Field(default=1, ge=1, le=5)  # turn of month: sessions held before the month ends
    days_after: int = Field(default=3, ge=1, le=5)  # turn of month: sessions held in the new month
    fomc_file: str | None = None
    fomc_exit_minutes: int = Field(default=5, ge=1)  # exit this long before the statement's release


class FomcStatement(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    date: date
    time: str = Field(pattern=r"^\d{2}:\d{2}$")  # release time, New York
    meeting: str = ""
    url: str


class FomcFile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    statements: list[FomcStatement]


REPO_ROOT = Path(__file__).resolve().parents[2]


def resolve_data_path(path: str | Path) -> Path:
    """A data file path: absolute as given; relative to the working directory if it exists there, else to
    the repository the code runs from (the file is committed next to the code)."""
    p = Path(path)
    if p.is_absolute() or p.exists():
        return p
    return REPO_ROOT / p


def load_fomc(path: str | Path) -> list[FomcStatement]:
    with resolve_data_path(path).open(encoding="utf-8") as fh:
        return FomcFile.model_validate(yaml.safe_load(fh)).statements


def _close_fill(calendar: MarketCalendar, session: date, minutes: int) -> pd.Timestamp:
    return calendar.open_close(session)[1] - pd.Timedelta(minutes=minutes)


def turn_of_month_sessions(
    calendar: MarketCalendar, start: date, end: date, days_before: int, days_after: int
) -> list[tuple[date, date]]:
    """(entry session, exit session) per month turn whose new month starts in `[start, end]`: entry at
    the close of session `-(days_before + 1)`, exit at the close of session `+days_after`."""
    out = []
    sessions = calendar.sessions(start - timedelta(days=MARGIN_DAYS), end + timedelta(days=MARGIN_DAYS))
    for prev, first in pairwise(sessions):
        if first.month == prev.month or not (start <= first <= end):
            continue
        entry = calendar.offset_sessions(first, -(days_before + 1))
        exit_ = calendar.offset_sessions(prev, days_after)
        out.append((entry, exit_))
    return out


def pre_holiday_sessions(calendar: MarketCalendar, start: date, end: date) -> list[date]:
    """Sessions in `[start, end]` followed by a weekday market holiday before the next session."""
    out = []
    for d in calendar.sessions(start, end):
        nxt = calendar.next_session(d)
        gap = (d + timedelta(days=k) for k in range(1, (nxt - d).days))
        if any(day.weekday() < 5 for day in gap):
            out.append(d)
    return out


def windows_for(p: CalendarWindowParams, calendar: MarketCalendar, start: date, end: date) -> list[Window]:
    """The effect's windows (turn of month: new months starting in `[start, end]`; pre-holiday: holiday
    sessions in it; FOMC: statements in it), merged."""
    m = p.fill_minutes_before_close
    raw: list[Window] = []
    if p.effect == "turn_of_month":
        for entry, exit_ in turn_of_month_sessions(calendar, start, end, p.days_before, p.days_after):
            raw.append((_close_fill(calendar, entry, m), _close_fill(calendar, exit_, m)))
    elif p.effect == "pre_holiday":
        for d in pre_holiday_sessions(calendar, start, end):
            prev = calendar.previous_session(d)
            raw.append((_close_fill(calendar, prev, m), _close_fill(calendar, d, m)))
    else:
        if p.fomc_file is None:
            raise ValueError("effect fomc needs fomc_file")
        for s in load_fomc(p.fomc_file):
            if not (start <= s.date <= end):
                continue
            if not calendar.is_session(s.date):
                raise ValueError(f"FOMC statement on {s.date}, not a session")
            release = pd.Timestamp.combine(s.date, time.fromisoformat(s.time)).tz_localize(NY)
            release = release.tz_convert("UTC")
            exit_ = release - pd.Timedelta(minutes=p.fomc_exit_minutes)
            entry = _close_fill(calendar, calendar.previous_session(s.date), m)
            raw.append((entry, exit_))
    return merge_windows(raw)


def merge_windows(raw: list[Window]) -> list[Window]:
    """Sorted, with overlapping or touching windows joined (one position, no sell and rebuy)."""
    merged: list[Window] = []
    for entry, exit_ in sorted(raw):
        if merged and entry <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], exit_))
        else:
            merged.append((entry, exit_))
    return merged


class CalendarWindow(ParamStrategy[CalendarWindowParams]):
    name = "calendar_window"
    horizon = "swing"
    params_model = CalendarWindowParams

    def __init__(self, params: CalendarWindowParams, env: StrategyEnv | None = None) -> None:
        super().__init__(params, env)
        self.windows: list[Window] = []
        self._entries: list[pd.Timestamp] = []
        self.bar = pd.Timedelta(minutes=1)

    def required_symbols(self) -> list[str]:
        return [self.p.symbol]

    def prepare(self, bars: pd.DataFrame) -> None:
        """Builds the windows from the calendar only (no market data) for the bars' sessions, with a
        margin on both sides so a window's existence never depends on how far the bars reach."""
        if bars.empty:
            return
        self.bar = bar_length(bars, self.env.bar)
        if self.bar >= pd.Timedelta(days=1):
            raise ValueError("calendar_window needs intraday bars (it trades near the close)")
        sessions = session_of(bars)
        calendar = self.env.calendar or MarketCalendar()
        margin = timedelta(days=MARGIN_DAYS)
        self.windows = windows_for(self.p, calendar, min(sessions) - margin, max(sessions) + margin)
        self._entries = [w[0] for w in self.windows]

    def wants(self, fill_time: pd.Timestamp) -> bool:
        i = bisect_right(self._entries, fill_time) - 1
        return i >= 0 and fill_time < self.windows[i][1]

    def on_bar(self, ctx: Context, data: DataView) -> Decision:
        symbol = self.p.symbol
        if ctx.orders_for(symbol):
            return None
        want = self.wants(ctx.timestamp + self.bar)  # an order now fills at the next bar
        held = ctx.position(symbol)
        if want and held == 0:
            bar = data.current(symbol)
            if bar is None:  # no bar now: try again on the next one
                return None
            order = entry_order(ctx, symbol, self.p.weight, bar.close)
            return [order] if order is not None else None
        if not want and held > 0:
            order = exit_order(ctx, symbol)
            return [order] if order is not None else None
        return None
