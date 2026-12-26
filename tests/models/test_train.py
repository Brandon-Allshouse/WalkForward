"""Training runs end to end on a synthetic store: evaluation, artifacts, registry, report."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pandas as pd
import pytest
import yaml

from tests.models.conftest import CAL, panel
from walkforward.config import load_system_config
from walkforward.data.bars import daily_timestamp
from walkforward.features import check
from walkforward.features.registry import load_feature_set
from walkforward.features.store import FeatureStore
from walkforward.models.registry import ModelConfig
from walkforward.models.train import Trainer, compound, trade_cost
from walkforward.research.registry import Registry

REPO = Path(__file__).resolve().parents[2]
TODAY = date(2023, 7, 1)  # research cutoff 2023-01-01: the panel (2021-2022) is inside it


def write_set(tmp_path: Path) -> Path:
    path = tmp_path / "fs.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "name": "fs",
                "kind": "intraday",
                "start": "2021-01-04",
                "features": ["ret_15m", "rv_30m", "gap"],
            }
        )
    )
    return path


def store_panel(tmp_path: Path, set_path: Path) -> FeatureStore:
    fset = load_feature_set(set_path)
    st = FeatureStore(tmp_path / "data" / "features")
    p = (
        panel()
        .rename(columns={"f_good": "ret_15m", "f_noise": "rv_30m", "f_sparse": "gap"})
        .drop(columns="f_twin")
    )
    st.dir(fset).mkdir(parents=True)
    p.to_parquet(st.panel_path(fset))
    manifest = {"label_cost": 0.0008, "end": "2022-12-30", "data_hash": "d" * 64}
    (st.dir(fset) / "manifest.json").write_text(json.dumps(manifest))
    return st


def fake_ctx() -> SimpleNamespace:
    def get_bars(symbols: list[str], start: date, end: date, *a: Any, **k: Any) -> pd.DataFrame:
        days = CAL.sessions(start, end)
        closes = 100 * np.cumprod(1 + np.random.default_rng(1).normal(0.0005, 0.01, len(days)))
        idx = pd.MultiIndex.from_arrays(
            [[daily_timestamp(d) for d in days], ["SPY"] * len(days)], names=["timestamp", "symbol"]
        )
        return pd.DataFrame({"close": closes}, index=idx)

    return SimpleNamespace(calendar=CAL, cache=SimpleNamespace(get_bars=get_bars), actions=None)


@pytest.fixture
def trainer(tmp_path: Path) -> Trainer:
    system = load_system_config(REPO / "configs" / "system.yaml")
    system = system.model_copy(update={"data": system.data.model_copy(update={"root": tmp_path / "data"})})
    return Trainer(
        system, fake_ctx(), Registry(tmp_path / "registry.db"), today=TODAY,  # type: ignore[arg-type]
        models_dir=tmp_path / "models", reports_dir=tmp_path / "reports", commit="abc",
    )  # fmt: skip


def config(set_path: Path, **kw: object) -> ModelConfig:
    base = {"name": "m", "feature_set": str(set_path), "label": "60m", "model": "ridge", "params": {"alpha": 1.0},
            "walk_forward": {"train_months": 6, "test_months": 6}}  # fmt: skip
    return ModelConfig.model_validate({**base, **kw})


def test_train_end_to_end(trainer: Trainer, tmp_path: Path) -> None:
    set_path = write_set(tmp_path)
    store_panel(tmp_path, set_path)
    run = trainer.train(config(set_path))
    ev = run.evaluation
    assert ev.ic_mean > 0.2
    assert ev.trades > 100
    assert ev.sharpe[1.0] > ev.sharpe[2.0]  # costs always hurt
    assert ev.days == len(CAL.sessions(date(2021, 7, 4), date(2022, 12, 30)))
    assert np.isfinite(ev.spy_sharpe)
    for name in ("model.pkl", "predictions.parquet", "trades.parquet", "daily_returns.csv", "summary.json"):
        assert (run.folder / name).exists(), name
    used = run.fset.names
    assert (run.folder / check.FILE).exists()
    assert check.problem(run.folder, None, run.fset, used) == ""  # what the live strategy will compare
    report = run.report.read_text(encoding="utf-8")
    assert "Clustered importance" in report
    assert "ret_15m" in report
    reg = trainer.registry
    assert reg.trial_count() == 3  # one per test window
    assert reg.model_version(run.version).feature_set_hash == run.fset.hash
    assert len(reg.model_versions()) == 1
    assert reg.get_run(run.run_id).kind == "walk_forward"
    assert "Sharpe" in run.summary()
    assert json.loads((run.folder / "summary.json").read_text())["evaluation"]["trades"] == ev.trades


def test_cheap_labels_do_not_make_cheap_trades(trainer: Trainer, tmp_path: Path) -> None:
    """A feature set's own label cost changes what is learned; each simulated trade pays the system's cost."""
    set_path = write_set(tmp_path)
    st = store_panel(tmp_path, set_path)
    fset = load_feature_set(set_path)
    manifest = {"label_cost": 0.0002, "end": "2022-12-30", "data_hash": "d" * 64}
    (st.dir(fset) / "manifest.json").write_text(json.dumps(manifest))
    run = trainer.train(config(set_path))
    labels = run.result.predictions["label"]
    first = run.simulations[1.0].trades.iloc[0]
    at_label_cost = labels.loc[(first["timestamp"], first["symbol"])]
    assert first["ret"] == pytest.approx(at_label_cost - 0.0006)  # 8 bps, not 2
    assert run.simulations[2.0].trades.iloc[0]["ret"] == pytest.approx(at_label_cost - 0.0014)  # 16
    summary = json.loads((run.folder / "summary.json").read_text())
    assert (summary["label_cost"], summary["trade_cost"]) == (0.0002, pytest.approx(0.0008))
    said = "labels net of 2.0 bps round trip; each simulated trade pays 8.0 bps"
    assert said in run.report.read_text(encoding="utf-8")


def test_dearer_labels_keep_their_cost(trainer: Trainer) -> None:
    assert trade_cost(0.0012, trainer.system) == 0.0012


def test_feature_selection_and_errors(trainer: Trainer, tmp_path: Path) -> None:
    set_path = write_set(tmp_path)
    fset = load_feature_set(set_path)
    cfg = config(set_path, drop_families=["E"])
    assert trainer.features_for(cfg, fset) == ["ret_15m", "gap"]
    assert trainer.features_for(config(set_path, features=["gap"]), fset) == ["gap"]
    with pytest.raises(ValueError, match="not in fs"):
        trainer.features_for(config(set_path, features=["nope"]), fset)
    with pytest.raises(FileNotFoundError, match="not built"):
        trainer.train(config(set_path))
    assert np.isnan(trainer._spy_sharpe([]))


def test_compound() -> None:
    assert compound(pd.Series([0.1, -0.1])) == pytest.approx(1.1 * 0.9 - 1)
    assert compound(pd.Series(dtype=float)) == 0.0
