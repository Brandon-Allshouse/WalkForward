"""Daily market-regime signals for regime gates (`walkforward/strategies/regime_gate.py`).

Each function takes daily closes (index: session dates, ascending) and returns a value per session
computed from that session's close and earlier ones only. A gate trading on session d must read the
value of the session *before* d (`lag_one_session`), so it is known before d's open.

Closes should be adjusted (`base.adjusted_close`): every signal here is scale invariant (ratios,
returns, ranks), so split/dividend factors as of the run's end give point-in-time values.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

import numpy as np
import pandas as pd

from walkforward.data.bars import session_dates
from walkforward.strategies.base import adjusted_close


def daily_closes(bars: pd.DataFrame) -> pd.DataFrame:
    """Each session's last adjusted close per symbol (sessions x symbols), from bars of any size.

    On minute bars the last bar of a session stands in for its close (what a live gate would see).
    """
    if bars.empty:
        return pd.DataFrame(dtype=float)
    adj = adjusted_close(bars)
    days = session_dates(pd.DatetimeIndex(bars.index.get_level_values("timestamp")))
    frame = pd.DataFrame(
        {
            "session": days,
            "symbol": bars.index.get_level_values("symbol"),
            "ts": bars.index.get_level_values("timestamp"),
            "close": adj.to_numpy(dtype=float),
        }
    ).sort_values(["session", "symbol", "ts"])
    last = frame.groupby(["session", "symbol"], sort=True)["close"].last()
    wide = last.unstack("symbol").sort_index()
    wide.index = pd.Index(list(wide.index), name="session")
    return wide


def trend_gap(close: pd.Series, window: int) -> pd.Series:
    """Close / its `window`-session simple moving average - 1 (NaN until `window` closes exist)."""
    return close / close.rolling(window, min_periods=window).mean() - 1


def realized_vol(close: pd.Series, window: int, periods_per_year: int) -> pd.Series:
    """Annualized standard deviation (ddof 1) of the last `window` daily log returns."""
    logret = pd.Series(np.log(close.to_numpy(dtype=float)), index=close.index).diff()
    out: pd.Series = logret.rolling(window, min_periods=window).std(ddof=1) * np.sqrt(periods_per_year)
    return out


def trailing_rank(x: pd.Series, window: int) -> pd.Series:
    """Share of the last `window` values (current one included) that are <= the current value.

    1.0: the highest of the window. NaN until `window` finite values exist.
    """

    values = x.to_numpy(dtype=float)
    out = np.full(len(values), np.nan)
    if len(values) >= window:
        windows = np.lib.stride_tricks.sliding_window_view(values, window)
        share = (windows <= windows[:, -1:]).mean(axis=1)
        out[window - 1 :] = np.where(np.isfinite(windows).all(axis=1), share, np.nan)
    return pd.Series(out, index=x.index, name=x.name)


def trailing_median(x: pd.Series, window: int) -> pd.Series:
    """Median of the last `window` values (current one included); NaN until `window` finite values exist."""
    out: pd.Series = x.rolling(window, min_periods=window).median()
    return out


def drawdown(close: pd.Series, window: int) -> pd.Series:
    """Close / the highest close of the last `window` sessions (current included) - 1 (<= 0)."""
    return close / close.rolling(window, min_periods=window).max() - 1


def breadth(
    closes: pd.DataFrame,
    window: int,
    min_symbols: int,
    members: Callable[[date], set[str]] | None = None,
) -> pd.Series:
    """Share of symbols whose close is above their `window`-session moving average.

    Only symbols with a full window count; with `members`, only that session's members (point in
    time). NaN when fewer than `min_symbols` symbols count.
    """
    if closes.empty:
        return pd.Series(dtype=float)
    sma = closes.rolling(window, min_periods=window).mean()
    valid = sma.notna() & closes.notna()
    if members is not None:
        mask = pd.DataFrame(
            [[s in members(d) for s in closes.columns] for d in closes.index],
            index=closes.index,
            columns=closes.columns,
        )
        valid &= mask
    above = (closes > sma) & valid
    count = valid.sum(axis=1)
    share = above.sum(axis=1) / count.where(count > 0)
    return share.where(count >= min_symbols)


def lag_one_session(values: pd.Series) -> pd.Series:
    """The value known before each session's open: the previous session's (NaN for the first)."""
    return values.shift(1)
