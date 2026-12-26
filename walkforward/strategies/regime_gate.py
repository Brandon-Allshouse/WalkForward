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

Exposure scaling (optional fields; unset, the gate is the on/off switch above). The gate's state is an
exposure multiplier in [0, 1] for the session, from the same lagged signal:

- `mode: switch`: 1 while on, `low_gross` while off (0, the default, is the no-new-exposure rule above);
- `mode: ramp`: `low_gross + (1 - low_gross) * value`, value clipped to [0, 1] (vol_rank or breadth);
- `mode: target_vol` (signal `vol`): `min(1, median / vol)`, floored at `low_gross`, where median is the
  volatility's median over its last `rank_window` sessions (the typical level, not a chosen target);
- `invert: true` swaps on and off (`switch`) or uses `1 - value` (`ramp`).

A multiplier strictly between 0 and 1 scales the strategy's target weights when it rebalances (positions
are not resized in between). The account is long only with gross capped at 1x, so scaling only reduces
exposure. Order-list strategies can't be scaled (their exits are sized to the entry): that is refused.

`regime: null` means ungated (the inner strategy unchanged), so a walk-forward sweep over `regime` can choose
gate or no gate on each training window.
"""

from __future__ import annotations

import functools
from datetime import date
from typing import Any, ClassVar, Literal

import numpy as np
import pandas as pd
from pydantic import (
    Field,
    SerializerFunctionWrapHandler,
    create_model,
    model_serializer,
    model_validator,
)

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
    trailing_median,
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
REGIME_SCALE = "regime_scale"  # exposure multiplier in [0, 1], NaN unknown (treated as 1)
PREFIX = "gated_"

Signal = Literal["trend", "vol", "vol_rank", "breadth", "drawdown"]
# signals compared "value > threshold" to be on; the others are on below the threshold
ON_ABOVE: frozenset[str] = frozenset({"trend", "breadth", "drawdown"})
Mode = Literal["switch", "ramp", "target_vol"]
BOUNDED: frozenset[str] = frozenset({"vol_rank", "breadth"})  # signals with values in [0, 1] (ramp)
# scaling fields at these values are dropped from dumps (configs from before scaling keep their hashes)
SCALING_DEFAULTS: dict[str, Any] = {"mode": "switch", "low_gross": 0.0, "invert": False}


class RegimeGateParams(StrategyParams):
    """One gate. On when:

    - trend: close / SMA(window) - 1 > threshold (e.g. 0: above the 200-day average)
    - vol: annualized `window`-day realized volatility < threshold (e.g. 0.25)
    - vol_rank: that volatility's rank in its last `rank_window` sessions < threshold (e.g. 0.8)
    - breadth: share of the run's symbols (members, for universe strategies) above their SMA(window)
      > threshold (e.g. 0.5)
    - drawdown: close / highest close of the last `window` sessions - 1 > threshold (e.g. -0.10)

    trend, vol, vol_rank and drawdown read `symbol`'s closes; breadth reads every symbol's.

    `mode`, `low_gross` and `invert` scale exposure instead of switching it (module docstring); left at
    their defaults they are dropped from dumps, so gate configs from before scaling keep their hashes.
    """

    signal: Signal
    window: int = Field(ge=2)
    threshold: float | None = None  # required by `switch`, unused by `ramp` and `target_vol`
    symbol: str = "SPY"
    rank_window: int = Field(default=252, ge=2)
    min_symbols: int = Field(default=5, ge=1)
    periods_per_year: int = Field(default=252, ge=1)
    mode: Mode = "switch"
    low_gross: float = Field(default=0.0, ge=0.0, le=1.0)
    invert: bool = False

    @model_validator(mode="after")
    def _check(self) -> RegimeGateParams:
        if self.mode == "switch" and self.threshold is None:
            raise ValueError("a switch gate needs a threshold")
        if self.mode == "ramp" and self.signal not in BOUNDED:
            raise ValueError(f"a ramp needs a signal in [0, 1] ({sorted(BOUNDED)}), not {self.signal!r}")
        if self.mode == "target_vol" and (self.signal != "vol" or self.invert):
            raise ValueError("target_vol scales by realized volatility: signal 'vol', not inverted")
        return self

    @model_serializer(mode="wrap")
    def _drop_defaults(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        for key, default in SCALING_DEFAULTS.items():
            if data.get(key) == default:
                data.pop(key, None)
        if data.get("threshold") is None:
            data.pop("threshold", None)
        return data


def _raw_signal(closes: pd.DataFrame, p: RegimeGateParams, members: Any) -> pd.Series:
    """The signal per session from that session's close and earlier ones (not lagged yet)."""
    if p.signal == "breadth":
        return breadth(closes, p.window, p.min_symbols, members).reindex(closes.index)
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
        elif p.mode == "target_vol":
            # the multiplier is median / vol; computed before the lag so both are as of the same close
            raw = trailing_median(raw, p.rank_window) / raw
    return raw.reindex(closes.index)


def gate_values(
    closes: pd.DataFrame, p: RegimeGateParams, members: Any = None
) -> tuple[pd.Series, pd.Series]:
    """(value, on) per session, both as known *before* that session's open (lagged one session).

    `on` is 1.0 / 0.0, NaN where the value is unknown. For `target_vol` the value is median / vol
    (on: at least 1, i.e. full exposure)."""
    value = lag_one_session(_raw_signal(closes, p, members))
    if p.mode == "target_vol":
        on = value >= 1.0
    elif p.mode == "ramp":
        on = (1 - value if p.invert else value) >= 1.0
    else:
        on = (value > p.threshold) if p.signal in ON_ABOVE else (value < p.threshold)
        if p.invert:
            on = ~on
    return value, on.astype(float).where(value.notna())


def gate_scale(closes: pd.DataFrame, p: RegimeGateParams, members: Any = None) -> pd.Series:
    """The exposure multiplier per session in [0, 1], known before its open; NaN where unknown."""
    return _scale(*gate_values(closes, p, members), p)


def _scale(value: pd.Series, on: pd.Series, p: RegimeGateParams) -> pd.Series:
    """`gate_scale` from the results of `gate_values`."""
    if p.mode == "switch":
        scale = on.where(on > 0, p.low_gross)
    elif p.mode == "ramp":
        v = (1 - value if p.invert else value).clip(0.0, 1.0)
        scale = p.low_gross + (1 - p.low_gross) * v
    else:
        scale = value.clip(upper=1.0).clip(lower=p.low_gross)
    return scale.where(value.notna())


class RegimeGated(ParamStrategy[Any]):
    """Base of the generated `gated_<inner>` strategies (see `gated_class`)."""

    inner_cls: ClassVar[type[ParamStrategy[Any]]]
    rebuilt = frozenset({"gate", "horizon"})  # `inner` gets back what it remembers, not its settings

    def __init__(self, params: Any, env: StrategyEnv | None = None) -> None:
        super().__init__(params, env)
        inner_params = self.inner_cls.params_model.model_validate(params.model_dump(exclude={"regime"}))
        self.inner = self.inner_cls(inner_params, self.env)
        self.gate: RegimeGateParams | None = params.regime  # None: ungated (a sweep's "no gate" point)
        self.horizon = self.inner.horizon
        self.sessions_on = 0
        self.sessions_off = 0  # sessions with a multiplier below 1 (off, or scaled down)
        self._last_session: date | None = None

    def required_symbols(self) -> list[str]:
        extra = [] if self.gate is None or self.gate.signal == "breadth" else [self.gate.symbol]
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

    def prepare(self, bars: pd.DataFrame) -> pd.DataFrame | None:
        inner = self.inner.prepare(bars)
        if self.gate is None:
            return inner
        closes = daily_closes(bars)
        members = self._members()
        value, on = gate_values(closes, self.gate, members)
        scale = _scale(value, on, self.gate)
        days = session_dates(pd.DatetimeIndex(bars.index.get_level_values("timestamp")))
        out = pd.DataFrame(
            {
                REGIME_VALUE: value.reindex(days).to_numpy(dtype=float),
                REGIME_ON: on.reindex(days).to_numpy(dtype=float),
                REGIME_SCALE: scale.reindex(days).to_numpy(dtype=float),
            },
            index=bars.index,
        )
        return out if inner is None else pd.concat([inner, out], axis=1)

    def on_start(self, ctx: Context) -> None:
        self.inner.on_start(ctx)

    def on_end(self, ctx: Context) -> None:
        self.inner.on_end(ctx)

    def multiplier(self, data: DataView) -> float:
        """This session's exposure multiplier (1.0 ungated or while the signal is unknown)."""
        if self.gate is None:
            return 1.0
        values = data.cross_section(REGIME_SCALE).values[REGIME_SCALE]
        known = values[np.isfinite(values)]
        return float(known[0]) if len(known) else 1.0

    def on_bar(self, ctx: Context, data: DataView) -> Decision:
        decision = self.inner.on_bar(ctx, data)
        m = self.multiplier(data)
        if ctx.session != self._last_session:
            self._last_session = ctx.session
            if m >= 1.0:
                self.sessions_on += 1
            else:
                self.sessions_off += 1
        if m >= 1.0:
            return decision
        if m <= 0.0:
            return block_entries(decision, ctx, data)
        return scale_entries(decision, m, ctx)


def scale_entries(decision: Decision, multiplier: float, ctx: Context) -> Decision:
    """Target weights times `multiplier` (0 < multiplier < 1); order lists only if they just reduce."""
    if decision is None:
        return None
    if isinstance(decision, dict):
        return {symbol: target * multiplier for symbol, target in decision.items()}
    if all(_reduces(o, ctx.position(o.symbol)) for o in decision):
        return decision
    raise ValueError(
        "exposure scaling needs a target-weight strategy (order lists size their exits to the entry)"
    )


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
    """The `gated_<inner.name>` strategy class: the inner params plus a required `regime` block
    (`null`: ungated)."""
    params_model = create_model(
        f"Gated{inner.__name__}Params",
        __base__=inner.params_model,
        regime=(RegimeGateParams | None, ...),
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
