"""`wf news fetch|status`: the point-in-time news cache (`walkforward.data.news`)."""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Annotated

import typer

from walkforward.config import load_system_config
from walkforward.data import service
from walkforward.data.news import (
    DEFAULT_NEWS_CONFIG,
    NewsConfig,
    NewsStore,
    fetch_news,
    load_news_config,
    monthly_coverage,
    open_news_source,
    symbol_coverage,
)
from walkforward.data.sources.base import SourceError
from walkforward.data.sources.news import AlpacaNewsSource
from walkforward.secrets import MissingSecretError, load_secrets

news_app = typer.Typer(
    help="Point-in-time news (Alpaca historical news): fetch and coverage.", no_args_is_help=True
)

_USER_ERRORS = (MissingSecretError, SourceError, FileNotFoundError, ValueError)

ConfigOpt = Annotated[Path, typer.Option("--config", help="News config (paths, page size, rate limit).")]


def _today() -> date:
    return datetime.now(UTC).date()


def _resolve_symbols(spec: str) -> list[str]:
    """Symbols like `wf fetch --universe`: core, universe, universe+core, members+core, or a list."""
    ctx = service.open_data(load_system_config(), None, offline=True, whatever_lost=True)
    try:
        return service.resolve_symbols(ctx, spec)
    finally:
        ctx.close()


def _source(config: NewsConfig) -> AlpacaNewsSource:
    """The Alpaca news source (replaced in tests)."""
    return open_news_source(config, load_secrets())


@news_app.command("fetch")
def fetch(
    symbols: Annotated[
        str, typer.Option("--symbols", help="core, universe, universe+core, or comma-separated symbols.")
    ] = "universe+core",
    start: Annotated[
        str | None, typer.Option("--start", help="First month (YYYY-MM-DD); default: history_start.")
    ] = None,
    end: Annotated[str | None, typer.Option("--end", help="Last day (YYYY-MM-DD); default: today.")] = None,
    refresh: Annotated[
        bool, typer.Option("--refresh", help="Re-fetch months already fetched (picks up late articles).")
    ] = False,
    config: ConfigOpt = DEFAULT_NEWS_CONFIG,
    quiet: Annotated[bool, typer.Option("--quiet")] = False,
) -> None:
    """Fetch news into the cache month by month; resumable (re-runs fetch only what's missing)."""
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    try:
        cfg = load_news_config(config)
        syms = _resolve_symbols(symbols)
        first = date.fromisoformat(start) if start else cfg.history_start
        last = date.fromisoformat(end) if end else _today()
        source = _source(cfg)
        try:
            report = fetch_news(
                NewsStore(cfg.store_dir),
                source,
                syms,
                first,
                last,
                symbols_per_request=cfg.symbols_per_request,
                refresh=refresh,
                progress=(lambda _: None) if quiet else typer.echo,
            )
        finally:
            source.http.close()
    except _USER_ERRORS as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(1) from exc
    typer.echo(
        f"news: {len(syms)} symbols, {first}..{last}: {report.months} months fetched "
        f"({report.skipped_months} already complete), {report.requests} requests, {report.calls} API calls, "
        f"{report.articles:,} articles returned, {report.new_articles:,} new. Store: {cfg.store_dir}"
    )


@news_app.command("status")
def status(
    by_symbol: Annotated[
        int, typer.Option("--symbols", help="Show the N most and least covered symbols.")
    ] = 10,
    config: ConfigOpt = DEFAULT_NEWS_CONFIG,
) -> None:
    """Coverage of the news cache: articles per month, and per symbol (offline)."""
    try:
        cfg = load_news_config(config)
    except _USER_ERRORS as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(1) from exc
    store = NewsStore(cfg.store_dir)
    months = monthly_coverage(store)
    if months.empty:
        typer.echo(f"news cache {cfg.store_dir} is empty: run `wf news fetch`")
        return
    with_news = months[months["articles"] > 0]
    typer.echo(
        f"news cache {cfg.store_dir}: {int(months['articles'].sum()):,} articles in {len(with_news)} of "
        f"{len(months)} fetched months"
    )
    for r in months.to_dict("records"):
        if r["articles"]:
            typer.echo(
                f"  {r['month']!s}  {int(r['articles']):>9,} articles  {int(r['symbols_fetched']):>4} "
                f"symbols fetched  through {r['fetched_through']!s}  sources: {r['sources']!s}"
            )
    empty = months[months["articles"] == 0]["month"].tolist()
    if empty:
        typer.echo(f"  no articles in {len(empty)} fetched months ({empty[0]}..{empty[-1]})")
    per = symbol_coverage(store)
    if per.empty:
        return
    zero = per[per["articles"] == 0]["symbol"].tolist()
    typer.echo(
        f"symbols: {len(per)} fetched, {len(per) - len(zero)} with news, "
        f"median {per['articles'].median():,.0f} articles"
    )
    for label, part in (
        ("most", per.head(by_symbol)),
        ("least (with news)", per[per["articles"] > 0].tail(by_symbol)),
    ):
        typer.echo(f"  {label}: " + ", ".join(f"{r.symbol} {r.articles:,}" for r in part.itertuples()))
    if zero:
        typer.echo(f"  no news: {', '.join(zero)}")
