"""Live collector: symbol plan and websocket cap, recording, polling, integrity, snapshots."""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pandas as pd
import pytest

from tests.data.conftest import CAL, FakeBarSource, minute_bars
from tests.data.mock_api import MockApi, make_context
from walkforward.data.bars import Feed, Timeframe
from walkforward.data.collector import (
    AlpacaStream,
    Collector,
    CollectorService,
    Integrity,
    plan_symbols,
)
from walkforward.data.live_bars import LiveBars
from walkforward.data.service import DataContext, universe_path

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
        self.kinds = (on_bar is not None, on_quote is not None)
        on_bar = on_bar or (lambda bar: None)
        on_quote = on_quote or (lambda quote: None)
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


def recording(collector: Collector, bars: bool, quotes: bool) -> None:
    """Switch recording as `live_data` would (the repo's config has both off)."""
    collector.record_bars, collector.record_quotes = bars, quotes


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
    recording(collector, True, True)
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


class LateSource(FakeBarSource):
    """Bars appear `delay` seconds after their minute ends (default 2) and may change `fix` seconds later."""

    def __init__(self, data: pd.DataFrame, clock: Clock, delays: dict[tuple[str, int], int]) -> None:
        super().__init__(data, Feed.IEX)
        self.clock = clock
        stamps = pd.DatetimeIndex(data.index.get_level_values("timestamp"))
        minutes = ((stamps - OPEN) / pd.Timedelta(minutes=1)).astype(int)
        keys = zip(data.index.get_level_values("symbol"), minutes, strict=True)
        late = pd.to_timedelta([delays.get(k, 2) for k in keys], unit="s")
        self.arrives = pd.Series(stamps + pd.Timedelta(minutes=1) + late, index=data.index)
        self.down = False
        self.rows = 0

    def fetch_bars(
        self, symbols: Sequence[str], start: datetime, end: datetime, timeframe: Timeframe
    ) -> pd.DataFrame:
        if self.down:
            raise ConnectionError("no network")
        got = super().fetch_bars(symbols, start, end, timeframe)
        age = pd.Timestamp(self.clock.now) - self.arrives[got.index]
        got = got[(age >= pd.Timedelta(0)).to_numpy()].copy()
        got.loc[(age[got.index] >= pd.Timedelta(seconds=90)).to_numpy(), "close"] += 1.0  # corrected
        self.rows += len(got)
        return got


class WholeSession(LiveBars):
    """Asks for the whole session at every poll."""

    def session_bars(
        self,
        symbols: Sequence[str],
        session: date,
        now: datetime,
        timeframe: Timeframe = Timeframe.MIN1,
        *,
        since: pd.Timestamp | None = None,
    ) -> pd.DataFrame:
        return super().session_bars(symbols, session, now, timeframe)


def poll_a_day(live: type[LiveBars], ctx: DataContext, clock: Clock, root: Path) -> LateSource:
    """60 minutes of polling with an outage (minutes 20-29) and a restart (minute 40)."""
    rare = [i for i in range(390) if i not in (3, 4, 25, 44, 58)]
    bars = pd.concat(
        [minute_bars("AAPL", DAY), minute_bars("MSFT", DAY, skip=[7, 8]), minute_bars("RARE", DAY, skip=rare)]
    )
    delays = {("AAPL", 5): 600, ("MSFT", 6): 240, ("RARE", 4): 900, ("RARE", 44): 700}
    source = LateSource(bars, clock, delays)
    plan = plan_symbols([], ["AAPL", "MSFT", "RARE"], 0)

    def start() -> Collector:
        c = Collector(ctx.config, ctx, live=live(source, CAL), now=clock, root=root)
        recording(c, True, True)
        c.plan = plan
        return c

    collector = start()
    for minute in range(1, 61):
        clock.now = (OPEN + pd.Timedelta(minutes=minute, seconds=10)).to_pydatetime()
        if minute == 40:
            collector = start()
        source.down = 20 <= minute < 30
        if source.down:
            with pytest.raises(ConnectionError):
                collector.poll()
        else:
            collector.poll()
        collector.flush()
    return source


def test_poll_stores_the_same_files_as_asking_for_the_whole_session(setup, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    collector, clock, ctx = setup
    old = poll_a_day(WholeSession, ctx, clock, tmp_path / "old")
    new = poll_a_day(LiveBars, ctx, clock, tmp_path / "new")
    files = {
        name: {p.relative_to(tmp_path / name): p.read_bytes() for p in (tmp_path / name).rglob("*.parquet")}
        for name in ("old", "new")
    }
    assert files["new"] == files["old"]
    assert new.calls == old.calls
    assert new.rows < old.rows / 2
    collector.root = tmp_path / "new"
    stored = collector.read("bars", DAY).set_index("symbol")
    minutes = (pd.DatetimeIndex(stored["timestamp"]) - OPEN) / pd.Timedelta(minutes=1)
    # The late bars of a rare symbol arrive while they are still its newest, 12 to 15 minutes back.
    assert list(minutes[stored.index == "RARE"]) == [3, 4, 25, 44, 58]
    # Nothing is lost to the outage or the restart, and a bar keeps the first value seen. AAPL's minute 5
    # came after minute 6 was recorded: only the restart's whole-session request picks it up.
    assert list(minutes[stored.index == "AAPL"]) == list(range(60))
    aapl = stored.loc["AAPL"].reset_index()
    assert aapl["close"].iloc[[4, 5, 6]].tolist() == [100.0, 101.0, 100.0]


def test_poll_asks_from_the_earliest_last_bar(setup) -> None:  # type: ignore[no-untyped-def]
    collector, clock, _ = setup
    source = collector.live.source
    source.data = pd.concat([minute_bars("AAPL", DAY), minute_bars("MSFT", DAY, skip=[1, 2, 3])])
    collector.plan = plan_symbols([], ["AAPL", "MSFT"], 0)
    starts = []
    for minute in (3, 4, 5, 6):
        clock.now = (OPEN + pd.Timedelta(minutes=minute, seconds=10)).to_pydatetime()
        collector.poll()
        starts.append((pd.Timestamp(source.requests[-1][1]) - OPEN) / pd.Timedelta(minutes=1))
    assert starts == [0, 0, 0, 4]  # MSFT: minute 0 until minute 4 is in
    collector.plan = plan_symbols([], ["AAPL", "MSFT", "NEW"], 0)  # nothing of NEW yet: whole session
    collector.poll()
    assert pd.Timestamp(source.requests[-1][1]) == OPEN
    collector.plan = plan_symbols([], ["AAPL", "MSFT"], 0)
    collector._last_polled = dict.fromkeys(["AAPL", "MSFT"], OPEN - pd.Timedelta(days=1))  # yesterday's
    collector.poll()
    assert pd.Timestamp(source.requests[-1][1]) == OPEN


def test_recorded_quotes_counts_stored_rows(setup) -> None:  # type: ignore[no-untyped-def]
    collector, clock, _ = setup
    assert collector.recorded_quotes(DAY) == 0
    quote = {"bid_price": 1, "bid_size": 1, "ask_price": 1.01, "ask_size": 2}
    for symbol, second in (("SPY", 0), ("SPY", 0), ("SPY", 1), ("QQQ", 0)):
        collector.on_quote({"symbol": symbol, "timestamp": OPEN + pd.Timedelta(seconds=second), **quote})
    collector.flush()
    clock.now += pd.Timedelta(minutes=1).to_pytimedelta()
    collector.on_quote({"symbol": "SPY", "timestamp": OPEN + pd.Timedelta(seconds=1), **quote})
    collector.flush()
    assert collector.recorded_quotes(DAY) == 5  # every row
    assert len(collector.read("quotes", DAY)) == 3  # one per symbol and timestamp
    collector.plan = plan_symbols(["SPY"], [], 1)
    clock.now = datetime(2016, 7, 1, 12, tzinfo=UTC)
    assert collector.integrity(DAY).quotes == 5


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


def test_the_repo_records_nothing_live(setup) -> None:  # type: ignore[no-untyped-def]
    _, clock, ctx = setup
    live = ctx.config.live_data
    assert (live.record_bars, live.record_quotes) == (False, False)
    collector = Collector(ctx.config, ctx, now=clock)
    assert (collector.record_bars, collector.record_quotes) == (False, False)


def test_without_recording_only_the_evening_job_works(setup, monkeypatch, caplog) -> None:  # type: ignore[no-untyped-def]
    caplog.set_level("INFO", logger="walkforward.data.collector")
    collector, clock, ctx = setup
    recording(collector, False, False)
    alerts: list[tuple[str, str]] = []

    def no_stream() -> FakeStream:
        raise AssertionError("no websocket")

    svc = CollectorService(collector, no_stream, lambda t, b: alerts.append((t, b)))
    svc.minute()  # in session
    svc.stop_stream()
    assert collector.live.source.requests == []  # no polling
    assert svc.thread is None
    # Yesterday's plan must not decide what is fetched today
    collector.plan = plan_symbols(["GONE"], [], 1)
    asked: list[list[str]] = []
    real = ctx.cache.get_bars

    def get_bars(symbols: list[str], *a: Any, **k: Any) -> pd.DataFrame:
        if k.get("feed") is not Feed.IEX:
            bars: pd.DataFrame = real(symbols, *a, **k)
            return bars
        asked.append(symbols)
        return pd.concat([minute_bars("SPY", DAY), minute_bars("AAPL", DAY)])

    monkeypatch.setattr(ctx.cache, "get_bars", get_bars)

    def never(*a: object) -> None:
        raise AssertionError("recorded files are not opened")

    monkeypatch.setattr(collector, "read", never)
    monkeypatch.setattr(collector, "recorded_quotes", never)
    clock.now = datetime(2016, 7, 1, 12, tzinfo=UTC)
    core = ctx.config.universe.core
    line = svc.end_of_day(DAY)
    assert asked == [[*core, "AAPL", "MSFT"]]
    assert line == f"collector {DAY}: IEX minute bars for 2 of {len(core) + 2} symbols"
    assert alerts == []
    assert [p.name for p in collector.root.iterdir()] == ["snapshots"]
    assert (collector.root / "snapshots" / f"{DAY}.parquet").exists()


def test_without_recording_a_day_without_any_bars_alerts(setup) -> None:  # type: ignore[no-untyped-def]
    collector, clock, _ = setup
    recording(collector, False, False)
    alerts: list[tuple[str, str]] = []
    svc = CollectorService(collector, FakeStream, lambda t, b: alerts.append((t, b)))
    clock.now = datetime(2016, 7, 1, 12, tzinfo=UTC)
    line = svc.end_of_day(DAY)
    assert "IEX minute bars for 0 of" in line
    assert alerts == [("collector gaps", line)]


@pytest.mark.parametrize(("bars", "quotes"), [(True, False), (False, True)])
def test_one_kind_alone(setup, bars: bool, quotes: bool) -> None:  # type: ignore[no-untyped-def]
    collector, clock, _ = setup
    recording(collector, bars, quotes)
    stream = FakeStream()
    svc = CollectorService(collector, lambda: stream, lambda t, b: None)
    svc.minute()
    svc.stop_stream()
    assert stream.kinds == (bars, quotes)
    assert (collector.root / "bars").exists() == bars
    assert (collector.root / "quotes").exists() == quotes
    clock.now = datetime(2016, 7, 1, 12, tzinfo=UTC)
    report = collector.integrity(DAY)
    assert (report.compared, report.quotes) == (bars, int(quotes))
    assert report.line(0.95).endswith(", 1 quotes") == quotes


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
    handlers.clear()
    stream.subscribe(["SPY"], got.append, None)
    assert set(handlers) == {"bars"}
    stream.subscribe(["SPY"], None, got.append)
    assert set(handlers) == {"bars", "quotes"}
    assert got[0]["close"] == 1.5
    assert got[1]["ask_size"] == 3


def test_recorded_files_report_progress(setup) -> None:  # type: ignore[no-untyped-def]
    """With recording on, the evening job opens tens of thousands of small files: 20 minutes."""
    collector, _, ctx = setup
    for symbol in ("SPY", "QQQ"):
        collector.on_quote({"symbol": symbol, "timestamp": OPEN, "bid_price": 1, "ask_price": 1.01})
    collector.flush()
    steps: list[int] = []
    ctx.on_progress(lambda: steps.append(1))
    collector.recorded_quotes(DAY)
    assert len(steps) == 2
    collector.read("quotes", DAY)
    assert len(steps) == 4
