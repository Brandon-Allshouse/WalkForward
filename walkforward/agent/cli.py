"""The research agent's commands (SPEC §9).

wf agent budget        this month's spend against the hard budget, and the gate for the next run (§9.5)
wf agent snapshot      refresh data/research: data cut at the research cutoff, the agent's only data (§9.4)
wf agent run [--mode]  one budget-gated headless run now (weekly research or triage) (§9.3)
wf agent run --scheduled   the agent container's service: the weekly run on agent.weekday/hour
wf agent settings      write agent/settings.json: deny rules from the protected-path list (§9.4)
"""

from __future__ import annotations

import contextlib
import os
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path, PurePosixPath
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

import pandas as pd
import typer
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from dotenv import dotenv_values

from walkforward.agent.clone import refresh_clone
from walkforward.agent.guardrails import budget_gate
from walkforward.agent.runner import AgentResult, AgentRunner, AgentSetupError
from walkforward.agent.settings import write_settings
from walkforward.agent.snapshot import snapshot_now
from walkforward.config import SystemConfig, load_system_config
from walkforward.monitoring.alerts import build_alerter
from walkforward.research.registry import Registry
from walkforward.secrets import load_secrets

agent_app = typer.Typer(help="Budget-gated research agent.", no_args_is_help=True)


def _system() -> SystemConfig:
    return load_system_config()


def _now() -> datetime:
    return datetime.now(UTC)


def _today(system: SystemConfig) -> date:
    return _now().astimezone(ZoneInfo(system.paper.timezone)).date()


@agent_app.command("snapshot")
def snapshot() -> None:
    """Refresh the agent's data folder: everything cut at the research cutoff (incremental)."""
    system = _system()
    typer.echo(snapshot_now(system, _today(system)).line())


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


def _environ() -> dict[str, str]:
    """The process environment over `.env` (in the container, compose already loaded `.env`)."""
    env = {k: v for k, v in dotenv_values(".env").items() if v is not None} if Path(".env").exists() else {}
    return {**env, **os.environ}


def _alert(system: SystemConfig, r: AgentResult) -> None:
    alerter = build_alerter(load_secrets(), system.paper.logs_dir)
    if r.outcome == "ok":
        alerter.info(f"agent {r.mode} run finished", r.line())
    else:
        alerter.warn(f"agent {r.mode} run: {r.outcome}", r.line())


def _run_once(
    system: SystemConfig, mode: Literal["weekly", "triage"], workdir: Path, root: Path, clone_url: str | None
) -> None:
    runner = AgentRunner(
        system.agent, Registry(system.research.registry), root=root, environ=_environ(),
        prepare=(lambda path: refresh_clone(path, clone_url)) if clone_url else None,
    )  # fmt: skip
    try:
        result = runner.run(mode, cwd=workdir)
    except AgentSetupError as exc:
        build_alerter(load_secrets(), system.paper.logs_dir).warn(
            f"agent {mode} run could not start", str(exc)
        )
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(1) from exc
    _alert(system, result)
    typer.echo(result.line())


def build_agent_scheduler(system: SystemConfig, job: Callable[[], object]) -> BlockingScheduler:
    a, tz = system.agent, system.paper.timezone
    sched = BlockingScheduler(timezone=tz)
    trigger = CronTrigger(day_of_week=a.weekday, hour=a.hour, minute=0, timezone=tz)
    sched.add_job(job, trigger, id="weekly", max_instances=1, coalesce=True, misfire_grace_time=3600)
    return sched


@agent_app.command("run")
def run(
    mode: Annotated[str, typer.Option(help="weekly (research) or triage (event-triggered).")] = "weekly",
    workdir: Annotated[Path, typer.Option(help="The agent's own clone of the repo.")] = Path(),
    root: Annotated[Path, typer.Option(help="Its instructions: AGENT.md, settings.json, prompts/.")] = Path(
        "agent"
    ),
    scheduled: Annotated[bool, typer.Option("--scheduled", help="Run as a service: weekly runs.")] = False,
    clone_url: Annotated[
        str | None,
        typer.Option(help="Reset --workdir to this repository's origin/main first (the agent container)."),
    ] = None,
) -> None:
    """One budget-gated headless agent run (or, with --scheduled, the weekly service)."""
    if mode not in ("weekly", "triage"):
        typer.echo("error: --mode is weekly or triage", err=True)
        raise typer.Exit(2)
    if clone_url and workdir.resolve() == Path.cwd().resolve():
        typer.echo(
            "error: --clone-url resets --workdir; give the agent's own clone, not this folder", err=True
        )
        raise typer.Exit(2)
    system = _system()
    chosen: Literal["weekly", "triage"] = "weekly" if mode == "weekly" else "triage"
    if not scheduled:
        _run_once(system, chosen, workdir, root, clone_url)
        return

    def job() -> None:
        with contextlib.suppress(typer.Exit):  # alerted already; the service keeps running
            _run_once(system, "weekly", workdir, root, clone_url)

    sched = build_agent_scheduler(system, job)
    typer.echo(
        f"agent service running: weekly research run on {system.agent.weekday} at {system.agent.hour:02d}:00"
    )
    try:
        sched.start()
    except (KeyboardInterrupt, SystemExit):
        typer.echo("stopped")


@agent_app.command("settings")
def settings(
    path: Annotated[Path, typer.Option(help="Where to write it (local, git-ignored).")] = Path(
        "agent/settings.json"
    ),
    workdir: Annotated[str, typer.Option(help="The clone's path inside the agent container.")] = (
        "/work/WalkForward"
    ),
) -> None:
    """Write the agent's Claude Code settings: deny rules for every protected path and command."""
    out = write_settings(path, PurePosixPath(workdir))
    typer.echo(f"wrote {out}")
