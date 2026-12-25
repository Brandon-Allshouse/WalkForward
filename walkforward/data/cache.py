"""Local Parquet cache of raw bars: fetch only what's missing, read offline (SPEC §3.4).

Layout: `<root>/bars/<feed>/<timeframe>/symbol=<SYM>/<period>.parquet`, where
`period` is `YYYY-MM` for intraday bars and `all` for daily bars. (SPEC §3.2's
date/symbol layout would mean tens of thousands of tiny files for minute data
and millions for the daily universe data; see docs/progress.md.)

What has been fetched is tracked per session in the manifest, including
sessions that returned no bars, so a re-run makes no API calls. Only sessions
whose data is final (closed at least `sip_delay` ago) are fetched or marked
covered. Sessions before a feed's first available date count as unavailable,
not missing.

One exception: the newest daily bar. The source can be late, so a symbol whose
answer on the evening of a session lacked its bar is noted, and each `ensure`
over that session asks for it again until midnight New York at the end of the
next session (Friday's bar: until Monday's midnight). After that it stays as
fetched. It counts as covered all the time, so symbols that did not trade never
block an offline read.

`get_bars(..., offline=True)` never touches the network and raises
`CacheMissError` if anything requested isn't cached: backtests use it.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pandas as pd

from walkforward.data.adjustments import Factors, adjustment_factors, apply_factors
from walkforward.data.bars import (
    NY,
    Feed,
    Timeframe,
    daily_timestamp,
    empty_bars,
    normalize_bars,
    session_dates,
)
from walkforward.data.calendar import MarketCalendar
from walkforward.data.close_fixes import fix_closes
from walkforward.data.corporate_actions import ActionStore, CacheMissError
from walkforward.data.lost_files import refuse_lost
from walkforward.data.manifest import (
    Manifest,
    Partition,
    file_sha256,
    no_bar_name,
    runs,
    stored_path,
    uncovered,
)
from walkforward.data.sources.base import BarSource

log = logging.getLogger(__name__)

# Rough compressed Parquet size per stored bar, for budget estimates (measured ~20-30 bytes).
BYTES_PER_ROW = 32
# Intraday bars per session including extended hours (04:00-20:00 ET), for budget estimates.
EXTENDED_SESSION_MINUTES = 960
BUDGET_WARN_FRACTION = 0.8


class BudgetExceededError(RuntimeError):
    """A fetch would push a dataset past its configured disk budget."""


@dataclass
class FetchReport:
    """What one `ensure` call did."""

    dataset: str
    calls: int = 0
    rows: int = 0
    requests: int = 0
    symbols_fetched: set[str] = field(default_factory=set)


def dataset_name(feed: Feed, timeframe: Timeframe) -> str:
    return f"{feed.value}/{timeframe.value}"


def period_of(timeframe: Timeframe, session: date) -> str:
    return f"{session.year:04d}-{session.month:02d}" if timeframe.is_intraday else "all"


def _as_date(value: date | datetime | str) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(value)


class BarCache:
    """Raw bar cache over one or more sources (one per feed)."""

    def __init__(
        self,
        root: Path,
        calendar: MarketCalendar,
        manifest: Manifest,
        *,
        sources: Mapping[Feed, BarSource] | None = None,
        history_start: Mapping[Feed, date] | None = None,
        budget_bytes: Callable[[str], int] = lambda _dataset: 20 * 1024**3,
        symbols_per_request: int = 100,
        final_delay: timedelta = timedelta(minutes=16),
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        close_fixes: pd.DataFrame | None = None,
    ) -> None:
        self.root = root
        self.calendar = calendar
        self.manifest = manifest
        self.sources = dict(sources or {})
        self.history_start = dict(history_start or {})
        self.budget_bytes = budget_bytes
        self.symbols_per_request = symbols_per_request
        self.final_delay = final_delay
        self._now = now
        self._close_fixes = close_fixes
        self.progress: Callable[[], object] = lambda: None  # called after each request, stored and read file

    # ---------------------------------------------------------------- paths and coverage
    def partition_path(self, feed: Feed, timeframe: Timeframe, symbol: str, period: str) -> Path:
        return stored_path(self.root, dataset_name(feed, timeframe), symbol, period)

    def available_sessions(self, feed: Feed, start: date, end: date) -> list[date]:
        """Sessions in `[start, end]` whose data exists at the source and is final."""
        first = self.history_start.get(feed)
        if first is not None:
            start = max(start, first)
        last = self.calendar.last_complete_session(self._now(), self.final_delay)
        if last is None:
            return []
        end = min(end, last)
        if end < start:
            return []
        return self.calendar.sessions(start, end)

    def missing(
        self, symbols: Iterable[str], start: date, end: date, timeframe: Timeframe, feed: Feed
    ) -> dict[str, list[date]]:
        """Available sessions not yet fetched, per symbol (symbols with none are omitted)."""
        sessions = self.available_sessions(feed, start, end)
        if not sessions:
            return {}
        cov = self.manifest.coverage_many(dataset_name(feed, timeframe), symbols)
        out = {s: uncovered(sessions, iv) for s, iv in cov.items()}
        return {s: d for s, d in out.items() if d}

    def _todays_session(self, timeframe: Timeframe) -> date | None:
        """Today's session (New York) if its daily bars are final by now, else None: the one whose missing
        bars are noted. Not for minute bars: thin symbols have empty sessions all the time."""
        if timeframe is not Timeframe.DAY1:
            return None
        now = self._now()
        last = self.calendar.last_complete_session(now, self.final_delay)
        return last if last == now.astimezone(NY).date() else None

    def _late(
        self, symbols: Iterable[str], start: date, end: date, timeframe: Timeframe, feed: Feed
    ) -> dict[str, list[date]]:
        """Sessions in `[start, end]` whose daily bar was noted as missing and still is, per symbol. Only
        today's session and the one before today."""
        if timeframe is not Timeframe.DAY1:
            return {}
        sessions = self.available_sessions(feed, start, end)[-2:]
        if not sessions:
            return {}
        before = self.calendar.previous_session(self._now().astimezone(NY).date())
        sessions = [d for d in sessions if d >= before]
        if not sessions:
            return {}
        noted = self.manifest.coverage_many(no_bar_name(dataset_name(feed, timeframe)), symbols)
        out = {}
        for symbol, intervals in noted.items():
            open_ = set(uncovered(sessions, intervals))
            asked = [d for d in sessions if d not in open_]
            if not asked:
                continue
            bars = self.read([symbol], asked[0], asked[-1], timeframe, feed)
            there = set(session_dates(pd.DatetimeIndex(bars.index.get_level_values("timestamp"))))
            if late := [d for d in asked if d not in there]:
                out[symbol] = late
        return out

    # ---------------------------------------------------------------- fetching
    def ensure(
        self, symbols: Sequence[str], start: date, end: date, timeframe: Timeframe, feed: Feed
    ) -> FetchReport:
        """Fetch every missing session for `symbols` in `[start, end]`, and the newest daily bars again
        where an earlier answer lacked them (`_late`)."""
        dataset = dataset_name(feed, timeframe)
        report = FetchReport(dataset)
        todo = self.missing(symbols, start, end, timeframe, feed)
        source = self.sources.get(feed)
        today = self._todays_session(timeframe)
        if source is not None:
            for symbol, late in self._late(symbols, start, end, timeframe, feed).items():
                todo[symbol] = sorted({*todo.get(symbol, []), *late})
        if not todo:
            return report
        if source is None:
            raise CacheMissError(f"{dataset}: {len(todo)} symbol(s) not cached and no source configured")
        refuse_lost(self.root, self.manifest, dataset)  # new files would hide the loss
        self._check_budget(dataset, timeframe, todo)
        all_sessions = self.calendar.sessions(
            min(min(d) for d in todo.values()), max(max(d) for d in todo.values())
        )
        groups: dict[tuple[tuple[date, date], ...], list[str]] = defaultdict(list)
        for symbol, days in todo.items():
            groups[tuple(runs(days, all_sessions))].append(symbol)
        calls_before = source.calls
        for run_list, group in groups.items():
            chunks = [c for run in run_list for c in self._chunks(run, timeframe)]
            for i in range(0, len(group), self.symbols_per_request):
                batch = sorted(group[i : i + self.symbols_per_request])
                for first, last in chunks:
                    # Midnight New York of the first session to midnight after the last one.
                    begin = daily_timestamp(first).to_pydatetime()
                    stop = daily_timestamp(last + timedelta(days=1)).to_pydatetime()
                    bars = source.fetch_bars(batch, begin, stop, timeframe)
                    self.progress()
                    report.requests += 1
                    report.rows += len(bars)
                    if not bars.empty:
                        report.symbols_fetched.update(bars.index.get_level_values("symbol").unique())
                        self._write(feed, timeframe, bars)
                    if last == today:
                        self._note_no_bar(dataset, batch, bars, today)
                    self.manifest.add_coverage(dataset, batch, first, last)
        report.calls = source.calls - calls_before
        return report

    def _note_no_bar(self, dataset: str, batch: Sequence[str], bars: pd.DataFrame, session: date) -> None:
        """Note which of `batch` got no bar for `session`. Before the coverage is recorded: if the process
        dies in between, everything is fetched again."""
        days = session_dates(pd.DatetimeIndex(bars.index.get_level_values("timestamp")))
        there = set(bars.index.get_level_values("symbol")[days == session])
        without = [s for s in batch if s not in there]
        if without:
            log.info("%s: no bar yet for %s: %d of %d symbols", dataset, session, len(without), len(batch))
            self.manifest.add_coverage(no_bar_name(dataset), without, session, session)

    def _chunks(self, run: tuple[date, date], timeframe: Timeframe) -> list[tuple[date, date]]:
        """Split a run of sessions into request chunks: per calendar month for intraday bars."""
        first, last = run
        if not timeframe.is_intraday:
            return [run]
        out: list[tuple[date, date]] = []
        for d in self.calendar.sessions(first, last):
            if out and (out[-1][1].year, out[-1][1].month) == (d.year, d.month):
                out[-1] = (out[-1][0], d)
            else:
                out.append((d, d))
        return out

    def _check_budget(self, dataset: str, timeframe: Timeframe, todo: Mapping[str, list[date]]) -> None:
        per_session = EXTENDED_SESSION_MINUTES // timeframe.minutes if timeframe.is_intraday else 1
        estimate = sum(len(d) for d in todo.values()) * per_session * BYTES_PER_ROW
        used = self.manifest.dataset_bytes(dataset)
        budget = self.budget_bytes(dataset)
        gb = 1024**3
        if used + estimate > budget:
            raise BudgetExceededError(
                f"{dataset}: fetch would need ~{estimate / gb:.2f} GB on top of {used / gb:.2f} GB used, "
                f"over the {budget / gb:.2f} GB budget (data.budgets_gb in configs/system.yaml)"
            )
        if used + estimate > BUDGET_WARN_FRACTION * budget:
            log.warning("%s: will use ~%.0f%% of its disk budget", dataset, 100 * (used + estimate) / budget)

    def _write(self, feed: Feed, timeframe: Timeframe, bars: pd.DataFrame) -> None:
        dataset = dataset_name(feed, timeframe)
        days = session_dates(pd.DatetimeIndex(bars.index.get_level_values("timestamp")))
        periods = pd.Index([period_of(timeframe, d) for d in days], dtype=object)
        keys = pd.MultiIndex.from_arrays([bars.index.get_level_values("symbol"), periods])
        for (symbol, period), new in bars.groupby(keys, sort=False):
            path = self.partition_path(feed, timeframe, str(symbol), str(period))
            merged = normalize_bars(pd.concat([pd.read_parquet(path), new])) if path.exists() else new
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            merged.to_parquet(tmp)
            tmp.replace(path)
            self.manifest.record_partition(
                Partition(
                    dataset, str(symbol), str(period), file_sha256(path), len(merged), path.stat().st_size
                )
            )
            self.progress()

    # ---------------------------------------------------------------- reading
    def read(
        self,
        symbols: Iterable[str],
        start: date,
        end: date,
        timeframe: Timeframe,
        feed: Feed,
        *,
        extended_hours: bool = False,
    ) -> pd.DataFrame:
        """Cached bars for sessions in `[start, end]` (no fetching, no coverage check), known wrong daily
        closes corrected."""
        if timeframe.is_intraday:
            months = pd.period_range(pd.Timestamp(start), pd.Timestamp(end), freq="M")
            periods = [f"{p.year:04d}-{p.month:02d}" for p in months]
        else:
            periods = ["all"]
        frames = []
        for symbol in symbols:
            for period in periods:
                path = self.partition_path(feed, timeframe, symbol, period)
                if path.exists():
                    frames.append(pd.read_parquet(path))
                    self.progress()
        if not frames:
            return empty_bars()
        df = normalize_bars(pd.concat(frames))
        ts = pd.DatetimeIndex(df.index.get_level_values("timestamp"))
        days = session_dates(ts)
        mask = (days >= start) & (days <= end)
        if timeframe.is_intraday and not extended_hours:
            mask &= self.calendar.is_regular_hours(ts).to_numpy()
        if self._close_fixes is not None and feed is Feed.SIP and timeframe is Timeframe.DAY1:
            return fix_closes(df[mask], self._close_fixes)
        return df[mask]

    def get_bars(
        self,
        symbols: Sequence[str],
        start: date | datetime | str,
        end: date | datetime | str,
        timeframe: Timeframe | str = Timeframe.DAY1,
        *,
        feed: Feed | str = Feed.SIP,
        offline: bool = False,
        extended_hours: bool = False,
        adjusted: bool = False,
        actions: ActionStore | None = None,
        as_of: date | None = None,
    ) -> pd.DataFrame:
        """Bars for sessions in `[start, end]` (SPEC §3.4's `get_bars`).

        Raw prices by default. `adjusted=True` applies split/dividend factors using
        actions with ex-date on or before `as_of` (default: `end`), computed from this
        feed's raw daily closes; it needs `actions`.
        """
        tf, fd = Timeframe(timeframe), Feed(feed)
        first, last = _as_date(start), _as_date(end)
        symbols = list(dict.fromkeys(symbols))
        if offline:
            miss = self.missing(symbols, first, last, tf, fd)
            if miss:
                raise CacheMissError(
                    f"{dataset_name(fd, tf)}: {len(miss)} symbol(s) not cached for {first}..{last} "
                    f"(e.g. {sorted(miss)[:5]}); run `wf fetch` first"
                )
        else:
            self.ensure(symbols, first, last, tf, fd)
        bars = self.read(symbols, first, last, tf, fd, extended_hours=extended_hours)
        if not adjusted:
            return bars
        if actions is None:
            raise ValueError("adjusted=True needs an ActionStore")
        cutoff = as_of or last
        if not offline:
            actions.ensure(symbols, self.history_start.get(fd, first), cutoff)
        daily = (
            bars
            if tf is Timeframe.DAY1 and cutoff <= last
            else self.get_bars(symbols, first, cutoff, Timeframe.DAY1, feed=fd, offline=offline)
        )
        return apply_factors(bars, self.factors(daily, actions.read(symbols), cutoff))

    @staticmethod
    def factors(daily: pd.DataFrame, actions: pd.DataFrame, as_of: date) -> dict[str, Factors]:
        """Adjustment factors per symbol from raw daily bars and corporate actions."""
        out: dict[str, Factors] = {}
        for symbol, sub in daily.groupby(level="symbol"):
            closes = pd.Series(
                sub["close"].to_numpy(),
                index=session_dates(pd.DatetimeIndex(sub.index.get_level_values("timestamp"))),
            )
            sym_actions = actions[actions["symbol"] == symbol]
            f = adjustment_factors(sym_actions, closes, as_of)
            for note in f.skipped:
                log.warning("%s: corporate action not applied: %s", symbol, note)
            out[str(symbol)] = f
        return out

    def snapshot_hash(self, feed: Feed, timeframe: Timeframe, symbols: Iterable[str] | None = None) -> str:
        return self.manifest.snapshot_hash(dataset_name(feed, timeframe), symbols)
