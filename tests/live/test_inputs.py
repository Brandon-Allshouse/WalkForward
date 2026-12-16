"""Live windows from the cache and REST polling (mocked APIs)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path

import pandas as pd
import pytest

from tests.data.conftest import FakeBarSource, minute_bars
from tests.data.mock_api import MockApi, make_context
from walkforward.config import RunConfig
from walkforward.data.bars import Feed
from walkforward.data.live_bars import LiveBars
from walkforward.live.inputs import CacheData
from walkforward.strategies.base import ADJ_FACTOR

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
