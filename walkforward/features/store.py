"""Feature store: build a feature set's dataset once, versioned by its hash, in Parquet (SPEC §6.2).

`data/features/<set name>-<hash12>/`
    symbols/<SYM>.parquet   decision rows of one symbol: symbol features + labels (resumable build)
    panel.parquet           all symbols, with cross-sectional features, indexed [timestamp, symbol]
    manifest.json           feature names, hash, data hash, rows, label cost, build time

Building runs one symbol at a time (bounded memory): raw minute bars from the cache (offline) ->
point-in-time adjustment factors (as of the build's end date) -> regular minute grid -> symbol
features on every bar -> sampled at the decision grid -> labels -> rows kept only while the symbol
was in the universe that month (point-in-time; core ETFs always). The panel step adds the
cross-sectional features. Labels are stored as `label_*` columns and are never model inputs.
"""

from __future__ import annotations

import bisect
import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from walkforward.config import SystemConfig
from walkforward.data.bars import Timeframe
from walkforward.data.service import DataContext, universe_path
from walkforward.features.base import Kind, SymbolFrame, daily_frame, minute_grid
from walkforward.features.registry import FeatureSet
from walkforward.features.volatility import rv_30m
from walkforward.labels.forward_returns import (
    DAILY_HORIZONS,
    INTRADAY_HORIZONS,
    daily_labels,
    intraday_labels,
    round_trip_cost,
)
from walkforward.labels.triple_barrier import triple_barrier
from walkforward.research.runner import adjustment_factor
from walkforward.strategies.base import ADJ_FACTOR

LABEL_PREFIX = "label_"
TB_HORIZON = 60  # triple-barrier label on the 60-minute horizon


class FeatureStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    def dir(self, fset: FeatureSet) -> Path:
        return self.root / f"{fset.name}-{fset.hash[:12]}"

    def symbol_path(self, fset: FeatureSet, symbol: str) -> Path:
        return self.dir(fset) / "symbols" / f"{symbol}.parquet"

    def panel_path(self, fset: FeatureSet) -> Path:
        return self.dir(fset) / "panel.parquet"

    def manifest(self, fset: FeatureSet) -> dict[str, object]:
        path = self.dir(fset) / "manifest.json"
        if not path.exists():
            raise FileNotFoundError(
                f"feature set {fset.name} is not built: run `wf features build --set {fset.name}`"
            )
        data: dict[str, object] = json.loads(path.read_text(encoding="utf-8"))
        return data

    def load(
        self,
        fset: FeatureSet,
        *,
        start: date | None = None,
        end: date | None = None,
        columns: list[str] | None = None,
    ) -> pd.DataFrame:
        """The panel (optionally a date range and a column subset), indexed [timestamp, symbol]."""
        self.manifest(fset)
        panel = pd.read_parquet(self.panel_path(fset), columns=columns)
        if start is not None or end is not None:
            days = (
                pd.DatetimeIndex(panel.index.get_level_values("timestamp"))
                .tz_convert("America/New_York")
                .date
            )
            keep = np.ones(len(panel), dtype=bool)
            if start is not None:
                keep &= days >= start
            if end is not None:
                keep &= days <= end
            panel = panel[keep]
        return panel


@dataclass
class BuildReport:
    feature_set: str
    hash: str
    symbols: int
    built: int
    reused: int
    rows: int
    seconds: float
    path: Path

    def line(self) -> str:
        return (
            f"{self.feature_set} ({self.hash[:12]}): {self.rows:,} rows, {self.symbols} symbols "
            f"({self.built} built, {self.reused} reused) in {self.seconds:.0f} s -> {self.path}"
        )


class Membership:
    """Point-in-time universe membership per session (latest monthly list on or before the session)."""

    def __init__(self, universe: pd.DataFrame, always: set[str]) -> None:
        self.dates = sorted(set(universe["effective_date"]))
        self.sets = {d: set(universe.loc[universe["effective_date"] == d, "symbol"]) for d in self.dates}
        self.always = always

    def members(self, session: date) -> set[str]:
        i = bisect.bisect_right(self.dates, session) - 1
        return self.always | (self.sets[self.dates[i]] if i >= 0 else set())

    def symbols_between(self, start: date, end: date) -> list[str]:
        """Every symbol that was a member at some point in `[start, end]`, plus the always-included ones."""
        out = set(self.always)
        for i, d in enumerate(self.dates):
            following = self.dates[i + 1] if i + 1 < len(self.dates) else date.max
            if d <= end and following > start:
                out |= self.sets[d]
        return sorted(out)


class DatasetBuilder:
    def __init__(
        self,
        ctx: DataContext,
        system: SystemConfig,
        fset: FeatureSet,
        store: FeatureStore,
        *,
        end: date,
        log: Callable[[str], None] = lambda _: None,
    ) -> None:
        self.ctx, self.system, self.fset, self.store, self.end, self.log = ctx, system, fset, store, end, log
        cfg = fset.config
        self.start = cfg.start
        core = set(system.universe.core)
        if cfg.symbols == "core":
            self.membership = Membership(pd.DataFrame(columns=["effective_date", "symbol"]), core)
        else:
            uni = pd.read_parquet(universe_path(ctx))
            self.membership = Membership(uni[uni["effective_date"] <= end], core)
        self.cost = round_trip_cost(system.costs.half_spread_bps, system.costs.multiplier)

    def symbols(self) -> list[str]:
        return self.membership.symbols_between(self.start, self.end)

    # ---------------------------------------------------------------- one symbol
    @property
    def timeframe(self) -> Timeframe:
        return Timeframe.DAY1 if self.fset.kind is Kind.DAILY else Timeframe.MIN1

    def daily_rows(self, symbol: str) -> pd.DataFrame:
        """Daily sets: every session is a decision (at its close); labels over 1-5 sessions."""
        cfg = self.fset.config
        bars = self.ctx.cache.get_bars(
            [symbol], self.start, self.end, Timeframe.DAY1, feed=cfg.feed, offline=True
        )
        if bars.empty:
            return pd.DataFrame()
        actions = self.ctx.actions.read([symbol])
        bars = bars.copy()
        bars[ADJ_FACTOR] = adjustment_factor(
            self.ctx, bars, actions, Timeframe.DAY1, cfg.feed, self.start, self.end
        )
        df = daily_frame(bars.droplevel("symbol"))
        frame = SymbolFrame(df, Kind.DAILY)
        values = {f.name: f.symbol_fn(frame) for f in self.fset.symbol_features() if f.symbol_fn is not None}
        adj = pd.DataFrame({"open": frame.adj("open")}, index=df.index)
        labels = daily_labels(adj, self.cost, DAILY_HORIZONS)
        out = pd.DataFrame({k: v.to_numpy() for k, v in values.items()}, index=df.index).join(labels)
        out.insert(0, "symbol", symbol)
        sessions = [date.fromordinal(int(o)) for o in df["session"].to_numpy()]
        member = np.array([symbol in self.membership.members(d) for d in sessions])
        return out[member].astype(dict.fromkeys(values, "float32"))

    def symbol_rows(self, symbol: str) -> pd.DataFrame:
        if self.fset.kind is Kind.DAILY:
            return self.daily_rows(symbol)
        cfg = self.fset.config
        cache, cal = self.ctx.cache, self.ctx.calendar
        bars = cache.get_bars([symbol], self.start, self.end, Timeframe.MIN1, feed=cfg.feed, offline=True)
        if bars.empty:
            return pd.DataFrame()
        actions = self.ctx.actions.read([symbol])
        bars = bars.copy()
        bars[ADJ_FACTOR] = adjustment_factor(
            self.ctx, bars, actions, Timeframe.MIN1, cfg.feed, self.start, self.end
        )
        grid = minute_grid(bars.droplevel("symbol"), cal)
        frame = SymbolFrame(grid, Kind.INTRADAY)
        values = {f.name: f.symbol_fn(frame) for f in self.fset.symbol_features() if f.symbol_fn is not None}
        minute = grid["minute"].to_numpy()
        step = cfg.grid_minutes
        closes = {
            d: cal.open_close(d)[1] for d in {date.fromordinal(int(o)) for o in np.unique(grid["session"])}
        }
        close_ts = pd.DatetimeIndex([closes[date.fromordinal(int(o))] for o in grid["session"]])
        bar_end = pd.DatetimeIndex(grid.index) + pd.Timedelta(minutes=1)
        to_close = ((close_ts - bar_end).total_seconds() / 60).to_numpy()
        decision = ((minute + 1) % step == 0) & (to_close >= step)
        rows = np.flatnonzero(decision)
        adj = pd.DataFrame(
            {"open": frame.adj("open"), "close": frame.close, "session": grid["session"]}, index=grid.index
        )
        labels = intraday_labels(adj, rows, self.cost, INTRADAY_HORIZONS)
        width = rv_30m(frame).to_numpy()[rows] * np.sqrt(TB_HORIZON / 390) * cfg.triple_barrier_width
        labels[f"{LABEL_PREFIX}tb_60m"] = triple_barrier(adj, rows, TB_HORIZON, width)
        out = pd.DataFrame({k: v.to_numpy()[rows] for k, v in values.items()}, index=grid.index[rows])
        out = out.join(labels)
        out.insert(0, "symbol", symbol)
        sessions = [date.fromordinal(int(o)) for o in grid["session"].to_numpy()[rows]]
        member = np.array([symbol in self.membership.members(d) for d in sessions])
        return out[member].astype(dict.fromkeys(values, "float32"))

    # ---------------------------------------------------------------- whole set
    def build(self, *, rebuild: bool = False) -> BuildReport:
        started = time.perf_counter()
        symbols = self.symbols()
        built = reused = 0
        for i, symbol in enumerate(symbols, 1):
            path = self.store.symbol_path(self.fset, symbol)
            if path.exists() and not rebuild:
                reused += 1
                continue
            rows = self.symbol_rows(symbol)
            path.parent.mkdir(parents=True, exist_ok=True)
            rows.to_parquet(path)
            built += 1
            self.log(f"[{i}/{len(symbols)}] {symbol}: {len(rows):,} rows")
        panel = self.assemble(symbols)
        manifest = {
            "feature_set": self.fset.name,
            "hash": self.fset.hash,
            "kind": self.fset.kind.value,
            "features": self.fset.names,
            "helpers": [f.name for f in self.fset.helpers],
            "labels": [c for c in panel.columns if c.startswith(LABEL_PREFIX)],
            "label_cost": self.cost,
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "symbols": len(symbols),
            "rows": len(panel),
            "data_hash": self.ctx.cache.snapshot_hash(self.fset.config.feed, self.timeframe, symbols),
            "built_at": datetime.now(UTC).isoformat(),
        }
        (self.store.dir(self.fset) / "manifest.json").write_text(
            json.dumps(manifest, indent=2), encoding="utf-8"
        )
        return BuildReport(
            self.fset.name, self.fset.hash, len(symbols), built, reused, len(panel),
            time.perf_counter() - started, self.store.dir(self.fset),
        )  # fmt: skip

    def assemble(self, symbols: list[str]) -> pd.DataFrame:
        parts = []
        for symbol in symbols:
            path = self.store.symbol_path(self.fset, symbol)
            if path.exists():
                df = pd.read_parquet(path)
                if not df.empty:
                    parts.append(df)
        if not parts:
            raise ValueError("no rows built: is the minute data fetched?")
        panel = pd.concat(parts)
        panel.index.name = "timestamp"
        panel = panel.set_index("symbol", append=True).sort_index()
        for f in self.fset.cross_features():
            assert f.cross_fn is not None
            panel[f.name] = f.cross_fn(panel).astype("float32")
        helpers = [f.name for f in self.fset.helpers]
        panel = panel.drop(columns=helpers)
        panel.to_parquet(self.store.panel_path(self.fset))
        return panel
