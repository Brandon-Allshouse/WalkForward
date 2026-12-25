"""Local store of corporate actions, fetched only for date ranges not yet covered (SPEC §3.4).

All symbols share one small Parquet file (`<root>/actions/actions.parquet`).
Coverage is tracked in the manifest under the dataset name `actions`, in
calendar days, and never extends past today (future ex-dates may not be
announced yet).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from copy import copy
from datetime import UTC, date, datetime
from pathlib import Path

import pandas as pd

from walkforward.data.added_actions import not_listed, with_added
from walkforward.data.calendar import MarketCalendar
from walkforward.data.manifest import Manifest, Partition, file_sha256, gaps
from walkforward.data.sources.base import (
    ACTION_COLUMNS,
    STOCK_DIVIDEND,
    ActionKind,
    ActionSource,
    empty_actions,
)

DATASET = "actions"


class CacheMissError(LookupError):
    """Offline read asked for data that has not been fetched."""


# Alpaca reports unit conversions and acquisition exchange ratios as `unit_splits`. They don't split the
# symbol's shares (PANW 2026-02-11: ratio 2.2005 with no price change), so they're kept as `other`
# (flagged, never price-adjusted). Older cached rows mapped them to `split`: corrected on read.
NON_PRICE_SPLITS = ("unit_splits",)
FIX_COLUMNS = ("id", "symbol", "ex_date", "kind", "fix")  # fix: drop | flag


def normalize_actions(df: pd.DataFrame) -> pd.DataFrame:
    """Corrected on read, whatever the cache recorded: `unit_splits` rows as `other`, stock dividends with
    their real ratio (they were stored one too high), and a split filed twice counted once."""
    if df.empty or "detail" not in df.columns:
        return df
    split = df["kind"] == ActionKind.SPLIT.value
    wrong = split & df["detail"].isin(NON_PRICE_SPLITS)
    doubled = split & (df["detail"] == "stock_dividends")
    if wrong.any() or doubled.any():
        df = df.copy()
        df.loc[wrong, "kind"] = ActionKind.OTHER.value
        high = doubled & (df["ratio"] >= 2)
        df.loc[high, "ratio"] = (df.loc[high, "ratio"] - 1).round(9)
        df.loc[doubled, "detail"] = STOCK_DIVIDEND
        split = split & ~wrong
    again = split & df.assign(ratio=df["ratio"].round(6))[split].duplicated(
        ["symbol", "ex_date", "ratio"]
    ).reindex(df.index, fill_value=False)
    return df[~again].reset_index(drop=True) if again.any() else df


def share_changes(actions: pd.DataFrame) -> pd.DataFrame:
    """The actions after which an order's number of shares or its symbol is wrong: splits, reverse splits,
    stock dividends and new symbols. Not a ratio of 1, nor a name change that keeps the symbol."""
    if actions.empty:
        return actions
    split = (actions["kind"] == ActionKind.SPLIT.value) & ((actions["ratio"] - 1).abs() > 1e-9)
    renamed = [_new_symbol(str(d)) for d in actions["detail"]]
    return actions[split | pd.Series(renamed, index=actions.index)].reset_index(drop=True)


def _new_symbol(detail: str) -> bool:
    """`name_changes OLD -> NEW`; without the symbols (stored before 2026-12-23) it may be a new one."""
    kind, _, symbols = detail.partition(" ")
    old, _, new = symbols.partition(" -> ")
    return kind.startswith("name_change") and (not symbols or old != new)


def with_inherited(actions: pd.DataFrame, inherited: pd.DataFrame) -> pd.DataFrame:
    """`actions` plus those of `inherited` for the same symbols, in the store's order."""
    if inherited.empty:
        return actions
    both = pd.concat([actions, inherited[list(ACTION_COLUMNS)]], ignore_index=True)
    return both.sort_values(["symbol", "ex_date", "kind"], kind="stable").reset_index(drop=True)


def with_fixes(actions: pd.DataFrame, fixes: pd.DataFrame) -> pd.DataFrame:
    """`actions` after a universe's fixes (`FIX_COLUMNS`): `drop` rows removed, `flag` rows as `other`."""
    if actions.empty or fixes.empty:
        return actions
    keys = [(*k,) for k in zip(*(actions[c] for c in FIX_COLUMNS[:-1]), strict=True)]
    fix = dict(zip(zip(*(fixes[c] for c in FIX_COLUMNS[:-1]), strict=True), fixes["fix"], strict=True))
    what = pd.Series([fix.get(k) for k in keys], index=actions.index, dtype=object)
    out = actions[what != "drop"].copy()
    out.loc[what[out.index] == "flag", "kind"] = ActionKind.OTHER.value
    return out.reset_index(drop=True)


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
        added: pd.DataFrame | None = None,
        calendar: MarketCalendar | None = None,
    ) -> None:
        """`added`: events the vendor doesn't list (`added_actions`); they need the `calendar`."""
        if added is not None and len(added) and calendar is None:
            raise ValueError("added actions need the calendar")
        self.path = root / DATASET / "actions.parquet"
        self.manifest = manifest
        self.source = source
        self.symbols_per_request = symbols_per_request
        self._today = today
        self.added = added if added is not None else empty_actions()
        self.calendar = calendar
        self._loaded: tuple[tuple[int, int, int], pd.DataFrame] | None = None  # file stamp, its rows
        self.progress: Callable[[], object] = lambda: None  # called after each request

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
                    self.progress()
        return self.source.calls - calls_before

    def read(self, symbols: Iterable[str] | None = None) -> pd.DataFrame:
        """What prices are adjusted with: `listed` plus the added actions, optionally for some symbols."""
        symbols = None if symbols is None else set(symbols)
        listed = self.listed(symbols)
        return with_added(listed, self._applied(listed, symbols))

    def added_in(self, symbols: Iterable[str]) -> pd.DataFrame:
        """The added actions that `read` joins for these symbols."""
        symbols = set(symbols)
        return self._applied(self.listed(symbols), symbols)

    def _applied(self, listed: pd.DataFrame, symbols: set[str] | None) -> pd.DataFrame:
        added = self.added if symbols is None else self.added[self.added["symbol"].isin(symbols)]
        return added if self.calendar is None else not_listed(added, listed, self.calendar)

    def replace_added(self, added: pd.DataFrame, calendar: MarketCalendar) -> ActionStore:
        """The same store with other added actions (`wf reproduce`: those the run used)."""
        out = copy(self)
        out.added, out.calendar = added, calendar
        return out

    def listed(self, symbols: Iterable[str] | None = None) -> pd.DataFrame:
        """The vendor's actions as stored, optionally for some symbols only (`normalize_actions` applied)."""
        if not self.path.exists():
            self.manifest.guard(DATASET)
            return empty_actions()
        df = self._stored()
        if symbols is not None:
            df = df[df["symbol"].isin(set(symbols))]
        return normalize_actions(df.reset_index(drop=True))

    def _stored(self) -> pd.DataFrame:
        """The file's rows, kept in memory until the file changes (every write replaces the file, also one
        by another process). Callers must not change the frame."""
        stat = self.path.stat()  # before reading: a file replaced in between is read again next time
        stamp = (stat.st_ino, stat.st_size, stat.st_mtime_ns)
        loaded = self._loaded
        if loaded is None or loaded[0] != stamp:
            df = pd.read_parquet(self.path)
            df["ex_date"] = [d if isinstance(d, date) else pd.Timestamp(d).date() for d in df["ex_date"]]
            loaded = self._loaded = (stamp, df)
        return loaded[1]

    def _merge(self, new: pd.DataFrame) -> None:
        if new.empty:
            return
        old = ActionStore.listed(self)  # never the added or inherited ones: this is written to the cache
        merged = pd.concat([old, new[list(ACTION_COLUMNS)]], ignore_index=True)
        merged = merged.drop_duplicates(subset=["id", "symbol", "kind", "ex_date"], keep="last")
        merged = merged.sort_values(["symbol", "ex_date", "kind"]).reset_index(drop=True)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        merged.to_parquet(tmp, index=False)
        tmp.replace(self.path)
        self._loaded = None
        self.manifest.record_partition(
            Partition(DATASET, "*", "all", file_sha256(self.path), len(merged), self.path.stat().st_size)
        )


class InheritedActionStore(ActionStore):
    """A store that also reads actions filed under a company's earlier tickers (`inherited`).

    Alpaca files bars under a company's latest ticker but leaves its actions under the ticker of the day:
    BALL's bars halve on 2017-05-17 while the split is filed under BLL. Only reading differs: fetching goes
    to the plain store, so inherited rows are never written into the shared cache. `fixes` first removes what
    another company filed under the ticker, and flags spin-offs filed as splits.
    """

    def __init__(self, base: ActionStore, inherited: pd.DataFrame, fixes: pd.DataFrame | None = None) -> None:
        super().__init__(
            base.path.parents[1],
            base.manifest,
            base.source,
            symbols_per_request=base.symbols_per_request,
            today=base._today,
            added=base.added,
            calendar=base.calendar,
        )
        self.base = base
        self.inherited = inherited
        self.fixes = fixes if fixes is not None else pd.DataFrame(columns=list(FIX_COLUMNS))

    def ensure(self, symbols: Sequence[str], start: date, end: date) -> int:
        return self.base.ensure(symbols, start, end)

    def replace_added(self, added: pd.DataFrame, calendar: MarketCalendar) -> InheritedActionStore:
        base = self.base.replace_added(added, calendar)  # `bind_universe` starts from it again
        return InheritedActionStore(base, self.inherited, self.fixes)

    def listed(self, symbols: Iterable[str] | None = None) -> pd.DataFrame:
        extra = self.inherited
        if symbols is not None:
            symbols = set(symbols)
            extra = extra[extra["symbol"].isin(symbols)]
        return with_inherited(with_fixes(super().listed(symbols), self.fixes), extra)
