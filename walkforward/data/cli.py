"""Data commands: `wf fetch`, `wf data status|quality|bills|forget-lost`, `wf universe build|show`."""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Annotated

import pandas as pd
import typer

from walkforward.config import load_system_config
from walkforward.data import lost_files, service
from walkforward.data.adjustments import action_dates
from walkforward.data.bars import Feed, Timeframe
from walkforward.data.broad_cli import broad_app
from walkforward.data.cache import BudgetExceededError
from walkforward.data.container import in_container, refuse_shared_folder
from walkforward.data.corporate_actions import CacheMissError
from walkforward.data.manifest import Manifest
from walkforward.data.ratelimit import RetryableError
from walkforward.data.sources import treasury
from walkforward.data.sources.base import SourceError
from walkforward.data.universe import members_on, tradable_on
from walkforward.research.splits import research_cutoff
from walkforward.secrets import MissingSecretError, load_secrets

data_app = typer.Typer(help="Cached market data: status and quality.", no_args_is_help=True)
universe_app = typer.Typer(help="Point-in-time stock universe.", no_args_is_help=True)
universe_app.add_typer(broad_app, name="broad")

# Expected failures: print the message (never a traceback with secrets in scope) and exit 1.
_USER_ERRORS = (
    MissingSecretError,
    CacheMissError,
    BudgetExceededError,
    SourceError,
    FileNotFoundError,
    ValueError,
)


def _today() -> date:
    return datetime.now(UTC).date()


def _context(offline: bool, whatever_lost: bool = False) -> service.DataContext:
    """Build the data context from configs/system.yaml and .env (replaced in tests)."""
    config = load_system_config()
    return service.open_data(
        config, None if offline else load_secrets(), offline=offline, whatever_lost=whatever_lost
    )


@contextmanager
def _session(offline: bool, whatever_lost: bool = False) -> Iterator[service.DataContext]:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    try:
        ctx = _context(offline, whatever_lost)
    except _USER_ERRORS as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(1) from exc
    try:
        yield ctx
    except _USER_ERRORS as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(1) from exc
    finally:
        ctx.close()


def _parse_date(value: str | None, default: Callable[[], date]) -> date:
    return default() if value is None else date.fromisoformat(value)


UniverseOpt = Annotated[
    str, typer.Option("--universe", help="core, universe, us_broad:<band>, or comma-separated symbols.")
]
TimeframeOpt = Annotated[Timeframe, typer.Option("--timeframe", help="Bar size.")]
FeedOpt = Annotated[Feed, typer.Option("--feed", help="sip (full market), iex (live feed).")]
StartOpt = Annotated[
    str | None, typer.Option("--start", help="First session (YYYY-MM-DD); default: feed's first date.")
]
EndOpt = Annotated[str | None, typer.Option("--end", help="Last session (YYYY-MM-DD); default: today.")]


def fetch(
    universe: UniverseOpt = "core",
    timeframe: TimeframeOpt = Timeframe.DAY1,
    feed: FeedOpt = Feed.SIP,
    start: StartOpt = None,
    end: EndOpt = None,
) -> None:
    """Fetch historical bars (and corporate actions) into the local cache; re-runs fetch only gaps,
    and the newest corporate actions again."""
    with _session(offline=False) as ctx:
        symbols = service.resolve_symbols(service.bind_universe(ctx, universe), universe)
        first = _parse_date(start, lambda: ctx.cache.history_start.get(feed, date(2016, 1, 1)))
        last = _parse_date(end, _today)
        summary = service.fetch(ctx, symbols, first, last, timeframe, feed)
        r = summary.bars
        used = ctx.manifest.dataset_bytes(r.dataset) / 1024**2
        typer.echo(
            f"{r.dataset}: {len(symbols)} symbols, {first}..{last}: {r.requests} requests, "
            f"{r.calls} API calls, {r.rows:,} bars written; "
            f"corporate actions: {summary.action_calls} API calls; "
            f"dataset size {used:,.1f} MB"
        )


@data_app.command("status")
def status() -> None:
    """Datasets in the cache: symbols, covered range, files, rows and size."""
    with _session(offline=True, whatever_lost=True) as ctx:
        if ctx.lost_problem:
            typer.echo(f"WARNING: {ctx.lost_problem}", err=True)
        rows = ctx.manifest.summary()
        if not rows:
            typer.echo("cache is empty: run `wf fetch`")
            return
        for r in rows:
            typer.echo(
                f"{r['dataset']:<14} {r['symbols']:>6} symbols  {r['first']}..{r['last']}  "
                f"{r['partitions']:>6} files  {r['rows']:>12,} rows  {int(r['bytes']) / 1024**2:>9,.1f} MB"  # type: ignore[call-overload]
            )


@data_app.command("forget-lost")
def forget_lost(
    write: Annotated[bool, typer.Option("--write", help="Do it; without this it is only shown.")] = False,
) -> None:
    """After files of the cache are lost for good: forget that they were fetched, so that they are again.

    Only datasets without a single file. A copy of the manifest is saved first (docs/runbook.md)."""
    dc = load_system_config().data
    path = dc.root / "manifest.sqlite"
    try:
        if not in_container():
            refuse_shared_folder(dc.root)
        if not path.exists():
            raise FileNotFoundError(f"no {path}")
        manifest = Manifest(path)
        lost = lost_files.lost_for_good(dc.root, manifest, dc.lost_files_looks, dc.lost_files_look_seconds)
        if not lost:
            typer.echo("nothing to forget: every dataset in the manifest has files")
            return
        typer.echo(f"listed in the manifest, but no file is there: {', '.join(lost)}")
        if not write:
            typer.echo(
                "Nothing changed. Was a folder only moved? Then put it back. If the files are really gone, "
                "repeat the command with --write"
            )
            return
        gone, copy = lost_files.forget_lost(dc.root, manifest, datetime.now(UTC))
    except (OSError, sqlite3.Error, ValueError) as exc:
        typer.echo(f"error: {exc}. Nothing was forgotten", err=True)
        raise typer.Exit(1) from exc
    typer.echo(f"forgotten: {', '.join(gone) or 'nothing, the files are back'}. The old manifest: {copy}")
    typer.echo("Now fetch them again (docs/runbook.md)")


@data_app.command("recheck-actions")
def recheck_actions(
    start: Annotated[str, typer.Option("--start", help="First ex-date to ask for again (YYYY-MM-DD).")],
    write: Annotated[
        bool, typer.Option("--write", help="Add the missing rows (default: count only).")
    ] = False,
) -> None:
    """Ask Alpaca again for the corporate actions of every stored symbol; missing rows are added, never
    changed or removed. For days that `wf fetch` counts as fetched (docs/runbook.md)."""
    with _session(offline=False) as ctx:
        first = date.fromisoformat(start)
        cutoff = research_cutoff(_today(), ctx.config.evaluator.research_cutoff_months)
        if write and first <= cutoff:
            raise ValueError(
                f"--write needs a --start after the research cutoff {cutoff}: backtests would change"
            )
        found = ctx.actions.recheck(first, write=write)
        for what, rows in (("missing", found.added), ("changed", found.changed), ("gone", found.gone)):
            days = f", ex-dates {rows['ex_date'].min()}..{rows['ex_date'].max()}" if len(rows) else ""
            kinds = "".join(f", {n} {kind}" for kind, n in rows["kind"].value_counts().items())
            typer.echo(f"{what}: {len(rows)}{kinds}{days}")
        typer.echo("missing rows added" if write else "nothing written (--write adds the missing rows)")


@data_app.command("quality")
def quality(
    universe: UniverseOpt = "core",
    timeframe: TimeframeOpt = Timeframe.DAY1,
    feed: FeedOpt = Feed.SIP,
    start: StartOpt = None,
    end: EndOpt = None,
    out: Annotated[Path, typer.Option(help="Report directory.")] = Path("reports/quality"),
) -> None:
    """Data-quality report over cached data (no network). Exits 1 if there are errors."""
    with _session(offline=True) as ctx:
        symbols = service.resolve_symbols(service.bind_universe(ctx, universe), universe)
        first = _parse_date(start, lambda: ctx.cache.history_start.get(feed, date(2016, 1, 1)))
        last = _parse_date(end, _today)
        report = service.quality(ctx, symbols, first, last, timeframe, feed)
        md, _ = service.write_quality_report(report, out)
        typer.echo(
            f"{report.dataset} {first}..{last}: {'CLEAN' if report.clean else 'NOT CLEAN'} - "
            f"{len(report.errors)} errors, {len(report.warnings)} warnings, {len(report.allowed)} allowed "
            f"({report.bars:,} bars). Report: {md}"
        )
        for issue in report.errors[:10]:
            typer.echo(f"  {issue.symbol} {issue.check} {issue.session or ''}: {issue.detail}")
        if not report.clean:
            raise typer.Exit(1)


@data_app.command("bills")
def bills(
    full: Annotated[bool, typer.Option("--full", help="Fetch every year since 2002 again.")] = False,
    out: Annotated[
        Path | None, typer.Option(help="File to write; default: study_budget.bill_yields.")
    ] = None,
) -> None:
    """Update the US Treasury's 3-month bill rates (the nightly refresh does it too)."""
    rules = load_system_config().study_budget
    path = out or Path(rules.bill_yields)
    try:
        with treasury.open_client() as client:
            line = treasury.update_bill_rates(path, client, _today(), rules.bill_max_age_days, full=full)
    except (SourceError, RetryableError) as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(1) from exc
    typer.echo(f"{line} -> {path}")


@universe_app.command("build")
def universe_build(
    end: EndOpt = None,
    refresh_reference: Annotated[
        bool, typer.Option("--refresh-reference", help="Re-download asset lists and S&P 500 changes.")
    ] = False,
    offline: Annotated[bool, typer.Option("--offline", help="Use only cached data.")] = False,
) -> None:
    """Build the monthly point-in-time stock universe (fetches daily bars for all candidates)."""
    with _session(offline=offline) as ctx:
        result = service.build_universe_pipeline(
            ctx, end=_parse_date(end, _today), refresh_reference=refresh_reference, offline=offline
        )
        uni = result.universe
        fetched = (
            f"; fetched with {result.fetch.bars.calls + result.fetch.action_calls} API calls"
            if result.fetch
            else ""
        )
        months = uni["effective_date"].nunique() if not uni.empty else 0
        typer.echo(
            f"universe: {result.candidates:,} candidates, {months} months, "
            f"{uni['symbol'].nunique() if not uni.empty else 0} distinct members{fetched}. "
            f"Saved {result.path}"
        )


@universe_app.command("show")
def universe_show(
    on: Annotated[str | None, typer.Option("--date", help="Date (YYYY-MM-DD); default today.")] = None,
) -> None:
    """Members in force on a date, and which are tradable (no recent corporate action)."""
    with _session(offline=True) as ctx:
        path = service.universe_path(ctx)
        if not path.exists():
            raise FileNotFoundError("no universe built yet: run `wf universe build`")
        uni = pd.read_parquet(path)
        day = _parse_date(on, _today)
        members = members_on(uni, day)
        acts = action_dates(ctx.actions.read(members))
        tradable = (
            set(
                tradable_on(uni, day, ctx.calendar, acts, ctx.config.universe.corporate_action_exclusion_days)
            )
            if ctx.calendar.is_session(day)
            else set(members)
        )
        blocked = [s for s in members if s not in tradable]
        typer.echo(f"{len(members)} members on {day}: {', '.join(members)}")
        if blocked:
            typer.echo(f"not tradable (recent corporate action): {', '.join(blocked)}")
