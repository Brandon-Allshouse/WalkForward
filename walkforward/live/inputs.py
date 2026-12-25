"""What a live sleeve sees: the bars up to now, built the way the research runner builds them.

Daily sleeves: the cache is brought up to date online (SIP daily bars are final 16 minutes after
the close; corporate actions too), then the window is read exactly as `research.runner.load_inputs`
reads a backtest's inputs (raw bars + point-in-time adjustment factors as of the decision date,
the stock universe, recent corporate actions). Same code, same feed: training/serving parity (§3.5).

Intraday sleeves: today's complete IEX bars polled over REST (`data.live_bars`), plus the previous
sessions from the cache when the strategy needs warm-up history.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol, TypeVar

import pandas as pd

from walkforward.config import RunConfig, SystemConfig
from walkforward.data.bars import Feed, Timeframe
from walkforward.data.corporate_actions import normalize_actions, share_changes
from walkforward.data.live_bars import LiveBars
from walkforward.data.service import DataContext, resolve_symbols
from walkforward.data.sources.alpaca import AlpacaActionSource
from walkforward.research.runner import adjustment_factor, load_inputs, resolve, run_symbols, strategy_env
from walkforward.strategies.base import ADJ_FACTOR, StrategyEnv

T = TypeVar("T")

EXTRA_SESSIONS = 10  # history beyond the strategy's own warm-up, for lookback signals


@dataclass(frozen=True)
class Window:
    bars: pd.DataFrame  # raw bars + ADJ_FACTOR, indexed [timestamp, symbol]
    env: StrategyEnv


def within(seconds: float, ask: Callable[[], T]) -> T:
    """`ask()`, or a TimeoutError after `seconds`: HTTP timeouts count each step of a request, not all of it.
    A thread left behind ends by itself and can't keep the program from stopping."""
    done: list[T] = []
    failed: list[Exception] = []

    def work() -> None:
        try:
            done.append(ask())
        except Exception as exc:
            failed.append(exc)

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    thread.join(seconds)
    if failed:
        raise failed[0]
    if not done:
        raise TimeoutError(f"no answer in {seconds:g} s")
    return done[0]


class SleeveData(Protocol):
    def window(self, run: RunConfig, feed: Feed, session: date, now: datetime) -> Window: ...

    def warm(self, run: RunConfig, feed: Feed, session: date) -> None: ...

    def share_changes(
        self, symbols: Sequence[str], start: date, end: date, seconds: float
    ) -> pd.DataFrame: ...


class CacheData:
    """Live windows from the bar cache (kept current online) and REST polling."""

    def __init__(self, ctx: DataContext, system: SystemConfig, live: LiveBars | None = None) -> None:
        self.ctx = ctx
        self.system = system
        self.live = live
        # intraday warm-up history: the previous sessions don't change during the day, so they are
        # loaded once per (strategy, feed, session) and reused by every poll
        self._prior: dict[tuple[str, Feed, date], tuple[pd.DataFrame, StrategyEnv]] = {}

    def refresh(self, run: RunConfig, feed: Feed, start: date, end: date) -> None:
        """Fetch whatever the cache lacks for `run` on `feed` over `[start, end]` (plus its warm-up).

        `ensure` is the fetching half of `get_bars`; the bars themselves are read by `load_inputs`."""
        r = run.model_copy(update={"start": start, "end": end, "feed": feed})
        resolved = resolve(r, self.system, today=end, include_holdout=True)
        cal = self.ctx.calendar
        first = cal.offset_sessions(start, -run.warmup_sessions) if run.warmup_sessions else start
        symbols = run_symbols(self.ctx, resolved)
        self.ctx.cache.ensure(symbols, first, end, r.timeframe, feed)
        if r.timeframe is not Timeframe.DAY1:  # adjustment factors come from the same feed's daily bars
            self.ctx.cache.ensure(symbols, first, end, Timeframe.DAY1, feed)
        bench = self.system.research.benchmark
        self.ctx.cache.ensure([bench], first, end, Timeframe.DAY1, Feed.SIP)
        self.ctx.actions.ensure([*symbols, bench], first, end)

    def _history_as_of(
        self, run: RunConfig, feed: Feed, start: date, session: date
    ) -> tuple[pd.DataFrame, StrategyEnv]:
        """The sessions before `session`, adjusted as of `session`: a split or dividend going ex today
        must rescale the history, or today's raw prices look like a jump against it (the training set
        adjusts as of each decision date the same way)."""
        prev = self.ctx.calendar.previous_session(session)
        bars, env = self._history(run, feed, start, prev)
        if bars.empty:
            return bars, env
        symbols = list(bars.index.get_level_values("symbol").unique())
        self.ctx.actions.ensure(symbols, start, session)
        actions = self.ctx.actions.read(symbols)
        bars = bars.copy()
        bars[ADJ_FACTOR] = adjustment_factor(
            self.ctx, bars, actions, run.timeframe, feed, start, prev, as_of=session
        )
        return bars, env

    def _history(
        self, run: RunConfig, feed: Feed, start: date, end: date
    ) -> tuple[pd.DataFrame, StrategyEnv]:
        self.refresh(run.model_copy(update={"warmup_sessions": 0}), feed, start, end)
        r = run.model_copy(update={"start": start, "end": end, "feed": feed, "warmup_sessions": 0})
        resolved = resolve(r, self.system, today=end, include_holdout=True)
        inputs = load_inputs(self.ctx, resolved, endings=False)  # for backtests only: a decision needs none
        return inputs.bars, strategy_env(resolved, inputs)

    def _prior_for(self, run: RunConfig, feed: Feed, session: date) -> tuple[pd.DataFrame, StrategyEnv]:
        """An intraday sleeve's warm-up history (the sessions before `session`), loaded once a day."""
        key = (run.name, feed, session)
        if key not in self._prior:
            start = self.ctx.calendar.offset_sessions(session, -(run.warmup_sessions + EXTRA_SESSIONS))
            self._prior = {k: v for k, v in self._prior.items() if k[2] == session}  # drop older days
            self._prior[key] = self._history_as_of(run, feed, start, session)
        return self._prior[key]

    def warm(self, run: RunConfig, feed: Feed, session: date) -> None:
        """Load an intraday sleeve's warm-up history before the open: the first load takes minutes
        (refresh, adjustment, features), and the single job worker would block every sleeve meanwhile."""
        if run.timeframe is not Timeframe.DAY1 and run.warmup_sessions:
            self._prior_for(run, feed, session)

    def share_changes(self, symbols: Sequence[str], start: date, end: date, seconds: float) -> pd.DataFrame:
        """Splits and symbol changes going ex in `[start, end]`, asked now, or an error within `seconds`.
        A failed call is repeated after 1, 2, 4 ... seconds while there is time: about four calls in 10 s.

        Not through the action store: it asks again only every few hours (`data.actions_recheck_hours`), so a
        split entered since then would stay hidden, and its database can be busy."""
        http = self.ctx.alpaca_http
        if http is None:
            raise ValueError("a check for splits needs an online data context")
        stop = time.monotonic() + seconds
        source = AlpacaActionSource(
            http.hurried(0.4 * seconds, going=lambda: time.monotonic() < stop),
            back_days=self.system.data.actions_back_days,
            ahead_days=self.system.data.actions_ahead_days,
        )
        found = within(seconds, lambda: source.fetch_actions(symbols, start, end))
        return share_changes(normalize_actions(found))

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
            prior, env = self._prior_for(run, feed, session)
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
