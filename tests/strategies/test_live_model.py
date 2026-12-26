"""live_model: features equal the training pipeline's, predictions, cost bar, no lookahead, trading."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
import yaml

from tests.features.conftest import CAL, noisy_bars
from tests.models.test_forward import FEATURES, ctx
from walkforward.config import PortfolioConfig, load_system_config
from walkforward.data.bars import Timeframe
from walkforward.features import store as store_mod
from walkforward.features.registry import load_feature_set
from walkforward.features.store import DatasetBuilder, FeatureStore
from walkforward.live.driver import StrategyDriver
from walkforward.models.linear import RidgeModel
from walkforward.models.registry import ModelConfig, save_model
from walkforward.strategies.base import ADJ_FACTOR, StrategyEnv
from walkforward.strategies.live_model import LiveModelParams, LiveModelStrategy

REPO = Path(__file__).resolve().parents[2]
SYMBOLS = ("SPY", "AAA", "BBB")


def bars_of(data: dict[str, pd.DataFrame]) -> pd.DataFrame:
    parts = []
    for s, df in data.items():
        d = df.copy()
        d["symbol"] = s
        parts.append(d.set_index("symbol", append=True))
    out = pd.concat(parts).sort_index()
    out.index.names = ["timestamp", "symbol"]
    return out


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    monkeypatch.setattr(store_mod, "adjustment_factor", lambda c, bars, *a: np.ones(len(bars)))
    system = load_system_config(REPO / "configs" / "system.yaml")
    system = system.model_copy(
        update={"universe": system.universe.model_copy(update={"core": list(SYMBOLS)})}
    )
    data = {"SPY": noisy_bars(1, 30), "AAA": noisy_bars(2, 30), "BBB": noisy_bars(3, 30)}
    set_path = tmp_path / "fs.yaml"
    set_path.write_text(
        yaml.safe_dump(
            {"name": "fs", "kind": "intraday", "symbols": "core", "start": "2027-01-04", "features": FEATURES}
        )
    )
    fset = load_feature_set(set_path)
    store = FeatureStore(tmp_path / "train")
    end = CAL.sessions(date(2027, 1, 4), date(2027, 3, 31))[29]
    DatasetBuilder(ctx(data), system, fset, store, end=end).build()  # type: ignore[arg-type]
    panel = pd.read_parquet(store.panel_path(fset))
    train = panel.dropna(subset=["label_15m"])
    model = RidgeModel({"alpha": 1.0}, seed=1).fit(train[FEATURES], train["label_15m"])
    folder = tmp_path / "models" / "m-20270104-090000-aaaaaaaa"
    save_model(model, folder)
    cfg = ModelConfig.model_validate({"name": "m", "feature_set": str(set_path), "label": "15m"})
    (folder / "config.json").write_text(cfg.model_dump_json(), encoding="utf-8")
    (folder / "summary.json").write_text(json.dumps({"label_cost": 0.0008}), encoding="utf-8")
    return tmp_path, bars_of(data), panel, model


def strategy(tmp_path: Path, **kw: Any) -> LiveModelStrategy:
    params = LiveModelParams.model_validate(
        {"model_version": "latest:m", "models_dir": tmp_path / "models", "round_trip_cost_bps": 2.0, **kw}
    )
    return LiveModelStrategy(params, StrategyEnv(calendar=CAL, bar=Timeframe.MIN1.length))


def test_live_features_equal_the_training_pipeline(setup) -> None:  # type: ignore[no-untyped-def]
    tmp_path, bars, panel, model = setup
    s = strategy(tmp_path)
    live = s.features(bars)
    assert live.index.equals(panel.index)
    assert np.allclose(live[FEATURES].to_numpy(float), panel[FEATURES].to_numpy(float), equal_nan=True)
    pred = s.prepare(bars)["pred"]
    expected = model.predict(panel[FEATURES]) + 0.0008 - 0.0002  # gross return minus the live cost bar
    got = pred.reindex(panel.index).to_numpy()
    on_bars = ~np.isnan(got)  # a decision minute IEX skipped has no bar to carry it
    assert on_bars.mean() > 0.7
    assert np.allclose(got[on_bars], expected[on_bars])
    assert s.threshold == pytest.approx(0.0002)  # gross edge must clear 2 x 2 bps
    assert s.horizon_minutes == 15


def test_no_lookahead(setup) -> None:  # type: ignore[no-untyped-def]
    tmp_path, bars, *_ = setup
    s = strategy(tmp_path)
    full = s.prepare(bars)["pred"]
    stamps = bars.index.get_level_values("timestamp").unique().sort_values()
    for cut in (stamps[len(stamps) // 2], stamps[-200]):
        part = s.prepare(bars[bars.index.get_level_values("timestamp") <= cut])["pred"]
        assert np.allclose(part.to_numpy(), full.reindex(part.index).to_numpy(), equal_nan=True)


def test_universe_membership_and_label_cost(setup) -> None:  # type: ignore[no-untyped-def]
    tmp_path, bars, *_ = setup
    s = strategy(tmp_path, label_cost_bps=10.0)
    assert s.label_cost == pytest.approx(0.0010)
    # AAA is listed in the universe only from February; BBB never: an ETF-like "always" symbol
    uni = pd.DataFrame({"effective_date": [date(2027, 2, 1)], "symbol": ["AAA"]})
    s.env = StrategyEnv(calendar=CAL, bar=Timeframe.MIN1.length, universe=uni)
    feats = s.features(bars)
    aaa = feats.xs("AAA", level="symbol")
    assert pd.DatetimeIndex(aaa.index).tz_convert("America/New_York").date.min() >= date(2027, 2, 1)
    assert "BBB" in set(feats.index.get_level_values("symbol"))
    assert s.features(bars.iloc[:0]).empty


def test_errors(setup) -> None:  # type: ignore[no-untyped-def]
    tmp_path, bars, *_ = setup
    folder = tmp_path / "models" / "m-20270104-090000-aaaaaaaa"
    (folder / "summary.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="label_cost"):
        strategy(tmp_path)
    cfg = ModelConfig.model_validate({"name": "m", "feature_set": "x.yaml", "label": "1d"})
    (folder / "config.json").write_text(cfg.model_dump_json(), encoding="utf-8")
    with pytest.raises(ValueError, match="intraday labels only"):
        strategy(tmp_path, label_cost_bps=8.0)
    good = ModelConfig.model_validate({"name": "m", "feature_set": cfg.feature_set, "label": "15m"})
    good = good.model_copy(update={"feature_set": Path(str(tmp_path / "fs.yaml"))})
    (folder / "config.json").write_text(good.model_dump_json(), encoding="utf-8")
    params = LiveModelParams.model_validate(
        {"model_version": "latest:m", "models_dir": tmp_path / "models", "label_cost_bps": 8.0}
    )
    assert ADJ_FACTOR in bars.columns
    with pytest.raises(ValueError, match="market calendar"):
        LiveModelStrategy(params, StrategyEnv()).features(bars)


def test_an_edited_model_version_is_used_after_a_restart(setup) -> None:  # type: ignore[no-untyped-def]
    """The saved state holds the old model too, but only what the strategy remembers comes back from it."""
    tmp_path, bars, panel, _ = setup
    train = panel.dropna(subset=["label_15m"])
    new_model = RidgeModel({"alpha": 1.0}, seed=1).fit(train[FEATURES], -train["label_15m"] + 0.01)
    old, new = "m-20270104-090000-aaaaaaaa", "m-20270201-090000-bbbbbbbb"
    folder = tmp_path / "models" / new
    save_model(new_model, folder)
    config = (tmp_path / "models" / old / "config.json").read_text(encoding="utf-8")
    (folder / "config.json").write_text(config.replace('"15m"', '"30m"'), encoding="utf-8")
    (folder / "summary.json").write_text(json.dumps({"label_cost": 0.0010}), encoding="utf-8")

    path = tmp_path / "strategy_state.pkl"
    before = strategy(tmp_path, model_version=old)
    driver = StrategyDriver(before, CAL, PortfolioConfig(), path)
    entered = pd.Timestamp("2027-02-01 15:00", tz="UTC")
    before.entered["AAA"] = entered
    driver.save_state(entered)

    same = strategy(tmp_path, model_version=old)
    StrategyDriver(same, CAL, PortfolioConfig(), path)
    assert same.entered == {"AAA": entered}
    pd.testing.assert_frame_equal(same.prepare(bars), before.prepare(bars))

    after = strategy(tmp_path, model_version=new, round_trip_cost_bps=4.0)
    StrategyDriver(after, CAL, PortfolioConfig(), path)
    assert after.entered == {"AAA": entered}  # still held since then
    assert (after.version, after.horizon_minutes) == (new, 30)
    assert after.threshold == pytest.approx(0.0004)
    pred = after.prepare(bars)["pred"].reindex(panel.index).to_numpy()
    on_bars = ~np.isnan(pred)
    expected = new_model.predict(panel[FEATURES]) + 0.0010 - 0.0004
    assert np.allclose(pred[on_bars], expected[on_bars])
    # whatever is added to the strategy later has to be sorted into one of the two
    assert set(vars(after)) == {"p", "env", "entered"} | after.rebuilt
