"""What a strategy is allowed to see: history up to the current bar, nothing later (SPEC §4).

`BarStore` holds every bar (plus any precomputed feature columns) as per-symbol
numpy arrays. `DataView` wraps it with a cursor at the current bar's timestamp:
every accessor cuts at the cursor with a binary search, and asking for anything
after it raises `LookaheadError`. Strategies never get a reference to the store.

Precomputed (vectorized) features are sliced the same way, but the slicing can't
undo a feature that was *computed* with future data: features must be causal,
which their truncation tests check (§6.2).
"""

from __future__ import annotations

import math
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd

from walkforward.data.bars import BAR_COLUMNS, NY


class LookaheadError(RuntimeError):
    """A strategy asked for data from after the current bar."""


@dataclass(frozen=True)
class Bar:
    """One bar of one symbol."""

    symbol: str
    timestamp: pd.Timestamp
    open: float
    high: float
    low: float
    close: float
    volume: float
    vwap: float
    trade_count: float
    # The whole market's volume when the bars are one venue's (IEX minute bars carry ~2-3% of it); NaN when
    # `volume` already is the market's. Fills and participation costs are measured against `liquidity`.
    market_volume: float = math.nan

    @property
    def liquidity(self) -> float:
        """The volume the broker fills against and prices participation on."""
        return self.market_volume if self.market_volume > 0 else self.volume


MARKET_VOLUME = "market_volume"


class BarStore:
    """All bars, time-major (for the clock) and per symbol (for history lookups)."""

    def __init__(self, bars: pd.DataFrame) -> None:
        if list(bars.index.names) != ["timestamp", "symbol"]:
            raise ValueError("bars must be indexed by [timestamp, symbol]")
        df = bars.sort_index()
        if df.index.duplicated().any():
            raise ValueError("duplicate (timestamp, symbol) bars")
        self.fields: tuple[str, ...] = tuple(df.columns)
        missing = [c for c in BAR_COLUMNS if c not in self.fields]
        if missing:
            raise ValueError(f"bars missing columns {missing}")
        ts = pd.DatetimeIndex(df.index.get_level_values("timestamp")).tz_convert("UTC").as_unit("ns")
        codes, uniques = pd.factorize(df.index.get_level_values("symbol").astype(str), sort=True)
        self.symbols: tuple[str, ...] = tuple(str(s) for s in uniques)
        # Time-major arrays.
        self.ts = ts.asi8
        self.sym = np.asarray(codes, dtype=np.int64)
        self._names = np.array(self.symbols, dtype=object)[self.sym]  # each row's symbol (the hot path)
        self.values = {f: df[f].to_numpy(dtype=float) for f in self.fields}
        self.timestamps, self._starts = np.unique(self.ts, return_index=True)
        self._ends = np.r_[self._starts[1:], len(self.ts)]
        # Per-symbol row indexes (in time order).
        by_symbol = np.argsort(self.sym, kind="stable")  # time order kept within each symbol
        bounds = np.searchsorted(self.sym[by_symbol], np.arange(len(self.symbols) + 1))
        self.rows: dict[str, np.ndarray] = {
            s: by_symbol[bounds[i] : bounds[i + 1]] for i, s in enumerate(self.symbols)
        }
        self.sym_ts: dict[str, np.ndarray] = {s: self.ts[r] for s, r in self.rows.items()}

    def __len__(self) -> int:
        return len(self.ts)

    def rows_at(self, tick: int) -> range:
        """Row positions of all bars at the clock's `tick`-th timestamp."""
        return range(int(self._starts[tick]), int(self._ends[tick]))

    def bars_at(
        self, tick: int, timestamp: pd.Timestamp, symbols: Collection[str] | None = None
    ) -> list[Bar]:
        """The bars at the clock's `tick`-th timestamp (only those of `symbols`, if given)."""
        start, end = int(self._starts[tick]), int(self._ends[tick])
        v = self.values
        names = self._names[start:end].tolist()
        fields = [*BAR_COLUMNS, *([MARKET_VOLUME] if MARKET_VOLUME in v else [])]
        if symbols is not None:
            rows = [i for i, s in enumerate(names, start) if s in symbols]
            return [Bar(names[i - start], timestamp, *(float(v[f][i]) for f in fields)) for i in rows]
        cols = [v[f][start:end].tolist() for f in fields]
        return [Bar(s, timestamp, *row) for s, *row in zip(names, *cols, strict=True)]

    def closes_at(self, tick: int) -> dict[str, float]:
        """Every symbol's close at the clock's `tick`-th timestamp."""
        start, end = int(self._starts[tick]), int(self._ends[tick])
        closes = self.values["close"][start:end].tolist()
        return dict(zip(self._names[start:end].tolist(), closes, strict=True))

    def symbol_at(self, row: int) -> str:
        return self.symbols[int(self.sym[row])]

    def bar(self, row: int) -> Bar:
        v = self.values
        return Bar(
            self.symbol_at(row),
            pd.Timestamp(int(self.ts[row]), tz="UTC"),
            float(v["open"][row]),
            float(v["high"][row]),
            float(v["low"][row]),
            float(v["close"][row]),
            float(v["volume"][row]),
            float(v["vwap"][row]),
            float(v["trade_count"][row]),
            float(v[MARKET_VOLUME][row]) if MARKET_VOLUME in v else math.nan,
        )


@dataclass(frozen=True)
class CrossSection:
    """Every symbol's bar at exactly the current timestamp: `values[field][i]` belongs to `symbols[i]`."""

    symbols: tuple[str, ...]
    values: dict[str, np.ndarray]

    def __len__(self) -> int:
        return len(self.symbols)

    def get(self, symbol: str, field: str) -> float | None:
        """One symbol's value, or None if it has no bar now."""
        try:
            i = self.symbols.index(symbol)
        except ValueError:
            return None
        return float(self.values[field][i])


class DataView:
    """A strategy's read-only window onto `BarStore`, cut at the current bar."""

    def __init__(self, store: BarStore) -> None:
        self._store = store
        self._now = np.int64(np.iinfo(np.int64).min)

    def _advance(self, now: pd.Timestamp) -> None:
        """Move the cursor (engine only). Time never goes backwards."""
        value = np.int64(pd.Timestamp(now).as_unit("ns").value)
        if value < self._now:
            raise ValueError("the clock cannot go backwards")
        self._now = value

    # ---------------------------------------------------------------- properties
    @property
    def now(self) -> pd.Timestamp:
        return pd.Timestamp(int(self._now), tz="UTC")

    @property
    def session(self) -> date:
        return self.now.tz_convert(NY).date()

    @property
    def symbols(self) -> tuple[str, ...]:
        return self._store.symbols

    @property
    def fields(self) -> tuple[str, ...]:
        return self._store.fields

    # ---------------------------------------------------------------- access
    def _visible(self, symbol: str) -> np.ndarray:
        """Row positions of `symbol`'s bars with timestamp <= now."""
        if symbol not in self._store.rows:
            raise KeyError(f"unknown symbol {symbol!r}")
        cut = np.searchsorted(self._store.sym_ts[symbol], self._now, side="right")
        return self._store.rows[symbol][:cut]

    def values(self, symbol: str, field: str = "close", n: int | None = None) -> np.ndarray:
        """The last `n` values (all if None) of `field` up to now, oldest first."""
        if field not in self._store.values:
            raise KeyError(f"unknown field {field!r}")
        rows = self._visible(symbol)
        if n is not None:
            if n < 0:
                raise ValueError("n must be non-negative")
            rows = rows[len(rows) - n :] if n else rows[:0]
        out: np.ndarray = self._store.values[field][rows]
        return out

    def history(self, symbol: str, field: str = "close", n: int | None = None) -> pd.Series:
        """Like `values`, as a Series indexed by timestamp."""
        rows = self._visible(symbol)
        if n is not None:
            rows = rows[max(0, len(rows) - n) :]
        index = pd.DatetimeIndex(self._store.ts[rows], tz="UTC", name="timestamp")
        return pd.Series(self._store.values[field][rows], index=index, name=field)

    def latest(self, symbol: str) -> Bar | None:
        """The most recent bar at or before now (None if the symbol hasn't traded yet)."""
        rows = self._visible(symbol)
        return self._store.bar(int(rows[-1])) if len(rows) else None

    def current(self, symbol: str) -> Bar | None:
        """The bar at exactly now, if the symbol traded in it."""
        bar = self.latest(symbol)
        return bar if bar is not None and bar.timestamp.value == self._now else None

    def at(self, symbol: str, timestamp: pd.Timestamp) -> Bar | None:
        """The bar at `timestamp`. Raises `LookaheadError` if `timestamp` is after now."""
        value = pd.Timestamp(timestamp).as_unit("ns").value
        if value > self._now:
            raise LookaheadError(f"{symbol} at {timestamp} is after the current bar {self.now}")
        ts = self._store.sym_ts[symbol]
        i = np.searchsorted(ts, value)
        if i < len(ts) and ts[i] == value:
            return self._store.bar(int(self._store.rows[symbol][i]))
        return None

    def cross_section(self, *fields: str) -> CrossSection:
        """All symbols with a bar at exactly now, with the given fields (all if none given).

        One binary search per call instead of one per symbol: the fast path for strategies
        that scan every symbol on every bar. Only the current bar is visible, never a later one.
        """
        store = self._store
        names = fields or store.fields
        for f in names:
            if f not in store.values:
                raise KeyError(f"unknown field {f!r}")
        i = int(np.searchsorted(store.timestamps, self._now))
        if i == len(store.timestamps) or store.timestamps[i] != self._now:
            return CrossSection((), {f: np.empty(0) for f in names})
        rows = store.rows_at(i)
        symbols = tuple(store._names[rows.start : rows.stop].tolist())
        return CrossSection(symbols, {f: store.values[f][rows.start : rows.stop] for f in names})

    def frame(
        self, field: str = "close", n: int | None = None, symbols: Sequence[str] | None = None
    ) -> pd.DataFrame:
        """Wide frame (timestamp x symbol) of `field` for the last `n` bars per symbol."""
        cols = {s: self.history(s, field, n) for s in (symbols or self.symbols)}
        return pd.DataFrame(cols)
