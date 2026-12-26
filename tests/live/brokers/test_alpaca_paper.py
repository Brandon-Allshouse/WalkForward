"""Alpaca paper adapter against a mocked HTTP transport (no network)."""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest

from walkforward.engine.orders import Side
from walkforward.live.brokers.alpaca_paper import AlpacaPaperBroker, format_price, parse_order
from walkforward.live.brokers.base import (
    BrokerRejectedError,
    BrokerTimeoutError,
    BrokerUnavailableError,
    DuplicateOrderError,
    LiveOrderKind,
    LiveTif,
    OrderRequest,
    OrderState,
)
from walkforward.live.guards import ModeGuardError


def order_json(**over: Any) -> dict[str, Any]:
    base = {
        "id": "b-1",
        "client_order_id": "c-1",
        "symbol": "AAPL",
        "side": "buy",
        "qty": "10",
        "status": "accepted",
        "filled_qty": "0",
        "filled_avg_price": None,
        "limit_price": "101.5",
        "submitted_at": "2027-01-04T14:20:00.123Z",
        "updated_at": None,
    }
    return {**base, **over}


Handler = Callable[[httpx.Request], httpx.Response]


def broker(handler: Handler) -> AlpacaPaperBroker:
    return AlpacaPaperBroker("key", "secret", transport=httpx.MockTransport(handler), sleep=lambda _: None)


REQ = OrderRequest("c-1", "AAPL", Side.BUY, 10, LiveOrderKind.LIMIT, LiveTif.OPG, 101.5)


def test_refuses_live_endpoint() -> None:
    with pytest.raises(ModeGuardError):
        AlpacaPaperBroker("k", "s", base_url="https://api.alpaca.markets")


def test_submit_sends_order_and_headers() -> None:
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(200, json=order_json())

    b = broker(handler)
    order = b.submit(REQ)
    assert order.state is OrderState.ACCEPTED
    assert order.limit_price == 101.5
    body = json.loads(seen[0].content)
    assert body == {
        "symbol": "AAPL",
        "qty": "10",
        "side": "buy",
        "type": "limit",
        "time_in_force": "opg",
        "client_order_id": "c-1",
        "limit_price": "101.50",
    }
    assert seen[0].headers["APCA-API-KEY-ID"] == "key"
    assert b.calls == 1
    b.close()


def test_submit_market_order_has_no_limit() -> None:
    seen: list[dict[str, Any]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(json.loads(req.content))
        return httpx.Response(200, json=order_json(limit_price=None))

    broker(handler).submit(OrderRequest("c-2", "SPY", Side.SELL, 3, LiveOrderKind.MARKET, LiveTif.DAY))
    assert "limit_price" not in seen[0]


@pytest.mark.parametrize(
    ("response", "error"),
    [
        (httpx.Response(429), BrokerUnavailableError),
        (httpx.Response(503), BrokerTimeoutError),
        (httpx.Response(422, text='{"message":"client_order_id must be unique"}'), DuplicateOrderError),
        (httpx.Response(403, text='{"message":"insufficient buying power"}'), BrokerRejectedError),
        (httpx.Response(401), BrokerRejectedError),
    ],
)
def test_submit_errors(response: httpx.Response, error: type[Exception]) -> None:
    with pytest.raises(error):
        broker(lambda _: response).submit(REQ)


@pytest.mark.parametrize(
    ("quantity", "text"), [(10, "10"), (212.0, "212"), (12.3456789, "12.3456789"), (0.00001, "0.00001")]
)
def test_quantity_is_sent_in_full(quantity: float, text: str) -> None:
    seen: list[dict[str, Any]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(json.loads(req.content))
        return httpx.Response(200, json=order_json())

    broker(handler).submit(replace(REQ, quantity=quantity))
    assert seen[0]["qty"] == text


def test_a_quantity_of_nothing_is_not_sent() -> None:
    b = broker(lambda _: httpx.Response(200, json=order_json()))
    with pytest.raises(BrokerRejectedError, match="billionth"):
        b.submit(replace(REQ, quantity=5e-10))
    assert b.calls == 0


def test_a_refusal_shows_alpacas_words_but_never_a_key() -> None:
    def error(status: int, text: str) -> str:
        b = AlpacaPaperBroker(
            "PKTEST1", "s3cr3t", transport=httpx.MockTransport(lambda _: httpx.Response(status, text=text))
        )
        with pytest.raises(BrokerRejectedError) as caught:
            b.submit(REQ)
        return str(caught.value)

    wash = error(403, '{"code":40310000,"message":"potential wash trade detected"}')
    assert "potential wash trade detected" in wash
    assert "keys" not in wash
    assert "perhaps wrong paper keys" in error(403, '{"message":"forbidden."}')
    assert "check the paper keys" in error(401, "")
    for status in (400, 401, 403):
        said = error(status, '{"code":1,"message":"account PA3X9KQ72LMN is PATTERN restricted, PAA"}')
        if status != 401:
            assert "account *** is PATTERN restricted, PAA" in said
        assert "PA3X" not in said
        said = error(status, "x" * 294 + " PA3X9KQ72LMN")
        assert "PA3" not in said
        said = error(status, "x" * 295 + " PKTEST1 and s3cr3t")  # the cut must not leave a part of a key
        assert "PKT" not in said
        assert "s3c" not in said


def test_submit_network_errors() -> None:
    def timeout(req: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=req)

    def refused(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=req)

    with pytest.raises(BrokerTimeoutError):
        broker(timeout).submit(REQ)
    with pytest.raises(BrokerUnavailableError):
        broker(refused).submit(REQ)


def test_get_order_found_and_missing() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        assert req.url.path == "/v2/orders:by_client_order_id"
        if req.url.params["client_order_id"] == "c-1":
            return httpx.Response(
                200, json=order_json(status="partially_filled", filled_qty="4", filled_avg_price="101.2")
            )
        return httpx.Response(404, json={"message": "not found"})

    b = broker(handler)
    o = b.get_order("c-1")
    assert o is not None
    assert o.state is OrderState.PARTIALLY_FILLED
    assert o.filled_quantity == 4
    assert o.filled_avg_price == 101.2
    assert b.get_order("nope") is None


def test_reads_retry_then_give_up() -> None:
    calls = {"n": 0}

    def flaky(req: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(500) if calls["n"] < 3 else httpx.Response(200, json=[])

    assert broker(flaky).open_orders() == []

    def down(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=req)

    with pytest.raises(BrokerUnavailableError):
        broker(down).positions()


def test_cancel_paths() -> None:
    deleted: list[str] = []
    statuses = {"c-open": "accepted", "c-done": "filled", "c-race": "new"}

    def handler(req: httpx.Request) -> httpx.Response:
        if req.method == "GET":
            cid = req.url.params["client_order_id"]
            if cid not in statuses:
                return httpx.Response(404)
            return httpx.Response(
                200, json=order_json(id=f"b-{cid}", client_order_id=cid, status=statuses[cid])
            )
        deleted.append(req.url.path)
        return httpx.Response(422 if "race" in req.url.path else 204)

    b = broker(handler)
    b.cancel("c-open")
    b.cancel("c-done")  # already terminal: no DELETE
    b.cancel("c-missing")
    b.cancel("c-race")  # filled between lookup and cancel: fine
    assert deleted == ["/v2/orders/b-c-open", "/v2/orders/b-c-race"]

    def failing(req: httpx.Request) -> httpx.Response:
        if req.method == "GET":
            return httpx.Response(200, json=order_json())
        return httpx.Response(500)

    with pytest.raises(BrokerTimeoutError):
        broker(failing).cancel("c-1")

    def dropped(req: httpx.Request) -> httpx.Response:
        if req.method == "GET":
            return httpx.Response(200, json=order_json())
        raise httpx.ReadTimeout("x", request=req)

    with pytest.raises(BrokerTimeoutError):
        broker(dropped).cancel("c-1")


def test_account_positions_clock_assets() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        path = req.url.path
        if path == "/v2/account":
            return httpx.Response(
                200,
                json={
                    "equity": "100500.5",
                    "cash": "50000",
                    "buying_power": "100000",
                    "last_equity": "100000",
                    "trading_blocked": False,
                    "account_blocked": False,
                },
            )
        if path == "/v2/positions":
            return httpx.Response(
                200, json=[{"symbol": "AAPL", "qty": "10", "avg_entry_price": "100", "market_value": "1010",
                            "lastday_price": "100.5"}]
            )  # fmt: skip
        if path == "/v2/clock":
            return httpx.Response(200, json={"timestamp": "2027-01-04T09:30:00.5-05:00", "is_open": True})
        if path == "/v2/assets/AAPL":
            return httpx.Response(200, json={"tradable": True, "status": "active", "fractionable": True})
        return httpx.Response(404)

    b = broker(handler)
    acct = b.account()
    assert acct.equity == 100500.5
    assert not acct.trading_blocked
    pos = b.positions()["AAPL"]
    assert pos.quantity == 10
    assert pos.market_value == 1010
    assert pos.last_close == 100.5
    clock = b.clock()
    assert clock.is_open
    assert clock.timestamp.utcoffset() is not None
    assert b.asset("AAPL").tradable
    gone = b.asset("ZZZZ")
    assert not gone.tradable
    assert not gone.active


def test_parse_order_states() -> None:
    assert (
        parse_order(order_json(status="pending_cancel", filled_qty="2")).state is OrderState.PARTIALLY_FILLED
    )
    assert parse_order(order_json(status="done_for_day")).state is OrderState.ACCEPTED
    assert parse_order(order_json(status="canceled")).state is OrderState.CANCELLED
    assert parse_order(order_json(status="expired")).state is OrderState.EXPIRED
    assert parse_order(order_json(status="rejected")).state is OrderState.REJECTED


def test_a_rare_or_unknown_status_ends_nothing() -> None:
    """Stopped: a trade is guaranteed and still to come. Suspended: can't trade now, not called final."""
    for status, trouble in (("stopped", ""), ("suspended", "suspended"), ("mystery", "'mystery'")):
        untouched = parse_order(order_json(status=status))
        assert untouched.state is OrderState.ACCEPTED
        assert parse_order(order_json(status=status, filled_qty="2")).state is OrderState.PARTIALLY_FILLED
        assert trouble in untouched.trouble
        assert bool(untouched.trouble) == bool(trouble)


def test_an_order_in_dollars_has_no_number_of_shares() -> None:
    order = order_json(status="new", qty=None, notional="500")
    assert parse_order(order).quantity == math.inf
    assert parse_order(order | {"status": "partially_filled", "filled_qty": "2"}).quantity == math.inf
    assert parse_order(order | {"status": "filled", "filled_qty": "3.5"}).quantity == 3.5


def test_parse_order_fill_time() -> None:
    filled = parse_order(order_json(status="filled", filled_at="2027-01-04T14:30:01.234567Z"))
    assert filled.filled_at == datetime(2027, 1, 4, 14, 30, 1, 234567, tzinfo=UTC)
    assert parse_order(order_json(filled_at=None)).filled_at is None


def test_format_price() -> None:
    assert format_price(101.456) == "101.46"
    assert format_price(0.51234) == "0.5123"


def test_submit_stop_order() -> None:
    seen: list[dict[str, Any]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(json.loads(req.content))
        return httpx.Response(200, json=order_json(limit_price=None))

    req = OrderRequest("c-3", "SPY", Side.SELL, 3, LiveOrderKind.STOP, LiveTif.DAY, stop_price=99.123)
    broker(handler).submit(req)
    assert seen[0]["type"] == "stop"
    assert seen[0]["stop_price"] == "99.12"
