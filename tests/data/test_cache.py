"""Tests for the bar cache: gap-only fetching, offline reads, final-data rules, layout, budget, adjustment."""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from pathlib import Path

import pandas as pd
import pytest

from tests.data.conftest import FakeBarSource, daily_bars, fixed_now, minute_bars, store_actions
from walkforward.data.bars import Feed, Timeframe
from walkforward.data.cache import BarCache, BudgetExceededError, dataset_name, period_of
from walkforward.data.calendar import MarketCalendar
from walkforward.data.corporate_actions import ActionStore, CacheMissError
from walkforward.data.manifest import Manifest
from walkforward.data.sources.base import ACTION_COLUMNS, ActionKind

JAN = list(MarketCalendar().sessions(date(2024, 1, 1), date(2024, 1, 31)))
LATE_2024 = fixed_now(date(2024, 12, 31))


def jan_data() -> pd.DataFrame:
    spy = daily_bars("SPY", {d: 470.0 + i for i, d in enumerate(JAN)})
    qqq = daily_bars("QQQ", {d: 400.0 + i for i, d in enumerate(JAN)})
    return pd.concat([spy, qqq])


def make_cache(
    tmp_path: Path,
    source: FakeBarSource | None,
    *,
    now: datetime = LATE_2024,
    budget: int = 10**12,
    history_start: date | None = None,
    per_request: int = 100,
) -> BarCache:
    feed = source.feed if source is not None else Feed.SIP
    return BarCache(
        tmp_path,
        MarketCalendar(),
        Manifest(tmp_path / "manifest.sqlite"),
        sources={feed: source} if source is not None else {},
        history_start={feed: history_start} if history_start else {},
        budget_bytes=lambda _ds: budget,
        symbols_per_request=per_request,
        now=lambda: now,
    )


def test_second_run_makes_no_calls(tmp_path: Path) -> None:
    src = FakeBarSource(jan_data())
    cache = make_cache(tmp_path, src)
    first = cache.get_bars(["SPY", "QQQ"], date(2024, 1, 1), date(2024, 1, 31))
    assert len(first) == 2 * len(JAN)
    assert src.calls == 1  # both symbols in one request
    second = cache.get_bars(["SPY", "QQQ"], "2024-01-01", "2024-01-31", "1Day")
    assert src.calls == 1
    pd.testing.assert_frame_equal(first, second)


def test_partial_overlap_fetches_only_the_gap(tmp_path: Path) -> None:
    src = FakeBarSource(jan_data())
    cache = make_cache(tmp_path, src)
    cache.get_bars(["SPY"], date(2024, 1, 2), date(2024, 1, 10))
    cache.get_bars(["SPY"], date(2024, 1, 2), date(2024, 1, 20))
    (_, start, end, _) = src.requests[1]
    assert start == datetime(2024, 1, 11, 5, tzinfo=UTC)  # midnight ET of the first missing session
    assert end == datetime(2024, 1, 20, 5, tzinfo=UTC)  # midnight after the last one (Jan 19)
    # A symbol with a different gap is requested separately.
    cache.get_bars(["SPY", "QQQ"], date(2024, 1, 2), date(2024, 1, 20))
    assert {r[0] for r in src.requests[2:]} == {("QQQ",)}


def test_offline_raises_on_miss_and_reads_without_source(tmp_path: Path) -> None:
    src = FakeBarSource(jan_data())
    make_cache(tmp_path, src).get_bars(["SPY"], date(2024, 1, 1), date(2024, 1, 31))
    offline = make_cache(tmp_path, None)
    assert len(offline.get_bars(["SPY"], date(2024, 1, 1), date(2024, 1, 31), offline=True)) == len(JAN)
    with pytest.raises(CacheMissError, match="not cached"):
        offline.get_bars(["QQQ"], date(2024, 1, 1), date(2024, 1, 31), offline=True)
    with pytest.raises(CacheMissError, match="no source"):
        offline.get_bars(["QQQ"], date(2024, 1, 1), date(2024, 1, 31))


def test_ensure_stores_and_raises_what_get_bars_does(tmp_path: Path) -> None:
    """The nightly model refresh only calls `ensure`: `get_bars` does nothing more to the cache."""
    january = (date(2024, 1, 1), date(2024, 1, 31))
    whole, only = FakeBarSource(jan_data()), FakeBarSource(jan_data())
    a, b = make_cache(tmp_path / "a", whole), make_cache(tmp_path / "b", only)
    for symbols in (["SPY"], ["QQQ", "SPY", "QQQ", "NEWCO"]):  # repeated and unknown symbols too
        a.get_bars(symbols, *january)
        b.ensure(symbols, *january, Timeframe.DAY1, Feed.SIP)
    assert only.requests == whole.requests
    assert b.missing(["SPY", "QQQ", "NEWCO"], *january, Timeframe.DAY1, Feed.SIP) == {}
    assert a.snapshot_hash(Feed.SIP, Timeframe.DAY1) == b.snapshot_hash(Feed.SIP, Timeframe.DAY1)
    with pytest.raises(CacheMissError, match="no source"):
        make_cache(tmp_path / "c", None).ensure(["SPY"], *january, Timeframe.DAY1, Feed.SIP)


def test_sessions_without_data_are_covered_not_refetched(tmp_path: Path) -> None:
    src = FakeBarSource(daily_bars("SPY", {JAN[0]: 1.0}))
    cache = make_cache(tmp_path, src)
    cache.get_bars(["SPY", "NEWCO"], date(2024, 1, 1), date(2024, 1, 31))  # NEWCO: nothing returned
    cache.get_bars(["SPY", "NEWCO"], date(2024, 1, 1), date(2024, 1, 31))
    assert src.calls == 1
    assert cache.missing(["NEWCO"], date(2024, 1, 1), date(2024, 1, 31), Timeframe.DAY1, Feed.SIP) == {}


TODAY = date(2024, 1, 10)


def late_cache(tmp_path: Path, src: FakeBarSource, **kw: object) -> BarCache:
    """The cache on the evening of `TODAY` (18:00 New York)."""
    return make_cache(tmp_path, src, **{"now": fixed_now(TODAY), **kw})  # type: ignore[arg-type]


def requested(src: FakeBarSource) -> list[tuple[str, ...]]:
    return [r[0] for r in src.requests]


def test_todays_late_bars_are_asked_for_again(tmp_path: Path) -> None:
    """2026-12-24 rehearsal: an empty answer at 16:20 counted as fetched, so nothing asked again."""
    data = jan_data()
    days = pd.DatetimeIndex(data.index.get_level_values("timestamp")).tz_convert("America/New_York").date
    qqq = data.index.get_level_values("symbol") == "QQQ"
    src = FakeBarSource(data[days < TODAY])
    span = (date(2024, 1, 2), TODAY)
    cache = late_cache(tmp_path, src)
    assert len(cache.get_bars(["SPY", "QQQ"], *span)) == 12  # six sessions each, today's bar isn't there
    src.data = data[(days < TODAY) | ~qqq]  # SPY's bar arrives first
    again = late_cache(tmp_path, src)  # another process (`paper decide`) knows it too
    assert len(again.get_bars(["SPY", "QQQ"], *span)) == 13
    assert src.requests[1][:3] == (
        ("QQQ", "SPY"),
        datetime(2024, 1, 10, 5, tzinfo=UTC),  # only today, not the history again
        datetime(2024, 1, 11, 5, tzinfo=UTC),
    )
    src.data = data
    assert len(again.get_bars(["SPY", "QQQ"], *span)) == 14
    assert requested(src)[2:] == [("QQQ",)]
    again.get_bars(["SPY", "QQQ"], *span)
    assert src.calls == 3  # everything is there


def test_yesterdays_late_bar_is_still_fetched(tmp_path: Path) -> None:
    """The bar of Tuesday the 9th arrives after midnight, when nothing runs: Wednesday's read has it."""
    tuesday = date(2024, 1, 9)
    src = FakeBarSource(daily_bars("SPY", {d: 1.0 for d in JAN if d < tuesday}))
    span = (date(2024, 1, 2), tuesday)
    assert len(make_cache(tmp_path, src, now=fixed_now(tuesday)).get_bars(["SPY"], *span)) == 5
    src.data = daily_bars("SPY", dict.fromkeys(JAN, 1.0))
    wednesday = late_cache(tmp_path, src)
    assert len(wednesday.get_bars(["SPY"], date(2024, 1, 2), TODAY)) == 7
    assert [(r[1].day, r[2].day) for r in src.requests[1:]] == [(9, 11)]  # both days in one request
    wednesday.get_bars(["SPY"], date(2024, 1, 2), TODAY)
    assert len(src.requests) == 2


def test_fridays_late_bar_is_asked_for_until_the_next_session_is_over(tmp_path: Path) -> None:
    """Friday 12 January 2024; Monday the 15th is a holiday, so the next session is Tuesday the 16th."""
    friday = date(2024, 1, 12)
    for day, calls in ((12, 1), (13, 2), (15, 2), (16, 2), (17, 1)):  # its own evening asked once before
        src = FakeBarSource(daily_bars("SPY", {date(2024, 1, 11): 1.0}))
        root = tmp_path / str(day)
        make_cache(root, src, now=fixed_now(friday)).ensure(["SPY"], friday, friday, Timeframe.DAY1, Feed.SIP)
        if day > friday.day:
            later = make_cache(root, src, now=datetime(2024, 1, day, 14, tzinfo=UTC))
            later.ensure(["SPY"], friday, friday, Timeframe.DAY1, Feed.SIP)
        assert src.calls == calls, day


def test_symbols_without_a_bar_today_cost_one_request_and_never_fail_offline(tmp_path: Path) -> None:
    src = FakeBarSource(jan_data())
    many = [f"DEAD{i}" for i in range(150)]
    span = (date(2024, 1, 2), TODAY)
    cache = late_cache(tmp_path, src)
    cache.get_bars([*many, "SPY"], *span)
    assert src.calls == 2
    assert len(cache.get_bars([*many, "SPY"], *span, offline=True)) == 7  # no CacheMissError
    assert cache.missing([*many, "SPY"], *span, Timeframe.DAY1, Feed.SIP) == {}
    cache.ensure([*many, "SPY"], *span, Timeframe.DAY1, Feed.SIP)
    assert src.calls == 4  # one request per 100 symbols, each time someone asks today
    cache.ensure(many, date(2024, 1, 2), date(2024, 1, 9), Timeframe.DAY1, Feed.SIP)
    assert src.calls == 4  # today isn't in the range
    make_cache(tmp_path, None, now=fixed_now(TODAY)).ensure(many, *span, Timeframe.DAY1, Feed.SIP)
    # The next session's evening asks for both days in one go; then this one is over for good.
    wide = (date(2024, 1, 2), date(2024, 1, 12))
    src.requests.clear()
    for later in (date(2024, 1, 11), date(2024, 1, 12), date(2024, 12, 31)):
        evening = make_cache(tmp_path, src, now=fixed_now(later))
        evening.ensure(["DEAD0"], *wide, Timeframe.DAY1, Feed.SIP)
        assert len(evening.get_bars(["DEAD0", "SPY"], *span, offline=True)) == 7
    assert [(r[1].day, r[2].day) for r in src.requests] == [(10, 12), (11, 13)]  # the last day is exclusive


def test_only_todays_daily_bars_are_asked_for_again(tmp_path: Path) -> None:
    span = (date(2024, 1, 9), TODAY)
    src = FakeBarSource(minute_bars("SPY", date(2024, 1, 9)))
    cache = late_cache(tmp_path, src)
    for _ in range(2):  # minute bars: thin symbols have empty sessions all the time
        cache.ensure(["SPY", "THIN"], *span, Timeframe.MIN1, Feed.SIP)
    assert src.calls == 1
    # A half-day is final 16 minutes after 13:00, and its missing bar is asked for again that evening.
    half = date(2024, 11, 29)
    src = FakeBarSource(jan_data())
    for at, calls in (("18:15", 0), ("18:17", 1), ("21:20", 2)):  # UTC
        now = datetime.fromisoformat(f"2024-11-29T{at}:00+00:00")
        make_cache(tmp_path / "h", src, now=now).ensure(["SPY"], half, half, Timeframe.DAY1, Feed.SIP)
        assert src.calls == calls


def test_an_earlier_gap_and_todays_bar_are_fetched_together(tmp_path: Path) -> None:
    src = FakeBarSource(daily_bars("SPY", {d: 1.0 for d in JAN if d < TODAY}))
    cache = late_cache(tmp_path, src)
    cache.ensure(["SPY"], date(2024, 1, 8), TODAY, Timeframe.DAY1, Feed.SIP)
    src.data = daily_bars("SPY", dict.fromkeys(JAN, 1.0))
    assert len(cache.get_bars(["SPY"], date(2024, 1, 2), TODAY)) == 7
    assert [(r[1].day, r[2].day) for r in src.requests[1:]] == [(2, 6), (10, 11)]


def test_unfinished_sessions_are_not_fetched_or_covered(tmp_path: Path) -> None:
    src = FakeBarSource(jan_data())
    # Jan 10 at 20:00 UTC: the session is still open, so the 10th isn't final yet.
    cache = make_cache(tmp_path, src, now=datetime(2024, 1, 10, 20, tzinfo=UTC))
    cache.get_bars(["SPY"], date(2024, 1, 1), date(2024, 1, 31))
    assert src.requests[0][2] == datetime(2024, 1, 10, 5, tzinfo=UTC)  # through Jan 9 only
    later = make_cache(tmp_path, src, now=fixed_now(date(2024, 1, 31)))
    later.get_bars(["SPY"], date(2024, 1, 1), date(2024, 1, 31))
    assert src.requests[1][1] == datetime(2024, 1, 10, 5, tzinfo=UTC)
    # Before any session is final, nothing happens.
    early = make_cache(tmp_path / "e", src, now=datetime(1999, 1, 1, tzinfo=UTC))
    assert early.ensure(["SPY"], date(2024, 1, 1), date(2024, 1, 31), Timeframe.DAY1, Feed.SIP).requests == 0


def test_history_start_limits_requests(tmp_path: Path) -> None:
    src = FakeBarSource(jan_data())
    cache = make_cache(tmp_path, src, history_start=date(2024, 1, 16))
    bars = cache.get_bars(["SPY"], date(2024, 1, 1), date(2024, 1, 31))
    assert src.requests[0][1] == datetime(2024, 1, 16, 5, tzinfo=UTC)
    assert bars.index.get_level_values("timestamp").min() >= pd.Timestamp("2024-01-16", tz="UTC")
    assert cache.available_sessions(Feed.SIP, date(2024, 1, 1), date(2024, 1, 5)) == []


def test_intraday_chunked_by_month_layout_and_extended_hours(tmp_path: Path) -> None:
    jan31, feb1 = date(2024, 1, 31), date(2024, 2, 1)
    data = pd.concat([minute_bars("SPY", jan31), minute_bars("SPY", feb1)])
    pre = data.iloc[:1].copy()
    pre.index = pd.MultiIndex.from_tuples(
        [(pd.Timestamp("2024-01-31 13:00", tz="UTC"), "SPY")], names=data.index.names
    )
    data = pd.concat([data, pre]).sort_index()
    src = FakeBarSource(data)
    cache = make_cache(tmp_path, src)
    regular = cache.get_bars(["SPY"], jan31, feb1, Timeframe.MIN1)
    assert len(regular) == 780
    assert src.calls == 2  # one request per month
    assert cache.partition_path(Feed.SIP, Timeframe.MIN1, "SPY", "2024-01").exists()
    assert cache.partition_path(Feed.SIP, Timeframe.MIN1, "SPY", "2024-02").exists()
    extended = cache.get_bars(["SPY"], jan31, feb1, Timeframe.MIN1, extended_hours=True)
    assert len(extended) == 781
    assert src.calls == 2


def test_writes_merge_into_existing_partition_and_update_hash(tmp_path: Path) -> None:
    src = FakeBarSource(jan_data())
    cache = make_cache(tmp_path, src)
    cache.get_bars(["SPY"], date(2024, 1, 2), date(2024, 1, 5))
    h1 = cache.snapshot_hash(Feed.SIP, Timeframe.DAY1)
    cache.get_bars(["SPY"], date(2024, 1, 2), date(2024, 1, 12))
    assert cache.snapshot_hash(Feed.SIP, Timeframe.DAY1) != h1
    stored = pd.read_parquet(cache.partition_path(Feed.SIP, Timeframe.DAY1, "SPY", "all"))
    assert len(stored) == 9  # Jan 2-12 sessions
    assert cache.manifest.partitions("sip/1Day")[0].rows == 9


def test_symbol_batches(tmp_path: Path) -> None:
    src = FakeBarSource(jan_data())
    cache = make_cache(tmp_path, src, per_request=1)
    cache.get_bars(["SPY", "QQQ"], date(2024, 1, 2), date(2024, 1, 5))
    assert sorted(r[0] for r in src.requests) == [("QQQ",), ("SPY",)]


def test_budget(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    src = FakeBarSource(jan_data())
    with pytest.raises(BudgetExceededError, match="budget"):
        make_cache(tmp_path, src, budget=100).get_bars(["SPY"], date(2024, 1, 1), date(2024, 1, 31))
    assert src.calls == 0
    with caplog.at_level(logging.WARNING):
        make_cache(tmp_path, src, budget=21 * 32 + 50).get_bars(["SPY"], date(2024, 1, 1), date(2024, 1, 31))
    assert "disk budget" in caplog.text


def test_adjusted_bars_point_in_time(tmp_path: Path) -> None:
    closes = {d: (100.0 if d < date(2024, 1, 16) else 50.0) for d in JAN}  # 2-for-1 split on Jan 16
    src = FakeBarSource(daily_bars("X", closes))
    cache = make_cache(tmp_path, src)
    manifest = cache.manifest
    acts = ActionStore(tmp_path, manifest, None, today=lambda: date(2024, 12, 31))
    store_actions(
        acts,
        pd.DataFrame(
            [
                {
                    "id": "1",
                    "symbol": "X",
                    "ex_date": date(2024, 1, 16),
                    "kind": ActionKind.SPLIT.value,
                    "ratio": 2.0,
                    "amount": 0.0,
                    "detail": "",
                }
            ],
            columns=list(ACTION_COLUMNS),
        ),
    )
    manifest.add_coverage("actions", ["X"], date(2016, 1, 1), date(2024, 12, 31))
    adj = cache.get_bars(["X"], date(2024, 1, 1), date(2024, 1, 31), adjusted=True, actions=acts)
    assert set(adj["close"]) == {50.0}
    # As of before the split, prices are untouched (no future information).
    pit = cache.get_bars(
        ["X"], date(2024, 1, 1), date(2024, 1, 12), adjusted=True, actions=acts, as_of=date(2024, 1, 12)
    )
    assert set(pit["close"]) == {100.0}
    # Intraday adjustment uses the daily closes; offline works once cached.
    with pytest.raises(ValueError, match="ActionStore"):
        cache.get_bars(["X"], date(2024, 1, 1), date(2024, 1, 31), adjusted=True)
    off = cache.get_bars(
        ["X"],
        date(2024, 1, 2),
        date(2024, 1, 5),
        adjusted=True,
        actions=acts,
        offline=True,
        as_of=date(2024, 1, 31),
    )
    assert set(off["close"]) == {50.0}


def test_adjusted_intraday(tmp_path: Path) -> None:
    d1, d2 = date(2024, 1, 12), date(2024, 1, 16)
    daily = daily_bars("X", {d1: 100.0, d2: 50.0})
    minutes = pd.concat([minute_bars("X", d1, 100.0), minute_bars("X", d2, 50.0)])
    src = FakeBarSource({Timeframe.DAY1: daily, Timeframe.MIN1: minutes})
    cache = make_cache(tmp_path, src)
    acts = ActionStore(tmp_path, cache.manifest, None)
    store_actions(
        acts,
        pd.DataFrame(
            [
                {
                    "id": "1",
                    "symbol": "X",
                    "ex_date": d2,
                    "kind": ActionKind.SPLIT.value,
                    "ratio": 2.0,
                    "amount": 0.0,
                    "detail": "",
                }
            ],
            columns=list(ACTION_COLUMNS),
        ),
    )
    cache.manifest.add_coverage("actions", ["X"], date(2000, 1, 1), date(2030, 1, 1))
    out = cache.get_bars(["X"], d1, d2, Timeframe.MIN1, adjusted=True, actions=acts)
    assert set(out["close"].round(6)) == {50.0}
    assert out["volume"].max() == 2000.0


def test_helpers() -> None:
    assert dataset_name(Feed.IEX, Timeframe.MIN1) == "iex/1Min"
    assert period_of(Timeframe.MIN5, date(2024, 3, 9)) == "2024-03"
    assert period_of(Timeframe.DAY1, date(2024, 3, 9)) == "all"


def test_read_of_empty_cache(tmp_path: Path) -> None:
    cache = make_cache(tmp_path, None)
    assert cache.read(["SPY"], date(2024, 1, 1), date(2024, 1, 31), Timeframe.DAY1, Feed.SIP).empty


def test_progress_is_reported_per_request_and_file(tmp_path: Path) -> None:
    src = FakeBarSource(jan_data())
    cache = make_cache(tmp_path, src, per_request=1)
    steps: list[int] = []
    cache.progress = lambda: steps.append(src.calls)
    cache.ensure(["SPY", "QQQ"], date(2024, 1, 1), date(2024, 1, 31), Timeframe.DAY1, Feed.SIP)
    assert steps == [1, 1, 2, 2]  # per symbol: the answer and the stored file
    steps.clear()
    cache.read(["SPY", "QQQ", "NONE"], date(2024, 1, 1), date(2024, 1, 31), Timeframe.DAY1, Feed.SIP)
    assert steps == [2, 2]  # the two files there are
