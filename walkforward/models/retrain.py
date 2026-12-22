"""The deterministic retrainer (SPEC §17 milestone 6): same model config and seed, newer data.

As the research cutoff moves forward (today minus `research_cutoff_months`), a model trained last month
has fallen behind. Retraining: (1) fetch what the cache lacks for the feature set's symbols up to the new
cutoff, (2) rebuild the feature store to the new cutoff if its manifest ends earlier, (3) train the
config walk-forward exactly as `wf train` does: a new, counted model version in the registry. Nothing uses
the new version by itself: `configs/` name the version they trade, and changing it is a decision.

The model that is saved comes from the last walk-forward window, and windows advance by `test_months`. While
the last training window is still that of the newest version, retraining would fit the same model again and
only add trials to the registry, so it is skipped.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from walkforward.config import SystemConfig
from walkforward.data.bars import Timeframe
from walkforward.data.service import DataContext
from walkforward.features.registry import load_feature_set
from walkforward.features.store import DatasetBuilder, FeatureStore
from walkforward.models.registry import LATEST, ModelConfig, load_model_config, resolve_version
from walkforward.models.train import Trainer, TrainingRun
from walkforward.research.splits import research_cutoff, walk_forward_windows


@dataclass(frozen=True)
class Retrained:
    config: Path
    rebuilt: bool
    run: TrainingRun | None  # None: skipped, `kept` is still the model a retraining would give
    kept: str = ""

    def line(self) -> str:
        if self.run is None:
            return f"{self.config.stem}: not retrained, {self.kept} already has the newest training window"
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


def current_version(trainer: Trainer, config: ModelConfig, feature_hash: str, start: date, end: date) -> str:
    """The newest version, if it has this config, these features and the training window that data up to `end`
    would give; else an empty string."""
    try:
        version = resolve_version(trainer.models_dir, LATEST + config.name)
        folder = trainer.models_dir / version
        before = ModelConfig.model_validate_json((folder / "config.json").read_text(encoding="utf-8"))
        summary = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return ""
    wf = config.walk_forward
    windows = walk_forward_windows(start, end, wf.train_months, wf.test_months)
    if not windows or not summary["windows"]:
        return ""
    old, new = summary["windows"][-1], windows[-1]
    same = (
        before.content_hash() == config.content_hash()
        and summary["feature_set_hash"] == feature_hash
        and [old["train_start"], old["train_end"]] == [str(new.train_start), str(new.train_end)]
    )
    return version if same else ""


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
    start = config.start or fset.config.start
    if kept := current_version(trainer, config, fset.hash, start, min(config.end or cutoff, cutoff)):
        return Retrained(config_path, False, None, kept)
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
