"""Live collector: symbol plan and websocket cap, recording, polling, integrity, snapshots."""

from __future__ import annotations

import asyncio
import threading
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pandas as pd
import pytest

from tests.data.conftest import CAL, FakeBarSource, minute_bars
from tests.data.mock_api import MockApi, make_context
from walkforward.data.bars import Feed
from walkforward.data.collector import (
    AlpacaStream,
    Collector,
    CollectorService,
    Integrity,
    plan_symbols,
)
from walkforward.data.live_bars import LiveBars
from walkforward.data.service import universe_path

DAY = date(2016, 6, 29)
OPEN, CLOSE = CAL.open_close(DAY)


class Clock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


class FakeStream:
    def __init__(self, fail: bool = False) -> None:
        self.symbols: tuple[str, ...] = ()
        self.stopped = threading.Event()
        self.fail = fail

    def subscribe(self, symbols, on_bar, on_quote) -> None:  # type: ignore[no-untyped-def]
        self.symbols = tuple(symbols)
        on_bar({"symbol": symbols[0], "timestamp": OPEN, "open": 1, "high": 1, "low": 1, "close": 1,
                "volume": 1, "vwap": 1, "trade_count": 1})  # fmt: skip
        on_quote(
            {
                "symbol": symbols[0],
                "timestamp": OPEN,
                "bid_price": 1,
                "bid_size": 1,
                "ask_price": 1.01,
                "ask_size": 2,
            }
        )

    def run(self) -> None:
        if self.fail:
            raise ConnectionError("socket closed")
        self.stopped.wait(5)

    def stop(self) -> None:
        self.stopped.set()


@pytest.fixture
def setup(tmp_path: Path):  # type: ignore[no-untyped-def]
    clock = Clock((OPEN + pd.Timedelta(minutes=3, seconds=10)).to_pydatetime())
    ctx = make_context(tmp_path, MockApi(), now=clock)
    universe = pd.DataFrame(
        {"effective_date": [date(2016, 6, 1)] * 2, "symbol": ["AAPL", "MSFT"], "rank": [1, 2]}
    )
    universe_path(ctx).parent.mkdir(parents=True, exist_ok=True)
    universe.to_parquet(universe_path(ctx))
    source = FakeBarSource(pd.concat([minute_bars("MSFT", DAY), minute_bars("AAPL", DAY)]), Feed.IEX)
    collector = Collector(ctx.config, ctx, live=LiveBars(source, CAL), now=clock, root=tmp_path / "collected")
    yield collector, clock, ctx
    ctx.close()


def test_plan_caps_websocket_symbols() -> None:
    plan = plan_symbols(["SPY", "QQQ"], ["AAPL", "SPY", "MSFT", "NVDA"], 3)
    assert plan.streamed == ("SPY", "QQQ", "AAPL")
    assert plan.polled == ("MSFT", "NVDA")
    for cap in range(1, 8):
        assert len(plan_symbols(["A", "B"], [f"S{i}" for i in range(50)], cap).streamed) == cap


def test_make_plan_uses_core_then_universe(setup) -> None:  # type: ignore[no-untyped-def]
    collector, _, ctx = setup
    plan = collector.make_plan(DAY)
    core = ctx.config.universe.core
    assert plan.streamed[: len(core)] == tuple(core)
    assert len(plan.streamed) <= ctx.config.live_data.websocket_symbol_cap
    assert set(plan.streamed + plan.polled) == {*core, "AAPL", "MSFT"}
    universe_path(ctx).unlink()
    assert collector.make_plan(DAY).polled == ()


def test_record_poll_flush_read(setup) -> None:  # type: ignore[no-untyped-def]
    collector, clock, _ = setup
    collector.plan = plan_symbols(["SPY"], ["AAPL", "MSFT"], 1)
    collector.on_bar(
        {
            "symbol": "SPY",
            "timestamp": OPEN,
            "open": 1,
            "high": 1,
            "low": 1,
            "close": 1,
            "volume": 5,
            "vwap": 1,
            "trade_count": 1,
        }
    )
    collector.on_quote(
        {"symbol": "SPY", "timestamp": OPEN, "bid_price": 1, "bid_size": 1, "ask_price": 1.01, "ask_size": 2}
    )
    assert collector.poll() == 6  # 3 complete minutes x 2 polled symbols
    assert collector.poll() == 0  # nothing new
    clock.now = (OPEN + pd.Timedelta(minutes=5, seconds=10)).to_pydatetime()
    assert collector.poll() == 4
    assert collector.flush() == 12
    assert collector.flush() == 0
    bars = collector.read("bars", DAY)
    assert len(bars) == 11
    assert set(bars["source"]) == {"stream", "poll"}
    assert len(collector.read("bars", DAY, "AAPL")) == 5
    assert len(collector.read("quotes", DAY)) == 1
    assert collector.read("bars", date(2016, 6, 30)).empty
    collector.live = None
    assert collector.poll() == 0


def test_integrity_and_snapshot(setup, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    collector, clock, ctx = setup
    collector.plan = plan_symbols(["SPY"], ["AAPL"], 1)
    hist = pd.concat([minute_bars("SPY", DAY), minute_bars("AAPL", DAY)])
    real = ctx.cache.get_bars

    def get_bars(*a: Any, **k: Any) -> pd.DataFrame:
        return hist if k.get("feed") is Feed.IEX else real(*a, **k)

    monkeypatch.setattr(ctx.cache, "get_bars", get_bars)
    for i in range(390):  # SPY fully recorded
        collector.on_bar({"symbol": "SPY", "timestamp": OPEN + pd.Timedelta(minutes=i), "close": 1.0})
    for i in range(100):  # AAPL only partly
        collector.on_bar({"symbol": "AAPL", "timestamp": OPEN + pd.Timedelta(minutes=i), "close": 1.0})
    collector.flush()
    report = collector.integrity(DAY)
    assert report.coverage == {"SPY": 1.0, "AAPL": pytest.approx(100 / 390)}
    assert report.gaps(0.95) == ["AAPL"]
    assert "below 95%: AAPL" in report.line(0.95)
    assert Integrity(DAY).line(0.95).endswith("no historical bars to check against")
    clock.now = datetime(2016, 7, 1, 12, tzinfo=UTC)
    snap = collector.snapshot(DAY)
    assert snap.loc[0, "stocks"] == 2
    assert snap.loc[0, "breadth"] == 0.0  # flat mock prices
    assert snap.loc[0, "ret_SPY"] == 0.0
    assert (collector.root / "snapshots" / f"{DAY}.parquet").exists()


def test_service_stream_lifecycle(setup) -> None:  # type: ignore[no-untyped-def]
    collector, clock, _ = setup
    alerts: list[tuple[str, str]] = []
    stream = FakeStream()
    svc = CollectorService(collector, lambda: stream, lambda t, b: alerts.append((t, b)))
    svc.minute()  # in session: starts the stream, polls, flushes
    assert svc.thread is not None
    assert len(stream.symbols) <= collector.system.live_data.websocket_symbol_cap
    assert not svc.start_stream()  # already running
    assert collector.read("quotes", DAY).shape[0] == 1
    clock.now = (CLOSE + pd.Timedelta(minutes=30)).to_pydatetime()
    svc.minute()  # after hours: stops it
    assert getattr(svc, "thread") is None  # noqa: B009 - re-read after the call (mypy narrowed it above)
    assert not svc.start_stream()
    svc.stop_stream()  # idempotent


def test_service_stream_failure_alerts(setup) -> None:  # type: ignore[no-untyped-def]
    collector, *_ = setup
    alerts: list[tuple[str, str]] = []
    svc = CollectorService(collector, lambda: FakeStream(fail=True), lambda t, b: alerts.append((t, b)))
    assert svc.start_stream()
    assert svc.thread is not None
    svc.thread.join(5)
    assert alerts[0][0] == "collector stream stopped"


def test_service_end_of_day(setup, monkeypatch, caplog) -> None:  # type: ignore[no-untyped-def]
    caplog.set_level("INFO", logger="walkforward.data.collector")
    collector, clock, _ = setup
    alerts: list[tuple[str, str]] = []
    svc = CollectorService(collector, FakeStream, lambda t, b: alerts.append((t, b)))
    assert svc.end_of_day(date(2016, 7, 4)) == ""
    clock.now = datetime(2016, 7, 1, 12, tzinfo=UTC)
    line = svc.end_of_day(DAY)
    assert line.startswith(f"collector {DAY}")
    assert alerts[0][0] == "collector gaps"  # nothing was recorded
    assert f"end of day {DAY} (" in caplog.text  # the result and how long it took are logged


def test_alpaca_stream_handlers(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    stream = AlpacaStream("key", "secret")
    handlers: dict[str, Any] = {}
    monkeypatch.setattr(stream._stream, "subscribe_bars", lambda h, *s: handlers.update(bars=(h, s)))
    monkeypatch.setattr(stream._stream, "subscribe_quotes", lambda h, *s: handlers.update(quotes=(h, s)))
    got: list[dict[str, Any]] = []
    stream.subscribe(["SPY"], got.append, got.append)
    assert handlers["bars"][1] == ("SPY",)
    bar = SimpleNamespace(
        symbol="SPY", timestamp=OPEN, open=1, high=2, low=0.5, close=1.5, volume=10, vwap=1.2, trade_count=3
    )
    quote = SimpleNamespace(symbol="SPY", timestamp=OPEN, bid_price=1, bid_size=2, ask_price=1.1, ask_size=3)
    asyncio.run(handlers["bars"][0](bar))
    asyncio.run(handlers["quotes"][0](quote))
    assert got[0]["close"] == 1.5
    assert got[1]["ask_size"] == 3
