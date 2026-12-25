"""`wf events scan|show` with the system and data context replaced (no network, research cutoff end)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from typer.testing import CliRunner

from walkforward.cli import app
from walkforward.data import service
from walkforward.data.lost_files import LostFilesError
from walkforward.events import cli

runner = CliRunner()


@pytest.fixture
def env(scan_env, monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    system, ctx, cache = scan_env
    ctx.close = lambda: None
    monkeypatch.setattr(cli, "_system", lambda: system)
    monkeypatch.setattr(cli, "_context", lambda s: ctx)
    # research cutoff = today - 6 months: the scan must end there, never in the holdout
    monkeypatch.setattr(cli, "_today", lambda: date(2027, 7, 15))
    return system, cache


def test_scan_and_show(env) -> None:  # type: ignore[no-untyped-def]
    _, cache = env
    result = runner.invoke(app, ["events", "scan", "--minutes", "3"])
    assert result.exit_code == 0, result.output
    assert "opening scan:" in result.output
    assert "[1/4] A:" in result.output
    assert {c[2] for c in cache.calls} == {date(2027, 1, 15)}  # every read ends at the cutoff
    quiet = runner.invoke(app, ["events", "scan", "--minutes", "3", "--quiet"])
    assert "[1/4]" not in quiet.output
    shown = runner.invoke(app, ["events", "show", "--minutes", "3"])
    assert shown.exit_code == 0, shown.output
    assert "opening_3m: 20 rows, 2 symbols" in shown.output
    # 10.4 against yesterday's 10.0 every session: A's 5 member sessions (it leaves on the 11th) + the core ETF's 10
    assert "  raw gap >= 2%: 15 up, 0 down" in shown.output
    # the shipped map's market (SPY) isn't in this fake cache: relative gaps are NaN, never made up
    assert "  sector gap >= 2%: 0 up, 0 down" in shown.output
    bad = runner.invoke(app, ["events", "scan", "--relative", "nowhere.yaml"])
    assert bad.exit_code == 1
    assert "nowhere.yaml" in bad.output


def test_errors(env) -> None:  # type: ignore[no-untyped-def]
    missing = runner.invoke(app, ["events", "show", "--minutes", "7"])
    assert missing.exit_code == 1
    assert "wf events scan --minutes 7" in missing.output


def test_scan_reports_user_errors(env, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    _, cache = env
    cache.get_bars = lambda *a, **k: (_ for _ in ()).throw(ValueError("broken"))
    result = runner.invoke(app, ["events", "scan"])
    assert result.exit_code == 1
    assert "error: broken" in result.output  # a real error surfaces (only missing cache data is skipped)


def test_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    opened: list[object] = []
    monkeypatch.setattr(
        service, "open_data", lambda system, secrets, offline: opened.append((secrets, offline))
    )
    cli._context(cli._system())
    assert opened == [(None, True)]  # offline, no keys: the scan never fetches
    assert cli._today() == datetime.now(UTC).date()
    assert cli._system().events.minutes == 15
    assert isinstance(cli._system().events.store_dir, Path)


def test_lost_prices_are_an_error_message_not_a_traceback(env, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    def lost(s: object) -> None:
        raise LostFilesError("sip/1Day: gone")

    monkeypatch.setattr(cli, "_context", lost)
    result = runner.invoke(app, ["events", "scan"])
    assert result.exit_code == 1
    assert "error: sip/1Day: gone" in result.output
