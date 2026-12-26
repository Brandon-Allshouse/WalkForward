"""Runs strategy experiments end to end (SPEC §7, §10): `wf backtest`, `wf run`, `wf reproduce`.

1. **Resolve** the run config against `system.yaml` (portfolio, costs, execution, research
   thresholds) and the research cutoff. The resolved config is what gets hashed and stored, so a
   run can be re-created even after `system.yaml` changes.
2. **Load** raw bars from the local cache (never the network), the adjustment factor per bar,
   corporate actions, the universe if the strategy needs it, and the benchmark's daily bars.
   Then hash exactly what was loaded (the data snapshot hash).
3. **Run** the strategy through the engine, the benchmark (buy & hold SPY) over the same
   sessions, and the robustness reruns and statistics.
4. **Record** trials and the run in the registry, write artifacts (daily equity, fills, trades)
   and the HTML report.
"""

from __future__ import annotations

import contextlib
import dataclasses
import functools
import hashlib
import json
import math
import multiprocessing
import os
import pickle
import signal
import subprocess
import sys
import tempfile
import threading
import traceback
from collections import deque
from collections.abc import Callable, Generator, Mapping, Sequence
from concurrent import futures
from concurrent.futures import Future, ProcessPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from multiprocessing import connection
from multiprocessing.synchronize import Event
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from pydantic import Field

from walkforward.config import (
    LONG_HOLDS,
    LOW_COSTS_HINT,
    CostConfig,
    EventsConfig,
    ExecutionConfig,
    LongHoldLimits,
    PortfolioConfig,
    ResearchConfig,
    RunConfig,
    StrictModel,
    StudyBudgetConfig,
    SystemConfig,
    config_hash,
    load_config,
    stored_low_costs,
)
from walkforward.data.added_actions import from_records, to_records
from walkforward.data.adjustments import apply_factors
from walkforward.data.bars import NY, Feed, Timeframe, session_dates, session_ordinals
from walkforward.data.cache import BarCache
from walkforward.data.calendar import MarketCalendar
from walkforward.data.corporate_actions import MISLISTED_RULE, InheritedActionStore
from walkforward.data.earnings import EarningsStore, load_earnings_config
from walkforward.data.service import (
    DataContext,
    bind_universe,
    joined_on,
    last_members,
    load_endings,
    resolve_symbols,
    universe_path,
    without_fixes,
)
from walkforward.data.universe import index_members
from walkforward.engine.backtest import STALE_NOTE, Backtest, BacktestResult, Ending
from walkforward.engine.costs import DollarVolume, build_cost_model, trailing_dollar_volume
from walkforward.engine.dataview import MARKET_VOLUME, DataView
from walkforward.engine.orders import ExitReason
from walkforward.events.opening import context_columns
from walkforward.events.relative import GAP_COLUMN, REFERENCE, RELATIVE_COLUMNS, after_known, reference_gap
from walkforward.events.store import load_events, load_manifest
from walkforward.reports.html_report import ReportData, write_report
from walkforward.research.deflated_sharpe import DeflatedSharpe, deflated_sharpe
from walkforward.research.holding import always_holding, positions
from walkforward.research.intraday_entry import check_entry_bounds, entry_bars
from walkforward.research.metrics import (
    TRADE_COLUMNS,
    Metrics,
    compute_metrics,
    metrics_for,
    session_equity,
)
from walkforward.research.registry import (
    CASH,
    Registry,
    RunRecord,
    StudyResult,
    TrialRecord,
    importing_the_script,
    new_run_id,
)
from walkforward.research.robustness import (
    BootstrapResult,
    Check,
    Delayed,
    PlateauResult,
    RandomEntryResult,
    SubPeriodResult,
    bootstrap,
    plateau,
    random_entry_benchmark,
    sub_period_consistency,
)
from walkforward.research.splits import Window, resolve_end, walk_forward_windows
from walkforward.research.sweep import grid, label
from walkforward.strategies.base import ADJ_FACTOR, Context, Decision, Strategy, StrategyEnv
from walkforward.strategies.buy_hold import BuyAndHold
from walkforward.strategies.earnings_drift import earnings_events
from walkforward.strategies.overnight import decompose_returns
from walkforward.strategies.registry import build_strategy, strategy_class

LOW_COSTS_NOTE = "Costs below the rules, approved"  # start of the note in reports and summaries
VOLUME_CHUNK = 100  # symbols read at a time for tiered costs
FEATURE_HASH_NONE = "none"  # rule-based baselines have no feature set (models from milestone 5)
NO_LONG_MAIN_TEST = "it counts entry days as separate events, but long holds overlap"
NO_LONG_WALK_FORWARD = "every window starts without positions and would cut the holds"
LONG_HOLD_NOTE = "Long holds"  # start of the notes of a run with a `long_hold`


# ---------------------------------------------------------------- provenance
def git_commit(repo: Path = Path()) -> str:
    """HEAD's commit, with `-dirty` if there are uncommitted changes ("unknown" without git)."""
    try:
        head = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True, check=True, timeout=10
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=no"],
            cwd=repo,
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    return f"{head}-dirty" if dirty else head


def committed(path: Path) -> tuple[str, str]:
    """The file's text at HEAD, and HEAD's commit. Refused if it isn't committed or git can't tell."""

    def git(*args: str) -> str:
        return subprocess.run(
            ["git", *args], cwd=path.parent, capture_output=True, encoding="utf-8", check=True, timeout=30
        ).stdout

    try:
        return git("show", f"HEAD:./{path.name}"), git("rev-parse", "HEAD").strip()
    except (OSError, subprocess.SubprocessError) as exc:
        why = str(getattr(exc, "stderr", "") or exc).strip()
        raise ValueError(f"{path.as_posix()} isn't committed, or this is no git checkout: {why}") from exc


def frame_hash(df: pd.DataFrame | pd.Series) -> str:
    """SHA-256 of a frame's index and values (row order matters)."""
    h = hashlib.sha256()
    h.update(",".join(map(str, df.columns if isinstance(df, pd.DataFrame) else [df.name])).encode())
    if len(df):
        h.update(pd.util.hash_pandas_object(df, index=True).to_numpy().tobytes())
    return h.hexdigest()


BILL_TERM_DAYS, BILL_YEAR_DAYS = 91, 360  # how a 3-month bill's discount yield is quoted


def bill_returns(rules: StudyBudgetConfig, calendar: MarketCalendar, start: date, end: date) -> pd.Series:
    """What a 3-month T-bill earned from the previous session to each one in `[start, end]`: the last yield up
    to that previous session, over the calendar days between. Read from a local file, never fetched; refused
    if the file is missing or has a gap longer than `bill_max_age_days`."""
    path = Path(rules.bill_yields)
    if not path.exists():
        raise ValueError(f"a main test against cash needs the T-bill yields in {path.as_posix()}")
    table = pd.read_parquet(path, columns=[rules.bill_column])
    quoted = table[rules.bill_column].dropna().sort_index() / 100
    days = calendar.sessions(start, end)
    today = pd.DatetimeIndex(days)
    before = pd.DatetimeIndex([calendar.previous_session(d) for d in days])
    at = np.asarray(pd.DatetimeIndex(quoted.index).searchsorted(before, side="right")) - 1
    if (at < 0).any():
        raise ValueError(f"the T-bill yields in {path.as_posix()} start on {quoted.index[0]:%Y-%m-%d}")
    old = np.asarray((before - pd.DatetimeIndex(quoted.index)[at]).days) > rules.bill_max_age_days
    if old.any():
        raise ValueError(
            f"no T-bill yield in {path.as_posix()} for {today[old][0]:%Y-%m-%d}: update the file"
        )
    y = quoted.to_numpy(dtype=float)[at]
    held = np.asarray((today - before).days) / BILL_YEAR_DAYS
    earned = y * held / (1 - y * BILL_TERM_DAYS / BILL_YEAR_DAYS)  # interest on the price paid, not on par
    return pd.Series(earned, index=pd.Index(days, name="session"), name="bill")


def bond_returns(ctx: DataContext, rules: StudyBudgetConfig, start: date, end: date) -> pd.Series:
    """The bond fund's daily returns with distributions on each session in `[start, end]`, from the cache
    (offline: raises if anything is missing). The first is 0: the cache may begin on that day, and a run holds
    nothing before its first close either."""
    bars = ctx.cache.get_bars(
        [rules.bonds], start, end, Timeframe.DAY1, feed=Feed.SIP, offline=True, adjusted=True,
        actions=ctx.actions,
    )  # fmt: skip
    if ctx.actions.missing([rules.bonds], start, end):  # without its distributions the return is too low
        raise ValueError(f"the distributions of {rules.bonds} aren't stored for all of {start} to {end}")
    close = pd.Series(
        bars["close"].to_numpy(dtype=float),
        index=session_dates(pd.DatetimeIndex(bars.index.get_level_values("timestamp"))),
    )
    days = ctx.calendar.sessions(start, end)
    if missing := sorted(set(days) - set(close.index)):
        raise ValueError(f"{rules.bonds} has no daily bar for {len(missing)} sessions, first {missing[0]}")
    returns = close.reindex(days).pct_change(fill_method=None)
    returns.iloc[:1] = 0.0
    return returns.rename("bonds")


# ---------------------------------------------------------------- resolved config
class ResolvedRun(StrictModel):
    """A run config with every system default it depends on filled in (what gets hashed and stored)."""

    run: RunConfig
    end: date
    holdout: bool
    portfolio: PortfolioConfig
    costs: CostConfig
    execution: ExecutionConfig
    research: ResearchConfig
    exclusion_days: int = Field(ge=0)
    events: EventsConfig | None = None  # the opening scan's settings, for opening-event runs only

    @property
    def limits(self) -> PortfolioConfig:
        """What the engine enforces: `portfolio`, with the run's `long_hold` if it has one."""
        if self.run.long_hold is None:
            return self.portfolio
        # model_copy: PortfolioConfig itself refuses this many days, for every other user of it
        return self.portfolio.model_copy(update={"max_holding_days": self.run.long_hold.max_holding_days})

    @property
    def hash(self) -> str:
        """Hash of everything that can change results (output locations and the warning about stale
        holdings excluded). Unset event settings are left out, so runs from before opening-event research
        keep their hashes."""
        no_effect = {"registry", "runs_dir", "reports_dir", "stale_after_sessions"}
        payload = self.model_dump(mode="json", exclude={"research": no_effect})
        if payload["run"].get("events") is None:
            payload["run"].pop("events", None)
        if payload.get("events") is None:
            payload.pop("events", None)
        else:
            payload["events"].pop("store_dir", None)
        return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def check_long_hold(run: RunConfig, end: date) -> None:
    """Refuse a `long_hold` above the limit in `LONG_HOLDS`, or a run too short to show enough rounds."""
    if run.long_hold is None:
        return
    if not LONG_HOLDS.exists():
        raise ValueError(f"{run.name}: a long_hold needs {LONG_HOLDS.as_posix()}")
    allowed, days = load_config(LONG_HOLDS, LongHoldLimits), run.long_hold.max_holding_days
    if days > allowed.max_holding_days:
        raise ValueError(
            f"{run.name}: long_hold {days} is above the {allowed.max_holding_days} sessions "
            f"that {LONG_HOLDS.as_posix()} allows"
        )
    sessions, needed = len(MarketCalendar().sessions(run.start, end)), allowed.min_rounds * days
    if sessions < needed:
        raise ValueError(
            f"{run.name}: {sessions} sessions are too few for holds of {days}: "
            f"at least {needed} needed ({allowed.min_rounds} rounds)"
        )


def resolve(run: RunConfig, system: SystemConfig, today: date, include_holdout: bool = False) -> ResolvedRun:
    if include_holdout:  # paper, live and shadows come here too, after refusing it themselves
        run.refuse_long_hold(
            "a run on the holdout", "it is research only, and a few months show no full round"
        )
    end, holdout = resolve_end(run.end, today, system.evaluator.research_cutoff_months, include_holdout)
    if end < run.start:
        raise ValueError(f"start {run.start} is after the run's end {end}")
    check_long_hold(run, end)
    return ResolvedRun(
        run=run,
        end=end,
        holdout=holdout,
        portfolio=run.resolved_portfolio(system.portfolio),
        costs=run.resolved_costs(system.costs),
        execution=system.execution,
        research=system.research,
        exclusion_days=system.universe.corporate_action_exclusion_days,
        events=system.events if run.events is not None else None,
    )


# ---------------------------------------------------------------- inputs
@dataclass
class RunInputs:
    """Everything a run reads, loaded once from the cache."""

    bars: pd.DataFrame  # raw bars plus the ADJ_FACTOR column
    actions: pd.DataFrame
    benchmark_bars: pd.DataFrame  # raw daily bars of the benchmark
    benchmark_actions: pd.DataFrame
    benchmark_adjusted: pd.DataFrame  # adjusted daily bars of the benchmark (overnight analysis)
    calendar: MarketCalendar
    data_hash: str
    symbols: tuple[str, ...]
    universe: pd.DataFrame | None = None
    action_dates: dict[str, set[date]] = field(default_factory=dict)
    dollar_volume: DollarVolume | None = None  # for tiered costs only
    endings: dict[str, list[Ending]] | None = None  # None: no table (or left out)
    added_actions: list[list[object]] = field(default_factory=list)  # hand-kept rows used (`added_actions`)
    action_fixes: bool = False  # read without the rows of tickers' earlier owners, outside a band too
    members_to: date | None = None  # the membership file's newest month, if every member's data was read
    joined: dict[str, date] = field(
        default_factory=dict
    )  # stock -> its first month on the list (`joined_on`)

    def __post_init__(self) -> None:
        self._last_slice: tuple[date, date, pd.DataFrame] | None = None
        if self.universe is not None:
            index_members(self.universe)
        self._ordinals = session_ordinals(pd.DatetimeIndex(self.bars.index.get_level_values("timestamp")))
        self._bench_ordinals = session_ordinals(
            pd.DatetimeIndex(self.benchmark_bars.index.get_level_values("timestamp"))
        )

    def slice(self, start: date, end: date) -> pd.DataFrame:
        """The bars in `[start, end]`. The last slice is kept, because a training window runs once for each
        parameter set; callers get a lazy copy (pandas copy-on-write), so what they change stays theirs."""
        if self._last_slice is None or self._last_slice[:2] != (start, end):
            self._last_slice = None  # never two slices in memory
            mask = (self._ordinals >= start.toordinal()) & (self._ordinals <= end.toordinal())
            self._last_slice = (start, end, self.bars[mask])
        return self._last_slice[2].copy(deep=False)

    def benchmark_slice(self, start: date, end: date) -> pd.DataFrame:
        mask = (self._bench_ordinals >= start.toordinal()) & (self._bench_ordinals <= end.toordinal())
        return self.benchmark_bars[mask]


def _required_symbols(resolved: ResolvedRun) -> list[str]:
    run = resolved.run
    env = StrategyEnv(shorting_enabled=resolved.portfolio.shorting_enabled)
    out: list[str] = []
    for params in grid(run.params, run.sweep):
        out.extend(build_strategy(run.strategy, params, env).required_symbols())
    return out


def run_symbols(ctx: DataContext, resolved: ResolvedRun) -> list[str]:
    """Every symbol a run reads: its configured symbols plus what its strategy requires (hedges etc.)."""
    return list(dict.fromkeys(resolve_symbols(ctx, resolved.run.symbols) + _required_symbols(resolved)))


def _data_start(resolved: ResolvedRun, calendar: MarketCalendar) -> date:
    warmup = resolved.run.warmup_sessions
    if not warmup:
        return resolved.run.start
    first = calendar.sessions(resolved.run.start, resolved.end)
    anchor = first[0] if first else resolved.run.start
    try:
        return calendar.offset_sessions(anchor, -warmup)
    except (ValueError, IndexError):
        return resolved.run.start


def adjustment_factor(
    ctx: DataContext,
    bars: pd.DataFrame,
    actions: pd.DataFrame,
    timeframe: Timeframe,
    feed: Feed,
    start: date,
    end: date,
    as_of: date | None = None,
) -> np.ndarray:
    """Adjusted close / raw close per bar, with corporate actions known as of `as_of` (default `end`;
    later for a live window, whose history must be adjusted as of the session being traded)."""
    if bars.empty:
        return np.ones(0)
    daily = (
        bars
        if timeframe is Timeframe.DAY1
        else ctx.cache.get_bars(
            list(bars.index.get_level_values("symbol").unique()),
            start,
            end,
            Timeframe.DAY1,
            feed=feed,
            offline=True,
        )
    )
    factors = BarCache.factors(daily, actions, as_of or end)
    adjusted = apply_factors(bars[["open", "high", "low", "close", "volume", "vwap"]], factors)
    out: np.ndarray = (adjusted["close"] / bars["close"]).fillna(1.0).to_numpy()
    return out


def check_event_bounds(resolved: ResolvedRun) -> None:
    """An opening-event run's filter must be no stricter than any swept parameter set's entry rules (or
    it would hide trades the strategy takes), and use the strategy's opening window."""
    run, f = resolved.run, resolved.run.events
    if f is None:
        return
    env = StrategyEnv(shorting_enabled=resolved.portfolio.shorting_enabled)
    for params in grid(run.params, run.sweep):
        strategy = build_strategy(run.strategy, params, env)
        bounds = getattr(strategy, "event_bounds", None)
        if bounds is None:
            raise ValueError(f"strategy {run.strategy!r} isn't an opening-event strategy (no event_bounds)")
        minutes, min_abs_gap, min_rvol = bounds()
        basis = getattr(strategy, "event_gap_basis", lambda: "raw")()
        if basis != f.gap_basis:
            raise ValueError(
                f"events.gap_basis {f.gap_basis!r} differs from the strategy's {basis!r} ({params})"
            )
        if minutes != f.minutes:
            raise ValueError(
                f"events.minutes {f.minutes} differs from the strategy's window {minutes} ({params})"
            )
        if f.min_abs_gap > min_abs_gap + 1e-12 or f.min_rvol > min_rvol + 1e-12:
            raise ValueError(
                f"events filter (gap {f.min_abs_gap}, rvol {f.min_rvol}) is stricter than parameters "
                f"{params} (gap {min_abs_gap}, rvol {min_rvol}): it would hide trades"
            )


def event_candidates(resolved: ResolvedRun, start: date, end: date) -> pd.DataFrame:
    """The opening scan's rows an opening-event run may trade: in `[start, end]`, unflagged, members (if
    asked) and within the filter's loose bounds. Index [symbol, session]."""
    f, cfg = resolved.run.events, resolved.events
    if f is None or cfg is None:
        raise ValueError("not an opening-event run")
    manifest = load_manifest(cfg.store_dir, f.minutes)
    if manifest.get("lookback") != cfg.lookback:
        raise ValueError(
            f"opening scan lookback {manifest.get('lookback')} != events.lookback {cfg.lookback}: re-scan"
        )
    scanned_to = date.fromisoformat(str(manifest.get("end")))
    if scanned_to < end:
        raise ValueError(f"opening scan ends {scanned_to}, before the run's end {end}: run `wf events scan`")
    table = load_events(cfg.store_dir, f.minutes)
    gap = GAP_COLUMN[f.gap_basis]
    if gap not in table.columns:
        raise ValueError(f"opening scan has no {gap!r} (relative gaps): re-scan with `wf events scan`")
    if f.gap_basis == "raw":  # raw runs hash the same candidates as before relative gaps existed
        table = table.drop(columns=[c for c in RELATIVE_COLUMNS if c in table.columns])
    days = pd.to_datetime(pd.Index(table.index.get_level_values("session"))).date
    keep = (days >= start) & (days <= end) & ~table["flagged"].to_numpy(dtype=bool)
    keep &= (table[gap].abs() >= f.min_abs_gap).to_numpy()
    if f.min_rvol > 0:
        keep &= (table["rvol"] >= f.min_rvol).to_numpy()
    if f.members_only:
        keep &= table["member"].to_numpy(dtype=bool)
    out: pd.DataFrame = table[keep].copy()
    out.index = pd.MultiIndex.from_arrays(
        [out.index.get_level_values("symbol"), days[keep]], names=["symbol", "session"]
    )
    if f.earnings_config is not None:
        out = out[out.index.isin(earnings_sessions(f.earnings_config, end))]
    return out


def earnings_sessions(config: Path, end: date) -> pd.MultiIndex:
    """[symbol, session] of each earnings event up to `end`: the first session that opened after the filing
    was accepted. Same events as `earnings_drift` (the quarter's first 8-K, none accepted intraday)."""
    store = EarningsStore(load_earnings_config(config).store_dir)
    events = earnings_events(store.read(pd.Timestamp(end, tz=NY) + pd.Timedelta(days=1)))
    return pd.MultiIndex.from_arrays([events["ticker"].astype(str), events["tradable_session"]])


def _event_bars(
    ctx: DataContext, resolved: ResolvedRun, start: date, end: date
) -> tuple[pd.DataFrame, list[str], pd.DataFrame]:
    """Minute bars of the candidate sessions only (one symbol at a time: bounded memory), every session of
    the clock symbol, and the pre-open context columns on candidate sessions (NaN elsewhere)."""
    run, f = resolved.run, resolved.run.events
    assert f is not None
    check_event_bounds(resolved)
    candidates = event_candidates(resolved, start, end)
    allowed = set(resolve_symbols(ctx, run.symbols))
    candidates = candidates[candidates.index.get_level_values("symbol").isin(allowed)]
    wanted: dict[str, set[date]] = {}
    for symbol, session in candidates.index:
        wanted.setdefault(str(symbol), set()).add(session)
    symbols = sorted(set(wanted) | {f.clock_symbol})
    frames = []
    for symbol in symbols:
        b = ctx.cache.get_bars([symbol], start, end, run.timeframe, feed=run.feed, offline=True)
        if symbol in wanted and symbol != f.clock_symbol:
            b = b[
                np.isin(
                    session_dates(pd.DatetimeIndex(b.index.get_level_values("timestamp"))),
                    list(wanted[symbol]),
                )
            ]
        frames.append(b)
    bars = pd.concat(frames).sort_index(level=["timestamp", "symbol"])
    context = context_columns(bars, candidates)
    for column in context.columns:
        bars[column] = context[column].to_numpy()
    if f.gap_basis != "raw":  # the reference gap, on bars from when it is known (the window's end)
        bars[REFERENCE] = after_known(bars, candidates, reference_gap(candidates, f.gap_basis))
    if "market_scale" in candidates.columns:  # the venue's (IEX) volume -> the market's, for fills and costs
        sessions = session_dates(pd.DatetimeIndex(bars.index.get_level_values("timestamp")))
        key = pd.MultiIndex.from_arrays([bars.index.get_level_values("symbol"), sessions])
        scale = candidates["market_scale"].reindex(key).to_numpy(dtype=float)
        bars[MARKET_VOLUME] = bars["volume"].to_numpy(dtype=float) * scale
    return bars, symbols, candidates


def _ended(ctx: DataContext, symbols: Sequence[str], end: date) -> pd.DataFrame | None:
    """The rows of the endings table for `symbols` before `end`; None without a table."""
    table = load_endings(ctx)
    if table is None:
        return None
    return table[table["symbol"].isin(symbols) & (table["last_session"] < end)].reset_index(drop=True)


def load_inputs(ctx: DataContext, resolved: ResolvedRun, *, endings: bool = True) -> RunInputs:
    """Load a run's data from the cache (offline: raises if anything is missing)."""
    run = resolved.run
    cache, calendar = ctx.cache, ctx.calendar
    start, end = _data_start(resolved, calendar), resolved.end
    candidates = None
    if run.events is not None:
        bars, symbols, candidates = _event_bars(ctx, resolved, start, end)
        bars = bars.copy()
    else:
        symbols = run_symbols(ctx, resolved)
        bars = cache.get_bars(symbols, start, end, run.timeframe, feed=run.feed, offline=True).copy()
    all_actions = ctx.actions.read(symbols)
    bars[ADJ_FACTOR] = adjustment_factor(ctx, bars, all_actions, run.timeframe, run.feed, start, end)
    in_range = (all_actions["ex_date"] >= start) & (all_actions["ex_date"] <= end)
    actions = all_actions[in_range].reset_index(drop=True)
    bench = resolved.research.benchmark
    bench_bars = cache.get_bars([bench], start, end, Timeframe.DAY1, feed=Feed.SIP, offline=True)
    bench_adj = cache.get_bars(
        [bench], start, end, Timeframe.DAY1, feed=Feed.SIP, offline=True, adjusted=True, actions=ctx.actions
    )
    bench_actions = ctx.actions.read([bench])
    bench_actions = bench_actions[(bench_actions["ex_date"] >= start) & (bench_actions["ex_date"] <= end)]
    universe = None
    action_dates: dict[str, set[date]] = {}
    if strategy_class(run.strategy).needs_universe:
        uni = pd.read_parquet(universe_path(ctx))
        universe = uni[uni["effective_date"] <= end].reset_index(drop=True)
        for sym, ex in zip(actions["symbol"], actions["ex_date"], strict=True):
            action_dates.setdefault(str(sym), set()).add(ex)
    if run.intraday_entry is not None:  # daily signal, intraday entries: session points + sparse minutes
        check_entry_bounds(run, resolved.portfolio.shorting_enabled)
        env = StrategyEnv(
            calendar=calendar,
            shorting_enabled=resolved.portfolio.shorting_enabled,
            universe=universe,
            action_dates=action_dates,
            exclusion_days=resolved.exclusion_days,
        )
        bars, added, _ = entry_bars(ctx, run, bars, env, start, end)
        symbols = [*symbols, *added]
    added_rows = ctx.actions.added_in([*symbols, bench])
    parts = [
        f"bars:{run.feed}/{run.timeframe}:{frame_hash(bars)}",
        f"actions:{frame_hash(actions)}",
        f"benchmark:{frame_hash(bench_bars)}:{frame_hash(bench_actions)}",
        f"universe:{frame_hash(universe) if universe is not None else '-'}",
    ]
    if candidates is not None:
        parts.append(f"events:{frame_hash(candidates)}")
    volume = None
    if resolved.costs.tiered is not None:
        lookback = resolved.costs.tiered.lookback_sessions
        volume = load_dollar_volume(ctx, [*symbols, bench], start, end, lookback)
        for s in sorted(volume.days):
            parts.append(f"dollar_volume:{s}:{frame_hash(pd.Series(volume.means[s], volume.days[s]))}")
    table = _ended(ctx, symbols, end) if endings else None
    ended: dict[str, list[Ending]] | None = None
    if table is not None:
        if len(table) or ctx.universe is not None:  # outside a band, a run without a dead ticker is as before
            parts.append(f"endings:{frame_hash(table)}")
        ended = {}
        for symbol, last, loss in zip(table["symbol"], table["last_session"], table["loss"], strict=True):
            ended.setdefault(str(symbol), []).append(Ending(last, float(loss)))
    return RunInputs(
        bars=bars,
        actions=actions,
        benchmark_bars=bench_bars,
        benchmark_actions=bench_actions.reset_index(drop=True),
        benchmark_adjusted=bench_adj,
        calendar=calendar,
        data_hash=hashlib.sha256("\n".join(parts).encode()).hexdigest(),
        symbols=tuple(symbols),
        universe=universe,
        action_dates=action_dates,
        dollar_volume=volume,
        endings=ended,
        added_actions=to_records(added_rows[added_rows["ex_date"] <= end]),
        action_fixes=isinstance(ctx.actions, InheritedActionStore),
        members_to=ctx.members_to or last_members(ctx, run.symbols),
        joined=joined_on(ctx, run.symbols),
    )


def with_run_members(ctx: DataContext, record: RunRecord) -> DataContext:
    """`ctx` without the stocks that became members after the run: they are in its `data_hash`, although it
    couldn't trade them (if its strategy knows the members; one that doesn't trades all it reads). A changed
    earlier month still shows in the hash. A run from before 2026-12-26 doesn't say which it had, and gets
    today's list."""
    month = record.metrics.get("members_to")
    return replace(ctx, members_to=date.fromisoformat(month)) if month else ctx


def load_dollar_volume(
    ctx: DataContext, symbols: Sequence[str], start: date, end: date, lookback: int
) -> DollarVolume:
    """Trailing dollar volume for tiered costs, from cached SIP daily bars with `lookback` sessions of
    history before `start` where they are cached (else from `start`: the first fills then cost more)."""
    early = ctx.calendar.offset_sessions(start, -lookback)
    wanted = list(dict.fromkeys(symbols))
    late = ctx.cache.missing(wanted, early, end, Timeframe.DAY1, Feed.SIP)
    days: dict[str, np.ndarray] = {}
    means: dict[str, np.ndarray] = {}
    for first, group in (
        (early, [s for s in wanted if s not in late]),
        (start, [s for s in wanted if s in late]),
    ):
        sessions = ctx.calendar.sessions(first, end)
        for i in range(0, len(group), VOLUME_CHUNK):  # a wide universe doesn't fit in memory twice
            chunk = group[i : i + VOLUME_CHUNK]
            bars = ctx.cache.get_bars(chunk, first, end, Timeframe.DAY1, feed=Feed.SIP, offline=True)
            by_symbol = {str(k): b for k, b in bars.groupby(level="symbol")}
            for symbol in chunk:
                own = by_symbol.get(symbol, bars.iloc[:0])
                days[symbol], means[symbol] = trailing_dollar_volume(own, sessions, lookback)
    return DollarVolume(days, means)


# ---------------------------------------------------------------- single runs
class NotYetMemberError(ValueError):
    """A strategy ordered a stock before it was on the run's list."""


class WarmupGate(Strategy):
    """Lets a strategy see history before `first_session` (indicator warm-up) but not trade before it, and
    refuses orders in a stock before its month in `joined`: that it will join is known only later. A stock
    that left the list may still be sold, or bought by a rule that picked it while it was a member."""

    def __init__(
        self, inner: Strategy, first_session: date, joined: Mapping[str, date] | None = None
    ) -> None:
        self.inner = inner
        self.first_session = first_session
        self.joined = joined or {}
        self.name = inner.name
        self.horizon = inner.horizon
        self.benchmark = inner.benchmark

    def prepare(self, bars: pd.DataFrame) -> pd.DataFrame | None:
        return self.inner.prepare(bars)

    def on_start(self, ctx: Context) -> None:
        self.inner.on_start(ctx)

    def on_bar(self, ctx: Context, data: DataView) -> Decision:
        decision = self.inner.on_bar(ctx, data)
        if ctx.session < self.first_session:
            return None
        if self.joined and decision:
            wanted = decision if isinstance(decision, dict) else {o.symbol: o.quantity for o in decision}
            for symbol, amount in wanted.items():
                since = self.joined.get(symbol)
                if amount and since is not None and since > ctx.session:
                    raise NotYetMemberError(
                        f"{self.name} orders {symbol} on {ctx.session}, but it joined the run's list only on "
                        f"{since}: lookahead. `universe` and the bands hold every stock that was ever a "
                        "member; choose among `members_on(env.universe, ctx.session)`, with "
                        "`needs_universe = True`"
                    )
        return decision

    def on_end(self, ctx: Context) -> None:
        self.inner.on_end(ctx)


def strategy_env(resolved: ResolvedRun, inputs: RunInputs) -> StrategyEnv:
    return StrategyEnv(
        symbols=inputs.symbols,
        calendar=inputs.calendar,
        max_position_fraction=resolved.portfolio.max_position_fraction,
        shorting_enabled=resolved.portfolio.shorting_enabled,
        universe=inputs.universe,
        action_dates=inputs.action_dates,
        exclusion_days=resolved.exclusion_days,
        bar=resolved.run.timeframe.length,
    )


def _trim(result: BacktestResult, first_session: date) -> BacktestResult:
    """Drop the warm-up sessions (no trading happened there) from the equity curve."""
    eq = result.equity
    if eq.empty:
        return result
    keep = pd.DatetimeIndex(eq.index).tz_convert("America/New_York").date >= first_session
    return dataclasses.replace(result, equity=eq[keep])


def stale_notes(messages: Sequence[str]) -> list[str]:
    """The messages about holdings that stopped trading, for a run's notes."""
    return [m for m in messages if STALE_NOTE in m]


def unsold_cost(result: BacktestResult) -> float:
    """About what selling the positions still open at the end would cost, at the run's average cost rate."""
    if result.fills.empty:
        return 0.0
    free = [ExitReason.DELISTED.value, ExitReason.CASH_IN_LIEU.value]  # settled, not traded
    fills = result.fills[~result.fills["reason"].isin(free)]
    traded = float((fills["quantity"] * fills["price"]).sum())
    rate = float((fills["slippage_cost"] + fills["commission"]).sum()) / traded
    return rate * result.portfolio.gross_exposure()


def long_hold_notes(days: int, result: BacktestResult) -> list[str]:
    """What a reader of a run with holds of up to `days` sessions must know."""
    notes = [
        f"up to {days} sessions, research only: it can't be a main test, traded or promoted. "
        "Idle cash earns no interest and taxes aren't counted."
    ]
    book = result.portfolio
    if held := len(book.positions):
        notes.append(
            f"{held} still open at the end, {book.gross_exposure() / book.equity():.0%} of the account "
            f"at the last close. Selling them would cost about ${unsold_cost(result):,.0f} more; only the "
            "check cost_stress counts that. They aren't in the trade list."
        )
    if book.dividends:
        notes.append(
            f"${book.dividends:,.0f} of dividends went to cash, which earns no interest; SPY's in the "
            "comparison are reinvested. They count in the account, not in the trade list."
        )
    ended = [f.symbol for f in book.fills if f.reason is ExitReason.DELISTED]
    if ended:
        notes.append(f"{len(ended)} ended early, because the ticker stopped trading: settled, not sold.")
    return [f"{LONG_HOLD_NOTE}: {n}" for n in notes]


def few_blocks_note(long_hold: int, sessions: int, block: int) -> list[str]:
    """A warning if the bootstrap of a long run (`long_hold` isn't 0) had only few blocks to draw from."""
    if (
        not long_hold
        or (blocks := sessions / block) >= load_config(LONG_HOLDS, LongHoldLimits).note_below_blocks
    ):
        return []
    return [
        f"{LONG_HOLD_NOTE}: the check bootstrap_sharpe says little, with only {blocks:.0f} blocks "
        f"of {block} sessions."
    ]


def _first_bar_session(resolved: ResolvedRun, inputs: RunInputs, first: date) -> date:
    """The session a run that starts on session `first` reads its first bar from (its warm-up)."""
    warmup = resolved.run.warmup_sessions
    if not warmup:
        return first
    return max(inputs.calendar.offset_sessions(first, -warmup), date(1900, 1, 1))


def run_backtest(
    resolved: ResolvedRun,
    inputs: RunInputs,
    *,
    params: Mapping[str, Any] | None = None,
    start: date | None = None,
    end: date | None = None,
    cost_multiplier: float = 1.0,
    delay: int = 0,
) -> BacktestResult:
    """One engine run of the configured strategy over `[start, end]` (defaults: the run's dates)."""
    run = resolved.run
    first = start or run.start
    last = end or resolved.end
    sessions = inputs.calendar.sessions(first, last)
    if not sessions:
        raise ValueError(f"no sessions between {first} and {last}")
    data_start = _first_bar_session(resolved, inputs, sessions[0]) if run.warmup_sessions else first
    env = dataclasses.replace(strategy_env(resolved, inputs), first_session=sessions[0])
    strategy: Strategy = build_strategy(run.strategy, run.params if params is None else params, env)
    strategy = WarmupGate(strategy, sessions[0], inputs.joined)
    if delay:
        strategy = Delayed(strategy, delay)
    costs = resolved.costs.model_copy(update={"multiplier": resolved.costs.multiplier * cost_multiplier})
    bars = inputs.slice(data_start, last)
    if bars.empty:
        raise ValueError(f"no bars between {first} and {last} for {', '.join(inputs.symbols)}")
    if run.long_hold is not None and inputs.endings is None:
        raise ValueError(f"{run.name}: a long_hold needs the endings table, or dead stocks keep their price")
    result = Backtest(
        strategy,
        bars,
        calendar=inputs.calendar,
        portfolio=resolved.limits,
        execution=resolved.execution,
        cost_model=build_cost_model(costs, inputs.dollar_volume, inputs.calendar),
        actions=inputs.actions,
        endings=inputs.endings,
        stale_after_sessions=resolved.research.stale_after_sessions,
        strict_holds=run.long_hold is not None,
    ).run()
    return _trim(result, sessions[0])


def run_benchmark(resolved: ResolvedRun, inputs: RunInputs, start: date, end: date) -> BacktestResult:
    """Buy & hold the benchmark (SPY) on daily bars over `[start, end]`, same costs and starting cash."""
    return Backtest(
        BuyAndHold(resolved.research.benchmark),
        inputs.benchmark_slice(start, end),
        calendar=inputs.calendar,
        portfolio=resolved.portfolio,
        execution=resolved.execution,
        cost_model=build_cost_model(resolved.costs, inputs.dollar_volume, inputs.calendar),
        actions=inputs.benchmark_actions,
    ).run()


def fingerprint(fills: pd.DataFrame, equity: pd.DataFrame) -> str:
    """Identifies a result exactly: same fills and same equity curve, same fingerprint."""
    return hashlib.sha256(f"{frame_hash(fills)}|{frame_hash(equity)}".encode()).hexdigest()


# ---------------------------------------------------------------- walk-forward windows, maybe in parallel
MAX_WINDOWS_WORKERS = 61  # Windows can't wait for more processes at once
POLL_SECONDS = 0.5  # how often the parent wakes up, so that Ctrl+C reaches it on Windows too

TrialLog = Callable[[str, Mapping[str, Any], Metrics], None]  # kind, parameters, metrics


@dataclass
class WindowRun:
    """One walk-forward window: the chosen parameters and their test run."""

    best: dict[str, Any]
    train: Metrics
    test: Metrics
    equity: pd.DataFrame
    fills: pd.DataFrame
    trades: pd.DataFrame
    notes: list[str] = field(default_factory=list)  # holdings that stopped trading


def run_window(
    resolved: ResolvedRun, inputs: RunInputs, window: Window, points: list[dict[str, Any]], log: TrialLog
) -> WindowRun:
    """Choose the best of `points` on the training window, then trade the test window with it. `log` gets
    every backtest as soon as it is done."""

    def measure(result: BacktestResult) -> tuple[Metrics, pd.DataFrame]:
        return metrics_for(result, inputs.actions, inputs.calendar, resolved.research.periods_per_year)

    scored = []
    for params in points:
        m, _ = measure(
            run_backtest(resolved, inputs, params=params, start=window.train_start, end=window.train_end)
        )
        log("walk_forward_train", params, m)
        score = m.sharpe if resolved.run.walk_forward.select_by == "sharpe" else m.total_return
        scored.append((score if math.isfinite(score) else -math.inf, params, m))
    _, best, train_m = max(scored, key=lambda s: s[0])
    test = run_backtest(resolved, inputs, params=best, start=window.test_start, end=window.test_end)
    test_m, trades = measure(test)
    log("walk_forward_test", best, test_m)
    return WindowRun(best, train_m, test_m, test.equity, test.fills, trades, stale_notes(test.messages))


def research_workers(workers: int) -> int:
    """`workers`, if a walk-forward run may use that many processes here; else an error that says why not."""
    if workers < 1:
        raise ValueError(f"the number of research workers must be at least 1, not {workers}")
    if sys.platform == "win32" and workers > MAX_WINDOWS_WORKERS:
        raise ValueError(f"Windows allows at most {MAX_WINDOWS_WORKERS} research workers, not {workers}")
    if workers > 1 and (importing_the_script() or multiprocessing.parent_process() is not None):
        raise ValueError(
            "a child process can't start research workers. If this is a script, put its work under "
            'if __name__ == "__main__": because each worker runs the rest of the script again'
        )
    return workers


@dataclass
class _Failure:
    """What stopped a window in a worker, in a form that always reaches the parent."""

    pickled: bytes | None  # the exception, if it can be sent
    text: str
    trace: str

    @classmethod
    def of(cls, exc: BaseException) -> _Failure:
        try:
            pickled = pickle.dumps(exc)
            pickle.loads(pickled)
        except Exception:
            pickled = None
        text = "".join(traceback.format_exception_only(exc)).strip()
        return cls(pickled, text, "".join(traceback.format_exception(exc)))

    def exception(self) -> BaseException:
        """The exception (a RuntimeError with its text if it can't be rebuilt here), with the worker's
        traceback as a note."""
        error: BaseException = RuntimeError(f"in a research worker: {self.text}")
        if self.pickled is not None:
            with contextlib.suppress(Exception):  # e.g. a class that only the worker's script defines
                error = pickle.loads(self.pickled)
        error.add_note(f"Traceback in the worker:\n{self.trace}")
        return error


@dataclass
class _WindowReport:
    """What a worker sends back: its trials in order, then the window or what stopped it (neither if the
    parent asked it to stop)."""

    trials: list[tuple[str, Mapping[str, Any], Metrics]] = field(default_factory=list)
    run: WindowRun | None = None
    failure: _Failure | None = None


class _StopRequestedError(Exception):
    """The parent doesn't want the rest of the window any more."""


_STOP: list[Event] = []  # in a worker: set when the parent stops early


def _start_worker(stop: Event) -> None:
    """Ctrl+C reaches every process of a console: the parent decides, and the workers finish their current
    backtest, so that its trial isn't lost."""
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    _STOP[:] = [stop]
    parent = multiprocessing.parent_process()
    if parent is not None:
        threading.Thread(target=_end_with, args=(parent.sentinel,), daemon=True).start()


def _end_with(sentinel: int) -> None:
    """End this process when the parent does: if that is killed, an idle worker would wait for ever."""
    connection.wait([sentinel])
    os._exit(1)


def _check_stop() -> None:
    if any(stop.is_set() for stop in _STOP):
        raise _StopRequestedError


def _window_task(
    resolved: ResolvedRun, inputs: RunInputs, window: Window, points: list[dict[str, Any]]
) -> _WindowReport:
    report = _WindowReport()

    def log(kind: str, params: Mapping[str, Any], m: Metrics) -> None:
        report.trials.append((kind, params, m))
        _check_stop()

    try:
        _check_stop()
        own = dataclasses.replace(inputs)  # set up again: `members_on` doesn't know a frame that was pickled
        report.run = run_window(resolved, own, window, points, log)
    except _StopRequestedError:
        pass
    except BaseException as exc:  # an interrupt too: the trials before it must reach the registry
        report.failure = _Failure.of(exc)
    return report


def windows_in_parallel(
    resolved: ResolvedRun,
    inputs: RunInputs,
    windows: Sequence[Window],
    points: list[dict[str, Any]],
    workers: int,
    log: TrialLog,
) -> Generator[WindowRun, None, None]:
    """`run_window` for each window in `workers` processes; results and `log` calls come in window order, in
    this process, so the caller sees what one process would have done.

    If it ends early (an error, Ctrl+C, the caller closes it), waiting windows are cancelled, running ones
    stop after their current backtest, and the trials of every window that ran are logged, in window order.
    Only a worker that is killed takes the trials of its unfinished window with it, and those of the other
    windows running at that moment.

    Processes are spawned on every platform (forking a process that has threads is unsafe), so a script
    that gets here needs `if __name__ == "__main__":`. Each worker holds its own copy of its window's bars."""
    context = multiprocessing.get_context("spawn")
    stop = context.Event()
    # `initargs` stay small: each worker has to read them before the next one is started.
    pool = ProcessPoolExecutor(
        min(research_workers(workers), len(windows)), context, initializer=_start_worker, initargs=(stop,)
    )
    waiting = deque(windows)
    running: deque[Future[_WindowReport]] = deque()

    def log_trials(report: _WindowReport) -> None:
        while report.trials:  # one by one: an interrupt here can't log the others twice
            log(*report.trials[0])
            del report.trials[0]

    try:
        while waiting or running:
            while waiting and len(running) <= workers:  # one spare: few slices wait in memory
                w = waiting.popleft()
                sessions = inputs.calendar.sessions(w.train_start, w.train_end)
                first = _first_bar_session(resolved, inputs, sessions[0]) if sessions else w.train_start
                own = dataclasses.replace(inputs, bars=inputs.slice(first, w.test_end))
                running.append(pool.submit(_window_task, resolved, own, w, points))
            while not futures.wait([running[0]], timeout=POLL_SECONDS).done:
                pass
            report = running[0].result()
            log_trials(report)
            running.popleft()
            if report.failure is not None:
                raise report.failure.exception()
            assert report.run is not None
            yield report.run
    finally:
        stop.set()
        pool.shutdown(cancel_futures=True)
        for future in running:
            if not future.cancelled() and future.exception() is None:
                log_trials(future.result())


# ---------------------------------------------------------------- evaluation
@dataclass
class Evaluation:
    """Everything one `wf backtest` / `wf run` produced."""

    record: RunRecord
    metrics: Metrics
    benchmark: Metrics
    champion: Metrics | None
    checks: list[Check]
    trades: pd.DataFrame
    fills: pd.DataFrame
    daily: pd.DataFrame  # session x [strategy, benchmark, champion?] equity
    dsr: DeflatedSharpe
    bootstrap: BootstrapResult | None = None
    random_entry: RandomEntryResult | None = None
    sub_periods: SubPeriodResult | None = None
    sweep: pd.DataFrame | None = None
    plateau: PlateauResult | None = None
    windows: pd.DataFrame | None = None
    stress: Metrics | None = None
    delayed: Metrics | None = None
    notes: list[str] = field(default_factory=list)
    main_test: StudyResult | None = None  # the verdict, if the run was a study's main test

    @property
    def run_id(self) -> str:
        return self.record.run_id


class Experiment:
    """Evaluates one resolved run config with the registry and output folders."""

    def __init__(
        self,
        resolved: ResolvedRun,
        inputs: RunInputs,
        registry: Registry,
        *,
        author: str = "human",
        commit: str | None = None,
        now: datetime | None = None,
        study: str = "",
        bonds: pd.Series | None = None,
        workers: int = 1,
        check_costs: bool = True,
        base_costs: CostConfig | None = None,
    ) -> None:
        """`study`: this backtest is that study's registered main test (SPEC §7.2); it needs `bonds`, the
        returns of `bond_returns`. `workers`: processes for `walk_forward` (see `research_workers`); the
        results don't depend on it. `check_costs`: refuse a run below the cost rules; off only to
        reproduce one from before them. `base_costs`: the system's, which it is measured by (default: read
        from the system config)."""
        self.workers = research_workers(workers)
        self.bonds = bonds
        self.study = study
        self.gap = 0  # the study's `holding_gap_sessions`
        self.flat_overnight = False  # the study's run never held anything at a session's close
        self.against_cash = False  # the study's main test is against cash instead of SPY
        self.bills = pd.Series(dtype=float)  # then: the T-bill returns, by session
        self.resolved = resolved
        self.inputs = inputs
        self.registry = registry
        self.author = author
        self.commit = commit if commit is not None else git_commit()
        self.created = now or datetime.now(UTC)
        self.cfg = resolved.run
        self.research = resolved.research
        self.check_costs = check_costs
        stored = resolved.model_dump(mode="json", include={"run", "costs"})
        self.low_costs = stored_low_costs(stored, base_costs, by_symbol=True)
        # Benchmarks are logged but aren't candidates: they don't add to the trial count.
        self.is_benchmark = strategy_class(self.cfg.strategy).benchmark
        self.long_hold = resolved.run.long_hold.max_holding_days if resolved.run.long_hold else 0

    # ------------------------------------------------------------ helpers
    def _run_id(self, kind: str) -> str:
        parts = (kind, self.resolved.hash, self.inputs.data_hash, self.commit, self.cfg.seed, self.created)
        content = "|".join(map(str, parts))
        return new_run_id(hashlib.sha256(content.encode()).hexdigest(), self.created)

    def _metrics(self, result: BacktestResult) -> tuple[Metrics, pd.DataFrame]:
        return metrics_for(result, self.inputs.actions, self.inputs.calendar, self.research.periods_per_year)

    def _trial(
        self, run_id: str, kind: str, params: Mapping[str, Any], m: Metrics, *, counted: bool = True
    ) -> None:
        def num(x: float) -> float | None:
            return x if math.isfinite(x) else None

        self.registry.record_trial(
            TrialRecord(
                run_id=run_id,
                kind=kind,
                name=self.cfg.name,
                strategy=self.cfg.strategy,
                author=self.author,
                params=params,
                start=m.start,
                end=m.end,
                sharpe=num(m.sharpe),
                daily_sharpe=num(m.daily_sharpe),
                total_return=num(m.total_return),
                sessions=m.sessions,
                counted=counted,
            )
        )

    def _benchmark(self, daily: pd.Series) -> tuple[Metrics, pd.Series]:
        if daily.empty:
            raise ValueError("the strategy run produced no equity curve (no bars in range?)")
        bench = run_benchmark(self.resolved, self.inputs, daily.index[0], daily.index[-1])
        m, _ = metrics_for(
            bench, self.inputs.benchmark_actions, self.inputs.calendar, self.research.periods_per_year
        )
        return m, session_equity(bench.equity)

    def _champion(self, daily: pd.Series) -> tuple[Metrics | None, pd.Series | None]:
        champion = self.registry.champion()
        if champion is None:
            return None, None
        rec = self.registry.get_run(champion)
        path = Path(rec.artifacts_path) / "daily_equity.parquet"
        if not path.exists():
            return None, None
        eq = pd.read_parquet(path)["strategy"]
        eq.index = [pd.Timestamp(d).date() for d in eq.index]
        eq = eq[(eq.index >= daily.index[0]) & (eq.index <= daily.index[-1])]
        if eq.empty:
            return None, None
        first = float(eq.iloc[0])
        rebased = eq / first * self.resolved.portfolio.starting_cash
        frame = pd.DataFrame(
            {"equity": rebased.to_numpy()},
            index=pd.DatetimeIndex([pd.Timestamp(d, tz="America/New_York") for d in rebased.index]),
        )
        m = compute_metrics(
            frame,
            pd.DataFrame(),
            starting_equity=self.resolved.portfolio.starting_cash,
            periods=self.research.periods_per_year,
        )
        return m, rebased

    def _dsr(self, m: Metrics) -> DeflatedSharpe:
        return deflated_sharpe(
            m.daily_sharpe,
            m.sessions,
            m.skew,
            m.kurtosis,
            self.registry.trial_count(),
            self.registry.trial_sharpe_variance(),
        )

    def _common_checks(self, m: Metrics, bench: Metrics) -> list[Check]:
        r = self.research
        other = self.is_benchmark or self.against_cash
        return [
            Check(
                "beats_benchmark",
                None if other else m.sharpe > bench.sharpe,
                m.sharpe,
                bench.sharpe,
                f"Sharpe vs buy & hold {r.benchmark} over the same sessions"
                + ("; no bar: the main test is against cash" if self.against_cash else ""),
            ),
        ]

    def _statistics(
        self, daily: pd.Series, trades: pd.DataFrame, bars: pd.DataFrame
    ) -> tuple[BootstrapResult, RandomEntryResult | None, SubPeriodResult, list[Check]]:
        r = self.research
        start_cash = self.resolved.portfolio.starting_cash
        returns = daily / daily.shift(1).fillna(start_cash) - 1
        boot = bootstrap(
            returns,
            samples=r.bootstrap_samples,
            block=max(r.bootstrap_block_days, self.long_hold),  # days of one hold belong together
            confidence=r.confidence,
            seed=self.cfg.seed,
            periods=r.periods_per_year,
        )
        costs = self.resolved.costs
        rt_cost = 2 * costs.half_spread_bps * costs.multiplier / 10_000
        flat = costs.tiered is None and not costs.half_spread_by_symbol
        if not flat and len(trades):  # random trades pay what the real ones did
            rt_cost = float(trades["costs"].sum() / (trades["quantity"] * trades["entry_price"]).sum())
        rnd = None
        if not self.long_hold:
            rnd = random_entry_benchmark(
                trades,
                bars,
                samples=r.random_entry_samples,
                percentile=r.random_entry_percentile,
                round_trip_cost=rt_cost,
                seed=self.cfg.seed,
                actions=self.inputs.actions,
                endings=self.inputs.endings,
            )
        sub = sub_period_consistency(daily, start_cash, top_days=r.top_days)
        lo = (1 - r.confidence) / 2 * 100
        checks = [
            Check(
                "bootstrap_sharpe",
                boot.sharpe_low > 0 if math.isfinite(boot.sharpe_low) else None,
                boot.sharpe_low,
                0.0,
                f"{lo:g}th percentile of block-bootstrap Sharpe "
                f"({boot.samples} samples, {boot.block}-day blocks)",
            ),
            Check(
                "random_entry",
                rnd.actual > rnd.threshold if rnd.trades else None,
                rnd.actual,
                rnd.threshold,
                f"net trade P&L vs the {r.random_entry_percentile:g}th percentile "
                f"of {rnd.samples} random-entry runs",
            )
            if rnd is not None
            # its draws are independent, but long holds overlap and share one market: too easy to beat
            else Check("random_entry", None, None, None, "not valid for long, overlapping holds; not run"),
            Check(
                "positive_months",
                sub.positive_month_share >= r.min_positive_month_share
                if math.isfinite(sub.positive_month_share)
                else None,
                sub.positive_month_share,
                r.min_positive_month_share,
                "share of months with positive P&L",
            ),
            Check(
                "profit_concentration",
                sub.top_days_share <= r.top_days_max_share if math.isfinite(sub.top_days_share) else None,
                sub.top_days_share,
                r.top_days_max_share,
                f"share of total profit from the best {r.top_days} days (n/a when unprofitable)",
            ),
        ]
        return boot, rnd, sub, checks

    def _artifacts(
        self,
        run_id: str,
        daily: pd.DataFrame,
        fills: pd.DataFrame,
        trades: pd.DataFrame,
        extra: dict[str, Any],
    ) -> Path:
        folder = self.research.runs_dir / run_id
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "resolved_config.json").write_text(
            json.dumps(self.resolved.model_dump(mode="json"), indent=2, sort_keys=True), encoding="utf-8"
        )
        out = daily.copy()
        out.index = pd.Index([str(d) for d in out.index], name="session")
        out.to_parquet(folder / "daily_equity.parquet")
        fills.to_parquet(folder / "fills.parquet")
        trades.to_parquet(folder / "trades.parquet")
        (folder / "summary.json").write_text(
            json.dumps(extra, indent=2, sort_keys=True, default=str), encoding="utf-8"
        )
        return folder

    def _finish(
        self,
        kind: str,
        run_id: str,
        m: Metrics,
        bench: Metrics,
        champion: Metrics | None,
        daily: pd.DataFrame,
        fills: pd.DataFrame,
        trades: pd.DataFrame,
        equity: pd.DataFrame,
        checks: list[Check],
        dsr: DeflatedSharpe,
        report: bool,
        main_returns: tuple[pd.Series, ...] | None = None,
        **parts: Any,
    ) -> Evaluation:
        metrics: dict[str, Any] = m.to_dict() | {
            "benchmark_sharpe": bench.sharpe,
            "benchmark_total_return": bench.total_return,
            "benchmark_cagr": bench.cagr,
            "benchmark_max_drawdown": bench.max_drawdown,
            "deflated_sharpe": dsr.probability if math.isfinite(dsr.probability) else None,
            "trials": dsr.trials,
        }
        metrics["mislisted_dividends"] = MISLISTED_RULE  # left out; a run without this mark counted them
        if self.inputs.action_fixes:  # `reproduce`: outside a band, a run without this mark read all rows
            metrics["action_fixes"] = True
        if self.inputs.members_to is not None:  # `with_run_members`
            metrics["members_to"] = self.inputs.members_to.isoformat()
        if self.inputs.added_actions:  # what `reproduce` replays, whatever the table says by then
            metrics["added_actions"] = self.inputs.added_actions
        if self.inputs.endings:  # `reproduce`: outside a band, a run without this mark settled no dead ticker
            metrics["endings"] = True
        if self.low_costs.what:
            note = f"{LOW_COSTS_NOTE}: {self.low_costs.what} ({self.low_costs.approved})"
            parts["notes"] = [*parts.get("notes", []), note]
        record = RunRecord(
            run_id=run_id,
            kind=kind,
            name=self.cfg.name,
            strategy=self.cfg.strategy,
            author=self.author,
            config=self.resolved.model_dump(mode="json"),
            config_hash=self.resolved.hash,
            git_commit=self.commit,
            data_hash=self.inputs.data_hash,
            feature_hash=FEATURE_HASH_NONE,
            seed=self.cfg.seed,
            start=m.start,
            end=m.end,
            holdout=self.resolved.holdout,
            metrics=metrics,
            checks=[c.to_dict() for c in checks],
            fingerprint=fingerprint(fills, equity),
            created_at=self.created.isoformat(timespec="seconds"),
        )
        ev = Evaluation(
            record=record,
            metrics=m,
            benchmark=bench,
            champion=champion,
            checks=checks,
            trades=trades,
            fills=fills,
            daily=daily,
            dsr=dsr,
            **parts,
        )
        folder = self._artifacts(run_id, daily, fills, trades, {"metrics": metrics, "checks": record.checks})
        record.artifacts_path = str(folder)
        if report:
            path = self.research.reports_dir / f"{run_id}.html"
            write_report(path, self._report_data(ev))
            record.report_path = str(path)
        if self.study and main_returns:
            own, base, spy, bonds, held = main_returns
            used = pd.DataFrame(
                {"strategy": own, "benchmark": base, "market": spy, "bonds": bonds, "held": held}
            )
            used = used.rename(index=str)
            used.to_parquet(folder / "main_test_returns.parquet")  # the verdict's exact input
            # not in data_hash, which `wf reproduce` compares without the study
            record.metrics = {**record.metrics, "bond_returns_hash": frame_hash(bonds)}
            if self.against_cash:
                record.metrics["bill_returns_hash"] = frame_hash(base)
            events = trades["entry_session"].nunique() if len(trades) else 0  # one day's entries: one event
            ev.main_test = self.registry.record_main_run(
                record, self.study, own, base, events, market=spy, bonds=bonds, held=held,
                flat_overnight=self.flat_overnight,
                **self._study_identity(),
            )  # fmt: skip
        else:
            self.registry.record_run(record)
        return ev

    def _study_identity(self) -> dict[str, Any]:
        name = CASH if self.against_cash else self.research.benchmark
        return {"benchmark_name": name, "config_hash": config_hash(self.cfg)}

    def _returns(self, equity: pd.Series) -> pd.Series:
        return equity / equity.shift(1).fillna(self.resolved.portfolio.starting_cash) - 1

    def _main_returns(
        self, strategy: pd.Series, cash: pd.Series, bench: pd.Series, fills: pd.DataFrame
    ) -> tuple[pd.Series, ...]:
        """The daily returns of the strategy, of the benchmark its main test declared, of SPY (all from their
        daily equity), of the bonds and of always holding the strategy's average positions. A session on which
        none of the strategy's symbols traded keeps the last equity.

        Against cash, the benchmark is the T-bill return, and the share of the account that was idle at the
        previous close (`cash` over equity, between 0 and 1) earns it too, which the engine doesn't pay. So
        the gain is the return less bill interest on the invested share only (net of shorts)."""
        days = self.inputs.calendar.sessions(strategy.index[0], strategy.index[-1])
        index = pd.Index(sorted({*days, *strategy.index}), name=strategy.index.name)
        own, spy = self._returns(strategy.reindex(index).ffill()), self._returns(bench.reindex(index))
        assert self.bonds is not None
        bonds = self.bonds.reindex(index)
        weights, moves = positions(
            fills, self.inputs.bars, self.inputs.actions, strategy, cash, self.inputs.endings, index,
            gap=self.gap,
        )  # fmt: skip
        if not self.against_cash:
            held = pd.Series(always_holding(weights, moves, gap=self.gap), index)
            # by the copy, not the positions: one held only at the last close earns nothing here either
            self.flat_overnight = np.allclose(held, 0.0, rtol=0, atol=1e-12)
            return own, spy, spy, bonds, held
        bills = self.bills.reindex(index)
        held = pd.Series(always_holding(weights, moves, bills.to_numpy(), gap=self.gap), index)
        self.flat_overnight = np.allclose(held, bills, rtol=0, atol=1e-12)
        idle = (cash / strategy).clip(0, 1).reindex(index).ffill().shift(1).fillna(1.0)
        return own + idle * bills, bills, spy, bonds, held

    def _check_study(self, robustness: bool = True, walk: bool = False) -> None:
        """Before anything runs: a registered main test runs once, as its study and with every check."""
        if walk:
            self.cfg.refuse_long_hold("a walk-forward run", NO_LONG_WALK_FORWARD)
        if self.study:
            self.cfg.refuse_long_hold("a main test", NO_LONG_MAIN_TEST)
        if self.study and not robustness:
            raise ValueError("a main test needs the robustness checks: run it without --fast")
        registered = self.registry.registration(self.study) if self.study else None
        self.against_cash = registered is not None and registered[0].benchmark == CASH
        if self.check_costs and not self.low_costs.allowed:
            raise ValueError(f"{self.cfg.name}: {self.low_costs.refusal()} ({LOW_COSTS_HINT})")
        self.registry.check_run(self.cfg.name, self.study, **(self._study_identity() if self.study else {}))
        if self.study and self.bonds is None:
            raise ValueError("a main test needs the bond fund's daily returns")
        if registered is not None:
            self.gap = registered[1].holding_gap_sessions
        if registered is not None and self.against_cash:
            self.bills = bill_returns(registered[1], self.inputs.calendar, self.cfg.start, self.resolved.end)

    def _report_data(self, ev: Evaluation) -> ReportData:
        overnight = None
        if self.cfg.strategy == "overnight" and not self.inputs.benchmark_adjusted.empty:
            first, last = ev.daily.index[0], ev.daily.index[-1]
            adj = self.inputs.benchmark_adjusted
            days = session_dates(pd.DatetimeIndex(adj.index.get_level_values("timestamp")))
            overnight = decompose_returns(adj[(days >= first) & (days <= last)])
        return ReportData(
            run_id=ev.run_id,
            kind=ev.record.kind,
            name=self.cfg.name,
            strategy=self.cfg.strategy,
            description=self.cfg.description,
            benchmark=self.research.benchmark,
            provenance={
                "run_id": ev.run_id,
                "created": ev.record.created_at,
                "author": self.author,
                "git_commit": self.commit,
                "config_hash": ev.record.config_hash,
                "data_hash": ev.record.data_hash,
                "feature_hash": ev.record.feature_hash,
                "seed": str(self.cfg.seed),
                "symbols": f"{self.cfg.symbols} ({len(self.inputs.symbols)})",
                "bars": f"{self.cfg.feed}/{self.cfg.timeframe}",
                "holdout": "yes (flagged)" if self.resolved.holdout else "no",
            },
            params=dict(self.cfg.params),
            metrics=ev.metrics.to_dict(),
            benchmark_metrics=ev.benchmark.to_dict(),
            champion_metrics=ev.champion.to_dict() if ev.champion else None,
            checks=[c.to_dict() for c in ev.checks],
            dsr=dataclasses.asdict(ev.dsr),
            daily=ev.daily,
            trades=ev.trades,
            bootstrap=dataclasses.asdict(ev.bootstrap) if ev.bootstrap else None,
            random_entry=dataclasses.asdict(ev.random_entry) if ev.random_entry else None,
            monthly_pnl=ev.sub_periods.monthly if ev.sub_periods else None,
            sweep=ev.sweep,
            sweep_keys=list(self.cfg.sweep),
            plateau=dataclasses.asdict(ev.plateau) if ev.plateau else None,
            windows=ev.windows,
            overnight=overnight,
            stress=ev.stress.to_dict() if ev.stress else None,
            delayed=ev.delayed.to_dict() if ev.delayed else None,
            cost_multiplier=self.research.cost_stress_multiplier,
            delay_bars=self.research.delay_bars,
            notes=ev.notes,
        )

    def _daily_frame(self, strategy: pd.Series, bench: pd.Series, champion: pd.Series | None) -> pd.DataFrame:
        frame = pd.DataFrame({"strategy": strategy, "benchmark": bench.reindex(strategy.index)})
        if champion is not None:
            frame["champion"] = champion.reindex(strategy.index)
        return frame

    # ------------------------------------------------------------ wf backtest
    def backtest(self, *, robustness: bool = True, report: bool = True) -> Evaluation:
        """The configured strategy over the full period, with benchmark, robustness and report."""
        self._check_study(robustness)
        run_id = self._run_id("backtest")
        r = self.research
        result = run_backtest(self.resolved, self.inputs)
        m, trades = self._metrics(result)
        daily = session_equity(result.equity)
        bench, bench_daily = self._benchmark(daily)
        main_returns = None
        if self.study:  # before anything is logged: a result must not be seen without being recorded
            cash = session_equity(result.equity["cash"])
            main_returns = self._main_returns(daily, cash, bench_daily, result.fills)
            own, base, spy, bonds, held = main_returns
            self.registry.check_main_returns(self.study, own, base, spy, bonds, held, self.flat_overnight)
        self._trial(run_id, "backtest", self.cfg.params, m, counted=not self.is_benchmark)
        champ, champ_daily = self._champion(daily)
        checks: list[Check] = []
        parts: dict[str, Any] = {}
        notes: list[str] = stale_notes(result.messages)
        if self.long_hold:
            notes.extend(long_hold_notes(self.long_hold, result))
        if robustness:
            at_stress = run_backtest(self.resolved, self.inputs, cost_multiplier=r.cost_stress_multiplier)
            stressed, _ = self._metrics(at_stress)
            # after long holds much is still open at the end, and its sale isn't paid for yet
            stressed_pnl = stressed.net_pnl - (unsold_cost(at_stress) if self.long_hold else 0.0)
            self._trial(
                run_id, "diagnostic", {"cost_multiplier": r.cost_stress_multiplier}, stressed, counted=False
            )
            delayed, _ = self._metrics(run_backtest(self.resolved, self.inputs, delay=r.delay_bars))
            self._trial(run_id, "diagnostic", {"delay_bars": r.delay_bars}, delayed, counted=False)
            checks.append(
                Check(
                    "cost_stress",
                    stressed_pnl > 0,
                    stressed_pnl,
                    0.0,
                    f"net P&L at {r.cost_stress_multiplier:g}x costs"
                    + (", less the cost of selling what is still open" if self.long_hold else ""),
                )
            )
            retention = delayed.sharpe / m.sharpe if m.sharpe > 0 else math.nan
            checks.append(
                Check(
                    "delay",
                    retention >= r.delay_min_retention if math.isfinite(retention) else None,
                    retention,
                    r.delay_min_retention,
                    f"Sharpe kept when executing {r.delay_bars} bar(s) later "
                    f"({delayed.sharpe:.2f} vs {m.sharpe:.2f}); n/a if the original Sharpe <= 0",
                )
            )
            boot, rnd, sub, stat_checks = self._statistics(
                daily, trades, self.inputs.slice(self.cfg.start, self.resolved.end)
            )
            checks.extend(stat_checks)
            notes.extend(few_blocks_note(self.long_hold, m.sessions, boot.block))
            parts.update(bootstrap=boot, random_entry=rnd, sub_periods=sub, stress=stressed, delayed=delayed)
            if self.cfg.sweep:
                table, plat = self._sweep(run_id)
                parts.update(sweep=table, plateau=plat)
                checks.append(
                    Check(
                        "parameter_plateau",
                        plat.ratio >= r.plateau_min_ratio if math.isfinite(plat.ratio) else None,
                        plat.ratio,
                        r.plateau_min_ratio,
                        f"neighbours keep this share of the best Sharpe ({plat.neighbours} neighbours); "
                        "n/a if the best Sharpe <= 0",
                    )
                )
            else:
                notes.append("No parameter sweep in the config: parameter sensitivity not checked.")
        else:
            notes.append("Robustness checks skipped (--fast).")
        if self.against_cash:
            notes.append(
                f"Main test against T-bills on the invested share; {r.benchmark} is shown for comparison."
            )
        dsr = self._dsr(m)
        checks = self._common_checks(m, bench) + checks
        frame = self._daily_frame(daily, bench_daily, champ_daily)
        if champ is None:
            notes.append("No champion yet (promotions start in milestone 6).")
        return self._finish(
            "backtest",
            run_id,
            m,
            bench,
            champ,
            frame,
            result.fills,
            trades,
            result.equity,
            checks,
            dsr,
            report,
            main_returns,
            notes=notes,
            **parts,
        )

    def _sweep(self, run_id: str) -> tuple[pd.DataFrame, PlateauResult]:
        rows = []
        points = []
        for params in grid(self.cfg.params, self.cfg.sweep):
            m, _ = self._metrics(run_backtest(self.resolved, self.inputs, params=params))
            self._trial(run_id, "sweep", params, m)
            rows.append({**{k: params[k] for k in self.cfg.sweep}, **_headline(m)})
            points.append((params, m.sharpe))
        return pd.DataFrame(rows), plateau(points, self.cfg.sweep)

    # ------------------------------------------------------------ wf run
    def walk_forward(self, *, report: bool = True) -> Evaluation:
        """Choose parameters on each training window, trade the next test window, stitch the tests."""
        if self.study:
            raise ValueError("a main test is a `wf backtest`: walk-forward runs have no 2x-cost check")
        self._check_study(walk=True)
        cfg, wf = self.cfg, self.cfg.walk_forward
        windows = walk_forward_windows(cfg.start, self.resolved.end, wf.train_months, wf.test_months)
        if not windows:
            raise ValueError(
                f"{cfg.start}..{self.resolved.end} is too short for one "
                f"{wf.train_months}-month training window"
            )
        run_id = self._run_id("walk_forward")
        points = grid(cfg.params, cfg.sweep)
        rows: list[dict[str, Any]] = []
        equity_parts: list[pd.DataFrame] = []
        trade_parts: list[pd.DataFrame] = []
        fill_parts: list[pd.DataFrame] = []
        stale: list[str] = []
        capital = self.resolved.portfolio.starting_cash
        log = functools.partial(self._trial, run_id)
        if self.workers > 1 and len(windows) > 1:
            runs = windows_in_parallel(self.resolved, self.inputs, windows, points, self.workers, log)
        else:
            runs = (run_window(self.resolved, self.inputs, w, points, log) for w in windows)
        with contextlib.closing(runs):  # an early end logs what the workers have done
            for w, test in zip(windows, runs, strict=True):
                test_m = test.test
                scale = capital / self.resolved.portfolio.starting_cash
                eq = test.equity[["equity", "gross"]] * scale
                if not eq.empty:
                    capital = float(eq["equity"].iloc[-1])
                equity_parts.append(eq)
                if len(test.trades):
                    t = test.trades.copy()
                    for col in ("quantity", "pnl", "costs"):
                        t[col] = t[col] * scale
                    trade_parts.append(t)
                fill_parts.append(test.fills)
                stale.extend(test.notes)
                rows.append(
                    {
                        "train": f"{w.train_start}..{w.train_end}",
                        "test": f"{w.test_start}..{w.test_end}",
                        "chosen": label(test.best, list(cfg.sweep)),
                        "train_sharpe": test.train.sharpe,
                        "test_sharpe": test_m.sharpe,
                        "test_return": test_m.total_return,
                        "test_trades": test_m.trades,
                    }
                )
        equity = pd.concat(equity_parts)
        trades = pd.concat(trade_parts, ignore_index=True) if trade_parts else metrics_for_empty()
        fills = pd.concat(fill_parts)
        start_cash = self.resolved.portfolio.starting_cash
        m = compute_metrics(
            equity,
            trades,
            starting_equity=start_cash,
            total_costs=float(trades["costs"].sum()) if len(trades) else 0.0,
            traded_value=float((fills["quantity"] * fills["price"]).sum()) if len(fills) else 0.0,
            forced_exits=int((fills["reason"] != "strategy").sum()) if len(fills) else 0,
            periods=self.research.periods_per_year,
        )
        daily = session_equity(equity)
        bench, bench_daily = self._benchmark(daily)
        champ, champ_daily = self._champion(daily)
        first_test = windows[0].test_start
        boot, rnd, sub, stat_checks = self._statistics(
            daily, trades, self.inputs.slice(first_test, self.resolved.end)
        )
        dsr = self._dsr(m)
        checks = self._common_checks(m, bench) + stat_checks
        notes = [
            "Stitched out-of-sample result: each test window starts from the previous window's ending "
            "equity; trade sizes and P&L are scaled to match.",
            "Cost stress and delay reruns are run by `wf backtest`, not per window.",
            *stale,
        ]
        if champ is None:
            notes.append("No champion yet (promotions start in milestone 6).")
        return self._finish(
            "walk_forward",
            run_id,
            m,
            bench,
            champ,
            self._daily_frame(daily, bench_daily, champ_daily),
            fills,
            trades,
            equity,
            checks,
            dsr,
            report,
            bootstrap=boot,
            random_entry=rnd,
            sub_periods=sub,
            windows=pd.DataFrame(rows),
            notes=notes,
        )


def metrics_for_empty() -> pd.DataFrame:
    return pd.DataFrame(columns=list(TRADE_COLUMNS))


def _headline(m: Metrics) -> dict[str, Any]:
    return {
        "sharpe": m.sharpe,
        "total_return": m.total_return,
        "max_drawdown": m.max_drawdown,
        "trades": m.trades,
    }


# ---------------------------------------------------------------- reproduce
@dataclass
class Reproduction:
    original: RunRecord
    fingerprint: str
    data_hash: str
    commit: str
    endings_left_out: bool = False  # there are some, but the run is from before they counted outside a band
    cash_in_lieu: bool = False  # the fills first differ by the cash for a split's fraction of a share
    no_stored_fills: bool = False  # another result on the same data, and nothing here to compare it with

    @property
    def identical(self) -> bool:
        return self.fingerprint == self.original.fingerprint

    @property
    def same_data(self) -> bool:
        return self.data_hash == self.original.data_hash

    @property
    def same_code(self) -> bool:
        return self.commit == self.original.git_commit


def reproduce(original: RunRecord, ctx: DataContext, *, commit: str | None = None) -> Reproduction:
    """Re-run a recorded run from its stored resolved config and compare fingerprints.

    Logs nothing to the registry: re-running isn't a new trial. The hand-kept corporate actions are those the
    run recorded: none for a run from before that table (2026-12-23), so it still gives its old result.
    Alpaca's wrong dividends are left out by the rule the run recorded; a run from before the first
    (2026-12-25) is repeated with them. In the same way a run outside a band settles dead tickers, and leaves
    out the actions of a ticker's earlier owner, only if it did so then.
    """
    if ctx.universe is None:
        fixed = bool(original.metrics.get("action_fixes"))
        ctx = bind_universe(ctx, "universe") if fixed else without_fixes(ctx)
    used = from_records(original.metrics.get("added_actions", []))
    rule = original.metrics.get("mislisted_dividends")  # an unknown one is refused
    ctx = replace(ctx, actions=ctx.actions.replace_added(used, ctx.calendar, rule=rule))
    ctx = with_run_members(ctx, original)
    resolved = ResolvedRun.model_validate(original.config)
    long = resolved.run.long_hold is not None  # always used the table, also if nothing of ours had ended
    settled = ctx.universe is not None or long or bool(original.metrics.get("endings"))
    inputs = load_inputs(ctx, resolved, endings=settled)
    current = commit if commit is not None else git_commit()
    if original.kind == "walk_forward":
        ev = _quiet_experiment(resolved, inputs, current).walk_forward(report=False)
        fp, fills = ev.record.fingerprint, ev.fills
    else:
        result = run_backtest(resolved, inputs)
        fp, fills = fingerprint(result.fills, result.equity), result.fills
    left_out = None if settled else _ended(ctx, inputs.symbols, resolved.end)
    unexplained = fp != original.fingerprint and inputs.data_hash == original.data_hash
    stored = _stored_fills(original) if unexplained else None
    return Reproduction(
        original, fp, inputs.data_hash, current,
        endings_left_out=left_out is not None and len(left_out) > 0,
        cash_in_lieu=stored is not None and _first_differs_by_cash_in_lieu(stored, fills),
        no_stored_fills=unexplained and stored is None,
    )  # fmt: skip


def _stored_fills(run: RunRecord) -> pd.DataFrame | None:
    """The run's fills, also in a container if it was made on Windows; None if they aren't here."""
    path = Path(run.artifacts_path.replace("\\", "/")) / "fills.parquet"
    return pd.read_parquet(path) if path.is_file() else None


def _first_differs_by_cash_in_lieu(old: pd.DataFrame, fills: pd.DataFrame) -> bool:
    """Do the stored fills lack `cash_in_lieu`, and equal the new ones up to the first of them? Later ones
    differ as a consequence, perhaps not only of that."""
    if fills.empty or old.empty:
        return False
    reason = ExitReason.CASH_IN_LIEU.value
    paid = fills.index[fills["reason"] == reason]
    if paid.empty or (old["reason"] == reason).any():
        return False

    def before(frame: pd.DataFrame) -> list[tuple[Any, ...]]:
        early = frame.loc[frame.index < paid[0], ["symbol", "side", "quantity", "price"]]
        return list(early.itertuples(name=None))

    return before(old) == before(fills)


def _quiet_experiment(resolved: ResolvedRun, inputs: RunInputs, commit: str) -> Experiment:
    """An experiment whose registry and outputs live in a throwaway folder (for reproduce)."""
    tmp = Path(tempfile.mkdtemp(prefix="wf-reproduce-"))
    research = resolved.research.model_copy(update={"runs_dir": tmp / "runs", "reports_dir": tmp / "reports"})
    quiet = resolved.model_copy(update={"research": research})
    # a run from before the cost rules must still reproduce
    return Experiment(quiet, inputs, Registry(tmp / "registry.db"), commit=commit, check_costs=False)
