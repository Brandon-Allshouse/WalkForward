"""Dated ticker -> CIK snapshots: SEC's `company_tickers.json` as saved by a public web archive.

SEC publishes only today's tickers, so a delisted company's ticker can't be looked up there. The Internet
Archive has saved the same file roughly monthly since 2017-08 (97 months by 2026-12), and each copy says
which CIK held a ticker then. Copies up to spring 2019 are one nearly static file that still lists many
companies delisted earlier, so a ticker's row is a candidate, not proof of who held it on that date:
`walkforward.data.cik_map` confirms every candidate against the company's own filings.

Only archived copies are read here; nothing is requested from www.sec.gov.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import date
from typing import Any

import pandas as pd

from walkforward.data.sources.base import SourceError
from walkforward.data.sources.sec import COMPANY_TICKERS_URL, SecHttp, cik10

ARCHIVE_INDEX_URL = "https://web.archive.org/cdx/search/cdx"
ARCHIVE_COPY_URL = "https://web.archive.org/web/{stamp}id_/" + COMPANY_TICKERS_URL
RUN_COLUMNS: tuple[str, ...] = ("ticker", "cik", "name", "first_seen", "last_seen")
MIN_ROWS = 1000  # a real copy has 6,000+ rows; fewer means an error page saved as JSON


def archive_ticker(ticker: str) -> str:
    """SEC's spelling (BRK-B) as ours (BRK.B)."""
    return ticker.strip().upper().replace("-", ".")


class TickerArchive:
    """Lists and reads the archived copies over `SecHttp` (same retries, its own slower limiter)."""

    def __init__(self, http: SecHttp) -> None:
        self.http = http

    def stamps(self) -> list[str]:
        """Capture times (YYYYMMDDHHMMSS), the first good copy of each month."""
        rows = self.http.get_json(
            ARCHIVE_INDEX_URL,
            {
                "url": COMPANY_TICKERS_URL.removeprefix("https://"),
                "output": "json",
                "filter": "statuscode:200",
                "collapse": "timestamp:6",
                "fl": "timestamp",
            },
        )
        return sorted(str(r[0]) for r in (rows or [])[1:])

    def snapshot(self, stamp: str) -> pd.DataFrame:
        """One copy as (ticker, cik, name)."""
        if not re.fullmatch(r"\d{14}", stamp):
            raise SourceError(f"unexpected archive timestamp {stamp!r}")
        data = self.http.get_json(ARCHIVE_COPY_URL.format(stamp=stamp))
        if not isinstance(data, dict) or len(data) < MIN_ROWS:
            raise SourceError(f"archived copy {stamp} is not a ticker file")
        return parse_snapshot(data)


def parse_snapshot(data: dict[str, Any]) -> pd.DataFrame:
    """company_tickers.json -> (ticker, cik, name), one row per ticker (the first, as SEC ranks them)."""
    rows = [
        (archive_ticker(str(r["ticker"])), cik10(r["cik_str"]), str(r.get("title") or ""))
        for r in data.values()
        if str(r.get("ticker") or "").strip()
    ]
    return pd.DataFrame(rows, columns=["ticker", "cik", "name"]).drop_duplicates("ticker")


def snapshot_runs(snapshots: Iterable[tuple[date, pd.DataFrame]]) -> pd.DataFrame:
    """Dated snapshots, oldest first -> one row per unbroken (ticker, cik) run with the dates it was seen.

    A ticker missing from some snapshots continues its run if the same CIK comes back. Snapshots are read
    one at a time, so a generator keeps only one in memory.
    """
    done: list[list[Any]] = []
    current: dict[str, list[Any]] = {}
    previous: date | None = None
    for day, frame in snapshots:
        if previous is not None and day < previous:
            raise ValueError(f"snapshots out of order: {day} after {previous}")
        previous = day
        for ticker, cik, name in zip(frame["ticker"], frame["cik"], frame["name"], strict=True):
            run = current.get(ticker)
            if run is not None and run[1] == cik:
                run[2], run[4] = name, day
                continue
            if run is not None:
                done.append(run)
            current[ticker] = [ticker, cik, name, day, day]
    out = pd.DataFrame([*done, *current.values()], columns=list(RUN_COLUMNS))
    return out.sort_values(["ticker", "first_seen"]).reset_index(drop=True)
