"""Daily-horizon features (families A-F, H, I, M on daily bars) for 1-5 day models (SPEC §6.2).

Decisions are made at a session's close on SIP daily bars (final 16 minutes after the close, §3.5),
so every value at a session uses that session's bar and earlier ones only. Prices are
split/dividend-adjusted (`SymbolFrame.close`), dollar volume is raw price x raw volume. Names start
with `d_` to keep them apart from the intraday set.
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

from walkforward.data.calendar import MarketCalendar
from walkforward.features.base import NY, Family, Kind, SymbolFrame, log, safe_div, sqrt
from walkforward.features.registry import register
from walkforward.features.relative import vs_market, xs_rank

DAILY = Kind.DAILY
A, B, C, D, E, F, H, R, M = (
    Family.PRICE_ACTION, Family.TREND, Family.MOMENTUM, Family.MEAN_REVERSION, Family.VOLATILITY,
    Family.VOLUME_FLOW, Family.RELATIVE, Family.REGIME, Family.CALENDAR,
)  # fmt: skip
_CAL = MarketCalendar()


def _ret(f: SymbolFrame, n: int) -> pd.Series:
    return f.cached(f"d_ret_{n}", lambda: f.close / f.close.shift(n) - 1)


def _logret(f: SymbolFrame) -> pd.Series:
    return f.cached("d_logret", lambda: log(f.close / f.close.shift(1)))


# ---------------------------------------------------------------- A: price action
@register("d_ret_1d", A, DAILY, "1d")
def d_ret_1d(f: SymbolFrame) -> pd.Series:
    """Today's close-to-close return."""
    return _ret(f, 1)


@register("d_ret_5d", A, DAILY, "5d")
def d_ret_5d(f: SymbolFrame) -> pd.Series:
    """Return over the last 5 sessions."""
    return _ret(f, 5)


@register("d_ret_20d", A, DAILY, "20d")
def d_ret_20d(f: SymbolFrame) -> pd.Series:
    """Return over the last 20 sessions."""
    return _ret(f, 20)


@register("d_gap", A, DAILY, "1d")
def d_gap(f: SymbolFrame) -> pd.Series:
    """Today's overnight gap: open vs the previous close."""
    return f.adj("open") / f.close.shift(1) - 1


@register("d_intraday", A, DAILY, "1d")
def d_intraday(f: SymbolFrame) -> pd.Series:
    """Today's open-to-close move."""
    return f.close / f.adj("open") - 1


@register("d_range_pos_20d", A, DAILY, "20d")
def d_range_pos_20d(f: SymbolFrame) -> pd.Series:
    """Position of the close in the last 20 sessions' high-low range (0 = low, 1 = high)."""
    high = f.adj("high").rolling(20).max()
    low = f.adj("low").rolling(20).min()
    return safe_div(f.close - low, high - low)


# ---------------------------------------------------------------- B: trend
@register("d_ma_dist_50d", B, DAILY, "50d")
def d_ma_dist_50d(f: SymbolFrame) -> pd.Series:
    """Close vs its 50-day average."""
    return f.close / f.close.rolling(50).mean() - 1


@register("d_ma_dist_200d", B, DAILY, "200d")
def d_ma_dist_200d(f: SymbolFrame) -> pd.Series:
    """Close vs its 200-day average."""
    return f.close / f.close.rolling(200).mean() - 1


@register("d_trend_r2_20d", B, DAILY, "20d")
def d_trend_r2_20d(f: SymbolFrame) -> pd.Series:
    """R² of the close on time over 20 sessions (how clean the trend is)."""
    t = pd.Series(np.arange(len(f), dtype=float), index=f.index)
    return f.close.rolling(20).corr(t) ** 2


@register("d_breakout_50d", B, DAILY, "50d")
def d_breakout_50d(f: SymbolFrame) -> pd.Series:
    """Close vs the highest close of the previous 50 sessions."""
    return f.close / f.close.shift(1).rolling(50).max() - 1


# ---------------------------------------------------------------- C: momentum
def _rsi(f: SymbolFrame, n: int) -> pd.Series:
    diff = f.close.diff()
    gain = diff.clip(lower=0).rolling(n).mean()
    loss = (-diff).clip(lower=0).rolling(n).mean()
    rsi = 100 - 100 / (1 + safe_div(gain, loss))
    return rsi.where(~((loss == 0) & (gain > 0)), 100.0).where(diff.rolling(n).count() == n)


@register("d_rsi_2", C, DAILY, "2d")
def d_rsi_2(f: SymbolFrame) -> pd.Series:
    """2-day RSI (simple averages): the short-term overbought/oversold gauge."""
    return _rsi(f, 2)


@register("d_rsi_14", C, DAILY, "14d")
def d_rsi_14(f: SymbolFrame) -> pd.Series:
    """14-day RSI (simple averages)."""
    return _rsi(f, 14)


@register("d_mom_accel", C, DAILY, "10d")
def d_mom_accel(f: SymbolFrame) -> pd.Series:
    """5-day return minus the previous 5-day return."""
    r = _ret(f, 5)
    return r - r.shift(5)


# ---------------------------------------------------------------- D: mean reversion
@register("d_z_20d", D, DAILY, "20d")
def d_z_20d(f: SymbolFrame) -> pd.Series:
    """Z-score of the close vs its 20-day mean and standard deviation."""
    return safe_div(f.close - f.close.rolling(20).mean(), f.close.rolling(20).std())


@register("d_z_5d", D, DAILY, "5d")
def d_z_5d(f: SymbolFrame) -> pd.Series:
    """Z-score of the close vs its 5-day mean and standard deviation."""
    return safe_div(f.close - f.close.rolling(5).mean(), f.close.rolling(5).std())


# ---------------------------------------------------------------- E: volatility
@register("d_rv_20d", E, DAILY, "20d")
def d_rv_20d(f: SymbolFrame) -> pd.Series:
    """Daily volatility of the last 20 close-to-close log returns."""
    return f.cached("d_rv_20d", lambda: _logret(f).rolling(20).std())


@register("d_vol_ratio", E, DAILY, "60d")
def d_vol_ratio(f: SymbolFrame) -> pd.Series:
    """5-day volatility relative to 60-day volatility (> 1: unusually active)."""
    r = _logret(f)
    return safe_div(r.rolling(5).std(), r.rolling(60).std())


@register("d_parkinson_20d", E, DAILY, "20d")
def d_parkinson_20d(f: SymbolFrame) -> pd.Series:
    """Parkinson (high-low) volatility over 20 sessions."""
    hl = log(f.adj("high") / f.adj("low")) ** 2
    return sqrt(hl.rolling(20).mean() / (4 * np.log(2)))


@register("d_range_today", E, DAILY, "1d")
def d_range_today(f: SymbolFrame) -> pd.Series:
    """Today's high-low range relative to the 20-day average range."""
    rng = f.adj("high") / f.adj("low") - 1
    return safe_div(rng, rng.rolling(20).mean())


# ---------------------------------------------------------------- F: volume and flow
@register("d_rel_dvol", F, DAILY, "20d")
def d_rel_dvol(f: SymbolFrame) -> pd.Series:
    """Today's dollar volume vs the previous 20 sessions' average."""
    dv = f.dollar_volume
    return safe_div(dv, dv.shift(1).rolling(20).mean())


@register("d_log_dvol_20d", F, DAILY, "20d")
def d_log_dvol_20d(f: SymbolFrame) -> pd.Series:
    """Log of the 20-day average dollar volume (liquidity)."""
    avg = f.dollar_volume.rolling(20).mean()
    return log(avg.where(avg > 0))


@register("d_vol_price_corr", F, DAILY, "20d")
def d_vol_price_corr(f: SymbolFrame) -> pd.Series:
    """Correlation of daily returns with relative volume over 20 sessions (conviction behind moves)."""
    rel = safe_div(f.dollar_volume, f.dollar_volume.rolling(20).mean())
    return _ret(f, 1).rolling(20).corr(rel)


# ---------------------------------------------------------------- M: calendar
def _dates(f: SymbolFrame) -> list[date]:
    return [date.fromordinal(int(o)) for o in f.session]


@register("d_day_of_week", M, DAILY, "0")
def d_day_of_week(f: SymbolFrame) -> pd.Series:
    """Day of the week (0 = Monday)."""
    return pd.Series(pd.DatetimeIndex(f.index).tz_convert(NY).day_of_week.astype(float), index=f.index)


@register("d_month_turn", M, DAILY, "0")
def d_month_turn(f: SymbolFrame) -> pd.Series:
    """1 in the last 2 and first 3 sessions of a month, else 0."""
    out = []
    for d in _dates(f):
        nxt = _CAL.next_session(_CAL.next_session(d))
        prev = _CAL.offset_sessions(d, -3)
        out.append(float(nxt.month != d.month or prev.month != d.month))
    return pd.Series(out, index=f.index)


@register("d_pre_holiday", M, DAILY, "0")
def d_pre_holiday(f: SymbolFrame) -> pd.Series:
    """1 if the next session is more than 1 weekday away (a holiday or long weekend follows)."""
    out = []
    for d in _dates(f):
        gap = np.busday_count(d, _CAL.next_session(d))
        out.append(float(gap > 1))
    return pd.Series(out, index=f.index)


# ---------------------------------------------------------------- H: relative (panel)
@register("d_ret_1d_vs_spy", H, DAILY, "1d", cross=True, requires=("d_ret_1d",))
def d_ret_1d_vs_spy(panel: pd.DataFrame) -> pd.Series:
    """Today's return minus SPY's."""
    return vs_market(panel, "d_ret_1d")


@register("d_ret_5d_vs_spy", H, DAILY, "5d", cross=True, requires=("d_ret_5d",))
def d_ret_5d_vs_spy(panel: pd.DataFrame) -> pd.Series:
    """5-day return minus SPY's."""
    return vs_market(panel, "d_ret_5d")


@register("d_rank_ret_1d", H, DAILY, "1d", cross=True, requires=("d_ret_1d",))
def d_rank_ret_1d(panel: pd.DataFrame) -> pd.Series:
    """Cross-sectional rank of today's return."""
    return xs_rank(panel, "d_ret_1d")


@register("d_rank_ret_5d", H, DAILY, "5d", cross=True, requires=("d_ret_5d",))
def d_rank_ret_5d(panel: pd.DataFrame) -> pd.Series:
    """Cross-sectional rank of the 5-day return (short-term reversal)."""
    return xs_rank(panel, "d_ret_5d")


@register("d_rank_ret_20d", H, DAILY, "20d", cross=True, requires=("d_ret_20d",))
def d_rank_ret_20d(panel: pd.DataFrame) -> pd.Series:
    """Cross-sectional rank of the 20-day return."""
    return xs_rank(panel, "d_ret_20d")


@register("d_rank_rv_20d", H, DAILY, "20d", cross=True, requires=("d_rv_20d",))
def d_rank_rv_20d(panel: pd.DataFrame) -> pd.Series:
    """Cross-sectional rank of 20-day volatility."""
    return xs_rank(panel, "d_rv_20d")


@register("d_rank_rel_dvol", H, DAILY, "20d", cross=True, requires=("d_rel_dvol",))
def d_rank_rel_dvol(panel: pd.DataFrame) -> pd.Series:
    """Cross-sectional rank of today's relative dollar volume."""
    return xs_rank(panel, "d_rel_dvol")


# ---------------------------------------------------------------- I: regime (panel)
def _per_ts(panel: pd.DataFrame, values: pd.Series) -> pd.Series:
    return pd.Series(values.reindex(panel.index.get_level_values("timestamp")).to_numpy(), index=panel.index)


@register("d_mkt_ret_5d", R, DAILY, "5d", cross=True, requires=("d_ret_5d",))
def d_mkt_ret_5d(panel: pd.DataFrame) -> pd.Series:
    """SPY's 5-day return."""
    return _spy(panel, "d_ret_5d")


@register("d_mkt_rv_20d", R, DAILY, "20d", cross=True, requires=("d_rv_20d",))
def d_mkt_rv_20d(panel: pd.DataFrame) -> pd.Series:
    """SPY's 20-day volatility."""
    return _spy(panel, "d_rv_20d")


@register("d_breadth_ma50", R, DAILY, "50d", cross=True, requires=("d_ma_dist_50d",))
def d_breadth_ma50(panel: pd.DataFrame) -> pd.Series:
    """Share of symbols above their 50-day average."""
    above = (panel["d_ma_dist_50d"] > 0).where(panel["d_ma_dist_50d"].notna())
    return _per_ts(panel, above.groupby(level="timestamp").mean())


@register("d_dispersion_1d", R, DAILY, "1d", cross=True, requires=("d_ret_1d",))
def d_dispersion_1d(panel: pd.DataFrame) -> pd.Series:
    """Cross-sectional standard deviation of today's returns."""
    return _per_ts(panel, panel["d_ret_1d"].groupby(level="timestamp").std())


def _spy(panel: pd.DataFrame, column: str) -> pd.Series:
    if "SPY" not in panel.index.get_level_values("symbol"):
        return pd.Series(float("nan"), index=panel.index)
    return _per_ts(panel, panel[column].xs("SPY", level="symbol"))
