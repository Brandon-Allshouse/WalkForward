"""Shared fixtures for data tests: a calendar, hand-built bars, a fake bar source."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest

from walkforward.data.added_actions import ADDED_ACTIONS, CORRECTIONS
from walkforward.data.bars import Feed, Timeframe, daily_timestamp, empty_bars, normalize_bars
from walkforward.data.calendar import MarketCalendar
from walkforward.data.close_fixes import CLOSE_FIXES, FIX_COLUMNS
from walkforward.data.corporate_actions import ActionStore
from walkforward.data.manifest import Manifest

CAL = MarketCalendar()


@pytest.fixture(scope="session")
def calendar() -> MarketCalendar:
    return CAL


@pytest.fixture
def manifest(tmp_path: Path) -> Manifest:
    return Manifest(tmp_path / "manifest.sqlite")


def store_actions(store: ActionStore, rows: pd.DataFrame) -> None:
    """Put vendor rows into the store without a source; those already there stay."""
    store._store(rows, ([], date.min, date.min))


def daily_bars(symbol: str, closes: dict[date, float], volume: float = 1_000_000.0) -> pd.DataFrame:
    """Hand-built raw daily bars: open = close, high/low +-1%."""
    rows = []
    for d, c in closes.items():
        rows.append(
            {
                "timestamp": daily_timestamp(d),
                "symbol": symbol,
                "open": c,
                "high": c * 1.01,
                "low": c * 0.99,
                "close": c,
                "volume": volume,
                "vwap": c,
                "trade_count": 100.0,
            }
        )
    return normalize_bars(pd.DataFrame(rows).set_index(["timestamp", "symbol"]))


def minute_bars(symbol: str, session: date, price: float = 100.0, skip: Sequence[int] = ()) -> pd.DataFrame:
    """Regular-hours 1-minute bars for one session (flat price), optionally skipping bar positions."""
    starts = CAL.bar_starts(session, Timeframe.MIN1)
    rows = [
        {
            "timestamp": ts,
            "symbol": symbol,
            "open": price,
            "high": price + 0.05,
            "low": price - 0.05,
            "close": price,
            "volume": 1000.0,
            "vwap": price,
            "trade_count": 10.0,
        }
        for i, ts in enumerate(starts)
        if i not in set(skip)
    ]
    return normalize_bars(pd.DataFrame(rows).set_index(["timestamp", "symbol"]))


class FakeBarSource:
    """In-memory source: serves slices of a prepared frame and records each request."""

    name = "fake"

    def __init__(self, data: pd.DataFrame | dict[Timeframe, pd.DataFrame], feed: Feed = Feed.SIP) -> None:
        """`data`: one frame served for every timeframe, or a frame per timeframe."""
        self.data = data
        self.feed = feed
        self.calls = 0
        self.requests: list[tuple[tuple[str, ...], datetime, datetime, Timeframe]] = []

    def fetch_bars(
        self, symbols: Sequence[str], start: datetime, end: datetime, timeframe: Timeframe
    ) -> pd.DataFrame:
        self.calls += 1
        self.requests.append((tuple(symbols), start, end, timeframe))
        data = self.data.get(timeframe, empty_bars()) if isinstance(self.data, dict) else self.data
        if data.empty:
            return empty_bars()
        ts = data.index.get_level_values("timestamp")
        sym = data.index.get_level_values("symbol")
        mask = sym.isin(list(symbols)) & (ts >= pd.Timestamp(start)) & (ts < pd.Timestamp(end))
        return data[mask]


def set_cell(df: pd.DataFrame, row: int, column: str, value: float) -> None:
    """Overwrite one cell by position (for corrupting fixtures)."""
    df.loc[df.index[row], column] = value


def fixed_now(d: date, hour_utc: int = 23) -> datetime:
    """A 'now' late on `d` (UTC), after that day's close."""
    return datetime(d.year, d.month, d.day, hour_utc, tzinfo=UTC)


ONE_MINUTE = timedelta(minutes=1)


def empty_close_fixes(folder: Path) -> None:
    """A run from another working directory still needs the tables of wrong vendor closes and added actions."""
    path = folder / CLOSE_FIXES
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(",".join(FIX_COLUMNS) + "\n", encoding="utf-8")
    (folder / ADDED_ACTIONS).write_text("actions: []\n", encoding="utf-8")
    (folder / CORRECTIONS).write_text("corrections: []\n", encoding="utf-8")
