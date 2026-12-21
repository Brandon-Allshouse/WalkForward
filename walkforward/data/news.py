"""Point-in-time news cache: Alpaca's historical news per month, deduplicated by article id.

Layout (under `configs/news.yaml` `store_dir`, default `data/news/`, git-ignored):

- `<YYYY-MM>.parquet`: every article whose `created_at` falls in that UTC month, one row per `id`;
- `manifest.json`: for each month and symbol, the UTC time the month was fetched through, so a re-run
  (or a resumed, interrupted run) fetches only what's missing. The current month is never complete: a
  later run fetches it again up to its own "now" and merges.

Point-in-time rules:

- `created_at` (UTC) is the publication time in the feed, and the only timestamp research may use: an
  article is known at a decision time `t` only if `created_at <= t` (`NewsStore.read(as_of=t)`).
- `updated_at` is when the article was last edited. Edits change headlines and summaries after the fact, so
  gating on `updated_at` would let a later revision count as known earlier (or hide an early article): it is
  stored for reference only and never used for anything time-sensitive.
- `first_seen_at` is when *we* first fetched the article. History fetched in bulk has `first_seen_at` long
  after `created_at` and says nothing about when the article really appeared; going forward (regular
  fetches) it bounds ingestion delay, and `read(..., strict=True)` also requires `first_seen_at <= as_of`.
- The text and the `symbols` tags are as of the fetch (the API serves the latest version): a tag added later
  is visible here. Headline content therefore isn't strictly point-in-time even when `created_at` is.

`NewsStore` never touches the network (the research API, like `BarCache.get_bars(offline=True)`);
`fetch_news` is the only writer.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import pandas as pd
from pydantic import Field

from walkforward.config import StrictModel, load_config
from walkforward.data.ratelimit import RateLimiter
from walkforward.data.sources.alpaca import AlpacaHttp
from walkforward.data.sources.news import (
    ARTICLE_COLUMNS,
    MAX_PAGE_LIMIT,
    AlpacaNewsSource,
    empty_articles,
)
from walkforward.secrets import Secrets

log = logging.getLogger(__name__)

DEFAULT_NEWS_CONFIG = Path("configs/news.yaml")
STORE_COLUMNS: tuple[str, ...] = (*ARTICLE_COLUMNS, "first_seen_at")
MANIFEST_FILE = "manifest.json"


class NewsConfig(StrictModel):
    """`configs/news.yaml`: where news is cached and how fast it is fetched."""

    store_dir: Path = Path("data/news")
    history_start: date = date(2016, 1, 1)  # default first month asked for (the API may start later)
    page_limit: int = Field(default=MAX_PAGE_LIMIT, ge=1, le=MAX_PAGE_LIMIT)
    symbols_per_request: int = Field(default=50, ge=1)
    rate_limit_per_minute: int = Field(default=120, ge=1, le=200)  # Alpaca allows 200/min per account
    max_retries: int = Field(default=5, ge=0)
    request_timeout_seconds: float = Field(default=60.0, gt=0)


def load_news_config(path: Path = DEFAULT_NEWS_CONFIG) -> NewsConfig:
    return load_config(path, NewsConfig)


def open_news_source(
    config: NewsConfig, secrets: Secrets, *, transport: httpx.BaseTransport | None = None
) -> AlpacaNewsSource:
    """An Alpaca news source with its own rate limiter (keys from `.env`, never logged)."""
    http = AlpacaHttp(
        secrets.require("alpaca_api_key"),
        secrets.require("alpaca_secret_key"),
        limiter=RateLimiter(config.rate_limit_per_minute),
        retries=config.max_retries,
        timeout=config.request_timeout_seconds,
        transport=transport,
    )
    return AlpacaNewsSource(http, page_limit=config.page_limit)


# ---------------------------------------------------------------- time helpers
def utc(ts: datetime | pd.Timestamp | str) -> pd.Timestamp:
    """A timezone-aware timestamp in UTC; naive input is refused (it would be ambiguous)."""
    out = pd.Timestamp(ts)
    if out.tzinfo is None:
        raise ValueError(f"timestamp {ts!r} has no timezone: pass a UTC-aware time")
    return out.tz_convert("UTC")


def month_key(ts: pd.Timestamp) -> str:
    return f"{ts.year:04d}-{ts.month:02d}"


def month_start(key: str) -> pd.Timestamp:
    return pd.Timestamp(f"{key}-01", tz="UTC")


def next_month_start(key: str) -> pd.Timestamp:
    start = month_start(key)
    return (start + pd.offsets.MonthBegin(1)).tz_convert("UTC")


def months_between(first: date, last: date) -> list[str]:
    """Month keys from `first`'s month through `last`'s month, inclusive."""
    out: list[str] = []
    y, m = first.year, first.month
    while (y, m) <= (last.year, last.month):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


# ---------------------------------------------------------------- store
class NewsStore:
    """Reads and writes the monthly news files. Reading never fetches."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def path(self, month: str) -> Path:
        return self.root / f"{month}.parquet"

    def months(self) -> list[str]:
        """Months with a news file, in order."""
        if not self.root.exists():
            return []
        return sorted(p.stem for p in self.root.glob("????-??.parquet"))

    # manifest -------------------------------------------------------------
    def manifest(self) -> dict[str, dict[str, str]]:
        path = self.root / MANIFEST_FILE
        if not path.exists():
            return {}
        data = json.loads(path.read_text(encoding="utf-8"))
        return {
            str(m): {str(s): str(t) for s, t in syms.items()} for m, syms in data.get("months", {}).items()
        }

    def _write_manifest(self, months: dict[str, dict[str, str]]) -> None:
        payload = {"months": {m: dict(sorted(months[m].items())) for m in sorted(months)}}
        _atomic_write_text(self.root / MANIFEST_FILE, json.dumps(payload, indent=1))

    def fetched_through(self, month: str, symbol: str) -> pd.Timestamp | None:
        value = self.manifest().get(month, {}).get(symbol)
        return pd.Timestamp(value) if value else None

    def mark(self, month: str, symbols: Iterable[str], through: pd.Timestamp) -> None:
        """Record that `symbols` were fetched for `month` up to `through` (UTC)."""
        months = self.manifest()
        entry = months.setdefault(month, {})
        stamp = utc(through).strftime("%Y-%m-%dT%H:%M:%SZ")
        for s in symbols:
            entry[s] = stamp
        self._write_manifest(months)

    # articles -------------------------------------------------------------
    def read_month(self, month: str) -> pd.DataFrame:
        path = self.path(month)
        if not path.exists():
            return _empty_store()
        df = pd.read_parquet(path)
        df["symbols"] = [list(s) for s in df["symbols"]]
        return df

    def write_month(self, month: str, articles: pd.DataFrame, seen_at: pd.Timestamp) -> int:
        """Merge `articles` (all created in `month`) into its file, one row per id. Returns new ids.

        A re-fetched article takes the newest text and tags but keeps its earliest `first_seen_at`.
        """
        if articles.empty:
            return 0
        lo, hi = month_start(month), next_month_start(month)
        outside = (articles["created_at"] < lo) | (articles["created_at"] >= hi)
        if outside.any():
            raise ValueError(f"{int(outside.sum())} article(s) created outside {month}")
        new = articles[list(ARTICLE_COLUMNS)].copy()
        new["first_seen_at"] = utc(seen_at)
        old = self.read_month(month)
        merged = pd.concat([old, new], ignore_index=True) if not old.empty else new
        first_seen = merged.groupby("id")["first_seen_at"].min()
        merged = merged.drop_duplicates(subset="id", keep="last").copy()
        merged["first_seen_at"] = merged["id"].map(first_seen).astype("datetime64[ns, UTC]")
        merged = merged.sort_values(["created_at", "id"]).reset_index(drop=True)
        _atomic_write_parquet(self.path(month), merged[list(STORE_COLUMNS)])
        return int(len(merged) - len(old))

    def read(
        self,
        as_of: datetime | pd.Timestamp,
        *,
        symbols: Sequence[str] | None = None,
        start: datetime | pd.Timestamp | None = None,
        strict: bool = False,
    ) -> pd.DataFrame:
        """Articles known at `as_of`: `created_at <= as_of` (and `>= start`), tagged with any of `symbols`.

        Files of months after `as_of` are never opened. `strict` also requires `first_seen_at <= as_of`
        (only articles we had actually fetched by then: meaningful for forward-collected news).
        """
        cutoff = utc(as_of)
        lo = utc(start) if start is not None else None
        frames = []
        for month in self.months():
            if month_start(month) > cutoff or (lo is not None and next_month_start(month) <= lo):
                continue
            frames.append(self.read_month(month))
        if not frames:
            return _empty_store()
        df = pd.concat(frames, ignore_index=True)
        mask = df["created_at"] <= cutoff
        if lo is not None:
            mask &= df["created_at"] >= lo
        if strict:
            mask &= df["first_seen_at"] <= cutoff
        if symbols is not None:
            wanted = {s.upper() for s in symbols}
            mask &= pd.Series([bool(wanted.intersection(s)) for s in df["symbols"]], index=df.index)
        return df[mask].sort_values(["created_at", "id"]).reset_index(drop=True)


def _empty_store() -> pd.DataFrame:
    df = empty_articles()
    df["first_seen_at"] = pd.Series([], dtype="datetime64[ns, UTC]")
    return df


def _atomic_write_parquet(path: Path, df: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".parquet.tmp")
    df.to_parquet(tmp, index=False)
    tmp.replace(path)


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


# ---------------------------------------------------------------- fetch
@dataclass
class NewsFetchReport:
    months: int = 0  # months with something to fetch
    skipped_months: int = 0  # already fetched through their end
    requests: int = 0  # symbol-batch windows requested
    calls: int = 0  # API calls (each page counts)
    articles: int = 0  # article rows returned (an article in two batches counts twice)
    new_articles: int = 0  # ids not in the store before


def _chunks(items: Sequence[str], size: int) -> Iterator[list[str]]:
    for i in range(0, len(items), size):
        yield list(items[i : i + size])


def fetch_news(
    store: NewsStore,
    source: AlpacaNewsSource,
    symbols: Sequence[str],
    start: date,
    end: date,
    *,
    symbols_per_request: int,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    refresh: bool = False,
    progress: Callable[[str], None] = lambda _: None,
) -> NewsFetchReport:
    """Fetch news for `symbols` from `start`'s month through `end` (inclusive) into `store`.

    Works month by month and symbol batch by symbol batch, writing and marking each batch as it lands,
    so an interrupted run resumes where it stopped. Months are always fetched from their first day;
    a month already fetched through its end for a symbol is skipped unless `refresh`.
    """
    report = NewsFetchReport()
    calls0 = source.calls
    symbols = sorted({s.upper() for s in symbols})
    if not symbols:
        raise ValueError("no symbols given")
    if end < start:
        raise ValueError(f"end {end} is before start {start}")
    stop = min(pd.Timestamp(end, tz="UTC") + timedelta(days=1), utc(now()))
    for month in months_between(start, end):
        lo, hi = month_start(month), min(next_month_start(month), stop)
        if hi <= lo:
            continue
        if refresh:
            todo = symbols
        else:
            done = store.manifest().get(month, {})
            todo = [s for s in symbols if s not in done or pd.Timestamp(done[s]) < hi]
        if not todo:
            report.skipped_months += 1
            continue
        report.months += 1
        rows = new = 0
        for batch in _chunks(todo, symbols_per_request):
            articles = source.fetch_news(batch, lo.to_pydatetime(), hi.to_pydatetime())
            report.requests += 1
            rows += len(articles)
            new += store.write_month(month, articles, seen_at=utc(now()))
            store.mark(month, batch, hi)
        report.articles += rows
        report.new_articles += new
        progress(
            f"{month}: {len(todo)} symbols, {rows:,} articles ({new:,} new), {source.calls - calls0:,} calls"
        )
    report.calls = source.calls - calls0
    return report


# ---------------------------------------------------------------- coverage
def monthly_coverage(store: NewsStore) -> pd.DataFrame:
    """Per month: articles, distinct sources, symbols fetched, fetched-through time."""
    manifest = store.manifest()
    rows = []
    for month in sorted(set(manifest) | set(store.months())):
        df = store.read_month(month)
        through = manifest.get(month, {})
        rows.append(
            {
                "month": month,
                "articles": len(df),
                "sources": ",".join(sorted(df["source"].unique())) if len(df) else "",
                "symbols_fetched": len(through),
                "fetched_through": min(through.values()) if through else "",
            }
        )
    return pd.DataFrame(rows, columns=["month", "articles", "sources", "symbols_fetched", "fetched_through"])


def symbol_coverage(store: NewsStore, symbols: Sequence[str] | None = None) -> pd.DataFrame:
    """Per symbol (default: every symbol fetched): articles tagged, first and last `created_at`.

    Symbols fetched but with no article get a 0 row, so gaps are visible.
    """
    if symbols is None:
        symbols = sorted({s for syms in store.manifest().values() for s in syms})
    wanted = {s.upper() for s in symbols}
    frames = [store.read_month(m)[["id", "created_at", "symbols"]] for m in store.months()]
    counts: dict[str, list[object]] = {s: [0, pd.NaT, pd.NaT] for s in wanted}
    if frames:
        df = pd.concat(frames, ignore_index=True).explode("symbols")
        df = df[df["symbols"].isin(wanted)]
        for sym, g in df.groupby("symbols"):
            counts[str(sym)] = [int(g["id"].nunique()), g["created_at"].min(), g["created_at"].max()]
    out = pd.DataFrame(
        [{"symbol": s, "articles": c[0], "first": c[1], "last": c[2]} for s, c in counts.items()],
        columns=["symbol", "articles", "first", "last"],
    )
    return out.sort_values(["articles", "symbol"], ascending=[False, True]).reset_index(drop=True)
