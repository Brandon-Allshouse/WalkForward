"""Month-end switch on top of a stock fund (journal 2026-12-22-month-end-rebalancing, part B).

Hold `stock_symbol` (SPY) always. At the close that leaves `sessions_left` sessions in the calendar month,
compare the month-to-date total returns (from the previous month's last close) of `stock_symbol` and
`bond_symbol` (TLT). If the stock fund's is higher or equal, hold the bond fund instead from the next
session's open to the month's last close: funds with fixed shares of both sell the winner then.

- It runs on intraday bars. "Close" is the fill at the open of the bar `fill_minutes_before_close` before the
  session's close (as `calendar_window`). The decision itself uses the last bar of its session.
- Session counts and closing times come from the market calendar, published ahead (half-days included).
- Without a bar of both funds on the decision session and on the previous month's last session there is no
  comparison and no switch. So a run needs a month of `warmup_sessions` to be able to switch at once.
- What to hold is worked out again on every bar, so an order that did not fill, a late start or a missed run
  is caught up at the next bar.
- The engine's holding limit sells any position after `portfolio.max_holding_days`; the strategy buys the fund
  back on the next bar (as `xs_reversal_blend`), which costs two extra trades each time.

Both sides of a switch fill on the same bar only with `portfolio.net_pending_sells`; without it the purchase
follows one bar later. `weight` 1.0 needs `portfolio.max_position_fraction` 1.0.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import NamedTuple

import numpy as np
import pandas as pd
from pydantic import Field, model_validator

from walkforward.data.bars import NY, session_ordinals
from walkforward.data.calendar import MarketCalendar
from walkforward.engine.dataview import DataView
from walkforward.engine.orders import Side
from walkforward.strategies.base import (
    Context,
    Decision,
    ParamStrategy,
    StrategyEnv,
    StrategyParams,
    adjusted_close,
    bar_length,
)

MONTH_RETURN = "month_return"


class MonthEndSwitchParams(StrategyParams):
    stock_symbol: str = "SPY"
    bond_symbol: str = "TLT"
    weight: float = Field(default=0.10, gt=0, le=1)
    sessions_left: int = Field(default=4, ge=1, le=10)  # in the month, after the deciding close
    fill_minutes_before_close: int = Field(default=1, ge=1)  # one bar: the last bar's open

    @model_validator(mode="after")
    def _two_funds(self) -> MonthEndSwitchParams:
        if self.stock_symbol == self.bond_symbol:
            raise ValueError("stock_symbol and bond_symbol must differ")
        return self


class SwitchWindow(NamedTuple):
    decision: date  # the session whose close decides
    entry: pd.Timestamp  # the next session's open
    exit: pd.Timestamp  # fill time back into stocks, near the month's last close


def month_sessions(calendar: MarketCalendar, day: date) -> list[date]:
    """All sessions of `day`'s calendar month."""
    first = day.replace(day=1)
    following = (first + timedelta(days=31)).replace(day=1)
    return calendar.sessions(first, following - timedelta(days=1))


def switch_window(calendar: MarketCalendar, day: date, p: MonthEndSwitchParams) -> SwitchWindow:
    """The window of `day`'s calendar month."""
    sessions = month_sessions(calendar, day)
    exit_ = calendar.open_close(sessions[-1])[1] - pd.Timedelta(minutes=p.fill_minutes_before_close)
    entry = calendar.open_close(sessions[-p.sessions_left])[0]
    return SwitchWindow(sessions[-p.sessions_left - 1], entry, exit_)


def month_to_date(bars: pd.DataFrame, calendar: MarketCalendar) -> pd.Series:
    """Each bar's total return since its symbol's close on the previous month's last session (NaN if the
    symbol has no bar that session)."""
    close = adjusted_close(bars)
    days = session_ordinals(pd.DatetimeIndex(bars.index.get_level_values("timestamp")))
    symbols = bars.index.get_level_values("symbol")
    last = close.groupby([symbols, days]).last()
    base = {
        d: calendar.previous_session(date.fromordinal(int(d)).replace(day=1)).toordinal()
        for d in np.unique(days)
    }
    key = pd.MultiIndex.from_arrays([symbols, [base[d] for d in days]])
    return pd.Series(close.to_numpy() / last.reindex(key).to_numpy() - 1, index=bars.index)


class MonthEndSwitch(ParamStrategy[MonthEndSwitchParams]):
    name = "month_end_switch"
    horizon = "swing"
    params_model = MonthEndSwitchParams
    rebuilt = frozenset({"windows"})  # from the calendar and the settings, when first needed

    def __init__(self, params: MonthEndSwitchParams, env: StrategyEnv | None = None) -> None:
        super().__init__(params, env)
        self.bar = pd.Timedelta(minutes=1)
        self.windows: dict[tuple[int, int], SwitchWindow] = {}
        self.choices: dict[date, bool] = {}  # by decision session: switch to bonds?

    def required_symbols(self) -> list[str]:
        return [self.p.stock_symbol, self.p.bond_symbol]

    def prepare(self, bars: pd.DataFrame) -> pd.DataFrame:
        if not bars.empty:
            self.bar = bar_length(bars, self.env.bar)
            if self.bar >= pd.Timedelta(days=1):
                raise ValueError("month_end_switch needs intraday bars (it trades near the close)")
        return month_to_date(bars, self.env.calendar or MarketCalendar()).to_frame(MONTH_RETURN)

    def _switch(self, data: DataView, window: SwitchWindow) -> bool:
        """Did the stock fund win (or tie) the month up to the deciding close? False if not known."""
        if window.decision not in self.choices:
            stock, bond = (self._month_return(data, s, window) for s in self.required_symbols())
            if not np.isfinite(stock) or not np.isfinite(bond):
                return False
            self.choices[window.decision] = stock >= bond
        return self.choices[window.decision]

    def _month_return(self, data: DataView, symbol: str, window: SwitchWindow) -> float:
        """The symbol's last month-to-date return of the deciding session (NaN without a bar then)."""
        if symbol not in data.symbols:
            return float("nan")
        seen = data.history(symbol, MONTH_RETURN)
        seen = seen[seen.index < window.entry]
        if seen.empty or seen.index[-1].tz_convert(NY).date() != window.decision:
            return float("nan")
        return float(seen.iloc[-1])

    def target(self, ctx: Context, data: DataView) -> str:
        """The fund to own from the next bar on."""
        fill, session = ctx.timestamp + self.bar, ctx.session
        if fill >= ctx.calendar.open_close(session)[1]:
            session = ctx.calendar.next_session(session)
            fill = ctx.calendar.open_close(session)[0]
        month = (session.year, session.month)
        if month not in self.windows:
            self.windows[month] = switch_window(ctx.calendar, session, self.p)
        window = self.windows[month]
        inside = window.entry <= fill < window.exit
        return self.p.bond_symbol if inside and self._switch(data, window) else self.p.stock_symbol

    def on_bar(self, ctx: Context, data: DataView) -> Decision:
        want = self.target(ctx, data)
        if set(ctx.positions) == {want}:
            return None  # held: not resized
        if any(o.symbol == want and o.side is Side.BUY for o in ctx.open_orders):
            return None  # on its way
        return {want: self.p.weight}
