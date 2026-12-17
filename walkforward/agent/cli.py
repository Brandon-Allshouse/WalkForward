"""`wf agent budget` (SPEC §9.5): this month's research-agent spend against the hard budget."""

from __future__ import annotations

from datetime import UTC, datetime

import pandas as pd
import typer

from walkforward.agent.guardrails import budget_gate
from walkforward.config import SystemConfig, load_system_config
from walkforward.research.registry import Registry

agent_app = typer.Typer(help="Budget-gated research agent.", no_args_is_help=True)


def _system() -> SystemConfig:
    return load_system_config()


def _now() -> datetime:
    return datetime.now(UTC)


@agent_app.command("budget")
def budget() -> None:
    """This month's agent spend, the gate for the next weekly and triage run, and recent runs."""
    system = _system()
    registry = Registry(system.research.registry)
    now = _now()
    cfg = system.agent
    typer.echo(f"autonomy: {cfg.autonomy.value}; auth: {cfg.auth.value}")
    for mode in ("weekly", "triage"):
        typer.echo(f"{mode}: {budget_gate(registry, cfg, mode, now).line()}")
    runs = registry.agent_runs()
    if runs.empty:
        typer.echo("no agent runs yet")
        return
    for r in runs.tail(10).to_dict("records"):
        when = pd.Timestamp(str(r["started_at"])).strftime("%Y-%m-%d %H:%M")
        cost, turns, minutes = float(r["cost_usd"]), int(r["turns"]), float(r["duration_s"]) / 60
        typer.echo(
            f"{when} {r['mode']:<7} {r['model']:<8} ${cost:5.2f} {turns:3d} turns {minutes:5.1f} min  "
            f"{r['outcome']}  {r['note']}"
        )
