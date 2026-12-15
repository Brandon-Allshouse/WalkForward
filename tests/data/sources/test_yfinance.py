"""Tests for the yfinance fallback with an injected downloader."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pandas as pd
import pytest

from walkforward.data.bars import Feed, Timeframe
from walkforward.data.sources.base import SourceError
from walkforward.data.sources.yfinance import YFinanceBarSource

START = datetime(2024, 1, 2, 5, tzinfo=UTC)
END = datetime(2024, 1, 4, 5, tzinfo=UTC)


def frame(close: list[float]) -> pd.DataFrame:
    idx = pd.DatetimeIndex(["2024-01-02", "2024-01-03"][: len(close)])
    return pd.DataFrame(
        {
            "Open": close,
            "High": close,
            "Low": close,
            "Close": close,
            "Adj Close": close,
            "Volume": [10] * len(close),
        },
        index=idx,
    )


def test_multi_ticker_download() -> None:
    calls: list[dict[str, Any]] = []

    def download(**kwargs: Any) -> pd.DataFrame:
        calls.append(kwargs)
        return pd.concat({"SPY": frame([1.0, 2.0]), "QQQ": frame([3.0, 4.0])}, axis=1)

    src = YFinanceBarSource(download)
    df = src.fetch_bars(["SPY", "QQQ", "MISSING"], START, END, Timeframe.DAY1)
    assert src.feed is Feed.YFINANCE
    assert src.calls == 1
    assert calls[0]["auto_adjust"] is False
    assert calls[0]["start"] == "2024-01-02"
    assert calls[0]["end"] == "2024-01-05"
    assert df.xs("QQQ", level="symbol")["close"].tolist() == [3.0, 4.0]
    assert df.index.get_level_values("timestamp")[0] == pd.Timestamp("2024-01-02 05:00", tz="UTC")
    assert df["vwap"].isna().all()


def test_single_ticker_flat_columns_and_end_exclusive() -> None:
    src = YFinanceBarSource(lambda **kw: frame([1.0, 2.0]))
    df = src.fetch_bars(["SPY"], START, datetime(2024, 1, 3, 5, tzinfo=UTC), Timeframe.DAY1)
    assert df["close"].tolist() == [1.0]


def test_empty_results() -> None:
    assert (
        YFinanceBarSource(lambda **kw: pd.DataFrame()).fetch_bars(["SPY"], START, END, Timeframe.DAY1).empty
    )
    src = YFinanceBarSource(lambda **kw: frame([float("nan"), float("nan")]))
    assert src.fetch_bars(["SPY"], START, END, Timeframe.DAY1).empty
    assert YFinanceBarSource(lambda **kw: frame([1.0])).fetch_bars([], START, END, Timeframe.DAY1).empty


def test_intraday_rejected() -> None:
    with pytest.raises(SourceError, match="daily"):
        YFinanceBarSource(lambda **kw: frame([1.0])).fetch_bars(["SPY"], START, END, Timeframe.MIN1)
