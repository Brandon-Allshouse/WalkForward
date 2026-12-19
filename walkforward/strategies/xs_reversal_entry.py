"""The cross-sectional reversal (`xs_reversal`) with a chosen entry time (journal 2026-12-19).

Same picks as the champion: at a session's close, every `hold_sessions` sessions, the `n_long` tradable
members with the worst `lookback_sessions` return (adjusted closes), raw close >= `min_price`, equal weight
`gross / len(picks)`. It runs on an intraday-entry run's bars (`RunConfig.intraday_entry`): daily bars as an
auction bar at each open and a close bar at each close (`SESSION_POINT`), plus minute bars for the names it
could pick, on the next session's first minutes.

- `entry_minutes: 0`: targets at the close, filled at the next opening auction, exactly as the champion.
- `entry_minutes: k`: at the close, held names that aren't picks get sell orders (filled at the next open,
  as the champion's exits); the picks are bought (continuing picks resized) on the bar that closes at
  open + k minutes, filling from the next minute bar on.
- `skip_predictions`: a model version's stitched out-of-sample predictions (`predictions.parquet`: each
  row from a model trained before its test window). At the entry bar, picks the model ranks in the bottom
  `skip_fraction` of everything it scores at that timestamp are not bought (their weight stays in cash).
  A pick without a prediction on the entry bar is kept.
"""

from __future__ import annotations

from datetime import date
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
from pydantic import Field, field_validator

from walkforward.data.bars import session_dates
from walkforward.data.calendar import MarketCalendar
from walkforward.engine.dataview import DataView
from walkforward.engine.orders import Order
from walkforward.strategies.base import CLOSE, SESSION_POINT, Context, Decision, StrategyEnv, exit_order
from walkforward.strategies.xs_reversal import XsReversal, XsReversalParams, bottom_picks

SKIP = "model_bottom"


class XsReversalEntryParams(XsReversalParams):
    entry_minutes: int = Field(default=0, ge=0, le=120)  # 0: the opening auction
    skip_predictions: Path | None = None
    skip_fraction: float = Field(default=1 / 3, gt=0, lt=1)

    @field_validator("entry_minutes")
    @classmethod
    def _not_one(cls, value: int) -> int:
        if value == 1:  # the bar closing at open + 1 minute is the auction bar's slot
            raise ValueError("entry_minutes must be 0 (the auction) or at least 2")
        return value

    @field_validator("hedge_symbols")
    @classmethod
    def _long_only(cls, value: list[str]) -> list[str]:
        if value:
            raise ValueError("xs_reversal_entry is long only (no hedge_symbols)")
        return value


@lru_cache(maxsize=4)
def _bottom_flags(path: str, mtime: float, fraction: float) -> pd.Series:
    """1.0 where a prediction ranks in the bottom `fraction` of its timestamp's cross-section, else 0.0
    (index [timestamp UTC ns, symbol]). Cached per file version: walk-forward runs call `prepare` often."""
    preds = pd.read_parquet(path, columns=["pred"])["pred"].dropna()
    pct = preds.groupby(level="timestamp").rank(pct=True, method="average")
    flags = (pct <= fraction).astype(float)
    ts = pd.DatetimeIndex(flags.index.get_level_values("timestamp")).tz_convert("UTC").as_unit("ns")
    flags.index = pd.MultiIndex.from_arrays(
        [ts, flags.index.get_level_values("symbol").astype(str)], names=["timestamp", "symbol"]
    )
    return flags


def bottom_flags(path: Path, fraction: float) -> pd.Series:
    return _bottom_flags(str(path), path.stat().st_mtime, fraction)


class XsReversalEntry(XsReversal):
    name = "xs_reversal_entry"
    params_model = XsReversalEntryParams
    p: XsReversalEntryParams

    def __init__(self, params: XsReversalParams, env: StrategyEnv | None = None) -> None:
        super().__init__(params, env)
        self.pending: list[str] | None = None
        self.pending_session: date | None = None
        self.entry_at: pd.Timestamp | None = None
        self.weight = 0.0

    # ------------------------------------------------------------ signals
    def prepare(self, bars: pd.DataFrame) -> pd.DataFrame:
        """`xs_ret` on close bars only (the champion's signal on the daily closes; NaN on auction and
        minute bars), and `model_bottom` (1.0 bottom, 0.0 not) on bars at a prediction's timestamp."""
        out = pd.DataFrame(index=bars.index)
        closes = bars[bars[SESSION_POINT] == CLOSE] if SESSION_POINT in bars.columns else bars
        out["xs_ret"] = super().prepare(closes)["xs_ret"].reindex(bars.index)
        if self.p.skip_predictions is not None:
            flags = bottom_flags(self.p.skip_predictions, self.p.skip_fraction)
            ts = pd.DatetimeIndex(bars.index.get_level_values("timestamp")).tz_convert("UTC").as_unit("ns")
            key = pd.MultiIndex.from_arrays([ts, bars.index.get_level_values("symbol").astype(str)])
            out[SKIP] = flags.reindex(key).to_numpy()
        return out

    def entry_candidates(self, daily: pd.DataFrame) -> set[tuple[str, date]]:
        """(symbol, session) pairs this strategy could buy: at every close, the bottom `n_long` by the
        same ranking, for the next session. A superset of its entries whatever session a run starts on."""
        calendar = self.env.calendar or MarketCalendar()
        ret = super().prepare(daily)["xs_ret"]
        frame = pd.DataFrame(
            {
                "symbol": daily.index.get_level_values("symbol").astype(str),
                "session": session_dates(pd.DatetimeIndex(daily.index.get_level_values("timestamp"))),
                "ret": ret.to_numpy(dtype=float),
                "close": daily["close"].to_numpy(dtype=float),
            }
        )
        sessions = sorted(set(frame["session"]))
        last = sessions[-1] if sessions else None
        out: set[tuple[str, date]] = set()
        for key, rows in frame.groupby("session", sort=True):
            session: date = key  # type: ignore[assignment]
            if session == last:
                continue  # its entry session is after the data
            ctx = Context(calendar, session=session)
            picks = bottom_picks(
                list(rows["symbol"]),
                rows["ret"].to_numpy(),
                rows["close"].to_numpy(),
                self.members(ctx),
                self.p.min_price,
                self.p.n_long,
            )
            nxt = calendar.next_session(session)
            out.update((s, nxt) for s in picks)
        return out

    # ------------------------------------------------------------ decisions
    def on_bar(self, ctx: Context, data: DataView) -> Decision:
        _, close = ctx.calendar.open_close(ctx.session)
        if self.pending is not None and ctx.session == self.pending_session:
            assert self.entry_at is not None
            if ctx.timestamp >= close:  # no entry bar this session: drop the entry
                ctx.log(f"no bar at or after {self.entry_at} for the entry; dropped")
                self.pending = None
            elif ctx.timestamp >= self.entry_at:
                return self._enter(ctx, data)
        if ctx.timestamp < close:
            return None
        decision = super().on_bar(ctx, data)  # the champion's rebalance on the close bar
        if not isinstance(decision, dict) or self.p.entry_minutes == 0:
            return decision
        first = self.env.first_session
        if first is not None and ctx.session < first:
            return None  # a warm-up decision: dropped, as the champion's (its auction fill never happens)
        nxt = ctx.calendar.next_session(ctx.session)
        open_, _ = ctx.calendar.open_close(nxt)
        self.pending = sorted(decision)
        self.pending_session = nxt
        self.entry_at = open_ + pd.Timedelta(minutes=self.p.entry_minutes - 1)
        self.weight = next(iter(decision.values()))
        exits: list[Order] = []
        for symbol in sorted(s for s, q in ctx.positions.items() if q and s not in decision):
            order = exit_order(ctx, symbol)
            if order is not None:
                exits.append(order)
        return exits or None

    def _enter(self, ctx: Context, data: DataView) -> dict[str, float]:
        picks = self.pending or []
        self.pending = None
        skipped: set[str] = set()
        if self.p.skip_predictions is not None:
            cs = data.cross_section(SKIP)
            flags = dict(zip(cs.symbols, cs.values[SKIP], strict=True))
            skipped = {s for s in picks if np.isfinite(flags.get(s, np.nan)) and flags[s] == 1.0}
            if skipped:
                ctx.log(f"skipped (model bottom): {', '.join(sorted(skipped))}")
        return {s: self.weight for s in picks if s not in skipped}
