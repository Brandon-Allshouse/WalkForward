"""Overnight-intraday tug of war (journal 2026-12-21-tug-of-war): IC check and run statistics.

Run from the repo root (reads the bar cache offline and experiments/runs read-only; no new trials):

    python <this script> ic
    python <this script> runs <run id> [<run id> ...]

`ic` recomputes the signal from adjusted daily bars without the strategy's code (wide open and close tables):
per session t the Spearman correlation of minus the 21-session overnight return with the next session's
open-to-close (and close-to-open) return over the eligible names, and the gross next-day return of the 10
weakest, 10 strongest and all eligible names. `runs` is the statistics of 2026-12-21-intraday-momentum.py.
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
from walkforward.data.service import open_data, resolve_symbols, universe_path
from walkforward.data.universe import tradable_on
from walkforward.research.splits import research_cutoff

START, OOS, END = date(2016, 4, 1), date(2018, 5, 2), date(2026, 6, 18)
LOOKBACK, N, MIN_PRICE = 21, 10, 10.0


def nw_t(x: pd.Series, lags: int = 5) -> float:
    """Newey-West t of a mean."""
    u = (x - x.mean()).to_numpy()
    n = len(u)
    s = u @ u + 2 * sum((1 - k / (lags + 1)) * (u[k:] @ u[:-k]) for k in range(1, lags + 1))
    return float(x.mean() / (np.sqrt(s) / n))


def ic() -> None:
    system = load_system_config()
    if research_cutoff(date.today(), system.evaluator.research_cutoff_months) < END:
        raise SystemExit("END is past the research cutoff")
    ctx = open_data(system, None, offline=True)
    symbols = resolve_symbols(ctx, "universe")

    def wide(adjusted: bool, field: str) -> pd.DataFrame:
        extra = {"adjusted": True, "actions": ctx.actions} if adjusted else {}
        b = ctx.cache.get_bars(symbols, START, END, Timeframe.DAY1, feed=Feed.SIP, offline=True, **extra)
        w = b[field].unstack("symbol")
        w.index = pd.DatetimeIndex(w.index).tz_convert(NY).date
        return w

    o, c, raw = wide(True, "open"), wide(True, "close"), wide(False, "close")
    night = o / c.shift(1) - 1
    day = c / o - 1
    signal = np.log1p(night).rolling(LOOKBACK).sum()
    actions = ctx.actions.read(symbols)
    ex: dict[str, set[date]] = {}
    for s, d in zip(actions["symbol"], actions["ex_date"], strict=True):
        ex.setdefault(str(s), set()).add(d)
    uni = pd.read_parquet(universe_path(ctx))
    exclusion = system.universe.corporate_action_exclusion_days
    rows = []
    for t, nxt in zip(signal.index[:-1], signal.index[1:], strict=True):
        members = [s for s in tradable_on(uni, t, ctx.calendar, ex, exclusion) if s in signal.columns]
        x = signal.loc[t, members][raw.loc[t, members] >= MIN_PRICE].dropna()
        if len(x) < 2 * N:
            continue
        y, z = day.loc[nxt, x.index], night.loc[nxt, x.index]
        order = x.sort_values().index
        rows.append(
            {
                "session": nxt,
                "n": len(x),
                "ic_day": (-x).corr(y, method="spearman"),
                "ic_night": (-x).corr(z, method="spearman"),
                "weak": y[order[:N]].mean() * 1e4,
                "strong": y[order[-N:]].mean() * 1e4,
                "all": y.mean() * 1e4,
                "weak_night": z[order[:N]].mean() * 1e4,
                "strong_night": z[order[-N:]].mean() * 1e4,
            }
        )
    df = pd.DataFrame(rows).set_index("session")
    df["weak-strong"] = df["weak"] - df["strong"]
    df["weak-all"] = df["weak"] - df["all"]
    df["ls (half each side)"] = df["weak-strong"] / 2
    for period, part in (("full", df), ("oos", df[df.index >= OOS])):
        print(json.dumps({"period": period, "sessions": len(part), "names": part["n"].mean()}))
        for col in df.columns.drop("n"):
            v = part[col].dropna()
            naive = v.mean() / v.std() * np.sqrt(len(v))
            print(json.dumps({"period": period, "what": col, "mean": v.mean(), "t": naive, "nw_t": nw_t(v)}))
    yearly = df[["ic_day", "weak", "strong", "all"]].groupby([d.year for d in df.index]).mean()
    print(yearly.round(4).to_string())


def runs(ids: list[str]) -> None:
    path = Path(__file__).with_name("2026-12-21-intraday-momentum.py")
    spec = importlib.util.spec_from_file_location("intraday_momentum_stats", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.runs(ids)


if __name__ == "__main__":
    if sys.argv[1] == "ic":
        ic()
    else:
        runs(sys.argv[2:])
