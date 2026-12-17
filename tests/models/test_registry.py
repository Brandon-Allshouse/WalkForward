"""Model factory, configs, saving and loading."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import numpy as np
import pytest

from tests.models.conftest import panel
from walkforward.models.registry import ModelConfig, build_model, load_model, load_model_config, save_model

REPO = Path(__file__).resolve().parents[2]


def test_factory() -> None:
    assert build_model("ridge").name == "ridge"
    assert build_model("logistic", {"C": 1.0}, seed=2).seed == 2
    assert build_model("lgbm").name == "lgbm"
    with pytest.raises(ValueError, match="unknown model"):
        build_model("nn")


def test_shipped_configs_validate() -> None:
    for path in (REPO / "configs" / "models").glob("*.yaml"):
        cfg = load_model_config(path)
        assert cfg.feature_set.exists(), path
        assert cfg.trades.weight <= 0.10


def test_hash_and_validation() -> None:
    a = ModelConfig.model_validate({"name": "m", "feature_set": "x.yaml"})
    assert (
        a.content_hash() == ModelConfig.model_validate({"name": "m", "feature_set": "x.yaml"}).content_hash()
    )
    assert a.content_hash() != a.model_copy(update={"label": "15m"}).content_hash()
    with pytest.raises(ValueError, match="less than or equal"):
        ModelConfig.model_validate({"name": "m", "feature_set": "x.yaml", "trades": {"weight": 0.5}})


def test_windows_feature_set_path_loads_on_linux() -> None:
    # a config.json saved on Windows stores backslashes; the Linux runner failed to open it (2026-12-17)
    saved = ModelConfig.model_validate({"name": "m", "feature_set": "configs\\features\\intraday_v1.yaml"})
    posix = ModelConfig.model_validate({"name": "m", "feature_set": "configs/features/intraday_v1.yaml"})
    assert saved.feature_set.as_posix() == "configs/features/intraday_v1.yaml"
    assert saved.content_hash() == posix.content_hash()  # the same on every OS


def test_save_and_load(tmp_path: Path) -> None:
    p = panel(symbols=3, end=date(2021, 3, 31))
    m = build_model("ridge").fit(p[["f_good"]], p["label_60m"])
    save_model(m, tmp_path / "v1")
    again = load_model(tmp_path / "v1")
    assert np.array_equal(again.predict(p[["f_good"]]), m.predict(p[["f_good"]]))
