"""Tests for the news cache: fetch, resume, dedupe, the as_of (point-in-time) filter, coverage."""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx
import pandas as pd
import pytest

from tests.data.mock_api import REPO_ROOT, SECRETS, MockNewsApi, article
from tests.data.sources.test_news import make_source
from walkforward.data.news import (
    STORE_COLUMNS,
    NewsConfig,
    NewsFetchReport,
    NewsStore,
    fetch_news,
    load_news_config,
    month_key,
    monthly_coverage,
    months_between,
    next_month_start,
    open_news_source,
    symbol_coverage,
    utc,
)
from walkforward.data.sources.news import normalize_articles

NOW = datetime(2024, 3, 15, 12, tzinfo=UTC)

ARTICLES = [
    article(1, "2024-01-02T13:00:00Z", ["AAPL"]),
    article(2, "2024-01-31T23:59:59Z", ["AAPL", "MSFT"]),  # in both symbol batches
    article(3, "2024-02-01T00:00:00Z", ["MSFT"]),  # first second of February
    article(4, "2024-02-10T15:00:00Z", ["TSLA"]),
    article(5, "2024-03-14T20:00:00Z", ["AAPL"]),
    article(6, "2024-03-20T20:00:00Z", ["AAPL"]),  # after NOW: not published yet
]


def run(store: NewsStore, api: MockNewsApi, now: datetime = NOW, **kw: Any) -> NewsFetchReport:
    return fetch_news(
        store,
        make_source(api, page_limit=2),
        ["AAPL", "MSFT", "TSLA"],
        date(2024, 1, 15),
        date(2024, 3, 31),
        symbols_per_request=1,
        now=lambda: now,
        **kw,
    )


def test_fetch_writes_months_dedupes_and_marks(tmp_path: Path) -> None:
    store = NewsStore(tmp_path / "news")
    api = MockNewsApi(ARTICLES)
    lines: list[str] = []
    report = run(store, api, progress=lines.append)
    assert store.months() == ["2024-01", "2024-02", "2024-03"]
    jan = store.read_month("2024-01")
    assert list(jan["id"]) == [1, 2]  # article 2 came back for AAPL and MSFT: stored once
    assert jan.loc[1, "symbols"] == ["AAPL", "MSFT"]
    assert list(jan.columns) == list(STORE_COLUMNS)
    assert (jan["first_seen_at"] == pd.Timestamp(NOW)).all()
    assert list(store.read_month("2024-02")["id"]) == [3, 4]
    assert list(store.read_month("2024-03")["id"]) == [5]  # 6 is after now
    assert report.months == 3
    assert report.requests == 9
    assert report.articles == 6
    assert report.new_articles == 5
    assert len(lines) == 3
    assert lines[0].startswith("2024-01: 3 symbols")
    # months start on their first day even if `start` is mid-month (article 1 is 2024-01-02)
    assert api.requests[0].url.params["start"] == "2024-01-01T00:00:00Z"
    assert store.fetched_through("2024-01", "AAPL") == pd.Timestamp("2024-02-01T00:00:00Z")
    assert store.fetched_through("2024-03", "AAPL") == pd.Timestamp(NOW)
    assert store.fetched_through("2024-03", "NVDA") is None


def test_rerun_skips_complete_months_and_refetches_the_open_one(tmp_path: Path) -> None:
    store = NewsStore(tmp_path / "news")
    api = MockNewsApi(ARTICLES)
    run(store, api)
    later = datetime(2024, 4, 2, tzinfo=UTC)
    api.requests.clear()
    report = run(store, api, now=later)
    assert report.skipped_months == 2
    assert report.months == 1
    assert {r.url.params["start"][:7] for r in api.requests} == {"2024-03"}
    march = store.read_month("2024-03")
    assert list(march["id"]) == [5, 6]
    seen = dict(zip(march["id"], march["first_seen_at"], strict=True))
    assert seen[5] == pd.Timestamp(NOW)  # kept its first sighting
    assert seen[6] == pd.Timestamp(later)
    api.requests.clear()
    assert run(store, api, now=later).months == 0
    assert api.requests == []
    assert run(store, api, now=later, refresh=True).months == 3


def test_resume_after_interruption(tmp_path: Path) -> None:
    """A failure mid-run keeps the batches already written; the re-run fetches only the rest."""
    store = NewsStore(tmp_path / "news")
    api = MockNewsApi(ARTICLES)
    calls = {"n": 0}
    inner = api.__call__

    def flaky(req: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 4:
            return httpx.Response(400, text="boom")
        return inner(req)

    source = make_source(flaky, page_limit=2)
    with pytest.raises(Exception, match="400"):
        fetch_news(
            store,
            source,
            ["AAPL", "MSFT", "TSLA"],
            date(2024, 1, 1),
            date(2024, 3, 31),
            symbols_per_request=1,
            now=lambda: NOW,
        )
    done = store.manifest()["2024-01"]
    assert set(done) == {"AAPL", "MSFT", "TSLA"}  # January finished before the failure
    assert "2024-02" not in store.manifest()
    api.requests.clear()
    report = run(store, api)
    assert report.skipped_months == 1
    assert {r.url.params["start"][:7] for r in api.requests} == {"2024-02", "2024-03"}


def test_fetch_validates_inputs(tmp_path: Path) -> None:
    store = NewsStore(tmp_path)
    source = make_source(MockNewsApi([]))
    with pytest.raises(ValueError, match="no symbols"):
        fetch_news(store, source, [], date(2024, 1, 1), date(2024, 1, 2), symbols_per_request=1)
    with pytest.raises(ValueError, match="before start"):
        fetch_news(store, source, ["A"], date(2024, 1, 2), date(2024, 1, 1), symbols_per_request=1)
    # a range entirely in the future of `now` makes no requests
    future = fetch_news(
        store, source, ["A"], date(2030, 1, 1), date(2030, 2, 1), symbols_per_request=1, now=lambda: NOW
    )
    assert future.requests == 0
    assert source.calls == 0


def test_empty_months_are_recorded_as_fetched(tmp_path: Path) -> None:
    store = NewsStore(tmp_path)
    api = MockNewsApi([])
    fetch_news(
        store,
        make_source(api),
        ["AAPL"],
        date(2016, 1, 1),
        date(2016, 2, 29),
        symbols_per_request=1,
        now=lambda: NOW,
    )
    assert store.months() == []
    assert set(store.manifest()) == {"2016-01", "2016-02"}
    cov = monthly_coverage(store)
    assert list(cov["articles"]) == [0, 0]


# ---------------------------------------------------------------- point in time
@pytest.fixture
def filled(tmp_path: Path) -> NewsStore:
    store = NewsStore(tmp_path / "news")
    run(store, MockNewsApi(ARTICLES), now=datetime(2024, 4, 1, tzinfo=UTC))
    return store


def test_as_of_never_returns_later_articles(filled: NewsStore) -> None:
    """Truncation test: for every cut, the result is exactly the articles created at or before it."""
    all_rows = filled.read(as_of=pd.Timestamp("2030-01-01", tz="UTC"))
    assert list(all_rows["id"]) == [1, 2, 3, 4, 5, 6]
    for cut in [*all_rows["created_at"], *(all_rows["created_at"] - pd.Timedelta(seconds=1))]:
        got = filled.read(as_of=cut)
        assert (got["created_at"] <= cut).all()
        assert list(got["id"]) == list(all_rows[all_rows["created_at"] <= cut]["id"])
    # inclusive at the exact second, exclusive one second before
    assert filled.read(as_of=pd.Timestamp("2024-02-01T00:00:00Z"))["id"].tolist() == [1, 2, 3]
    assert filled.read(as_of=pd.Timestamp("2024-01-31T23:59:58Z"))["id"].tolist() == [1]


def test_as_of_does_not_open_later_months(filled: NewsStore, monkeypatch: pytest.MonkeyPatch) -> None:
    opened: list[str] = []
    original = filled.read_month

    def spy(month: str) -> pd.DataFrame:
        opened.append(month)
        return original(month)

    monkeypatch.setattr(filled, "read_month", spy)
    filled.read(as_of=pd.Timestamp("2024-01-20", tz="UTC"))
    assert opened == ["2024-01"]


def test_as_of_converts_timezones_and_rejects_naive(filled: NewsStore) -> None:
    # 2024-01-02 08:00 New York = 13:00 UTC: article 1 is known exactly then
    ny = pd.Timestamp("2024-01-02 08:00", tz="America/New_York")
    assert filled.read(as_of=ny)["id"].tolist() == [1]
    assert filled.read(as_of=ny - pd.Timedelta(seconds=1)).empty
    with pytest.raises(ValueError, match="no timezone"):
        filled.read(as_of=datetime(2024, 1, 2))


def test_read_filters_symbols_and_start(filled: NewsStore) -> None:
    as_of = pd.Timestamp("2024-12-31", tz="UTC")
    assert filled.read(as_of, symbols=["msft"])["id"].tolist() == [2, 3]
    assert filled.read(as_of, symbols=["TSLA", "MSFT"])["id"].tolist() == [2, 3, 4]
    assert filled.read(as_of, symbols=["NVDA"]).empty
    assert filled.read(as_of, start=pd.Timestamp("2024-02-01", tz="UTC"))["id"].tolist() == [3, 4, 5, 6]
    assert filled.read(as_of, start=pd.Timestamp("2024-03-01", tz="UTC"))["id"].tolist() == [5, 6]


def test_strict_requires_first_seen(tmp_path: Path) -> None:
    store = NewsStore(tmp_path)
    arts = normalize_articles([article(1, "2024-01-02T13:00:00Z", ["AAPL"])])
    store.write_month("2024-01", arts, seen_at=pd.Timestamp("2024-01-02T13:05:00Z"))
    at = pd.Timestamp("2024-01-02T13:01:00Z")
    assert store.read(at)["id"].tolist() == [1]
    assert store.read(at, strict=True).empty  # published, but not yet fetched by us at 13:01
    assert store.read(pd.Timestamp("2024-01-02T13:05:00Z"), strict=True)["id"].tolist() == [1]


def test_empty_store_reads_empty(tmp_path: Path) -> None:
    store = NewsStore(tmp_path / "missing")
    assert store.months() == []
    assert store.manifest() == {}
    got = store.read(pd.Timestamp("2024-01-01", tz="UTC"))
    assert got.empty
    assert list(got.columns) == list(STORE_COLUMNS)
    assert monthly_coverage(store).empty
    assert symbol_coverage(store).empty


# ---------------------------------------------------------------- store round trip
def test_round_trip_preserves_types(tmp_path: Path) -> None:
    store = NewsStore(tmp_path)
    arts = normalize_articles(
        [article(9, "2024-05-05T05:05:05Z", ["B", "A"], updated_at="2024-05-06T00:00:00Z", headline="Hi")]
    )
    assert store.write_month("2024-05", arts, seen_at=pd.Timestamp("2024-05-07", tz="UTC")) == 1
    back = store.read_month("2024-05")
    assert back.loc[0, "symbols"] == ["A", "B"]
    assert back.loc[0, "headline"] == "Hi"
    for col in ("created_at", "updated_at", "first_seen_at"):
        assert str(back[col].dtype) == "datetime64[ns, UTC]"
    assert back.loc[0, "created_at"] == pd.Timestamp("2024-05-05T05:05:05Z")
    assert not list(tmp_path.glob("*.tmp"))
    # the same id again: newest text wins, first sighting kept, no new row
    again = normalize_articles([article(9, "2024-05-05T05:05:05Z", ["A"], headline="Edited")])
    assert store.write_month("2024-05", again, seen_at=pd.Timestamp("2024-06-01", tz="UTC")) == 0
    back = store.read_month("2024-05")
    assert len(back) == 1
    assert back.loc[0, "headline"] == "Edited"
    assert back.loc[0, "first_seen_at"] == pd.Timestamp("2024-05-07", tz="UTC")
    assert (
        store.write_month("2024-05", normalize_articles([]), seen_at=pd.Timestamp("2024-06-01", tz="UTC"))
        == 0
    )


def test_write_month_rejects_articles_from_other_months(tmp_path: Path) -> None:
    arts = normalize_articles([article(1, "2024-06-01T00:00:00Z", ["A"])])
    with pytest.raises(ValueError, match="outside 2024-05"):
        NewsStore(tmp_path).write_month("2024-05", arts, seen_at=pd.Timestamp("2024-06-02", tz="UTC"))


# ---------------------------------------------------------------- coverage
def test_coverage(filled: NewsStore) -> None:
    months = monthly_coverage(filled)
    assert months["month"].tolist() == ["2024-01", "2024-02", "2024-03"]
    assert months["articles"].tolist() == [2, 2, 2]
    assert months["symbols_fetched"].tolist() == [3, 3, 3]
    assert months.loc[0, "sources"] == "benzinga"
    per = symbol_coverage(filled)
    assert dict(zip(per["symbol"], per["articles"], strict=True)) == {"AAPL": 4, "MSFT": 2, "TSLA": 1}
    assert per.loc[0, "first"] == pd.Timestamp("2024-01-02T13:00:00Z")
    with_gap = symbol_coverage(filled, ["AAPL", "nvda"])
    assert with_gap["symbol"].tolist() == ["AAPL", "NVDA"]
    assert with_gap["articles"].tolist() == [4, 0]


# ---------------------------------------------------------------- helpers and config
def test_month_helpers() -> None:
    assert months_between(date(2023, 11, 30), date(2024, 2, 1)) == [
        "2023-11",
        "2023-12",
        "2024-01",
        "2024-02",
    ]
    assert months_between(date(2024, 2, 1), date(2024, 1, 1)) == []
    assert month_key(pd.Timestamp("2024-12-31T23:59:59Z")) == "2024-12"
    assert next_month_start("2024-12") == pd.Timestamp("2025-01-01", tz="UTC")
    assert utc("2024-01-01T00:00:00-05:00") == pd.Timestamp("2024-01-01T05:00:00Z")


def test_repo_config_loads() -> None:
    cfg = load_news_config(REPO_ROOT / "configs" / "news.yaml")
    assert cfg.store_dir == Path("data/news")
    assert cfg.page_limit == 50
    assert cfg.rate_limit_per_minute <= 200
    with pytest.raises(ValueError, match="page_limit"):
        NewsConfig.model_validate({"page_limit": 100})
    with pytest.raises(ValueError, match="surprise"):
        NewsConfig.model_validate({"surprise": 1})


def test_open_news_source_uses_config() -> None:
    api = MockNewsApi([article(1, "2024-01-02T13:00:00Z", ["AAPL"])])
    cfg = NewsConfig(page_limit=10, rate_limit_per_minute=50)
    source = open_news_source(cfg, SECRETS, transport=httpx.MockTransport(api))
    try:
        df = source.fetch_news(["AAPL"], datetime(2024, 1, 1, tzinfo=UTC), datetime(2024, 2, 1, tzinfo=UTC))
    finally:
        source.http.close()
    assert df["id"].tolist() == [1]
    assert api.requests[0].url.params["limit"] == "10"
    assert api.requests[0].headers["APCA-API-KEY-ID"] == "k"
