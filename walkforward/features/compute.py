"""Feature computation shared by training (`store.DatasetBuilder`) and serving (the `live_model`
strategy): one code path, so live features equal the training features by construction (§3.5).

- `intraday_frame` / `symbol_values`: one symbol's bars -> its regular minute grid -> every symbol
  feature of the set (causal: truncation-tested per feature);
- `decision_rows`: the decision grid (every `grid_minutes` bars, leaving a full step before the close);
- `with_cross_features`: the cross-sectional features over a panel of decision rows, helpers dropped.
"""

from __future__ import annotations

import bisect
from datetime import date, timedelta

import numpy as np
import pandas as pd

from walkforward.data.calendar import MarketCalendar
from walkforward.features.base import Kind, SymbolFrame, minute_grid
from walkforward.features.registry import FeatureSet


def intraday_frame(bars: pd.DataFrame, calendar: MarketCalendar) -> SymbolFrame:
    """One symbol's minute bars (index: timestamp; raw prices + ADJ_FACTOR) on the full session grid."""
    return SymbolFrame(minute_grid(bars, calendar), Kind.INTRADAY)


def symbol_values(frame: SymbolFrame, fset: FeatureSet) -> dict[str, pd.Series]:
    """Every per-symbol feature (and helper) of the set, on every bar of the frame."""
    return {f.name: f.symbol_fn(frame) for f in fset.symbol_features() if f.symbol_fn is not None}


def decision_rows(grid: pd.DataFrame, calendar: MarketCalendar, grid_minutes: int) -> np.ndarray:
    """Positions of the decision bars: every `grid_minutes`-th minute, with a full step left before
    the close (09:44, 09:59, ... for 15 minutes; a decision is acted on at its bar's close)."""
    minute = grid["minute"].to_numpy()
    sessions = {date.fromordinal(int(o)) for o in np.unique(grid["session"])}
    closes = {d: calendar.open_close(d)[1] for d in sessions}
    close_ts = pd.DatetimeIndex([closes[date.fromordinal(int(o))] for o in grid["session"]])
    bar_end = pd.DatetimeIndex(grid.index) + pd.Timedelta(minutes=1)
    to_close = ((close_ts - bar_end).total_seconds() / 60).to_numpy()
    rows: np.ndarray = np.flatnonzero(((minute + 1) % grid_minutes == 0) & (to_close >= grid_minutes))
    return rows


def with_cross_features(panel: pd.DataFrame, fset: FeatureSet) -> pd.DataFrame:
    """Add the cross-sectional features to a [timestamp, symbol] panel; drop the helper columns."""
    panel = panel.copy()
    for f in fset.cross_features():
        assert f.cross_fn is not None
        panel[f.name] = f.cross_fn(panel).astype("float32")
    return panel.drop(columns=[f.name for f in fset.helpers if f.name in panel.columns])


def live_panel(
    bars: pd.DataFrame, fset: FeatureSet, calendar: MarketCalendar, members: Membership | None = None
) -> pd.DataFrame:
    """The feature rows on the decision bars of `bars` ([timestamp, symbol], raw prices + ADJ_FACTOR), only
    of `members` if given."""
    parts = []
    for symbol in sorted(set(bars.index.get_level_values("symbol"))):
        one: pd.DataFrame = bars.xs(symbol, level="symbol")  # type: ignore[assignment]
        frame = intraday_frame(one, calendar)
        grid = frame.df
        values = symbol_values(frame, fset)
        rows = decision_rows(grid, calendar, fset.config.grid_minutes)
        if not len(rows):
            continue
        part = pd.DataFrame({k: v.to_numpy()[rows] for k, v in values.items()}, index=grid.index[rows])
        if members is not None:
            sessions = [date.fromordinal(int(o)) for o in grid["session"].to_numpy()[rows]]
            part = part[[symbol in members.members(d) for d in sessions]]
        part["symbol"] = symbol
        parts.append(part)
    if not parts:
        return pd.DataFrame()
    panel = pd.concat(parts)
    panel.index.name = "timestamp"
    return with_cross_features(panel.set_index("symbol", append=True).sort_index(), fset)


class Membership:
    """Point-in-time universe membership per session (latest monthly list on or before the session)."""

    def __init__(self, universe: pd.DataFrame, always: set[str]) -> None:
        self.dates = sorted(set(universe["effective_date"]))
        self.sets = {d: set(universe.loc[universe["effective_date"] == d, "symbol"]) for d in self.dates}
        self.always = always

    def members(self, session: date) -> set[str]:
        i = bisect.bisect_right(self.dates, session) - 1
        return self.always | (self.sets[self.dates[i]] if i >= 0 else set())

    def span(self, symbol: str, start: date, end: date) -> tuple[date, date] | None:
        """First and last day in `[start, end]` on which `symbol` was a member (gaps in between included)."""
        if symbol in self.always:
            return start, end
        held = [i for i, d in enumerate(self.dates) if symbol in self.sets[d]]
        if not held:
            return None
        after = held[-1] + 1
        last = self.dates[after] - timedelta(days=1) if after < len(self.dates) else end
        first, last = max(start, self.dates[held[0]]), min(end, last)
        return (first, last) if first <= last else None

    def symbols_between(self, start: date, end: date) -> list[str]:
        """Every symbol that was a member at some point in `[start, end]`, plus the always-included ones."""
        out = set(self.always)
        for i, d in enumerate(self.dates):
            following = self.dates[i + 1] if i + 1 < len(self.dates) else date.max
            if d <= end and following > start:
                out |= self.sets[d]
        return sorted(out)
