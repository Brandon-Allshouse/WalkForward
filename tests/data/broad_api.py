"""A small market for the broad-universe commands: yearly and daily bars, reference tables, one directory copy."""

from __future__ import annotations

import gzip
import json
from datetime import date, datetime
from pathlib import Path
from typing import Any

import httpx
import pandas as pd

from tests.data.conftest import CAL
from tests.data.mock_api import NOW, MockApi, make_context
from walkforward.data.bars import daily_timestamp
from walkforward.data.service import DataContext

FULL = (date(2016, 1, 1), date(2016, 6, 30))
# symbol -> (price, volume, first, last)
MARKET: dict[str, tuple[float, float, date, date]] = {
    "SPY": (200.0, 1e8, *FULL),
    "AAPL": (100.0, 4e7, *FULL),
    "MSFT": (50.0, 3e7, *FULL),
    "GONE": (30.0, 2e7, date(2016, 1, 1), date(2016, 4, 15)),  # delisted, in no asset list
    "XETF": (30.0, 9e7, *FULL),
    "TWO.B": (25.0, 1e7, *FULL),
    "TINY": (5.0, 10.0, *FULL),
    "DUST": (5.0, 0.1, *FULL),
}
DIRECTORY = "Symbol|Security Name|Market Category|Test Issue|Financial Status|Round Lot Size|ETF|NextShares\n"
DIRECTORY += "GONE|Gone Inc. - Common Stock|Q|N|N|100|N|N\nXETF|X Fund|Q|N|N|100|Y|N\nTWO.B|Two Co Class B|Q|N|N|100|N|N\n"

CONFIG = """
name: tb
sweep: {end: 2016-06-01, max_letters: 4}
membership: {min_history_sessions: 25}
bands: {top: {first: 1, last: 2}, rest: {first: 3, last: 10}}
quality: {returns_end: 2016-05-31}
"""


class BroadApi(MockApi):
    """`MockApi` with `MARKET`'s bars, daily and yearly."""

    def _bars(self, req: httpx.Request) -> dict[str, list[dict[str, Any]]]:
        p = req.url.params
        start, end = (datetime.fromisoformat(p[k].replace("Z", "+00:00")) for k in ("start", "end"))
        out: dict[str, list[dict[str, Any]]] = {}
        for symbol in p["symbols"].split(","):
            if symbol not in MARKET:
                continue
            price, volume, first, last = MARKET[symbol]
            days = [d for d in CAL.sessions(first, last) if start <= daily_timestamp(d) <= end]
            if p["timeframe"] == "12Month":
                out[symbol] = [{"t": "2016-01-01T05:00:00Z", "c": price, "v": volume * len(days)}]
                continue
            row = {"o": price, "h": price, "l": price, "c": price, "v": volume, "n": 1, "vw": price}
            out[symbol] = [{"t": f"{daily_timestamp(d):%Y-%m-%dT%H:%M:%SZ}", **row} for d in days]
        return out


def reference(root: Path) -> None:
    """The three cached reference tables, as the top-100 build leaves them."""
    folder = root / "reference"
    folder.mkdir(parents=True, exist_ok=True)
    listed = [("AAPL", "Apple Inc"), ("MSFT", "Microsoft Corp"), ("TINY", "Tiny Co")]
    assets = [(s, n, "NASDAQ", "active", True) for s, n in listed] + [
        ("OLDX", "Old X", "NYSE", "inactive", False)
    ]
    tables = {
        "alpaca_assets": pd.DataFrame(assets, columns=["symbol", "name", "exchange", "status", "tradable"]),
        "symbol_directory": pd.DataFrame(
            [("AAPL", "Apple Inc. - Common Stock", False, False)],
            columns=["symbol", "name", "etf", "test_issue"],
        ),
        "sp500_changes": pd.DataFrame(
            {"date": [date(2016, 4, 18)], "added": ["NEW"], "removed": ["LOST"], "reason": ["acquired"]}
        ),
    }
    for name, table in tables.items():
        table.to_parquet(folder / f"{name}.parquet", index=False)
        (folder / f"{name}.meta.json").write_text(
            json.dumps({"fetched_at": NOW.isoformat()}), encoding="utf-8"
        )


def directories(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "nasdaqlisted-20160301000000.txt.gz").write_bytes(gzip.compress(DIRECTORY.encode()))


def broad_context(root: Path, api: MockApi, *, offline: bool = False) -> DataContext:
    return make_context(root, api, offline=offline)
