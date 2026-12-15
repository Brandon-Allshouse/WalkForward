"""Shared checks for strategy features."""

from __future__ import annotations

from collections.abc import Callable, Sequence

import pandas as pd

from walkforward.strategies.base import Strategy


def assert_causal(make: Callable[[], Strategy], bars: pd.DataFrame, cuts: Sequence[int]) -> None:
    """Truncation test (SPEC §13): features recomputed on data cut at any bar equal the full run's."""
    full = make().prepare(bars)
    assert full is not None
    stamps = bars.index.get_level_values("timestamp").unique().sort_values()
    for k in cuts:
        cut = stamps[k]
        part = bars[bars.index.get_level_values("timestamp") <= cut]
        short = make().prepare(part)
        assert short is not None
        expected = full.loc[part.index]
        pd.testing.assert_frame_equal(short, expected, check_exact=False, rtol=1e-12, atol=1e-12)
