"""Model challengers on forward data: nightly features with the training code, predictions, scoring."""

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

from tests.features.conftest import CAL, noisy_bars
from walkforward.config import ModelShadowConfig, load_system_config
from walkforward.data.bars import Timeframe
from walkforward.features import store as store_mod
from walkforward.features.registry import load_feature_set
from walkforward.features.store import DatasetBuilder, FeatureStore
from walkforward.models import forward as forward_mod
from walkforward.models.forward import ForwardModel, label_cost, sessions_of
from walkforward.models.linear import RidgeModel
from walkforward.models.registry import ModelConfig, resolve_version, save_model

REPO = Path(__file__).resolve().parents[2]
DAYS = CAL.sessions(date(2027, 1, 4), date(2027, 3, 31))[:30]
FEATURES = ["ret_15m", "rv_30m", "rank_ret_60m", "ret_60m_vs_spy", "minute_of_session"]


def ctx(data: dict[str, pd.DataFrame]) -> SimpleNamespace:
    calls: list[tuple[str, Timeframe | None]] = []

    def get_bars(
        syms: list[str], start: date, end: date, timeframe: Timeframe, *, feed: Any, offline: bool = False
    ) -> pd.DataFrame:
        calls.append(("bars", timeframe))
        parts = []
        for s in syms:
            df = data[s].drop(columns=["adj_factor"]).copy()
            days = pd.DatetimeIndex(df.index).tz_convert("America/New_York").date
            df = df[(days >= start) & (days <= end)]  # like the cache: only the asked range
            df["symbol"] = s
            parts.append(df.set_index("symbol", append=True))
        return pd.concat(parts)

    def ensure(syms: list[str], start: date, end: date, timeframe: Timeframe, feed: Any) -> None:
        calls.append(("ensure", timeframe))

    cache = SimpleNamespace(get_bars=get_bars, ensure=ensure, snapshot_hash=lambda *a: "d" * 64)
    actions = SimpleNamespace(
        read=lambda syms: pd.DataFrame(), ensure=lambda *a: calls.append(("actions", None))
    )
    return SimpleNamespace(cache=cache, actions=actions, calendar=CAL, calls=calls)


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    monkeypatch.setattr(store_mod, "adjustment_factor", lambda c, bars, *a: np.ones(len(bars)))
    system = load_system_config(REPO / "configs" / "system.yaml")
    system = system.model_copy(
        update={
            "universe": system.universe.model_copy(update={"core": ["SPY", "AAA", "BBB"]}),
            "data": system.data.model_copy(update={"root": tmp_path / "data"}),
            "paper": system.paper.model_copy(update={"state_dir": tmp_path / "live", "model_shadows": []}),
        }
    )
    data = {"SPY": noisy_bars(1, 30), "AAA": noisy_bars(2, 30), "BBB": noisy_bars(3, 30)}
    context = ctx(data)
    set_path = tmp_path / "fs.yaml"
    set_path.write_text(
        yaml.safe_dump(
            {
                "name": "fs",
                "kind": "intraday",
                "symbols": "core",
                "start": DAYS[0].isoformat(),
                "features": FEATURES,
            }
        )
    )
    # the "training" dataset: the full history, built once
    fset = load_feature_set(set_path)
    full_store = FeatureStore(tmp_path / "train")
    DatasetBuilder(context, system, fset, full_store, end=DAYS[-1]).build()  # type: ignore[arg-type]
    full = pd.read_parquet(full_store.panel_path(fset))
    train = full.dropna(subset=["label_15m"])
    model = RidgeModel({"alpha": 1.0}, seed=1).fit(train[FEATURES], train["label_15m"])
    folder = tmp_path / "models" / "v1"
    save_model(model, folder)
    cfg = ModelConfig.model_validate({"name": "m", "feature_set": str(set_path), "label": "15m"})
    (folder / "config.json").write_text(cfg.model_dump_json(), encoding="utf-8")
    (folder / "summary.json").write_text(json.dumps({"label_cost": 0.0008}), encoding="utf-8")
    shadow = ModelShadowConfig(name="ms", model_version="v1", start=DAYS[22], lookback_sessions=10)
    fm = ForwardModel(context, system, shadow, models_dir=tmp_path / "models")  # type: ignore[arg-type]
    return fm, model, full, context


def test_forward_predictions_match_the_training_pipeline(setup) -> None:  # type: ignore[no-untyped-def]
    fm, model, full, _ = setup
    assert fm.summary().line() == "ms (model shadow): no forward sessions yet"
    assert fm.update(DAYS[21]) == 0  # before the start
    rows = fm.update(DAYS[25])
    p = fm.predictions()
    days = set(sessions_of(p.index))
    assert days == set(DAYS[22:26])  # from the start, within the recompute window
    assert rows == len(p)
    # parity: the nightly window computes the same features (and predictions) as the full build
    expected = model.predict(full.loc[p.index, FEATURES])
    assert np.allclose(p["pred"].to_numpy(), expected)
    assert np.allclose(p["label"].to_numpy(), full.loc[p.index, "label_15m"].to_numpy(), equal_nan=True)
    assert not (fm.dir / "work").exists()  # the scratch store is discarded


def test_upsert_and_summary(setup) -> None:  # type: ignore[no-untyped-def]
    fm, *_ = setup
    fm.update(DAYS[25])
    fm.update(DAYS[26])
    p = fm.predictions()
    assert not p.index.duplicated().any()
    assert set(sessions_of(p.index)) == set(DAYS[22:27])
    s = fm.summary()
    assert s.sessions == 5
    assert s.decisions == len(p.dropna(subset=["label"]))
    assert np.isfinite(s.ic)
    assert s.total_return[2.0] <= s.total_return[1.0]
    assert len(s.daily) == 5
    assert "ms (model shadow): 5 sessions, IC" in s.line()


def test_refresh_fetches_minutes_daily_and_actions(setup) -> None:  # type: ignore[no-untyped-def]
    fm, _, _, context = setup
    context.calls.clear()
    fm.refresh(DAYS[25])  # fetches only: no bars are read back
    assert context.calls == [("ensure", Timeframe.MIN1), ("ensure", Timeframe.DAY1), ("actions", None)]


def test_missing_version_and_label_cost_fallback(  # type: ignore[no-untyped-def]
    setup, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fm, *_ = setup
    shadow = ModelShadowConfig(name="x", model_version="nope", start=DAYS[0])
    with pytest.raises(FileNotFoundError, match="nope"):
        ForwardModel(fm.ctx, fm.system, shadow, models_dir=tmp_path / "models")
    folder = tmp_path / "models" / "v1"
    (folder / "summary.json").write_text("{}", encoding="utf-8")

    class Store:
        def __init__(self, root: Path) -> None: ...

        def manifest(self, fset: object) -> dict[str, object]:
            return {"label_cost": 0.0006}

    monkeypatch.setattr(forward_mod, "FeatureStore", Store)
    assert label_cost(folder, fm.system) == pytest.approx(0.0006)


def test_resolve_latest_version(tmp_path: Path) -> None:
    for name in (
        "m-20270104-090000-aaaaaaaa",
        "m-20270201-090000-bbbbbbbb",
        "m_lean-20270301-090000-cccccccc",  # another config whose name starts the same
        "m-noa-20270301-090000-dddddddd",  # an ablation run
    ):
        (tmp_path / name).mkdir()
    assert resolve_version(tmp_path, "latest:m") == "m-20270201-090000-bbbbbbbb"
    assert resolve_version(tmp_path, "m-20270104-090000-aaaaaaaa") == "m-20270104-090000-aaaaaaaa"
    with pytest.raises(FileNotFoundError, match="no version of model 'x'"):
        resolve_version(tmp_path, "latest:x")
