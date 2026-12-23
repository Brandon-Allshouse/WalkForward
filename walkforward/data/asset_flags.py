"""A dated daily copy of Alpaca's asset flags: `data/reference/assets_daily/YYYY-MM-DD.parquet`.

Alpaca only tells which stocks are tradable, fractionable, shortable or easy to borrow *today*. A copy a day,
from now on, makes that history point-in-time. A file is written once and never changed: `fetched_at` says
when its flags were known (in the evening of its date, New York). A flag the API doesn't send stays empty.
The monthly listing `reference/alpaca_assets` (`service.reference_data`) is separate.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path

import pandas as pd

from walkforward.data.sources.alpaca import PAPER_TRADING_URL, AlpacaHttp
from walkforward.data.sources.base import SourceError

FOLDER = Path("reference") / "assets_daily"  # in the data folder
STATUSES = ("active", "inactive")
TEXT = ("symbol", "exchange", "status")
FLAGS = ("tradable", "fractionable", "shortable", "easy_to_borrow")


def fetch_asset_flags(http: AlpacaHttp, now: Callable[[], datetime]) -> pd.DataFrame:
    """Every US equity on Alpaca's list, one request per status."""
    assets = []
    for status in STATUSES:
        got = http.get(f"{PAPER_TRADING_URL}/v2/assets", {"status": status, "asset_class": "us_equity"})
        if not got:  # there are always thousands of both: an empty list must not become the day's copy
            raise SourceError(f"Alpaca sent no {status} assets")
        assets += got
    df = pd.DataFrame({c: [a.get(c) for a in assets] for c in (*TEXT, *FLAGS)})
    df = df.astype(dict.fromkeys(TEXT, "string") | dict.fromkeys(FLAGS, "boolean"))
    return df.assign(fetched_at=pd.Timestamp(now())).sort_values(["symbol", "status"], ignore_index=True)


def store_daily(
    root: Path, http: AlpacaHttp, day: date, now: Callable[[], datetime] = lambda: datetime.now(UTC)
) -> str:
    """Write `day`'s copy unless there is one (then nothing is fetched)."""
    path = root / FOLDER / f"{day.isoformat()}.parquet"
    if path.exists():
        return f"assets: {day} is already there"
    df = fetch_asset_flags(http, now)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    df.to_parquet(tmp, index=False)
    tmp.replace(path)
    return f"assets: {day} {len(df):,} assets"
