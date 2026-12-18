"""Regime gate: let a strategy open positions only when the market regime suits it.

`strategy: gated_<inner>` in a run config (e.g. `gated_xs_reversal`) wraps the inner strategy. Its
params are the inner strategy's (so sweeps and walk-forward work unchanged) plus a `regime:` block:

    regime: {signal: trend, symbol: SPY, window: 200, threshold: 0.0}

The gate's state for session d comes from daily closes up to the session *before* d, so it is known
before d's open (no lookahead on any bar size; on daily bars it is one session more conservative than
the decision would need).

When the gate is off the wrapped strategy still runs (its state keeps updating) but **no new exposure
is opened**: orders that would open, grow or flip a position are dropped, target weights of flat
symbols are dropped, and held symbols keep at most their current weight. Exits always pass: stops,
the strategy's own exits and the end-of-day flatten. So a gate never forces a sale; for a
rebalancing strategy such as xs_reversal, closing happens at its next scheduled rebalance (names it
no longer picks are sold).

While the signal is unknown (warm-up, not enough history) the gate is on: the strategy trades as if
ungated, so a short history never silently turns into cash.
"""

from __future__ import annotations

import functools
from datetime import date
from typing import Any, ClassVar, Literal

import numpy as np
import pandas as pd
from pydantic import Field, create_model

from walkforward.data.bars import session_dates
from walkforward.data.universe import members_on
from walkforward.engine.dataview import DataView
from walkforward.engine.orders import Order
from walkforward.features.regime_daily import (
    breadth,
    daily_closes,
    drawdown,
    lag_one_session,
    realized_vol,
    trailing_rank,
    trend_gap,
)
from walkforward.strategies.base import (
    Context,
    Decision,
    ParamStrategy,
    StrategyEnv,
    StrategyParams,
)

REGIME_ON = "regime_on"  # 1.0 on, 0.0 off, NaN unknown (treated as on)
REGIME_VALUE = "regime_value"  # the signal the gate compares, as known before the session
PREFIX = "gated_"

Signal = Literal["trend", "vol", "vol_rank", "breadth", "drawdown"]
# signals compared "value > threshold" to be on; the others are on below the threshold
ON_ABOVE: frozenset[str] = frozenset({"trend", "breadth", "drawdown"})


class RegimeGateParams(StrategyParams):
    """One gate. On when:

    - trend: close / SMA(window) - 1 > threshold (e.g. 0: above the 200-day average)
    - vol: annualized `window`-day realized volatility < threshold (e.g. 0.25)
    - vol_rank: that volatility's rank in its last `rank_window` sessions < threshold (e.g. 0.8)
    - breadth: share of the run's symbols (members, for universe strategies) above their SMA(window)
      > threshold (e.g. 0.5)
    - drawdown: close / highest close of the last `window` sessions - 1 > threshold (e.g. -0.10)

    trend, vol, vol_rank and drawdown read `symbol`'s closes; breadth reads every symbol's.
    """

    signal: Signal
    window: int = Field(ge=2)
    threshold: float
    symbol: str = "SPY"
    rank_window: int = Field(default=252, ge=2)
    min_symbols: int = Field(default=5, ge=1)
    periods_per_year: int = Field(default=252, ge=1)


def gate_values(
    closes: pd.DataFrame, p: RegimeGateParams, members: Any = None
) -> tuple[pd.Series, pd.Series]:
    """(value, on) per session, both as known *before* that session's open (lagged one session).

    `on` is 1.0 / 0.0, NaN where the value is unknown."""
    if p.signal == "breadth":
        raw = breadth(closes, p.window, p.min_symbols, members)
    else:
        if p.symbol not in closes.columns:
            raise ValueError(f"regime gate needs {p.symbol}'s bars (not in the run's data)")
        close = closes[p.symbol].dropna()
        if p.signal == "trend":
            raw = trend_gap(close, p.window)
        elif p.signal == "drawdown":
            raw = drawdown(close, p.window)
        else:
            raw = realized_vol(close, p.window, p.periods_per_year)
            if p.signal == "vol_rank":
                raw = trailing_rank(raw, p.rank_window)
        raw = raw.reindex(closes.index)
    value = lag_one_session(raw.reindex(closes.index))
    on = (value > p.threshold) if p.signal in ON_ABOVE else (value < p.threshold)
    return value, on.astype(float).where(value.notna())


class RegimeGated(ParamStrategy[Any]):
    """Base of the generated `gated_<inner>` strategies (see `gated_class`)."""

    inner_cls: ClassVar[type[ParamStrategy[Any]]]

    def __init__(self, params: Any, env: StrategyEnv | None = None) -> None:
        super().__init__(params, env)
        inner_params = self.inner_cls.params_model.model_validate(params.model_dump(exclude={"regime"}))
        self.inner = self.inner_cls(inner_params, self.env)
        self.gate: RegimeGateParams = params.regime
        self.horizon = self.inner.horizon
        self.sessions_on = 0
        self.sessions_off = 0
        self._last_session: date | None = None

    def required_symbols(self) -> list[str]:
        extra = [] if self.gate.signal == "breadth" else [self.gate.symbol]
        return list(dict.fromkeys(self.inner.required_symbols() + extra))

    def _members(self) -> Any:
        universe = self.env.universe
        if universe is None or not self.inner.needs_universe:
            return None
        cache: dict[date, set[str]] = {}

        def members(day: date) -> set[str]:
            if day not in cache:
                cache[day] = set(members_on(universe, day))
            return cache[day]

        return members

    def prepare(self, bars: pd.DataFrame) -> pd.DataFrame:
        inner = self.inner.prepare(bars)
        closes = daily_closes(bars)
        value, on = gate_values(closes, self.gate, self._members())
        days = session_dates(pd.DatetimeIndex(bars.index.get_level_values("timestamp")))
        out = pd.DataFrame(
            {
                REGIME_VALUE: value.reindex(days).to_numpy(dtype=float),
                REGIME_ON: on.reindex(days).to_numpy(dtype=float),
            },
            index=bars.index,
        )
        return out if inner is None else pd.concat([inner, out], axis=1)

    def on_start(self, ctx: Context) -> None:
        self.inner.on_start(ctx)

    def on_end(self, ctx: Context) -> None:
        self.inner.on_end(ctx)

    def is_on(self, data: DataView) -> bool:
        values = data.cross_section(REGIME_ON).values[REGIME_ON]
        known = values[np.isfinite(values)]
        return bool(known[0] > 0) if len(known) else True

    def on_bar(self, ctx: Context, data: DataView) -> Decision:
        decision = self.inner.on_bar(ctx, data)
        on = self.is_on(data)
        if ctx.session != self._last_session:
            self._last_session = ctx.session
            if on:
                self.sessions_on += 1
            else:
                self.sessions_off += 1
        return decision if on else block_entries(decision, ctx, data)


def _reduces(order: Order, position: float) -> bool:
    """True if the order only shrinks the position toward zero (never past it: no flip)."""
    return position != 0 and order.side.sign * position < 0 and order.quantity <= abs(position) + 1e-9


def block_entries(decision: Decision, ctx: Context, data: DataView) -> Decision:
    """The decision without anything that opens or grows a position (exits pass unchanged)."""
    if decision is None:
        return None
    if isinstance(decision, dict):
        closes = data.cross_section("close")
        out: dict[str, float] = {}
        for symbol, target in decision.items():
            qty = ctx.position(symbol)
            if qty == 0 or target == 0 or np.sign(target) != np.sign(qty):
                continue  # flat stays flat; a flip is cut to a close (left out = closed)
            price = closes.get(symbol, "close")
            if price is None or not np.isfinite(price) or ctx.equity <= 0:
                current = abs(target)  # can't price it now: keep the target, never above it
            else:
                current = abs(qty) * price / ctx.equity
            out[symbol] = float(np.sign(target)) * min(abs(target), current)
        return out
    return [o for o in decision if _reduces(o, ctx.position(o.symbol))]


@functools.cache
def gated_class(inner: type[ParamStrategy[Any]]) -> type[ParamStrategy[Any]]:
    """The `gated_<inner.name>` strategy class: the inner params plus a required `regime` block."""
    params_model = create_model(
        f"Gated{inner.__name__}Params",
        __base__=inner.params_model,
        regime=(RegimeGateParams, ...),
    )
    attrs: dict[str, Any] = {
        "name": f"{PREFIX}{inner.name}",
        "horizon": inner.horizon,
        "needs_universe": inner.needs_universe,
        "params_model": params_model,
        "inner_cls": inner,
        "__doc__": f"{inner.__name__} behind a regime gate.",
    }
    return type(f"Gated{inner.__name__}", (RegimeGated,), attrs)


def is_gated(key: str) -> bool:
    return key.startswith(PREFIX)


def inner_key(key: str) -> str:
    return key.removeprefix(PREFIX)
