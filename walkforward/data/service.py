"""Wiring and pipelines behind the data CLI: fetch, quality report, universe build.

`open_data` builds the cache, action store and sources from `configs/system.yaml`
and `.env`. Offline contexts have no sources at all, so nothing can reach the network. Outside a container an
offline context reads a private copy of the manifest, and an online one is refused while the services run
(`data/container.py`).
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import pandas as pd

from walkforward.config import BAND_SPEC, SystemConfig, normal_symbols
from walkforward.data.added_actions import load_tables, load_what_is_there
from walkforward.data.adjustments import action_dates
from walkforward.data.bars import Feed, Timeframe
from walkforward.data.cache import BarCache, FetchReport, dataset_name
from walkforward.data.calendar import MarketCalendar
from walkforward.data.close_fixes import load_close_fixes
from walkforward.data.container import in_container, private_manifest, refuse_shared_folder
from walkforward.data.corporate_actions import ActionStore, CacheMissError, InheritedActionStore
from walkforward.data.lost_files import LostFilesError, block, explain, lost_for_good
from walkforward.data.manifest import Manifest
from walkforward.data.quality import QualityReport, check_bars, load_allowlist
from walkforward.data.ratelimit import RateLimiter
from walkforward.data.sources import alpaca, reference
from walkforward.data.sources.base import BarSource, empty_actions
from walkforward.data.symbols import select_candidates
from walkforward.data.universe import build_universe, turnover
from walkforward.secrets import Secrets

log = logging.getLogger(__name__)

REFERENCE_MAX_AGE = timedelta(days=30)


@dataclass
class DataContext:
    """Everything the data commands need."""

    config: SystemConfig
    root: Path
    calendar: MarketCalendar
    manifest: Manifest
    cache: BarCache
    actions: ActionStore
    alpaca_http: alpaca.AlpacaHttp | None = None
    web: httpx.Client | None = None
    now: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))
    universe: str | None = None  # the broad-universe band in use, "us_broad:mid" (`bind_universe`)
    members_to: date | None = None  # leave out later months' members: an older run's symbols (`last_members`)
    drop_copy: Callable[[], object] | None = None  # deletes the private manifest copy, if there is one
    added_problem: str | None = None  # what is wrong with the added actions; names no company
    lost_problem: str | None = None  # datasets whose files are gone (`data/lost_files.py`), and what to do

    def on_progress(self, report: Callable[[], object]) -> None:
        """Call `report` after each request, stored or read file: long jobs show that they still work."""
        self.cache.progress = report
        self.actions.progress = report
        if self.alpaca_http is not None:
            self.alpaca_http.progress = report

    def close(self) -> None:
        if self.alpaca_http is not None:
            self.alpaca_http.close()
        if self.web is not None:
            self.web.close()
        if self.drop_copy is not None:
            self.drop_copy()


def open_data(
    config: SystemConfig,
    secrets: Secrets | None,
    *,
    offline: bool = False,
    transport: httpx.BaseTransport | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    whatever_added: bool = False,
    whatever_lost: bool = False,
) -> DataContext:
    """Build a data context. Online contexts need Alpaca keys in `secrets`. `whatever_added`, for
    the services: broken tables of added actions stop nothing; `added_problem` then says what is wrong.

    If all files of a dataset are gone that the manifest lists, this raises LostFilesError. `whatever_lost`,
    for the services and for commands that need no bars: it opens, `lost_problem` says so, and only a use of
    that dataset raises."""
    dc = config.data
    root = dc.root
    calendar = MarketCalendar()
    history = {Feed(k): v for k, v in dc.history_start.items()}
    http: alpaca.AlpacaHttp | None = None
    web: httpx.Client | None = None
    sources: dict[Feed, BarSource] = {}
    action_source = None
    delay = timedelta(minutes=dc.sip_delay_minutes)
    if not offline:
        if secrets is None:
            raise ValueError("online data access needs secrets")
        if not in_container():
            refuse_shared_folder(root)
        http = alpaca.AlpacaHttp(
            secrets.require("alpaca_api_key"),
            secrets.require("alpaca_secret_key"),
            limiter=RateLimiter(dc.rate_limit_per_minute),
            retries=dc.max_retries,
            timeout=dc.request_timeout_seconds,
            transport=transport,
        )
        web = httpx.Client(timeout=dc.request_timeout_seconds, transport=transport, follow_redirects=True)
        sources = {
            Feed.SIP: alpaca.AlpacaBarSource(http, Feed.SIP, sip_delay=delay, now=now),
            Feed.IEX: alpaca.AlpacaBarSource(http, Feed.IEX, sip_delay=delay, now=now),
        }
        action_source = alpaca.AlpacaActionSource(
            http, back_days=dc.actions_back_days, ahead_days=dc.actions_ahead_days
        )
    reserve_table = root / config.reserve.table
    if whatever_added:
        added, added_problem = load_what_is_there(calendar, reserve_table)
    else:
        added, added_problem = load_tables(calendar, reserve_table), None
    drop_copy: Callable[[], object] | None = None
    if offline and not in_container():
        manifest, drop_copy = private_manifest(root / "manifest.sqlite")
    else:
        manifest = Manifest(root / "manifest.sqlite")
    cache = BarCache(
        root,
        calendar,
        manifest,
        sources=sources,
        history_start=history,
        budget_bytes=dc.budget_bytes,
        symbols_per_request=dc.symbols_per_request,
        final_delay=delay,
        now=now,
        close_fixes=load_close_fixes(),
    )
    actions = ActionStore(
        root,
        manifest,
        action_source,
        symbols_per_request=dc.symbols_per_request,
        today=lambda: now().date(),
        added=added,
        calendar=calendar,
        settle_days=dc.actions_settle_days,
        recheck_hours=dc.actions_recheck_hours,
        retry_minutes=dc.actions_retry_minutes,
        now=now,
    )
    lost = lost_for_good(root, manifest, dc.lost_files_looks, dc.lost_files_look_seconds)
    ctx = DataContext(
        config, root, calendar, manifest, cache, actions, http, web, now,
        drop_copy=drop_copy, added_problem=added_problem, lost_problem=explain(lost) if lost else None,
    )  # fmt: skip
    if lost and not whatever_lost:
        ctx.close()
        raise LostFilesError(explain(lost))
    block(root, manifest, lost)
    return ctx


# ---------------------------------------------------------------- symbols
ENDINGS_FOLDER = "us_broad"  # whose tables of endings and action fixes serve runs outside a band


def _bound(ctx: DataContext) -> str | None:
    """The bound band. Callers also pass stand-ins with only a root: those read the top-100 universe."""
    band: str | None = getattr(ctx, "universe", None)
    return band


def universe_path(ctx: DataContext) -> Path:
    """The membership file in use: the top-100 universe, or the broad band `ctx` is bound to."""
    folder = ctx.root / "universe"
    bound = _bound(ctx)
    if bound is None:
        return folder / "universe.parquet"
    name, band = bound.split(":")
    return folder / name / f"{band}.parquet"


def load_endings(ctx: DataContext) -> pd.DataFrame | None:
    """How finished tickers ended (`data/endings.py`): one table for bands, the top 100 and fixed lists.

    Without the table a band is refused; the others go on as before it (None), and a run then notes a
    position in a dead ticker (`research.stale_after_sessions`).
    """
    folder = ctx.root / "universe" / ENDINGS_FOLDER if _bound(ctx) is None else universe_path(ctx).parent
    path = folder / "endings.parquet"
    if not path.exists():
        if _bound(ctx) is None:
            return None
        raise FileNotFoundError("no endings table: run `wf universe broad endings`")
    return pd.read_parquet(path)


def bind_universe(ctx: DataContext, spec: str) -> DataContext:
    """`ctx` reading the membership file that a run's `symbols` name (`us_broad:mid`, `us_broad:mid+core`).

    Other specs keep the top-100 universe. Symbols and membership must come from one universe, and callers
    of `universe_path` don't see the spec: `resolve_symbols` refuses a context bound to another one.
    A band's context also reads the actions filed under its members' earlier tickers. Every context leaves out
    those of a ticker's earlier owner and only flags splits that the prices contradict (`action_fixes`, one
    table as for `load_endings`). Without the table the top 100 and fixed lists read all rows, as before.
    """
    m = BAND_SPEC.match(normal_symbols(spec))
    plain = ctx.actions.base if isinstance(ctx.actions, InheritedActionStore) else ctx.actions
    out = replace(ctx, universe=m["band"] if m else None, actions=plain)
    if m is None:
        path = ctx.root / "universe" / ENDINGS_FOLDER / "action_fixes.parquet"
        if not path.exists():
            return out
        return replace(out, actions=InheritedActionStore(plain, empty_actions(), pd.read_parquet(path)))
    path = universe_path(out)
    if not path.exists():
        return out  # not built: `resolve_symbols` says so
    inherited = pd.read_parquet(path.with_name("inherited_actions.parquet"))
    fixes = pd.read_parquet(path.with_name("action_fixes.parquet"))
    return replace(out, actions=InheritedActionStore(plain, inherited, fixes))


def without_fixes(ctx: DataContext) -> DataContext:
    """`ctx` as the top 100 was read before `action_fixes` served it too (`wf reproduce` of older runs)."""
    return replace(ctx, actions=ctx.actions.base) if isinstance(ctx.actions, InheritedActionStore) else ctx


def _ever_members(ctx: DataContext, path: Path) -> set[str]:
    """Every symbol in the membership file, up to `ctx.members_to` if that is set."""
    table = pd.read_parquet(path, columns=["effective_date", "symbol"])
    if ctx.members_to is not None:
        table = table[table["effective_date"] <= ctx.members_to]
    return set(table["symbol"])


def _is_membership(spec: str) -> bool:
    """Does `spec` mean everybody who was ever a member?"""
    key = normal_symbols(spec)
    return BAND_SPEC.match(key) is not None or key in ("universe", "universe+core")


def joined_on(ctx: DataContext, spec: str) -> dict[str, date]:
    """The first month of each stock in the membership file if `spec` means everybody who was ever a member,
    else nothing. Before it nobody could know that the stock would be on the list. Core funds are left out."""
    if not _is_membership(spec):
        return {}
    table = pd.read_parquet(universe_path(ctx), columns=["effective_date", "symbol"])
    first = table.groupby("symbol")["effective_date"].min()
    return {str(s): d for s, d in first.items() if s not in ctx.config.universe.core}


def last_members(ctx: DataContext, spec: str) -> date | None:
    """The newest month in the membership file if `spec` means everybody who was ever a member, else None.
    That list grows each month: a run records it, so that its symbols can be found again."""
    if not _is_membership(spec):
        return None
    months = pd.read_parquet(universe_path(ctx), columns=["effective_date"])["effective_date"]
    return None if months.empty else months.max()


def resolve_symbols(ctx: DataContext, spec: str) -> list[str]:
    """`core`, `universe` (every symbol ever a member), `universe+core`, `members+core` (the latest
    month's members plus the core ETFs: for live sleeves only, it isn't point-in-time), a broad-universe
    band (`us_broad:mid`, `us_broad:mid+core`: needs `bind_universe`), or a list.

    `universe` and the bands also hold stocks that joined later: a run stops at an order in one of them
    before its first month (`joined_on`, `research.runner.WarmupGate`)."""
    key = normal_symbols(spec)
    band = BAND_SPEC.match(key)
    if (band["band"] if band else None) != _bound(ctx):
        raise ValueError(
            f"symbols {spec!r} need the data context bound to that universe (it uses "
            f"{_bound(ctx) or 'the top-100 universe'}): open it with service.bind_universe"
        )
    if band:
        path = universe_path(ctx)
        if not path.exists():
            raise FileNotFoundError(f"no {band['band']} universe: run `wf universe broad build`")
        return sorted(_ever_members(ctx, path) | set(ctx.config.universe.core if band["core"] else ()))
    if key == "core":
        return list(ctx.config.universe.core)
    if key == "members+core":
        path = universe_path(ctx)
        if not path.exists():
            raise FileNotFoundError("no universe built yet: run `wf universe build`")
        uni = pd.read_parquet(path)
        latest = uni[uni["effective_date"] == uni["effective_date"].max()]["symbol"]
        return sorted(set(latest) | set(ctx.config.universe.core))
    if key in ("universe", "universe+core"):
        path = universe_path(ctx)
        if not path.exists():
            raise FileNotFoundError("no universe built yet: run `wf universe build`")
        members = sorted(_ever_members(ctx, path))
        if key == "universe":
            return members
        return sorted(set(members) | set(ctx.config.universe.core))
    symbols = [s.strip().upper() for s in spec.split(",") if s.strip()]
    if not symbols:
        raise ValueError("no symbols given")
    return symbols


# ---------------------------------------------------------------- fetch
@dataclass
class FetchSummary:
    bars: FetchReport
    action_calls: int


def fetch(
    ctx: DataContext, symbols: Sequence[str], start: date, end: date, timeframe: Timeframe, feed: Feed
) -> FetchSummary:
    """Fetch missing bars and corporate actions into the cache."""
    report = ctx.cache.ensure(symbols, start, end, timeframe, feed)
    first = max(start, ctx.cache.history_start.get(feed, start))
    return FetchSummary(report, ctx.actions.ensure(symbols, first, end))


# ---------------------------------------------------------------- quality
def quality(
    ctx: DataContext, symbols: Sequence[str], start: date, end: date, timeframe: Timeframe, feed: Feed
) -> QualityReport:
    """Quality report over cached data only (never fetches).

    Checks one symbol at a time, so memory stays bounded for years of minute bars.
    """
    dataset = dataset_name(feed, timeframe)
    miss = ctx.cache.missing(symbols, start, end, timeframe, feed)
    if miss:
        raise CacheMissError(
            f"{dataset}: {len(miss)} symbol(s) not cached for {start}..{end} "
            f"(e.g. {sorted(miss)[:5]}); run `wf fetch` first"
        )
    acts = action_dates(ctx.actions.read(symbols))
    expected = ctx.cache.available_sessions(feed, start, end)
    allowlist = load_allowlist(ctx.config.data.quality.allowlist)
    report = QualityReport(dataset, start, end, list(symbols), 0)
    for symbol in symbols:
        bars = ctx.cache.read([symbol], start, end, timeframe, feed)
        part = check_bars(
            bars,
            dataset=dataset,
            calendar=ctx.calendar,
            timeframe=timeframe,
            start=start,
            end=end,
            expected_sessions=expected,
            symbols=[symbol],
            action_dates=acts,
            thresholds=ctx.config.data.quality,
            allowlist=allowlist,
        )
        report.bars += part.bars
        report.issues.extend(part.issues)
    return report


def write_quality_report(report: QualityReport, out_dir: Path) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"quality_{report.dataset.replace('/', '_')}_{report.start}_{report.end}"
    md, js = out_dir / f"{stem}.md", out_dir / f"{stem}.json"
    md.write_text(report.to_markdown(), encoding="utf-8")
    js.write_text(report.to_json(), encoding="utf-8")
    return md, js


# ---------------------------------------------------------------- reference data
def _reference_paths(ctx: DataContext, name: str) -> tuple[Path, Path]:
    d = ctx.root / "reference"
    return d / f"{name}.parquet", d / f"{name}.meta.json"


def load_reference(
    ctx: DataContext, name: str, fetcher: Callable[[], pd.DataFrame], *, refresh: bool, source: str
) -> pd.DataFrame:
    """Reference table from disk, re-fetched when missing, older than 30 days, or `refresh`."""
    data, meta = _reference_paths(ctx, name)
    if data.exists() and meta.exists() and not refresh:
        fetched = datetime.fromisoformat(json.loads(meta.read_text(encoding="utf-8"))["fetched_at"])
        if ctx.now() - fetched < REFERENCE_MAX_AGE:
            return pd.read_parquet(data)
    df = fetcher()
    data.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(data, index=False)
    meta.write_text(
        json.dumps({"fetched_at": ctx.now().isoformat(), "source": source, "rows": len(df)}, indent=2),
        encoding="utf-8",
    )
    return df


def candidate_symbols(ctx: DataContext, *, refresh: bool) -> tuple[list[str], dict[str, str]]:
    """Stock-universe candidates from Alpaca assets, NASDAQ Trader and S&P 500 removals."""
    http, web = ctx.alpaca_http, ctx.web
    if http is None or web is None:
        cached = all(
            _reference_paths(ctx, n)[0].exists()
            for n in ("alpaca_assets", "symbol_directory", "sp500_changes")
        )
        if not cached:
            raise ValueError(
                "candidate symbols need network access the first time (reference data not cached)"
            )

    def assets() -> pd.DataFrame:
        assert http is not None
        return pd.concat(
            [alpaca.fetch_assets(http, "active"), alpaca.fetch_assets(http, "inactive")], ignore_index=True
        )

    def directory() -> pd.DataFrame:
        assert web is not None
        return reference.fetch_symbol_directory(web)

    def changes() -> pd.DataFrame:
        assert web is not None
        return reference.fetch_sp500_changes(web)

    a = load_reference(ctx, "alpaca_assets", assets, refresh=refresh, source="alpaca /v2/assets")
    d = load_reference(ctx, "symbol_directory", directory, refresh=refresh, source="nasdaqtrader.com SymDir")
    c = load_reference(
        ctx, "sp500_changes", changes, refresh=refresh, source=f"wikipedia {reference.SP500_HISTORY_PAGE}"
    )
    first = ctx.cache.history_start.get(Feed.SIP, date(2016, 1, 1))
    removed = c.loc[(c["removed"] != "") & (pd.to_datetime(c["date"]).dt.date >= first), "removed"]
    return select_candidates(a, d, removed)


# ---------------------------------------------------------------- universe
@dataclass
class UniverseResult:
    universe: pd.DataFrame
    candidates: int
    fetch: FetchSummary | None
    path: Path


def build_universe_pipeline(
    ctx: DataContext, *, end: date, refresh_reference: bool = False, offline: bool = False
) -> UniverseResult:
    """Candidates → daily SIP bars and actions → monthly point-in-time universe, saved to disk."""
    candidates, _excluded = candidate_symbols(ctx, refresh=refresh_reference)
    history_start = ctx.cache.history_start.get(Feed.SIP, date(2016, 1, 1))
    summary = None if offline else fetch(ctx, candidates, history_start, end, Timeframe.DAY1, Feed.SIP)

    def per_symbol() -> Iterator[tuple[str, pd.DataFrame]]:
        for symbol in candidates:
            yield symbol, ctx.cache.read([symbol], history_start, end, Timeframe.DAY1, Feed.SIP)

    uni = build_universe(
        per_symbol(),
        calendar=ctx.calendar,
        history_start=history_start,
        start=history_start,
        end=end,
        config=ctx.config.universe,
    )
    path = universe_path(ctx)
    path.parent.mkdir(parents=True, exist_ok=True)
    uni.to_parquet(path, index=False)
    (path.parent / "universe.md").write_text(universe_summary(uni, len(candidates)), encoding="utf-8")
    return UniverseResult(uni, len(candidates), summary, path)


def universe_summary(uni: pd.DataFrame, candidates: int) -> str:
    if uni.empty:
        return "# Universe\n\nEmpty.\n"
    months = uni["effective_date"].nunique()
    sizes = uni.groupby("effective_date").size()
    turn = turnover(uni).dropna()
    ever = uni["symbol"].nunique()
    latest = uni[uni["effective_date"] == uni["effective_date"].max()].sort_values("rank")
    lines = [
        "# Point-in-time stock universe",
        "",
        f"{candidates:,} candidates; {months} monthly rebalances from {uni['effective_date'].min()} to "
        f"{uni['effective_date'].max()}; {ever} distinct symbols ever members.",
        f"Members per month: min {sizes.min()}, max {sizes.max()}. Mean monthly turnover {turn.mean():.1%}.",
        "",
        f"## Latest ({latest['effective_date'].iloc[0]})",
        "",
        ", ".join(latest["symbol"]),
    ]
    return "\n".join(lines) + "\n"
