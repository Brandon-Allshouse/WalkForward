"""Residual short-term reversal: the champion's reversal ranked on returns net of beta x a reference ETF.

Same universe, picks count, rebalance cycle and sizing as `xs_reversal`, but each stock is ranked on

    residual_k = ret_k(stock) - beta x ret_k(reference)

instead of the raw `ret_k(stock)`. `ret_k` is the `lookback_sessions` return on adjusted closes (as the
champion), `beta` the OLS slope of the stock's daily returns on the reference's over the last
`beta_sessions` sessions up to and including the decision bar (causal: both closes are known at the
decision). The reference is SPY (`basis: market`) or the stock's sector SPDR (`basis: sector`, from the
static, not point-in-time map `configs/events/relative_gaps.yaml`; unmapped stocks, e.g. communication
services and real estate, which have no ETF in the cache, fall back to SPY).

The rebalance clock is the champion's: it starts on the first session the raw ranking exists, so a run
with the same warm-up rebalances on the same sessions as `xs_reversal` (the warm-up phase moves the
champion's Sharpe by 0.1-0.25, journal 2026-12-19-vol-scaled-reversal). Until the residual exists (the
beta's warm-up) a due rebalance changes nothing. Journal 2026-12-21-residual-reversal.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import numpy as np
import pandas as pd
from pydantic import Field, model_validator

from walkforward.engine.dataview import DataView
from walkforward.events.relative import load_relative_config
from walkforward.strategies.base import Context, Decision, StrategyEnv, adjusted_close
from walkforward.strategies.xs_reversal import XsReversal, XsReversalParams, bottom_picks


class XsReversalResidualParams(XsReversalParams):
    beta_sessions: int = Field(default=60, ge=2, le=252)
    basis: Literal["market", "sector"] = "market"
    market_symbol: str = "SPY"
    sector_map: str = "configs/events/relative_gaps.yaml"  # read only with basis: sector

    @model_validator(mode="after")
    def _long_only(self) -> XsReversalResidualParams:
        if self.hedge_symbols:
            raise ValueError("the residual reversal is long-only (no hedge_symbols)")
        return self


def rolling_beta(y: np.ndarray, x: np.ndarray, n: int) -> np.ndarray:
    """Per row, the OLS slope of `y` on `x` over the last `n` rows where both are finite, the row itself
    included (NaN until there are `n` of them; rows where either is missing carry the last estimate)."""
    valid = np.isfinite(y) & np.isfinite(x)
    yy, xx = pd.Series(y[valid]), pd.Series(x[valid])
    slope = yy.rolling(n, min_periods=n).cov(xx) / xx.rolling(n, min_periods=n).var()
    out = np.full(len(y), np.nan)
    out[valid] = slope.where(np.isfinite(slope)).to_numpy(dtype=float)
    return pd.Series(out).ffill().to_numpy(dtype=float)


class XsReversalResidual(XsReversal):
    name = "xs_reversal_residual"
    params_model = XsReversalResidualParams
    p: XsReversalResidualParams
    rebuilt = frozenset({"sector_of"})

    def __init__(self, params: XsReversalParams, env: StrategyEnv | None = None) -> None:
        super().__init__(params, env)
        self.sector_of: dict[str, str] = {}
        if self.p.basis == "sector":
            cfg = load_relative_config(Path(self.p.sector_map))
            self.sector_of = {s: etf for etf, symbols in cfg.sectors.items() for s in symbols}

    def reference(self, symbol: str) -> str:
        """The ETF a stock's return is netted against (SPY when unmapped or `basis: market`)."""
        return self.sector_of.get(symbol, self.p.market_symbol)

    def required_symbols(self) -> list[str]:
        return list(dict.fromkeys([self.p.market_symbol, *sorted(set(self.sector_of.values()))]))

    def prepare(self, bars: pd.DataFrame) -> pd.DataFrame:
        """Columns `xs_raw` (the champion's lookback return), `xs_beta` and `xs_ret` (the residual)."""
        k, n = self.p.lookback_sessions, self.p.beta_sessions
        adj = adjusted_close(bars)
        sym = bars.index.get_level_values("symbol")
        stamps = bars.index.get_level_values("timestamp")
        by = adj.groupby(sym, group_keys=False)
        raw = by.transform(lambda x: x / x.shift(k) - 1).to_numpy(dtype=float)
        daily = by.transform(lambda x: x / x.shift(1) - 1).to_numpy(dtype=float)
        rows = {
            str(s): np.asarray(i)
            for s, i in pd.Series(np.arange(len(bars))).groupby(np.asarray(sym)).indices.items()
        }
        ref_k: dict[str, pd.Series] = {}
        ref_1: dict[str, pd.Series] = {}
        for ref in self.required_symbols():
            if ref in rows:
                at = pd.DatetimeIndex(stamps[rows[ref]])
                ref_k[ref] = pd.Series(raw[rows[ref]], index=at)
                ref_1[ref] = pd.Series(daily[rows[ref]], index=at)
        beta = np.full(len(bars), np.nan)
        resid = np.full(len(bars), np.nan)
        for s, i in rows.items():
            ref = self.reference(s)
            if ref not in ref_k:  # reference not loaded: no residual for this stock
                continue
            at = pd.DatetimeIndex(stamps[i])
            b = rolling_beta(daily[i], ref_1[ref].reindex(at).to_numpy(dtype=float), n)
            beta[i] = b
            resid[i] = raw[i] - b * ref_k[ref].reindex(at).to_numpy(dtype=float)
        return pd.DataFrame({"xs_raw": raw, "xs_beta": beta, "xs_ret": resid}, index=bars.index)

    def on_bar(self, ctx: Context, data: DataView) -> Decision:
        p = self.p
        if self.last_rebalance is not None:
            since = len(ctx.calendar.sessions(self.last_rebalance, ctx.session)) - 1
            if since < p.hold_sessions:
                return None
        members = self.members(ctx)
        cs = data.cross_section("close", "xs_raw", "xs_ret")
        closes = cs.values["close"]
        if not bottom_picks(cs.symbols, cs.values["xs_raw"], closes, members, p.min_price, 1):
            return None  # nothing rankable yet: the clock starts when the champion's would
        self.last_rebalance = ctx.session
        picks = bottom_picks(cs.symbols, cs.values["xs_ret"], closes, members, p.min_price, p.n_long)
        if not picks:  # beta still warming up: keep what's held
            return None
        return {s: p.gross / len(picks) for s in picks}
