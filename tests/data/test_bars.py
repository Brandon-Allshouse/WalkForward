"""Tests for the bar schema helpers."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from walkforward.data.bars import (
    BAR_COLUMNS,
    Timeframe,
    bars_for,
    daily_timestamp,
    empty_bars,
    normalize_bars,
    session_dates,
)


def test_empty_bars_schema() -> None:
    df = empty_bars()
    assert list(df.columns) == list(BAR_COLUMNS)
    assert list(df.index.names) == ["timestamp", "symbol"]
    assert df.empty


def test_timeframe_properties() -> None:
    assert Timeframe.MIN1.is_intraday
    assert not Timeframe.DAY1.is_intraday
    assert Timeframe.MIN5.minutes == 5
    assert Timeframe.HOUR1.minutes == 60
    assert Timeframe.DAY1.minutes == 390


def test_normalize_fills_missing_columns_sorts_dedupes_and_converts_tz() -> None:
    idx = pd.MultiIndex.from_arrays(
        [
            pd.DatetimeIndex(["2024-01-02 14:31", "2024-01-02 14:30", "2024-01-02 14:30"]),  # naive: UTC
            ["SPY", "SPY", "SPY"],
        ],
        names=["timestamp", "symbol"],
    )
    df = pd.DataFrame(
        {"open": [2, 1, 9], "high": [2, 1, 9], "low": [2, 1, 9], "close": [2, 1, 9], "volume": [5, 6, 7]},
        index=idx,
    )
    out = normalize_bars(df)
    assert list(out.columns) == list(BAR_COLUMNS)
    assert len(out) == 2  # duplicate removed, last kept
    assert out["close"].tolist() == [9.0, 2.0]  # sorted by time
    assert np.isnan(out["vwap"]).all()
    ts = pd.DatetimeIndex(out.index.get_level_values("timestamp"))
    assert str(ts.tz) == "UTC"
    assert out.dtypes.eq("float64").all()


def test_normalize_converts_aware_timestamps_and_handles_empty() -> None:
    idx = pd.MultiIndex.from_arrays(
        [pd.DatetimeIndex(["2024-01-02 09:30"]).tz_localize("America/New_York"), ["QQQ"]],
        names=["timestamp", "symbol"],
    )
    out = normalize_bars(pd.DataFrame({c: [1.0] for c in BAR_COLUMNS}, index=idx))
    assert out.index.get_level_values("timestamp")[0] == pd.Timestamp("2024-01-02 14:30", tz="UTC")
    assert normalize_bars(pd.DataFrame()).empty


def test_normalize_rejects_wrong_index() -> None:
    with pytest.raises(ValueError, match="index"):
        normalize_bars(pd.DataFrame({"close": [1.0]}))


def test_session_dates_use_new_york_date() -> None:
    ts = pd.DatetimeIndex(["2024-01-03 03:00", "2024-01-02 20:59"], tz="UTC")  # 22:00 and 15:59 ET on Jan 2
    assert list(session_dates(ts)) == [date(2024, 1, 2), date(2024, 1, 2)]
    repeated = pd.DatetimeIndex([ts[1], pd.NaT, ts[0], ts[1]])
    assert list(session_dates(repeated)) == [date(2024, 1, 2), pd.NaT, date(2024, 1, 2), date(2024, 1, 2)]
    assert len(session_dates(ts[:0])) == 0


def test_daily_timestamp_is_midnight_new_york() -> None:
    assert daily_timestamp(date(2024, 1, 2)) == pd.Timestamp("2024-01-02 05:00", tz="UTC")  # EST
    assert daily_timestamp(date(2024, 7, 1)) == pd.Timestamp("2024-07-01 04:00", tz="UTC")  # EDT


def test_bars_for_filters_symbols() -> None:
    idx = pd.MultiIndex.from_arrays(
        [pd.DatetimeIndex(["2024-01-02", "2024-01-02"], tz="UTC"), ["A", "B"]], names=["timestamp", "symbol"]
    )
    df = normalize_bars(pd.DataFrame({c: [1.0, 2.0] for c in BAR_COLUMNS}, index=idx))
    assert bars_for(df, ["B"])["close"].tolist() == [2.0]


def test_timeframe_length() -> None:
    assert Timeframe.MIN1.length == pd.Timedelta(minutes=1)
    assert Timeframe.HOUR1.length == pd.Timedelta(hours=1)
    assert Timeframe.DAY1.length == pd.Timedelta(days=1)
