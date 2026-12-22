"""Research commands: `wf backtest`, `wf run`, `wf compare`, `wf reproduce` (SPEC §15).

They print compact summaries (the agent reads these, so they stay short) and write the full
detail to the HTML report and the registry. Everything runs offline from the local cache.
"""

from __future__ import annotations

import math
import os
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Annotated, Any

import pandas as pd
import typer

from walkforward.config import SystemConfig, load_run_config, load_system_config
from walkforward.data import service
from walkforward.data.corporate_actions import CacheMissError
from walkforward.research.evaluator import EvaluatorError, evaluate
from walkforward.research.phases import format_report, load_run, phase_average
from walkforward.research.registry import Registry
from walkforward.research.runner import Evaluation, Experiment, load_inputs, reproduce, resolve
from walkforward.research.splits import HoldoutError

_USER_ERRORS = (CacheMissError, EvaluatorError, HoldoutError, FileNotFoundError, KeyError, ValueError)

ConfigArg = Annotated[
    Path, typer.Option("--config", "-c", help="Strategy config (configs/strategies/*.yaml).")
]
HoldoutOpt = Annotated[
    bool,
    typer.Option(
        "--include-holdout", help="Human only: let the run reach into the holdout (flagged in the registry)."
    ),
]
NoReportOpt = Annotated[bool, typer.Option("--no-report", help="Skip the HTML report.")]
AuthorOpt = Annotated[str | None, typer.Option(help="Who ran it (default: $WF_AUTHOR or 'human').")]


def _today() -> date:
    return datetime.now(UTC).date()


def _system() -> SystemConfig:
    return load_system_config()


def _data(system: SystemConfig) -> service.DataContext:
    return service.open_data(system, None, offline=True)


def _author(value: str | None) -> str:
    return value or os.environ.get("WF_AUTHOR", "human")


def _guard(action: Callable[[], None]) -> None:
    try:
        action()
    except _USER_ERRORS as exc:
        message = exc.args[0] if isinstance(exc, KeyError) and exc.args else exc
        typer.echo(f"error: {message}", err=True)
        raise typer.Exit(1) from exc


def _f(value: Any, spec: str) -> str:
    try:
        x = float(value)
    except (TypeError, ValueError):
        return "n/a"
    return format(x, spec) if math.isfinite(x) else "n/a"


def summary_text(ev: Evaluation) -> str:
    """A compact plain-text summary of one evaluation."""
    m, b = ev.metrics, ev.benchmark
    rec = ev.record
    lines = [
        f"run {rec.run_id}  {rec.name} ({rec.strategy}, {rec.kind})  {m.start}..{m.end}"
        + ("  [HOLDOUT]" if rec.holdout else ""),
        f"{'':16}{'strategy':>12}{'SPY':>12}",
        f"{'total return':16}{_f(m.total_return, '+.1%'):>12}{_f(b.total_return, '+.1%'):>12}",
        f"{'CAGR':16}{_f(m.cagr, '+.1%'):>12}{_f(b.cagr, '+.1%'):>12}",
        f"{'Sharpe':16}{_f(m.sharpe, '.2f'):>12}{_f(b.sharpe, '.2f'):>12}",
        f"{'max drawdown':16}{_f(m.max_drawdown, '.1%'):>12}{_f(b.max_drawdown, '.1%'):>12}",
        f"{'trades':16}{m.trades:>12,}{b.trades:>12,}",
        f"{'costs paid':16}{_f(m.total_costs, ',.0f'):>12}{_f(b.total_costs, ',.0f'):>12}",
        f"deflated Sharpe {_f(ev.dsr.probability, '.3f')} ({ev.dsr.trials} trials logged)",
    ]
    verdicts = []
    for c in ev.checks:
        word = {True: "pass", False: "FAIL", None: "n/a"}[c.passed]
        verdicts.append(f"{c.name}={word}")
    lines.append("checks: " + ", ".join(verdicts))
    if rec.report_path:
        lines.append(f"report: {rec.report_path}")
    return "\n".join(lines)


def _evaluate(config: Path, include_holdout: bool, author: str | None, walk: bool, **kw: bool) -> None:
    system = _system()
    resolved = resolve(load_run_config(config), system, _today(), include_holdout)
    ctx = service.bind_universe(_data(system), resolved.run.symbols)
    try:
        inputs = load_inputs(ctx, resolved)
    finally:
        ctx.close()
    registry = Registry(system.research.registry)
    exp = Experiment(resolved, inputs, registry, author=_author(author))
    ev = exp.walk_forward(**kw) if walk else exp.backtest(**kw)
    registry.export_csv(system.research.registry.parent / "runs.csv")
    typer.echo(summary_text(ev))


def backtest(
    config: ConfigArg,
    include_holdout: HoldoutOpt = False,
    fast: Annotated[bool, typer.Option("--fast", help="Skip the robustness reruns and statistics.")] = False,
    no_report: NoReportOpt = False,
    author: AuthorOpt = None,
) -> None:
    """Backtest a strategy config with benchmark, robustness checks and an HTML report."""
    _guard(
        lambda: _evaluate(config, include_holdout, author, False, robustness=not fast, report=not no_report)
    )


def run(
    config: ConfigArg,
    include_holdout: HoldoutOpt = False,
    no_report: NoReportOpt = False,
    author: AuthorOpt = None,
) -> None:
    """Walk-forward analysis: choose parameters per training window, stitch the test windows."""
    _guard(lambda: _evaluate(config, include_holdout, author, True, report=not no_report))


def leaderboard_text(board: pd.DataFrame, limit: int) -> str:
    if board.empty:
        return "no runs yet: try `wf backtest --config configs/strategies/rsi2.yaml`"
    lines = [
        f"{'name':24}{'kind':>14}{'Sharpe':>8}{'SPY':>8}{'return':>9}{'SPY':>9}{'maxDD':>8}"
        f"{'trades':>8}{'DSR':>7}{'checks':>8}  run"
    ]
    for r in board.head(limit).to_dict("records"):
        checks = f"{r['checks_passed']}/{r['checks_passed'] + r['checks_failed']}"
        lines.append(
            f"{str(r['name'])[:24]:24}{r['kind']:>14}"
            f"{_f(r['sharpe'], '.2f'):>8}{_f(r['spy_sharpe'], '.2f'):>8}"
            f"{_f(r['total_return'], '+.0%'):>9}{_f(r['spy_return'], '+.0%'):>9}"
            f"{_f(r['max_drawdown'], '.0%'):>8}{_f(r['trades'], ',.0f'):>8}"
            f"{_f(r['deflated_sharpe'], '.2f'):>7}{checks:>8}  {r['run_id']}"
        )
    lines.append("Latest run per config, research data only, costs on. Failures stay on the board.")
    return "\n".join(lines)


def compare(limit: Annotated[int, typer.Option(help="Rows to show.")] = 30) -> None:
    """Leaderboard: the latest run of each config, with SPY over the same period."""

    def action() -> None:
        registry = Registry(_system().research.registry)
        typer.echo(leaderboard_text(registry.leaderboard(), limit))
        typer.echo(f"trials logged: {registry.trial_count()}")

    _guard(action)


def phases_cmd(
    run_ids: Annotated[list[str], typer.Argument(help="Run IDs: one strategy at several phases.")],
) -> None:
    """Phase-averaged result: each run, their spread, and the equal-weight book of their daily returns."""

    def action() -> None:
        runs_dir = _system().research.runs_dir
        typer.echo(format_report(phase_average({r: load_run(r, runs_dir) for r in run_ids})))

    _guard(action)


def reproduce_cmd(run_id: Annotated[str, typer.Argument(help="Run ID (or a unique prefix).")]) -> None:
    """Re-create a run from its stored config and check the result is identical."""

    def action() -> None:
        system = _system()
        original = Registry(system.research.registry).get_run(run_id)
        ctx = service.bind_universe(_data(system), original.config.get("run", {}).get("symbols", "core"))
        try:
            rep = reproduce(original, ctx)
        finally:
            ctx.close()
        typer.echo(f"run {original.run_id} ({original.name}, {original.kind})")
        typer.echo(f"code: {'same commit' if rep.same_code else f'{original.git_commit} -> {rep.commit}'}")
        changed = "CHANGED since the run (vendor revision or refetch)"
        typer.echo(f"data: {'same snapshot' if rep.same_data else changed}")
        if rep.identical:
            typer.echo("result: identical (fills and equity curve match exactly)")
            return
        typer.echo("result: DIFFERENT from the recorded run", err=True)
        raise typer.Exit(1)

    _guard(action)


def evaluate_cmd(
    candidate: Annotated[
        str, typer.Option("--candidate", help="Run ID of a research run (or a unique prefix).")
    ],
) -> None:
    """Holdout evaluation: pass/fail and a few metrics, once per candidate, budgeted per month."""

    def action() -> None:
        system = _system()
        registry = Registry(system.research.registry)
        ctx = _data(system)
        try:
            result = evaluate(candidate, ctx, registry, system.evaluator, _today(), datetime.now(UTC))
        finally:
            ctx.close()
        typer.echo("\n".join(result.lines()))

    _guard(action)
