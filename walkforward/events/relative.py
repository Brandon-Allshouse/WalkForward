"""Relative (residual) opening gaps: a stock's gap net of the market's and its sector ETF's gap.

A +4% gap on a flat market and a flat sector is the stock's own news; a +4% gap on a +3% sector morning is
mostly beta. The opening scan (`events.scan`) adds, per symbol-session, from its own rows of the reference
ETFs (same session, same opening window, so known at the same `known_at`):

- `sector`: the reference ETF (`configs/events/relative_gaps.yaml`; `market` when the symbol isn't mapped);
- `gap_mkt`, `gap_sec`: the market's (SPY's) and the sector ETF's `gap_k`;
- `beta_sec`: the slope of the stock's `gap_k` on `gap_sec` over its previous `beta_lookback` unflagged
  sessions that have both (NaN until there are that many): prior sessions only;
- `resid_mkt` = `gap_k - gap_mkt`, `resid_sec` = `gap_k - gap_sec`,
  `resid_beta` = `gap_k - beta_sec x gap_sec`.

The map is static (today's sectors over the whole history): not point-in-time (see the YAML's notes).
A strategy recomputes the stock's gap from its own bars and subtracts the reference gap (`reference_gap`),
which the runner puts only on bars that start at or after `known_at` (`after_known`).
"""

from __future__ import annotations

from pathlib import Path
from typing import get_args

import numpy as np
import pandas as pd
from pydantic import Field, model_validator

from walkforward.config import GapBasis, StrictModel, load_config
from walkforward.data.bars import session_dates

DEFAULT_RELATIVE_CONFIG = Path("configs/events/relative_gaps.yaml")
RELATIVE_COLUMNS = ["sector", "gap_mkt", "gap_sec", "beta_sec", "resid_mkt", "resid_sec", "resid_beta"]
GAP_COLUMN: dict[str, str] = {
    "raw": "gap_k",
    "market": "resid_mkt",
    "sector": "resid_sec",
    "sector_beta": "resid_beta",
}  # the scan column each basis selects on
REFERENCE = "ref_gap"  # the bar column a strategy subtracts from its own gap (non-raw bases)
assert set(GAP_COLUMN) == set(get_args(GapBasis))


class RelativeGapConfig(StrictModel):
    """`configs/events/relative_gaps.yaml`: the reference ETFs and the trailing beta's window."""

    market: str = "SPY"
    beta_lookback: int = Field(default=60, ge=2)
    sectors: dict[str, list[str]] = Field(default_factory=dict)  # ETF -> its stocks

    @model_validator(mode="after")
    def _one_sector_each(self) -> RelativeGapConfig:
        seen: dict[str, str] = {}
        for etf, symbols in self.sectors.items():
            for s in symbols:
                if s in seen and seen[s] != etf:
                    raise ValueError(f"{s} is in two sectors: {seen[s]} and {etf}")
                seen[s] = etf
        return self

    def sector_of(self, symbol: str) -> str:
        for etf, symbols in self.sectors.items():
            if symbol in symbols:
                return etf
        return self.market


def load_relative_config(path: Path = DEFAULT_RELATIVE_CONFIG) -> RelativeGapConfig:
    return load_config(path, RelativeGapConfig)


def trailing_beta(y: pd.Series, x: pd.Series, lookback: int) -> pd.Series:
    """Per row, the slope of `y` on `x` over the last `lookback` earlier rows where both are finite (the
    row itself excluded; NaN until there are `lookback` of them). `y`, `x`: one symbol's rows in order."""
    yv, xv = y.to_numpy(dtype=float), x.to_numpy(dtype=float)
    valid = np.isfinite(yv) & np.isfinite(xv)
    yy, xx = pd.Series(yv[valid]), pd.Series(xv[valid])
    slope = (
        yy.rolling(lookback, min_periods=lookback).cov(xx) / xx.rolling(lookback, min_periods=lookback).var()
    )
    through = np.full(len(yv), np.nan)
    through[valid] = slope.where(np.isfinite(slope)).to_numpy(dtype=float)  # up to and including the row
    return pd.Series(through, index=y.index).ffill().shift(1)  # the last estimate from earlier rows only


def relative_gaps(table: pd.DataFrame, cfg: RelativeGapConfig) -> pd.DataFrame:
    """The scan's table (indexed [symbol, session], with `gap_k` and `flagged`) plus `RELATIVE_COLUMNS`.

    Reference gaps come from the reference ETFs' own rows in the same table (NaN when the ETF has no row
    that session, so no residual is made up)."""
    table = table.sort_index()  # sessions in order within each symbol (the trailing beta)
    symbols = table.index.get_level_values("symbol")
    sessions = table.index.get_level_values("session")
    gaps = table["gap_k"].astype(float)
    by_session = {
        etf: gaps.xs(etf, level="symbol") for etf in {cfg.market, *cfg.sectors} if etf in set(symbols)
    }

    def reference(etfs: pd.Index) -> np.ndarray:
        out = np.full(len(table), np.nan)
        for etf in pd.unique(np.asarray(etfs)):
            mask = np.asarray(etfs == etf)
            if etf in by_session:
                out[mask] = by_session[etf].reindex(sessions[mask]).to_numpy(dtype=float)
        return out

    sector_of = {s: cfg.sector_of(str(s)) for s in pd.unique(np.asarray(symbols))}
    sector = pd.Index([sector_of[s] for s in symbols])
    out = table.copy()
    out["sector"] = np.asarray(sector, dtype=object)
    out["gap_mkt"] = reference(pd.Index([cfg.market] * len(table)))
    out["gap_sec"] = reference(sector)
    clean = gaps.where(~table["flagged"].to_numpy(dtype=bool))  # unmodelled actions don't fit the beta
    beta = np.full(len(table), np.nan)
    for symbol in pd.unique(np.asarray(symbols)):
        mask = np.asarray(symbols == symbol)
        beta[mask] = trailing_beta(clean[mask], out["gap_sec"][mask], cfg.beta_lookback).to_numpy()
    out["beta_sec"] = beta
    out["resid_mkt"] = gaps - out["gap_mkt"]
    out["resid_sec"] = gaps - out["gap_sec"]
    out["resid_beta"] = gaps - out["beta_sec"] * out["gap_sec"]
    return out


def reference_gap(rows: pd.DataFrame, basis: GapBasis) -> pd.Series:
    """What a strategy on `basis` subtracts from its own gap: `gap_k` minus the basis' residual."""
    if basis == "raw":
        return pd.Series(0.0, index=rows.index, name=REFERENCE)
    return (rows["gap_k"] - rows[GAP_COLUMN[basis]]).rename(REFERENCE)


def after_known(bars: pd.DataFrame, rows: pd.DataFrame, values: pd.Series) -> np.ndarray:
    """`values` (indexed like `rows`: [symbol, session]) on every bar of `bars` ([timestamp, symbol]) of
    the same symbol-session that starts at or after the row's `known_at`; NaN on earlier bars and on
    sessions without a row. A value known at `known_at` is never on a bar that starts before it."""
    ts = pd.DatetimeIndex(bars.index.get_level_values("timestamp"))
    key = pd.MultiIndex.from_arrays(
        [bars.index.get_level_values("symbol"), session_dates(ts)], names=["symbol", "session"]
    )
    known = pd.DatetimeIndex(rows["known_at"].reindex(key))
    v = values.reindex(key).to_numpy(dtype=float)
    started = np.asarray(ts >= known)  # NaT compares False
    return np.where(started, v, np.nan)
