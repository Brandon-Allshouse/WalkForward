"""`wf universe broad ...`: build the broad (mid and small-cap) universe step by step (SPEC §3.6)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

import httpx
import pandas as pd
import typer

from walkforward.config import load_system_config
from walkforward.data import broad, service
from walkforward.data.added_actions import ADDED_ACTIONS
from walkforward.data.broad_universe import DEFAULT_BROAD_CONFIG, BroadConfig, load_broad_config
from walkforward.data.endings import load_known_losses
from walkforward.data.sources.base import SourceError
from walkforward.data.sources.listings import PoliteWeb, download_directories
from walkforward.secrets import MissingSecretError, load_secrets

broad_app = typer.Typer(help="Mid and small-cap universe, delisted names included.", no_args_is_help=True)
_USER_ERRORS = (MissingSecretError, LookupError, SourceError, FileNotFoundError, ValueError, RuntimeError)

ConfigOpt = Annotated[Path, typer.Option("--config", "-c", help="configs/universe/*.yaml")]


def _web() -> httpx.Client:
    """Client for the public listing archives (replaced in tests)."""
    return httpx.Client(timeout=90, follow_redirects=True)


def _context(config: BroadConfig, offline: bool) -> service.DataContext:
    """The shared cache, with this job's own lower rate limit (replaced in tests)."""
    system = load_system_config()
    data = system.data.model_copy(update={"rate_limit_per_minute": config.rate_limit_per_minute})
    system = system.model_copy(update={"data": data})
    return service.open_data(system, None if offline else load_secrets(), offline=offline)


@contextmanager
def _session(
    path: Path, offline: bool
) -> Iterator[tuple[service.DataContext, BroadConfig, broad.BroadPaths]]:
    ctx = None
    try:
        config = load_broad_config(path)
        ctx = _context(config, offline)
        yield ctx, config, broad.paths(ctx, config)
    except _USER_ERRORS as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(1) from exc
    finally:
        if ctx is not None:
            ctx.close()


@broad_app.command("sweep")
def sweep(config: ConfigOpt = DEFAULT_BROAD_CONFIG) -> None:
    """Ask for yearly bars of every 1-4 letter ticker (about 400 slow calls; resumes)."""
    with _session(config, offline=False) as (ctx, cfg, where):
        assert ctx.alpaca_http is not None
        done = broad.sweep(ctx.alpaca_http, where, cfg, typer.echo)
        found = len(broad.complete_sweep(where, cfg))
        typer.echo(f"sweep complete: {done} chunks fetched, {found:,} tickers with bars")


@broad_app.command("listings")
def listings(config: ConfigOpt = DEFAULT_BROAD_CONFIG) -> None:
    """Download archived symbol directories: dated names and ETF flags of dead tickers (resumes)."""
    with _session(config, offline=True) as (_, cfg, where), _web() as client:
        web = PoliteWeb(client, cfg.directory_requests_per_second)
        until = datetime.now(UTC).date()
        new = download_directories(web, where.directories, cfg.directory_start, until, progress=typer.echo)
        typer.echo(f"{new} directory copies saved ({web.calls} requests)")


@broad_app.command("fetch")
def fetch(
    config: ConfigOpt = DEFAULT_BROAD_CONFIG,
    plan_only: Annotated[bool, typer.Option("--plan", help="Print the estimate; fetch nothing.")] = False,
) -> None:
    """Fetch daily bars and corporate actions of the screened tickers into the shared cache (resumes)."""
    with _session(config, offline=plan_only) as (ctx, cfg, where):
        plan = broad.fetch_plan(ctx, where, cfg)
        typer.echo(plan.line())
        if not plan_only:
            typer.echo(f"done: {broad.fetch(ctx, plan, cfg, typer.echo):,} API calls")


@broad_app.command("build")
def build(config: ConfigOpt = DEFAULT_BROAD_CONFIG) -> None:
    """Monthly point-in-time membership per band, from cached data only."""
    with _session(config, offline=True) as (ctx, cfg, where):
        members = broad.build(ctx, where, cfg, broad.fetch_plan(ctx, where, cfg)).members
        typer.echo(
            f"{cfg.name}: {members['effective_date'].nunique()} months, {members['symbol'].nunique():,} "
            f"distinct members, bands {', '.join(cfg.bands)}. Saved {where.folder}"
        )


@broad_app.command("endings")
def endings(config: ConfigOpt = DEFAULT_BROAD_CONFIG) -> None:
    """What holders got when each member stopped trading (band runs need it), from cached data only."""
    with _session(config, offline=True) as (ctx, cfg, where):
        table = broad.endings(ctx, where, cfg)
        counts = table.groupby("cause").size().to_dict()
        typer.echo(f"{len(table):,} finished lives: {counts}. Saved {where.table('endings')}")
        ended = set(zip(table["symbol"], table["last_session"], strict=True))
        known = load_known_losses(cfg.endings, ctx.root / ctx.config.reserve.table)
        lost = {s: k.last_session for s, k in known.items() if (s, k.last_session) not in ended}
        public = [f"{s} {day}" for s, day in lost.items() if s in cfg.endings.known_losses]
        what = "match no finished life, so they have no effect"
        if public:
            text = f"WARNING: {len(public)} known_losses entries {what}: {', '.join(public)}"
            typer.secho(text, fg="red", bold=True)
        if hidden := len(lost) - len(public):  # a number, never a name
            typer.secho(f"WARNING: {hidden} known_losses entries of the reserve {what}", fg="red", bold=True)


@broad_app.command("missing")
def missing(config: ConfigOpt = DEFAULT_BROAD_CONFIG) -> None:
    """Members' price breaks that look like a split, merger or spin-off nobody lists. Run after each build."""
    with _session(config, offline=True) as (ctx, cfg, where):
        members, inherited = (pd.read_parquet(where.table(n)) for n in ("members", "inherited_actions"))
        found = broad.missing_actions(ctx, members, cfg, inherited)
        if len(found):
            typer.echo(found.round(3).to_string(index=False))
        typer.echo(f"{len(found)} breaks without an action; real events belong in {ADDED_ACTIONS.as_posix()}")


@broad_app.command("report")
def report(config: ConfigOpt = DEFAULT_BROAD_CONFIG) -> None:
    """Data-quality report from cached data: members, endings, types, unexplained jumps."""
    with _session(config, offline=True) as (ctx, cfg, where):
        t = {n: pd.read_parquet(where.table(n)) for n in ("members", "lives", "renames", "classes")}
        excluded = json.loads((where.folder / "excluded.json").read_text(encoding="utf-8"))
        inherited = pd.read_parquet(where.table("inherited_actions"))
        jumps = broad.jumps_table(ctx, sorted(t["members"]["symbol"].unique()), cfg, inherited)
        jumps.to_parquet(where.table("jumps"), index=False)
        text = broad.quality_text(cfg, t["members"], t["lives"], t["renames"], t["classes"], excluded, jumps)
        out = where.folder / "quality.md"
        out.write_text(text, encoding="utf-8")
        typer.echo(f"{text}\nSaved {out}")
