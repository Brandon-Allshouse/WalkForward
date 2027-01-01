"""Feature store: build a feature set's dataset once, versioned by its hash, in Parquet (SPEC §6.2).

`data/features/<set name>-<hash12>/`
    symbols/<SYM>.parquet   decision rows of one symbol: symbol features + labels (resumable build)
    panel.parquet           all symbols, with cross-sectional features, indexed [timestamp, symbol]
    manifest.json           feature names, hash, data hash, rows, label cost, build time
    labels/<name>.parquet   extra label columns added later (`wf features labels`), same index as
                            the panel; `load` joins them, so a new horizon needs no full rebuild

Building runs one symbol at a time (bounded memory): raw minute bars from the cache (offline) ->
point-in-time adjustment factors (as of the build's end date) -> regular minute grid -> symbol
features on every bar -> sampled at the decision grid -> labels -> rows kept only while the symbol
was in the universe that month (point-in-time; core ETFs always). The panel step adds the
cross-sectional features. Labels are stored as `label_*` columns and are never model inputs.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq  # type: ignore[import-untyped]

from walkforward.config import SystemConfig, normal_symbols
from walkforward.data.bars import Timeframe
from walkforward.data.corporate_actions import CacheMissError
from walkforward.data.service import DataContext, universe_path
from walkforward.features.base import Kind, SymbolFrame, daily_frame
from walkforward.features.compute import (
    Membership,
    decision_rows,
    intraday_frame,
    symbol_values,
    with_cross_features,
)
from walkforward.features.registry import FeatureSet
from walkforward.features.volatility import rv_30m
from walkforward.labels.forward_returns import (
    DAILY_HORIZONS,
    INTRADAY_HORIZONS,
    daily_labels,
    intraday_labels,
    round_trip_cost,
    traded_labels,
)
from walkforward.labels.triple_barrier import triple_barrier
from walkforward.research.runner import adjustment_factor
from walkforward.strategies.base import ADJ_FACTOR

LABEL_PREFIX = "label_"
LABELS_DIR = "labels"
TB_HORIZON = 60  # triple-barrier label on the 60-minute horizon
BPS = 1e-4


def label_cost(fset: FeatureSet, system: SystemConfig) -> float:
    """The round-trip cost (a return) the set's labels are net of: its own, else the system's."""
    if fset.config.label_round_trip_bps is not None:
        return fset.config.label_round_trip_bps * BPS
    return round_trip_cost(system.costs.half_spread_bps, system.costs.multiplier)


class FeatureStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    def dir(self, fset: FeatureSet) -> Path:
        return self.root / f"{fset.name}-{fset.hash[:12]}"

    def symbol_path(self, fset: FeatureSet, symbol: str) -> Path:
        return self.dir(fset) / "symbols" / f"{symbol}.parquet"

    def panel_path(self, fset: FeatureSet) -> Path:
        return self.dir(fset) / "panel.parquet"

    def label_path(self, fset: FeatureSet, name: str) -> Path:
        return self.dir(fset) / LABELS_DIR / f"{name}.parquet"

    def extra_labels(self, fset: FeatureSet) -> dict[str, Path]:
        """Label columns kept beside the panel (`labels/*.parquet`), by column name."""
        folder = self.dir(fset) / LABELS_DIR
        found: dict[str, Path] = {}
        for path in sorted(folder.glob("*.parquet")) if folder.exists() else []:
            for name in pq.read_schema(path).names:
                if name.startswith(LABEL_PREFIX):
                    found[name] = path
        return found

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
        in_panel = set(pq.read_schema(self.panel_path(fset)).names)
        extra = {c: p for c, p in self.extra_labels(fset).items() if c not in in_panel}
        wanted = list(extra) if columns is None else [c for c in columns if c in extra]
        base = None if columns is None else [c for c in columns if c not in wanted]
        panel = pd.read_parquet(self.panel_path(fset), columns=base)
        for path in dict.fromkeys(extra[c] for c in wanted):
            panel = panel.join(pd.read_parquet(path, columns=[c for c in wanted if extra[c] == path]))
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
        if normal_symbols(cfg.symbols) == "core":
            self.membership = Membership(pd.DataFrame(columns=["effective_date", "symbol"]), core)
        else:
            uni = pd.read_parquet(universe_path(ctx))
            self.membership = Membership(uni[uni["effective_date"] <= end], core)
        self.cost = label_cost(fset, system)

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

    def _minute(
        self, symbol: str, span: tuple[date, date] | None = None
    ) -> tuple[SymbolFrame, np.ndarray, pd.DataFrame] | None:
        """One symbol's minute frame, its decision rows and the adjusted prices labels are made of.
        `span`: only these days (enough for labels within a session; features need the history)."""
        cfg = self.fset.config
        cache, cal = self.ctx.cache, self.ctx.calendar
        start, end = span or (self.start, self.end)
        bars = cache.get_bars([symbol], start, end, Timeframe.MIN1, feed=cfg.feed, offline=True)
        if bars.empty:
            return None
        actions = self.ctx.actions.read([symbol])
        bars = bars.copy()
        bars[ADJ_FACTOR] = adjustment_factor(self.ctx, bars, actions, Timeframe.MIN1, cfg.feed, start, end)
        frame = intraday_frame(bars.droplevel("symbol"), cal)
        grid = frame.df
        rows = decision_rows(grid, cal, cfg.grid_minutes)
        adj = pd.DataFrame(
            {
                "open": frame.adj("open"), "close": frame.close, "session": grid["session"],
                "traded": grid["stale_minutes"] == 0,
            },
            index=grid.index,
        )  # fmt: skip
        return frame, rows, adj

    def _members(self, symbol: str, frame: SymbolFrame, rows: np.ndarray) -> np.ndarray:
        sessions = [date.fromordinal(int(o)) for o in frame.df["session"].to_numpy()[rows]]
        return np.array([symbol in self.membership.members(d) for d in sessions], dtype=bool)

    def symbol_rows(self, symbol: str) -> pd.DataFrame:
        if self.fset.kind is Kind.DAILY:
            return self.daily_rows(symbol)
        minute = self._minute(symbol)
        if minute is None:
            return pd.DataFrame()
        frame, rows, adj = minute
        grid = frame.df
        cfg = self.fset.config
        values = symbol_values(frame, self.fset)
        labels = intraday_labels(adj, rows, self.cost, INTRADAY_HORIZONS)
        width = rv_30m(frame).to_numpy()[rows] * np.sqrt(TB_HORIZON / 390) * cfg.triple_barrier_width
        labels[f"{LABEL_PREFIX}tb_60m"] = triple_barrier(adj, rows, TB_HORIZON, width)
        out = pd.DataFrame({k: v.to_numpy()[rows] for k, v in values.items()}, index=grid.index[rows])
        out = out.join(labels)
        out.insert(0, "symbol", symbol)
        return out[self._members(symbol, frame, rows)].astype(dict.fromkeys(values, "float32"))

    def build_labels(self, name: str, horizons: Mapping[str, int | None], traded: Sequence[str] = ()) -> Path:
        """Add intraday label columns to a built store without rebuilding it: the same decision rows,
        membership and cost as the panel, written to `labels/<name>.parquet` (joined by `load`).
        `horizons` as in INTRADAY_HORIZONS, `traded` names of TRADED_HORIZONS.
        Build with `end` = the store's manifest end so the rows match the panel's. Each symbol is read
        only for its time in the universe; one whose bars aren't stored gets no label, and is named."""
        if self.fset.kind is Kind.DAILY:
            raise ValueError("extra labels are for intraday sets")
        manifest = self.store.manifest(self.fset)
        if not np.isclose(float(str(manifest["label_cost"])), self.cost):
            raise ValueError(f"label cost {self.cost} differs from the store's {manifest['label_cost']}")
        parts, absent = [], []
        symbols = self.symbols()
        for i, symbol in enumerate(symbols, 1):
            try:
                minute = self._minute(symbol, self.membership.span(symbol, self.start, self.end))
            except CacheMissError:
                absent.append(symbol)
                continue
            if minute is None:
                continue
            frame, rows, adj = minute
            labels = intraday_labels(adj, rows, self.cost, horizons)
            labels = labels.join(traded_labels(adj, rows, self.cost, traded))
            labels.insert(0, "symbol", symbol)
            parts.append(labels[self._members(symbol, frame, rows)])
            self.log(f"[{i}/{len(symbols)}] {symbol}: labels {', '.join([*horizons, *traded])}")
        if absent:
            self.log(f"no labels for {len(absent)} symbols, bars not stored: {', '.join(absent)}")
        if not parts:
            raise ValueError("no rows: is the minute data cached?")
        out = pd.concat(parts)
        out.index.name = "timestamp"
        out = out.set_index("symbol", append=True).sort_index()
        path = self.store.label_path(self.fset, name)
        path.parent.mkdir(parents=True, exist_ok=True)
        out.to_parquet(path)
        return path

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
        panel = with_cross_features(panel.set_index("symbol", append=True).sort_index(), self.fset)
        panel.to_parquet(self.store.panel_path(self.fset))
        return panel
