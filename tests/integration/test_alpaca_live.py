"""Live Alpaca checks (network + real keys). Skipped by default; run with `pytest -m integration --no-cov`."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest

from walkforward.data.adjustments import adjustment_factors, apply_factors
from walkforward.data.bars import Feed, Timeframe, normalize_bars, session_dates
from walkforward.data.ratelimit import RateLimiter
from walkforward.data.sources.alpaca import DATA_URL, AlpacaActionSource, AlpacaBarSource, AlpacaHttp
from walkforward.secrets import MissingSecretError, load_secrets

pytestmark = pytest.mark.integration

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def http() -> Iterator[AlpacaHttp]:
    secrets = load_secrets(REPO_ROOT / ".env")
    try:
        key, secret = secrets.require("alpaca_api_key"), secrets.require("alpaca_secret_key")
    except MissingSecretError:
        pytest.skip("Alpaca keys not configured")
    client = AlpacaHttp(key, secret, limiter=RateLimiter(100))
    yield client
    client.close()


def test_sip_and_iex_history_start(http: AlpacaHttp) -> None:
    start, end = datetime(2016, 1, 4, tzinfo=UTC), datetime(2016, 1, 9, tzinfo=UTC)
    assert len(AlpacaBarSource(http, Feed.SIP).fetch_bars(["SPY"], start, end, Timeframe.DAY1)) == 5
    iex = AlpacaBarSource(http, Feed.IEX)
    assert iex.fetch_bars(["SPY"], start, end, Timeframe.DAY1).empty  # IEX history starts 2018-11
    nov = iex.fetch_bars(
        ["SPY"], datetime(2018, 11, 1, tzinfo=UTC), datetime(2018, 11, 3, tzinfo=UTC), Timeframe.DAY1
    )
    assert not nov.empty


def test_our_adjustment_matches_alpacas(http: AlpacaHttp) -> None:
    """Our split/dividend factors reproduce Alpaca's adjustment=all closes across AAPL's 2020 4:1 split."""
    first, last = date(2020, 7, 1), date(2020, 12, 31)
    start = datetime(2020, 7, 1, tzinfo=UTC)
    end = datetime(2021, 1, 1, tzinfo=UTC)
    raw = AlpacaBarSource(http, Feed.SIP).fetch_bars(["AAPL"], start, end, Timeframe.DAY1)
    actions = AlpacaActionSource(http, back_days=10, ahead_days=1100).fetch_actions(["AAPL"], first, last)
    closes = pd.Series(
        raw["close"].to_numpy(),
        index=session_dates(pd.DatetimeIndex(raw.index.get_level_values("timestamp"))),
    )
    ours = apply_factors(raw, {"AAPL": adjustment_factors(actions, closes, as_of=last)})
    page = http.get(
        f"{DATA_URL}/v2/stocks/bars",
        {
            "symbols": "AAPL",
            "timeframe": "1Day",
            "start": "2020-07-01T00:00:00Z",
            "end": "2021-01-01T00:00:00Z",
            "adjustment": "all",
            "feed": "sip",
            "limit": 10000,
        },
    )
    theirs = normalize_bars(
        pd.DataFrame(page["bars"]["AAPL"])
        .assign(symbol="AAPL", timestamp=lambda d: pd.to_datetime(d["t"], utc=True))
        .rename(columns={"c": "close"})
        .set_index(["timestamp", "symbol"])
    )
    # Alpaca adjusts relative to today; rescale both to the last session before comparing.
    a = ours["close"] / ours["close"].iloc[-1]
    b = theirs["close"] / theirs["close"].iloc[-1]
    assert (a / b - 1).abs().max() < 0.002


def test_unknown_symbol_returns_no_bars(http: AlpacaHttp) -> None:
    src = AlpacaBarSource(http, Feed.SIP, now=lambda: datetime.now(UTC) - timedelta(days=1))
    out = src.fetch_bars(
        ["ZZZZZNOTREAL"], datetime(2024, 1, 2, tzinfo=UTC), datetime(2024, 1, 5, tzinfo=UTC), Timeframe.DAY1
    )
    assert out.empty
