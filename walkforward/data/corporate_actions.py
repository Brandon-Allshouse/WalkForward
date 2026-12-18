"""Local store of corporate actions, fetched only for date ranges not yet covered (SPEC §3.4).

All symbols share one small Parquet file (`<root>/actions/actions.parquet`).
Coverage is tracked in the manifest under the dataset name `actions`, in
calendar days, and never extends past today (future ex-dates may not be
announced yet).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from datetime import UTC, date, datetime
from pathlib import Path

import pandas as pd

from walkforward.data.manifest import Manifest, Partition, file_sha256, gaps
from walkforward.data.sources.base import ACTION_COLUMNS, ActionKind, ActionSource, empty_actions

DATASET = "actions"


class CacheMissError(LookupError):
    """Offline read asked for data that has not been fetched."""


# Alpaca reports unit conversions and acquisition exchange ratios as `unit_splits`. They don't split the
# symbol's shares (PANW 2026-02-11: ratio 2.2005 with no price change), so they're kept as `other`
# (flagged, never price-adjusted). Older cached rows mapped them to `split`: corrected on read.
NON_PRICE_SPLITS = ("unit_splits",)


def normalize_actions(df: pd.DataFrame) -> pd.DataFrame:
    """Actions with `unit_splits` rows as `other`, whatever the cache recorded."""
    if df.empty or "detail" not in df.columns:
        return df
    wrong = (df["kind"] == ActionKind.SPLIT.value) & df["detail"].isin(NON_PRICE_SPLITS)
    if not wrong.any():
        return df
    out = df.copy()
    out.loc[wrong, "kind"] = ActionKind.OTHER.value
    return out


class ActionStore:
    """Fetch-once, read-many store of corporate actions."""

    def __init__(
        self,
        root: Path,
        manifest: Manifest,
        source: ActionSource | None = None,
        *,
        symbols_per_request: int = 100,
        today: Callable[[], date] = lambda: datetime.now(UTC).date(),
    ) -> None:
        self.path = root / DATASET / "actions.parquet"
        self.manifest = manifest
        self.source = source
        self.symbols_per_request = symbols_per_request
        self._today = today

    def missing(self, symbols: Iterable[str], start: date, end: date) -> dict[str, list[tuple[date, date]]]:
        """Uncovered calendar-day ranges per symbol (symbols with none are omitted)."""
        end = min(end, self._today())
        if end < start:
            return {}
        cov = self.manifest.coverage_many(DATASET, symbols)
        out = {s: gaps(start, end, iv) for s, iv in cov.items()}
        return {s: g for s, g in out.items() if g}

    def ensure(self, symbols: Sequence[str], start: date, end: date) -> int:
        """Fetch whatever is missing. Returns the number of API calls made."""
        todo = self.missing(symbols, start, end)
        if not todo:
            return 0
        if self.source is None:
            raise CacheMissError(
                f"corporate actions missing for {len(todo)} symbol(s) and no source configured"
            )
        calls_before = self.source.calls
        by_range: dict[tuple[tuple[date, date], ...], list[str]] = defaultdict(list)
        for symbol, g in todo.items():
            by_range[tuple(g)].append(symbol)
        for ranges, group in by_range.items():
            for i in range(0, len(group), self.symbols_per_request):
                batch = sorted(group[i : i + self.symbols_per_request])
                for s, e in ranges:
                    fetched = self.source.fetch_actions(batch, s, e)
                    self._merge(fetched)
                    self.manifest.add_coverage(DATASET, batch, s, e)
        return self.source.calls - calls_before

    def read(self, symbols: Iterable[str] | None = None) -> pd.DataFrame:
        """Stored actions, optionally for some symbols only (`normalize_actions` applied)."""
        if not self.path.exists():
            return empty_actions()
        df = pd.read_parquet(self.path)
        df["ex_date"] = [d if isinstance(d, date) else pd.Timestamp(d).date() for d in df["ex_date"]]
        if symbols is not None:
            df = df[df["symbol"].isin(set(symbols))]
        return normalize_actions(df.reset_index(drop=True))

    def _merge(self, new: pd.DataFrame) -> None:
        if new.empty:
            return
        old = self.read()
        merged = pd.concat([old, new[list(ACTION_COLUMNS)]], ignore_index=True)
        merged = merged.drop_duplicates(subset=["id", "symbol", "kind", "ex_date"], keep="last")
        merged = merged.sort_values(["symbol", "ex_date", "kind"]).reset_index(drop=True)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        merged.to_parquet(tmp, index=False)
        tmp.replace(self.path)
        self.manifest.record_partition(
            Partition(DATASET, "*", "all", file_sha256(self.path), len(merged), self.path.stat().st_size)
        )
