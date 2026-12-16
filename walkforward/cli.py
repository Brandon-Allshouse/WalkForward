"""The `wf` command line (SPEC §15).

Commands that belong to later milestones are registered now so the CLI's shape
is fixed early; until built, they exit with code 2 and say which milestone
delivers them.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Annotated

import typer

from walkforward import __version__
from walkforward.config import config_hash, load_system_config
from walkforward.data.cli import data_app, fetch, universe_app
from walkforward.live.cli import alerts_app, collect, paper_app
from walkforward.research import cli as research_cli

NOT_IMPLEMENTED_EXIT = 2

app = typer.Typer(name="wf", help="walkforward: short-term trading research system.", no_args_is_help=True)
features_app = typer.Typer(help="Feature store and ablation.", no_args_is_help=True)
review_app = typer.Typer(help="Deterministic reviews (no LLM).", no_args_is_help=True)
agent_app = typer.Typer(help="Budget-gated research agent.", no_args_is_help=True)
live_app = typer.Typer(help="Live trading readiness and control (human only).", no_args_is_help=True)
tax_app = typer.Typer(help="Tax ledger export.", no_args_is_help=True)
config_app = typer.Typer(help="Configuration.", no_args_is_help=True)
for _name, _sub in (
    ("features", features_app),
    ("review", review_app),
    ("agent", agent_app),
    ("live", live_app),
    ("tax", tax_app),
    ("config", config_app),
    ("data", data_app),
    ("universe", universe_app),
    ("paper", paper_app),
    ("alerts", alerts_app),
):
    app.add_typer(_sub, name=_name)
app.command("fetch")(fetch)
app.command("backtest")(research_cli.backtest)
app.command("run")(research_cli.run)
app.command("compare")(research_cli.compare)
app.command("reproduce")(research_cli.reproduce_cmd)


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"wf {__version__}")
        raise typer.Exit()


@app.callback()
def _root(
    version: Annotated[
        bool,
        typer.Option("--version", callback=_version_callback, is_eager=True, help="Show the version."),
    ] = False,
) -> None:
    """walkforward: short-term trading research system."""


@config_app.command("check")
def config_check(
    path: Annotated[Path, typer.Option(help="System config to validate.")] = Path("configs/system.yaml"),
) -> None:
    """Validate the system config and print its hash."""
    try:
        cfg = load_system_config(path)
    except (OSError, ValueError) as exc:  # pydantic.ValidationError is a ValueError
        typer.echo(f"invalid config {path}: {exc}", err=True)
        raise typer.Exit(1) from exc
    typer.echo(f"ok {path} sha256={config_hash(cfg)[:12]} core={len(cfg.universe.core)} symbols")


app.command("collect")(collect)

# (typer app, command name, milestone that implements it, help text)
_STUBS: list[tuple[typer.Typer, str, int, str]] = [
    (features_app, "build", 5, "Build a feature set."),
    (features_app, "ablate", 5, "Test whether a feature family helps out of sample."),
    (app, "market", 5, "Print the current market state report."),
    (app, "train", 5, "Train a model."),
    (app, "evaluate", 6, "Submit a candidate to the holdout evaluator (budgeted)."),
    (app, "promote", 6, "Show promotion gate status."),
    (review_app, "daily", 7, "Deterministic daily review."),
    (agent_app, "run", 7, "Run a budget-gated research session."),
    (agent_app, "budget", 7, "Show this month's agent spend vs cap."),
    (live_app, "readiness", 9, "Go-live gate report (advisory)."),
    (live_app, "approve", 10, "Approve a version for live trading (human, interactive)."),
    (live_app, "status", 9, "Live status."),
    (live_app, "halt", 9, "Halt live trading."),
    (live_app, "flatten", 9, "Flatten all live positions."),
    (tax_app, "export", 9, "Export the per-trade tax ledger."),
]


def _make_stub(name: str, milestone: int, help_text: str) -> Callable[..., None]:
    def stub(
        args: Annotated[list[str] | None, typer.Argument(hidden=True)] = None,
    ) -> None:
        typer.echo(f"wf {name}: not implemented yet (milestone {milestone})", err=True)
        raise typer.Exit(NOT_IMPLEMENTED_EXIT)

    stub.__doc__ = f"{help_text} [milestone {milestone}]"
    return stub


for _parent, _cmd, _milestone, _help in _STUBS:
    _parent.command(
        _cmd,
        context_settings={"allow_extra_args": True, "ignore_unknown_options": True},
    )(_make_stub(_cmd, _milestone, _help))


def main() -> None:
    """Console-script entry point."""
    app()
