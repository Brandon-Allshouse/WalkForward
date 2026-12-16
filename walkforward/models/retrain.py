"""The deterministic retrainer (SPEC §17 milestone 6): same model config and seed, newer data.

As the research cutoff moves forward (today minus `research_cutoff_months`), a model trained last month
has fallen behind. Retraining: (1) fetch what the cache lacks for the feature set's symbols up to the new
cutoff, (2) rebuild the feature store to the new cutoff if its manifest ends earlier, (3) train the
config walk-forward exactly as `wf train` does: a new, counted model version in the registry. Model
shadows that follow `latest:<name>` pick the new version up as the challenger; it never becomes the
champion directly (promotion still has to be earned on forward data).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from walkforward.config import SystemConfig
from walkforward.data.bars import Timeframe
from walkforward.data.service import DataContext
from walkforward.features.registry import load_feature_set
from walkforward.features.store import DatasetBuilder, FeatureStore
from walkforward.models.registry import load_model_config
from walkforward.models.train import Trainer, TrainingRun
from walkforward.research.splits import research_cutoff


@dataclass(frozen=True)
class Retrained:
    config: Path
    rebuilt: bool
    run: TrainingRun

    def line(self) -> str:
        how = "rebuilt features, " if self.rebuilt else ""
        ev = self.run.evaluation
        return (
            f"{self.run.config.name}: {how}new version {self.run.version} "
            f"(IC {ev.ic_mean:+.4f}, Sharpe {ev.sharpe[1.0]:.2f} at 1x costs)"
        )


def store_end(store: FeatureStore, config_path: Path) -> date | None:
    fset = load_feature_set(load_model_config(config_path).feature_set)
    try:
        return date.fromisoformat(str(store.manifest(fset)["end"]))
    except FileNotFoundError:
        return None


def retrain(
    ctx: DataContext,
    system: SystemConfig,
    trainer: Trainer,
    config_path: Path,
    today: date,
    *,
    log: Callable[[str], None] = lambda _: None,
) -> Retrained:
    config = load_model_config(config_path)
    fset = load_feature_set(config.feature_set)
    store = FeatureStore(system.data.root / "features")
    cutoff = research_cutoff(today, system.evaluator.research_cutoff_months)
    end = store_end(store, config_path)
    rebuilt = False
    if end is None or end < cutoff:
        builder = DatasetBuilder(ctx, system, fset, store, end=cutoff, log=log)
        symbols = builder.symbols()
        first = end or fset.config.start
        if builder.timeframe is not Timeframe.DAY1:
            ctx.cache.get_bars(symbols, first, cutoff, Timeframe.MIN1, feed=fset.config.feed)
        ctx.cache.get_bars(symbols, first, cutoff, Timeframe.DAY1, feed=fset.config.feed)
        ctx.actions.ensure(symbols, first, cutoff)
        log(builder.build(rebuild=True).line())
        rebuilt = True
    return Retrained(config_path, rebuilt, trainer.train(config))
