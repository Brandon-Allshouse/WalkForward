"""Shared fixtures for the events tests: a fake cache and a small universe."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pandas as pd
import pytest

from tests.events.test_opening import CAL, minute_bars
from walkforward.config import load_system_config
from walkforward.data.bars import Feed, Timeframe, daily_timestamp
from walkforward.data.corporate_actions import CacheMissError

REPO = Path(__file__).resolve().parents[2]
DAYS = CAL.sessions(date(2027, 1, 4), date(2027, 1, 15))


class FakeCache:
    """Minute bars for A (every session) and B (none: no rows); daily closes of 10 for both; C is missing."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, date, date, Timeframe, Feed]] = []

    def get_bars(
        self, symbols: list[str], start: date, end: date, tf: Timeframe, *, feed: Feed, offline: bool
    ) -> pd.DataFrame:
        (symbol,) = symbols
        assert offline
        self.calls.append((symbol, start, end, tf, feed))
        if symbol == "C":
            raise CacheMissError(f"{symbol} not cached")
        days = CAL.sessions(start, end)
        if tf is Timeframe.DAY1:
            idx = pd.MultiIndex.from_arrays(
                [[daily_timestamp(d) for d in days], [symbol] * len(days)], names=["timestamp", "symbol"]
            )
            # the official (SIP) tape trades 40x what IEX does
            return pd.DataFrame({"close": 10.0, "volume": 4_000.0 if feed is Feed.SIP else 100.0}, index=idx)
        if symbol == "B":
            return pd.DataFrame(columns=["open", "high", "low", "close", "volume", "vwap"],
                                index=pd.MultiIndex.from_arrays([[], []], names=["timestamp", "symbol"]))  # fmt: skip
        frames = [minute_bars(d, [(10.0, 10.5, 9.9, 10.4, 100.0)] * 3) for d in days]
        bars = pd.concat(frames)
        return bars.assign(symbol=symbol).set_index("symbol", append=True)


def actions_for(symbols: list[str]) -> pd.DataFrame:
    rows: list[dict[str, Any]] = [
        {"symbol": "A", "ex_date": date(2027, 1, 12), "kind": "spinoff", "ratio": 1.0, "amount": 0.0},
        # a recorded 2:1 split the prices don't show (A keeps trading at 10): flagged by the guard
        {"symbol": "A", "ex_date": date(2027, 1, 14), "kind": "split", "ratio": 2.0, "amount": 0.0},
    ]
    return pd.DataFrame(
        [r for r in rows if r["symbol"] in symbols], columns=["symbol", "ex_date", "kind", "ratio", "amount"]
    )


@pytest.fixture
def scan_env(tmp_path: Path):  # type: ignore[no-untyped-def]
    system = load_system_config(REPO / "configs" / "system.yaml")
    events = system.events.model_copy(
        update={"start": DAYS[0], "store_dir": tmp_path / "events", "lookback": 2}
    )
    universe = system.universe.model_copy(update={"core": ["SPYX"]})
    system = system.model_copy(update={"events": events, "universe": universe})
    (tmp_path / "universe").mkdir()
    pd.DataFrame(
        {
            "effective_date": [date(2027, 1, 1), date(2027, 1, 1), date(2027, 1, 1), date(2027, 1, 11)],
            "symbol": ["A", "B", "C", "B"],
        }
    ).to_parquet(tmp_path / "universe" / "universe.parquet")  # fmt: skip  (A and C leave on the 11th)
    cache = FakeCache()
    ctx = SimpleNamespace(root=tmp_path, calendar=CAL, cache=cache, actions=SimpleNamespace(read=actions_for))
    return system, ctx, cache
