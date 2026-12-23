"""The dated daily copy of Alpaca's asset flags."""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx
import pandas as pd
import pytest

from walkforward.data import asset_flags
from walkforward.data.ratelimit import RateLimiter
from walkforward.data.sources.alpaca import AlpacaHttp
from walkforward.data.sources.base import SourceError

DAY = date(2027, 1, 5)
NOW = datetime(2027, 1, 6, 2, 30, tzinfo=UTC)
LIST: dict[str, list[dict[str, Any]]] = {
    "active": [
        {"symbol": "MSFT", "name": "Microsoft", "exchange": "NASDAQ", "status": "active", "tradable": True,
         "fractionable": True, "shortable": True, "easy_to_borrow": False},
        {"symbol": "AAPL", "exchange": "NASDAQ", "status": "active", "tradable": True},
    ],
    "inactive": [{"symbol": "OLD", "exchange": "OTC", "status": "inactive", "tradable": False}],
}  # fmt: skip


def client(assets: dict[str, list[dict[str, Any]]], seen: list[httpx.Request]) -> AlpacaHttp:
    def answer(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        assert req.url.path == "/v2/assets"
        return httpx.Response(200, json=assets[req.url.params["status"]])

    return AlpacaHttp("k", "s", limiter=RateLimiter(100), transport=httpx.MockTransport(answer))


def test_one_file_a_day_never_overwritten(tmp_path: Path) -> None:
    seen: list[httpx.Request] = []
    http = client(LIST, seen)
    assert asset_flags.store_daily(tmp_path, http, DAY, lambda: NOW) == "assets: 2027-01-05 3 assets"
    path = tmp_path / "reference" / "assets_daily" / "2027-01-05.parquet"
    df = pd.read_parquet(path)
    assert list(df.columns) == [
        "symbol", "exchange", "status", "tradable", "fractionable", "shortable", "easy_to_borrow",
        "fetched_at",
    ]  # fmt: skip
    assert df["symbol"].tolist() == ["AAPL", "MSFT", "OLD"]
    assert df["tradable"].tolist() == [True, True, False]
    assert pd.isna(df.loc[0, "shortable"])  # not sent: unknown, not "no"
    assert [df[c][1] for c in ("fractionable", "shortable", "easy_to_borrow")] == [True, True, False]
    assert set(df["fetched_at"]) == {pd.Timestamp(NOW)}
    before = path.read_bytes()
    assert asset_flags.store_daily(tmp_path, http, DAY) == "assets: 2027-01-05 is already there"
    assert len(seen) == 2
    assert path.read_bytes() == before
    assert [p.name for p in path.parent.iterdir()] == [path.name]


@pytest.mark.parametrize("empty", ["active", "inactive"])
def test_an_empty_list_is_an_error(tmp_path: Path, empty: str) -> None:
    with pytest.raises(SourceError, match=f"no {empty} assets"):
        asset_flags.store_daily(tmp_path, client({**LIST, empty: []}, []), DAY)
    assert not (tmp_path / "reference").exists()
