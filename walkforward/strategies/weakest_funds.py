"""Yesterday's weakest funds (journals 2026-12-22-yesterdays-losers and 2026-12-22-losers-in-the-auction).

A lead, not a winner: the study was falsified after its registered charge. This exists to watch the rule on
new data without orders.

At each close, rank the run's funds by their last close-to-close total return. Own the `n_funds` weakest in
equal parts from the next open to the open after. Needs daily bars: a market order decided at a daily bar's
close fills at the next bar's open, which is the study's timing.

- *Chosen again.* The fund is kept: not sold and bought back, and not resized. The study also charged
  nothing for keeping it, but counted it at exactly 1/`n_funds` again each day; here it drifts. Funds that
  come in share the equity the kept ones leave, each at most 1/`n_funds`.
- *Holding limit.* The engine sells any position after `portfolio.max_holding_days`. A fund chosen on more
  closes in a row than that is sold at the open, is missing for one session (nothing replaces it) and is
  bought again at the open after if it is still among the weakest. The study held it throughout.
- *No bar at the close:* the fund can't be ranked, so it is not chosen and a holding is sold, as in the study.
  Its first return afterwards spans the gap. With fewer than `n_funds` ranked funds the rest stays in cash.
- *No bar on the session of the fill:* the order lapses with that session and the next close decides afresh.
- *Splits and dividends.* Returns use the adjusted close. On a split's ex-date the engine cancels the fund's
  open orders (their share counts are stale), so that purchase or sale is missed until the next open.
- *Half-days* are ordinary daily bars.
- *Ties* go to the fund listed first in the run's symbols, as in the study.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from pydantic import Field

from walkforward.engine.dataview import CrossSection, DataView
from walkforward.engine.orders import ExitReason, Order
from walkforward.strategies.base import (
    Context,
    Decision,
    ParamStrategy,
    StrategyParams,
    adjusted_close,
    bar_length,
    entry_order,
    exit_order,
)

LAST_RETURN = "last_return"


class WeakestFundsParams(StrategyParams):
    n_funds: int = Field(default=3, ge=1)
    fractional: bool = False  # fractional shares (needs portfolio.fractional_shares, or fills round down)


class WeakestFunds(ParamStrategy[WeakestFundsParams]):
    name = "weakest_funds"
    horizon = "swing"
    params_model = WeakestFundsParams

    def prepare(self, bars: pd.DataFrame) -> pd.DataFrame:
        """Column `last_return`: total return since the fund's previous bar (NaN on its first)."""
        if not bars.empty and bar_length(bars, self.env.bar) < pd.Timedelta(days=1):
            raise ValueError("weakest_funds needs daily bars (it buys at the session's open)")
        close = adjusted_close(bars)
        before = close.groupby(bars.index.get_level_values("symbol")).shift(1)
        return (close / before - 1).to_frame(LAST_RETURN)

    def picks(self, now: CrossSection) -> list[str]:
        """The weakest funds with a return at this close, weakest first."""
        listed = {s: i for i, s in enumerate(self.env.symbols)}
        ranked = sorted(
            (float(r), listed.get(s, len(listed)), s)
            for s, r in zip(now.symbols, now.values[LAST_RETURN], strict=True)
            if np.isfinite(r)
        )
        return [s for _, _, s in ranked[: self.p.n_funds]]

    def on_bar(self, ctx: Context, data: DataView) -> Decision:
        now = data.cross_section("close", LAST_RETURN)
        picks = self.picks(now)
        price = dict(zip(now.symbols, now.values["close"].tolist(), strict=True))
        ctx.cancel_all()  # each close decides afresh
        forced = {o.symbol for o in ctx.open_orders if o.reason is not ExitReason.STRATEGY}
        orders: list[Order | None] = [
            exit_order(ctx, s) for s in sorted(ctx.positions) if s not in picks and s not in forced
        ]
        new = [s for s in picks if not ctx.position(s)]
        if new:
            kept = sum(ctx.position(s) * price[s] for s in picks)
            weight = min(1 / self.p.n_funds, (1 - kept / ctx.equity) / len(new))
            orders += [entry_order(ctx, s, weight, price[s], fractional=self.p.fractional) for s in new]
        return [o for o in orders if o is not None]
