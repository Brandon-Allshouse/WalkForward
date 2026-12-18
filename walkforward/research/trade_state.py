"""Trade-conditional state filters, as a post-hoc diagnostic on a run's trade log.

Hurst trade-state filter (from an external, unreviewed write-up; journal 2026-12-18-regime-filters):
for each completed trade, X = H(bars of the trade) - H(the same number of bars before it), with H a
mean-absolute-difference Hurst exponent averaged over open/high/low/close. Trade i is taken only when
the last earlier valid trade's X is at or above both the running mean of X and the X before it
(state ABOVE_UP). Control: take trade i only when the previous completed trade won.

Causality: trade i's state uses only trades of the same symbol that *exited before i's entry fill*
(their exit bar is complete by i's decision bar). This is a diagnostic on existing trades: it does not
re-simulate, so it is not a registry trial.

    python -m walkforward.research.trade_state <run_id> [--nmin 12]
"""

from __future__ import annotations

import json
import math
import sys
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pandas as pd

from walkforward.config import load_system_config
from walkforward.data import service
from walkforward.data.bars import Feed, Timeframe
from walkforward.research.registry import Registry

STATES = ("ABOVE_UP", "ABOVE_DOWN", "BELOW_UP", "BELOW_DOWN", "UNKNOWN")
OHLC = ("open", "high", "low", "close")


def hurst(x: np.ndarray) -> float:
    """Slope of log K(tau) on log tau, K(tau) = mean |x[t+tau] - x[t]|, tau = 1..floor(n/2), clipped
    to [0, 1]. NaN with fewer than two usable lags (K > 0)."""
    x = np.asarray(x, dtype=float)
    n = len(x)
    tau_max = n // 2
    if tau_max < 2:
        return math.nan
    i, j = np.triu_indices(n, k=1)
    lag = j - i
    keep = lag <= tau_max
    lag = lag[keep]
    diff = np.abs(x[j[keep]] - x[i[keep]])
    sums = np.bincount(lag, weights=diff, minlength=tau_max + 1)[1:]
    counts = np.bincount(lag, minlength=tau_max + 1)[1:]
    k = sums / counts
    taus = np.arange(1, tau_max + 1, dtype=float)
    ok = k > 0
    if ok.sum() < 2:
        return math.nan
    slope = float(np.polyfit(np.log(taus[ok]), np.log(k[ok]), 1)[0])
    return min(max(slope, 0.0), 1.0)


def window_hurst(window: pd.DataFrame) -> float:
    """Mean Hurst exponent of a window's open, high, low and close series (NaN if none is defined)."""
    values = [hurst(window[c].to_numpy()) for c in OHLC]
    finite = [v for v in values if math.isfinite(v)]
    return float(np.mean(finite)) if finite else math.nan


def trade_x(trades: pd.DataFrame, bars: pd.DataFrame, nmin: int) -> pd.DataFrame:
    """Per trade: n_bars (entry bar to exit bar, inclusive), valid, h_in, h_pre and x = h_in - h_pre.

    `bars` are raw bars indexed [timestamp, symbol]; a trade's entry/exit bar is the bar starting at
    its entry/exit fill time (fills happen at a bar's open)."""
    out = pd.DataFrame(index=trades.index, columns=["n_bars", "valid", "h_in", "h_pre", "x"], dtype=float)
    out["valid"] = False
    for symbol, group in trades.groupby("symbol"):
        sym = bars.xs(symbol, level="symbol").sort_index()
        stamps = pd.DatetimeIndex(sym.index).as_unit("ns").asi8
        ohlc = pd.DataFrame(sym[list(OHLC)])
        for idx, row in group.iterrows():
            s = _bar_index(stamps, row["entry_time"])
            e = _bar_index(stamps, row["exit_time"])
            if s is None or e is None or e < s:
                continue
            n = e - s + 1
            out.at[idx, "n_bars"] = n
            if n < nmin or s - n < 0:
                continue
            h_in = window_hurst(pd.DataFrame(ohlc.iloc[s : e + 1]))
            h_pre = window_hurst(pd.DataFrame(ohlc.iloc[s - n : s]))
            out.at[idx, "h_in"], out.at[idx, "h_pre"] = h_in, h_pre
            if math.isfinite(h_in) and math.isfinite(h_pre):
                out.at[idx, "x"] = h_in - h_pre
                out.at[idx, "valid"] = True
    out["valid"] = out["valid"].astype(bool)
    return out


def _bar_index(stamps: np.ndarray, ts: pd.Timestamp) -> int | None:
    value = pd.Timestamp(ts).as_unit("ns").value
    i = int(np.searchsorted(stamps, value))
    return i if i < len(stamps) and stamps[i] == value else None


def _ns(times: pd.Series) -> np.ndarray:
    out: np.ndarray = pd.DatetimeIndex(times).as_unit("ns").asi8
    return out


def hurst_states(trades: pd.DataFrame, x: pd.Series, valid: pd.Series) -> pd.Series:
    """State of each trade from the valid trades of its symbol that exited before its entry."""
    state = pd.Series("UNKNOWN", index=trades.index, dtype=object)
    for _, group in trades.groupby("symbol"):
        done = group[valid.loc[group.index]].sort_values("exit_time")
        exits = _ns(done["exit_time"])
        xs = x.loc[done.index].to_numpy(dtype=float)
        running = np.cumsum(xs) / np.arange(1, len(xs) + 1)
        for idx, row in group.iterrows():
            entry = pd.Timestamp(row["entry_time"]).value
            k = int(np.searchsorted(exits, entry, side="left"))  # only trades with exit < entry
            if k < 2:
                continue
            xj, xprev, mu = xs[k - 1], xs[k - 2], running[k - 1]
            state.at[idx] = ("ABOVE" if xj >= mu else "BELOW") + ("_UP" if xj >= xprev else "_DOWN")
    return state


def previous_winner(trades: pd.DataFrame) -> pd.Series:
    """WIN / LOSS: whether the symbol's last trade that exited before this entry made money after
    costs (UNKNOWN for the first)."""
    state = pd.Series("UNKNOWN", index=trades.index, dtype=object)
    for _, group in trades.groupby("symbol"):
        done = group.sort_values("exit_time")
        exits = _ns(done["exit_time"])
        pnl = done["pnl"].to_numpy(dtype=float)
        for idx, row in group.iterrows():
            k = int(np.searchsorted(exits, pd.Timestamp(row["entry_time"]).value, side="left"))
            if k >= 1:
                state.at[idx] = "WIN" if pnl[k - 1] > 0 else "LOSS"
    return state


def net_bps(trades: pd.DataFrame, cost_multiple: float = 1.0) -> pd.Series:
    """Net return of each trade in bps of its entry value; at `cost_multiple` x the costs paid
    (the run's costs are 1x: 2x subtracts them once more)."""
    notional = (trades["quantity"].abs() * trades["entry_price"]).astype(float)
    pnl = trades["pnl"].astype(float) - (cost_multiple - 1.0) * trades["costs"].astype(float)
    return pnl / notional * 1e4


def welch_t(a: Sequence[float] | np.ndarray, b: Sequence[float] | np.ndarray) -> float:
    """Welch's t statistic of mean(a) - mean(b) (NaN with fewer than two values on a side)."""
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    if len(a) < 2 or len(b) < 2:
        return math.nan
    se = math.sqrt(a.var(ddof=1) / len(a) + b.var(ddof=1) / len(b))
    return float((a.mean() - b.mean()) / se) if se > 0 else math.nan


def state_table(state: pd.Series, bps1: pd.Series, bps2: pd.Series) -> pd.DataFrame:
    """Per state: trades, mean net bps at 1x and 2x, and Welch t of the state vs all other trades."""
    rows = []
    for name in pd.unique(state):
        inside = state == name
        rows.append(
            {
                "state": name,
                "trades": int(inside.sum()),
                "bps_1x": float(bps1[inside].mean()),
                "bps_2x": float(bps2[inside].mean()),
                "t_1x_vs_rest": welch_t(bps1[inside], bps1[~inside]),
                "t_2x_vs_rest": welch_t(bps2[inside], bps2[~inside]),
            }
        )
    rows.append(
        {
            "state": "ALL",
            "trades": len(state),
            "bps_1x": float(bps1.mean()),
            "bps_2x": float(bps2.mean()),
            "t_1x_vs_rest": math.nan,
            "t_2x_vs_rest": math.nan,
        }
    )
    return pd.DataFrame(rows).set_index("state")


def per_year(trades: pd.DataFrame, take: pd.Series, bps: pd.Series) -> pd.DataFrame:
    """Per entry year: trades taken / skipped by a filter and their mean net bps."""
    year = pd.DatetimeIndex(trades["entry_time"]).year
    rows = []
    for y in sorted(set(year)):
        in_year = year == y
        t, s = in_year & take.to_numpy(), in_year & ~take.to_numpy()
        rows.append(
            {
                "year": int(y),
                "taken": int(t.sum()),
                "taken_bps": float(bps[t].mean()) if t.any() else math.nan,
                "skipped": int(s.sum()),
                "skipped_bps": float(bps[s].mean()) if s.any() else math.nan,
            }
        )
    return pd.DataFrame(rows).set_index("year")


def main(argv: Sequence[str]) -> None:  # pragma: no cover - thin wrapper over the functions above
    run_id, nmin = argv[0], int(argv[argv.index("--nmin") + 1]) if "--nmin" in argv else 12
    system = load_system_config()
    record = Registry(system.research.registry).get_run(run_id)
    trades = pd.read_parquet(Path(record.artifacts_path) / "trades.parquet")
    run = record.config["run"]
    ctx = service.open_data(system, None, offline=True)
    first = (pd.Timestamp(trades["entry_time"].min()) - pd.Timedelta(days=30)).date()
    bars = ctx.cache.get_bars(
        sorted(trades["symbol"].unique()),
        first,
        pd.Timestamp(trades["exit_time"].max()).date(),
        Timeframe(run["timeframe"]),
        feed=Feed(run["feed"]),
        offline=True,
    )
    tx = trade_x(trades, bars, nmin)
    hs = hurst_states(trades, tx["x"], tx["valid"])
    pw = previous_winner(trades)
    b1, b2 = net_bps(trades, 1.0), net_bps(trades, 2.0)
    n = tx["n_bars"]
    print(f"run {run_id}: {len(trades)} trades, {int(tx['valid'].sum())} valid (N >= {nmin}); bars a trade:")
    print(n.describe().to_string())
    for title, st in (("Hurst state", hs), ("previous trade (control)", pw)):
        print(f"\n{title}\n" + state_table(st, b1, b2).round(2).to_string())
    for title, take in (("ABOVE_UP", hs == "ABOVE_UP"), ("previous winner", pw == "WIN")):
        print(f"\nper year, {title} vs the rest (1x bps)\n" + per_year(trades, take, b1).round(2).to_string())
        print(f"per year, {title} vs the rest (2x bps)\n" + per_year(trades, take, b2).round(2).to_string())
    print(json.dumps({"valid": int(tx["valid"].sum()), "trades": len(trades)}))


if __name__ == "__main__":  # pragma: no cover
    main(sys.argv[1:])
