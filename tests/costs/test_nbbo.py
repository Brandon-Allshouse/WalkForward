"""Sampled full-market spreads: moments, last quotes over pages, summaries by hand, files, failures."""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pandas as pd
import pytest

from tests.costs.test_cli import system_for
from tests.data.mock_api import SECRETS
from walkforward.config import SystemConfig
from walkforward.costs import nbbo
from walkforward.costs.quotes import SUMMARY_COLUMNS, load_spreads, symbol_spreads
from walkforward.data.calendar import MarketCalendar
from walkforward.data.ratelimit import RetryableError
from walkforward.data.sources.alpaca import AlpacaHttp
from walkforward.data.sources.base import SourceError

CAL = MarketCalendar()
DAY = date(2027, 1, 5)
HALF_DAY = date(2026, 11, 27)
EVENING = datetime(2027, 1, 6, 2, 30, tzinfo=UTC)  # 21:30 ET on 2027-01-05


def quote(bid: float, ask: float) -> dict[str, Any]:
    return {"t": "2027-01-05T14:33:45.5Z", "bp": bid, "ap": ask}


class QuoteApi:
    """`/v2/stocks/quotes`: `pages` for every moment, or an HTTP status."""

    def __init__(self, *pages: dict[str, list[dict[str, Any]] | None]) -> None:
        self.pages = pages
        self.status = 200
        self.requests: list[httpx.Request] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.requests.append(req)
        if self.status != 200:
            return httpx.Response(self.status)
        k = int(req.url.params.get("page_token") or 0)
        token = str(k + 1) if k + 1 < len(self.pages) else None
        return httpx.Response(200, json={"quotes": self.pages[k], "next_page_token": token})


def system_with(tmp_path: Path, **changes: Any) -> SystemConfig:
    s = system_for(tmp_path, 5)
    cc = s.cost_calibration.model_copy(update={"sip_calls_per_minute": 200, **changes})
    data = s.data.model_copy(update={"max_retries": 0})
    return s.model_copy(update={"cost_calibration": cc, "data": data})


def client(system: SystemConfig, api: QuoteApi) -> AlpacaHttp:
    return nbbo.open_http(system, SECRETS, transport=httpx.MockTransport(api))


def test_moments_stand_in_the_middle_of_equal_parts() -> None:
    got = nbbo.moments(*CAL.open_close(DAY), 30, 4)
    assert len(got) == 52  # 13 half hours
    assert [(b, t.strftime("%H:%M:%S")) for b, t in got[:5]] == [
        (0, "14:33:45"), (0, "14:41:15"), (0, "14:48:45"), (0, "14:56:15"), (30, "15:03:45"),
    ]  # fmt: skip
    assert got[-1][0] == 360
    assert got[-1][1].strftime("%H:%M:%S") == "20:56:15"


def test_moments_end_at_an_early_close() -> None:
    open_, close = CAL.open_close(HALF_DAY)
    got = nbbo.moments(open_, close, 30, 4)
    assert len(got) == 28  # 09:30 to 13:00
    assert max(t for _, t in got) < close
    # A last bucket cut short by the close: 210 minutes in buckets of 60 leave one of 30
    last = [t for b, t in nbbo.moments(open_, close, 60, 2) if b == 180]
    assert [(close - t).total_seconds() / 60 for t in last] == [22.5, 7.5]


def test_the_last_quote_over_all_pages_counts(tmp_path: Path) -> None:
    api = QuoteApi(
        {"AAA": [quote(1, 2), quote(3, 4)], "BBB": [quote(5, 6)]}, {"BBB": [quote(7, 8)], "CCC": []}
    )
    http = client(system_with(tmp_path), api)
    start = pd.Timestamp("2027-01-05 14:33:45", tz="UTC")
    got = nbbo.last_quotes(http, ["AAA", "BBB", "CCC"], start, 1)
    assert {s: q["bp"] for s, q in got.items()} == {"AAA": 3, "BBB": 7}
    assert len(api.requests) == 2
    p = api.requests[0].url.params
    assert (p["symbols"], p["feed"], p["limit"], p["sort"]) == ("AAA,BBB,CCC", "sip", "10000", "asc")
    assert (p["start"], p["end"]) == ("2027-01-05T14:33:45Z", "2027-01-05T14:33:46Z")
    assert nbbo.last_quotes(client(system_with(tmp_path), QuoteApi({})), ["AAA"], start, 1) == {}


def test_half_spread_by_hand() -> None:
    assert nbbo.half_spread_bps(quote(99.99, 100.01), 50) == pytest.approx(1.0)
    for bad in (quote(0, 100), quote(100, 0), quote(100, 100), quote(100.01, 100), {"bp": None}):
        assert np.isnan(nbbo.half_spread_bps(bad, 50))
    assert np.isnan(nbbo.half_spread_bps(quote(99, 101), 50))  # 100 bps: a thin book


def test_sample_session_by_hand(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    system = system_with(tmp_path)
    answers = iter(
        [
            {"AAA": quote(99.99, 100.01), "BBB": quote(0, 10)},  # AAA 1 bps
            {"AAA": quote(99.97, 100.03)},  # 3 bps
            {"AAA": quote(100, 100)},  # locked: doesn't count
            {},
        ]
        + [{}] * 48
    )
    monkeypatch.setattr(nbbo, "last_quotes", lambda *a: next(answers))
    df = nbbo.sample_session(client(system, QuoteApi()), ["AAA", "BBB"], DAY, CAL, system.cost_calibration)
    assert list(df.columns) == SUMMARY_COLUMNS
    a, b = df.to_dict("records")
    assert (a["session"], a["symbol"], a["bucket"], a["quoted_share"]) == (DAY, "AAA", 0, 0.5)
    assert a["half_spread_bps"] == pytest.approx(2.0)
    assert a["half_spread_p90_bps"] == pytest.approx(2.8)
    assert (b["symbol"], b["quoted_share"]) == ("BBB", 0.0)
    assert np.isnan(b["half_spread_bps"])


def test_streamed_symbols_are_the_collectors(tmp_path: Path) -> None:
    system = system_with(tmp_path)
    assert nbbo.streamed_symbols(system, DAY) == list(system.universe.core)
    path = tmp_path / "data" / "universe" / "universe.parquet"
    path.parent.mkdir(parents=True)
    names = [f"S{i:02d}" for i in range(20)]
    pd.DataFrame({"effective_date": date(2027, 1, 4), "symbol": names, "rank": range(1, 21)}).to_parquet(path)
    assert nbbo.streamed_symbols(system, DAY) == [*system.universe.core, *names[:15]]  # 30 in all


def test_sample_recent_writes_each_closed_session_once(tmp_path: Path) -> None:
    system = system_with(tmp_path)
    api = QuoteApi({"SPY": [quote(99.99, 100.01)]})
    folder = system.cost_calibration.sip_spreads_dir
    line = nbbo.sample_recent(system, client(system, api), CAL, EVENING)
    # Four days back from Tuesday: Friday 2027-01-01 is a holiday
    assert sorted(p.name for p in folder.iterdir()) == ["2027-01-04.parquet", "2027-01-05.parquet"]
    assert line.startswith("spreads (SIP): 2027-01-05 1 symbols, 52 API calls, no quotes: ")
    assert "; 2027-01-04 1 symbols" in line
    assert symbol_spreads(load_spreads(folder)).to_dict() == {"SPY": pytest.approx(1.0)}
    assert not system.cost_calibration.spreads_dir.exists()  # never among the IEX summaries
    before = len(api.requests)
    assert nbbo.sample_recent(system, client(system, api), CAL, EVENING) == "spreads (SIP): nothing new"
    assert len(api.requests) == before


def test_a_session_is_sampled_once_its_quotes_are_free(tmp_path: Path) -> None:
    system = system_with(tmp_path, sip_catch_up_days=0)
    api = QuoteApi({"SPY": [quote(99.99, 100.01)]})
    early = datetime(2027, 1, 5, 21, 10, tzinfo=UTC)  # ten minutes after the close
    assert nbbo.sample_recent(system, client(system, api), CAL, early).endswith("nothing new")
    assert api.requests == []


def test_failures_raise_and_write_nothing(tmp_path: Path) -> None:
    system = system_with(tmp_path)
    folder = system.cost_calibration.sip_spreads_dir
    with pytest.raises(SourceError, match="no usable SIP quotes for 2027-01-05"):
        nbbo.sample_recent(system, client(system, QuoteApi({})), CAL, EVENING)
    api = QuoteApi({"SPY": [quote(99.99, 100.01)]})
    api.status = 500
    with pytest.raises(RetryableError, match="HTTP 500"):
        nbbo.sample_recent(system, client(system, api), CAL, EVENING)
    assert not folder.exists()


def test_the_call_limit_is_the_configured_one(tmp_path: Path) -> None:
    http = nbbo.open_http(system_for(tmp_path, 5), SECRETS)
    assert http._limiter.per_minute == 60
    http.close()
