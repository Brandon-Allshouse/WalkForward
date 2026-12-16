"""Purged, embargoed k-fold cross-validation for overlapping labels (SPEC §6.4, López de Prado).

Samples are rows with a decision time `t` and a label end time `e` (the information a label
uses runs from `t` to `e`). Folds are contiguous blocks in time (rows at one timestamp never
split). For each test block spanning `[t_first, e_last]`, training keeps only samples whose
`[t, e]` doesn't overlap it (**purging**) and drops samples that start within `embargo` after
it (**embargo**: serial correlation leaks information forward).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class Fold:
    train: np.ndarray  # row positions
    test: np.ndarray


def purged_kfold(
    times: pd.DatetimeIndex, ends: pd.DatetimeIndex, n_splits: int, embargo: pd.Timedelta | None = None
) -> list[Fold]:
    """`n_splits` folds over the rows (in any order); returns row positions."""
    gap = 0 if embargo is None else embargo.value
    if n_splits < 2:
        raise ValueError("n_splits must be >= 2")
    if len(times) != len(ends):
        raise ValueError("times and ends must have the same length")
    t = pd.DatetimeIndex(times).as_unit("ns").asi8  # pandas may hold us or ns: always compare in ns
    # A missing end: the label ends at its start.
    e = np.where(pd.isna(ends), t, pd.DatetimeIndex(ends).as_unit("ns").asi8)
    unique = np.unique(t)
    if len(unique) < n_splits:
        raise ValueError(f"only {len(unique)} distinct times for {n_splits} folds")
    blocks = np.array_split(unique, n_splits)
    folds = []
    for block in blocks:
        test = np.flatnonzero((t >= block[0]) & (t <= block[-1]))
        start, stop = int(np.min(t[test])), int(np.max(e[test]))
        overlaps = (t <= stop) & (e >= start)
        embargoed = (t > stop) & (t <= stop + gap)
        train = np.flatnonzero(~overlaps & ~embargoed)
        folds.append(Fold(train, test))
    return folds
