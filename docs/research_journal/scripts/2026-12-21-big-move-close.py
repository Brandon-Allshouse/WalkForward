"""End-of-day momentum on big-move days (journal 2026-12-21-big-move-close): signal check and run statistics.

Run from the repo root (reads the bar cache offline and experiments/runs read-only; no new trials):

    python <this script> signal
    python <this script> runs <run id> [<run id> ...]

`signal` recomputes the rule from the cached minute bars without the strategy's code: per symbol and session
the move from the previous last close to the close of the last bar starting before 15:30 (12:30 on half-days),
sigma = std of the 20 previous daily returns, and the traded return from the 15:30 open to the 15:59 open.
`runs` is the statistics of 2026-12-21-intraday-momentum.py.
"""

import importlib.util
import json
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from walkforward.config import load_system_config
from walkforward.data.bars import NY, Feed, Timeframe
from walkforward.data.service import open_data
from walkforward.research.splits import research_cutoff

SYMBOLS = ["SPY", "QQQ"]
START, OOS, END = date(2016, 1, 4), date(2018, 5, 2), date(2026, 6, 18)


def clustered_t(values: pd.Series) -> float:
    """t of the mean with errors clustered by session (index level `session`)."""
    x = values - values.mean()
    sums = x.groupby(level="session").sum()
    g = len(sums)
    return float(values.mean() / (np.sqrt((sums**2).sum() * g / (g - 1)) / len(values)))


def table() -> pd.DataFrame:
    system = load_system_config()
    if research_cutoff(date.today(), system.evaluator.research_cutoff_months) < END:
        raise SystemExit("END is past the research cutoff")
    ctx = open_data(system, None, offline=True)
    parts = []
    for symbol in SYMBOLS:
        b = ctx.cache.get_bars([symbol], START, END, Timeframe.MIN1, feed=Feed.SIP, offline=True)
        daily = ctx.cache.get_bars(
            [symbol],
            START,
            END,
            Timeframe.DAY1,
            feed=Feed.SIP,
            offline=True,
            adjusted=True,
            actions=ctx.actions,
        )
        raw = ctx.cache.get_bars([symbol], START, END, Timeframe.DAY1, feed=Feed.SIP, offline=True)
        days = pd.DatetimeIndex(raw.index.get_level_values("timestamp")).tz_convert(NY).date
        factor = pd.Series((daily["close"] / raw["close"]).to_numpy(), index=days)
        t = pd.DatetimeIndex(b.index.get_level_values("timestamp")).tz_convert(NY)
        b = b.assign(day=t.date, minute=t.hour * 60 + t.minute)
        rows = []
        for d, g in b.groupby("day"):
            shut = ctx.calendar.open_close(d)[1].tz_convert(NY)
            c = shut.hour * 60 + shut.minute
            at = g.set_index("minute")
            before = at[at.index < c - 30]
            if before.empty or c - 30 not in at.index or c - 1 not in at.index:
                rows.append((d, np.nan, at["close"].iloc[-1], np.nan))
                continue
            traded = at.loc[c - 1, "open"] / at.loc[c - 30, "open"] - 1
            rows.append((d, before["close"].iloc[-1], at["close"].iloc[-1], traded))
        s = pd.DataFrame(rows, columns=["session", "p1530", "last", "traded"]).set_index("session")
        f = factor.reindex(s.index)
        last = s["last"] * f
        s["move"] = s["p1530"] * f / last.shift(1) - 1
        s["sigma"] = last.pct_change().rolling(20).std().shift(1)
        s["z"] = s["move"] / s["sigma"]
        parts.append(s.assign(symbol=symbol).reset_index())
    return pd.concat(parts).dropna(subset=["z", "traded"]).set_index(["symbol", "session"])


def signal() -> None:
    full = table()
    sessions = full.index.get_level_values("session")
    for period, df in (("full", full), ("oos", full[sessions >= OOS])):
        groups = {
            "long (z > 1)": df[df["z"] > 1],
            "short (z < -1)": df[df["z"] < -1],
            "both (|z| > 1)": df[df["z"].abs() > 1],
            "inside (|z| <= 1)": df[df["z"].abs() <= 1],
        }
        for name, g in groups.items():
            for symbol in ("SPY", "QQQ", "pooled"):
                h = g if symbol == "pooled" else g[g.index.get_level_values("symbol") == symbol]
                r = np.sign(h["z"]) * h["traded"] * 1e4
                row = {
                    "period": period,
                    "group": name,
                    "symbol": symbol,
                    "n": len(r),
                    "sessions": h.index.get_level_values("session").nunique(),
                    "mean_signed_bps": r.mean(),
                    "t": r.mean() / r.std() * np.sqrt(len(r)),
                    "t_clustered": clustered_t(r),
                    "median_bps": r.median(),
                    "sd_bps": r.std(),
                    "hit": (r > 0).mean(),
                }
                print(json.dumps(row, default=float))
        for symbol in SYMBOLS:
            h = df.xs(symbol, level="symbol")
            corr = {m: float(h["z"].corr(h["traded"], method=m)) for m in ("pearson", "spearman")}
            print(json.dumps({"period": period, "corr z vs traded": symbol, "n": len(h)} | corr))


def runs(ids: list[str]) -> None:
    path = Path(__file__).with_name("2026-12-21-intraday-momentum.py")
    spec = importlib.util.spec_from_file_location("intraday_momentum_stats", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.runs(ids)


if __name__ == "__main__":
    if sys.argv[1] == "signal":
        signal()
    else:
        runs(sys.argv[2:])
