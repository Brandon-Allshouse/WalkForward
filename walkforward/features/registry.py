"""Feature registry: every feature with its metadata; feature sets and their hashes (SPEC §6.2).

Family modules register their features at import (`register`). A **feature set** is a named,
ordered list of feature names for one dataset kind (configs/features/*.yaml); its hash (names plus
each feature's metadata and the code version of its module) versions the feature store.
"""

from __future__ import annotations

import hashlib
import importlib
import inspect
import json
from collections.abc import Callable, Iterable, Sequence
from datetime import date
from pathlib import Path
from typing import Any, TypeVar, cast

from pydantic import Field

from walkforward.config import StrictModel, load_config
from walkforward.data.bars import Feed
from walkforward.features.base import CrossFn, Family, Feature, FeatureSpec, Kind, SymbolFn

FAMILY_MODULES = (
    "price_action",
    "trend",
    "momentum",
    "mean_reversion",
    "volatility",
    "volume_flow",
    "relative",
    "cross_asset",
    "regime",
    "calendar",
    "daily",
)

REGISTRY: dict[str, Feature] = {}
FnT = TypeVar("FnT", bound=Callable[..., Any])


def register(
    name: str,
    family: Family,
    kind: Kind,
    lookback: str,
    *,
    cross: bool = False,
    requires: Sequence[str] = (),
    cost: str = "low",
) -> Callable[[FnT], FnT]:
    """Decorator: register a symbol function (or, with `cross=True`, a panel function) as a feature."""

    def deco(fn: FnT) -> FnT:
        if name in REGISTRY:
            raise ValueError(f"feature {name!r} registered twice")
        doc = inspect.getdoc(fn) or ""
        if not doc:
            raise ValueError(f"feature {name!r} needs a docstring")
        spec = FeatureSpec(name, family, kind, doc, lookback, cost=cost, cross_sectional=cross)
        REGISTRY[name] = Feature(
            spec,
            symbol_fn=None if cross else cast(SymbolFn, fn),
            cross_fn=cast(CrossFn, fn) if cross else None,
            requires=tuple(requires),
        )
        return fn

    return deco


def load_all() -> dict[str, Feature]:
    """Import every family module so their features are registered."""
    for module in FAMILY_MODULES:
        importlib.import_module(f"walkforward.features.{module}")
    return REGISTRY


def features_of(kind: Kind, families: Iterable[Family] | None = None) -> list[Feature]:
    load_all()
    fams = None if families is None else set(families)
    return [f for f in REGISTRY.values() if f.spec.kind is kind and (fams is None or f.spec.family in fams)]


class FeatureSetConfig(StrictModel):
    """`configs/features/<name>.yaml`."""

    name: str = Field(pattern=r"^[a-z0-9][a-z0-9_\-]*$")
    kind: Kind
    description: str = ""
    families: list[Family] = Field(default_factory=list)  # all features of these families...
    features: list[str] = Field(default_factory=list)  # ...plus these
    exclude: list[str] = Field(default_factory=list)
    max_features: int = Field(default=50, ge=1)  # §6.2: start ~50, raise only with evidence
    # The dataset it is built on.
    feed: Feed = Feed.IEX  # intraday models train on the live feed (§3.5)
    start: date = date(2020, 7, 27)  # first session (IEX minute history begins 2020-07-27)
    symbols: str = "universe+core"  # point-in-time universe members plus the core ETFs
    grid_minutes: int = Field(default=15, ge=1, le=60)  # decision every N minutes
    triple_barrier_width: float = Field(default=1.0, gt=0)  # barrier = width x vol scaled to the horizon
    # Round-trip cost (bps) the labels are net of; unset: the system cost model's (two half-spreads x
    # multiplier). For a universe whose measured costs differ from the default, e.g. the core ETFs.
    label_round_trip_bps: float | None = Field(default=None, gt=0)


class FeatureSet:
    def __init__(self, config: FeatureSetConfig) -> None:
        load_all()
        names = [f.name for f in features_of(config.kind, config.families)] if config.families else []
        for n in config.features:
            if n not in REGISTRY:
                raise ValueError(f"unknown feature {n!r}")
            if REGISTRY[n].spec.kind is not config.kind:
                raise ValueError(f"feature {n!r} is {REGISTRY[n].spec.kind}, the set is {config.kind}")
            names.append(n)
        names = [n for n in dict.fromkeys(names) if n not in set(config.exclude)]
        if not names:
            raise ValueError(f"feature set {config.name!r} is empty")
        if len(names) > config.max_features:
            raise ValueError(
                f"feature set {config.name!r} has {len(names)} features (cap {config.max_features})"
            )
        self.config = config
        self.features = [REGISTRY[n] for n in names]
        # Cross-sectional features read symbol features: include those they need (not as model inputs).
        needed = {r for f in self.features for r in f.requires}
        self.helpers = [REGISTRY[n] for n in sorted(needed) if n not in names]

    @property
    def name(self) -> str:
        return self.config.name

    @property
    def kind(self) -> Kind:
        return self.config.kind

    @property
    def names(self) -> list[str]:
        return [f.name for f in self.features]

    def symbol_features(self) -> list[Feature]:
        return [f for f in [*self.features, *self.helpers] if f.symbol_fn is not None]

    def cross_features(self) -> list[Feature]:
        return [f for f in self.features if f.cross_fn is not None]

    @property
    def hash(self) -> str:
        """Names, metadata and the source of each feature's function: changes when any of them does."""
        items = []
        for f in [*self.features, *self.helpers]:
            fn: SymbolFn | CrossFn | None = f.symbol_fn or f.cross_fn
            source = inspect.getsource(fn) if fn is not None else ""
            items.append({"spec": f.spec.__dict__, "source": source, "requires": list(f.requires)})
        dataset = self.config.model_dump(
            mode="json", include={"feed", "start", "symbols", "grid_minutes", "triple_barrier_width"}
        )
        if self.config.label_round_trip_bps is not None:  # unset: existing sets keep their hashes
            dataset["label_round_trip_bps"] = self.config.label_round_trip_bps
        payload = json.dumps(
            {"kind": self.kind.value, "features": items, "dataset": dataset}, sort_keys=True, default=str
        )
        return hashlib.sha256(payload.encode()).hexdigest()


def load_feature_set(path: Path) -> FeatureSet:
    return FeatureSet(load_config(path, FeatureSetConfig))


def describe(features: Iterable[Feature]) -> list[dict[str, str]]:
    """Registry metadata as rows (for docs and the CLI)."""
    return [
        {
            "name": f.name,
            "family": f"{f.spec.family.value} {f.spec.family.name.lower()}",
            "kind": f.spec.kind.value,
            "lookback": f.spec.lookback,
            "feed": f.spec.feed,
            "lag": f.spec.availability_lag,
            "cross_sectional": str(f.spec.cross_sectional),
            "doc": f.spec.doc.splitlines()[0],
        }
        for f in features
    ]
