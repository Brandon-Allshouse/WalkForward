"""The opening scan (`wf events scan`): `opening_stats` for every universe symbol and session, point-in-time.

Reads the local cache only (offline) up to `end` (the research cutoff: never the holdout). One symbol at a
time (bounded memory): its traded-feed minute bars, its official daily closes, its corporate actions.
Each row also says whether the symbol was a universe member that session (point-in-time membership, the
same `Membership` the feature store uses), the market-volume scale (`market_scale`: SIP over feed daily
volume, prior sessions), and whether the session's gap can't be trusted (`flagged`): a
spin-off or other unmodelled action, or a split day whose adjusted gap is still beyond
`events.split_gap_guard` (the prices don't show the recorded split).

With a `RelativeGapConfig` (`wf events scan` loads `configs/events/relative_gaps.yaml`), the table also
gets the relative gaps (`events.relative`: the gap net of SPY's and the sector ETF's over the same window).

Output: `<store_dir>/opening_<minutes>m.parquet`, indexed [symbol, session], plus a manifest
(`opening_<minutes>m.json`: format `version`, window, lookback, feed, period, rows, symbols, skipped, the
relative-gap settings and their hash, the table's hash). Version 2 added the relative gaps; the runner
refuses a relative-gap run on an older table.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path

import pandas as pd

from walkforward.config import SystemConfig, config_hash
from walkforward.data.bars import Feed, Timeframe, session_dates
from walkforward.data.corporate_actions import CacheMissError
from walkforward.data.service import DataContext, universe_path
from walkforward.events.opening import adjusted_prev_close, ex_day_adjustments, market_scale, opening_stats
from walkforward.events.relative import RelativeGapConfig, relative_gaps
from walkforward.events.store import events_path, table_name
from walkforward.features.compute import Membership
from walkforward.research.runner import frame_hash

SCAN_VERSION = 2  # 2: relative gaps (`events.relative`)


@dataclass
class ScanReport:
    path: Path
    rows: int
    symbols: int
    skipped: list[str] = field(default_factory=list)
    seconds: float = 0.0

    def line(self) -> str:
        text = (
            f"opening scan: {self.rows:,} rows, {self.symbols} symbols -> {self.path} ({self.seconds:.0f} s)"
        )
        return text + (
            f"; skipped {len(self.skipped)}: {', '.join(self.skipped[:5])}" if self.skipped else ""
        )


class OpeningScan:
    def __init__(
        self,
        ctx: DataContext,
        system: SystemConfig,
        *,
        end: date,
        minutes: int | None = None,
        relative: RelativeGapConfig | None = None,
        log: Callable[[str], None] = lambda _: None,
    ) -> None:
        self.ctx, self.system, self.end, self.log = ctx, system, end, log
        self.relative = relative
        cfg = system.events
        self.minutes = minutes or cfg.minutes
        self.lookback, self.feed, self.store_dir = cfg.lookback, cfg.feed, cfg.store_dir
        self.split_gap_guard = cfg.split_gap_guard
        self.start = cfg.start
        core = set(system.universe.core)
        path = universe_path(ctx)
        uni = pd.read_parquet(path) if path.exists() else pd.DataFrame(columns=["effective_date", "symbol"])
        self.membership = Membership(uni[uni["effective_date"] <= end], core)

    def symbols(self) -> list[str]:
        return self.membership.symbols_between(self.start, self.end)

    def scan_symbol(self, symbol: str) -> pd.DataFrame:
        """One symbol's rows (index: session), with `member` and `flagged`."""
        cache, cal = self.ctx.cache, self.ctx.calendar
        bars = cache.get_bars([symbol], self.start, self.end, Timeframe.MIN1, feed=self.feed, offline=True)
        if bars.empty:
            return pd.DataFrame()
        bars = bars.droplevel("symbol")
        first = cal.previous_session(self.start)
        daily = cache.get_bars([symbol], first, self.end, Timeframe.DAY1, feed=Feed.SIP, offline=True)
        closes = pd.Series(
            daily["close"].to_numpy(dtype=float),
            index=session_dates(pd.DatetimeIndex(daily.index.get_level_values("timestamp"))),
        )
        adjustments = ex_day_adjustments(self.ctx.actions.read([symbol]))
        sessions = sorted(set(session_dates(pd.DatetimeIndex(bars.index))))
        out = self._stats(bars, sessions, closes, adjustments)
        split_day = (adjustments["ratio"].reindex(out.index).fillna(1.0) != 1.0).to_numpy()
        implausible = split_day & (out["gap_open"].abs() > self.split_gap_guard).to_numpy()
        if implausible.any():  # a split the prices don't show: don't let it rescale prices or volumes either
            bad = list(out.index[implausible])
            adjustments = adjustments.copy()
            adjustments.loc[bad, "ratio"] = 1.0
            out = self._stats(bars, sessions, closes, adjustments)
        out["market_scale"] = self._market_scale(symbol, daily, first).reindex(out.index).to_numpy()
        flagged = adjustments["flagged"].reindex(out.index).fillna(False).astype(bool).to_numpy()
        out["member"] = [symbol in self.membership.members(d) for d in out.index]
        out["flagged"] = flagged | implausible  # an unmodelled action, or a split the prices don't show
        return out

    def _market_scale(self, symbol: str, sip_daily: pd.DataFrame, first: date) -> pd.Series:
        """`market_scale` from the official (SIP) and the traded feed's daily volumes; empty if the
        feed's daily bars aren't cached (the engine then falls back to the feed's own, smaller volume)."""
        try:
            venue = self.ctx.cache.get_bars(
                [symbol], first, self.end, Timeframe.DAY1, feed=self.feed, offline=True
            )
        except CacheMissError:
            return pd.Series(dtype=float)

        def by_session(daily: pd.DataFrame) -> pd.Series:
            idx = session_dates(pd.DatetimeIndex(daily.index.get_level_values("timestamp")))
            return pd.Series(daily["volume"].to_numpy(dtype=float), index=idx)

        return market_scale(by_session(sip_daily), by_session(venue), self.lookback)

    def _stats(
        self, bars: pd.DataFrame, sessions: list[date], closes: pd.Series, adjustments: pd.DataFrame
    ) -> pd.DataFrame:
        prev = adjusted_prev_close(sessions, closes, adjustments, self.ctx.calendar)
        return opening_stats(bars, prev, self.ctx.calendar, self.minutes, self.lookback, adjustments["ratio"])

    def run(self) -> ScanReport:
        started = datetime.now(UTC)
        symbols = self.symbols()
        parts: list[pd.DataFrame] = []
        skipped: list[str] = []
        for i, symbol in enumerate(symbols, 1):
            try:
                rows = self.scan_symbol(symbol)
            except (CacheMissError, FileNotFoundError) as exc:  # missing cache coverage (bugs still raise)
                skipped.append(f"{symbol} ({type(exc).__name__})")
                continue
            if len(rows):
                parts.append(rows.assign(symbol=symbol).set_index("symbol", append=True))
            self.log(f"[{i}/{len(symbols)}] {symbol}: {len(rows):,} sessions")
        if not parts:
            raise ValueError("no rows: is the minute data cached?")
        table = pd.concat(parts).reorder_levels(["symbol", "session"]).sort_index()
        if self.relative is not None:
            table = relative_gaps(table, self.relative)
        self.store_dir.mkdir(parents=True, exist_ok=True)
        path = events_path(self.store_dir, self.minutes)
        table.to_parquet(path)
        seconds = (datetime.now(UTC) - started).total_seconds()
        n_symbols = int(table.index.get_level_values("symbol").nunique())
        relative = (
            {**self.relative.model_dump(mode="json", exclude={"sectors"}), "hash": config_hash(self.relative)}
            if self.relative is not None
            else None
        )
        manifest = {
            "version": SCAN_VERSION if self.relative is not None else 1,
            "minutes": self.minutes, "lookback": self.lookback, "feed": self.feed.value,
            "start": self.start.isoformat(), "end": self.end.isoformat(), "rows": len(table),
            "symbols": n_symbols, "skipped": skipped, "relative": relative,
            "hash": frame_hash(table), "built_at": started.isoformat(timespec="seconds"),
        }  # fmt: skip
        (self.store_dir / f"{table_name(self.minutes)}.json").write_text(
            json.dumps(manifest, indent=2), encoding="utf-8"
        )
        return ScanReport(path, len(table), n_symbols, skipped, seconds)
