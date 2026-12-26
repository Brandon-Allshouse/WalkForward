"""Alpaca paper trading adapter over the trading REST API (SPEC §8.1, §12.2).

Plain httpx, like the data client: every call is rate-limited and has a timeout; reads are retried
with backoff; order submission is never retried here, because a retry after an ambiguous failure
must first look the order up by `client_order_id` (the order manager does that).
The base URL is checked by the mode guard: this adapter cannot point at the live endpoint.
"""

from __future__ import annotations

import logging
import math
import re
from collections.abc import Callable
from datetime import datetime
from typing import Any

import httpx

from walkforward.data.ratelimit import RateLimiter, RetryableError, with_retries
from walkforward.engine.orders import Side
from walkforward.live.brokers.base import (
    Account,
    Asset,
    BrokerClock,
    BrokerOrder,
    BrokerPosition,
    BrokerRejectedError,
    BrokerTimeoutError,
    BrokerUnavailableError,
    DuplicateOrderError,
    LiveOrderKind,
    OrderRequest,
    OrderState,
)
from walkforward.live.fractions import quantity_text
from walkforward.live.guards import Mode, check_endpoint

log = logging.getLogger(__name__)

PAPER_URL = "https://paper-api.alpaca.markets"

# Alpaca order status -> our state. Statuses that end nothing (pending_cancel, pending_replace, calculated,
# done_for_day; stopped: a trade is guaranteed but still to come; suspended: Alpaca doesn't call it final) map
# to None: the order keeps the state it had.
_STATUS: dict[str, OrderState | None] = {
    "pending_new": OrderState.ACCEPTED,
    "new": OrderState.ACCEPTED,
    "accepted": OrderState.ACCEPTED,
    "accepted_for_bidding": OrderState.ACCEPTED,
    "held": OrderState.ACCEPTED,
    "partially_filled": OrderState.PARTIALLY_FILLED,
    "filled": OrderState.FILLED,
    "canceled": OrderState.CANCELLED,
    "replaced": OrderState.CANCELLED,
    "expired": OrderState.EXPIRED,
    "rejected": OrderState.REJECTED,
    "pending_cancel": None,
    "pending_replace": None,
    "calculated": None,
    "done_for_day": None,
    "stopped": None,
    "suspended": None,
}


def _float(value: Any) -> float | None:
    return None if value is None or value == "" else float(value)


def _time(value: Any) -> datetime | None:
    return None if not value else datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def parse_order(item: dict[str, Any]) -> BrokerOrder:
    """Alpaca order JSON -> `BrokerOrder`. An unknown status ends nothing (never guessed): the order stays
    open in our book, with `trouble`. An error here would keep the caller from every other order too."""
    status = str(item["status"])
    trouble = "" if status in _STATUS else f"Alpaca gives it a status we don't know, {status!r}"
    if status == "suspended":
        trouble = "Alpaca has suspended it, so it can't trade now"
    state = _STATUS.get(status)
    filled = _float(item.get("filled_qty")) or 0.0
    quantity = _float(item.get("qty"))
    if quantity is None:  # placed on the website for an amount in dollars: it may close the whole position
        quantity = filled if state is not None and state.is_terminal else math.inf
    if state is None:  # transitional: infer from fills
        state = OrderState.PARTIALLY_FILLED if filled > 0 else OrderState.ACCEPTED
    return BrokerOrder(
        client_order_id=str(item["client_order_id"]),
        broker_id=str(item["id"]),
        symbol=str(item["symbol"]),
        side=Side(str(item["side"])),
        quantity=quantity,
        state=state,
        filled_quantity=filled,
        filled_avg_price=_float(item.get("filled_avg_price")),
        limit_price=_float(item.get("limit_price")),
        submitted_at=_time(item.get("submitted_at")),
        updated_at=_time(item.get("updated_at")),
        detail=status,
        filled_at=_time(item.get("filled_at")),
        trouble=trouble,
    )


KEY_HEADERS = ("APCA-API-KEY-ID", "APCA-API-SECRET-KEY")
ACCOUNT_NUMBER = re.compile(r"\bPA(?=[A-Z0-9]*\d)[A-Z0-9]+\b")  # of a paper account


def format_price(price: float) -> str:
    """Alpaca's price precision: 2 decimals at $1 and above, 4 below."""
    return f"{price:.2f}" if price >= 1 else f"{price:.4f}"


class AlpacaPaperBroker:
    name = "alpaca_paper"

    def __init__(
        self,
        api_key: str,
        secret_key: str,
        *,
        base_url: str = PAPER_URL,
        limiter: RateLimiter | None = None,
        retries: int = 3,
        timeout: float = 15.0,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] | None = None,
    ) -> None:
        self.base_url = check_endpoint(Mode.PAPER, base_url).rstrip("/")
        self._client = httpx.Client(
            base_url=self.base_url,
            headers=dict(zip(KEY_HEADERS, (api_key, secret_key), strict=True)),
            timeout=timeout,
            transport=transport,
        )
        self._limiter = limiter or RateLimiter(190)
        self._retries = retries
        self._sleep = sleep
        self.calls = 0

    def close(self) -> None:
        self._client.close()

    # ---------------------------------------------------------------- HTTP
    def _send(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        self._limiter.acquire()
        self.calls += 1
        return self._client.request(method, path, **kwargs)

    def _read(self, path: str, params: dict[str, Any] | None = None, *, allow_404: bool = False) -> Any:
        """GET with retries on network errors, 429 and 5xx."""

        def attempt() -> Any:
            try:
                resp = self._send("GET", path, params=params)
            except httpx.TransportError as exc:
                raise RetryableError(f"network error: {type(exc).__name__}") from exc
            if resp.status_code == 429 or resp.status_code >= 500:
                raise RetryableError(f"HTTP {resp.status_code}")
            if resp.status_code == 404 and allow_404:
                return None
            self._raise_for(resp)
            return resp.json()

        kwargs: dict[str, Any] = {"retries": self._retries}
        if self._sleep is not None:
            kwargs["sleep"] = self._sleep
        try:
            return with_retries(attempt, **kwargs)
        except RetryableError as exc:
            raise BrokerUnavailableError(f"Alpaca paper {path}: {exc}") from exc

    def _raise_for(self, resp: httpx.Response) -> None:
        if resp.status_code == 401:
            raise BrokerRejectedError(
                f"Alpaca paper rejected the request (HTTP {resp.status_code}): check the paper keys in .env"
            )
        if resp.status_code >= 400:
            text = resp.text
            for name in KEY_HEADERS:  # an answer that repeats our request must not put a key in an alert
                text = text.replace(self._client.headers[name] or "\0", "***")
            text = ACCOUNT_NUMBER.sub("***", text)
            hint = ""
            if resp.status_code == 403 and '"code"' not in text:  # an order's refusal has a code
                hint = " (no reason given: perhaps wrong paper keys in .env)"
            raise BrokerRejectedError(f"Alpaca paper HTTP {resp.status_code}: {text[:300]}{hint}")

    # ---------------------------------------------------------------- Broker interface
    def submit(self, request: OrderRequest) -> BrokerOrder:
        quantity = quantity_text(request.quantity)
        if quantity == "0":
            raise BrokerRejectedError(f"{request.quantity:g} {request.symbol}: under a billionth of a share")
        body: dict[str, Any] = {
            "symbol": request.symbol,
            "qty": quantity,
            "side": request.side.value,
            "type": request.kind.value,
            "time_in_force": request.tif.value,
            "client_order_id": request.client_order_id,
        }
        if request.limit_price is not None and request.kind is LiveOrderKind.LIMIT:
            body["limit_price"] = format_price(request.limit_price)
        if request.stop_price is not None and request.kind is LiveOrderKind.STOP:
            body["stop_price"] = format_price(request.stop_price)
        try:
            resp = self._send("POST", "/v2/orders", json=body)
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:  # never reached the broker
            raise BrokerUnavailableError(f"could not connect: {exc}") from exc
        except httpx.TransportError as exc:  # timeout or dropped connection: outcome unknown
            raise BrokerTimeoutError(f"order {request.client_order_id}: {type(exc).__name__}") from exc
        if resp.status_code == 429:
            raise BrokerUnavailableError("rate limited")
        if resp.status_code >= 500:
            raise BrokerTimeoutError(f"order {request.client_order_id}: HTTP {resp.status_code}")
        if resp.status_code == 422 and "client_order_id" in resp.text:
            raise DuplicateOrderError(f"order {request.client_order_id} already exists")
        self._raise_for(resp)
        return parse_order(resp.json())

    def get_order(self, client_order_id: str) -> BrokerOrder | None:
        item = self._read(
            "/v2/orders:by_client_order_id", {"client_order_id": client_order_id}, allow_404=True
        )
        return None if item is None else parse_order(item)

    def open_orders(self) -> list[BrokerOrder]:
        items = self._read("/v2/orders", {"status": "open", "limit": 500, "direction": "asc"})
        return [parse_order(i) for i in items]

    def cancel(self, client_order_id: str) -> None:
        order = self.get_order(client_order_id)
        if order is None or order.state.is_terminal:
            return
        try:
            resp = self._send("DELETE", f"/v2/orders/{order.broker_id}")
        except httpx.TransportError as exc:
            raise BrokerTimeoutError(f"cancel {client_order_id}: {type(exc).__name__}") from exc
        if resp.status_code == 422:  # already filled or cancelled in the meantime
            return
        if resp.status_code == 429 or resp.status_code >= 500:
            raise BrokerTimeoutError(f"cancel {client_order_id}: HTTP {resp.status_code}")
        self._raise_for(resp)

    def positions(self) -> dict[str, BrokerPosition]:
        out: dict[str, BrokerPosition] = {}
        for p in self._read("/v2/positions"):
            qty = float(p["qty"])
            out[str(p["symbol"])] = BrokerPosition(
                str(p["symbol"]),
                qty,
                float(p["avg_entry_price"]),
                float(p.get("market_value") or 0.0),
                last_close=_float(p.get("lastday_price")),
            )
        return out

    def account(self) -> Account:
        a = self._read("/v2/account")
        return Account(
            equity=float(a["equity"]),
            cash=float(a["cash"]),
            buying_power=float(a["buying_power"]),
            last_equity=float(a["last_equity"]),
            trading_blocked=bool(a.get("trading_blocked")) or bool(a.get("account_blocked")),
        )

    def clock(self) -> BrokerClock:
        c = self._read("/v2/clock")
        ts = _time(c["timestamp"])
        assert ts is not None
        return BrokerClock(ts, bool(c["is_open"]))

    def asset(self, symbol: str) -> Asset:
        a = self._read(f"/v2/assets/{symbol}", allow_404=True)
        if a is None:
            return Asset(symbol, tradable=False, active=False)
        return Asset(
            symbol,
            tradable=bool(a.get("tradable")),
            active=a.get("status") == "active",
            fractionable=bool(a.get("fractionable")),
        )
