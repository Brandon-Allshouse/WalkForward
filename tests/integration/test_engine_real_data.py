"""Engine checks on the real local cache (milestone 2 "done when"). Run: `pytest -m integration --no-cov`.

Skipped if the cache hasn't been fetched (`wf fetch`), e.g. in CI.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest

from walkforward.config import load_system_config
from walkforward.data.bars import Timeframe
from walkforward.data.corporate_actions import CacheMissError
from walkforward.data.service import DataContext, open_data
from walkforward.engine.backtest import Backtest
from walkforward.engine.dataview import DataView
from walkforward.strategies.base import Context, Decision, Strategy
from walkforward.strategies.buy_hold import BuyAndHold

pytestmark = pytest.mark.integration
REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def ctx(monkeypatch_module: pytest.MonkeyPatch) -> DataContext:
    monkeypatch_module.chdir(REPO_ROOT)
    if not (REPO_ROOT / "data" / "manifest.sqlite").exists():
        pytest.skip("no local data cache")
    return open_data(load_system_config(), None, offline=True)


@pytest.fixture(scope="module")
def monkeypatch_module() -> Iterator[pytest.MonkeyPatch]:
    mp = pytest.MonkeyPatch()
    yield mp
    mp.undo()


def test_buy_and_hold_spy_matches_adjusted_return(ctx: DataContext) -> None:
    start, end = date(2016, 1, 4), date(2026, 12, 14)
    try:
        raw = ctx.cache.get_bars(["SPY"], start, end, offline=True)
        adj = ctx.cache.get_bars(["SPY"], start, end, offline=True, adjusted=True, actions=ctx.actions)
    except CacheMissError:
        pytest.skip("SPY daily not cached")
    cfg = load_system_config()
    r = Backtest(BuyAndHold("SPY"), raw, portfolio=cfg.portfolio, actions=ctx.actions.read(["SPY"])).run()
    # Bought at the second session's open (decided at the first close); adjusted series reinvests.
    benchmark = adj["close"].iloc[-1] / adj["open"].iloc[1] - 1
    wealth_gap = (1 + r.total_return) / (1 + benchmark) - 1
    assert abs(wealth_gap) < 0.005  # within costs, whole-share cash and next-open reinvestment


class Momentum(Strategy):
    """A busy intraday strategy for the speed check: 5% in each ETF whose last 30 minutes rose."""

    name = "speed_check"
    horizon = "intraday"

    def on_bar(self, ctx: Context, data: DataView) -> Decision:
        if ctx.timestamp.minute % 15:
            return None
        targets = {}
        for s in data.symbols:
            closes = data.values(s, n=31)
            if len(closes) == 31 and closes[-1] > closes[0]:
                targets[s] = 0.05
        return targets


def test_two_years_of_minute_bars_runs_in_minutes(ctx: DataContext) -> None:
    symbols = list(load_system_config().universe.core)
    try:
        bars = ctx.cache.get_bars(symbols, date(2023, 1, 1), date(2024, 12, 31), Timeframe.MIN1, offline=True)
    except CacheMissError:
        pytest.skip("core minute bars not cached")
    r = Backtest(Momentum(), bars).run()
    assert r.bars > 2_500_000
    assert len(r.fills) > 1000
    assert r.seconds < 300  # SPEC §4: a few minutes for ~20 symbols x 2 years of minute bars
    print(f"\n{r.bars:,} bars, {len(r.fills):,} fills in {r.seconds:.1f}s")
