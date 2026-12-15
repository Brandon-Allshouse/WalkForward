"""Reference lists for building the point-in-time universe (SPEC §3.6).

- **S&P 500 changes** (Wikipedia, "Historical components of the S&P 500"): tickers
  removed from the index. Alpaca's asset list misses many delisted companies
  (e.g. TWTR, ATVI, SIVB), but their bars are still served by symbol; adding the
  removed tickers to the candidate pool cuts survivorship bias.
- **NASDAQ Trader symbol directory**: current listings with an ETF flag, used to
  keep ETFs out of the stock universe.

Both are fetched over plain HTTP with a generic User-Agent and parsed with the
standard library.
"""

from __future__ import annotations

from datetime import date, datetime
from html.parser import HTMLParser
from typing import Any

import httpx
import pandas as pd

from walkforward.data.sources.base import SourceError

USER_AGENT = "walkforward-research/0.1 (personal research tool)"
WIKI_API = "https://en.wikipedia.org/w/api.php"
SP500_HISTORY_PAGE = "Historical_components_of_the_S&P_500"
NASDAQ_LISTED_URL = "https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqlisted.txt"
OTHER_LISTED_URL = "https://www.nasdaqtrader.com/dynamic/SymDir/otherlisted.txt"


class _TableParser(HTMLParser):
    """Extract one `<table id=...>` as rows of cell text, expanding rowspan/colspan."""

    def __init__(self, table_id: str) -> None:
        super().__init__(convert_charrefs=True)
        self.table_id = table_id
        self.rows: list[list[str]] = []
        self._depth = 0  # nesting depth inside the target table
        self._row: list[tuple[str, int, int]] | None = None
        self._cell: list[str] | None = None
        self._span = (1, 1)
        self._skip = 0  # inside <sup> (footnote markers)
        self._pending: dict[int, tuple[str, int]] = {}  # column -> (text, rows still spanned)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        if tag == "table":
            if self._depth or a.get("id") == self.table_id:
                self._depth += 1
            return
        if not self._depth:
            return
        if tag == "tr" and self._depth == 1:
            self._row = []
        elif tag in ("td", "th") and self._row is not None and self._depth == 1:
            self._cell = []
            self._span = (int(a.get("rowspan") or 1), int(a.get("colspan") or 1))
        elif tag == "sup":
            self._skip += 1
        elif tag == "br" and self._cell is not None:
            self._cell.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if not self._depth:
            return
        if tag == "table":
            self._depth -= 1
        elif tag == "sup" and self._skip:
            self._skip -= 1
        elif tag in ("td", "th") and self._cell is not None and self._row is not None:
            text = " ".join("".join(self._cell).split())
            self._row.append((text, *self._span))
            self._cell = None
        elif tag == "tr" and self._row is not None and self._depth == 1:
            self.rows.append(self._expand(self._row))
            self._row = None

    def handle_data(self, data: str) -> None:
        if self._cell is not None and not self._skip:
            self._cell.append(data)

    def _expand(self, cells: list[tuple[str, int, int]]) -> list[str]:
        pending = self._pending
        out: list[str] = []
        col = 0
        queue = list(cells)
        while queue or col in pending:
            if col in pending:
                text, left = pending.pop(col)
                out.append(text)
                if left > 1:
                    pending[col] = (text, left - 1)
                col += 1
                continue
            text, rowspan, colspan = queue.pop(0)
            for _ in range(colspan):
                out.append(text)
                if rowspan > 1:
                    pending[col] = (text, rowspan - 1)
                col += 1
        return out


def parse_table(html: str, table_id: str) -> list[list[str]]:
    """All rows (header rows included) of the HTML table with the given id."""
    parser = _TableParser(table_id)
    parser.feed(html)
    if not parser.rows:
        raise SourceError(f"table id={table_id!r} not found")
    return parser.rows


def _parse_date(text: str) -> date | None:
    for fmt in ("%B %d, %Y", "%b %d, %Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text.strip(), fmt).date()
        except ValueError:
            continue
    return None


def parse_sp500_changes(html: str) -> pd.DataFrame:
    """Rows of the changes table: `date, added, removed, reason` (one ticker per side, may be empty)."""
    rows = parse_table(html, "changes")
    out: list[dict[str, Any]] = []
    for row in rows:
        if len(row) < 6:
            continue
        when = _parse_date(row[0])
        if when is None:  # header rows
            continue
        out.append(
            {"date": when, "added": row[1].strip(), "removed": row[3].strip(), "reason": row[5].strip()}
        )
    if not out:
        raise SourceError("S&P 500 changes table had no data rows; the page format may have changed")
    return pd.DataFrame(out, columns=["date", "added", "removed", "reason"])


def fetch_sp500_changes(client: httpx.Client) -> pd.DataFrame:
    """Download and parse the S&P 500 changes table from Wikipedia's API."""
    resp = client.get(
        WIKI_API,
        params={
            "action": "parse",
            "page": SP500_HISTORY_PAGE,
            "prop": "text",
            "format": "json",
            "formatversion": "2",
        },
        headers={"User-Agent": USER_AGENT},
    )
    resp.raise_for_status()
    data = resp.json()
    if "parse" not in data:
        raise SourceError(f"Wikipedia API error: {data.get('error', data)}")
    return parse_sp500_changes(data["parse"]["text"])


def parse_symbol_directory(text: str, *, symbol_column: str) -> pd.DataFrame:
    """Parse a NASDAQ Trader pipe-delimited directory into `symbol, name, etf, test_issue`."""
    lines = [ln for ln in text.splitlines() if ln.strip() and not ln.startswith("File Creation Time")]
    if not lines:
        raise SourceError("empty symbol directory")
    header = lines[0].split("|")
    try:
        i_sym, i_name = header.index(symbol_column), header.index("Security Name")
        i_etf, i_test = header.index("ETF"), header.index("Test Issue")
    except ValueError as exc:
        raise SourceError(f"unexpected symbol directory header: {header}") from exc
    rows = []
    for line in lines[1:]:
        f = line.split("|")
        if len(f) < len(header):
            continue
        rows.append(
            {
                "symbol": f[i_sym].strip(),
                "name": f[i_name].strip(),
                "etf": f[i_etf] == "Y",
                "test_issue": f[i_test] == "Y",
            }
        )
    return pd.DataFrame(rows, columns=["symbol", "name", "etf", "test_issue"])


def fetch_symbol_directory(client: httpx.Client) -> pd.DataFrame:
    """Current NASDAQ- and other-listed securities with their ETF flag."""
    frames = []
    for url, col in ((NASDAQ_LISTED_URL, "Symbol"), (OTHER_LISTED_URL, "ACT Symbol")):
        resp = client.get(url, headers={"User-Agent": USER_AGENT})
        resp.raise_for_status()
        frames.append(parse_symbol_directory(resp.text, symbol_column=col))
    return pd.concat(frames, ignore_index=True).drop_duplicates("symbol")
