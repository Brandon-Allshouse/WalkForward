"""A synthetic market whose feature values can be worked out by hand.

25 full sessions from 2027-01-04 (no holidays inside except MLK day, skipped by the calendar).
Session k (0-based), minute m (0..389): close = 100 + k + 0.01 m; open = previous minute's close
(the first minute opens at its own close); high/low = close +/- 0.02; volume 1000; trade count 10;
vwap = close; adjustment factor 1. Session close = 100 + k + 3.89.
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

from walkforward.data.bars import Timeframe
from walkforward.data.calendar import MarketCalendar
from walkforward.features.base import Kind, SymbolFrame, minute_grid
from walkforward.strategies.base import ADJ_FACTOR

CAL = MarketCalendar()
SESSIONS = CAL.sessions(date(2027, 1, 4), date(2027, 2, 12))[:25]


def price(k: int, m: int) -> float:
    return 100 + k + 0.01 * m


def raw_bars(sessions: list[date] = SESSIONS, skip: set[tuple[int, int]] | None = None) -> pd.DataFrame:
    rows = []
    for k, d in enumerate(sessions):
        for m, ts in enumerate(CAL.bar_starts(d, Timeframe.MIN1)):
            if skip and (k, m) in skip:
                continue
            c = price(k, m)
            o = price(k, m - 1) if m else c
            rows.append(
                {"timestamp": ts, "open": o, "high": c + 0.02, "low": c - 0.02, "close": c,
                 "volume": 1000.0, "vwap": c, "trade_count": 10.0, ADJ_FACTOR: 1.0}
            )  # fmt: skip
    return pd.DataFrame(rows).set_index("timestamp")


def frame(sessions: list[date] = SESSIONS, skip: set[tuple[int, int]] | None = None) -> SymbolFrame:
    return SymbolFrame(minute_grid(raw_bars(sessions, skip), CAL), Kind.INTRADAY)


def at(f: SymbolFrame, k: int, m: int) -> int:
    """Row position of session k, minute m."""
    return k * 390 + m


def noisy_bars(seed: int = 3, sessions: int = 25) -> pd.DataFrame:
    """A random walk with sparse minutes (for truncation tests)."""
    rng = np.random.default_rng(seed)
    rows = []
    price_ = 50.0
    for d in CAL.sessions(date(2027, 1, 4), date(2027, 3, 31))[:sessions]:
        for ts in CAL.bar_starts(d, Timeframe.MIN1):
            price_ *= np.exp(rng.normal(0, 0.001))
            if rng.random() < 0.15:  # IEX-like empty minutes
                continue
            rows.append(
                {"timestamp": ts, "open": price_ * (1 + rng.normal(0, 2e-4)), "high": price_ * 1.001,
                 "low": price_ * 0.999, "close": price_, "volume": float(rng.integers(100, 5000)),
                 "vwap": price_, "trade_count": float(rng.integers(1, 40)), ADJ_FACTOR: 1.0}
            )  # fmt: skip
    return pd.DataFrame(rows).set_index("timestamp")
