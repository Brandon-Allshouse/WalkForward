"""Quoted spreads of the whole market, sampled every evening (SPEC §3.3).

Alpaca's free plan serves historical full-market (SIP) quotes, the national best bid and offer, once they are
15 minutes old. The nightly refresh (21:30 ET, `data/refresh.py`) samples the day's spreads for the symbols
the collector streams: `sip_moments_per_bucket` moments, evenly spaced, in every time-of-day bucket, one
request each for all symbols (52 on a full day, about five seconds each). A symbol's last quote in a moment
counts; a moment in which it has none, a one-sided, locked or crossed one, or one wider than
`max_half_spread_bps` doesn't count for it.

The result has the columns of the summaries of recorded IEX quotes (`quotes.py`) but its own folder
(`cost_calibration.sip_spreads_dir`): IEX's own book showed 4 to 14 times the full-market spread for 11 of
15 large stocks (one day, 2026-12-21), so the two are never mixed. `quoted_share` is here the share of the
bucket's moments with a usable quote, and the 90th percentile rests on a few moments only.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pandas as pd

from walkforward.config import CostCalibrationConfig, SystemConfig
from walkforward.costs.quotes import NY, SUMMARY_COLUMNS, summary_path
from walkforward.data.calendar import MarketCalendar
from walkforward.data.collector import plan_symbols
from walkforward.data.ratelimit import RateLimiter
from walkforward.data.sources.alpaca import DATA_URL, AlpacaHttp
from walkforward.data.sources.base import SourceError
from walkforward.data.universe import members_on
from walkforward.secrets import Secrets

FEED = "sip"
QUOTES_PAGE_LIMIT = 10_000  # the API's largest page


def open_http(
    system: SystemConfig, secrets: Secrets, *, transport: httpx.BaseTransport | None = None
) -> AlpacaHttp:
    """A client with its own limit of `sip_calls_per_minute` (retries and further pages included)."""
    return AlpacaHttp(
        secrets.require("alpaca_api_key"),
        secrets.require("alpaca_secret_key"),
        limiter=RateLimiter(system.cost_calibration.sip_calls_per_minute),
        retries=system.data.max_retries,
        timeout=system.data.request_timeout_seconds,
        transport=transport,
    )


def moments(
    open_: pd.Timestamp, close: pd.Timestamp, bucket_minutes: int, per_bucket: int
) -> list[tuple[int, pd.Timestamp]]:
    """(bucket, start) of every moment: each stands in the middle of an equal part of its bucket. The last
    bucket ends at the close, so an early close has fewer buckets."""
    total = int((close - open_).total_seconds()) // 60
    out = []
    for bucket in range(0, total, bucket_minutes):
        part = (min(bucket + bucket_minutes, total) - bucket) * 60 / per_bucket
        for k in range(per_bucket):
            out.append((bucket, open_ + pd.Timedelta(seconds=bucket * 60 + int((k + 0.5) * part))))
    return out


def last_quotes(http: AlpacaHttp, symbols: list[str], start: pd.Timestamp, seconds: int) -> dict[str, Any]:
    """Each symbol's last quote in the `seconds` from `start` (symbols without one are left out)."""
    params = {
        "symbols": ",".join(symbols),
        "start": start.isoformat().replace("+00:00", "Z"),
        "end": (start + pd.Timedelta(seconds=seconds)).isoformat().replace("+00:00", "Z"),
        "limit": QUOTES_PAGE_LIMIT,
        "feed": FEED,
        "sort": "asc",
    }
    out: dict[str, Any] = {}
    for page in http.pages(f"{DATA_URL}/v2/stocks/quotes", params):
        for symbol, quotes in (page.get("quotes") or {}).items():
            if quotes:
                out[symbol] = quotes[-1]  # in time order, over the pages too
    return out


def half_spread_bps(quote: dict[str, Any], max_half_spread_bps: float) -> float:
    """The quote's half-spread, NaN if it is one-sided, locked, crossed or too wide."""
    bid, ask = float(quote.get("bp") or 0), float(quote.get("ap") or 0)
    if not 0 < bid < ask:
        return np.nan
    half = (ask - bid) / (ask + bid) * 1e4
    return half if half <= max_half_spread_bps else np.nan


def sample_session(
    http: AlpacaHttp,
    symbols: list[str],
    session: date,
    calendar: MarketCalendar,
    config: CostCalibrationConfig,
) -> pd.DataFrame:
    """One row per symbol and bucket in which it had any quote, with the columns of `quotes.py`."""
    plan = moments(*calendar.open_close(session), config.bucket_minutes, config.sip_moments_per_bucket)
    seen: dict[tuple[str, int], list[float]] = {}
    for bucket, start in plan:
        for symbol, quote in last_quotes(http, symbols, start, config.sip_moment_seconds).items():
            half = half_spread_bps(quote, config.max_half_spread_bps)
            seen.setdefault((symbol, bucket), []).append(half)
    rows = []
    for (symbol, bucket), halves in sorted(seen.items()):
        good = pd.Series(halves, dtype=float).dropna()
        share = len(good) / config.sip_moments_per_bucket
        rows.append((session, symbol, bucket, good.median(), good.quantile(0.9), share))
    return pd.DataFrame(rows, columns=SUMMARY_COLUMNS)


def streamed_symbols(system: SystemConfig, session: date) -> list[str]:
    """What the collector streams that day: the core ETFs, then the month's stocks by rank, up to the cap."""
    path = system.data.root / "universe" / "universe.parquet"
    ranked = members_on(pd.read_parquet(path), session) if path.exists() else []
    return list(plan_symbols(system.universe.core, ranked, system.live_data.websocket_symbol_cap).streamed)


def _write(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    df.to_parquet(tmp, index=False)
    tmp.replace(path)


def sample_recent(system: SystemConfig, http: AlpacaHttp, calendar: MarketCalendar, now: datetime) -> str:
    """Sample every closed session of the last `sip_catch_up_days` days that has no file yet, newest first.

    A failed request raises and writes nothing for that session: the next night tries again. So does a session
    without a single usable quote, which can only be a fault.
    """
    config = system.cost_calibration
    today = pd.Timestamp(now).tz_convert(NY).date()
    ready = now - timedelta(minutes=system.data.sip_delay_minutes)
    parts = []
    for session in reversed(calendar.sessions(today - timedelta(days=config.sip_catch_up_days), today)):
        path = summary_path(config.sip_spreads_dir, session)
        if path.exists() or calendar.open_close(session)[1] > ready:
            continue
        symbols = streamed_symbols(system, session)
        before = http.calls
        df = sample_session(http, symbols, session, calendar, config)
        if not df["half_spread_bps"].notna().any():
            raise SourceError(f"no usable {FEED.upper()} quotes for {session}")
        _write(df, path)
        without = sorted(set(symbols) - set(df["symbol"]))
        part = f"{session} {df['symbol'].nunique()} symbols, {http.calls - before} API calls"
        parts.append(part + (f", no quotes: {', '.join(without)}" if without else ""))
    return f"spreads ({FEED.upper()}): " + ("; ".join(parts) or "nothing new")
