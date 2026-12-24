"""Live windows from the cache and REST polling (mocked APIs)."""

from __future__ import annotations

import threading
import time
from datetime import UTC, date, datetime
from pathlib import Path

import pandas as pd
import pytest

from tests.data.conftest import FakeBarSource, minute_bars
from tests.data.mock_api import MockApi, make_context
from walkforward.config import RunConfig
from walkforward.data.bars import Feed
from walkforward.data.live_bars import LiveBars
from walkforward.data.sources.alpaca import AlpacaActionSource
from walkforward.live.inputs import CacheData
from walkforward.strategies.base import ADJ_FACTOR, StrategyEnv

LATE = datetime(2016, 7, 1, 12, tzinfo=UTC)
DAY = date(2016, 6, 29)


def run(**kw: object) -> RunConfig:
    fields: dict[str, object] = {
        "name": "t",
        "strategy": "buy_hold",
        "symbols": "SPY",
        "start": date(2016, 3, 1),
    }
    return RunConfig.model_validate({**fields, **kw})


@pytest.fixture
def ctx(tmp_path: Path):  # type: ignore[no-untyped-def]
    context = make_context(tmp_path, MockApi(), now=lambda: LATE)
    yield context
    context.close()


def test_daily_window_fetches_and_reads(ctx) -> None:  # type: ignore[no-untyped-def]
    data = CacheData(ctx, ctx.config)
    w = data.window(run(), Feed.SIP, DAY, LATE)
    sessions = (
        pd.DatetimeIndex(w.bars.index.get_level_values("timestamp")).tz_convert("America/New_York").date
    )
    assert sessions.max() == DAY
    assert len(set(sessions)) == 11  # the decision session plus 10 before it
    assert ADJ_FACTOR in w.bars.columns
    assert w.env.symbols == ("SPY",)


def test_intraday_window_uses_live_bars(ctx) -> None:  # type: ignore[no-untyped-def]
    source = FakeBarSource(minute_bars("SPY", DAY), Feed.IEX)
    data = CacheData(ctx, ctx.config, LiveBars(source, ctx.calendar))
    open_, _ = ctx.calendar.open_close(DAY)
    now = (open_ + pd.Timedelta(minutes=5, seconds=30)).to_pydatetime()
    w = data.window(run(timeframe="1Min", strategy="orb"), Feed.IEX, DAY, now)
    assert len(w.bars) == 5
    assert (w.bars[ADJ_FACTOR] == 1.0).all()
    assert w.env.symbols == ("SPY",)
    # With warm-up, earlier sessions come from the cache (the mock serves no minute bars: none).
    w2 = data.window(run(timeframe="1Min", strategy="orb", warmup_sessions=2), Feed.IEX, DAY, now)
    assert len(w2.bars) == 5


def test_intraday_needs_polling(ctx) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(ValueError, match="live bar polling"):
        CacheData(ctx, ctx.config).window(run(timeframe="1Min", strategy="orb"), Feed.IEX, DAY, LATE)


def test_refresh_with_warmup_fetches_daily_too(tmp_path: Path) -> None:
    api = MockApi()
    context = make_context(tmp_path, api, now=lambda: LATE)
    CacheData(context, context.config).refresh(run(timeframe="1Min", warmup_sessions=2), Feed.SIP, DAY, DAY)
    timeframes = {r.url.params.get("timeframe") for r in api.requests if r.url.path == "/v2/stocks/bars"}
    assert timeframes == {"1Min", "1Day"}
    context.close()


def test_history_is_adjusted_as_of_the_trading_session(ctx, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """A 2-for-1 split going ex today halves the history, as the training set's as-of-date adjustment does."""
    data = CacheData(ctx, ctx.config)
    cfg = run(warmup_sessions=3)
    start = ctx.calendar.offset_sessions(DAY, -5)
    plain, _ = data._history(cfg, Feed.SIP, start, ctx.calendar.previous_session(DAY))
    split = pd.DataFrame(
        [
            {
                "id": "x",
                "symbol": "SPY",
                "ex_date": DAY,
                "kind": "split",
                "ratio": 2.0,
                "amount": 0.0,
                "detail": "",
            }
        ]
    )
    monkeypatch.setattr(ctx.actions, "ensure", lambda *a: 0)
    monkeypatch.setattr(ctx.actions, "read", lambda symbols: split)
    adjusted, env = data._history_as_of(cfg, Feed.SIP, start, DAY)
    assert len(adjusted) == len(plain)
    ratio = (adjusted[ADJ_FACTOR] / plain[ADJ_FACTOR]).to_numpy()
    assert ratio == pytest.approx([0.5] * len(ratio))
    assert env.symbols == ("SPY",)


def test_intraday_warmup_history_is_loaded_once_per_session(ctx, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    source = FakeBarSource(minute_bars("SPY", DAY), Feed.IEX)
    data = CacheData(ctx, ctx.config, LiveBars(source, ctx.calendar))
    loads: list[date] = []
    real = data._history_as_of

    def counting(r: RunConfig, feed: Feed, start: date, session: date):  # type: ignore[no-untyped-def]
        loads.append(session)
        return real(r, feed, start, session)

    monkeypatch.setattr(data, "_history_as_of", counting)
    open_, _ = ctx.calendar.open_close(DAY)
    cfg = run(timeframe="1Min", strategy="orb", warmup_sessions=2)
    for minutes in (5, 20):
        data.window(cfg, Feed.IEX, DAY, (open_ + pd.Timedelta(minutes=minutes, seconds=30)).to_pydatetime())
    assert loads == [DAY]
    nxt = ctx.calendar.next_session(DAY)
    nxt_open, _ = ctx.calendar.open_close(nxt)
    data.window(cfg, Feed.IEX, nxt, (nxt_open + pd.Timedelta(minutes=5)).to_pydatetime())
    assert loads == [DAY, nxt]
    assert {k[2] for k in data._prior} == {nxt}  # the previous day's history is dropped


def test_warm_loads_the_history_before_the_first_poll(ctx, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    # 2026-12-17: the model sleeve's first poll loaded its history inside the job (2-4 min, blocking
    # every sleeve on the single worker); the 09:00 job loads it before the open instead
    source = FakeBarSource(minute_bars("SPY", DAY), Feed.IEX)
    data = CacheData(ctx, ctx.config, LiveBars(source, ctx.calendar))
    loads: list[date] = []
    real = data._history_as_of

    def counting(r: RunConfig, feed: Feed, start: date, session: date):  # type: ignore[no-untyped-def]
        loads.append(session)
        return real(r, feed, start, session)

    monkeypatch.setattr(data, "_history_as_of", counting)
    data.warm(run(timeframe="1Day"), Feed.SIP, DAY)  # daily: nothing to keep
    data.warm(run(timeframe="1Min", strategy="orb", warmup_sessions=0), Feed.IEX, DAY)  # no warm-up
    assert loads == []
    cfg = run(timeframe="1Min", strategy="orb", warmup_sessions=2)
    data.warm(cfg, Feed.IEX, DAY)
    assert loads == [DAY]
    open_, _ = ctx.calendar.open_close(DAY)
    data.window(cfg, Feed.IEX, DAY, (open_ + pd.Timedelta(minutes=5, seconds=30)).to_pydatetime())
    assert loads == [DAY]  # the poll reuses it


def test_a_decision_never_reads_the_endings_table(ctx) -> None:  # type: ignore[no-untyped-def]
    """It is for backtests: a damaged file must not stop a sleeve."""
    table = ctx.root / "universe" / "us_broad" / "endings.parquet"
    table.parent.mkdir(parents=True, exist_ok=True)
    table.write_bytes(b"damaged")
    data = CacheData(ctx, ctx.config)
    after_close = pd.Timestamp(DAY.isoformat() + " 16:20", tz="America/New_York").to_pydatetime()
    assert not data.window(run(), Feed.SIP, DAY, after_close).bars.empty


def test_empty_history_needs_no_adjustment(ctx, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    data = CacheData(ctx, ctx.config)
    marker = StrategyEnv(symbols=("X",))
    monkeypatch.setattr(data, "_history", lambda *a: (pd.DataFrame(), marker))
    bars, env = data._history_as_of(run(timeframe="1Min", warmup_sessions=2), Feed.IEX, DAY, DAY)
    assert bars.empty
    assert env is marker


class _OldCache:
    """The cache as `refresh` used it before: `get_bars`, the bars thrown away."""

    def __init__(self, cache) -> None:  # type: ignore[no-untyped-def]
        self.cache = cache

    def ensure(self, symbols, start, end, timeframe, feed) -> None:  # type: ignore[no-untyped-def]
        self.cache.get_bars(symbols, start, end, timeframe, feed=feed)

    def __getattr__(self, name: str) -> object:
        return getattr(self.cache, name)


@pytest.mark.parametrize("kw", [{}, {"timeframe": "1Min", "warmup_sessions": 2}, {"symbols": "SPY,QQQ,SPY"}])
def test_refresh_downloads_and_records_what_get_bars_did(tmp_path: Path, kw: dict[str, object]) -> None:
    seen = []
    for name in ("old", "new"):
        api = MockApi()
        context = make_context(tmp_path / name, api, now=lambda: LATE)
        if name == "old":
            context.cache = _OldCache(context.cache)  # type: ignore[assignment]
        data = CacheData(context, context.config)
        for _ in range(2):  # the second refresh finds everything there
            data.refresh(run(**kw), Feed.SIP, date(2016, 6, 1), DAY)
        files = {p.relative_to(tmp_path / name): p.read_bytes() for p in (tmp_path / name).rglob("*.parquet")}
        assert files
        seen.append(([str(r.url) for r in api.requests], context.manifest.summary(), files))
        context.close()
    assert seen[0] == seen[1]


@pytest.mark.parametrize("old", [True, False])
def test_refresh_raises_and_recovers_as_get_bars_did(tmp_path: Path, monkeypatch, old: bool) -> None:  # type: ignore[no-untyped-def]
    context = make_context(tmp_path, MockApi(), now=lambda: LATE)
    source = context.cache.sources[Feed.SIP]
    fetch, failures = source.fetch_bars, [ConnectionError("lost")]

    def flaky(*args):  # type: ignore[no-untyped-def]
        if failures:
            raise failures.pop()
        return fetch(*args)

    monkeypatch.setattr(source, "fetch_bars", flaky)
    if old:
        context.cache = _OldCache(context.cache)  # type: ignore[assignment]
    data = CacheData(context, context.config)
    with pytest.raises(ConnectionError, match="lost"):
        data.window(run(), Feed.SIP, DAY, LATE)
    assert context.manifest.summary() == []  # nothing was marked as fetched: the retry downloads it
    assert len(data.window(run(), Feed.SIP, DAY, LATE).bars) == 11
    context.cache.partition_path(Feed.SIP, run().timeframe, "SPY", "all").write_bytes(b"broken")
    with pytest.raises(Exception, match=r"(?i)parquet"):  # an unreadable file still stops the decision
        data.window(run(), Feed.SIP, DAY, LATE)
    context.close()


def test_share_changes_come_from_the_source_and_leave_the_cache_alone(tmp_path: Path) -> None:
    """An evening's coverage says "nothing known": a split entered later would stay hidden behind it."""
    api = MockApi()
    item = {"id": "1", "symbol": "SPY", "ex_date": "2016-06-30", "old_rate": 10, "new_rate": 1}
    renamed = {"id": "2", "old_symbol": "OLD", "new_symbol": "NEW", "process_date": "2016-06-30"}
    same = {"id": "4", "old_symbol": "SPY", "new_symbol": "SPY", "process_date": "2016-06-30"}  # new CUSIP
    paid = {"id": "3", "symbol": "SPY", "ex_date": "2016-06-30", "rate": 1.0}
    context = make_context(tmp_path, api, now=lambda: LATE)
    day = date(2016, 6, 30)
    context.actions.ensure(["SPY", "OLD"], day, day)
    api.actions = {"reverse_splits": [item], "name_changes": [renamed, same], "cash_dividends": [paid]}
    before = api.count("/v1/corporate-actions")
    found = CacheData(context, context.config).share_changes(["SPY", "OLD"], day, day, 5.0)
    assert sorted(zip(found["symbol"], found["ratio"], strict=True)) == [("OLD", 1.0), ("SPY", 0.1)]
    assert api.count("/v1/corporate-actions") == before + 1
    assert context.actions.listed().empty
    context.close()


def test_share_changes_try_again_until_the_time_is_up(ctx) -> None:  # type: ignore[no-untyped-def]
    api = MockApi()
    api.fail_actions = 503
    context = make_context(ctx.cache.root / "x", api, now=lambda: LATE)
    pauses: list[float] = []

    def pause(seconds: float) -> None:
        pauses.append(seconds)
        if len(pauses) == 4:
            api.fail_actions = None

    assert context.alpaca_http is not None
    context.alpaca_http._sleep = pause
    assert CacheData(context, context.config).share_changes(["SPY"], DAY, DAY, 5.0).empty
    assert pauses == [1.0, 2.0, 4.0, 8.0]
    context.close()


def test_share_changes_end_with_the_time_and_leave_nothing_running(ctx) -> None:  # type: ignore[no-untyped-def]
    api = MockApi()
    api.fail_actions = 503
    context = make_context(ctx.cache.root / "x", api, now=lambda: LATE)
    before = set(threading.enumerate())
    with pytest.raises(TimeoutError, match="no answer"):
        CacheData(context, context.config).share_changes(["SPY"], DAY, DAY, 0.2)
    for thread in set(threading.enumerate()) - before:
        thread.join(5)
        assert not thread.is_alive()
    assert api.count("/v1/corporate-actions") == 1
    context.close()


def test_share_changes_do_not_wait_for_the_rate_limit(ctx) -> None:  # type: ignore[no-untyped-def]
    """Right after a warm-up our own limit of 190 calls a minute can be used up. Alpaca allows 200."""
    limiter = ctx.alpaca_http._limiter
    for _ in range(limiter.per_minute):
        limiter.acquire()
    began = time.monotonic()
    assert CacheData(ctx, ctx.config).share_changes(["SPY"], DAY, DAY, 5.0).empty
    assert time.monotonic() - began < 4
    assert len(limiter._calls) == limiter.per_minute + 1  # counted for those that come after


def test_share_changes_stop_waiting(ctx, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """A name lookup or a slow answer can take longer than the HTTP timeouts."""
    release = threading.Event()
    monkeypatch.setattr(AlpacaActionSource, "fetch_actions", lambda *_: release.wait(20))
    began = time.monotonic()
    with pytest.raises(TimeoutError, match="no answer"):
        CacheData(ctx, ctx.config).share_changes(["SPY"], DAY, DAY, 0.05)
    assert time.monotonic() - began < 5
    release.set()


def test_share_changes_need_a_connection(tmp_path: Path) -> None:
    context = make_context(tmp_path, MockApi(), offline=True)
    with pytest.raises(ValueError, match="online"):
        CacheData(context, context.config).share_changes(["SPY"], DAY, DAY, 5.0)
    context.close()
