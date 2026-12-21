"""Alpaca historical news (`/v1beta1/news`, SPEC §3.1), over the same rate-limited HTTP client as bars.

One request covers a list of symbols and a time window; pages of at most 50 articles follow
`next_page_token`. Articles come back with every symbol they are tagged with, so the same article
arrives once per symbol batch that names one of its symbols: the store deduplicates by `id`.

Timestamps are parsed as UTC. `created_at` is the article's publication time in the feed (our
point-in-time stamp); `updated_at` is when it was last edited and must never gate anything (see
`walkforward.data.news`). Article bodies (`content`, HTML) are not requested: headlines and
summaries are what the research uses, and bodies would multiply the download.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any

import pandas as pd

from walkforward.data.sources.alpaca import DATA_URL, AlpacaHttp, _iso

NEWS_URL = f"{DATA_URL}/v1beta1/news"
MAX_PAGE_LIMIT = 50  # the API's largest page

# Columns of a news frame, in order. `first_seen_at` is added by the store (when we first fetched it).
ARTICLE_COLUMNS: tuple[str, ...] = (
    "id",
    "created_at",
    "updated_at",
    "symbols",
    "headline",
    "summary",
    "source",
    "author",
    "url",
)


def empty_articles() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "id": pd.Series([], dtype="int64"),
            "created_at": pd.Series([], dtype="datetime64[ns, UTC]"),
            "updated_at": pd.Series([], dtype="datetime64[ns, UTC]"),
            "symbols": pd.Series([], dtype=object),
            "headline": pd.Series([], dtype=object),
            "summary": pd.Series([], dtype=object),
            "source": pd.Series([], dtype=object),
            "author": pd.Series([], dtype=object),
            "url": pd.Series([], dtype=object),
        }
    )


def normalize_articles(records: Sequence[dict[str, Any]]) -> pd.DataFrame:
    """API records -> `ARTICLE_COLUMNS`, UTC timestamps, symbols as sorted lists of strings."""
    if not records:
        return empty_articles()
    rows = [
        {
            "id": int(r["id"]),
            "created_at": r["created_at"],
            "updated_at": r.get("updated_at") or r["created_at"],
            "symbols": sorted({str(s).upper() for s in (r.get("symbols") or [])}),
            "headline": str(r.get("headline") or ""),
            "summary": str(r.get("summary") or ""),
            "source": str(r.get("source") or ""),
            "author": str(r.get("author") or ""),
            "url": str(r.get("url") or ""),
        }
        for r in records
    ]
    df = pd.DataFrame(rows, columns=list(ARTICLE_COLUMNS))
    for col in ("created_at", "updated_at"):
        # A timestamp without an offset is taken as UTC (the API sends "Z").
        df[col] = pd.to_datetime(df[col], utc=True, format="ISO8601").astype("datetime64[ns, UTC]")
    return df


class AlpacaNewsSource:
    """Historical news for symbols and a window, page by page."""

    def __init__(self, http: AlpacaHttp, *, page_limit: int = MAX_PAGE_LIMIT) -> None:
        if not 1 <= page_limit <= MAX_PAGE_LIMIT:
            raise ValueError(f"page_limit must be 1..{MAX_PAGE_LIMIT}, not {page_limit}")
        self.http = http
        self.page_limit = page_limit

    @property
    def calls(self) -> int:
        return self.http.calls

    def fetch_news(self, symbols: Sequence[str], start: datetime, end: datetime) -> pd.DataFrame:
        """Articles tagged with any of `symbols` and `start <= created_at < end` (UTC-aware bounds)."""
        if not symbols or end <= start:
            return empty_articles()
        params = {
            "symbols": ",".join(symbols),
            "start": _iso(start),
            "end": _iso(end),
            "limit": self.page_limit,
            "sort": "asc",
            "include_content": "false",
        }
        records: list[dict[str, Any]] = []
        for page in self.http.pages(NEWS_URL, params):
            records.extend(page.get("news") or [])
        df = normalize_articles(records)
        # The API's end bound is inclusive; ours is exclusive.
        df = df[(df["created_at"] >= pd.Timestamp(start)) & (df["created_at"] < pd.Timestamp(end))]
        return df.drop_duplicates(subset="id", keep="last").reset_index(drop=True)
