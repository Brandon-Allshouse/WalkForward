"""Triple-barrier labels (SPEC §6.1, López de Prado).

From the entry price (next bar's open), watch the closes of the next `horizon` bars in the same
session: +1 if the price first reaches `entry * (1 + width)`, -1 if it first reaches
`entry * (1 - width)`, 0 if neither happens before the time limit. `width` is per row (usually a
multiple of recent volatility scaled to the horizon), so barriers adapt to each symbol's regime.
A touch of both barriers within the same bar counts as the lower one (conservative).
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def triple_barrier(
    grid: pd.DataFrame, decision_rows: np.ndarray, horizon: int, width: np.ndarray
) -> np.ndarray:
    """+1 / -1 / 0 per decision row; NaN where the trade can't be entered or the width is unknown."""
    n = len(grid)
    opens = grid["open"].to_numpy(dtype=float)
    closes = grid["close"].to_numpy(dtype=float)
    session = grid["session"].to_numpy()
    last_of = pd.Series(np.arange(n)).groupby(session).transform("max").to_numpy()
    rows = np.asarray(decision_rows, dtype=np.int64)
    w = np.asarray(width, dtype=float)
    out = np.full(len(rows), np.nan)
    entry_row = rows + 1
    ok = (entry_row <= last_of[rows]) & np.isfinite(w) & (w > 0)
    if not ok.any():
        return out
    r, e = rows[ok], opens[entry_row[ok]]
    upper, lower = e * (1 + w[ok]), e * (1 - w[ok])
    offsets = np.arange(1, horizon + 1)
    path_rows = r[:, None] + offsets[None, :]
    inside = path_rows <= last_of[r][:, None]
    path = np.where(inside, closes[np.minimum(path_rows, n - 1)], np.nan)
    hit_up = path >= upper[:, None]
    hit_dn = path <= lower[:, None]
    first_up = np.where(hit_up.any(axis=1), hit_up.argmax(axis=1), horizon)
    first_dn = np.where(hit_dn.any(axis=1), hit_dn.argmax(axis=1), horizon)
    label = np.where(first_dn <= first_up, -1.0, 1.0)
    label[(first_up == horizon) & (first_dn == horizon)] = 0.0
    out[ok] = label
    return out
