"""Parameter grids (`sweep:` in a run config) for sensitivity checks and walk-forward selection."""

from __future__ import annotations

import itertools
from collections.abc import Mapping, Sequence
from typing import Any


def grid(base: Mapping[str, Any], sweep: Mapping[str, Sequence[Any]]) -> list[dict[str, Any]]:
    """Every combination of the swept values, on top of the base parameters (just the base if no sweep)."""
    keys = list(sweep)
    if not keys:
        return [dict(base)]
    return [
        {**base, **dict(zip(keys, combo, strict=True))}
        for combo in itertools.product(*(sweep[k] for k in keys))
    ]


def label(params: Mapping[str, Any], keys: Sequence[str]) -> str:
    """Short text for the swept parameters of one grid point, e.g. `entry_z=2.0, lookback_bars=60`."""
    return ", ".join(f"{k}={params.get(k)}" for k in keys) or "base"
