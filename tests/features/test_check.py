"""The check of a model's features: equal code is quiet, other values are named, nothing ever raises."""

from __future__ import annotations

import inspect
import json
import re
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from walkforward.data.calendar import MarketCalendar
from walkforward.features import base, check, compute, registry
from walkforward.features.registry import FeatureSet, FeatureSetConfig, load_feature_set

REPO = Path(__file__).resolve().parents[2]
V1 = REPO / "configs" / "features" / "intraday_v1.yaml"
KEPT = REPO / "configs" / "features" / "checks" / "intraday_v1-eeec3acf18cf.json"
STORED = "eeec3acf18cf3108c904902412ada0ecf882d450641ca58ae9f85c011b64835f"  # in the models' summaries
USED = ["ret_15m", "rank_ret_60m", "vwap_dist"]


@pytest.fixture(autouse=True)
def fresh(monkeypatch: pytest.MonkeyPatch) -> None:
    check._compared.cache_clear()
    monkeypatch.setattr(check, "CHECKS", KEPT.parent)


@pytest.fixture
def fset() -> FeatureSet:
    return load_feature_set(V1)


def edited(monkeypatch: pytest.MonkeyPatch, name: str, fn: Any) -> None:
    """As after an edit of the feature's function (`FeatureSet` reads the registry)."""
    feature = registry.load_all()[name]
    monkeypatch.setitem(registry.REGISTRY, name, base.Feature(feature.spec, fn, None, feature.requires))


def test_todays_code_gives_what_the_older_models_were_trained_on(fset: FeatureSet, tmp_path: Path) -> None:
    """If this fails, a change of feature code would stop every model of `intraday_v1`, in paper trading
    too. Undo it or give the new feature another name; never write the file anew."""
    kept = list(json.loads(KEPT.read_text())["values"])
    assert len(kept) == 50
    assert check.problem(tmp_path, STORED, fset, kept) == ""


def test_an_edited_function_is_named(
    fset: FeatureSet, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = registry.REGISTRY["ret_15m"].symbol_fn
    assert old is not None
    edited(monkeypatch, "ret_15m", lambda f: old(f) * 1.01)
    text = check.problem(tmp_path, STORED, load_feature_set(V1), USED)
    assert text == "other values than at the training: ret_15m"
    assert check.problem(tmp_path, STORED, load_feature_set(V1), ["vwap_dist"]) == ""  # not used, not named


def test_an_edit_of_shared_code_is_noticed_although_the_hash_stays(
    fset: FeatureSet, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    before, real = fset.hash, base.minute_grid

    def one_minute_late(bars: pd.DataFrame, calendar: MarketCalendar) -> pd.DataFrame:
        out = real(bars, calendar)
        out["close"] = out["close"].shift(1)
        return out

    monkeypatch.setattr(compute, "minute_grid", one_minute_late)
    assert load_feature_set(V1).hash == before
    assert "ret_15m" in check.problem(tmp_path, STORED, fset, USED)


def test_no_alarm_for_form_or_rounding(
    fset: FeatureSet, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Comments, line ends, the order of the features and a last digit change the hash or a bit, no value."""
    old = registry.REGISTRY["ret_15m"].symbol_fn
    assert old is not None
    real = inspect.getsource
    monkeypatch.setattr(inspect, "getsource", lambda fn: real(fn) + "  # reformatted\r\n")
    monkeypatch.setattr(registry, "REGISTRY", dict(reversed(registry.REGISTRY.items())))
    edited(monkeypatch, "ret_15m", lambda f: old(f) * (1 + 1e-7))
    now = load_feature_set(V1)
    assert now.hash != fset.hash
    assert now.names != fset.names
    assert check.problem(tmp_path, STORED, now, USED) == ""


def test_the_models_own_file_comes_first(fset: FeatureSet, tmp_path: Path) -> None:
    check.save(fset, tmp_path / check.FILE)
    assert check.problem(tmp_path, None, fset, USED) == ""
    kept = json.loads((tmp_path / check.FILE).read_text())
    kept["values"]["vwap_dist"][-1] += 1.0
    (tmp_path / check.FILE).write_text(json.dumps(kept))
    assert check.problem(tmp_path, STORED, fset, USED).endswith("training: vwap_dist")


def test_what_cannot_be_compared(fset: FeatureSet, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert check.problem(tmp_path, None, fset, USED) == ""  # an older model without a file: as before
    assert check.problem(tmp_path, "0" * 64, fset, USED) == ""
    assert check.problem(tmp_path, STORED, fset, ["gone"]) == "features missing: gone"
    grid = FeatureSet(fset.config.model_copy(update={"grid_minutes": 30}))
    assert check.problem(tmp_path, STORED, grid, USED) == "the decision times have changed"
    (tmp_path / check.FILE).write_text("{")
    assert re.match(r"the check failed \(JSONDecodeError", check.problem(tmp_path, STORED, fset, USED))

    def broken(*_: object) -> pd.DataFrame:
        raise ZeroDivisionError("x")

    monkeypatch.setattr(check, "values", broken)
    (tmp_path / check.FILE).unlink()
    check._compared.cache_clear()
    assert check.problem(tmp_path, STORED, fset, USED) == "the check failed (ZeroDivisionError: x)"


def test_a_check_that_failed_once_is_tried_again(
    fset: FeatureSet, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The runner lives for days: a file locked for a moment must not stop a healthy sleeve until then."""

    def locked(*_: object, **__: object) -> str:
        raise PermissionError("locked")

    for name in ("read_text", "stat"):
        with monkeypatch.context() as m:
            m.setattr(Path, name, locked)
            assert check.problem(tmp_path, STORED, fset, USED) == "the check failed (PermissionError: locked)"
        assert check.problem(tmp_path, STORED, fset, USED) == ""
        check._compared.cache_clear()


def test_computed_once_for_many_polls(
    fset: FeatureSet, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    real = check.values

    def counted(s: FeatureSet) -> pd.DataFrame:
        calls.append(s.hash)
        return real(s)

    monkeypatch.setattr(check, "values", counted)
    for _ in range(3):
        check.problem(tmp_path, STORED, load_feature_set(V1), USED)
    assert len(calls) == 1


def test_the_made_up_bars_reach_the_features(fset: FeatureSet) -> None:
    """A feature without a single value on them could change unseen."""
    shown = check.values(fset)
    assert not [c for c in shown if shown[c].isna().all()]
    assert {c for c in shown if shown[c].nunique() <= 1} == {"breadth_ma_20d", "month_turn", "half_day"}
    assert np.isfinite(shown.to_numpy(float)).mean() > 0.8


def test_a_daily_set_keeps_nothing(tmp_path: Path) -> None:
    daily = FeatureSet(FeatureSetConfig.model_validate({"name": "d", "kind": "daily", "families": ["A"]}))
    check.save(daily, tmp_path / check.FILE)
    assert not (tmp_path / check.FILE).exists()
