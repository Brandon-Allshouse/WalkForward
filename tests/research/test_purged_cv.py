"""Purged, embargoed k-fold: no training label overlaps a test block (SPEC §13)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from walkforward.research.purged_cv import purged_kfold


def sample(n: int = 100, horizon_min: int = 30) -> tuple[pd.DatetimeIndex, pd.DatetimeIndex]:
    t = pd.date_range("2027-01-05 15:00", periods=n, freq="15min", tz="UTC")
    return t, t + pd.Timedelta(minutes=horizon_min)


def test_no_overlap_between_train_labels_and_test() -> None:
    t, e = sample()
    for fold in purged_kfold(t, e, 4):
        test_start, test_end = t[fold.test].min(), e[fold.test].max()
        train_t, train_e = t[fold.train], e[fold.train]
        assert not ((train_t <= test_end) & (train_e >= test_start)).any()
        assert set(fold.train).isdisjoint(fold.test)
    assert sum(len(f.test) for f in purged_kfold(t, e, 4)) == 100


def test_hand_computed_purge_and_embargo() -> None:
    t, e = sample(8, horizon_min=30)  # labels span two later decisions
    folds = purged_kfold(t, e, 2)
    # Test = rows 4..7 (15:00+60m .. +105m). Rows 2, 3 end at or after row 4's start: purged.
    assert list(folds[1].test) == [4, 5, 6, 7]
    assert list(folds[1].train) == [0, 1]
    # Test = rows 0..3 (ends at row 3 + 30 min = row 5's time): rows 4, 5 overlap, 6, 7 remain.
    assert list(folds[0].train) == [6, 7]
    embargoed = purged_kfold(t, e, 2, pd.Timedelta(minutes=15))
    assert list(embargoed[0].train) == [7]


def test_rows_at_one_time_stay_together_and_missing_ends() -> None:
    t = pd.DatetimeIndex(np.repeat(pd.date_range("2027-01-05", periods=6, freq="1h", tz="UTC"), 3))
    e = pd.DatetimeIndex([pd.NaT] * len(t)).tz_localize("UTC")
    folds = purged_kfold(t, e, 3)
    for f in folds:
        assert len(f.test) == 6
        assert len(set(t[f.test])) == 2
        assert len(f.train) == 12


def test_validation() -> None:
    t, e = sample(3)
    with pytest.raises(ValueError, match=">= 2"):
        purged_kfold(t, e, 1)
    with pytest.raises(ValueError, match="same length"):
        purged_kfold(t, e[:2], 2)
    with pytest.raises(ValueError, match="distinct times"):
        purged_kfold(t, e, 4)
