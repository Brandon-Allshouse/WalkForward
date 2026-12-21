"""Tests for the Alpaca news source, with a mocked transport (no network)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime

import httpx
import pandas as pd
import pytest

from tests.data.mock_api import MockNewsApi, article
from walkforward.data.ratelimit import RateLimiter
from walkforward.data.sources.alpaca import AlpacaHttp
from walkforward.data.sources.base import SourceError
from walkforward.data.sources.news import (
    ARTICLE_COLUMNS,
    AlpacaNewsSource,
    empty_articles,
    normalize_articles,
)


def make_source(api: Callable[[httpx.Request], httpx.Response], page_limit: int = 2) -> AlpacaNewsSource:
    http = AlpacaHttp(
        "KEY",
        "sk-test-value-123",
        limiter=RateLimiter(1000),
        retries=2,
        transport=httpx.MockTransport(api),
        sleep=lambda _: None,
    )
    return AlpacaNewsSource(http, page_limit=page_limit)


START = datetime(2024, 1, 1, tzinfo=UTC)
END = datetime(2024, 2, 1, tzinfo=UTC)


def test_paginates_and_parses() -> None:
    api = MockNewsApi([article(i, f"2024-01-0{i}T14:30:00Z", ["AAPL"]) for i in range(1, 6)])
    source = make_source(api, page_limit=2)
    df = source.fetch_news(["AAPL"], START, END)
    assert list(df["id"]) == [1, 2, 3, 4, 5]
    assert list(df.columns) == list(ARTICLE_COLUMNS)
    assert source.calls == 3  # 2 + 2 + 1
    first = api.requests[0].url.params
    assert first["symbols"] == "AAPL"
    assert first["start"] == "2024-01-01T00:00:00Z"
    assert first["end"] == "2024-02-01T00:00:00Z"
    assert first["limit"] == "2"
    assert first["include_content"] == "false"
    assert "page_token" not in first
    assert api.requests[1].url.params["page_token"] == "2"
    assert "content" not in df.columns


def test_timestamps_are_utc_and_offsets_converted() -> None:
    api = MockNewsApi(
        [
            article(1, "2024-01-05T09:30:00-05:00", ["AAPL"], updated_at="2024-01-06T10:00:00Z"),
            article(2, "2024-01-05T15:00:00Z", ["aapl", "MSFT", "AAPL"]),
        ]
    )
    df = make_source(api).fetch_news(["AAPL"], START, END)
    assert str(df["created_at"].dtype) == "datetime64[ns, UTC]"
    assert df.loc[0, "created_at"] == pd.Timestamp("2024-01-05T14:30:00Z")
    assert df.loc[0, "updated_at"] == pd.Timestamp("2024-01-06T10:00:00Z")
    assert df.loc[1, "symbols"] == ["AAPL", "MSFT"]  # upper-cased, deduplicated, sorted


def test_end_is_exclusive_and_start_inclusive() -> None:
    api = MockNewsApi(
        [
            article(1, "2024-01-01T00:00:00Z", ["AAPL"]),
            article(2, "2024-02-01T00:00:00Z", ["AAPL"]),  # the API's end is inclusive; ours is not
        ]
    )
    df = make_source(api).fetch_news(["AAPL"], START, END)
    assert list(df["id"]) == [1]


def test_duplicates_within_a_response_are_dropped() -> None:
    a = article(7, "2024-01-03T12:00:00Z", ["AAPL"])
    api = MockNewsApi([a, dict(a)])
    df = make_source(api, page_limit=1).fetch_news(["AAPL"], START, END)
    assert list(df["id"]) == [7]


def test_empty_inputs_make_no_calls() -> None:
    api = MockNewsApi([])
    source = make_source(api)
    assert source.fetch_news([], START, END).empty
    assert source.fetch_news(["AAPL"], END, START).empty
    assert source.calls == 0
    assert source.fetch_news(["AAPL"], START, END).empty
    assert source.calls == 1


def test_missing_optional_fields() -> None:
    df = normalize_articles([{"id": "3", "created_at": "2024-01-02T00:00:00Z"}])
    row = df.iloc[0]
    assert row["id"] == 3
    assert row["updated_at"] == row["created_at"]
    assert row["symbols"] == []
    assert row["headline"] == ""
    assert row["author"] == ""
    assert normalize_articles([]).empty
    assert list(empty_articles().columns) == list(ARTICLE_COLUMNS)


def test_retries_rate_limit_then_succeeds() -> None:
    api = MockNewsApi([article(1, "2024-01-02T00:00:00Z", ["AAPL"])])
    api.fail_with = [429, 500]
    df = make_source(api).fetch_news(["AAPL"], START, END)
    assert list(df["id"]) == [1]
    assert len(api.requests) == 3


def test_auth_failure_is_a_source_error_without_the_secret() -> None:
    api = MockNewsApi([])
    api.fail_with = [403]
    with pytest.raises(SourceError) as err:
        make_source(api).fetch_news(["AAPL"], START, END)
    assert "sk-test-value-123" not in str(err.value)


def test_page_limit_bounds() -> None:
    api = MockNewsApi([])
    with pytest.raises(ValueError, match="page_limit"):
        make_source(api, page_limit=51)
    with pytest.raises(ValueError, match="page_limit"):
        make_source(api, page_limit=0)
