"""Tests for the reference-list parsers (S&P 500 changes, NASDAQ Trader directory)."""

from __future__ import annotations

from datetime import date

import httpx
import pytest

from walkforward.data.sources.base import SourceError
from walkforward.data.sources.reference import (
    NASDAQ_LISTED_URL,
    OTHER_LISTED_URL,
    USER_AGENT,
    fetch_sp500_changes,
    fetch_symbol_directory,
    parse_sp500_changes,
    parse_symbol_directory,
    parse_table,
)

# Shaped like Wikipedia's "Historical components of the S&P 500" changes table.
CHANGES_HTML = """
<table class="wikitable" id="other"><tr><td>ignore</td></tr></table>
<table class="wikitable sortable" id="changes"><tbody>
<tr><th rowspan="2">Effective Date</th><th colspan="2">Added</th><th colspan="2">Removed</th>
<th rowspan="2">Reason</th><th rowspan="2">Refs</th></tr>
<tr><th>Ticker</th><th>Security</th><th>Ticker</th><th>Security</th></tr>
<tr><td>December 4, 2026</td><td>RKT</td><td><a href="/x">Rocket</a></td><td>TECH</td><td>Bio-Techne</td>
<td>Merck acquired Bio-Techne.</td><td><sup>[2]</sup></td></tr>
<tr><td rowspan="2">October 6, 2022</td><td>TWLO</td><td>Twilio</td><td>TWTR</td><td>Twitter</td>
<td>Acquired.<sup>[5]</sup></td><td></td></tr>
<tr><td></td><td></td><td>SIVB</td><td>SVB<br>Financial</td><td>Market cap.</td><td></td></tr>
<tr><td>not a date</td><td>X</td><td>X</td><td>Y</td><td>Y</td><td>junk</td><td></td></tr>
<tr><td>short row</td></tr>
</tbody></table>
"""

NASDAQ_LISTED = """Symbol|Security Name|Market Category|Test Issue|Financial Status|Round Lot Size|ETF|NextShares
AAPL|Apple Inc. - Common Stock|Q|N|N|100|N|N
QQQ|Invesco QQQ Trust, Series 1|G|N|N|100|Y|N
ZZZT|Test Issue|Q|Y|N|100|N|N
BAD|short
File Creation Time: 1215202603:01|||||||
"""

OTHER_LISTED = """ACT Symbol|Security Name|Exchange|CQS Symbol|ETF|Round Lot Size|Test Issue|NASDAQ Symbol
BRK.B|Berkshire Hathaway Inc. New Common Stock|N|BRK.B|N|40|N|BRK.B
SPY|SPDR S&P 500 ETF Trust|P|SPY|Y|100|N|SPY
File Creation Time: 1215202603:01|||||||
"""


def test_parse_table_expands_spans_and_drops_footnotes() -> None:
    rows = parse_table(CHANGES_HTML, "changes")
    assert rows[0] == ["Effective Date", "Added", "Added", "Removed", "Removed", "Reason", "Refs"]
    assert rows[1] == ["Effective Date", "Ticker", "Security", "Ticker", "Security", "Reason", "Refs"]
    assert rows[3][5] == "Acquired."
    assert rows[4][0] == "October 6, 2022"  # from rowspan
    assert rows[4][4] == "SVB Financial"
    with pytest.raises(SourceError, match="not found"):
        parse_table(CHANGES_HTML, "nope")


def test_parse_sp500_changes() -> None:
    df = parse_sp500_changes(CHANGES_HTML)
    assert df.to_dict("records") == [
        {
            "date": date(2026, 12, 4),
            "added": "RKT",
            "removed": "TECH",
            "reason": "Merck acquired Bio-Techne.",
        },
        {"date": date(2022, 10, 6), "added": "TWLO", "removed": "TWTR", "reason": "Acquired."},
        {"date": date(2022, 10, 6), "added": "", "removed": "SIVB", "reason": "Market cap."},
    ]


def test_parse_sp500_changes_without_data_rows() -> None:
    html = '<table id="changes"><tr><th>Effective Date</th></tr></table>'
    with pytest.raises(SourceError, match="no data rows"):
        parse_sp500_changes(html)


def test_parse_symbol_directory() -> None:
    df = parse_symbol_directory(NASDAQ_LISTED, symbol_column="Symbol")
    assert df["symbol"].tolist() == ["AAPL", "QQQ", "ZZZT"]
    assert df.set_index("symbol")["etf"].to_dict() == {"AAPL": False, "QQQ": True, "ZZZT": False}
    assert df.set_index("symbol").loc["ZZZT", "test_issue"]
    with pytest.raises(SourceError, match="empty"):
        parse_symbol_directory("File Creation Time: x\n", symbol_column="Symbol")
    with pytest.raises(SourceError, match="header"):
        parse_symbol_directory("A|B\n1|2\n", symbol_column="Symbol")


def test_fetch_functions_use_generic_user_agent() -> None:
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        if req.url.host == "en.wikipedia.org":
            return httpx.Response(200, json={"parse": {"text": CHANGES_HTML}})
        if str(req.url) == NASDAQ_LISTED_URL:
            return httpx.Response(200, text=NASDAQ_LISTED)
        assert str(req.url) == OTHER_LISTED_URL
        return httpx.Response(200, text=OTHER_LISTED)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    assert len(fetch_sp500_changes(client)) == 3
    directory = fetch_symbol_directory(client)
    assert set(directory["symbol"]) == {"AAPL", "QQQ", "ZZZT", "BRK.B", "SPY"}
    assert all(r.headers["User-Agent"] == USER_AGENT for r in seen)
    assert seen[0].url.params["page"] == "Historical_components_of_the_S&P_500"


def test_wikipedia_api_error() -> None:
    client = httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"error": "missing"}))
    )
    with pytest.raises(SourceError, match="Wikipedia API error"):
        fetch_sp500_changes(client)
