"""Nightly incremental refresh of the point-in-time event datasets: news and earnings filings.

Both datasets only record true availability going forward if they are fetched regularly: a news
article's `first_seen_at` and an earnings filing's `first_seen_at` bound ingestion delay only when the
fetch runs soon after publication. The retrainer service (`wf retrain --scheduled`) runs `refresh_data`
on the schedule in `configs/data_refresh.yaml` (default 21:30 ET on weekdays: after the 17:30 review and
the research agent's 20:00 runs, well before the 02:00 research snapshot, outside market hours).

- news: the current month only (`fetch_news` resumes month by month; the current month is re-read up
  to "now", so articles published since the last run land with a fresh `first_seen_at`);
- earnings: every company whose index is older than `refresh_after_hours` (`fetch_earnings`).

A failure in one dataset is reported and doesn't stop the other; nothing here raises.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from pydantic import Field, field_validator

from walkforward.config import StrictModel, load_config
from walkforward.data import earnings_cli
from walkforward.data.earnings import load_earnings_config
from walkforward.data.news import NewsConfig, NewsStore, fetch_news, load_news_config, open_news_source
from walkforward.data.sources.news import AlpacaNewsSource
from walkforward.secrets import load_secrets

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


def _news(config: DataRefreshConfig, symbols: list[str], today: date) -> str:
    cfg = load_news_config(config.news_config)
    source = _news_source(cfg)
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


def _earnings(config: DataRefreshConfig, symbols: list[str]) -> str:
    return earnings_cli.run_fetch(load_earnings_config(config.earnings_config), symbols)


def refresh_data(
    config: DataRefreshConfig,
    resolve: Callable[[str], list[str]],
    *,
    today: date | None = None,
    news: Callable[[DataRefreshConfig, list[str], date], str] = _news,
    earnings: Callable[[DataRefreshConfig, list[str]], str] = _earnings,
) -> list[str]:
    """Run the enabled refreshes; one line per dataset (errors included, never raised).

    `today` is the local (paper.timezone) date: the news fetch covers its month.
    """
    day = today or datetime.now(UTC).date()
    lines: list[str] = []
    if config.news:
        try:
            lines.append(news(config, resolve(config.news_symbols), day))
        except Exception as exc:  # keep going: earnings shouldn't wait for news
            lines.append(f"news refresh failed: {type(exc).__name__}: {exc}")
    if config.earnings:
        try:
            lines.append(earnings(config, resolve(config.earnings_symbols)))
        except Exception as exc:
            lines.append(f"earnings refresh failed: {type(exc).__name__}: {exc}")
    return lines
