"""Hand-built bars and tiny strategies for engine tests."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import date

import pandas as pd

from walkforward.data.bars import Timeframe, daily_timestamp, normalize_bars
from walkforward.data.calendar import MarketCalendar
from walkforward.engine.dataview import DataView
from walkforward.engine.orders import Order
from walkforward.strategies.base import Context, Decision, Horizon, Strategy

CAL = MarketCalendar()


def bars_from(
    symbol: str,
    timestamps: Sequence[pd.Timestamp],
    opens: Sequence[float],
    closes: Sequence[float] | None = None,
    *,
    highs: Sequence[float] | None = None,
    lows: Sequence[float] | None = None,
    volume: float = 1e6,
) -> pd.DataFrame:
    """Bars with explicit prices. high/low default to max/min(open, close)."""
    closes = list(closes) if closes is not None else list(opens)
    highs = list(highs) if highs is not None else [max(o, c) for o, c in zip(opens, closes, strict=True)]
    lows = list(lows) if lows is not None else [min(o, c) for o, c in zip(opens, closes, strict=True)]
    rows = [
        {
            "timestamp": t,
            "symbol": symbol,
            "open": o,
            "high": h,
            "low": lo,
            "close": c,
            "volume": volume,
            "vwap": c,
            "trade_count": 1.0,
        }
        for t, o, h, lo, c in zip(timestamps, opens, highs, lows, closes, strict=True)
    ]
    return normalize_bars(pd.DataFrame(rows).set_index(["timestamp", "symbol"]))


def daily(
    symbol: str,
    sessions: Sequence[date],
    opens: Sequence[float],
    closes: Sequence[float] | None = None,
    **kw: object,
) -> pd.DataFrame:
    return bars_from(symbol, [daily_timestamp(d) for d in sessions], opens, closes, **kw)  # type: ignore[arg-type]


def minutes(
    symbol: str,
    session: date,
    price: Callable[[int], float] | float = 100.0,
    tf: Timeframe = Timeframe.MIN1,
    **kw: object,
) -> pd.DataFrame:
    """Regular-hours bars for one session; `price(i)` gives bar i's open=close."""
    starts = CAL.bar_starts(session, tf)
    px = [price(i) if callable(price) else price for i in range(len(starts))]
    return bars_from(symbol, list(starts), px, px, **kw)  # type: ignore[arg-type]


def sessions(start: date, n: int) -> list[date]:
    out = CAL.sessions(start, date(start.year + 1, 12, 31))
    return out[:n]


class Scripted(Strategy):
    """Returns `script(ctx, data)` each bar."""

    name = "scripted"

    def __init__(
        self,
        script: Callable[[Context, DataView], Decision],
        horizon: Horizon = "swing",
        benchmark: bool = False,
    ) -> None:
        self.script = script
        self.horizon = horizon
        self.benchmark = benchmark

    def on_bar(self, ctx: Context, data: DataView) -> Decision:
        return self.script(ctx, data)


def once(*orders: Order) -> Callable[[Context, DataView], Decision]:
    """Submit the given orders on the first bar only."""
    state = {"done": False}

    def script(ctx: Context, data: DataView) -> Decision:
        if state["done"]:
            return None
        state["done"] = True
        return list(orders)

    return script
