"""Walk-forward model training, IC and the trade simulation."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from tests.models.conftest import CAL, panel
from walkforward.models.registry import ModelConfig, TradeRules
from walkforward.research.walk_forward import (
    choose_params,
    information_coefficient,
    session_dates,
    simulate,
    walk_forward,
)

P = panel()
FEATURES = ["f_good", "f_noise", "f_twin", "f_sparse"]


def config(**kw: object) -> ModelConfig:
    base = {"name": "t", "feature_set": "x.yaml", "label": "60m", "model": "ridge", "params": {"alpha": 1.0},
            "walk_forward": {"train_months": 6, "test_months": 6}}  # fmt: skip
    return ModelConfig.model_validate({**base, **kw})


def test_information_coefficient_hand_computed() -> None:
    t = pd.Timestamp("2027-01-05 15:00", tz="UTC")
    idx = pd.MultiIndex.from_product([[t], ["a", "b", "c", "d"]], names=["timestamp", "symbol"])
    ic = information_coefficient(pd.Series([1, 2, 3, 4], index=idx), pd.Series([10, 20, 40, 30], index=idx))
    assert ic.iloc[0] == pytest.approx(0.8)  # Spearman of 1,2,3,4 vs 1,2,4,3
    few = idx[:2]
    assert information_coefficient(pd.Series([1, 2], index=few), pd.Series([1, 2], index=few)).empty
    assert information_coefficient(pd.Series([np.nan], index=idx[:1]), pd.Series([1.0], index=idx[:1])).empty


def test_walk_forward_is_out_of_sample_and_finds_signal() -> None:
    logs: list[str] = []
    res = walk_forward(P, FEATURES, config(), date(2021, 1, 4), date(2022, 12, 30), log=logs.append)
    assert [w.window.test_start for w in res.windows] == [
        date(2021, 7, 4),
        date(2022, 1, 4),
        date(2022, 7, 4),
    ]
    days = session_dates(res.predictions.index)
    assert days.min() >= date(2021, 7, 4)  # nothing before the first training window ends
    for w in res.windows:
        assert w.train_rows > 0
        assert "f_sparse" not in w.features  # 80% missing: dropped in-fold
    ic = information_coefficient(res.predictions["pred"], res.predictions["label"])
    assert ic.mean() > 0.2
    assert res.importances.shape == (3, 3)
    assert res.stability > 0.5
    assert len(logs) == 3


def test_training_labels_never_reach_into_the_test_window() -> None:
    # Make labels end far in the future: every row of the last training days must be purged.
    p = P.copy()
    p["label_end_60m"] = pd.DatetimeIndex(p["label_end_60m"]) + pd.Timedelta(days=10)
    res = walk_forward(p, FEATURES, config(), date(2021, 1, 4), date(2022, 12, 30))
    full = walk_forward(P, FEATURES, config(), date(2021, 1, 4), date(2022, 12, 30))
    assert res.windows[0].train_rows < full.windows[0].train_rows


def test_tuning_by_purged_cv(monkeypatch: pytest.MonkeyPatch) -> None:
    """The grid point with the best mean CV score wins; every fold trains on purged rows only."""
    from walkforward.research import walk_forward as wf

    small = panel(end=date(2021, 6, 30), symbols=6)
    X, y, ends = small[["f_good", "f_noise"]], small["label_60m"], small["label_end_60m"]
    seen: list[int] = []

    def score(model, Xt, yt):  # type: ignore[no-untyped-def]
        seen.append(len(Xt))
        return -abs(float(model.params["alpha"]) - 10.0)

    monkeypatch.setattr(wf, "_ic_score", score)
    cfg = config(tune={"alpha": [1.0, 10.0, 100.0]}, cv_folds=3)
    assert choose_params(cfg, X, y, ends)["alpha"] == 10.0
    assert len(seen) == 9  # 3 grid points x 3 folds
    assert choose_params(config(), X, y, ends) == {"alpha": 1.0}


def test_ic_score_real() -> None:
    from walkforward.models.registry import build_model
    from walkforward.research.walk_forward import _ic_score

    small = panel(end=date(2021, 3, 31), symbols=6)
    X, y = small[["f_good"]], small["label_60m"]
    m = build_model("ridge").fit(X, y)
    assert _ic_score(m, X, y) > 0.3
    two = X.index[:2]  # fewer than 3 symbols per timestamp: no IC
    assert _ic_score(m, X.loc[two], y.loc[two]) == float("-inf")


def test_walk_forward_errors() -> None:
    with pytest.raises(ValueError, match="no walk-forward window"):
        walk_forward(P, FEATURES, config(), date(2022, 12, 1), date(2022, 12, 30))
    empty = P.assign(label_60m=np.nan)
    with pytest.raises(ValueError, match="no window"):
        walk_forward(empty, FEATURES, config(), date(2021, 1, 4), date(2022, 12, 30))


def frame(rows: list[tuple[str, str, float, float, int]]) -> pd.DataFrame:
    """(time 'HH:MM' ET on 2027-01-05, symbol, pred, label, minutes to label end)."""
    recs = []
    for hhmm, sym, pred, label, minutes in rows:
        ts = pd.Timestamp(f"2027-01-05 {hhmm}", tz="America/New_York").tz_convert("UTC")
        recs.append((ts, sym, pred, label, ts + pd.Timedelta(minutes=minutes)))
    df = pd.DataFrame(recs, columns=["timestamp", "symbol", "pred", "label", "label_end"])
    return df.set_index(["timestamp", "symbol"])


def test_simulation_hand_computed() -> None:
    rules = TradeRules(edge_cost_multiple=2.0, max_positions=2, weight=0.1)
    f = frame([
        ("10:00", "A", 0.004, 0.010, 60), ("10:00", "B", 0.003, -0.002, 60), ("10:00", "C", 0.002, 0.05, 60),
        ("10:00", "D", 0.0005, 0.5, 60),  # below the threshold (cost 0.001)
        ("10:30", "E", 0.009, 0.020, 60),  # both slots busy until 11:00
        ("11:00", "A", 0.005, 0.001, 60),  # A's slot is free again at 11:00
    ])  # fmt: skip
    days = [date(2027, 1, 5), date(2027, 1, 6)]
    sim = simulate(f, rules, cost=0.001, sessions=days)
    assert list(sim.trades["symbol"]) == ["A", "B", "A"]
    assert sim.daily[date(2027, 1, 5)] == pytest.approx(0.1 * (0.010 - 0.002 + 0.001))
    assert sim.daily[date(2027, 1, 6)] == 0.0
    stressed = simulate(f, rules, cost=0.001, sessions=days, extra_cost=0.001)
    assert stressed.daily[date(2027, 1, 5)] == pytest.approx(0.1 * (0.009 - 3 * 0.001))
    none = simulate(f.iloc[:0], rules, 0.001, days)
    assert none.daily.tolist() == [0.0, 0.0]
    assert CAL.is_session(days[0])
    assert set(sim.trades["side"]) == {1}


def test_simulation_long_short_hand_computed() -> None:
    # cost 0.001, k = 2: long when pred > 0.001 (edge pred - 0.001); short when pred < -0.003
    # (edge -pred - 0.003); a short returns -label - 2 x cost
    rules = TradeRules(edge_cost_multiple=2.0, max_positions=2, weight=0.1, long_only=False)
    f = frame([
        ("10:00", "A", 0.003, 0.010, 60),    # long edge 0.002
        ("10:00", "B", -0.006, -0.012, 60),  # short edge 0.003: first
        ("10:00", "C", -0.0035, 0.05, 60),   # short edge 0.0005: no slot left
        ("10:00", "D", -0.002, -0.5, 60),    # between the bars: no trade either way
        ("11:00", "C", -0.0045, -0.004, 60),  # short edge 0.0015, slots free again
    ])  # fmt: skip
    days = [date(2027, 1, 5)]
    sim = simulate(f, rules, cost=0.001, sessions=days)
    assert list(sim.trades["symbol"]) == ["B", "A", "C"]
    assert list(sim.trades["side"]) == [-1, 1, -1]
    assert sim.trades["ret"].tolist() == pytest.approx([0.012 - 0.002, 0.010, 0.004 - 0.002])
    assert sim.daily[days[0]] == pytest.approx(0.1 * (0.010 + 0.010 + 0.002))
    stressed = simulate(f, rules, cost=0.001, sessions=days, extra_cost=0.001)
    assert stressed.trades["ret"].tolist() == pytest.approx([0.009, 0.009, 0.001])
    longs = simulate(f, rules.model_copy(update={"long_only": True}), cost=0.001, sessions=days)
    assert list(longs.trades["symbol"]) == ["A"]
