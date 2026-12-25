"""Everything falls together (journal 2026-12-24-joint-fall): an exploration, not a candidate.

When stocks, long Treasuries and gold all fall clearly on one day, there is no refuge: holders are raising
cash and sell what they have. The rule buys all of them near that close and sells near the next one.

- *Fall:* each bar's total return since the fund's last close of the previous session, divided by the standard
  deviation of its last `vol_sessions` daily returns up to that previous close (today is not in it).
- *Decision:* once a session, on the first bar whose successor starts `fill_minutes_before_close` minutes
  before the close or later and on which every fund has a bar. The order fills at the next bar's open.
- *`trigger`:* `joint` needs every fund at or below `-min_fall`. `mixed` is the comparison: the first symbol
  is, but not all of them are.
- *Holding:* one session. If the next decision is a signal too, the funds are kept and not resized.
"""

from __future__ import annotations

from datetime import date
from typing import Literal

import numpy as np
import pandas as pd
from pydantic import Field, field_validator

from walkforward.data.bars import session_ordinals
from walkforward.engine.dataview import DataView
from walkforward.strategies.base import (
    Context,
    Decision,
    ParamStrategy,
    StrategyEnv,
    StrategyParams,
    adjusted_close,
    bar_length,
    entry_order,
    exit_order,
)

FALL = "scaled_day_return"


class JointFallParams(StrategyParams):
    symbols: tuple[str, ...] = ("SPY", "TLT", "GLD")  # the first one defines the `mixed` days
    trigger: Literal["joint", "mixed"] = "joint"
    min_fall: float = Field(default=0.5, ge=0)  # in standard deviations of a day
    vol_sessions: int = Field(default=60, ge=2)
    weight: float = Field(default=0.10, gt=0, le=1)  # per fund
    fill_minutes_before_close: int = Field(default=3, ge=1)

    @field_validator("symbols")
    @classmethod
    def _several(cls, v: tuple[str, ...]) -> tuple[str, ...]:
        if len(v) < 2 or len(set(v)) != len(v):
            raise ValueError("needs at least two different symbols")
        return v


def scaled_day_return(bars: pd.DataFrame, vol_sessions: int) -> pd.Series:
    """Return since the previous session's last close, over the deviation of daily returns before today."""
    close = adjusted_close(bars)
    symbols = bars.index.get_level_values("symbol")
    days = session_ordinals(pd.DatetimeIndex(bars.index.get_level_values("timestamp")))
    last = close.groupby([symbols, days]).last()
    by_symbol = last.groupby(level=0)
    before = by_symbol.shift(1)
    daily = last / before - 1
    deviation = daily.groupby(level=0).transform(lambda r: r.rolling(vol_sessions).std().shift(1))
    key = pd.MultiIndex.from_arrays([symbols, days])
    scale = deviation.where(deviation > 0).reindex(key).to_numpy()
    return pd.Series((close.to_numpy() / before.reindex(key).to_numpy() - 1) / scale, index=bars.index)


class JointFall(ParamStrategy[JointFallParams]):
    name = "joint_fall"
    horizon = "swing"
    params_model = JointFallParams

    def __init__(self, params: JointFallParams, env: StrategyEnv | None = None) -> None:
        super().__init__(params, env)
        self.bar = pd.Timedelta(minutes=1)
        self.decided: date | None = None

    def required_symbols(self) -> list[str]:
        return list(self.p.symbols)

    def prepare(self, bars: pd.DataFrame) -> pd.DataFrame:
        if not bars.empty:
            self.bar = bar_length(bars, self.env.bar)
            if self.bar >= pd.Timedelta(days=1):
                raise ValueError("joint_fall needs intraday bars (it trades near the close)")
        return scaled_day_return(bars, self.p.vol_sessions).to_frame(FALL)

    def signal(self, falls: list[float]) -> bool:
        """Does this day count? `falls` in the order of `symbols`; an unknown value never counts."""
        if not np.isfinite(falls).all():
            return False
        down = [f <= -self.p.min_fall for f in falls]
        return all(down) if self.p.trigger == "joint" else down[0] and not all(down)

    def on_bar(self, ctx: Context, data: DataView) -> Decision:
        if self.decided == ctx.session:
            return None
        close = ctx.calendar.open_close(ctx.session)[1]
        if ctx.timestamp + self.bar < close - pd.Timedelta(minutes=self.p.fill_minutes_before_close):
            return None
        now = data.cross_section("close", FALL)
        if not set(self.p.symbols) <= set(now.symbols):
            return None  # try again on the next bar
        self.decided = ctx.session
        row = {s: i for i, s in enumerate(now.symbols)}
        if self.signal([float(now.values[FALL][row[s]]) for s in self.p.symbols]):
            orders = [
                entry_order(ctx, s, self.p.weight, float(now.values["close"][row[s]]))
                for s in self.p.symbols
                if not ctx.position(s)
            ]
        else:
            orders = [exit_order(ctx, s) for s in sorted(ctx.positions)]
        return [o for o in orders if o is not None]
