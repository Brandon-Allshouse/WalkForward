"""`wf earnings fetch|status`: point-in-time earnings filings from SEC EDGAR (`walkforward.data.earnings`)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Annotated

import typer

from walkforward.config import load_system_config
from walkforward.data import service
from walkforward.data.earnings import (
    DEFAULT_EARNINGS_CONFIG,
    EarningsConfig,
    EarningsStore,
    fetch_earnings,
    load_earnings_config,
    open_sec_source,
    ticker_coverage,
    yearly_coverage,
)
from walkforward.data.earnings_broad_cli import broad_app
from walkforward.data.sources.base import SourceError
from walkforward.data.sources.sec import SecEdgarSource

earnings_app = typer.Typer(
    help="Point-in-time earnings dates (SEC 8-K Item 2.02 acceptance times): fetch and coverage.",
    no_args_is_help=True,
)
earnings_app.add_typer(broad_app, name="broad")

_USER_ERRORS = (SourceError, FileNotFoundError, ValueError)

ConfigOpt = Annotated[Path, typer.Option("--config", help="Earnings config (paths, User-Agent, rate).")]


def _resolve_symbols(spec: str) -> list[str]:
    """Symbols like `wf fetch --universe`: core, universe, universe+core, members+core, or a list."""
    ctx = service.open_data(load_system_config(), None, offline=True, whatever_lost=True)
    try:
        return service.resolve_symbols(ctx, spec)
    finally:
        ctx.close()


def _source(config: EarningsConfig) -> SecEdgarSource:
    """The EDGAR source (replaced in tests)."""
    return open_sec_source(config)


def run_fetch(
    config: EarningsConfig,
    symbols: list[str],
    *,
    refresh: bool = False,
    progress: Callable[[str], None] = lambda _: None,
) -> str:
    """Fetch (or incrementally update) the cache for `symbols`; returns the summary line. `progress` gets a
    line per company."""
    source = _source(config)
    try:
        report = fetch_earnings(
            EarningsStore(config.store_dir),
            source,
            symbols,
            overrides=config.cik_overrides,
            refresh_after=timedelta(hours=config.refresh_after_hours),
            refresh=refresh,
            progress=progress,
        )
    finally:
        source.http.close()
    line = (
        f"earnings: {report.tickers} tickers ({report.resolved} mapped to a CIK), {report.ciks} companies "
        f"fetched ({report.skipped_ciks} fresh, skipped), {report.pages} older pages, {report.calls} "
        f"requests, {report.filings:,} Item 2.02 filings seen, {report.new_filings:,} new. "
        f"Store: {config.store_dir}"
    )
    if report.unresolved:
        line += f"\n  no CIK for {len(report.unresolved)}: {', '.join(report.unresolved)}"
    if report.missing_ciks:
        line += f"\n  CIK not on EDGAR: {', '.join(report.missing_ciks)}"
    return line


@earnings_app.command("fetch")
def fetch(
    symbols: Annotated[
        str, typer.Option("--symbols", help="core, universe, universe+core, or comma-separated tickers.")
    ] = "universe",
    refresh: Annotated[
        bool, typer.Option("--refresh", help="Re-resolve tickers and re-read every page, however recent.")
    ] = False,
    config: ConfigOpt = DEFAULT_EARNINGS_CONFIG,
    quiet: Annotated[bool, typer.Option("--quiet")] = False,
) -> None:
    """Fetch 8-K Item 2.02 filings for the tickers' companies; resumable and incremental."""
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    try:
        cfg = load_earnings_config(config)
        line = run_fetch(
            cfg,
            _resolve_symbols(symbols),
            refresh=refresh,
            progress=(lambda _: None) if quiet else typer.echo,
        )
    except _USER_ERRORS as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(1) from exc
    typer.echo(line)


@earnings_app.command("status")
def status(
    by_ticker: Annotated[
        int, typer.Option("--tickers", help="Show the N most and least covered tickers.")
    ] = 10,
    config: ConfigOpt = DEFAULT_EARNINGS_CONFIG,
) -> None:
    """Coverage of the earnings cache: filings per year, per ticker, tickers with none (offline)."""
    try:
        cfg = load_earnings_config(config)
    except _USER_ERRORS as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(1) from exc
    store = EarningsStore(cfg.store_dir)
    years = yearly_coverage(store)
    if years.empty:
        typer.echo(f"earnings cache {cfg.store_dir} is empty: run `wf earnings fetch`")
        return
    filings = store.filings()
    typer.echo(
        f"earnings cache {cfg.store_dir}: {len(filings):,} Item 2.02 filings from {filings['cik'].nunique()} "
        f"companies; timing: "
        + ", ".join(f"{k} {v:,}" for k, v in filings["timing"].value_counts().sort_index().items())
    )
    for r in years.itertuples():
        typer.echo(
            f"  {r.year}  {r.filings:>6,} filings  {r.companies:>4} companies  {r.amendments:>4} 8-K/A  "
            f"{r.time_known:>6,} with acceptance time"
        )
    per = ticker_coverage(store)
    zero = per[per["filings"] == 0]
    typer.echo(
        f"tickers: {len(per)} known, {len(per) - len(zero)} with filings, "
        f"median {per['filings'].median():,.0f} filings"
    )
    with_filings = per[per["filings"] > 0]
    for label, part in (("most", with_filings.head(by_ticker)), ("least", with_filings.tail(by_ticker))):
        typer.echo(f"  {label}: " + ", ".join(f"{r.ticker} {r.filings}" for r in part.itertuples()))
    if not zero.empty:
        unresolved = zero[zero["cik"] == ""]["ticker"].tolist()
        silent = zero[zero["cik"] != ""]["ticker"].tolist()
        if silent:
            typer.echo(f"  CIK but no Item 2.02 filings (e.g. foreign filers, ETFs): {', '.join(silent)}")
        if unresolved:
            typer.echo(f"  no CIK (add to cik_overrides): {', '.join(unresolved)}")
