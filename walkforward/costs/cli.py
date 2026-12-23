"""`wf costs spreads|report|calibrate|breakeven` (SPEC §3.3, §15).

All offline: sampled full-market spreads (`nbbo.py`, from the nightly refresh), recorded IEX quotes,
fills from the sleeves' order databases (read-only), predictions from `experiments/models/<version>/`.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path
from typing import Annotated

import pandas as pd
import typer

from walkforward.config import SystemConfig, load_system_config
from walkforward.costs.breakeven import breakeven
from walkforward.costs.calibration import worse_than_model
from walkforward.costs.service import compare_now, summarize_recent, write_report
from walkforward.data.calendar import MarketCalendar
from walkforward.models.forward import label_cost
from walkforward.models.registry import ModelConfig

costs_app = typer.Typer(
    help="Costs from our own quotes and fills: spreads, report, comparison.",
    no_args_is_help=True,
)

MODELS_DIR = Path("experiments/models")


def _now() -> datetime:
    return datetime.now(UTC)


def _today() -> date:
    return _now().date()


def _system() -> SystemConfig:
    return load_system_config()


def _calendar() -> MarketCalendar:
    return MarketCalendar()


@costs_app.command("spreads")
def spreads_cmd(
    days: Annotated[int, typer.Option(help="Summarize sessions from the last N days.")] = 7,
) -> None:
    """Reduce recorded IEX quotes to per-session summaries (once per session; the report uses SIP samples)."""
    system = _system()
    written = summarize_recent(system, _calendar(), _now(), days)
    typer.echo(f"{len(written)} session(s) summarized into {system.cost_calibration.spreads_dir}")


@costs_app.command("report")
def report_cmd() -> None:
    """Fills, slippage by sleeve/order type/symbol, quoted spreads; writes reports/costs/<date>.md."""
    system = _system()
    summarize_recent(system, _calendar(), _now(), 7)
    path = write_report(system, _today())
    typer.echo(path.read_text(encoding="utf-8"))
    typer.echo(f"report: {path}")


@costs_app.command("calibrate")
def calibrate_cmd() -> None:
    """Compare paper fills with the cost model. It changes nothing: the broker simulates paper fills."""
    system = _system()
    today = _today()
    summarize_recent(system, _calendar(), _now(), 7)
    result = compare_now(system, today)
    path = write_report(system, today, result)
    if result is None:
        typer.echo(
            f"not enough marketable fills yet (need {system.cost_calibration.min_fills}). Report: {path}"
        )
        return
    typer.echo(
        f"{result.fills} fills of {len(result.cost_by_symbol)} symbols cost "
        f"{result.pooled_bps:+.2f} bps per side. Nothing was changed. Report: {path}"
    )
    for line in worse_than_model(result, system.costs):
        typer.echo(f"worse than the model: {line}")


@costs_app.command("breakeven")
def breakeven_cmd(
    model: Annotated[str, typer.Option("--model", help="Model version (a folder in experiments/models/).")],
    bps: Annotated[
        str, typer.Option(help="Round-trip costs to try, in bps, comma-separated.")
    ] = "1,2,3,4,6,8",
) -> None:
    """How cheap must execution be for this model? Re-prices its predictions (a diagnostic, not a trial)."""
    system = _system()
    folder = MODELS_DIR / model
    if not folder.is_dir():
        typer.echo(f"no model version {model!r} in {MODELS_DIR}", err=True)
        raise typer.Exit(1)
    config = ModelConfig.model_validate_json((folder / "config.json").read_text(encoding="utf-8"))
    predictions = pd.read_parquet(folder / "predictions.parquet")
    stamps = pd.DatetimeIndex(predictions.index.get_level_values("timestamp"))
    sessions = sorted(set(stamps.tz_convert("America/New_York").date))
    per_symbol = {s: 2 * v * 1e-4 for s, v in system.costs.half_spread_by_symbol.items()}
    points = breakeven(
        predictions, config.trades, label_cost(folder, system), [float(b) for b in bps.split(",")],
        sessions, system.research.periods_per_year, per_symbol or None,
    )  # fmt: skip
    typer.echo(f"{model}: round-trip cost -> out-of-sample result ({len(sessions)} sessions)")
    for p in points:
        typer.echo(p.line())
