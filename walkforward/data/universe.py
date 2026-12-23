"""Point-in-time stock universe (SPEC §3.6).

On the first session of each month (the *effective date*), the universe is the
top `top_stocks` candidates by average daily dollar volume (raw close x volume)
over the `dollar_volume_days` sessions ending the session before (the *decision
date*), using only data available at that decision date:

- raw close on the decision date >= `min_price` (raw, not adjusted: a later split
  must not change who qualified back then)
- at least `min_trading_days_since_ipo` sessions with data up to the decision date
- sessions with no bars count as zero dollar volume

Membership holds for the month. On top of it, `tradable_on` drops symbols with a
corporate action in the last `corporate_action_exclusion_days` sessions (a daily
check, so it can't go stale over the month).

Note: data starts at the feed's first date (2016-01-01 for SIP), so no symbol
has 60 sessions of history until about April 2016; the universe starts then.
"""

from __future__ import annotations

import weakref
from bisect import bisect_right
from collections.abc import Iterable, Mapping
from datetime import date

import numpy as np
import pandas as pd

from walkforward.config import UniverseConfig
from walkforward.data.bars import session_dates
from walkforward.data.calendar import MarketCalendar

UNIVERSE_COLUMNS = ("effective_date", "decision_date", "rank", "symbol", "dollar_volume", "close")


def rebalance_dates(calendar: MarketCalendar, start: date, end: date) -> list[date]:
    """First session of each month within `[start, end]`."""
    out: list[date] = []
    for d in calendar.sessions(start, end):
        if not out or (out[-1].year, out[-1].month) != (d.year, d.month):
            out.append(d)
    return out


def symbol_stats(
    daily: pd.DataFrame, sessions: list[date], decision_dates: list[date], window: int
) -> pd.DataFrame:
    """Per decision date: average dollar volume, raw close, and sessions of history (one symbol).

    `daily`: one symbol's raw daily bars, indexed by timestamp (or `[timestamp, symbol]`).
    Uses only bars on or before each decision date.
    """
    if isinstance(daily.index, pd.MultiIndex):
        daily = daily.droplevel("symbol")
    days = session_dates(pd.DatetimeIndex(daily.index))
    close = pd.Series(daily["close"].to_numpy(), index=days)
    dollar = pd.Series((daily["close"] * daily["volume"]).to_numpy(), index=days)
    index = pd.Index(sessions, dtype=object)
    dv = dollar.reindex(index).fillna(0.0)
    adv = dv.rolling(window, min_periods=window).mean()
    traded = close.reindex(index).notna()
    history = traded.cumsum()
    dec = pd.Index(decision_dates, dtype=object)
    return pd.DataFrame(
        {
            "dollar_volume": adv.reindex(dec).to_numpy(),
            "close": close.reindex(dec).to_numpy(),
            "history": history.reindex(dec).fillna(0).to_numpy(),
        },
        index=dec,
    )


def build_universe(
    per_symbol: Iterable[tuple[str, pd.DataFrame]],
    *,
    calendar: MarketCalendar,
    history_start: date,
    start: date,
    end: date,
    config: UniverseConfig,
) -> pd.DataFrame:
    """Monthly universe from `(symbol, raw daily bars)` pairs, streamed one symbol at a time."""
    effective = [d for d in rebalance_dates(calendar, start, end) if d > history_start]
    decisions = [calendar.previous_session(d) for d in effective]
    if not effective:
        return pd.DataFrame(columns=list(UNIVERSE_COLUMNS))
    sessions = calendar.sessions(history_start, decisions[-1])
    eff_by_decision = dict(zip(decisions, effective, strict=True))
    rows: list[dict[str, object]] = []
    for symbol, daily in per_symbol:
        if daily.empty:
            continue
        stats = symbol_stats(daily, sessions, decisions, config.dollar_volume_days)
        ok = (
            (stats["close"] >= config.min_price)
            & (stats["history"] >= config.min_trading_days_since_ipo)
            & (stats["dollar_volume"] > 0)
        )
        sel = stats[ok]
        for decision, dollar_volume, close in zip(sel.index, sel["dollar_volume"], sel["close"], strict=True):
            rows.append(
                {
                    "effective_date": eff_by_decision[decision],
                    "decision_date": decision,
                    "symbol": symbol,
                    "dollar_volume": float(dollar_volume),
                    "close": float(close),
                }
            )
    if not rows:
        return pd.DataFrame(columns=list(UNIVERSE_COLUMNS))
    df = pd.DataFrame(rows).sort_values(
        ["effective_date", "dollar_volume", "symbol"], ascending=[True, False, True]
    )
    df["rank"] = df.groupby("effective_date").cumcount() + 1
    df = df[df["rank"] <= config.top_stocks]
    return df[list(UNIVERSE_COLUMNS)].reset_index(drop=True)


class _Memberships:
    """One indexed universe: its effective dates, and the member lists found so far."""

    def __init__(self, universe: pd.DataFrame) -> None:
        self.frame = weakref.ref(universe)
        self.dates = sorted(set(universe["effective_date"]))
        self.lists: dict[date, list[str]] = {}


_INDEXED: dict[int, _Memberships] = {}  # by id of the frame


def index_members(universe: pd.DataFrame) -> None:
    """Let `members_on` remember this frame's lists: searching it took half of a backtest's time. Its
    answers stay the same; it is forgotten with the frame. The frame must not be changed in place afterwards:
    `members_on` would go on giving the old members (make a changed copy instead)."""
    dates = universe["effective_date"]
    if id(universe) not in _INDEXED and all(type(d) is date for d in dates):
        _INDEXED[id(universe)] = _Memberships(universe)
        weakref.finalize(universe, _INDEXED.pop, id(universe), None)


def members_on(universe: pd.DataFrame, day: date) -> list[str]:
    """Universe members in force on `day` (from the latest effective date on or before it)."""
    known = _INDEXED.get(id(universe))
    if known is None or known.frame() is not universe:
        return _search_members(universe, day)
    i = bisect_right(known.dates, day) - 1
    if i < 0:
        return []
    found = known.lists.get(known.dates[i])
    if found is None:
        found = known.lists[known.dates[i]] = _search_members(universe, day)
    return list(found)


def _search_members(universe: pd.DataFrame, day: date) -> list[str]:
    dates = universe["effective_date"]
    eligible = dates[dates <= day]
    if eligible.empty:
        return []
    latest = eligible.max()
    return list(universe.loc[dates == latest].sort_values("rank")["symbol"])


def tradable_on(
    universe: pd.DataFrame,
    day: date,
    calendar: MarketCalendar,
    action_dates: Mapping[str, set[date]],
    exclusion_days: int,
) -> list[str]:
    """Members on `day`, minus symbols with a corporate action in the last `exclusion_days` sessions.

    The window is the `exclusion_days` sessions ending on `day` (inclusive).
    """
    members = members_on(universe, day)
    if exclusion_days <= 0:
        return members
    window_start = calendar.offset_sessions(day, -(exclusion_days - 1)) if exclusion_days > 1 else day
    return [
        s
        for s in members
        if not ((dates := action_dates.get(s)) and any(window_start <= d <= day for d in dates))
    ]


def turnover(universe: pd.DataFrame) -> pd.Series:
    """Fraction of members replaced at each effective date (a sanity statistic for reports)."""
    out = {}
    prev: set[str] | None = None
    for eff, grp in universe.groupby("effective_date", sort=True):
        cur = set(grp["symbol"])
        out[eff] = np.nan if prev is None else 1 - len(cur & prev) / max(len(cur), 1)
        prev = cur
    return pd.Series(out, dtype="float64")
