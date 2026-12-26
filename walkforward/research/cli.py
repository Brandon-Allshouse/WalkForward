"""Research commands: `wf backtest`, `wf run`, `wf compare`, `wf reproduce`, `wf study` (SPEC §15).

They print compact summaries (the agent reads these, so they stay short) and write the full
detail to the HTML report and the registry. Everything runs offline from the local cache.
"""

from __future__ import annotations

import math
import os
import re
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Annotated, Any

import pandas as pd
import typer
import yaml

from walkforward.config import (
    LOW_COSTS_HINT,
    TRADING_MAX_HOLDING_DAYS,
    RunConfig,
    SystemConfig,
    config_hash,
    load_run_config,
    load_system_config,
    low_costs,
)
from walkforward.data import service
from walkforward.data.container import in_container, refuse_shared_folder
from walkforward.data.corporate_actions import CacheMissError
from walkforward.research.evaluator import EvaluatorError, evaluate
from walkforward.research.phases import format_report, load_run, phase_average
from walkforward.research.registry import CALENDAR, CASH, NOT_ALLOWED, MainTest, Registry
from walkforward.research.runner import (
    LONG_HOLD_NOTE,
    LOW_COSTS_NOTE,
    NO_LONG_MAIN_TEST,
    NO_LONG_WALK_FORWARD,
    Evaluation,
    Experiment,
    bill_returns,
    bond_returns,
    committed,
    load_inputs,
    reproduce,
    research_workers,
    resolve,
    stale_notes,
)
from walkforward.research.splits import HoldoutError, research_cutoff

LOOK_OUTSIDE = (
    "a look from outside the containers could damage the registry they share. No look used. Call it in a "
    "container: `docker compose run --rm cli evaluate --candidate <run>`. Only if it needs a line signed by "
    "the owner, which counts nowhere else: stop all services first (runbook, `the ... service is using`)"
)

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
WorkersOpt = Annotated[
    int | None,
    typer.Option(help="Processes to use (default: $WF_RESEARCH_WORKERS or 1). Results don't change."),
]
AuthorOpt = Annotated[str | None, typer.Option(help="Who ran it (default: $WF_AUTHOR or 'human').")]


WORKERS_VARIABLE = "WF_RESEARCH_WORKERS"

StudyArg = Annotated[str, typer.Argument(help="The journal entry's file name without .md.")]

study_app = typer.Typer(
    help="Main tests: register one before it runs, the year's points.", no_args_is_help=True
)
JOURNAL = Path("docs/research_journal")


def _today() -> date:
    return datetime.now(UTC).date()


def _system() -> SystemConfig:
    return load_system_config()


def _data(system: SystemConfig) -> service.DataContext:
    return service.open_data(system, None, offline=True)


def _author(value: str | None) -> str:
    return value or os.environ.get("WF_AUTHOR", "human")


def _workers(value: int | None) -> int:
    """`--workers`, else $WF_RESEARCH_WORKERS, else 1. Only `wf run` reads the variable: a script passes
    `Experiment(..., workers=N)` itself, because it needs a `__main__` guard to do so."""
    text = os.environ.get(WORKERS_VARIABLE, "").strip()
    if value is None and text and not text.isdecimal():
        raise ValueError(f"{WORKERS_VARIABLE} must be a whole number, not {text!r}")
    return research_workers(value if value is not None else int(text or 1))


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
        f"deflated Sharpe {_f(ev.dsr.probability, '.3f')} ({ev.dsr.trials} trials logged; information only)",
    ]
    lines.extend(note for note in ev.notes if note.startswith(LONG_HOLD_NOTE))
    verdicts = []
    for c in ev.checks:
        word = {True: "pass", False: "FAIL", None: "n/a"}[c.passed]
        verdicts.append(f"{c.name}={word}")
    lines.append("checks: " + ", ".join(verdicts))
    lines.append(ev.main_test.line() if ev.main_test else "main test: none (exploration: never a pass)")
    lines.extend(f"warning: {note}" for note in stale_notes(ev.notes))
    lines.extend(f"warning: {note}" for note in ev.notes if note.startswith(LOW_COSTS_NOTE))
    if rec.report_path:
        lines.append(f"report: {rec.report_path}")
    return "\n".join(lines)


def _refuse_low_costs(run: RunConfig, system: SystemConfig) -> None:
    """By the system's costs, so an approved cost by symbol is a floor too. Before any data is loaded."""
    if not (low := low_costs(run, system.costs)).allowed:
        raise ValueError(f"{run.name}: {low.refusal()} ({LOW_COSTS_HINT})")


def _evaluate(
    config: Path,
    include_holdout: bool,
    author: str | None,
    walk: bool,
    study: str = "",
    workers: int = 1,
    **kw: bool,
) -> None:
    system = _system()
    run_config = load_run_config(config)
    _refuse_low_costs(run_config, system)
    resolved = resolve(run_config, system, _today(), include_holdout)
    if walk:  # `Experiment` refuses both too, but only after loading the data
        resolved.run.refuse_long_hold("a walk-forward run", NO_LONG_WALK_FORWARD)
    if study:
        resolved.run.refuse_long_hold("a main test", NO_LONG_MAIN_TEST)
    ctx = service.bind_universe(_data(system), resolved.run.symbols)
    registry = Registry(system.research.registry)
    registered = registry.registration(study) if study else None
    bonds = None
    try:
        inputs = load_inputs(ctx, resolved)
        if registered is not None:
            bonds = bond_returns(ctx, registered[1], resolved.run.start, resolved.end)
    finally:
        ctx.close()
    exp = Experiment(
        resolved, inputs, registry, author=_author(author), study=study, bonds=bonds, workers=workers,
        base_costs=system.costs,
    )  # fmt: skip
    ev = exp.walk_forward(**kw) if walk else exp.backtest(**kw)
    registry.export_csv(system.research.registry.parent / "runs.csv")
    typer.echo(summary_text(ev))


def backtest(
    config: ConfigArg,
    include_holdout: HoldoutOpt = False,
    fast: Annotated[bool, typer.Option("--fast", help="Skip the robustness reruns and statistics.")] = False,
    no_report: NoReportOpt = False,
    author: AuthorOpt = None,
    study: Annotated[
        str, typer.Option("--study", help="Run it as this study's registered main test (once).")
    ] = "",
) -> None:
    """Backtest a strategy config with benchmark, robustness checks and an HTML report."""
    _guard(
        lambda: _evaluate(
            config, include_holdout, author, False, study, robustness=not fast, report=not no_report
        )
    )


def run(
    config: ConfigArg,
    include_holdout: HoldoutOpt = False,
    no_report: NoReportOpt = False,
    author: AuthorOpt = None,
    workers: WorkersOpt = None,
) -> None:
    """Walk-forward analysis: choose parameters per training window, stitch the test windows."""
    _guard(
        lambda: _evaluate(
            config, include_holdout, author, True, workers=_workers(workers), report=not no_report
        )
    )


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
            + (f"  costs {r['low_costs']}" if r["low_costs"] else "")
        )
    refused = board[board["low_costs"].str.startswith(NOT_ALLOWED)]
    if len(refused):
        one = len(refused) == 1
        lines.append(
            f"{len(refused)} {'run' if one else 'runs'} paid less than the cost rules allow and "
            f"{'ranks' if one else 'rank'} last: {', '.join(refused['name'].astype(str).str[:24])}"
        )
    lines.append(
        "Latest run per config, research data only, costs on. Failures stay on the board. DSR, the deflated "
        "Sharpe, is information only; passes are in `wf study list`. A high place is not a pass, and older "
        "runs may rest on data or costs corrected since: read the study's verdict in docs/journal.md."
    )
    if "max_hold" in board and len(long := board[board["max_hold"] > TRADING_MAX_HOLDING_DAYS]):
        held = ", ".join(f"{r['name']} ({r['max_hold']})" for r in long.head(limit).to_dict("records"))
        lines.append(f"Held for more sessions than may be traded, research only: {held}")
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
        if rep.endings_left_out:
            typer.echo(
                "dead tickers: not settled, as in the run (made before that rule); a new run settles them"
            )
        if rep.identical:
            typer.echo("result: identical (fills and equity curve match exactly)")
            return
        typer.echo(
            f"result: DIFFERENT from the recorded run (recorded with commit {original.git_commit}, "
            f"repeated with {rep.commit})",
            err=True,
        )
        if rep.cash_in_lieu:
            typer.echo(
                "first difference in the fills: `cash_in_lieu`. The engine now pays cash for the fraction of "
                "a share that a split leaves (since 2026-12-24); the recorded run didn't",
                err=True,
            )
        if rep.no_stored_fills:
            typer.echo("the stored fills aren't here, so the reason can't be named", err=True)
        raise typer.Exit(1)

    _guard(action)


def evaluate_cmd(
    candidate: Annotated[
        str, typer.Option("--candidate", help="Run ID of a research run (or a unique prefix).")
    ],
    not_the_same_idea: Annotated[
        list[str] | None,
        typer.Option(
            "--not-the-same-idea",
            help="Full run ID of a listed look at another family that you judged to be another idea. "
            "Once for each look in the list.",
        ),
    ] = None,
) -> None:
    """Holdout evaluation: pass/fail and a few metrics, budgeted per month. Once per idea: refused
    if a strategy of the same family had a look, whatever changed; only the owner can allow it (SPEC 9.4).
    If other families had looks, it first stops with their list and uses no look, until each is named."""

    def action() -> None:
        system = _system()
        if not in_container():  # before the registry is opened
            refuse_shared_folder(system.research.registry.parent, danger=LOOK_OUTSIDE)
        registry = Registry(system.research.registry)
        ctx = _data(system)
        try:
            now = datetime.now(UTC)
            result = evaluate(
                candidate, ctx, registry, system.evaluator, _today(), now, typer.echo, not_the_same_idea or ()
            )
        finally:
            ctx.close()
        typer.echo("\n".join(result.lines()))

    _guard(action)


# ---------------------------------------------------------------- studies and their main tests (§7.2)
def declared(entry: str, path: Path) -> MainTest:
    """The entry's one ```yaml block with a `main_test` key."""
    blocks = [yaml.safe_load(b) for b in re.findall(r"^```yaml\n(.*?)^```", entry, re.MULTILINE | re.DOTALL)]
    found = [b["main_test"] for b in blocks if isinstance(b, dict) and "main_test" in b]
    if len(found) != 1:
        raise ValueError(f"{path.as_posix()} declares {len(found)} main tests: one `main_test` block needed")
    return MainTest.model_validate(found[0])


@study_app.command("register")
def study_register(study: StudyArg, author: AuthorOpt = None) -> None:
    """Register and pay for the main test that the study's committed journal entry declares. Final.

    The run's returns must be marked to market every day, never a trade's whole return on every day it is
    held. `capped_gain` is required; if true (short options or volatility, carry), so is `largest_loss`:
    the largest plausible loss (not the largest seen) with everything open at once, as a share of the account.
    The benchmark is SPY, or `cash` for a strategy without market exposure; then `risk_premium` is required:
    the premium its trades naturally earn, such as bonds or sold volatility. Bill interest is taken
    off and exposure to SPY and TLT removed, and the strategy must beat always holding its own average
    positions: a rule that just holds a fund can't pass."""

    def action() -> None:
        system, who = _system(), _author(author)
        if who != "human":
            raise ValueError("only a person's study may spend points")
        path = JOURNAL / f"{study}.md"
        text, commit = committed(path)
        main = declared(text, path)
        cutoff = research_cutoff(_today(), system.evaluator.research_cutoff_months)
        if main.end > cutoff:
            raise ValueError(f"the sample ends on {main.end}, after the research cutoff {cutoff}")
        digest = ""
        if main.config is not None:
            if committed(main.config)[0] != main.config.read_text(encoding="utf-8"):
                raise ValueError(f"{main.config.as_posix()} has changes that aren't committed")
            run = load_run_config(main.config)
            _refuse_low_costs(run, system)
            if (run.name, run.start, run.end) != (main.name, main.start, main.end):
                raise ValueError("the config's name, start and end must be the main test's")
            if main.benchmark not in (system.research.benchmark, CASH):
                raise ValueError(f"`wf backtest` tests against {system.research.benchmark} or {CASH}")
            run.refuse_long_hold("a main test", NO_LONG_MAIN_TEST)
            digest = config_hash(run)
            # before the points are spent: are there bond returns and bill yields for every session?
            ctx = _data(system)
            try:
                bond_returns(ctx, system.study_budget, main.start, main.end)
            finally:
                ctx.close()
            if main.benchmark == CASH:
                bill_returns(system.study_budget, CALENDAR, main.start, main.end)
        left = Registry(system.research.registry).register_study(
            study, main, system.study_budget, commit=commit, author=who, config_hash=digest
        )
        alpha = main.points * system.study_budget.point_probability
        typer.echo(
            f"{study}: main test {main.name} registered for {main.points} points; it needs p <= {alpha:.4f} "
            f"and {', '.join(main.bars)}. {left} points left this year."
        )

    _guard(action)


@study_app.command("list")
def study_list() -> None:
    """Points left this year, and every registered main test with its verdict."""

    def action() -> None:
        system = _system()
        registry, year = Registry(system.research.registry), datetime.now(UTC).year
        budget = system.study_budget
        spent = registry.points_spent(year)
        typer.echo(f"{year}: {spent} of {budget.points_per_year} points spent (tests from {budget.start} on)")
        for r in registry.studies().to_dict("records"):
            typer.echo(
                f"{r['study']}  {r['main_test']} vs {r['benchmark']}  {r['points']} points  "
                f"p {_f(r['p_value'], '.5f')} of {r['alpha']:.4f}  {r['verdict']}"
                + (f" ({r['reasons']})" if r["reasons"] else "")
            )

    _guard(action)
