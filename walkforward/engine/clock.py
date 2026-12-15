"""The backtest clock: every distinct bar timestamp, in order, with session context (SPEC §4)."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd

from walkforward.data.bars import session_dates


@dataclass(frozen=True)
class Tick:
    """One step of the clock."""

    index: int
    timestamp: pd.Timestamp
    session: date
    next_timestamp: pd.Timestamp | None  # the next bar time anywhere in the data (None at the end)
    next_session: date | None

    @property
    def last_of_session(self) -> bool:
        """True if the next bar belongs to a later session (or there is none)."""
        return self.next_session != self.session


class Clock:
    """Iterates timestamps (int64 nanoseconds since the epoch, sorted, unique) across all symbols."""

    def __init__(self, timestamps: np.ndarray) -> None:
        if len(timestamps) and np.any(np.diff(timestamps) <= 0):
            raise ValueError("clock timestamps must be strictly increasing")
        self._ts = pd.DatetimeIndex(pd.to_datetime(timestamps, unit="ns", utc=True))
        self._sessions = list(session_dates(self._ts))
        self._stamps: list[pd.Timestamp] = list(self._ts)  # built once: indexing the index is slow

    def __len__(self) -> int:
        return len(self._ts)

    @property
    def sessions(self) -> list[date]:
        """Distinct sessions, in order."""
        return list(dict.fromkeys(self._sessions))

    def __iter__(self) -> Iterator[Tick]:
        n = len(self._ts)
        for i in range(n):
            nxt = i + 1 < n
            yield Tick(
                i,
                self._stamps[i],
                self._sessions[i],
                self._stamps[i + 1] if nxt else None,
                self._sessions[i + 1] if nxt else None,
            )
