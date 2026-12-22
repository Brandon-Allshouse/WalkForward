"""Tests for `wf news fetch|status`, with the news source swapped for the mock API (no network)."""

from __future__ import annotations

import shutil
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

from tests.data.conftest import empty_close_fixes
from tests.data.mock_api import SECRETS, MockNewsApi, article
from walkforward.cli import app
from walkforward.data import news_cli
from walkforward.data.news import NewsConfig, open_news_source
from walkforward.data.sources.news import AlpacaNewsSource
from walkforward.secrets import MissingSecretError

runner = CliRunner()

ARTICLES = [
    article(1, "2024-01-02T13:00:00Z", ["SPY"]),
    article(2, "2024-01-03T13:00:00Z", ["SPY", "QQQ"]),
    article(3, "2024-02-05T14:00:00Z", ["QQQ"]),
]


@pytest.fixture
def api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> MockNewsApi:
    mock = MockNewsApi(ARTICLES)

    def source(config: NewsConfig) -> AlpacaNewsSource:
        return open_news_source(config, SECRETS, transport=httpx.MockTransport(mock))

    monkeypatch.setattr(news_cli, "_source", source)
    monkeypatch.setattr(news_cli, "_resolve_symbols", lambda spec: [s for s in spec.split(",") if s])
    monkeypatch.chdir(tmp_path)
    cfg = tmp_path / "news.yaml"
    cfg.write_text("store_dir: store\nhistory_start: 2024-01-01\nrate_limit_per_minute: 200\n")
    return mock


def test_fetch_then_status(api: MockNewsApi) -> None:
    args = ["news", "fetch", "--symbols", "SPY,QQQ,DIA", "--end", "2024-02-29", "--config", "news.yaml"]
    first = runner.invoke(app, args)
    assert first.exit_code == 0, first.output
    assert "2024-01: 3 symbols, 2 articles (2 new)" in first.output
    assert "news: 3 symbols, 2024-01-01..2024-02-29: 2 months fetched (0 already complete)" in first.output
    assert "2 requests, 2 API calls, 3 articles returned, 3 new" in first.output
    second = runner.invoke(app, [*args, "--quiet"])
    assert second.exit_code == 0, second.output
    assert "0 months fetched (2 already complete), 0 requests, 0 API calls" in second.output
    assert "2024-01:" not in second.output

    status = runner.invoke(app, ["news", "status", "--config", "news.yaml", "--symbols", "2"])
    assert status.exit_code == 0, status.output
    assert "3 articles in 2 of 2 fetched months" in status.output
    assert "2024-01" in status.output
    assert "2 articles" in status.output
    assert "sources: benzinga" in status.output
    assert "symbols: 3 fetched, 2 with news" in status.output
    assert "most: QQQ 2, SPY 2" in status.output
    assert "no news: DIA" in status.output


def test_status_reports_empty_months(api: MockNewsApi) -> None:
    args = ["news", "fetch", "--symbols", "SPY", "--start", "2023-11-01", "--end", "2024-01-31"]
    assert runner.invoke(app, [*args, "--config", "news.yaml"]).exit_code == 0
    status = runner.invoke(app, ["news", "status", "--config", "news.yaml"])
    assert "no articles in 2 fetched months (2023-11..2023-12)" in status.output


def test_status_on_empty_cache(api: MockNewsApi) -> None:
    result = runner.invoke(app, ["news", "status", "--config", "news.yaml"])
    assert result.exit_code == 0
    assert "is empty: run `wf news fetch`" in result.output


def test_errors_exit_1(api: MockNewsApi, monkeypatch: pytest.MonkeyPatch) -> None:
    api.fail_with = [401]
    result = runner.invoke(app, ["news", "fetch", "--symbols", "SPY", "--config", "news.yaml"])
    assert result.exit_code == 1
    assert "check ALPACA_API_KEY" in result.output

    def no_keys(config: NewsConfig) -> AlpacaNewsSource:
        raise MissingSecretError("ALPACA_API_KEY is not set: add it to .env (see .env.example)")

    monkeypatch.setattr(news_cli, "_source", no_keys)
    result = runner.invoke(app, ["news", "fetch", "--symbols", "SPY", "--config", "news.yaml"])
    assert result.exit_code == 1
    assert "ALPACA_API_KEY is not set" in result.output
    bad = runner.invoke(app, ["news", "status", "--config", "missing.yaml"])
    assert bad.exit_code == 1


def test_resolve_symbols_uses_the_system_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = Path(__file__).resolve().parents[2]
    (tmp_path / "configs").mkdir()
    shutil.copy(repo / "configs" / "system.yaml", tmp_path / "configs" / "system.yaml")
    monkeypatch.chdir(tmp_path)  # `core` needs no cached data
    empty_close_fixes(tmp_path)
    symbols = news_cli._resolve_symbols("core")
    assert "SPY" in symbols
    assert news_cli._resolve_symbols("aapl, msft") == ["AAPL", "MSFT"]


def test_default_source_reads_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(news_cli, "load_secrets", lambda: SECRETS)
    source = news_cli._source(NewsConfig())
    try:
        assert source.page_limit == 50
    finally:
        source.http.close()
