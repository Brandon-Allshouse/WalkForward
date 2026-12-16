"""A synthetic panel where one feature truly predicts the label (and others are noise)."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

from walkforward.data.calendar import MarketCalendar

CAL = MarketCalendar()


def panel(
    start: date = date(2021, 1, 4),
    end: date = date(2022, 12, 30),
    symbols: int = 12,
    signal: float = 0.002,
    seed: int = 0,
) -> pd.DataFrame:
    """Rows every hour from 10:00 to 15:00 ET; `label_60m` = signal * f_good + noise (net of 8 bps)."""
    rng = np.random.default_rng(seed)
    sessions = CAL.sessions(start, end)
    stamps = []
    for d in sessions:
        open_, _ = CAL.open_close(d)
        stamps += [open_ + pd.Timedelta(minutes=29 + 60 * k) for k in range(6)]
    names = [f"S{i:02d}" for i in range(symbols)]
    idx = pd.MultiIndex.from_product([pd.DatetimeIndex(stamps), names], names=["timestamp", "symbol"])
    n = len(idx)
    good = rng.normal(0, 1, n)
    df = pd.DataFrame(
        {"f_good": good, "f_noise": rng.normal(0, 1, n), "f_twin": good + rng.normal(0, 0.05, n),
         "f_sparse": np.where(rng.random(n) < 0.8, np.nan, rng.normal(0, 1, n))},
        index=idx,
    )  # fmt: skip
    df["label_60m"] = signal * good + rng.normal(0, 0.004, n) - 0.0008
    ts = pd.DatetimeIndex(idx.get_level_values("timestamp"))
    df["label_end_60m"] = ts + pd.Timedelta(minutes=61)
    return df
