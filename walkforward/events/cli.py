"""`wf events scan|show`: the opening scan for event-driven intraday research (offline, research period)."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Annotated

import typer

from walkforward.config import SystemConfig, load_system_config
from walkforward.data import service
from walkforward.data.corporate_actions import CacheMissError
from walkforward.events.relative import DEFAULT_RELATIVE_CONFIG, GAP_COLUMN, load_relative_config
from walkforward.events.scan import OpeningScan
from walkforward.events.store import load_events, load_manifest
from walkforward.research.splits import research_cutoff

events_app = typer.Typer(help="Event-driven intraday research: the opening scan.", no_args_is_help=True)

_USER_ERRORS = (CacheMissError, FileNotFoundError, KeyError, ValueError)
MinutesOpt = Annotated[
    int | None, typer.Option("--minutes", help="Opening window (default: events.minutes).")
]
RelativeOpt = Annotated[
    Path, typer.Option("--relative", help="Reference ETFs for the relative gaps (sector map, beta window).")
]


def _today() -> date:
    return datetime.now(UTC).date()


def _system() -> SystemConfig:
    return load_system_config()


def _context(system: SystemConfig) -> service.DataContext:
    return service.open_data(system, None, offline=True)


@contextmanager
def _session() -> Iterator[tuple[SystemConfig, service.DataContext]]:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    system = _system()
    ctx = _context(system)
    try:
        yield system, ctx
    except _USER_ERRORS as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(1) from exc
    finally:
        ctx.close()


@events_app.command("scan")
def scan(
    minutes: MinutesOpt = None,
    relative: RelativeOpt = DEFAULT_RELATIVE_CONFIG,
    quiet: Annotated[bool, typer.Option("--quiet")] = False,
) -> None:
    """Scan every universe symbol's opening window up to the research cutoff (never the holdout), with the
    gaps relative to the market and the sector ETF."""
    with _session() as (system, ctx):
        end = research_cutoff(_today(), system.evaluator.research_cutoff_months)
        log = (lambda _: None) if quiet else typer.echo
        rel = load_relative_config(relative)
        report = OpeningScan(ctx, system, end=end, minutes=minutes, relative=rel, log=log).run()
        typer.echo(report.line())


@events_app.command("show")
def show(minutes: MinutesOpt = None) -> None:
    """The scan's manifest and how often opening gaps happen (members, unflagged rows)."""
    system = _system()
    m = minutes or system.events.minutes
    try:
        table = load_events(system.events.store_dir, m)
    except FileNotFoundError as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(1) from exc
    manifest = load_manifest(system.events.store_dir, m)
    typer.echo(
        f"opening_{m}m: {manifest.get('rows', len(table)):,} rows, {manifest.get('symbols', '?')} symbols, "
        f"{manifest.get('start', '?')} to {manifest.get('end', '?')} ({manifest.get('feed', '?')})"
    )
    ok = table[table["member"] & ~table["flagged"]]
    for basis, column in GAP_COLUMN.items():
        if column not in ok.columns:
            continue
        for low in (0.02, 0.04, 0.08):
            up, down = int((ok[column] >= low).sum()), int((ok[column] <= -low).sum())
            typer.echo(f"  {basis} gap >= {low:.0%}: {up:,} up, {down:,} down")
