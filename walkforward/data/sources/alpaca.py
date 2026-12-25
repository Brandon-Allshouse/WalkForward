"""Alpaca Market Data and asset REST APIs (SPEC §3.1), called directly over HTTP.

We call the REST endpoints with httpx instead of using the SDK's historical
client so every page request goes through our rate limiter, is counted, and is
retried with backoff; tests mock the transport. Keys are sent only in request
headers and never logged. Bars are always requested raw (`adjustment=raw`);
adjustment happens in `walkforward.data.adjustments` from corporate actions.
"""

from __future__ import annotations

import copy
import logging
import sys
from collections.abc import Callable, Iterator, Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
import pandas as pd

from walkforward.data.bars import Feed, Timeframe, empty_bars, normalize_bars
from walkforward.data.ratelimit import RateLimiter, RetryableError, with_retries
from walkforward.data.sources.base import (
    ACTION_COLUMNS,
    STOCK_DIVIDEND,
    ActionKind,
    SourceError,
    empty_actions,
)

log = logging.getLogger(__name__)

DATA_URL = "https://data.alpaca.markets"
PAPER_TRADING_URL = "https://paper-api.alpaca.markets"
BARS_PAGE_LIMIT = 10_000
ACTIONS_PAGE_LIMIT = 1_000


def _iso(ts: datetime) -> str:
    return pd.Timestamp(ts).tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%SZ")


class AlpacaHttp:
    """Authenticated, rate-limited, retrying GET with page-token pagination."""

    def __init__(
        self,
        api_key: str,
        secret_key: str,
        *,
        limiter: RateLimiter,
        retries: int = 5,
        timeout: float = 60.0,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] | None = None,
    ) -> None:
        self._client = httpx.Client(
            headers={"APCA-API-KEY-ID": api_key, "APCA-API-SECRET-KEY": secret_key},
            timeout=timeout,
            transport=transport,
        )
        self._limiter = limiter
        self._timeout = timeout
        self._retries = retries
        self._sleep = sleep
        self._going: Callable[[], bool] | None = None  # see `hurried`
        self.calls = 0
        self.progress: Callable[[], object] = lambda: None  # called after each answer

    def close(self) -> None:
        self._client.close()

    def hurried(self, timeout: float, going: Callable[[], bool]) -> AlpacaHttp:
        """The same connection for a request that can't wait: tried again until `going` says no (then a
        TimeoutError), and counted by the rate limit without waiting for it."""
        out = copy.copy(self)
        out._timeout, out._going, out.calls, out.progress = timeout, going, 0, lambda: None
        out._retries = sys.maxsize
        return out

    def get(self, url: str, params: dict[str, Any]) -> Any:
        """One GET, rate-limited and retried. Returns parsed JSON."""

        def attempt() -> Any:
            if self._going is None:
                self._limiter.acquire()
            elif self._going():
                self._limiter.count()
            else:
                raise TimeoutError("no time left for another try")
            self.calls += 1
            try:
                resp = self._client.get(url, params=params, timeout=self._timeout)
            except httpx.RequestError as exc:  # also an answer that can't be decoded
                raise RetryableError(f"network error: {type(exc).__name__}") from exc
            if resp.status_code == 429 or resp.status_code >= 500:
                retry_after = resp.headers.get("Retry-After")
                raise RetryableError(f"HTTP {resp.status_code}", float(retry_after) if retry_after else None)
            if resp.status_code in (401, 403):
                raise SourceError(
                    f"Alpaca rejected the request (HTTP {resp.status_code}): check ALPACA_API_KEY and "
                    "ALPACA_SECRET_KEY in .env, and that your plan includes this data"
                )
            if resp.status_code >= 400:
                raise SourceError(f"Alpaca HTTP {resp.status_code} for {url}: {resp.text[:300]}")
            return resp.json()

        kwargs: dict[str, Any] = {"retries": self._retries}
        if self._sleep is not None:
            kwargs["sleep"] = self._sleep
        answer = with_retries(attempt, **kwargs)
        self.progress()
        return answer

    def pages(self, url: str, params: dict[str, Any]) -> Iterator[Any]:
        """Follow `next_page_token` until exhausted."""
        token: str | None = None
        while True:
            page = self.get(url, {**params, "page_token": token} if token else params)
            yield page
            token = page.get("next_page_token")
            if not token:
                return


class AlpacaBarSource:
    """Raw historical bars from `/v2/stocks/bars`."""

    name = "alpaca"

    def __init__(
        self,
        http: AlpacaHttp,
        feed: Feed,
        *,
        sip_delay: timedelta = timedelta(minutes=16),
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.http = http
        self.feed = feed
        self._sip_delay = sip_delay
        self._now = now

    @property
    def calls(self) -> int:
        return self.http.calls

    def fetch_bars(
        self, symbols: Sequence[str], start: datetime, end: datetime, timeframe: Timeframe
    ) -> pd.DataFrame:
        if not symbols:
            return empty_bars()
        if self.feed is Feed.SIP:
            # Free plan: SIP history only once it is older than 15 minutes.
            end = min(pd.Timestamp(end), pd.Timestamp(self._now()) - self._sip_delay).to_pydatetime()
        if end <= start:
            return empty_bars()
        params = {
            "symbols": ",".join(symbols),
            "timeframe": timeframe.value,
            "start": _iso(start),
            "end": _iso(end),
            "limit": BARS_PAGE_LIMIT,
            "adjustment": "raw",
            "feed": self.feed.value,
            "sort": "asc",
        }
        records: list[dict[str, Any]] = []
        for page in self.http.pages(f"{DATA_URL}/v2/stocks/bars", params):
            for symbol, bars in (page.get("bars") or {}).items():
                records.extend({"symbol": symbol, **b} for b in bars)
        if not records:
            return empty_bars()
        df = pd.DataFrame.from_records(records)
        df = df.rename(
            columns={
                "t": "timestamp",
                "o": "open",
                "h": "high",
                "l": "low",
                "c": "close",
                "v": "volume",
                "n": "trade_count",
                "vw": "vwap",
            }
        )
        df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
        df = df.set_index(["timestamp", "symbol"])
        # The API's end bound is inclusive; ours is exclusive.
        ts = df.index.get_level_values("timestamp")
        df = df[(ts >= pd.Timestamp(start)) & (ts < pd.Timestamp(end))]
        return normalize_bars(df)


NEEDED = {  # without these numbers a record can't be read
    "forward_splits": ("new_rate", "old_rate"),
    "reverse_splits": ("new_rate", "old_rate"),
    "unit_splits": ("new_rate", "old_rate"),
    "stock_dividends": ("rate",),
    "cash_dividends": ("rate",),
}
SYMBOLS = {  # where a record of these kinds has its symbol
    "forward_splits": ("symbol", "new_symbol", "old_symbol"),
    "reverse_splits": ("symbol", "new_symbol", "old_symbol"),
    "unit_splits": ("symbol", "new_symbol", "old_symbol"),
    "stock_dividends": ("symbol",),
    "cash_dividends": ("symbol",),
    "spin_offs": ("source_symbol",),
}


def _ex_date(item: dict[str, Any]) -> date | None:
    day = item.get("ex_date") or item.get("effective_date") or item.get("process_date")
    return date.fromisoformat(str(day)[:10]) if day else None


def _action_rows(kind_key: str, item: dict[str, Any]) -> list[dict[str, Any]]:
    """Map one Alpaca corporate-action record to our rows (some types concern two symbols)."""
    for name in NEEDED.get(kind_key, ()):
        if item.get(name) in (None, "") or (name == "old_rate" and float(item[name]) == 0):
            symbol = item.get("symbol") or item.get("new_symbol") or item.get("old_symbol")
            raise SourceError(f"Alpaca's {kind_key} entry {item.get('id')} of {symbol} has no {name}")
    if kind_key in SYMBOLS and not any(item.get(name) for name in SYMBOLS[kind_key]):
        log.warning("Alpaca's %s entry %s has no symbol: left out", kind_key, item.get("id"))
        return []
    base = {
        "id": str(item.get("id", "")),
        "ex_date": _ex_date(item),
        "ratio": 1.0,
        "amount": 0.0,
        "detail": kind_key,
    }
    if kind_key in ("forward_splits", "reverse_splits", "unit_splits"):
        ratio = float(item["new_rate"]) / float(item["old_rate"])
        symbol = item.get("symbol") or item.get("new_symbol") or item.get("old_symbol")
        # unit splits convert units or exchange shares: no split of this symbol's shares (flag only)
        kind = ActionKind.OTHER if kind_key == "unit_splits" else ActionKind.SPLIT
        return [{**base, "symbol": symbol, "kind": kind.value, "ratio": ratio}]
    if kind_key == "stock_dividends":
        rate = float(item["rate"])  # Alpaca's rate is the new share count per old share: 1.05 for 5%
        return [
            {
                **base,
                "symbol": item["symbol"],
                "kind": ActionKind.SPLIT.value,
                "ratio": rate if rate >= 1 else 1.0 + rate,
                "detail": STOCK_DIVIDEND,
            }
        ]
    if kind_key == "cash_dividends":
        detail = (
            "cash_dividends"
            + (" special" if item.get("special") else "")
            + (" foreign" if item.get("foreign") else "")
        )
        return [
            {
                **base,
                "symbol": item["symbol"],
                "kind": ActionKind.DIVIDEND.value,
                "amount": float(item["rate"]),
                "detail": detail,
            }
        ]
    if kind_key == "spin_offs":
        detail = (
            f"spin_offs new={item.get('new_symbol')} rate={item.get('new_rate')}/{item.get('source_rate')}"
        )
        return [{**base, "symbol": item["source_symbol"], "kind": ActionKind.SPINOFF.value, "detail": detail}]
    if kind_key == "name_changes" and item.get("old_symbol") and item.get("new_symbol"):
        # with both symbols: equal ones mean a new CUSIP or company name (`corporate_actions.share_changes`)
        base["detail"] = f"{kind_key} {item['old_symbol']} -> {item['new_symbol']}"
    keys = ("symbol", "acquiree_symbol", "acquirer_symbol", "old_symbol", "new_symbol")
    symbols = {str(item[k]) for k in keys if item.get(k)}
    return [{**base, "symbol": s, "kind": ActionKind.OTHER.value} for s in sorted(symbols)]


class AlpacaActionSource:
    """Corporate actions from `/v1/corporate-actions`.

    Alpaca filters by the day it processes an action (a dividend: the pay date), not by ex-date. So a request
    also covers `back_days` before and `ahead_days` after the ex-dates wanted (`data.actions_*`). It lists
    actions ahead of time; those with a later ex-date than asked for are left out here.
    """

    def __init__(self, http: AlpacaHttp, *, back_days: int, ahead_days: int) -> None:
        self.http = http
        self.back = timedelta(days=back_days)
        self.ahead = timedelta(days=ahead_days)

    @property
    def calls(self) -> int:
        return self.http.calls

    def fetch_actions(self, symbols: Sequence[str], start: date, end: date) -> pd.DataFrame:
        if not symbols:
            return empty_actions()
        params = {
            "symbols": ",".join(symbols),
            "start": (start - self.back).isoformat(),
            "end": (end + self.ahead).isoformat(),
            "limit": ACTIONS_PAGE_LIMIT,
            "sort": "asc",
        }
        rows: list[dict[str, Any]] = []
        for page in self.http.pages(f"{DATA_URL}/v1/corporate-actions", params):
            for kind_key, items in (page.get("corporate_actions") or {}).items():
                for item in items:
                    day = _ex_date(item)  # first: a later entry may still be unfinished
                    if day is not None and start <= day <= end:
                        rows.extend(_action_rows(kind_key, item))
        if not rows:
            return empty_actions()
        df = pd.DataFrame.from_records(rows)
        df = df[df["symbol"].isin(set(symbols))]
        df = df.drop_duplicates(subset=["id", "symbol", "kind"])
        return df[list(ACTION_COLUMNS)].reset_index(drop=True)


def fetch_assets(http: AlpacaHttp, status: str) -> pd.DataFrame:
    """US equity assets (`status` = active | inactive) from the trading API's asset list."""
    data = http.get(f"{PAPER_TRADING_URL}/v2/assets", {"status": status, "asset_class": "us_equity"})
    rows = [
        {
            "symbol": a.get("symbol"),
            "name": a.get("name") or "",
            "exchange": a.get("exchange") or "",
            "status": a.get("status") or status,
            "tradable": bool(a.get("tradable")),
        }
        for a in data
    ]
    return pd.DataFrame(rows, columns=["symbol", "name", "exchange", "status", "tradable"])
