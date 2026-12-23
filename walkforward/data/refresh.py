"""Nightly refresh of the datasets that must be fetched every day: news, earnings filings, asset flags,
Treasury bill rates and sampled spreads.

News and earnings only record true availability going forward if they are fetched regularly: a news
article's `first_seen_at` and an earnings filing's `first_seen_at` bound ingestion delay only when the
fetch runs soon after publication. The retrainer service (`wf retrain --scheduled`) runs `refresh_data`
on the schedule in `configs/data_refresh.yaml` (default 21:30 ET on weekdays: after the 17:30 review and
the research agent's 20:00 runs, well before the 02:00 research snapshot, outside market hours).

- news: the current month only (`fetch_news` resumes month by month; the current month is re-read up
  to "now", so articles published since the last run land with a fresh `first_seen_at`);
- earnings: every company whose index is older than `refresh_after_hours` (`fetch_earnings`);
- assets: the day's copy of Alpaca's asset flags (`asset_flags`);
- bills: the US Treasury's 3-month bill rates, this year's and last year's (`sources/treasury`);
- spreads: the day's spreads from full-market quotes (`costs/nbbo.py`), last: it takes about five
  minutes.

`progress` is called after each answer and company, so the retrainer's heartbeat shows that it works.

A failure in one dataset is reported (the retrainer alerts the line) and doesn't stop the others; nothing
here raises.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from functools import partial
from pathlib import Path

from pydantic import Field, field_validator

from walkforward.config import StrictModel, SystemConfig, load_config, load_system_config
from walkforward.costs import nbbo
from walkforward.data import asset_flags, earnings_cli
from walkforward.data.calendar import MarketCalendar
from walkforward.data.earnings import load_earnings_config
from walkforward.data.news import NewsConfig, NewsStore, fetch_news, load_news_config, open_news_source
from walkforward.data.sources import treasury
from walkforward.data.sources.alpaca import AlpacaHttp
from walkforward.data.sources.news import AlpacaNewsSource
from walkforward.secrets import load_secrets

Progress = Callable[[], object]

DEFAULT_REFRESH_CONFIG = Path("configs/data_refresh.yaml")


class DataRefreshConfig(StrictModel):
    """`configs/data_refresh.yaml`: when the nightly refresh runs and what it fetches."""

    enabled: bool = True
    day_of_week: str = "mon-fri"  # cron day-of-week field (paper.timezone)
    time: str = "21:30"  # HH:MM local (paper.timezone)
    news: bool = True
    news_symbols: str = "universe+core"
    news_config: Path = Path("configs/news.yaml")
    earnings: bool = True
    earnings_symbols: str = "universe"
    earnings_config: Path = Path("configs/earnings.yaml")
    assets: bool = True
    bills: bool = True
    spreads: bool = True
    misfire_grace_minutes: int = Field(default=60, ge=1)

    @field_validator("time")
    @classmethod
    def _hhmm(cls, v: str) -> str:
        m = re.fullmatch(r"(\d{1,2}):(\d{2})", v.strip())
        if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
            raise ValueError(f"time must be HH:MM, not {v!r}")
        return f"{int(m.group(1)):02d}:{m.group(2)}"

    @property
    def hour(self) -> int:
        return int(self.time[:2])

    @property
    def minute(self) -> int:
        return int(self.time[3:])


def load_refresh_config(path: Path = DEFAULT_REFRESH_CONFIG) -> DataRefreshConfig:
    """The refresh config; the defaults if the file doesn't exist."""
    return load_config(path, DataRefreshConfig) if path.exists() else DataRefreshConfig()


def _news_source(cfg: NewsConfig) -> AlpacaNewsSource:
    """The Alpaca news source (replaced in tests)."""
    return open_news_source(cfg, load_secrets())


def _news(config: DataRefreshConfig, symbols: list[str], today: date, progress: Progress) -> str:
    cfg = load_news_config(config.news_config)
    source = _news_source(cfg)
    source.http.progress = progress
    try:
        r = fetch_news(
            NewsStore(cfg.store_dir),
            source,
            symbols,
            today.replace(day=1),
            # Through tomorrow: fetch_news stops at "now", and 21:30 ET is already tomorrow in UTC, the
            # news months' time zone (on the last of a month that is next month's first hours).
            today + timedelta(days=1),
            symbols_per_request=cfg.symbols_per_request,
        )
    finally:
        source.http.close()
    return f"news: {len(symbols)} symbols, {r.calls} API calls, {r.new_articles:,} new articles"


def _earnings(config: DataRefreshConfig, symbols: list[str], progress: Progress) -> str:
    cfg = load_earnings_config(config.earnings_config)

    def company(_line: str) -> None:
        progress()

    return earnings_cli.run_fetch(cfg, symbols, progress=company)


def _alpaca(system: SystemConfig) -> AlpacaHttp:
    """The Alpaca client of the asset and spread steps (replaced in tests)."""
    return nbbo.open_http(system, load_secrets())


def _now() -> datetime:
    return datetime.now(UTC)


def _assets(today: date, progress: Progress) -> str:
    system = load_system_config(cost_table=False)
    http = _alpaca(system)
    http.progress = progress
    try:
        return asset_flags.store_daily(system.data.root, http, today, _now)
    finally:
        http.close()


def _bills(today: date) -> str:
    rules = load_system_config(cost_table=False).study_budget
    with treasury.open_client() as client:
        return treasury.update_bill_rates(Path(rules.bill_yields), client, today, rules.bill_max_age_days)


def _spreads(progress: Progress) -> str:
    system = load_system_config(cost_table=False)
    http = _alpaca(system)
    http.progress = progress
    try:
        return nbbo.sample_recent(system, http, MarketCalendar(), _now())
    finally:
        http.close()


def refresh_data(
    config: DataRefreshConfig,
    resolve: Callable[[str], list[str]],
    *,
    today: date | None = None,
    progress: Progress = lambda: None,
    news: Callable[[DataRefreshConfig, list[str], date], str] | None = None,
    earnings: Callable[[DataRefreshConfig, list[str]], str] | None = None,
    assets: Callable[[date], str] | None = None,
    bills: Callable[[date], str] = _bills,
    spreads: Callable[[], str] | None = None,
) -> list[str]:
    """Run the enabled refreshes; one line per dataset (errors included, never raised).

    `today` is the local (paper.timezone) date: the news fetch covers its month, and
    the asset flags are filed under it.
    """
    news = news or partial(_news, progress=progress)
    earnings = earnings or partial(_earnings, progress=progress)
    assets = assets or partial(_assets, progress=progress)
    spreads = spreads or partial(_spreads, progress=progress)
    day = today or datetime.now(UTC).date()
    steps: list[tuple[str, bool, Callable[[], str]]] = [
        ("news", config.news, lambda: news(config, resolve(config.news_symbols), day)),
        ("earnings", config.earnings, lambda: earnings(config, resolve(config.earnings_symbols))),
        ("assets", config.assets, lambda: assets(day)),
        ("bills", config.bills, lambda: bills(day)),
        ("spreads", config.spreads, spreads),
    ]
    lines: list[str] = []
    for name, enabled, step in steps:
        if not enabled:
            continue
        try:
            lines.append(step())
        except Exception as exc:  # keep going: one dataset shouldn't wait for another
            lines.append(f"{name} refresh failed: {type(exc).__name__}: {exc}")
        progress()
    return lines
