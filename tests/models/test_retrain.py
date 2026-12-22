"""The deterministic retrainer: rebuild when the store is behind the cutoff, train a new version."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import yaml

from tests.models.test_train import REPO, TODAY, config, fake_ctx, store_panel, write_set
from walkforward.config import load_system_config
from walkforward.data.bars import Timeframe
from walkforward.features.registry import load_feature_set
from walkforward.models import retrain as retrain_mod
from walkforward.models.registry import load_model_config
from walkforward.models.retrain import Retrained, current_version, retrain, store_end
from walkforward.models.train import Trainer
from walkforward.research.registry import Registry


@pytest.fixture
def trainer(tmp_path: Path) -> Trainer:
    system = load_system_config(REPO / "configs" / "system.yaml")
    system = system.model_copy(update={"data": system.data.model_copy(update={"root": tmp_path / "data"})})
    return Trainer(
        system, fake_ctx(), Registry(tmp_path / "registry.db"), today=TODAY,  # type: ignore[arg-type]
        models_dir=tmp_path / "models", reports_dir=tmp_path / "reports", commit="abc",
    )  # fmt: skip


def model_yaml(tmp_path: Path, set_path: Path) -> Path:
    path = tmp_path / "m.yaml"
    cfg = config(set_path)
    path.write_text(yaml.safe_dump(cfg.model_dump(mode="json")), encoding="utf-8")
    return path


def ctx() -> SimpleNamespace:
    calls: list[Any] = []
    cache = SimpleNamespace(
        get_bars=lambda symbols, start, end, tf, **k: calls.append(("bars", tf, start, end))
    )
    actions = SimpleNamespace(ensure=lambda symbols, start, end: calls.append(("actions", start, end)))
    return SimpleNamespace(cache=cache, actions=actions, calls=calls)


def test_current_store_just_trains(trainer: Trainer, tmp_path: Path) -> None:
    set_path = write_set(tmp_path)
    store_panel(tmp_path, set_path)  # manifest ends 2022-12-30
    path = model_yaml(tmp_path, set_path)
    assert store_end(trainer.store, path) == date(2022, 12, 30)
    c = ctx()
    out = retrain(c, trainer.system, trainer, path, date(2023, 6, 29))  # type: ignore[arg-type]  # cutoff 2022-12-29
    assert isinstance(out, Retrained)
    assert not out.rebuilt
    assert c.calls == []
    assert out.run is not None
    assert out.run.version in out.line()
    assert "new version" in out.line()


def test_store_behind_the_cutoff_is_refreshed_and_rebuilt(
    trainer: Trainer,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    set_path = write_set(tmp_path)
    store_panel(tmp_path, set_path)
    path = model_yaml(tmp_path, set_path)
    built: list[date] = []

    class Builder:
        timeframe = Timeframe.MIN1

        def __init__(
            self, ctx: object, system: object, fset: object, store: object, *, end: date, log: Any
        ) -> None:
            self.end = end

        def symbols(self) -> list[str]:
            return ["AAA"]

        def build(self, *, rebuild: bool) -> SimpleNamespace:
            assert rebuild
            built.append(self.end)
            return SimpleNamespace(line=lambda: "built")

    monkeypatch.setattr(retrain_mod, "DatasetBuilder", Builder)
    c = ctx()
    out = retrain(c, trainer.system, trainer, path, date(2023, 7, 15))  # type: ignore[arg-type]  # cutoff 2023-01-15
    assert out.rebuilt
    assert built == [date(2023, 1, 15)]
    kinds = [call[0:2] for call in c.calls]
    assert kinds == [("bars", Timeframe.MIN1), ("bars", Timeframe.DAY1), ("actions", date(2022, 12, 30))]
    assert "rebuilt features" in out.line()


def test_missing_store(trainer: Trainer, tmp_path: Path) -> None:
    set_path = write_set(tmp_path)
    assert store_end(trainer.store, model_yaml(tmp_path, set_path)) is None


def test_the_same_training_window_is_not_trained_twice(trainer: Trainer, tmp_path: Path) -> None:
    set_path = write_set(tmp_path)
    store_panel(tmp_path, set_path)
    path, c = model_yaml(tmp_path, set_path), ctx()
    first = retrain(c, trainer.system, trainer, path, date(2023, 6, 29))  # type: ignore[arg-type]
    assert first.run is not None
    trials = trainer.registry.trial_count()
    again = retrain(c, trainer.system, trainer, path, date(2023, 6, 30))  # type: ignore[arg-type]
    assert again.run is None
    assert again.kept == first.run.version
    assert "not retrained" in again.line()
    assert trainer.registry.trial_count() == trials
    other = load_model_config(path).model_copy(update={"seed": 99})  # another config: trained
    fset = load_feature_set(other.feature_set)
    assert current_version(trainer, other, fset.hash, date(2022, 1, 1), date(2022, 12, 30)) == ""
    late = date(2030, 1, 1)  # years later the window has moved
    assert current_version(trainer, load_model_config(path), fset.hash, date(2022, 1, 1), late) == ""
    assert current_version(trainer, load_model_config(path), fset.hash, late, late) == ""  # no window at all
