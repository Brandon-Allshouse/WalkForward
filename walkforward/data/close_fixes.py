"""Corrections of wrong daily closes in the vendor's SIP bars, applied when bars are read.

On a few days, most of them in March 2020, Alpaca's daily close is not the listing exchange's official closing
price (SPY on 2020-03-12: 255.24 instead of 248.11). The table holds the closes that two independent sources
agree on (journal 2026-12-22-daily-closes). Cached files stay as the vendor sent them, and a row only applies
while the cached close is the wrong one it names, so a vendor's own correction wins.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from walkforward.data.bars import session_dates

CLOSE_FIXES = Path("configs/daily_close_fixes.csv")
FIX_COLUMNS = ["symbol", "session", "vendor_close", "close"]


def load_close_fixes(path: Path = CLOSE_FIXES) -> pd.DataFrame:
    """The table. A missing file is an error: silently reading uncorrected prices would go unnoticed."""
    fixes = pd.read_csv(path)[FIX_COLUMNS]
    fixes["session"] = pd.to_datetime(fixes["session"]).dt.date
    if fixes.duplicated(["symbol", "session"]).any() or not (fixes[["vendor_close", "close"]] > 0).all(
        axis=None
    ):
        raise ValueError(f"{path}: one positive close a symbol and session")
    return fixes


def fix_closes(bars: pd.DataFrame, fixes: pd.DataFrame) -> pd.DataFrame:
    """Daily bars with the listed closes replaced; high and low are widened to hold the new close."""
    symbols = bars.index.get_level_values("symbol")
    fixes = fixes[fixes["symbol"].isin(symbols.unique())]
    if fixes.empty:
        return bars
    days = session_dates(pd.DatetimeIndex(bars.index.get_level_values("timestamp")))
    key = pd.MultiIndex.from_arrays([symbols, days])
    table = fixes.set_index(["symbol", "session"]).reindex(key)
    wrong = np.isclose(bars["close"].to_numpy(), table["vendor_close"].to_numpy(dtype=float), rtol=1e-9)
    if not wrong.any():
        return bars
    out = bars.copy()
    close = table["close"].to_numpy(dtype=float)[wrong]
    out.loc[wrong, "close"] = close
    out.loc[wrong, "high"] = np.maximum(out.loc[wrong, "high"].to_numpy(), close)
    out.loc[wrong, "low"] = np.minimum(out.loc[wrong, "low"].to_numpy(), close)
    return out
