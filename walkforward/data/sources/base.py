"""Interfaces every data source implements, so the cache and tests can swap them freely."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime
from enum import StrEnum
from typing import Protocol

import pandas as pd

from walkforward.data.bars import Feed, Timeframe


class SourceError(RuntimeError):
    """A data source failed in a way retrying won't fix (bad keys, bad request, unsupported query)."""


class ActionKind(StrEnum):
    """Corporate actions we model. Only splits and cash dividends change adjustment factors."""

    SPLIT = "split"  # forward/reverse splits and stock dividends; ratio = new shares per old share
    DIVIDEND = "dividend"  # cash dividend; amount per share
    SPINOFF = "spinoff"  # flagged (explains price jumps, blocks trading) but not price-adjusted
    OTHER = "other"  # mergers, name changes, ...: flagged only


# Columns of a corporate-actions frame.
ACTION_COLUMNS: tuple[str, ...] = ("id", "symbol", "ex_date", "kind", "ratio", "amount", "detail")


def empty_actions() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "id": pd.Series([], dtype=object),
            "symbol": pd.Series([], dtype=object),
            "ex_date": pd.Series([], dtype=object),
            "kind": pd.Series([], dtype=object),
            "ratio": pd.Series([], dtype="float64"),
            "amount": pd.Series([], dtype="float64"),
            "detail": pd.Series([], dtype=object),
        }
    )


class BarSource(Protocol):
    """Fetches raw (unadjusted) bars."""

    @property
    def name(self) -> str: ...

    @property
    def feed(self) -> Feed: ...

    @property
    def calls(self) -> int:
        """API calls made so far (page requests count individually)."""
        ...

    def fetch_bars(
        self, symbols: Sequence[str], start: datetime, end: datetime, timeframe: Timeframe
    ) -> pd.DataFrame:
        """Bars with `start <= timestamp < end`, normalized (see `walkforward.data.bars`)."""
        ...


class ActionSource(Protocol):
    """Fetches corporate actions."""

    @property
    def calls(self) -> int: ...

    def fetch_actions(self, symbols: Sequence[str], start: date, end: date) -> pd.DataFrame:
        """Actions with `start <= ex_date <= end`, as `ACTION_COLUMNS`."""
        ...
