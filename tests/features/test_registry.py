"""Feature registry: metadata, feature sets, hashes."""

from __future__ import annotations

from pathlib import Path

import pytest

from walkforward.features.base import Family, Kind
from walkforward.features.registry import (
    REGISTRY,
    FeatureSet,
    FeatureSetConfig,
    describe,
    features_of,
    load_all,
    load_feature_set,
    register,
)

REPO = Path(__file__).resolve().parents[2]


def config(**kw: object) -> FeatureSetConfig:
    return FeatureSetConfig.model_validate({"name": "t", "kind": "intraday", **kw})


def test_every_feature_has_metadata_and_docs() -> None:
    reg = load_all()
    assert len(reg) >= 50
    for f in reg.values():
        assert f.spec.doc, f.name
        assert f.spec.lookback, f.name
        assert (f.symbol_fn is None) != (f.cross_fn is None), f.name
        assert f.spec.cross_sectional == (f.cross_fn is not None)
        for r in f.requires:
            assert REGISTRY[r].symbol_fn is not None
    rows = describe(features_of(Kind.INTRADAY, [Family.PRICE_ACTION]))
    assert {r["family"] for r in rows} == {"A price_action"}


def test_v1_config_loads_within_the_cap() -> None:
    fs = load_feature_set(REPO / "configs" / "features" / "intraday_v1.yaml")
    assert fs.name == "intraday_v1"
    assert fs.kind is Kind.INTRADAY
    assert len(fs.names) <= 50
    assert fs.cross_features()
    assert len(fs.hash) == 64


def test_set_composition_and_helpers() -> None:
    fs = FeatureSet(config(features=["rank_ret_60m", "ret_15m"]))
    assert fs.names == ["rank_ret_60m", "ret_15m"]
    assert [f.name for f in fs.helpers] == ["ret_60m"]  # needed by the rank, not a model input
    assert {f.name for f in fs.symbol_features()} == {"ret_15m", "ret_60m"}
    excluded = FeatureSet(config(families=["A"], exclude=["ret_5m"]))
    assert "ret_5m" not in excluded.names


def test_set_validation() -> None:
    with pytest.raises(ValueError, match="unknown feature"):
        FeatureSet(config(features=["nope"]))
    with pytest.raises(ValueError, match="empty"):
        FeatureSet(config())
    with pytest.raises(ValueError, match="cap"):
        FeatureSet(config(families=["A", "B"], max_features=3))


def test_hash_changes_with_contents_and_dataset() -> None:
    a = FeatureSet(config(features=["ret_15m"]))
    assert a.hash == FeatureSet(config(features=["ret_15m"])).hash
    assert a.hash != FeatureSet(config(features=["ret_30m"])).hash
    assert a.hash != FeatureSet(config(features=["ret_15m"], grid_minutes=30)).hash


def test_label_cost_override_enters_the_hash_only_when_set() -> None:
    a = FeatureSet(config(features=["ret_15m"]))
    assert a.config.label_round_trip_bps is None
    # unset: the hash of every existing set (and so its store folder) is unchanged
    assert a.hash == FeatureSet(config(features=["ret_15m"], label_round_trip_bps=None)).hash
    four = FeatureSet(config(features=["ret_15m"], label_round_trip_bps=4.0))
    assert four.hash != a.hash
    assert four.hash != FeatureSet(config(features=["ret_15m"], label_round_trip_bps=6.0)).hash
    with pytest.raises(ValueError, match="greater than 0"):
        config(features=["ret_15m"], label_round_trip_bps=0.0)


def test_register_rejects_duplicates_and_missing_docs() -> None:
    with pytest.raises(ValueError, match="twice"):
        register("ret_15m", Family.PRICE_ACTION, Kind.INTRADAY, "1")(lambda f: f)

    def undocumented(f):  # type: ignore[no-untyped-def]
        return f

    with pytest.raises(ValueError, match="docstring"):
        register("__tmp_nodoc", Family.PRICE_ACTION, Kind.INTRADAY, "1")(undocumented)


def test_kind_mismatch() -> None:
    @register("__tmp_daily", Family.PRICE_ACTION, Kind.DAILY, "1d")
    def tmp(f):  # type: ignore[no-untyped-def]
        """A daily test feature."""
        return f

    try:
        with pytest.raises(ValueError, match="is daily"):
            FeatureSet(config(features=["__tmp_daily"]))
    finally:
        del REGISTRY["__tmp_daily"]
