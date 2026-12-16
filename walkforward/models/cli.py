"""Model commands: `wf features build|list|ablate`, `wf train`, `wf market` (SPEC §6, §15).

Everything here reads the local cache and feature store (offline) and stays inside the research
period: datasets are built up to the research cutoff (today - 6 months), never into the holdout.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Annotated

import typer

from walkforward.config import SystemConfig, load_system_config
from walkforward.data import service
from walkforward.data.corporate_actions import CacheMissError
from walkforward.features.ablation import ablate, journal
from walkforward.features.base import Family
from walkforward.features.market import market_state
from walkforward.features.registry import describe, load_feature_set
from walkforward.features.store import DatasetBuilder, FeatureStore
from walkforward.models.registry import load_model_config
from walkforward.models.train import Trainer
from walkforward.research.registry import Registry
from walkforward.research.splits import research_cutoff

features_app = typer.Typer(help="Feature store and ablation.", no_args_is_help=True)

_USER_ERRORS = (CacheMissError, FileNotFoundError, KeyError, ValueError)

SetOpt = Annotated[str, typer.Option("--set", help="Feature set: a name in configs/features/ or a path.")]
ConfigOpt = Annotated[Path, typer.Option("--config", "-c", help="Model config (configs/models/*.yaml).")]


def _today() -> date:
    return datetime.now(UTC).date()


def _system() -> SystemConfig:
    return load_system_config()


def _context(system: SystemConfig) -> service.DataContext:
    return service.open_data(system, None, offline=True)


def _set_path(name: str) -> Path:
    path = Path(name)
    return path if path.suffix in (".yaml", ".yml") else Path("configs/features") / f"{name}.yaml"


@contextmanager
def _session() -> Iterator[tuple[SystemConfig, service.DataContext]]:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    system = _system()
    ctx = _context(system)
    try:
        yield system, ctx
    except _USER_ERRORS as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(1) from exc
    finally:
        ctx.close()


def _trainer(system: SystemConfig, ctx: service.DataContext) -> Trainer:
    return Trainer(system, ctx, Registry(system.research.registry), today=_today(), log=typer.echo)


@features_app.command("build")
def build(
    feature_set: SetOpt,
    rebuild: Annotated[bool, typer.Option(help="Recompute symbols already in the store.")] = False,
) -> None:
    """Build a feature set's dataset up to the research cutoff (resumable)."""
    with _session() as (system, ctx):
        fset = load_feature_set(_set_path(feature_set))
        end = research_cutoff(_today(), system.evaluator.research_cutoff_months)
        builder = DatasetBuilder(
            ctx, system, fset, FeatureStore(system.data.root / "features"), end=end, log=typer.echo
        )
        typer.echo(builder.build(rebuild=rebuild).line())


@features_app.command("list")
def list_features(feature_set: SetOpt) -> None:
    """The set's features with their registry metadata."""
    with _session():
        fset = load_feature_set(_set_path(feature_set))
        for row in describe(fset.features):
            typer.echo(f"{row['name']:<20} {row['family']:<18} {row['lookback']:<8} {row['doc']}")
        typer.echo(f"{len(fset.features)} features, hash {fset.hash[:12]}")


@features_app.command("ablate")
def ablate_family(
    family: Annotated[
        list[str],
        typer.Option("--family", help="Family letter (A-N) or name, e.g. trend; repeat for several."),
    ],
    config: ConfigOpt,
) -> None:
    """Does a family help out of sample? Trains with and without it; verdict journaled (SPEC §6.2).

    Several `--family` options share one base run (trained once, counted once in the registry).
    """
    with _session() as (system, ctx):
        families = [_family(f) for f in family]
        cfg = load_model_config(config)
        trainer = _trainer(system, ctx)
        base = trainer.train(cfg)
        for fam in families:
            result = ablate(trainer, cfg, fam, base)
            typer.echo(result.line())
            journal(f"ablation ({config.name}): {result.line()}")


def _family(value: str) -> Family:
    key = value.strip()
    for f in Family:
        if key.upper() == f.value or key.lower() == f.name.lower():
            return f
    raise ValueError(f"unknown family {value!r}: use a letter A-N or a name like trend")


def train(
    config: ConfigOpt,
    model: Annotated[
        str | None, typer.Option(help="Expected model name (checked against the config).")
    ] = None,
) -> None:
    """Walk-forward train a model, evaluate it out of sample, record it in the registry."""
    with _session() as (system, ctx):
        cfg = load_model_config(config)
        if model is not None and model not in (cfg.name, cfg.model):
            raise ValueError(f"--model {model!r} doesn't match the config ({cfg.name}, {cfg.model})")
        run = _trainer(system, ctx).train(cfg)
        typer.echo(run.summary())


def market(
    on: Annotated[str | None, typer.Option("--date", help="Session (default: latest cached).")] = None,
) -> None:
    """Current market state: trend, volatility, breadth, dispersion, correlation, sectors."""
    with _session() as (system, ctx):
        day = date.fromisoformat(on) if on else ctx.calendar.previous_session(_today())
        for line in market_state(ctx, day, list(system.universe.core)).lines():
            typer.echo(line)
