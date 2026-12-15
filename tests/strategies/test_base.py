"""Tests for the strategy interface and context."""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from walkforward.data.calendar import MarketCalendar
from walkforward.engine.dataview import DataView
from walkforward.strategies.base import Context, Decision, Strategy


class Minimal(Strategy):
    def on_bar(self, ctx: Context, data: DataView) -> Decision:
        return None


def test_defaults() -> None:
    s = Minimal()
    assert s.horizon == "swing"
    assert not s.benchmark
    assert s.prepare(pd.DataFrame()) is None
    ctx = Context(MarketCalendar())
    s.on_start(ctx)
    s.on_end(ctx)


def test_abstract() -> None:
    with pytest.raises(TypeError):
        Strategy()  # type: ignore[abstract]


def test_context_helpers() -> None:
    ctx = Context(MarketCalendar(), positions={"SPY": 10.0})
    ctx.session = date(2024, 11, 29)  # half-day: closes 18:00 UTC
    ctx.timestamp = pd.Timestamp("2024-11-29 17:30", tz="UTC")
    assert ctx.minutes_to_close() == 30
    assert ctx.position("SPY") == 10.0
    assert ctx.position("QQQ") == 0.0
    ctx.log("hello")
    assert ctx.messages == ["2024-11-29T17:30:00+00:00 hello"]
