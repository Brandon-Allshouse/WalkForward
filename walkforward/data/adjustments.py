"""Split and dividend adjustment computed from raw prices and corporate actions (SPEC §3.4).

We store raw bars only and compute adjustment factors when reading. This keeps
the cache valid when a new split happens (a cache of pre-adjusted prices would go
stale) and allows point-in-time adjustment: with `as_of=t`, only actions whose
ex-date is on or before `t` are applied, so no future split leaks into past prices.

Backward adjustment, for every session `d` before an action's ex-date `e`:
- split with ratio `r` (new shares per old share): price x 1/r, volume x r
- cash dividend `D`: price x (1 - D / raw close of the last session before `e`)

Spin-offs and other actions are not price-adjusted; they are flagged
(`action_dates`) so the quality report can explain the jump and the universe can
exclude the symbol around the event.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date

import numpy as np
import pandas as pd

from walkforward.data.bars import session_dates
from walkforward.data.sources.base import ActionKind


@dataclass
class Factors:
    """Per-session multipliers for one symbol, plus notes on actions that could not be applied."""

    price: pd.Series  # index: session date
    volume: pd.Series
    skipped: list[str] = field(default_factory=list)


def adjustment_factors(actions: pd.DataFrame, closes: pd.Series, as_of: date) -> Factors:
    """Factors for one symbol over the sessions in `closes` (raw daily closes indexed by session date).

    `actions` holds that symbol's corporate actions (`ACTION_COLUMNS`).
    """
    sessions = np.array(list(closes.index), dtype=object)
    price = np.ones(len(sessions))
    volume = np.ones(len(sessions))
    skipped: list[str] = []
    applicable = actions[
        actions["kind"].isin([ActionKind.SPLIT.value, ActionKind.DIVIDEND.value])
        & (actions["ex_date"] <= as_of)
    ]
    for ex_date, kind, ratio, amount in zip(
        applicable["ex_date"],
        applicable["kind"],
        applicable["ratio"].astype(float),
        applicable["amount"].astype(float),
        strict=True,
    ):
        before = sessions < ex_date
        if not before.any():
            continue
        if kind == ActionKind.SPLIT.value:
            if not ratio > 0:
                skipped.append(f"{ex_date} split with ratio {ratio}")
                continue
            price[before] /= ratio
            volume[before] *= ratio
        else:
            prev_close = float(closes.iloc[int(np.flatnonzero(before)[-1])])
            if not (prev_close > 0) or not (0 < amount < prev_close):
                skipped.append(f"{ex_date} dividend {amount} vs prior close {prev_close}")
                continue
            price[before] *= 1.0 - amount / prev_close
    index = pd.Index(sessions, dtype=object, name="session")
    return Factors(pd.Series(price, index=index), pd.Series(volume, index=index), skipped)


def apply_factors(bars: pd.DataFrame, factors: Mapping[str, Factors]) -> pd.DataFrame:
    """Adjusted copy of `bars`: prices (and vwap) x price factor, volume x volume factor, by session.

    Symbols without factors, and sessions outside a symbol's factor index, keep factor 1.
    """
    if bars.empty:
        return bars.copy()
    out = bars.copy()
    days = session_dates(pd.DatetimeIndex(out.index.get_level_values("timestamp")))
    rows = pd.Series(np.arange(len(out))).groupby(out.index.get_level_values("symbol").to_numpy()).indices
    pf = np.ones(len(out))
    vf = np.ones(len(out))
    for symbol, f in factors.items():
        at = rows.get(symbol)
        if at is None:
            continue
        sym_days = days[at]
        pf[at] = f.price.reindex(sym_days).fillna(1.0).to_numpy()
        vf[at] = f.volume.reindex(sym_days).fillna(1.0).to_numpy()
    for col in ("open", "high", "low", "close", "vwap"):
        out[col] = out[col].to_numpy() * pf
    out["volume"] = out["volume"].to_numpy() * vf
    return out


def action_dates(actions: pd.DataFrame) -> dict[str, set[date]]:
    """Ex-dates of every corporate action (any kind), per symbol."""
    out: dict[str, set[date]] = {}
    for symbol, ex in zip(actions["symbol"], actions["ex_date"], strict=True):
        out.setdefault(str(symbol), set()).add(ex)
    return out
