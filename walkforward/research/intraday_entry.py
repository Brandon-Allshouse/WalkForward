"""Inputs for daily-signal runs that enter intraday (`RunConfig.intraday_entry`, journal 2026-12-19).

A daily strategy decides on the close and the daily engine fills at the next bar's open, the opening
auction. To enter at another time, the run's daily bars become two points a session (`SESSION_POINT`):

- an *auction* bar at the session's open: open = high = low = close = vwap = the official open, the day's
  volume (what the daily engine fills the open against);
- a *close* bar at the session's close: all prices = the close, the day's volume.

Minute bars of the entry feed (open + 1 minute to open + `minutes`) are added only for the (symbol, session)
pairs the strategy could buy (`entry_candidates`, every swept parameter set: a superset of its entries),
one symbol at a time, plus a clock symbol every session so the entry bar exists even when a pick doesn't
trade in that minute. The venue's minute volume is scaled to the market's (`market_scale`: SIP over the
venue's daily volume, previous sessions only) so fills and participation costs use `Bar.liquidity`.

End-of-day equity matches the daily engine (marks at the close bars); a strategy entering at the auction
reproduces the daily run, and one entering later fills at minute prices (or, with no minute bar left that
session, at the close bar's close).
"""

from __future__ import annotations

import logging
from datetime import date
from typing import Any

import numpy as np
import pandas as pd

from walkforward.config import IntradayEntry, RunConfig
from walkforward.data.bars import BAR_COLUMNS, Feed, Timeframe, session_dates
from walkforward.data.calendar import MarketCalendar
from walkforward.data.corporate_actions import CacheMissError
from walkforward.data.service import DataContext
from walkforward.engine.dataview import MARKET_VOLUME
from walkforward.events.opening import market_scale
from walkforward.research.sweep import grid
from walkforward.strategies.base import ADJ_FACTOR, AUCTION, CLOSE, SESSION_POINT, StrategyEnv
from walkforward.strategies.registry import build_strategy

log = logging.getLogger(__name__)

PRICES = ("open", "high", "low", "close", "vwap")


def _bounds(sessions: pd.Index, calendar: MarketCalendar, which: int) -> np.ndarray:
    """Each row's session open (`which` 0) or close (1) as UTC nanoseconds."""
    unique = sorted(set(sessions))
    stamp = {d: pd.Timestamp(calendar.open_close(d)[which]).tz_convert("UTC").value for d in unique}
    return np.array([stamp[d] for d in sessions], dtype=np.int64)


def session_points(daily: pd.DataFrame, calendar: MarketCalendar) -> pd.DataFrame:
    """Daily bars -> an auction bar at each session's open and a close bar at its close (other columns,
    such as `ADJ_FACTOR`, copied to both). Index [timestamp, symbol], sorted."""
    if daily.empty:
        out = daily.copy()
        out[SESSION_POINT] = pd.Series(dtype=float)
        return out
    sessions = session_dates(pd.DatetimeIndex(daily.index.get_level_values("timestamp")))
    symbols = daily.index.get_level_values("symbol")
    frames = []
    for which, point, price in ((0, AUCTION, "open"), (1, CLOSE, "close")):
        part = daily.copy()
        for column in PRICES:
            part[column] = daily[price].to_numpy()
        part[SESSION_POINT] = point
        ts = pd.DatetimeIndex(_bounds(sessions, calendar, which), tz="UTC")
        part.index = pd.MultiIndex.from_arrays([ts, symbols], names=["timestamp", "symbol"])
        frames.append(part)
    return pd.concat(frames).sort_index(level=["timestamp", "symbol"])


def entry_window(bars: pd.DataFrame, calendar: MarketCalendar, minutes: int) -> np.ndarray:
    """Mask of minute bars starting in [open + 1 minute, open + `minutes`)."""
    if bars.empty:
        return np.zeros(0, dtype=bool)
    ts = pd.DatetimeIndex(bars.index.get_level_values("timestamp")).tz_convert("UTC").as_unit("ns")
    opens = _bounds(session_dates(ts), calendar, 0)
    offset = ts.asi8 - opens
    minute = pd.Timedelta(minutes=1).value
    mask: np.ndarray = (offset >= minute) & (offset < minutes * minute)
    return mask


def check_entry_bounds(run: RunConfig, shorting_enabled: bool = False) -> None:
    """Every swept parameter set must enter inside the loaded window, and the strategy must name its
    candidates (`entry_candidates`)."""
    f = run.intraday_entry
    if f is None:
        return
    env = StrategyEnv(shorting_enabled=shorting_enabled)
    for params in grid(run.params, run.sweep):
        strategy = build_strategy(run.strategy, params, env)
        if not hasattr(strategy, "entry_candidates"):
            raise ValueError(f"strategy {run.strategy!r} can't run intraday entries (no entry_candidates)")
        minutes = int(getattr(strategy.p, "entry_minutes", 0))
        if minutes >= f.minutes:
            raise ValueError(
                f"entry at open + {minutes} minutes is outside the loaded window "
                f"({f.minutes} minutes; {params})"
            )


def candidates(run: RunConfig, daily: pd.DataFrame, env: StrategyEnv) -> dict[str, set[date]]:
    """Sessions each symbol could be bought in, over every swept parameter set."""
    out: dict[str, set[date]] = {}
    for params in grid(run.params, run.sweep):
        strategy: Any = build_strategy(run.strategy, params, env)
        for symbol, session in strategy.entry_candidates(daily):
            out.setdefault(str(symbol), set()).add(session)
    return out


def _by_session(daily: pd.DataFrame) -> pd.Series:
    idx = session_dates(pd.DatetimeIndex(daily.index.get_level_values("timestamp")))
    return pd.Series(daily["volume"].to_numpy(dtype=float), index=idx)


def _daily_volume(
    ctx: DataContext, symbol: str, begins: tuple[date, ...], last: date, feed: Feed
) -> pd.Series | None:
    """Daily volume by session up to `last`, from the first of `begins` that is cached; None if none is."""
    for begin in begins:
        try:
            bars = ctx.cache.get_bars([symbol], begin, last, Timeframe.DAY1, feed=feed, offline=True)
        except CacheMissError:
            continue
        return _by_session(bars)
    return None


def market_scales(ctx: DataContext, f: IntradayEntry, symbol: str, first: date, last: date) -> pd.Series:
    """`market_scale` by session for `[first, last]` (SIP over `f.feed` daily volume, the previous
    `scale_lookback` sessions only), with the lookback's history loaded before `first`. Empty if the
    daily bars aren't cached (the engine then fills against the venue's own, smaller volume)."""
    try:
        begin = ctx.calendar.offset_sessions(first, -(f.scale_lookback + 1))
    except (ValueError, IndexError):
        begin = first
    sip = _daily_volume(ctx, symbol, (begin, first), last, Feed.SIP)
    venue = _daily_volume(ctx, symbol, (begin, first), last, f.feed)
    if sip is None or venue is None:
        return pd.Series(dtype=float)
    return market_scale(sip, venue, f.scale_lookback)


def _minute_chunk(
    ctx: DataContext, f: IntradayEntry, symbol: str, days: list[date], scale: bool, scales: pd.Series
) -> pd.DataFrame | None:
    """Entry-window minute bars of `symbol` on `days` (one month's sessions); None if not cached. The
    market scale comes from `scales` (the whole span's) when it covers these days, else this month's."""
    first, last = days[0], days[-1]
    try:
        b = ctx.cache.get_bars([symbol], first, last, Timeframe.MIN1, feed=f.feed, offline=True)
    except CacheMissError:
        return None
    b = b[entry_window(b, ctx.calendar, f.minutes)]
    sessions = session_dates(pd.DatetimeIndex(b.index.get_level_values("timestamp")))
    keep = np.isin(sessions, days)
    b, sessions = b[keep], sessions[keep]
    b = b[list(BAR_COLUMNS)].copy()
    b[MARKET_VOLUME] = np.nan
    if scale and len(b):
        if scales.empty:
            scales = market_scales(ctx, f, symbol, first, last)
        per_bar = scales.reindex(sessions).to_numpy(dtype=float)
        b[MARKET_VOLUME] = b["volume"].to_numpy(dtype=float) * per_bar
    return b


def _minute_part(
    ctx: DataContext,
    f: IntradayEntry,
    symbol: str,
    wanted: set[date] | None,
    start: date,
    end: date,
    scale: bool,
) -> pd.DataFrame | None:
    """One symbol's entry-window minute bars on `wanted` sessions (every session in `[start, end]` if None),
    with the market volume if `scale`. Loaded a month at a time, so a month the feed hasn't cached only
    loses that month. None if nothing is cached."""
    days = sorted(wanted) if wanted is not None else ctx.calendar.sessions(start, end)
    months: dict[tuple[int, int], list[date]] = {}
    for d in days:
        months.setdefault((d.year, d.month), []).append(d)
    whole = market_scales(ctx, f, symbol, days[0], days[-1]) if scale and days else pd.Series(dtype=float)
    chunks = (_minute_chunk(ctx, f, symbol, m, scale, whole) for m in months.values())
    parts = [p for p in chunks if p is not None]
    return pd.concat(parts) if parts else None


def entry_bars(
    ctx: DataContext,
    run: RunConfig,
    daily: pd.DataFrame,
    env: StrategyEnv,
    start: date,
    end: date,
) -> tuple[pd.DataFrame, list[str], pd.DataFrame]:
    """The run's bars (session points + sparse minute bars + the clock), the symbols added (the clock)
    and the candidates loaded (index [symbol, session], column `minute_bars`)."""
    f = run.intraday_entry
    if f is None:
        raise ValueError("not an intraday-entry run")
    wanted = candidates(run, daily, env)
    points = session_points(daily, ctx.calendar)
    factor = (
        pd.Series(
            daily[ADJ_FACTOR].to_numpy(dtype=float),
            index=pd.MultiIndex.from_arrays(
                [
                    daily.index.get_level_values("symbol").astype(str),
                    session_dates(pd.DatetimeIndex(daily.index.get_level_values("timestamp"))),
                ]
            ),
        )
        if ADJ_FACTOR in daily.columns
        else None
    )
    frames = [points]
    rows: list[tuple[str, date, int]] = []
    for symbol in sorted(wanted):
        part = _minute_part(ctx, f, symbol, wanted[symbol], start, end, scale=True)
        counts: pd.Series = pd.Series(dtype=int)
        if part is not None and len(part):
            sessions = session_dates(pd.DatetimeIndex(part.index.get_level_values("timestamp")))
            counts = pd.Series(1, index=sessions).groupby(level=0).sum()
            key = pd.MultiIndex.from_arrays([[symbol] * len(part), sessions])
            part[ADJ_FACTOR] = factor.reindex(key).fillna(1.0).to_numpy() if factor is not None else 1.0
            part[SESSION_POINT] = np.nan
            frames.append(part)
        rows.extend((symbol, d, int(counts.get(d, 0))) for d in sorted(wanted[symbol]))
    added: list[str] = []
    if f.clock_symbol not in wanted:
        clock = _minute_part(ctx, f, f.clock_symbol, None, start, end, scale=False)
        if clock is None or clock.empty:
            raise ValueError(f"no {f.feed} minute bars for the clock symbol {f.clock_symbol}")
        clock[ADJ_FACTOR] = 1.0
        clock[SESSION_POINT] = np.nan
        frames.append(clock)
        added.append(f.clock_symbol)
    bars = pd.concat(frames).sort_index(level=["timestamp", "symbol"])
    loaded = pd.DataFrame(
        {"minute_bars": [r[2] for r in rows]},
        index=pd.MultiIndex.from_tuples([(r[0], r[1]) for r in rows], names=["symbol", "session"]),
    )
    log.info(
        "intraday entry: %d candidate (symbol, session) pairs, %d without minute bars",
        len(loaded), int((loaded["minute_bars"] == 0).sum()),
    )  # fmt: skip
    return bars, added, loaded
