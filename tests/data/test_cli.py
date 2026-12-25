"""Tests for the data commands, with the context swapped for one backed by the mock APIs."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from typer.testing import CliRunner

from tests.data.conftest import empty_close_fixes, set_cell, store_actions
from tests.data.mock_api import MockApi, make_context
from walkforward.cli import app
from walkforward.data import cli as data_cli
from walkforward.data import service
from walkforward.data.sources import treasury
from walkforward.data.sources.base import SourceError
from walkforward.secrets import MissingSecretError

runner = CliRunner()


@pytest.fixture
def api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> MockApi:
    mock = MockApi()
    monkeypatch.setattr(
        data_cli,
        "_context",
        lambda offline, lost=False: make_context(tmp_path, mock, offline=offline, whatever_lost=lost),
    )
    monkeypatch.chdir(tmp_path)
    empty_close_fixes(tmp_path)
    return mock


def test_fetch_twice(api: MockApi) -> None:
    args = ["fetch", "--universe", "SPY,QQQ", "--start", "2016-01-01", "--end", "2016-01-31"]
    first = runner.invoke(app, args)
    assert first.exit_code == 0, first.output
    assert (
        "sip/1Day: 2 symbols, 2016-01-01..2016-01-31: 1 requests, 1 API calls, 38 bars written"
        in first.output
    )
    second = runner.invoke(app, args)
    assert "0 requests, 0 API calls, 0 bars written; corporate actions: 0 API calls" in second.output


def test_fetch_defaults_to_core_and_feed_start(api: MockApi) -> None:
    result = runner.invoke(app, ["fetch", "--end", "2016-01-08"])
    assert result.exit_code == 0, result.output
    assert "15 symbols, 2016-01-01..2016-01-08" in result.output


def test_fetch_reports_source_errors(api: MockApi) -> None:
    api.fail_with = 401
    result = runner.invoke(app, ["fetch", "--universe", "SPY", "--end", "2016-01-08"])
    assert result.exit_code == 1
    assert "check ALPACA_API_KEY" in result.output


def test_missing_keys_message(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(offline: bool, whatever_lost: bool) -> service.DataContext:
        raise MissingSecretError("ALPACA_API_KEY is not set: add it to .env (see .env.example)")

    monkeypatch.setattr(data_cli, "_context", boom)
    result = runner.invoke(app, ["fetch"])
    assert result.exit_code == 1
    assert "ALPACA_API_KEY is not set" in result.output


def test_status(api: MockApi) -> None:
    assert "cache is empty" in runner.invoke(app, ["data", "status"]).output
    runner.invoke(app, ["fetch", "--universe", "SPY", "--end", "2016-01-31"])
    out = runner.invoke(app, ["data", "status"]).output
    assert "sip/1Day" in out
    assert "actions" in out


def test_quality_clean_and_missing(api: MockApi, tmp_path: Path) -> None:
    runner.invoke(app, ["fetch", "--universe", "SPY", "--end", "2016-01-31"])
    ok = runner.invoke(app, ["data", "quality", "--universe", "SPY", "--end", "2016-01-31", "--out", "q"])
    assert ok.exit_code == 0, ok.output
    assert "CLEAN - 0 errors" in ok.output
    assert (tmp_path / "q" / "quality_sip_1Day_2016-01-01_2016-01-31.md").exists()
    miss = runner.invoke(app, ["data", "quality", "--universe", "QQQ", "--end", "2016-01-31"])
    assert miss.exit_code == 1
    assert "run `wf fetch` first" in miss.output


def test_quality_not_clean_exits_1(api: MockApi, tmp_path: Path) -> None:
    runner.invoke(app, ["fetch", "--universe", "SPY", "--end", "2016-01-31"])
    # Corrupt one stored bar.
    path = tmp_path / "bars" / "sip" / "1Day" / "symbol=SPY" / "all.parquet"
    import pandas as pd

    df = pd.read_parquet(path)
    set_cell(df, 3, "close", -1.0)
    df.to_parquet(path)
    result = runner.invoke(app, ["data", "quality", "--universe", "SPY", "--end", "2016-01-31"])
    assert result.exit_code == 1
    assert "NOT CLEAN" in result.output
    assert "bad_price" in result.output


def test_universe_build_and_show(api: MockApi) -> None:
    built = runner.invoke(app, ["universe", "build", "--end", "2016-06-30"])
    assert built.exit_code == 0, built.output
    assert "4 candidates, 3 months, 3 distinct members; fetched with" in built.output
    shown = runner.invoke(app, ["universe", "show", "--date", "2016-05-10"])
    assert shown.exit_code == 0, shown.output
    assert "3 members on 2016-05-10" in shown.output
    weekend = runner.invoke(app, ["universe", "show", "--date", "2016-05-08"])
    assert weekend.exit_code == 0
    offline = runner.invoke(app, ["universe", "build", "--end", "2016-06-30", "--offline"])
    assert offline.exit_code == 0, offline.output
    assert "fetched with" not in offline.output


def test_universe_show_requires_build(api: MockApi) -> None:
    result = runner.invoke(app, ["universe", "show"])
    assert result.exit_code == 1
    assert "wf universe build" in result.output


def test_universe_show_blocks_recent_corporate_action(api: MockApi, tmp_path: Path) -> None:
    runner.invoke(app, ["universe", "build", "--end", "2016-06-30"])
    ctx = make_context(tmp_path, api, offline=True)
    import pandas as pd

    from walkforward.data.sources.base import ACTION_COLUMNS

    store_actions(
        ctx.actions,
        pd.DataFrame(
            [
                {
                    "id": "x",
                    "symbol": "AAPL",
                    "ex_date": pd.Timestamp("2016-05-10").date(),
                    "kind": "dividend",
                    "ratio": 1.0,
                    "amount": 0.5,
                    "detail": "",
                }
            ],
            columns=list(ACTION_COLUMNS),
        ),
    )
    result = runner.invoke(app, ["universe", "show", "--date", "2016-05-10"])
    assert "not tradable (recent corporate action): AAPL" in result.output


def test_default_context_builder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The real `_context` reads configs/system.yaml from the working directory."""
    monkeypatch.chdir(Path(__file__).resolve().parents[2])
    ctx = data_cli._context(offline=True)
    assert ctx.cache.sources == {}
    ctx.close()


def test_bills(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[Path, int, bool]] = []

    def update(path: Path, client: object, today: object, max_age_days: int, *, full: bool) -> str:
        seen.append((path, max_age_days, full))
        if full:
            raise SourceError("Treasury bill rates 2002: no rates")
        return "bills: 1 new days"

    monkeypatch.setattr(treasury, "update_bill_rates", update)
    result = runner.invoke(app, ["data", "bills"])
    assert result.exit_code == 0, result.output
    assert "bills: 1 new days -> " in result.output
    failed = runner.invoke(app, ["data", "bills", "--full", "--out", str(tmp_path / "x.parquet")])
    assert failed.exit_code == 1
    assert "error: Treasury bill rates 2002: no rates" in failed.output
    assert seen == [
        (Path("data/reference/bill_rates.parquet"), 7, False), (tmp_path / "x.parquet", 7, True),
    ]  # fmt: skip


def test_recheck_actions_counts_first_and_adds_only_with_write(
    api: MockApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(data_cli, "_today", lambda: date(2016, 8, 29))  # research cutoff 2016-02-29
    fetch = ["fetch", "--universe", "SPY", "--start", "2016-01-01", "--end", "2016-06-30"]
    runner.invoke(app, fetch)
    dividend = {
        "id": "d",
        "symbol": "SPY",
        "rate": 1.05,
        "ex_date": "2016-03-18",
        "process_date": "2016-04-29",
    }
    api.actions = {"cash_dividends": [dividend]}
    args = ["data", "recheck-actions", "--start", "2016-03-01"]
    early = [*args[:-1], "2016-02-29"]
    assert runner.invoke(app, early).exit_code == 0
    refused = runner.invoke(app, [*early, "--write"])
    assert refused.exit_code == 1
    assert "after the research cutoff 2016-02-29" in refused.output
    first = runner.invoke(app, args)
    assert first.exit_code == 0, first.output
    assert "missing: 1, 1 dividend, ex-dates 2016-03-18..2016-03-18" in first.output
    assert "changed: 0\ngone: 0\nnothing written" in first.output
    assert "missing: 1" in runner.invoke(app, [*args, "--write"]).output
    assert "missing: 0\n" in runner.invoke(app, [*args, "--write"]).output
