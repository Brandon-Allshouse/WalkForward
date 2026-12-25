"""Tests for the Alpaca REST client, with a mocked HTTP transport (no network)."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
import pandas as pd
import pytest

from walkforward.data.bars import Feed, Timeframe
from walkforward.data.ratelimit import RateLimiter, RetryableError
from walkforward.data.sources.alpaca import (
    AlpacaActionSource,
    AlpacaBarSource,
    AlpacaHttp,
    fetch_assets,
)
from walkforward.data.sources.base import ActionKind, SourceError

Handler = Callable[[httpx.Request], httpx.Response]


def make_http(handler: Handler, retries: int = 2) -> tuple[AlpacaHttp, list[float]]:
    sleeps: list[float] = []
    http = AlpacaHttp(
        "KEY",
        "sk-test-value-123",
        limiter=RateLimiter(1000),
        retries=retries,
        transport=httpx.MockTransport(handler),
        sleep=sleeps.append,
    )
    return http, sleeps


def bar(t: str, c: float) -> dict[str, Any]:
    return {"t": t, "o": c, "h": c + 1, "l": c - 1, "c": c, "v": 100, "n": 5, "vw": c}


NOW = datetime(2024, 3, 1, tzinfo=UTC)


def test_bars_paginate_parse_and_send_auth_headers() -> None:
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        if "page_token" not in req.url.params:
            return httpx.Response(
                200, json={"bars": {"SPY": [bar("2024-01-02T05:00:00Z", 470)]}, "next_page_token": "p2"}
            )
        return httpx.Response(
            200,
            json={
                "bars": {
                    "SPY": [bar("2024-01-03T05:00:00Z", 468)],
                    "QQQ": [bar("2024-01-02T05:00:00Z", 400)],
                },
                "next_page_token": None,
            },
        )

    http, _ = make_http(handler)
    src = AlpacaBarSource(http, Feed.SIP, now=lambda: NOW)
    df = src.fetch_bars(
        ["SPY", "QQQ"],
        datetime(2024, 1, 2, 5, tzinfo=UTC),
        datetime(2024, 1, 4, 5, tzinfo=UTC),
        Timeframe.DAY1,
    )
    assert len(df) == 3
    assert src.calls == 2
    p = seen[0].url.params
    assert p["symbols"] == "SPY,QQQ"
    assert p["adjustment"] == "raw"
    assert p["feed"] == "sip"
    assert p["timeframe"] == "1Day"
    assert p["start"] == "2024-01-02T05:00:00Z"
    assert seen[0].headers["APCA-API-KEY-ID"] == "KEY"
    assert seen[1].url.params["page_token"] == "p2"
    spy = df.xs("SPY", level="symbol")
    assert spy["close"].tolist() == [470.0, 468.0]
    assert spy["trade_count"].tolist() == [5.0, 5.0]


def test_bars_end_is_exclusive() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json={"bars": {"SPY": [bar("2024-01-02T05:00:00Z", 1), bar("2024-01-03T05:00:00Z", 2)]}}
        )

    http, _ = make_http(handler)
    df = AlpacaBarSource(http, Feed.IEX).fetch_bars(
        ["SPY"], datetime(2024, 1, 2, 5, tzinfo=UTC), datetime(2024, 1, 3, 5, tzinfo=UTC), Timeframe.DAY1
    )
    assert df["close"].tolist() == [1.0]


def test_sip_end_clamped_to_delay_and_empty_cases() -> None:
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(200, json={"bars": None})

    http, _ = make_http(handler)
    now = datetime(2024, 1, 2, 15, 0, tzinfo=UTC)
    src = AlpacaBarSource(http, Feed.SIP, sip_delay=timedelta(minutes=16), now=lambda: now)
    out = src.fetch_bars(
        ["SPY"], datetime(2024, 1, 2, 14, tzinfo=UTC), datetime(2024, 1, 3, tzinfo=UTC), Timeframe.MIN1
    )
    assert out.empty
    assert seen[0].url.params["end"] == "2024-01-02T14:44:00Z"
    # Whole window inside the delay: no request at all.
    assert src.fetch_bars(
        ["SPY"], datetime(2024, 1, 2, 14, 50, tzinfo=UTC), datetime(2024, 1, 3, tzinfo=UTC), Timeframe.MIN1
    ).empty
    assert src.fetch_bars([], NOW, NOW, Timeframe.MIN1).empty
    assert len(seen) == 1


def test_retries_429_and_5xx_then_succeeds() -> None:
    responses = iter(
        [
            httpx.Response(429, headers={"Retry-After": "3"}),
            httpx.Response(503),
            httpx.Response(200, json={"ok": True}),
        ]
    )
    http, sleeps = make_http(lambda r: next(responses))
    assert http.get("https://x/y", {}) == {"ok": True}
    assert sleeps == [3.0, 2.0]
    assert http.calls == 3


def test_network_errors_are_retried_then_raised() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=req)

    http, sleeps = make_http(handler, retries=1)
    with pytest.raises(RetryableError, match="network"):
        http.get("https://x/y", {})
    assert len(sleeps) == 1


@pytest.mark.parametrize(
    ("status", "match"), [(401, "ALPACA_API_KEY"), (403, "ALPACA_API_KEY"), (422, "HTTP 422")]
)
def test_client_errors_raise_without_retry(status: int, match: str) -> None:
    http, sleeps = make_http(lambda r: httpx.Response(status, text="nope"))
    with pytest.raises(SourceError, match=match) as exc:
        http.get("https://x/y", {})
    assert "sk-test-value-123" not in str(exc.value)
    assert sleeps == []


def test_corporate_actions_parsing() -> None:
    payload = {
        "corporate_actions": {
            "forward_splits": [
                {"id": "1", "symbol": "AAPL", "new_rate": 4, "old_rate": 1, "ex_date": "2020-08-31"}
            ],
            "reverse_splits": [
                {"id": "2", "symbol": "GE", "new_rate": 1, "old_rate": 8, "ex_date": "2021-08-02"}
            ],
            "stock_dividends": [  # as Alpaca files them: new shares per old share
                {"id": "3", "symbol": "XYZ", "rate": 1.05, "ex_date": "2021-01-04"},
                {"id": "8", "symbol": "NVDA", "rate": 0.05, "ex_date": "2021-01-04"},
            ],
            "unit_splits": [  # an acquisition's exchange ratio, filed under the acquirer: no price change
                {"id": "7", "symbol": "XYZ", "new_rate": 2.2005, "old_rate": 1, "ex_date": "2023-02-11"}
            ],
            "cash_dividends": [
                {
                    "id": "4",
                    "symbol": "AAPL",
                    "rate": 0.205,
                    "ex_date": "2020-11-06",
                    "special": True,
                    "foreign": False,
                }
            ],
            "spin_offs": [
                {
                    "id": "5",
                    "source_symbol": "GE",
                    "new_symbol": "GEHC",
                    "source_rate": 1,
                    "new_rate": 0.333,
                    "ex_date": "2023-01-04",
                }
            ],
            "cash_mergers": [
                {
                    "id": "6",
                    "acquirer_symbol": "NVDA",
                    "acquiree_symbol": "MLNX",
                    "rate": 125,
                    "effective_date": "2020-04-27",
                }
            ],
        },
        "next_page_token": None,
    }
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(200, json=payload)

    http, _ = make_http(handler)
    src = AlpacaActionSource(http, back_days=10, ahead_days=1100)
    df = src.fetch_actions(["AAPL", "GE", "XYZ", "NVDA"], date(2016, 1, 1), date(2024, 1, 1))
    assert seen[0].url.params["start"] == "2015-12-22"  # process dates: 10 days before the first ex-date
    assert seen[0].url.params["end"] == "2027-01-05"  # ... and 1,100 days after the last
    rows = {(r.symbol, r.kind): r for r in df.itertuples()}
    assert rows[("AAPL", ActionKind.SPLIT.value)].ratio == 4.0
    assert rows[("GE", ActionKind.SPLIT.value)].ratio == pytest.approx(0.125)
    assert rows[("XYZ", ActionKind.SPLIT.value)].ratio == pytest.approx(1.05)
    assert rows[("NVDA", ActionKind.SPLIT.value)].ratio == pytest.approx(1.05)
    unit = rows[("XYZ", ActionKind.OTHER.value)]  # flagged, never price-adjusted
    assert (unit.ex_date, unit.detail) == (date(2023, 2, 11), "unit_splits")
    div = rows[("AAPL", ActionKind.DIVIDEND.value)]
    assert div.amount == pytest.approx(0.205)
    assert "special" in str(div.detail)
    assert rows[("GE", ActionKind.SPINOFF.value)].ex_date == date(2023, 1, 4)
    assert rows[("NVDA", ActionKind.OTHER.value)].ex_date == date(2020, 4, 27)
    assert ("MLNX", ActionKind.OTHER.value) not in rows  # not requested
    assert src.calls == 1


def test_corporate_actions_filter_dates_and_empty() -> None:
    payload = {
        "corporate_actions": {
            "cash_dividends": [{"id": "1", "symbol": "A", "rate": 1, "ex_date": "2015-06-01"}]
        }
    }
    http, _ = make_http(lambda r: httpx.Response(200, json=payload))
    src = AlpacaActionSource(http, back_days=10, ahead_days=1100)
    assert src.fetch_actions(["A"], date(2016, 1, 1), date(2017, 1, 1)).empty
    assert src.fetch_actions([], date(2016, 1, 1), date(2017, 1, 1)).empty
    http2, _ = make_http(lambda r: httpx.Response(200, json={"corporate_actions": {}}))
    assert (
        AlpacaActionSource(http2, back_days=10, ahead_days=1100)
        .fetch_actions(["A"], date(2016, 1, 1), date(2017, 1, 1))
        .empty
    )


def test_actions_come_by_ex_date_although_alpaca_filters_by_process_date() -> None:
    """The answers of 2026-12-25: SPY's dividend of 12-18 is processed when it is paid, on 01-29. Asking for
    12-18 to 12-24 alone returned nothing, and asking for 01-29 later returned a row that was then dropped."""
    listed = [
        ("spy", "SPY", "2026-12-18", "2027-01-29"),
        ("early", "KO", "2026-12-18", "2026-12-15"),
        ("before", "KO", "2026-12-17", "2027-01-29"),
        ("ahead", "MU", "2026-12-28", "2027-01-13"),  # its ex-date is still to come: not part of the answer
    ]

    def handler(req: httpx.Request) -> httpx.Response:
        p = req.url.params
        rows = [
            {"id": i, "symbol": s, "rate": 1.0, "ex_date": ex, "process_date": done}
            for i, s, ex, done in listed
            if p["start"] <= done <= p["end"]
        ]
        return httpx.Response(200, json={"corporate_actions": {"cash_dividends": rows}})

    def ask(back: int, ahead: int) -> list[str]:
        source = AlpacaActionSource(make_http(handler)[0], back_days=back, ahead_days=ahead)
        return sorted(source.fetch_actions(["SPY", "KO", "MU"], date(2026, 12, 18), date(2026, 12, 24))["id"])

    assert ask(0, 0) == []  # as before 2026-12-25
    assert ask(10, 1100) == ["early", "spy"]


@pytest.mark.parametrize(
    ("kind", "item", "missing"),
    [
        ("cash_dividends", {"symbol": "A", "rate": None}, "of A has no rate"),
        ("stock_dividends", {"symbol": "A"}, "of A has no rate"),
        ("forward_splits", {"symbol": "A", "new_rate": 2}, "of A has no old_rate"),
        ("reverse_splits", {"new_symbol": "A", "new_rate": 1, "old_rate": 0}, "of A has no old_rate"),
    ],
)
def test_only_an_unfinished_entry_with_a_wanted_ex_date_matters(
    kind: str, item: dict[str, Any], missing: str
) -> None:
    whole = {"id": "ok", "symbol": "A", "ex_date": "2026-12-22", "rate": 0.5}
    answer: dict[str, list[dict[str, Any]]] = {
        "cash_dividends": [whole],
        "other": [{"id": "no-date", "symbol": "A"}],
    }
    answer.setdefault(kind, []).append({"id": "x1", "ex_date": "2027-03-01", **item})
    http, _ = make_http(lambda _: httpx.Response(200, json={"corporate_actions": answer}))
    src = AlpacaActionSource(http, back_days=10, ahead_days=1100)
    got = src.fetch_actions(["A"], date(2026, 12, 1), date(2026, 12, 25))
    assert got["id"].tolist() == ["ok"]
    with pytest.raises(SourceError, match=f"entry x1 {missing}"):
        src.fetch_actions(["A"], date(2026, 12, 1), date(2027, 3, 1))


@pytest.mark.parametrize(
    ("kind", "item"),
    [
        ("cash_dividends", {"symbol": None, "rate": 1.0}),
        ("spin_offs", {"source_symbol": None, "new_symbol": "B"}),
        ("forward_splits", {"new_rate": 2, "old_rate": 1}),
    ],
)
def test_an_entry_without_a_symbol_is_left_out_with_a_warning(
    kind: str, item: dict[str, Any], caplog: pytest.LogCaptureFixture
) -> None:
    answer = {kind: [{"id": "x1", "ex_date": "2026-12-22", **item}]}
    http, _ = make_http(lambda _: httpx.Response(200, json={"corporate_actions": answer}))
    src = AlpacaActionSource(http, back_days=10, ahead_days=1100)
    assert src.fetch_actions(["A", "B"], date(2026, 12, 1), date(2026, 12, 25)).empty
    assert f"{kind} entry x1 has no symbol" in caplog.text


def test_an_answer_that_cant_be_decoded_is_asked_for_again() -> None:
    answers = [
        httpx.Response(200, headers={"Content-Encoding": "gzip"}, stream=httpx.ByteStream(b"not gzip")),
        httpx.Response(200, json={"fine": 1}),
    ]
    http, waits = make_http(lambda _: answers.pop(0))
    assert http.get("https://x.test/a", {}) == {"fine": 1}
    assert len(waits) == 1


def test_fetch_assets() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        assert req.url.params["status"] == "inactive"
        assert req.url.host == "paper-api.alpaca.markets"
        return httpx.Response(
            200,
            content=json.dumps(
                [
                    {
                        "symbol": "TWTR",
                        "name": "Twitter Inc",
                        "exchange": "NYSE",
                        "status": "inactive",
                        "tradable": False,
                    }
                ]
            ),
        )

    http, _ = make_http(handler)
    df = fetch_assets(http, "inactive")
    assert df.to_dict("records") == [
        {"symbol": "TWTR", "name": "Twitter Inc", "exchange": "NYSE", "status": "inactive", "tradable": False}
    ]


def test_close() -> None:
    http, _ = make_http(lambda r: httpx.Response(200, json={}))
    http.close()
    assert isinstance(pd.Timestamp(NOW), pd.Timestamp)


def test_a_hurried_copy_has_its_own_patience() -> None:
    timeouts: list[object] = []

    def handler(req: httpx.Request) -> httpx.Response:
        timeouts.append(req.extensions["timeout"]["read"])
        return httpx.Response(503)

    http, sleeps = make_http(handler)
    steps: list[int] = []
    http.progress = lambda: steps.append(1)
    quick = http.hurried(timeout=4.0, going=lambda: len(timeouts) < 3)
    with pytest.raises(TimeoutError):
        quick.get("https://x.test/a", {})
    assert (timeouts, quick.calls, http.calls) == ([4.0] * 3, 3, 0)
    with pytest.raises(RetryableError):
        http.get("https://x.test/a", {})
    assert timeouts[3:] == [60.0] * 3  # unchanged
    assert steps == []
    assert len(sleeps) == 5
