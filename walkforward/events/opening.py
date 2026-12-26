"""Opening events: what is known `minutes` after each session's open, per symbol (event-driven intraday).

For every session with at least one bar in its opening window `[open, open + minutes)`, one row:

- `known_at`: `open + minutes`, the moment every value in the row is known (the close of the window's
  last bar). Nothing in a row uses a bar that starts at or after `known_at`.
- `open_px`, `high_k`, `low_k`, `close_k`, `volume_k`, `vwap_k`, `bars_k`: the window's first open, its
  range, last close, volume, volume-weighted price and bar count, from the traded feed's minute bars
  (IEX for stocks: train the way you trade).
- `prev_close`: the previous session's official close (SIP daily), *adjusted to this session's share
  basis* with the corporate actions whose ex-date is this session (`(close - cash dividend) / split
  ratio`: a dividend is for each old share, as in the engine), which are announced in
  advance, so a split morning is not a -75% "gap".
- `gap_open`, `gap_k`: `open_px` and `close_k` against `prev_close`.
- `rvol_base`: the mean `volume_k` of the previous `lookback` sessions that had a window (NaN until there
  are `lookback` of them), in this session's share basis (earlier volumes times the splits since, which
  were announced in advance); `rvol`: `volume_k / rvol_base`. Prior sessions only.

The same function feeds the research scan (`events.scan`) and, through `context_columns`, the strategy,
so research and trading compute these numbers one way.
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

from walkforward.data.bars import session_dates
from walkforward.data.calendar import MarketCalendar
from walkforward.data.sources.base import ActionKind

COLUMNS = [
    "known_at", "open_px", "high_k", "low_k", "close_k", "volume_k", "vwap_k", "bars_k",
    "prev_close", "gap_open", "gap_k", "rvol_base", "rvol",
]  # fmt: skip
CONTEXT = ["prev_close", "rvol_base"]  # what a strategy needs from before the session (see context_columns)


def ex_day_adjustments(actions: pd.DataFrame) -> pd.DataFrame:
    """Per ex-date: the split ratio (new shares per old, multiplied; reverse splits are below 1), the cash
    dividend (summed) and `flagged`: a spin-off or other action (merger, ...) whose price effect is not
    modelled, so that session's gap can't be trusted.

    `actions`: one symbol's corporate actions (columns ex_date, kind, ratio, amount)."""
    cols = {"ratio": float, "dividend": float, "flagged": bool}
    if actions.empty:
        return pd.DataFrame({c: pd.Series(dtype=t) for c, t in cols.items()})
    a = actions.assign(ex_date=pd.to_datetime(actions["ex_date"]).dt.date)
    ratio = a[a["kind"] == ActionKind.SPLIT.value].groupby("ex_date")["ratio"].prod()
    dividend = a[a["kind"] == ActionKind.DIVIDEND.value].groupby("ex_date")["amount"].sum()
    flagged = (
        a[a["kind"].isin([ActionKind.SPINOFF.value, ActionKind.OTHER.value])].groupby("ex_date").size() > 0
    )
    out = pd.DataFrame({"ratio": ratio, "dividend": dividend, "flagged": flagged})
    return out.fillna({"ratio": 1.0, "dividend": 0.0, "flagged": False}).astype(cols)


def adjusted_prev_close(
    sessions: list[date], daily_close: pd.Series, adjustments: pd.DataFrame, calendar: MarketCalendar
) -> pd.Series:
    """Each session's previous official close on the session's own share basis (NaN if missing).

    `daily_close`: raw closes indexed by session date."""
    prev = [calendar.previous_session(d) for d in sessions]
    raw = daily_close.reindex(prev).to_numpy(dtype=float)
    adj = adjustments.reindex(sessions)
    ratio = adj["ratio"].fillna(1.0).to_numpy(dtype=float)
    dividend = adj["dividend"].fillna(0.0).to_numpy(dtype=float)
    return pd.Series((raw - dividend) / ratio, index=pd.Index(sessions, name="session"))


def split_basis(sessions: pd.Index, ratios: pd.Series | None) -> np.ndarray:
    """Per session, the product of the split ratios with ex-date on or before it (1 before any split)."""
    r = ratios[ratios != 1.0].sort_index() if ratios is not None else pd.Series(dtype=float)
    if r.empty:
        return np.ones(len(sessions))
    cum = np.cumprod(r.to_numpy(dtype=float))
    pos = np.searchsorted(np.asarray(r.index, dtype=object), np.asarray(sessions, dtype=object), side="right")
    return np.where(pos > 0, cum[np.maximum(pos - 1, 0)], 1.0)


def opening_stats(
    bars: pd.DataFrame,
    prev_close: pd.Series,
    calendar: MarketCalendar,
    minutes: int,
    lookback: int,
    split_ratios: pd.Series | None = None,
) -> pd.DataFrame:
    """One row per session (index `session`) with the columns described in the module docstring.

    `bars`: one symbol's minute bars indexed by bar-start `timestamp` (UTC), raw prices and volumes.
    `prev_close`: `adjusted_prev_close` for those sessions. `split_ratios`: split ratio by ex-date
    (`ex_day_adjustments()["ratio"]`), so relative volume compares like with like across a split."""
    if bars.empty:
        return pd.DataFrame(columns=COLUMNS, index=pd.Index([], name="session"))
    ts = pd.DatetimeIndex(bars.index.get_level_values("timestamp"))
    sessions = session_dates(ts)
    bounds = {d: calendar.open_close(d)[0] for d in pd.unique(sessions) if calendar.is_session(d)}
    opens = pd.DatetimeIndex([bounds.get(d, pd.NaT) for d in sessions])
    in_window = (ts >= opens) & (ts < opens + pd.Timedelta(minutes=minutes))
    w = bars[np.asarray(in_window)]
    if w.empty:
        return pd.DataFrame(columns=COLUMNS, index=pd.Index([], name="session"))
    key = pd.Index(np.asarray(sessions)[np.asarray(in_window)], name="session")
    g = w.groupby(key, sort=True)
    vol = g["volume"].sum()
    out = pd.DataFrame(
        {
            "known_at": pd.DatetimeIndex([bounds[d] for d in vol.index]) + pd.Timedelta(minutes=minutes),
            "open_px": g["open"].first(),
            "high_k": g["high"].max(),
            "low_k": g["low"].min(),
            "close_k": g["close"].last(),
            "volume_k": vol,
            "vwap_k": (w["vwap"] * w["volume"]).groupby(key).sum() / vol.where(vol > 0),
            "bars_k": g.size(),
        }
    )
    out["prev_close"] = prev_close.reindex(out.index).to_numpy(dtype=float)
    out["gap_open"] = out["open_px"] / out["prev_close"] - 1
    out["gap_k"] = out["close_k"] / out["prev_close"] - 1
    basis = split_basis(out.index, split_ratios)
    units = out["volume_k"] / basis  # every session's volume in the first session's shares
    out["rvol_base"] = units.shift(1).rolling(lookback, min_periods=lookback).mean() * basis
    out["rvol"] = out["volume_k"] / out["rvol_base"].where(out["rvol_base"] > 0)
    return out[COLUMNS]


def market_scale(market_volume: pd.Series, venue_volume: pd.Series, lookback: int) -> pd.Series:
    """Per session: the whole market's daily volume over the traded venue's (IEX carries a few %), averaged
    over the previous `lookback` sessions that have both (NaN until then). Prior sessions only.

    Multiplying the venue's minute volume by it estimates the market's minute volume, which is what an
    order actually trades against (fills and participation costs in the engine, `Bar.market_volume`)."""
    both = pd.DataFrame({"market": market_volume, "venue": venue_volume}).dropna()
    ratio = (both["market"] / both["venue"].where(both["venue"] > 0)).dropna().sort_index()
    out = ratio.shift(1).rolling(lookback, min_periods=lookback).mean()
    out.index.name = "session"
    return out.rename("market_scale")


def context_columns(bars: pd.DataFrame, stats: pd.DataFrame) -> pd.DataFrame:
    """`prev_close` and `rvol_base` (known before the session opens) on every bar of `bars`, by session:
    what an opening-event strategy needs beyond the session's own bars.

    `bars`: indexed [timestamp, symbol]; `stats`: `opening_stats` rows indexed [symbol, session]."""
    sessions = session_dates(pd.DatetimeIndex(bars.index.get_level_values("timestamp")))
    key = pd.MultiIndex.from_arrays(
        [bars.index.get_level_values("symbol"), sessions], names=["symbol", "session"]
    )
    ctx = stats[CONTEXT].reindex(key)
    return pd.DataFrame(ctx.to_numpy(dtype=float), index=bars.index, columns=CONTEXT)
