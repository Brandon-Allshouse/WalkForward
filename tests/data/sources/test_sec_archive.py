"""Tests for the archived ticker files: listing, parsing, runs of one company per ticker (mocked HTTP only)."""

from __future__ import annotations

from datetime import date
from typing import Any

import httpx
import pandas as pd
import pytest

from walkforward.data.ratelimit import IntervalLimiter
from walkforward.data.sources import sec_archive
from walkforward.data.sources.base import SourceError
from walkforward.data.sources.sec import SecHttp
from walkforward.data.sources.sec_archive import TickerArchive, parse_snapshot, snapshot_runs

FILE = {
    "0": {"cik_str": 1067983, "ticker": "BRK-B", "title": "BERKSHIRE HATHAWAY INC"},
    "1": {"cik_str": 320193, "ticker": "aapl", "title": "Apple Inc."},
    "2": {"cik_str": 1, "ticker": "AAPL", "title": "second listing of the ticker"},
    "3": {"cik_str": 2, "ticker": "", "title": "no ticker"},
}


def make_archive(answer: Any) -> tuple[TickerArchive, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(200, json=answer)

    http = SecHttp("test-agent/1.0", limiter=IntervalLimiter(1000), transport=httpx.MockTransport(handler))
    return TickerArchive(http), seen


def test_stamps_lists_monthly_copies() -> None:
    archive, seen = make_archive([["timestamp"], ["20180122203859"], ["20170828201525"]])
    assert archive.stamps() == ["20170828201525", "20180122203859"]
    assert seen[0].url.host == "web.archive.org"
    assert seen[0].url.params["url"] == "www.sec.gov/files/company_tickers.json"
    assert make_archive([])[0].stamps() == []


def test_snapshot_reads_the_archived_copy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sec_archive, "MIN_ROWS", 2)
    archive, seen = make_archive(FILE)
    df = archive.snapshot("20170828201525")
    assert list(df["ticker"]) == ["BRK.B", "AAPL"]
    assert seen[0].url.host == "web.archive.org"
    assert "/web/20170828201525id_/" in str(seen[0].url)
    with pytest.raises(SourceError, match="timestamp"):
        archive.snapshot("latest")


def test_snapshot_refuses_an_error_page() -> None:
    with pytest.raises(SourceError, match="not a ticker file"):
        make_archive({"error": "x"})[0].snapshot("20170828201525")


def test_parse_snapshot_keeps_the_first_company_of_a_ticker() -> None:
    df = parse_snapshot(FILE)
    assert df.to_dict("records") == [
        {"ticker": "BRK.B", "cik": "0001067983", "name": "BERKSHIRE HATHAWAY INC"},
        {"ticker": "AAPL", "cik": "0000320193", "name": "Apple Inc."},
    ]


def test_snapshot_runs_split_when_the_company_changes() -> None:
    def frame(*rows: tuple[str, str, str]) -> pd.DataFrame:
        return pd.DataFrame(rows, columns=["ticker", "cik", "name"])

    a, b, c, d = date(2018, 1, 1), date(2018, 2, 1), date(2018, 3, 1), date(2018, 4, 1)
    runs = snapshot_runs(
        [
            (a, frame(("X", "1", "Older Inc"))),
            (b, frame(("Y", "9", "Y"))),  # X missing once: the run goes on
            (c, frame(("X", "1", "Old Inc"), ("Y", "9", "Y"))),
            (d, frame(("X", "2", "New Inc"))),
        ]
    )
    assert runs.to_dict("records") == [
        {"ticker": "X", "cik": "1", "name": "Old Inc", "first_seen": a, "last_seen": c},
        {"ticker": "X", "cik": "2", "name": "New Inc", "first_seen": d, "last_seen": d},
        {"ticker": "Y", "cik": "9", "name": "Y", "first_seen": b, "last_seen": c},
    ]
    with pytest.raises(ValueError, match="out of order"):
        snapshot_runs([(b, frame()), (a, frame())])
