"""Shared fixtures for live tests: a system config in a temp dir, fake market data, a clock."""

from __future__ import annotations

import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from walkforward.config import RunConfig, SystemConfig, load_run_config, load_system_config
from walkforward.data.bars import Feed, daily_timestamp, normalize_bars
from walkforward.data.calendar import MarketCalendar
from walkforward.data.corporate_actions import share_changes
from walkforward.data.sources.base import empty_actions
from walkforward.live.inputs import Window
from walkforward.live.oms import OrderManager
from walkforward.live.runner import SleeveRunner
from walkforward.monitoring.alerts import Alerter, FileSink
from walkforward.strategies.base import ADJ_FACTOR, StrategyEnv

CAL = MarketCalendar()


@dataclass
class Clock:
    now: datetime

    def __call__(self) -> datetime:
        return self.now


@dataclass
class FakeData:
    """Serves the part of a prepared bar frame that is complete at `clock.now`."""

    bars: pd.DataFrame
    env: StrategyEnv
    clock: Clock
    calls: list[date] = field(default_factory=list)
    warmed: list[tuple[str, date]] = field(default_factory=list)
    actions: list[dict[str, Any]] = field(default_factory=list)  # corporate actions, for `share_changes`
    asked: list[tuple[list[str], date, date, float]] = field(default_factory=list)
    actions_fail: Exception | None = None

    def warm(self, run: RunConfig, feed: Feed, session: date) -> None:
        self.warmed.append((run.name, session))

    def share_changes(self, symbols: Sequence[str], start: date, end: date, seconds: float) -> pd.DataFrame:
        self.asked.append((list(symbols), start, end, seconds))
        if self.actions_fail is not None:
            raise self.actions_fail
        rows = [a for a in self.actions if a["symbol"] in symbols and start <= a["ex_date"] <= end]
        return share_changes(pd.DataFrame(rows)) if rows else empty_actions()

    def window(self, run: RunConfig, feed: Feed, session: date, now: datetime) -> Window:
        self.calls.append(session)
        ts = pd.DatetimeIndex(self.bars.index.get_level_values("timestamp"))
        if run.timeframe.is_intraday:
            done = ts + pd.Timedelta(minutes=run.timeframe.minutes) <= pd.Timestamp(now)
        else:
            sessions = np.array([t.tz_convert("America/New_York").date() for t in ts])
            done = sessions <= session
        bars = self.bars[done].copy()
        bars[ADJ_FACTOR] = 1.0
        return Window(bars, self.env)


def system_for(tmp_path: Path) -> SystemConfig:
    cfg = load_system_config()
    paper = cfg.paper.model_copy(update={"state_dir": tmp_path / "live", "logs_dir": tmp_path / "logs"})
    return cfg.model_copy(update={"paper": paper})


def alerter_for(tmp_path: Path, clock: Clock) -> Alerter:
    return Alerter(FileSink(tmp_path / "logs" / "alerts.log"), dedupe_minutes=0, now=clock)


def daily_frame(closes: dict[str, list[float]], sessions: list[date]) -> pd.DataFrame:
    rows = []
    for symbol, values in closes.items():
        for d, c in zip(sessions, values, strict=True):
            rows.append(
                {"timestamp": daily_timestamp(d), "symbol": symbol, "open": c, "high": c * 1.01, "low": c * 0.99,
                 "close": c, "volume": 1e6, "vwap": c, "trade_count": 100.0}
            )  # fmt: skip
    return normalize_bars(pd.DataFrame(rows).set_index(["timestamp", "symbol"]))


def minute_frame(symbol: str, session: date, closes: list[float]) -> pd.DataFrame:
    """1-minute bars from the open; bar i has close closes[i], open = previous close."""
    open_, _ = CAL.open_close(session)
    rows = []
    prev = closes[0]
    for i, c in enumerate(closes):
        rows.append(
            {"timestamp": open_ + pd.Timedelta(minutes=i), "symbol": symbol, "open": prev, "high": max(prev, c) + 0.01,
             "low": min(prev, c) - 0.01, "close": c, "volume": 10_000.0, "vwap": c, "trade_count": 50.0}
        )  # fmt: skip
        prev = c
    return normalize_bars(pd.DataFrame(rows).set_index(["timestamp", "symbol"]))


def utc(session: date, hour: int, minute: int = 0, second: int = 0) -> datetime:
    """A New York wall-clock time on `session`, as UTC."""
    ts = pd.Timestamp(
        datetime(session.year, session.month, session.day, hour, minute, second), tz="America/New_York"
    )
    return ts.tz_convert(UTC).to_pydatetime()


@pytest.fixture(autouse=True)
def _no_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    """A `SleeveRunner` doesn't really sleep unless the test passes or sets `sleep`; tests of the waits do. Other
    waits, such as the scheduler's own, are not covered. The database of an `OrderManager` doesn't wait for the
    disk, which matters only if the computer loses power or crashes. Outside the tests both must be on, so that is
    checked first."""
    defaults = SleeveRunner.__init__.__kwdefaults__
    assert defaults is not None
    assert defaults["sleep"] is time.sleep
    monkeypatch.setitem(defaults, "sleep", lambda seconds: None)
    start = OrderManager.__init__

    def without_sync(self: OrderManager, *args: Any, **kw: Any) -> None:
        start(self, *args, **kw)
        assert self._db.execute("PRAGMA synchronous").fetchone()[0] == 2  # FULL
        self._db.execute("PRAGMA synchronous=OFF")

    monkeypatch.setattr(OrderManager, "__init__", without_sync)


@pytest.fixture
def xs_run() -> RunConfig:
    run = load_run_config(Path("configs/strategies/xs_reversal.yaml"))
    params = {**run.params, "lookback_sessions": 1, "n_long": 2, "hold_sessions": 1, "min_price": 1.0}
    return run.model_copy(update={"params": params})


@pytest.fixture
def orb_run() -> RunConfig:
    return load_run_config(Path("configs/strategies/orb.yaml"))
