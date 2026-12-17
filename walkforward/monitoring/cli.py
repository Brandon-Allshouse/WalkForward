"""`wf review daily` (SPEC §9.1, §15): the deterministic daily review, by hand."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Annotated

import typer

from walkforward.config import SystemConfig, load_system_config
from walkforward.data.calendar import MarketCalendar
from walkforward.monitoring.digest import WeeklyDigest
from walkforward.monitoring.review import DailyReview
from walkforward.research.registry import Registry

review_app = typer.Typer(help="Deterministic reviews (no LLM).", no_args_is_help=True)


def _system() -> SystemConfig:
    return load_system_config()


def _today() -> date:
    return datetime.now(UTC).date()


def latest_session(calendar: MarketCalendar, today: date) -> date:
    return today if calendar.is_session(today) else calendar.previous_session(today)


@review_app.command("daily")
def daily(
    on: Annotated[str | None, typer.Option("--date", help="Session (default: the latest one).")] = None,
) -> None:
    """Anomalies from fixed rules over the day's fills, equity, alerts and models; writes the report."""
    system = _system()
    session = date.fromisoformat(on) if on else latest_session(MarketCalendar(), _today())
    review = DailyReview(system, registry=Registry(system.research.registry))
    result = review.run(session)
    path = review.write(result)
    typer.echo(result.markdown())
    typer.echo(f"report: {path}")


@review_app.command("weekly")
def weekly(
    on: Annotated[
        str | None, typer.Option("--date", help="Last session of the week (default: the latest).")
    ] = None,
) -> None:
    """Build the weekly digest the research agent reads first (review.digest_path)."""
    system = _system()
    calendar = MarketCalendar()
    end = date.fromisoformat(on) if on else latest_session(calendar, _today())
    path = WeeklyDigest(system, Registry(system.research.registry), calendar).write(
        end, system.review.digest_path
    )
    typer.echo(path.read_text(encoding="utf-8"))
    typer.echo(f"digest: {path}")
