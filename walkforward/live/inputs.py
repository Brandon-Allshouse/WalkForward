"""What a live sleeve sees: the bars up to now, built the way the research runner builds them.

Daily sleeves: the cache is brought up to date online (SIP daily bars are final 16 minutes after
the close; corporate actions too), then the window is read exactly as `research.runner.load_inputs`
reads a backtest's inputs (raw bars + point-in-time adjustment factors as of the decision date,
the stock universe, recent corporate actions). Same code, same feed: training/serving parity (§3.5).

Intraday sleeves: today's complete IEX bars polled over REST (`data.live_bars`), plus the previous
sessions from the cache when the strategy needs warm-up history.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol

import pandas as pd

from walkforward.config import RunConfig, SystemConfig
from walkforward.data.bars import Feed, Timeframe
from walkforward.data.live_bars import LiveBars
from walkforward.data.service import DataContext, resolve_symbols
from walkforward.research.runner import load_inputs, resolve, run_symbols, strategy_env
from walkforward.strategies.base import ADJ_FACTOR, StrategyEnv

EXTRA_SESSIONS = 10  # history beyond the strategy's own warm-up, for lookback signals


@dataclass(frozen=True)
class Window:
    bars: pd.DataFrame  # raw bars + ADJ_FACTOR, indexed [timestamp, symbol]
    env: StrategyEnv


class SleeveData(Protocol):
    def window(self, run: RunConfig, feed: Feed, session: date, now: datetime) -> Window: ...


class CacheData:
    """Live windows from the bar cache (kept current online) and REST polling."""

    def __init__(self, ctx: DataContext, system: SystemConfig, live: LiveBars | None = None) -> None:
        self.ctx = ctx
        self.system = system
        self.live = live

    def refresh(self, run: RunConfig, feed: Feed, start: date, end: date) -> None:
        """Fetch whatever the cache lacks for `run` on `feed` over `[start, end]` (plus its warm-up)."""
        r = run.model_copy(update={"start": start, "end": end, "feed": feed})
        resolved = resolve(r, self.system, today=end, include_holdout=True)
        cal = self.ctx.calendar
        first = cal.offset_sessions(start, -run.warmup_sessions) if run.warmup_sessions else start
        symbols = run_symbols(self.ctx, resolved)
        self.ctx.cache.get_bars(symbols, first, end, r.timeframe, feed=feed)
        if r.timeframe is not Timeframe.DAY1:  # adjustment factors come from the same feed's daily bars
            self.ctx.cache.get_bars(symbols, first, end, Timeframe.DAY1, feed=feed)
        bench = self.system.research.benchmark
        self.ctx.cache.get_bars([bench], first, end, Timeframe.DAY1, feed=Feed.SIP)
        self.ctx.actions.ensure([*symbols, bench], first, end)

    def _history(
        self, run: RunConfig, feed: Feed, start: date, end: date
    ) -> tuple[pd.DataFrame, StrategyEnv]:
        self.refresh(run.model_copy(update={"warmup_sessions": 0}), feed, start, end)
        r = run.model_copy(update={"start": start, "end": end, "feed": feed, "warmup_sessions": 0})
        resolved = resolve(r, self.system, today=end, include_holdout=True)
        inputs = load_inputs(self.ctx, resolved)
        return inputs.bars, strategy_env(resolved, inputs)

    def window(self, run: RunConfig, feed: Feed, session: date, now: datetime) -> Window:
        cal = self.ctx.calendar
        start = cal.offset_sessions(session, -(run.warmup_sessions + EXTRA_SESSIONS))
        if run.timeframe is Timeframe.DAY1:
            bars, env = self._history(run, feed, start, session)
            return Window(bars, env)
        if self.live is None:
            raise ValueError("intraday sleeves need live bar polling")
        symbols = resolve_symbols(self.ctx, run.symbols)
        today = self.live.session_bars(symbols, session, now, run.timeframe).copy()
        today[ADJ_FACTOR] = 1.0  # today's prices are today's: no later action can adjust them yet
        if run.warmup_sessions:
            prior, env = self._history(run, feed, start, cal.previous_session(session))
            bars = pd.concat([prior, today]).sort_index()
        else:
            bars = today
            env = StrategyEnv(
                symbols=tuple(symbols),
                calendar=cal,
                max_position_fraction=run.resolved_portfolio(self.system.portfolio).max_position_fraction,
                shorting_enabled=run.resolved_portfolio(self.system.portfolio).shorting_enabled,
                bar=run.timeframe.length,
            )
        return Window(bars, env)
