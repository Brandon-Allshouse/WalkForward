"""Tests for the SEC EDGAR source: parsing, item filter, acceptance times, lookups (mocked HTTP only)."""

from __future__ import annotations

from datetime import date

import httpx
import pandas as pd
import pytest

from tests.data.mock_api import Company, MockSecApi, filing
from walkforward.data.ratelimit import IntervalLimiter
from walkforward.data.sources.base import SourceError
from walkforward.data.sources.sec import (
    SecEdgarSource,
    SecHttp,
    cik10,
    earnings_rows,
    is_earnings_filing,
    page_dates,
    page_frame,
    parse_acceptance,
    resolve_ciks,
    sec_ticker,
    strip_tickers,
)

AAPL = "0000320193"
BRK = "0001067983"
COMPANIES: dict[str, Company] = {
    AAPL: ("Apple Inc.", ["AAPL"], [filing("a-1", "8-K", "2024-10-31", "2024-10-31T20:30:25.000Z")], []),
    BRK: ("BERKSHIRE HATHAWAY INC", ["BRK-A", "BRK-B"], [], []),
}


def make_source(api: MockSecApi, *, bulk: bool = False, retries: int = 2) -> SecEdgarSource:
    http = SecHttp(
        "test-agent/1.0",
        limiter=IntervalLimiter(1000),
        retries=retries,
        transport=httpx.MockTransport(api),
        sleep=lambda _: None,
    )
    return SecEdgarSource(http, bulk_tickers=bulk)


def test_cik_and_ticker_spelling() -> None:
    assert cik10(320193) == AAPL
    assert cik10(" 0000320193 ") == AAPL
    with pytest.raises(ValueError, match="invalid CIK"):
        cik10(0)
    assert sec_ticker("brk.b") == "BRK-B"
    assert sec_ticker("BF/B") == "BF-B"
    assert sec_ticker("GOOGL") == "GOOGL"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        # The submissions JSON is real UTC: Apple's 16:30 ET release in EDT and in EST.
        ("2024-10-31T20:30:25.000Z", "2024-10-31T20:30:25+00:00"),
        ("2025-01-30T21:30:23.000Z", "2025-01-30T21:30:23+00:00"),
        ("2024-10-31T16:30:25-04:00", "2024-10-31T20:30:25+00:00"),
        # EDGAR header format and offset-less ISO are Eastern: EDT is UTC-4, EST is UTC-5.
        ("20241031163025", "2024-10-31T20:30:25+00:00"),
        ("20250130163023", "2025-01-30T21:30:23+00:00"),
        ("2024-07-01T09:00:00", "2024-07-01T13:00:00+00:00"),
        # DST starts 2024-03-10 02:00 ET: 01:59 is EST, 03:00 is EDT; 02:30 doesn't exist -> shifted to 03:00.
        ("20240310015900", "2024-03-10T06:59:00+00:00"),
        ("20240310030000", "2024-03-10T07:00:00+00:00"),
        ("20240310023000", "2024-03-10T07:00:00+00:00"),
        # DST ends 2024-11-03 02:00 ET: 01:30 happens twice; the later (EST) reading is taken.
        ("20241103013000", "2024-11-03T06:30:00+00:00"),
    ],
)
def test_parse_acceptance(raw: str, expected: str) -> None:
    assert parse_acceptance(raw) == pd.Timestamp(expected)
    assert str(parse_acceptance(raw).tz) == "UTC"


def test_parse_acceptance_rejects_empty() -> None:
    with pytest.raises(ValueError, match="empty"):
        parse_acceptance(" ")


def test_item_filter() -> None:
    d = date(2020, 1, 1)
    assert is_earnings_filing("8-K", "2.02,9.01", d) == "2.02"
    assert is_earnings_filing("8-K/A", "2.02", d) == "2.02"
    assert is_earnings_filing("8-K", "5.02,9.01", d) is None
    assert is_earnings_filing("8-K", "2.020", d) is None  # exact item, not a prefix
    assert is_earnings_filing("10-Q", "2.02", d) is None
    assert is_earnings_filing("8-K", "", d) is None
    # Item 12 was results of operations only before the 2004-08-23 renumbering.
    assert is_earnings_filing("8-K", "12,7", date(2004, 7, 14)) == "12"
    assert is_earnings_filing("8-K", "12", date(2004, 8, 23)) is None


def test_earnings_rows_and_page_frame() -> None:
    rows = [
        filing("x-1", "8-K", "2024-01-25", "2024-01-25T21:05:00.000Z", "2.02,9.01"),
        filing("x-2", "8-K", "2024-02-01", "2024-02-01T21:05:00.000Z", "5.02"),
        filing("x-3", "10-K", "2024-02-02", "2024-02-02T21:05:00.000Z", ""),
        filing("x-4", "8-K/A", "2024-02-03", "2024-02-03T21:05:00.000Z", "2.02"),
    ]
    page = {k: [r[k] for r in rows] for k in rows[0]}
    df = earnings_rows(page)
    assert df["accession"].tolist() == ["x-1", "x-4"]
    assert df["item_basis"].tolist() == ["2.02", "2.02"]
    assert page_dates(page) == ("2024-01-25", "2024-02-03")
    assert page_dates({}) == (None, None)
    assert earnings_rows({}).empty
    # A page without reportDate still parses; a column of the wrong length is refused.
    del page["reportDate"]
    assert page_frame(page)["report_date"].tolist() == ["", "", "", ""]
    page["items"] = ["2.02"]
    with pytest.raises(SourceError, match="malformed"):
        page_frame(page)


def test_submissions_and_pages() -> None:
    older = [[filing("o-1", "8-K", "2010-01-20", "2010-01-20T21:00:00.000Z")]]
    api = MockSecApi({AAPL: ("Apple Inc.", ["AAPL"], [], older)})
    src = make_source(api)
    main = src.submissions("320193")
    assert main is not None
    assert main["filings"]["files"][0]["name"] == f"CIK{AAPL}-submissions-001.json"
    page = src.submissions_page(f"CIK{AAPL}-submissions-001.json")
    assert page is not None
    assert page["accessionNumber"] == ["o-1"]
    assert src.submissions("999") is None  # 404: no such CIK
    assert src.calls == 3
    with pytest.raises(SourceError, match="unexpected"):
        src.submissions_page("../../etc/passwd")
    ua = api.requests[0].headers["User-Agent"]
    assert ua == "test-agent/1.0"


def test_http_retries_then_gives_clear_errors() -> None:
    api = MockSecApi(COMPANIES)
    api.fail_with = [429, 503]
    src = make_source(api)
    assert src.submissions(AAPL) is not None  # two retries, then success
    api.fail_with = [403]
    with pytest.raises(SourceError, match="contact_email"):
        src.submissions(AAPL)
    api.fail_with = [400]
    with pytest.raises(SourceError, match="HTTP 400"):
        src.submissions(AAPL)


def test_http_network_errors_are_retried() -> None:
    calls = {"n": 0}

    def flaky(req: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            raise httpx.ConnectError("down", request=req)
        return httpx.Response(200, json={"ok": True})

    http = SecHttp(
        "ua", limiter=IntervalLimiter(1000), transport=httpx.MockTransport(flaky), sleep=lambda _: None
    )
    assert http.get_json("https://data.sec.gov/x") == {"ok": True}
    assert http.calls == 2
    http.close()


def test_http_needs_user_agent() -> None:
    with pytest.raises(ValueError, match="User-Agent"):
        SecHttp(" ", limiter=IntervalLimiter(1))


def test_search_matches_exact_ticker_with_share_classes() -> None:
    api = MockSecApi(COMPANIES)
    src = make_source(api)
    assert src.search_ticker("BRK.B") == (BRK, "BERKSHIRE HATHAWAY INC")
    assert api.requests[-1].url.params["keysTyped"] == "BRK-B"
    assert src.search_ticker("AAPL") == (AAPL, "Apple Inc.")
    assert src.search_ticker("AAP") is None  # a substring hit is not an exact ticker
    assert src.search_ticker("TWTR") is None


def test_resolve_ciks_bulk_then_search_fallback() -> None:
    api = MockSecApi(COMPANIES)
    lines: list[str] = []
    out = resolve_ciks(make_source(api, bulk=True), ["aapl", "BRK.B", "TWTR"], lines.append)
    # company_tickers.json lists the first ticker per company here, so BRK.B comes from the search.
    assert out == {
        "AAPL": (AAPL, "Apple Inc.", "company_tickers"),
        "BRK.B": (BRK, "BERKSHIRE HATHAWAY INC", "search"),
    }
    assert lines == ["TWTR: not found on EDGAR (delisted or renamed? add it to cik_overrides)"]


def test_resolve_ciks_survives_a_refused_bulk_file() -> None:
    api = MockSecApi(COMPANIES, bulk_status=403)
    out = resolve_ciks(make_source(api, bulk=True), ["AAPL"])
    assert out == {"AAPL": (AAPL, "Apple Inc.", "search")}
    # Without a contact e-mail the bulk file is never asked for.
    api2 = MockSecApi(COMPANIES)
    resolve_ciks(make_source(api2, bulk=False), ["AAPL"])
    assert "/files/company_tickers.json" not in api2.paths()
    assert resolve_ciks(make_source(api2, bulk=True), []) == {}


def test_search_retries_backend_errors_then_gives_up() -> None:
    api = MockSecApi(COMPANIES)
    answers: list[object] = [{"errorType": "ConnectionError"}, {"errorType": "ConnectionError"}]

    def flaky(req: httpx.Request) -> httpx.Response:
        if req.url.host == "efts.sec.gov" and answers:
            return httpx.Response(200, json=answers.pop(0))
        return api(req)

    src = make_source(flaky, retries=2)  # type: ignore[arg-type]
    assert src.search_ticker("AAPL") == (AAPL, "Apple Inc.")  # third try answers
    answers.extend([{"errorType": "x"}, ["not", "an", "object"], {"errorType": "x"}])
    with pytest.raises(SourceError, match="search failed for AAPL"):
        src.search_ticker("AAPL")
    # In a lookup batch the ticker is reported and left unresolved; the others still resolve.
    answers.extend([{"errorType": "x"}] * 3)
    lines: list[str] = []
    assert resolve_ciks(src, ["AAPL", "BRK.B"], lines.append) == {
        "BRK.B": (BRK, "BERKSHIRE HATHAWAY INC", "search")
    }
    assert lines[0].startswith("AAPL: EDGAR company search failed")
    # A refusal (403) is a configuration problem, not a transient one: it stops the lookup.
    api.fail_with = [403]
    with pytest.raises(SourceError, match="contact_email"):
        resolve_ciks(src, ["AAPL"])


def test_search_companies_and_full_text() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        q = request.url.params
        if q.get("keysTyped") == "abacus":
            hit = {"_id": "7", "_source": {"entity": "Abacus Co (ABC, ABC-WT) (CIK 0000000007)"}}
            return httpx.Response(200, json={"hits": {"hits": [hit]}})
        assert (q["forms"], q["startdt"], q["enddt"]) == ("8-K", "2016-01-01", "2016-12-31")
        buckets = [
            {"key": "Zeta Inc (CIK 0000000009)", "doc_count": 4},
            {"key": "Abacus Co (ABC) (CIK 0000000007)", "doc_count": 3},
            {"key": "ABACUS CO (CIK 0000000007)", "doc_count": 2},  # the same company, spelled differently
            {"key": "no number", "doc_count": 99},
        ]
        return httpx.Response(
            200, json={"hits": {"hits": []}, "aggregations": {"entity_filter": {"buckets": buckets}}}
        )

    source = SecEdgarSource(
        SecHttp("agent", limiter=IntervalLimiter(1000), transport=httpx.MockTransport(handler)),
        bulk_tickers=False,
    )
    assert source.search_companies("abacus") == [("0000000007", "Abacus Co")]
    found = source.full_text('"NYSE: ABC"', forms="8-K", start=date(2016, 1, 1), end=date(2016, 12, 31))
    assert [(e.cik, e.name, e.count) for e in found] == [
        ("0000000007", "Abacus Co", 5),
        ("0000000009", "Zeta Inc", 4),
    ]


def test_strip_tickers() -> None:
    assert strip_tickers("Abacus Co (ABC, ABC-WT) (CIK 0000000007)") == "Abacus Co"
    assert strip_tickers("Abacus Co /DE/") == "Abacus Co /DE/"
