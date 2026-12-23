"""Tests for the nightly news/earnings refresh (mocked HTTP only)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from tests.costs.test_cli import system_for
from tests.data.mock_api import SECRETS, MockApi, MockNewsApi, MockSecApi, article, filing
from walkforward.config import SystemConfig
from walkforward.costs import nbbo
from walkforward.data import earnings_cli, refresh
from walkforward.data.earnings import EarningsConfig, open_sec_source
from walkforward.data.news import NewsConfig, NewsStore, open_news_source
from walkforward.data.refresh import DataRefreshConfig, load_refresh_config, refresh_data
from walkforward.data.sources import treasury
from walkforward.data.sources.alpaca import DATA_URL, AlpacaHttp
from walkforward.data.sources.news import AlpacaNewsSource
from walkforward.data.sources.sec import SecEdgarSource
from walkforward.secrets import Secrets

REPO_ROOT = Path(__file__).resolve().parents[2]
NOTHING_ELSE = {"assets": False, "bills": False, "spreads": False}


def test_repo_config_runs_at_a_quiet_time() -> None:
    cfg = load_refresh_config(REPO_ROOT / "configs" / "data_refresh.yaml")
    assert cfg.enabled
    assert cfg.news
    assert cfg.earnings
    assert cfg.assets
    assert cfg.bills
    assert cfg.spreads
    assert cfg.day_of_week == "mon-fri"
    # Not during market hours (09:30-16:00 ET), not 01:45-02:30 ET (nightly snapshot and maintenance).
    minutes = cfg.hour * 60 + cfg.minute
    assert not 9 * 60 + 30 <= minutes <= 16 * 60
    assert not 1 * 60 + 45 <= minutes <= 2 * 60 + 30
    assert load_refresh_config(Path("does/not/exist.yaml")) == DataRefreshConfig()


def test_time_validation() -> None:
    assert DataRefreshConfig(time="9:05").time == "09:05"
    assert (DataRefreshConfig(time="21:30").hour, DataRefreshConfig(time="21:30").minute) == (21, 30)
    for bad in ("24:00", "21:60", "2130", "noon"):
        with pytest.raises(ValidationError, match="HH:MM"):
            DataRefreshConfig(time=bad)


def test_refresh_runs_both_and_survives_failures() -> None:
    seen: list[tuple[str, list[str], object]] = []

    def news(cfg: DataRefreshConfig, symbols: list[str], today: date) -> str:
        seen.append(("news", symbols, today))
        raise RuntimeError("alpaca down")

    def earnings(cfg: DataRefreshConfig, symbols: list[str]) -> str:
        seen.append(("earnings", symbols, None))
        return "earnings ok"

    def stale(today: date) -> str:
        raise ValueError(f"no rates on {today}")

    lines = refresh_data(
        DataRefreshConfig(), lambda spec: [spec], today=date(2026, 12, 21), news=news, earnings=earnings,
        assets=lambda today: f"assets {today}", bills=stale, spreads=lambda: "spreads ok",
    )  # fmt: skip
    assert lines == [
        "news refresh failed: RuntimeError: alpaca down", "earnings ok", "assets 2026-12-21",
        "bills refresh failed: ValueError: no rates on 2026-12-21", "spreads ok",  # last: the slowest
    ]  # fmt: skip
    assert seen == [("news", ["universe+core"], date(2026, 12, 21)), ("earnings", ["universe"], None)]

    def broken(cfg: DataRefreshConfig, symbols: list[str]) -> str:
        raise ValueError("bad config")

    off = DataRefreshConfig(news=False, **NOTHING_ELSE)
    assert refresh_data(off, lambda s: [s], earnings=broken) == [
        "earnings refresh failed: ValueError: bad config"
    ]
    assert refresh_data(DataRefreshConfig(news=False, earnings=False, **NOTHING_ELSE), lambda s: [s]) == []


def test_default_news_and_earnings_jobs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "news.yaml").write_text("store_dir: news\nrate_limit_per_minute: 200\n")
    (tmp_path / "earnings.yaml").write_text("store_dir: earn\nrequests_per_second: 10\n")
    now = datetime.now(UTC)
    news_api = MockNewsApi([article(1, now.strftime("%Y-%m-01T00:00:01Z"), ["SPY"])])
    sec_api = MockSecApi(
        {
            "0000320193": (
                "Apple Inc.",
                ["AAPL"],
                [filing("a-1", "8-K", "2024-02-01", "2024-02-01T21:30:30Z")],
                [],
            )
        }
    )

    def news_source(cfg: NewsConfig) -> AlpacaNewsSource:
        return open_news_source(cfg, SECRETS, transport=httpx.MockTransport(news_api))

    def sec_source(cfg: EarningsConfig) -> SecEdgarSource:
        return open_sec_source(cfg, transport=httpx.MockTransport(sec_api))

    monkeypatch.setattr(refresh, "_news_source", news_source)
    monkeypatch.setattr(earnings_cli, "_source", sec_source)
    cfg = DataRefreshConfig(
        news_config=Path("news.yaml"), earnings_config=Path("earnings.yaml"), **NOTHING_ELSE
    )
    symbols = {"universe+core": ["SPY"], "universe": ["AAPL"]}
    lines = refresh_data(cfg, symbols.__getitem__, today=now.date())
    assert lines[0].startswith("news: 1 symbols,")
    assert lines[0].endswith("1 new articles")
    assert lines[1].startswith("earnings: 1 tickers (1 mapped to a CIK), 1 companies fetched")
    # Only the current month (and, near midnight UTC, the next) is asked for.
    months = set(NewsStore(Path("news")).manifest())
    assert f"{now.year:04d}-{now.month:02d}" in months
    assert len(months) <= 2


def test_default_asset_bill_and_spread_jobs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The steps as wired: which folders, which clock; and a failure of the last one is only a line."""
    system = system_for(tmp_path, 5)
    rules = system.study_budget.model_copy(update={"bill_yields": (tmp_path / "bills.parquet").as_posix()})
    monkeypatch.setattr(
        refresh,
        "load_system_config",
        lambda *, cost_table: system.model_copy(update={"study_budget": rules}),
    )
    monkeypatch.setattr(refresh, "load_secrets", lambda: SECRETS)
    monkeypatch.setattr(refresh, "_now", lambda: datetime(2016, 7, 2, 1, 30, tzinfo=UTC))
    api = MockApi()
    real = nbbo.open_http

    def open_http(system: SystemConfig, secrets: Secrets) -> AlpacaHttp:
        return real(system, secrets, transport=httpx.MockTransport(api))

    monkeypatch.setattr(nbbo, "open_http", open_http)
    seen: list[tuple[Path, date, int]] = []

    def update(path: Path, client: httpx.Client, today: date, max_age_days: int) -> str:
        seen.append((path, today, max_age_days))
        return "bills ok"

    monkeypatch.setattr(treasury, "update_bill_rates", update)
    cfg = DataRefreshConfig(news=False, earnings=False)
    day = date(2016, 7, 1)
    lines = refresh_data(cfg, lambda s: [s], today=day)
    assert lines == [
        "assets: 2016-07-01 5 assets",
        "bills ok",
        f"spreads refresh failed: SourceError: Alpaca HTTP 404 for {DATA_URL}/v2/stocks/quotes: ",
    ]
    assert (tmp_path / "data" / "reference" / "assets_daily" / "2016-07-01.parquet").exists()
    assert seen == [(tmp_path / "bills.parquet", day, 7)]


def test_news_source_needs_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(refresh, "load_secrets", lambda: SECRETS)
    src = refresh._news_source(NewsConfig())
    assert isinstance(src, AlpacaNewsSource)
    src.http.close()


def test_the_refresh_reports_progress(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """After every answer of Alpaca and every company; the spreads alone take 52 requests of 5 seconds."""
    system = system_for(tmp_path, 5)
    monkeypatch.setattr(refresh, "load_system_config", lambda *, cost_table: system)
    monkeypatch.setattr(refresh, "load_secrets", lambda: SECRETS)
    api = MockApi()
    http = nbbo.open_http(system, SECRETS, transport=httpx.MockTransport(api))
    monkeypatch.setattr(refresh, "_alpaca", lambda system: http)
    answers: list[int] = []
    cfg = DataRefreshConfig(news=False, earnings=False, bills=False, spreads=False)
    refresh_data(cfg, lambda s: [s], today=date(2016, 7, 1), progress=lambda: answers.append(http.calls))
    assert answers == [1, 2, 2]  # active assets, inactive assets, the step

    seen: list[object] = []

    def run_fetch(config: object, symbols: list[str], *, progress: Callable[[str], None]) -> str:
        progress("AAPL: 1 filing")
        return "earnings ok"

    monkeypatch.setattr(earnings_cli, "run_fetch", run_fetch)
    monkeypatch.setattr(refresh, "load_earnings_config", lambda path: None)
    only = DataRefreshConfig(news=False, **NOTHING_ELSE)
    assert refresh_data(only, lambda s: [s], progress=lambda: seen.append(1)) == ["earnings ok"]
    assert len(seen) == 2
