"""Tests for `wf earnings fetch|status`, with EDGAR swapped for the mock API (no network)."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

from tests.data.mock_api import MockSecApi, filing
from walkforward.cli import app
from walkforward.data import earnings_cli, service
from walkforward.data.earnings import EarningsConfig, load_earnings_config, open_sec_source
from walkforward.data.sources.sec import SecEdgarSource

runner = CliRunner()

COMPANIES = {
    "0000320193": (
        "Apple Inc.",
        ["AAPL"],
        [filing("a-2", "8-K", "2024-02-01", "2024-02-01T21:30:30.000Z")],
        [[filing("a-1", "8-K", "2023-11-02", "2023-11-02T20:30:32.000Z")]],
    ),
    "0000937966": (
        "ASML HOLDING NV",
        ["ASML"],
        [filing("s-1", "6-K", "2024-01-24", "2024-01-24T06:00:00.000Z")],
        [],
    ),
}


@pytest.fixture
def api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> MockSecApi:
    mock = MockSecApi(COMPANIES)

    def source(config: EarningsConfig) -> SecEdgarSource:
        return open_sec_source(config, transport=httpx.MockTransport(mock))

    monkeypatch.setattr(earnings_cli, "_source", source)
    monkeypatch.setattr(earnings_cli, "_resolve_symbols", lambda spec: [s for s in spec.split(",") if s])
    monkeypatch.chdir(tmp_path)
    (tmp_path / "earnings.yaml").write_text("store_dir: store\nrequests_per_second: 10\n")
    return mock


def test_fetch_then_status(api: MockSecApi) -> None:
    args = ["earnings", "fetch", "--symbols", "AAPL,ASML,TWTR", "--config", "earnings.yaml"]
    first = runner.invoke(app, args)
    assert first.exit_code == 0, first.output
    assert "Apple Inc.: 2 earnings filings (2 new)" in first.output
    assert "earnings: 3 tickers (2 mapped to a CIK), 2 companies fetched (0 fresh, skipped)" in first.output
    assert "1 older pages, 6 requests, 2 Item 2.02 filings seen, 2 new" in first.output
    assert "no CIK for 1: TWTR" in first.output
    second = runner.invoke(app, [*args, "--quiet"])
    assert second.exit_code == 0, second.output
    assert "0 companies fetched (2 fresh, skipped)" in second.output
    assert "Apple Inc.:" not in second.output

    status = runner.invoke(app, ["earnings", "status", "--config", "earnings.yaml", "--tickers", "2"])
    assert status.exit_code == 0, status.output
    assert "2 Item 2.02 filings from 1 companies; timing: post_close 2" in status.output
    assert "2023       1 filings" in status.output
    assert "tickers: 3 known, 1 with filings" in status.output
    assert "most: AAPL 2" in status.output
    assert "CIK but no Item 2.02 filings (e.g. foreign filers, ETFs): ASML" in status.output
    assert "no CIK (add to cik_overrides): TWTR" in status.output


def test_missing_cik_is_reported(api: MockSecApi, tmp_path: Path) -> None:
    (tmp_path / "earnings.yaml").write_text(
        "store_dir: store\ncik_overrides:\n  - {ticker: GONE, cik: 42, note: Gone Corp}\n"
    )
    result = runner.invoke(app, ["earnings", "fetch", "--symbols", "GONE", "--config", "earnings.yaml"])
    assert result.exit_code == 0, result.output
    assert "CIK not on EDGAR: 0000000042" in result.output


def test_status_on_empty_cache(api: MockSecApi) -> None:
    result = runner.invoke(app, ["earnings", "status", "--config", "earnings.yaml"])
    assert result.exit_code == 0
    assert "is empty: run `wf earnings fetch`" in result.output


def test_errors_exit_1(api: MockSecApi) -> None:
    api.fail_with = [403]
    result = runner.invoke(app, ["earnings", "fetch", "--symbols", "AAPL", "--config", "earnings.yaml"])
    assert result.exit_code == 1
    assert "contact_email" in result.output
    bad = runner.invoke(app, ["earnings", "status", "--config", "missing.yaml"])
    assert bad.exit_code == 1


def test_run_fetch_returns_summary(api: MockSecApi) -> None:
    cfg = load_earnings_config(Path("earnings.yaml"))
    line = earnings_cli.run_fetch(cfg, ["AAPL"])
    assert line.startswith("earnings: 1 tickers (1 mapped to a CIK), 1 companies fetched")


def test_default_source_and_symbols(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    src = earnings_cli._source(EarningsConfig())
    assert isinstance(src, SecEdgarSource)
    assert not src.bulk_tickers
    src.http.close()
    seen: list[str] = []

    class Ctx:
        def close(self) -> None:
            seen.append("closed")

    monkeypatch.setattr(service, "open_data", lambda *a, **k: Ctx())
    monkeypatch.setattr(service, "resolve_symbols", lambda ctx, spec: ["AAPL"])
    monkeypatch.setattr(earnings_cli, "load_system_config", lambda: None)
    assert earnings_cli._resolve_symbols("universe") == ["AAPL"]
    assert seen == ["closed"]
