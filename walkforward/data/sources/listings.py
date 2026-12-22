"""Point-in-time listing evidence for tickers that no longer exist (SPEC §3.6, broad universe).

Alpaca serves the bars of delisted tickers but not their names, so a dead ticker says nothing about
what it was. These public sources do:

- **Archived symbol directories**: the Internet Archive kept dated copies of NASDAQ Trader's
  symbol directories (`nasdaqlisted.txt`, `otherlisted.txt`, `nasdaqtraded.txt`), each with the
  security name, an ETF flag and a test-issue flag for everything listed that day.
- **Form 25 counts**: EDGAR's full-text search counts the exchanges' delisting notices (25-NSE) per
  year. They carry no tickers; they are only a yardstick for how many series should end each year.

Both are read with a generic User-Agent, spaced evenly, and parsed as plain text.
"""

from __future__ import annotations

import gzip
import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

import httpx
import pandas as pd

from walkforward.data.ratelimit import IntervalLimiter, RetryableError, with_retries
from walkforward.data.sources.base import SourceError
from walkforward.data.sources.reference import USER_AGENT, parse_symbol_directory
from walkforward.data.sources.sec import SEARCH_URL

CDX_URL = "https://web.archive.org/cdx/search/cdx"
ARCHIVE_URL = "https://web.archive.org/web"
# Directory file -> the column holding the symbol in the spelling Alpaca uses (BRK.B).
DIRECTORY_FILES: dict[str, str] = {
    "nasdaqlisted.txt": "Symbol",
    "otherlisted.txt": "ACT Symbol",
    "nasdaqtraded.txt": "Symbol",
}
DIRECTORY_HOST_PATH = "nasdaqtrader.com/dynamic/SymDir"
LISTING_COLUMNS = ("symbol", "name", "etf", "test_issue", "first_seen", "last_seen")
_COPY_NAME = re.compile(r"^(?P<stem>[a-z]+)-(?P<ts>\d{14})\.txt\.gz$")


@dataclass(frozen=True)
class ArchivedCopy:
    """One dated copy of a symbol directory in the Internet Archive."""

    file: str
    timestamp: str  # YYYYMMDDhhmmss (UTC)

    @property
    def filename(self) -> str:
        return f"{self.file.removesuffix('.txt')}-{self.timestamp}.txt.gz"

    @property
    def url(self) -> str:
        return f"{ARCHIVE_URL}/{self.timestamp}id_/http://www.{DIRECTORY_HOST_PATH}/{self.file}"


def parse_directory(text: str, column: str) -> pd.DataFrame:
    """One directory copy as `symbol, name, etf, test_issue`.

    Copies from before 2016-03 have no ETF column: `etf` is False there and the name must tell.
    """
    lines = text.splitlines()
    if lines and "Security Name" in lines[0] and "ETF" not in lines[0].split("|"):
        body = [f"{ln}|N" for ln in lines[1:] if ln.strip() and not ln.startswith("File Creation Time")]
        text = "\n".join([f"{lines[0]}|ETF", *body])
    return parse_symbol_directory(text, symbol_column=column)


class PoliteWeb:
    """GET with even spacing and retries, for public sites with no key."""

    def __init__(
        self,
        client: httpx.Client,
        per_second: float,
        *,
        retries: int = 5,
        limiter: IntervalLimiter | None = None,
    ) -> None:
        self._client = client
        self._limiter = limiter or IntervalLimiter(per_second)
        self._retries = retries
        self.calls = 0

    def get(self, url: str, params: dict[str, str] | None = None) -> httpx.Response:
        def attempt() -> httpx.Response:
            self._limiter.acquire()
            self.calls += 1
            try:
                resp = self._client.get(url, params=params, headers={"User-Agent": USER_AGENT})
            except httpx.TransportError as exc:
                raise RetryableError(f"network error: {type(exc).__name__}") from exc
            if resp.status_code == 429 or resp.status_code >= 500:
                raise RetryableError(f"HTTP {resp.status_code}")
            if resp.status_code >= 400:
                raise SourceError(f"HTTP {resp.status_code} for {url}")
            return resp

        return with_retries(attempt, retries=self._retries)


def archived_copies(web: PoliteWeb, file: str, start: date, end: date) -> list[ArchivedCopy]:
    """At most one copy a month of `file`, oldest first."""
    params = {
        "url": f"{DIRECTORY_HOST_PATH}/{file}",
        "from": f"{start:%Y%m%d}",
        "to": f"{end:%Y%m%d}",
        "filter": "statuscode:200",
        "collapse": "timestamp:6",
        "fl": "timestamp",
    }
    text = web.get(CDX_URL, params).text
    return [ArchivedCopy(file, line.strip()) for line in text.splitlines() if line.strip().isdigit()]


def download_directories(
    web: PoliteWeb,
    folder: Path,
    start: date,
    end: date,
    *,
    progress: Callable[[str], None] = lambda _msg: None,
) -> int:
    """Save every archived directory copy not on disk yet. Returns how many were downloaded.

    A copy that isn't a directory (an error page the archive stored) is saved empty, so a re-run
    doesn't ask for it again.
    """
    folder.mkdir(parents=True, exist_ok=True)
    new = 0
    for file, column in DIRECTORY_FILES.items():
        for copy in archived_copies(web, file, start, end):
            path = folder / copy.filename
            if path.exists():
                continue
            text = web.get(copy.url).text
            try:
                parse_directory(text, column)
            except SourceError:
                progress(f"{copy.filename}: not a symbol directory, ignored")
                text = ""
            tmp = path.with_suffix(".tmp")
            tmp.write_bytes(gzip.compress(text.encode("utf-8"), mtime=0))
            tmp.replace(path)
            new += 1
            progress(f"{copy.filename}: saved")
    return new


def read_directories(folder: Path) -> list[tuple[date, pd.DataFrame]]:
    """Every saved copy as `(day, symbol/name/etf/test_issue)`, oldest first; empty copies skipped."""
    out: list[tuple[date, pd.DataFrame]] = []
    for path in sorted(folder.glob("*.txt.gz")):
        m = _COPY_NAME.match(path.name)
        if m is None:
            continue
        text = gzip.decompress(path.read_bytes()).decode("utf-8")
        if not text.strip():
            continue
        day = datetime.strptime(m["ts"][:8], "%Y%m%d").date()
        out.append((day, parse_directory(text, DIRECTORY_FILES[f"{m['stem']}.txt"])))
    return sorted(out, key=lambda item: item[0])


def listing_spells(copies: Iterable[tuple[date, pd.DataFrame]]) -> pd.DataFrame:
    """Dated listings: one row per run of copies in which a symbol kept the same name and flags."""
    spells: list[list[object]] = []
    current: dict[str, int] = {}
    for day, table in copies:
        for symbol, name, etf, test in zip(
            table["symbol"], table["name"], table["etf"], table["test_issue"], strict=True
        ):
            i = current.get(symbol)
            if i is not None and spells[i][1:4] == [name, bool(etf), bool(test)]:
                spells[i][5] = day
                continue
            current[symbol] = len(spells)
            spells.append([symbol, name, bool(etf), bool(test), day, day])
    return pd.DataFrame(spells, columns=list(LISTING_COLUMNS))


def form25_counts(web: PoliteWeb, years: Sequence[int], query: str = "") -> dict[int, int]:
    """Exchange delisting notices (Form 25-NSE) filed per year; `query` narrows by the notice's text."""
    out: dict[int, int] = {}
    for year in years:
        params = {
            "forms": "25-NSE",
            "dateRange": "custom",
            "startdt": f"{year}-01-01",
            "enddt": f"{year}-12-31",
        }
        if query:
            params["q"] = query
        out[year] = int(web.get(SEARCH_URL, params).json()["hits"]["total"]["value"])
    return out
