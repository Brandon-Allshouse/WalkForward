"""`wf earnings broad map|fetch|status`: earnings filings for a wide listing, delisted companies included.

`map` turns a listing (ticker, first, last) into dated ticker -> CIK mappings, `fetch` downloads those
companies' Item 2.02 filings, `status` reports coverage, delisted against live. All three are resumable and
write only under `store_dir` of `configs/earnings_broad.yaml` (`walkforward.data.earnings_broad`).
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Annotated

import pandas as pd
import typer

from walkforward.data.cik_map import load_listing, load_renames
from walkforward.data.earnings import EarningsConfig, EarningsStore, load_earnings_config, open_sec_source
from walkforward.data.earnings_broad import (
    DECISIONS_FILE,
    DEFAULT_BROAD_CONFIG,
    MAPPING_FILE,
    BroadConfig,
    CachedSource,
    EvidenceCache,
    coverage_by_end,
    coverage_by_year,
    fetch_broad,
    load_broad_config,
    load_names,
    manual_overrides,
    map_listings,
    open_archive,
    to_overrides,
)
from walkforward.data.sources.base import SourceError
from walkforward.data.sources.sec import SecEdgarSource
from walkforward.data.sources.sec_archive import TickerArchive

broad_app = typer.Typer(
    help="Earnings filings for mid and small caps, delisted companies included (a separate store).",
    no_args_is_help=True,
)

_USER_ERRORS = (SourceError, FileNotFoundError, ValueError)

ConfigOpt = Annotated[Path, typer.Option("--config", help="Broad earnings config.")]


def _source(config: EarningsConfig) -> SecEdgarSource:
    """The EDGAR source (replaced in tests)."""
    return open_sec_source(config)


def _archive(config: BroadConfig, base: EarningsConfig) -> TickerArchive:
    """The web archive client (replaced in tests)."""
    return open_archive(config, base)


def _today() -> date:
    """Today, UTC (replaced in tests)."""
    return datetime.now(UTC).date()


def _load(path: Path) -> tuple[BroadConfig, EarningsConfig]:
    config = load_broad_config(path)
    base = load_earnings_config(config.earnings_config)
    if config.store_dir.resolve() == base.store_dir.resolve():
        raise ValueError(f"store_dir {config.store_dir} is the large-cap store: use a separate folder")
    return config, base


@broad_app.command("map")
def map_command(
    listing: Annotated[Path, typer.Option("--listing", help="CSV/parquet: ticker, first, last.")],
    names: Annotated[
        Path | None, typer.Option("--names", help="CSV/parquet of security names: ticker, date, name.")
    ] = None,
    renames: Annotated[
        Path | None,
        typer.Option(
            "--renames", help="CSV/parquet of earlier tickers in the bars: dropped, kept, start, end."
        ),
    ] = None,
    archive: Annotated[
        bool, typer.Option("--archive/--no-archive", help="First fetch new archived ticker files.")
    ] = True,
    offline: Annotated[bool, typer.Option("--offline", help="Decide from cached evidence only.")] = False,
    config: ConfigOpt = DEFAULT_BROAD_CONFIG,
) -> None:
    """Find the company behind each listing; every answer is cached, so a re-run resumes."""
    try:
        cfg, base = _load(config)
        listings = load_listing(listing)
        source = None if offline else _source(base)
        evidence = EvidenceCache(
            cfg.store_dir / "evidence",
            source,
            names=load_names(names) if names else None,
            bars_dir=cfg.bars_dir,
            max_age=timedelta(days=cfg.evidence_max_age_days),
            fulltext_forms=cfg.mapping.fulltext_forms,
        )
        if archive and not offline:
            client = _archive(cfg, base)
            evidence.update_snapshots(client, typer.echo)
            client.http.close()
        _, report = map_listings(
            cfg.store_dir,
            listings,
            evidence,
            cfg.mapping,
            today=_today(),
            renames=load_renames(renames) if renames else (),
            progress=typer.echo,
        )
        if source is not None:
            source.http.close()
    except _USER_ERRORS as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(1) from exc
    calls = f"; {source.calls:,} SEC requests" if source is not None else ""
    typer.echo(
        f"{report.listings:,} listings: {report.mapped:,} mapped, {report.partial:,} partly, "
        f"{report.unresolved:,} unresolved, {len(report.failed):,} failed (retried next run)"
        f"{calls}. See {cfg.store_dir / DECISIONS_FILE}"
    )


@broad_app.command("fetch")
def fetch_command(config: ConfigOpt = DEFAULT_BROAD_CONFIG) -> None:
    """Fetch Item 2.02 filings of the mapped companies (run `map` first)."""
    try:
        cfg, base = _load(config)
        root = cfg.store_dir
        mapping = pd.read_parquet(root / MAPPING_FILE)
        tickers = set(pd.read_parquet(root / DECISIONS_FILE)["ticker"])
        overrides = to_overrides(mapping, manual_overrides(cfg, base), tickers)
        source = _source(base)
        cache = EvidenceCache(root / "evidence", source, max_age=timedelta(days=cfg.evidence_max_age_days))
        report = fetch_broad(
            root,
            CachedSource(source, cache),
            overrides,
            shards=cfg.shards,
            refresh_after=timedelta(hours=base.refresh_after_hours),
            progress=typer.echo,
        )
        source.http.close()
    except _USER_ERRORS as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(1) from exc
    typer.echo(
        f"earnings: {report.tickers:,} tickers, {report.ciks:,} companies fetched "
        f"({report.skipped_ciks:,} fresh, skipped), {report.calls:,} requests, "
        f"{report.new_filings:,} new filings. Store: {root}"
    )
    if report.missing_ciks:
        typer.echo(f"  CIK not on EDGAR: {', '.join(sorted(set(report.missing_ciks)))}")


@broad_app.command("status")
def status_command(config: ConfigOpt = DEFAULT_BROAD_CONFIG) -> None:
    """Coverage, delisted tickers against live ones (offline)."""
    try:
        cfg, _ = _load(config)
        decisions = pd.read_parquet(cfg.store_dir / DECISIONS_FILE)
    except _USER_ERRORS as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(1) from exc
    store = EarningsStore(cfg.store_dir)
    rows = store.read(pd.Timestamp("2100-01-01", tz="UTC"))
    typer.echo(f"{cfg.store_dir}: {len(store.filings()):,} filings, {len(decisions):,} listings")
    typer.echo("Listings by the year their bars end:")
    typer.echo(coverage_by_end(decisions, set(rows["ticker"])).to_string(index=False))
    typer.echo("Listings trading the whole year, and how many have an Item 2.02 filing in it:")
    typer.echo(coverage_by_year(decisions, rows, _today()).to_string(index=False))
