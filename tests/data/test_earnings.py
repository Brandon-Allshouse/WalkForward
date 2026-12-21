"""Tests for the earnings cache: session mapping, fetch, pagination, resume, as_of truncation, coverage."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pandas as pd
import pytest
from pydantic import ValidationError

from tests.data.mock_api import REPO_ROOT, MockSecApi, filing
from tests.data.sources.test_sec import make_source
from walkforward.data.earnings import (
    FILING_COLUMNS,
    CikOverride,
    EarningsConfig,
    EarningsFetchReport,
    EarningsStore,
    SessionMapper,
    empty_filings,
    fetch_earnings,
    load_earnings_config,
    open_sec_source,
    ticker_coverage,
    to_filings,
    update_ticker_map,
    utc,
    yearly_coverage,
)
from walkforward.data.sources.sec import earnings_rows

MAPPER = SessionMapper()
NOW = datetime(2024, 3, 15, 12, tzinfo=UTC)
AAPL, MSFT, OLD = "0000320193", "0000789019", "0000000042"


def companies() -> dict[str, Any]:
    return {
        AAPL: (
            "Apple Inc.",
            ["AAPL"],
            [
                filing("a-3", "8-K", "2024-02-01", "2024-02-01T21:30:30.000Z"),  # 16:30 ET Thu -> Fri
                filing("a-x", "8-K", "2024-01-10", "2024-01-10T21:00:00.000Z", "5.02"),  # not earnings
                filing("a-4", "8-K/A", "2024-02-05", "2024-02-05T14:00:00.000Z", "2.02"),  # 09:00 ET
            ],
            [
                [filing("a-2", "8-K", "2023-11-02", "2023-11-02T20:30:32.000Z")],  # 16:30 EDT
                [
                    filing("a-1", "8-K", "2004-07-14", "2004-07-14T20:29:34.000Z", "12,7"),  # legacy item 12
                    filing(
                        "a-0", "8-K", "1999-09-07", "1999-09-07T04:00:00.000Z", "2"
                    ),  # pre-2.02, not earnings
                ],
            ],
        ),
        MSFT: (
            "MICROSOFT CORP",
            ["MSFT"],
            [filing("m-1", "8-K", "2024-01-30", "2024-01-30T21:03:00.000Z")],
            [],
        ),
    }


def run(store: EarningsStore, api: MockSecApi, now: datetime = NOW, **kw: Any) -> EarningsFetchReport:
    return fetch_earnings(
        store, make_source(api), kw.pop("tickers", ["AAPL", "MSFT"]), now=lambda: now, mapper=MAPPER, **kw
    )


# ---------------------------------------------------------------- config
def test_repo_config_loads_and_is_conservative() -> None:
    cfg = load_earnings_config(REPO_ROOT / "configs" / "earnings.yaml")
    assert cfg.requests_per_second <= 10
    assert cfg.contact_email is None  # never ship anyone's address
    assert "@" not in cfg.user_agent
    assert cfg.full_user_agent == cfg.user_agent


def test_config_validation() -> None:
    cfg = EarningsConfig(contact_email=" me@example.org ")
    assert cfg.full_user_agent.endswith(" me@example.org")
    assert EarningsConfig(contact_email="  ").contact_email is None
    with pytest.raises(ValidationError, match="e-mail"):
        EarningsConfig(contact_email="not an email")
    with pytest.raises(ValidationError):
        EarningsConfig(requests_per_second=11)
    o = CikOverride(ticker="twtr", cik=1418091, valid_to=date(2022, 10, 27))
    assert (o.ticker, o.cik) == ("TWTR", "0001418091")
    with pytest.raises(ValidationError, match="before"):
        CikOverride(ticker="X", cik=1, valid_from=date(2020, 1, 2), valid_to=date(2020, 1, 1))


def test_open_sec_source_uses_configured_agent() -> None:
    api = MockSecApi(companies())
    src = open_sec_source(EarningsConfig(contact_email="me@example.org"), transport=httpx.MockTransport(api))
    assert src.bulk_tickers
    src.submissions(AAPL)
    assert api.requests[0].headers["User-Agent"].endswith("me@example.org")
    src.http.close()


def test_utc_refuses_naive() -> None:
    with pytest.raises(ValueError, match="no timezone"):
        utc(datetime(2024, 1, 1))
    assert utc("2024-01-01T00:00:00-05:00") == pd.Timestamp("2024-01-01T05:00:00Z")


# ---------------------------------------------------------------- tradable session
@pytest.mark.parametrize(
    ("et", "session", "timing"),
    [
        ("2024-01-31 09:29:59", date(2024, 1, 31), "pre_open"),  # before the open: same session
        ("2024-01-31 09:30:00", date(2024, 2, 1), "intraday"),  # at the open: too late for it
        ("2024-01-31 12:00:00", date(2024, 2, 1), "intraday"),
        ("2024-01-31 16:00:00", date(2024, 2, 1), "post_close"),
        ("2024-01-31 16:05:00", date(2024, 2, 1), "post_close"),
        ("2024-01-31 06:00:00", date(2024, 1, 31), "pre_open"),
        ("2024-02-02 17:00:00", date(2024, 2, 5), "post_close"),  # Friday evening -> Monday
        ("2024-02-03 10:00:00", date(2024, 2, 5), "non_session"),  # Saturday
        ("2024-03-29 08:00:00", date(2024, 4, 1), "non_session"),  # Good Friday (holiday)
        ("2024-12-31 18:00:00", date(2025, 1, 2), "post_close"),  # New Year's Day closed
        ("2024-11-29 13:30:00", date(2024, 12, 2), "post_close"),  # half day closes 13:00
        ("2024-07-03 16:30:00", date(2024, 7, 5), "post_close"),  # skips July 4th
    ],
)
def test_tradable_session(et: str, session: date, timing: str) -> None:
    at = pd.Timestamp(et, tz="America/New_York").tz_convert("UTC")
    assert MAPPER.tradable_session(at) == session
    assert MAPPER.timing(at) == timing


def test_tradable_session_across_dst() -> None:
    # 13:45 UTC is 09:45 EDT in summer (after the open) but 08:45 EST in winter (before it).
    assert MAPPER.tradable_session(pd.Timestamp("2024-07-01T13:45Z")) == date(2024, 7, 2)
    assert MAPPER.tradable_session(pd.Timestamp("2024-01-08T13:45Z")) == date(2024, 1, 8)
    # Outside the calendar range there is no session.
    assert MAPPER.tradable_session(pd.Timestamp("1999-12-31T12:00Z")) is None
    assert MAPPER.tradable_session(pd.Timestamp("2041-01-01T12:00Z")) is None


def test_to_filings_handles_date_only_stamps() -> None:
    row = filing("d-1", "8-K", "2003-05-01", "2003-05-01T04:00:00.000Z", "12")
    row["reportDate"] = ""  # old filings often have no period
    raw = earnings_rows({k: [v] for k, v in row.items()})
    df = to_filings(raw, "42", MAPPER, pd.Timestamp(NOW))
    r = df.iloc[0]
    assert r["cik"] == OLD
    assert r["report_date"] is None
    assert not r["acceptance_time_known"]  # midnight ET: a date, not a time
    # Available at the end of the filing date, so it trades the next session, never the same morning.
    assert r["available_at"] == pd.Timestamp("2003-05-01 23:59:59", tz="America/New_York")
    assert r["tradable_session"] == date(2003, 5, 2)
    assert r["timing"] == "post_close"
    assert to_filings(raw.iloc[:0], "42", MAPPER, pd.Timestamp(NOW)).empty


def test_to_filings_without_acceptance_uses_filing_date() -> None:
    raw = earnings_rows({k: [v] for k, v in filing("e-1", "8-K", "2024-01-31", "").items()})
    r = to_filings(raw, "42", MAPPER, pd.Timestamp(NOW)).iloc[0]
    assert not r["acceptance_time_known"]
    assert r["tradable_session"] == date(2024, 2, 1)


# ---------------------------------------------------------------- fetch
def test_fetch_follows_older_pages_and_filters_items(tmp_path: Path) -> None:
    store = EarningsStore(tmp_path / "earn")
    api = MockSecApi(companies())
    lines: list[str] = []
    report = run(store, api, progress=lines.append)
    assert (report.tickers, report.resolved, report.ciks, report.pages) == (2, 2, 2, 2)
    assert report.filings == report.new_filings == 5
    assert report.calls == 2 + 2 + 2  # two searches, two main indexes, two older pages
    df = store.filings()
    assert list(df.columns) == list(FILING_COLUMNS)
    assert sorted(df["accession"]) == ["a-1", "a-2", "a-3", "a-4", "m-1"]
    a = df.set_index("accession")
    assert a.loc["a-1", "item_basis"] == "12"
    assert a.loc["a-3", "tradable_session"] == date(2024, 2, 2)  # Thu 16:30 ET -> Fri
    assert a.loc["a-2", "tradable_session"] == date(2023, 11, 3)
    assert a.loc["a-4", "tradable_session"] == date(2024, 2, 5)  # 09:00 ET -> same session
    assert a.loc["a-4", "timing"] == "pre_open"
    assert a.loc["a-3", "acceptance_at"] == pd.Timestamp("2024-02-01T21:30:30Z")
    assert (df["first_seen_at"] == pd.Timestamp(NOW)).all()
    assert any("Apple Inc.: 4 earnings filings (4 new)" in line for line in lines)
    manifest = store.manifest()["ciks"][AAPL]
    assert manifest["first_filing"] == "1999-09-07"
    assert manifest["last_filing"] == "2024-02-05"
    assert len(manifest["pages"]) == 2


def test_fetch_resumes_and_is_incremental(tmp_path: Path) -> None:
    store = EarningsStore(tmp_path / "earn")
    api = MockSecApi(companies())
    run(store, api)
    n = len(api.requests)
    # Within refresh_after: nothing is fetched again.
    again = run(store, api, now=NOW + timedelta(hours=1))
    assert (again.ciks, again.skipped_ciks, again.calls) == (0, 2, 0)
    assert len(api.requests) == n
    # Later: only the main indexes are re-read (older pages are unchanged); a new filing lands.
    api.companies[MSFT][2].append(filing("m-2", "8-K", "2024-04-25", "2024-04-25T20:05:00.000Z"))
    later = NOW + timedelta(days=60)
    third = run(store, api, now=later)
    assert (third.ciks, third.pages, third.new_filings) == (2, 0, 1)
    df = store.filings().set_index("accession")
    assert df.loc["m-2", "first_seen_at"] == pd.Timestamp(later)
    assert df.loc["m-1", "first_seen_at"] == pd.Timestamp(NOW)  # earliest sighting kept
    # --refresh re-reads every page and re-looks-up tickers, without duplicating rows.
    fourth = run(store, api, now=later, refresh=True)
    assert fourth.pages == 2
    assert fourth.new_filings == 0
    assert len(store.filings()) == 6


def test_interrupted_fetch_resumes_where_it_stopped(tmp_path: Path) -> None:
    store = EarningsStore(tmp_path / "earn")
    api = MockSecApi(companies())
    # MSFT's index fails hard after AAPL is stored (CIKs are fetched in order).
    calls = {"n": 0}

    def flaky(req: httpx.Request) -> httpx.Response:
        if req.url.path == f"/submissions/CIK{MSFT}.json" and calls["n"] == 0:
            calls["n"] += 1
            return httpx.Response(400)
        return api(req)

    from walkforward.data.sources.base import SourceError

    src = make_source(flaky)  # type: ignore[arg-type]
    with pytest.raises(SourceError):
        fetch_earnings(store, src, ["AAPL", "MSFT"], now=lambda: NOW, mapper=MAPPER)
    assert set(store.filings()["cik"]) == {AAPL}
    report = run(store, api, now=NOW + timedelta(minutes=5))
    assert (report.ciks, report.skipped_ciks, report.new_filings) == (1, 1, 1)


def test_page_listed_but_missing_is_retried_next_run(tmp_path: Path) -> None:
    store = EarningsStore(tmp_path / "earn")
    api = MockSecApi(companies())

    def drop_page_2(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("-submissions-002.json"):
            return httpx.Response(404)
        return api(req)

    fetch_earnings(store, make_source(drop_page_2), ["AAPL"], now=lambda: NOW, mapper=MAPPER)  # type: ignore[arg-type]
    assert "a-1" not in set(store.filings()["accession"])
    assert len(store.manifest()["ciks"][AAPL]["pages"]) == 1
    report = run(store, api, now=NOW + timedelta(days=1), tickers=["AAPL"])
    assert report.pages == 1
    assert report.new_filings == 1


def test_missing_cik_and_unresolved_tickers(tmp_path: Path) -> None:
    store = EarningsStore(tmp_path / "earn")
    api = MockSecApi(companies())
    overrides = [CikOverride(ticker="GONE", cik=OLD, note="Gone Corp")]
    report = run(store, api, tickers=["AAPL", "TWTR", "GONE"], overrides=overrides)
    assert report.unresolved == ["TWTR"]
    assert report.missing_ciks == [OLD]
    assert store.manifest()["unresolved"] == {"TWTR": "2024-03-15T12:00:00Z"}
    with pytest.raises(ValueError, match="no tickers"):
        run(store, api, tickers=[])


def test_ticker_map_overrides_and_refresh(tmp_path: Path) -> None:
    store = EarningsStore(tmp_path / "earn")
    api = MockSecApi(companies())
    src = make_source(api)
    now = pd.Timestamp(NOW)
    full, missing = update_ticker_map(store, src, ["AAPL", "X"], [], now=now)
    assert missing == ["X"]
    assert full["ticker"].tolist() == ["AAPL"]
    n = len(api.requests)
    # Cached lookups aren't repeated; an override replaces a lookup and maps the unknown ticker.
    o = [CikOverride(ticker="X", cik=MSFT, valid_to=date(2020, 1, 1)), CikOverride(ticker="AAPL", cik=OLD)]
    full, missing = update_ticker_map(store, src, ["AAPL", "X"], o, now=now)
    assert missing == []
    assert len(api.requests) == n
    assert set(zip(full["ticker"], full["cik"], full["source"], strict=True)) == {
        ("AAPL", OLD, "override"),
        ("X", MSFT, "override"),
    }
    assert store.manifest()["unresolved"] == {}
    # Dropping the override from the config brings back the lookup.
    full, _ = update_ticker_map(store, src, ["AAPL"], [], now=now)
    assert set(zip(full["ticker"], full["cik"], strict=True)) == {("AAPL", AAPL)}
    full, _ = update_ticker_map(store, src, ["AAPL"], [], now=now, refresh=True)
    assert len(api.requests) == n + 2


# ---------------------------------------------------------------- read (point in time)
def test_read_as_of_truncates_and_never_sees_the_future(tmp_path: Path) -> None:
    store = EarningsStore(tmp_path / "earn")
    run(store, MockSecApi(companies()))
    everything = store.read(pd.Timestamp("2100-01-01", tz="UTC"))
    for cut in everything["available_at"]:
        part = store.read(cut)
        assert (part["available_at"] <= cut).all()
        expected = everything[everything["available_at"] <= cut].reset_index(drop=True)
        pd.testing.assert_frame_equal(part, expected)
    # One second before Apple's 2024-02-01 filing was accepted, it isn't known.
    before = store.read(pd.Timestamp("2024-02-01T21:30:29Z"), tickers=["aapl"])
    assert "a-3" not in set(before["accession"])
    at = store.read(pd.Timestamp("2024-02-01T21:30:30Z"), tickers=["AAPL"])
    assert at["accession"].iloc[-1] == "a-3"
    window = store.read(pd.Timestamp("2024-12-31", tz="UTC"), start=pd.Timestamp("2024-01-01", tz="UTC"))
    assert sorted(window["accession"]) == ["a-3", "a-4", "m-1"]
    with pytest.raises(ValueError, match="no timezone"):
        store.read(datetime(2024, 1, 1))


def test_read_strict_requires_first_seen(tmp_path: Path) -> None:
    store = EarningsStore(tmp_path / "earn")
    run(store, MockSecApi(companies()))
    assert store.read(pd.Timestamp("2024-03-01", tz="UTC"), strict=True).empty  # fetched 2024-03-15
    assert len(store.read(pd.Timestamp(NOW), strict=True)) == 5


def test_read_joins_tickers_with_validity_windows(tmp_path: Path) -> None:
    store = EarningsStore(tmp_path / "earn")
    overrides = [
        CikOverride(ticker="AAPL", cik=AAPL, valid_to=date(2023, 12, 31)),
        CikOverride(ticker="NEWCO", cik=AAPL, valid_from=date(2024, 1, 1)),
        CikOverride(ticker="AAPL2", cik=AAPL),  # a second share class: every filing twice
    ]
    run(store, MockSecApi(companies()), tickers=["AAPL", "NEWCO", "AAPL2"], overrides=overrides)
    df = store.read(pd.Timestamp("2100-01-01", tz="UTC"))
    by = df.groupby("ticker")["accession"].apply(sorted).to_dict()
    assert by == {"AAPL": ["a-1", "a-2"], "AAPL2": ["a-1", "a-2", "a-3", "a-4"], "NEWCO": ["a-3", "a-4"]}
    assert list(df.columns) == ["ticker", *FILING_COLUMNS]


def test_store_round_trip_and_empty_reads(tmp_path: Path) -> None:
    store = EarningsStore(tmp_path / "earn")
    assert store.filings().empty
    assert store.tickers().empty
    assert store.manifest() == {"ciks": {}, "unresolved": {}}
    assert store.write_filings(empty_filings()) == 0
    assert store.read(pd.Timestamp(NOW)).empty
    run(store, MockSecApi(companies()))
    df = store.filings()
    again = EarningsStore(tmp_path / "earn").filings()
    pd.testing.assert_frame_equal(df, again)
    assert isinstance(df["tradable_session"].iloc[0], date)
    assert str(df["acceptance_at"].dtype) == "datetime64[ns, UTC]"


# ---------------------------------------------------------------- coverage
def test_coverage(tmp_path: Path) -> None:
    store = EarningsStore(tmp_path / "earn")
    assert yearly_coverage(store).empty
    run(store, MockSecApi(companies()), tickers=["AAPL", "MSFT", "TWTR"])
    years = yearly_coverage(store).set_index("year")
    assert years.loc[2024, "filings"] == 3
    assert years.loc[2024, "companies"] == 2
    assert years.loc[2024, "amendments"] == 1
    assert years.loc[2004, "time_known"] == 1
    per = ticker_coverage(store)
    assert per["ticker"].tolist() == ["AAPL", "MSFT", "TWTR"]
    assert per["filings"].tolist() == [4, 1, 0]
    assert per.iloc[2]["cik"] == ""
    assert ticker_coverage(store, ["msft"])["filings"].tolist() == [1]
