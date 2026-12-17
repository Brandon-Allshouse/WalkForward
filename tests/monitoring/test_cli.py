"""`wf review daily` with the review replaced (no files from the real repo)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from typer.testing import CliRunner

from walkforward.cli import app
from walkforward.data.calendar import MarketCalendar
from walkforward.monitoring import cli
from walkforward.monitoring.review import Review

runner = CliRunner()


def test_latest_session() -> None:
    cal = MarketCalendar()
    assert cli.latest_session(cal, date(2027, 1, 4)) == date(2027, 1, 4)  # a Monday
    assert cli.latest_session(cal, date(2027, 1, 9)) == date(2027, 1, 8)  # Saturday -> Friday


def test_review_daily(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[date] = []

    class Daily:
        def __init__(self, system: object, registry: object) -> None: ...

        def run(self, session: date) -> Review:
            seen.append(session)
            return Review(session)

        def write(self, review: Review) -> Path:
            return tmp_path / "r.md"

    monkeypatch.setattr(cli, "DailyReview", Daily)
    monkeypatch.setattr(cli, "Registry", lambda path: None)
    monkeypatch.setattr(cli, "_today", lambda: date(2027, 1, 9))
    result = runner.invoke(app, ["review", "daily"])
    assert result.exit_code == 0, result.output
    assert "# Daily review 2027-01-08" in result.output
    assert runner.invoke(app, ["review", "daily", "--date", "2027-01-05"]).exit_code == 0
    assert seen == [date(2027, 1, 8), date(2027, 1, 5)]


def test_review_weekly(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ends: list[date] = []

    class Digest:
        def __init__(self, system: object, registry: object, calendar: object) -> None: ...

        def write(self, end: date, path: Path) -> Path:
            ends.append(end)
            out = tmp_path / "digest.md"
            out.write_text("# Weekly digest", encoding="utf-8")
            return out

    monkeypatch.setattr(cli, "WeeklyDigest", Digest)
    monkeypatch.setattr(cli, "Registry", lambda path: None)
    monkeypatch.setattr(cli, "_today", lambda: date(2027, 1, 9))
    result = runner.invoke(app, ["review", "weekly"])
    assert result.exit_code == 0, result.output
    assert "# Weekly digest" in result.output
    assert ends == [date(2027, 1, 8)]
