"""Forward-return labels net of estimated costs (SPEC §6.1).

A decision is made on the close of bar `i` (the decision bar). As in the backtest, the trade is
entered at the open of the next bar `i + 1` and, for an `h`-minute horizon, exited at the close of
bar `i + h` (the bar whose close is `h` minutes after the decision). The `close` horizon exits at the
session's last bar. Labels never cross a session boundary: a horizon that runs past the close is NaN
(intraday strategies are flat at the close).

`label_<h>` is the gross return minus the estimated round-trip cost; `label_end_<h>` is the time the
label's information ends (the exit bar's close), used to purge overlapping samples in CV.
"""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np
import pandas as pd

BPS = 1e-4
MINUTE_NS = 60_000_000_000
INTRADAY_HORIZONS: dict[str, int | None] = {"15m": 15, "30m": 30, "60m": 60, "close": None}
DAILY_HORIZONS: dict[str, int] = {"1d": 1, "3d": 3, "5d": 5}


def round_trip_cost(half_spread_bps: float, multiplier: float = 1.0) -> float:
    """Estimated round-trip cost as a return (two half-spreads, both sides)."""
    return 2 * half_spread_bps * BPS * multiplier


def daily_labels(
    bars: pd.DataFrame, cost: float, horizons: Mapping[str, int] = DAILY_HORIZONS
) -> pd.DataFrame:
    """Labels for daily decisions (one symbol's adjusted daily bars, one row per session).

    Decided at session t's close; bought at the open of t + 1 (the engine's next-bar fill), held `h`
    sessions: the exit order is decided at the close of t + h and fills at the open of t + h + 1.
    `label_end_<h>` is that exit open's session timestamp.
    """
    opens = bars["open"].to_numpy(dtype=float)
    stamps = pd.DatetimeIndex(bars.index)
    n = len(bars)
    out: dict[str, object] = {}
    for name, h in horizons.items():
        entry = np.full(n, np.nan)
        exit_ = np.full(n, np.nan)
        entry[: n - 1] = opens[1:]
        if n > h + 1:
            exit_[: n - h - 1] = opens[h + 1 :]
        out[f"label_{name}"] = exit_ / entry - 1 - cost
        ends = pd.Series(pd.NaT, index=range(n), dtype="datetime64[ns, UTC]")
        if n > h + 1:
            ends.iloc[: n - h - 1] = stamps[h + 1 :]
        out[f"label_end_{name}"] = pd.DatetimeIndex(ends)
    return pd.DataFrame(out, index=stamps)


def intraday_labels(
    grid: pd.DataFrame,
    decision_rows: np.ndarray,
    cost: float,
    horizons: Mapping[str, int | None] = INTRADAY_HORIZONS,
) -> pd.DataFrame:
    """Labels for the decision bars `decision_rows` (positions in `grid`).

    `grid`: one symbol's regular minute grid (see `features.base.minute_grid`) with adjusted `open` and
    `close` columns and the `session` ordinal; prices are carried forward within each session.
    """
    n = len(grid)
    opens = grid["open"].to_numpy(dtype=float)
    closes = grid["close"].to_numpy(dtype=float)
    session = grid["session"].to_numpy()
    stamps = pd.DatetimeIndex(grid.index).as_unit("ns")  # MINUTE_NS arithmetic below
    # Last row of each session, per row.
    last_of = pd.Series(np.arange(n)).groupby(session).transform("max").to_numpy()
    rows = np.asarray(decision_rows, dtype=np.int64)
    entry_row = rows + 1
    valid_entry = (entry_row < n) & (entry_row <= last_of[rows])
    entry = np.full(len(rows), np.nan)
    entry[valid_entry] = opens[entry_row[valid_entry]]
    out: dict[str, object] = {}
    for name, minutes in horizons.items():
        exit_row = last_of[rows] if minutes is None else rows + minutes
        ok = valid_entry & (exit_row <= last_of[rows]) & (exit_row > rows)
        gross = np.full(len(rows), np.nan)
        gross[ok] = closes[exit_row[ok]] / entry[ok] - 1
        out[f"label_{name}"] = gross - cost
        exit_close = stamps.asi8[np.minimum(exit_row, n - 1)] + MINUTE_NS  # the exit bar's close
        end = pd.DatetimeIndex(pd.to_datetime(exit_close, utc=True)).where(ok)
        out[f"label_end_{name}"] = end
    return pd.DataFrame(out, index=stamps[rows])
