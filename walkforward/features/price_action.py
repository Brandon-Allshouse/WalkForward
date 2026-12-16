"""Family A: price action: what price just did (SPEC §6.2).

Intraday windows stay inside the session (overnight moves are their own features: `gap`,
`ret_prev_day`); multi-day returns compare the current price with earlier sessions' closes.
All prices are split/dividend-adjusted (`SymbolFrame.close`), so returns are true returns.
"""

from __future__ import annotations

import pandas as pd

from walkforward.features.base import (
    Family,
    Kind,
    SymbolFrame,
    in_session_shift,
    mask_window,
    safe_div,
    session_cum,
    session_first,
)
from walkforward.features.registry import register

A, INTRA = Family.PRICE_ACTION, Kind.INTRADAY


def _ret(f: SymbolFrame, n: int) -> pd.Series:
    return f.cached(f"ret_{n}m", lambda: f.close / in_session_shift(f, f.close, n) - 1)


@register("ret_5m", A, INTRA, "5min")
def ret_5m(f: SymbolFrame) -> pd.Series:
    """Return over the last 5 minutes (same session)."""
    return _ret(f, 5)


@register("ret_15m", A, INTRA, "15min")
def ret_15m(f: SymbolFrame) -> pd.Series:
    """Return over the last 15 minutes (same session)."""
    return _ret(f, 15)


@register("ret_30m", A, INTRA, "30min")
def ret_30m(f: SymbolFrame) -> pd.Series:
    """Return over the last 30 minutes (same session)."""
    return _ret(f, 30)


@register("ret_60m", A, INTRA, "60min")
def ret_60m(f: SymbolFrame) -> pd.Series:
    """Return over the last 60 minutes (same session)."""
    return _ret(f, 60)


def session_open(f: SymbolFrame) -> pd.Series:
    return f.cached("session_open", lambda: session_first(f, f.adj("open")))


@register("ret_session", A, INTRA, "session")
def ret_session(f: SymbolFrame) -> pd.Series:
    """Return since the session's first traded price."""
    return f.close / session_open(f) - 1


@register("gap", A, INTRA, "1d")
def gap(f: SymbolFrame) -> pd.Series:
    """Overnight gap: the session's first price vs the previous session's close."""
    return session_open(f) / f.prior_close(1) - 1


@register("ret_prev_day", A, INTRA, "2d")
def ret_prev_day(f: SymbolFrame) -> pd.Series:
    """The previous session's close-to-close return."""
    return f.prior_close(1) / f.prior_close(2) - 1


@register("ret_5d", A, INTRA, "5d")
def ret_5d(f: SymbolFrame) -> pd.Series:
    """Return from the close 5 sessions ago to now."""
    return f.close / f.prior_close(5) - 1


@register("ret_20d", A, INTRA, "20d")
def ret_20d(f: SymbolFrame) -> pd.Series:
    """Return from the close 20 sessions ago to now."""
    return f.close / f.prior_close(20) - 1


@register("range_pos_session", A, INTRA, "session")
def range_pos_session(f: SymbolFrame) -> pd.Series:
    """Position of the price in today's range so far (0 = session low, 1 = session high)."""
    high = session_cum(f, f.adj("high"), "max")
    low = session_cum(f, f.adj("low"), "min")
    return safe_div(f.close - low, high - low)


@register("body_15m", A, INTRA, "15min")
def body_15m(f: SymbolFrame) -> pd.Series:
    """Candle body of the last 15 minutes as a share of its range (+1 strong up, -1 strong down)."""
    start = in_session_shift(f, f.close, 15)
    high = mask_window(f, f.adj("high").rolling(15).max(), 15)
    low = mask_window(f, f.adj("low").rolling(15).min(), 15)
    return safe_div(f.close - start, high - low)
