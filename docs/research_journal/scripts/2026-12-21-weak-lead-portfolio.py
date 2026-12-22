"""Equal-risk portfolio of the weak leads (journal 2026-12-21-weak-lead-portfolio), from stored returns.

Run from the repo root (reads experiments/ read-only; registers no trials):

    python <this script> <2x gaps run id> <2x overnight run id>

Each sleeve is a stored walk-forward's daily returns. Weights are set at the first reported session and each
month's first session from the trailing volatility up to the session before, and drift in between.
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

from walkforward.research.phases import load_run, series_stats

RUNS, MODELS = Path("experiments/runs"), Path("experiments/models")
FIRST, LAST = "2021-08-24", "2026-06-15"
BURN_IN, LOOKBACK = 60, 252
HALF_SPREAD = 4e-4  # a side at 1x
MODEL = "ridge_30m_lean-20261218-023009-fd0478b1"
REVERSAL = {1: "20261219-001523-1922d663", 2: "20261219-002431-f8d83256"}
GAPS = {1: "20261218-182312-103a2839"}
OVERNIGHT = {1: "20261215-181518-e9548e43"}


def load(cost: int) -> tuple[pd.DataFrame, pd.Series]:
    """The sleeves' daily returns and SPY's on the common sessions (the reversal run's session list)."""
    reversal = load_run(REVERSAL[cost], RUNS).loc[FIRST:LAST]
    model = pd.read_csv(MODELS / MODEL / "daily_returns.csv", dtype={"session": str}, index_col="session")
    sleeves = {
        "reversal": reversal["strategy"],
        "gaps": load_run(GAPS[cost], RUNS)["strategy"],
        "model": model[f"{cost}.0"],
        "overnight": load_run(OVERNIGHT[cost], RUNS)["strategy"],
    }
    for name, r in sleeves.items():
        missing = reversal.index.difference(r.index)
        if len(missing):
            print(f"  {cost}x {name}: no data on {list(missing)}, counted as 0")
    table = pd.DataFrame({k: r.reindex(reversal.index) for k, r in sleeves.items()}).fillna(0.0)
    return table, reversal["benchmark"]


def target_weights(history: pd.DataFrame) -> np.ndarray:
    """Inverse trailing volatility, each volatility floored at the median of the sleeves'."""
    s = history.tail(LOOKBACK).std(ddof=1).to_numpy()
    inv = 1 / np.maximum(s, np.median(s))
    return inv / inv.sum()


def book(sleeves: pd.DataFrame, cost: int) -> tuple[pd.Series, pd.DataFrame, float]:
    """Daily returns after the burn-in, the weights at each reset, and the total rebalancing cost."""
    r = sleeves.to_numpy()
    months = [d[:7] for d in sleeves.index]
    held = np.zeros(r.shape[1])  # sleeve values as fractions of the book, before today's return
    out, resets, paid = [], {}, 0.0
    for t in range(BURN_IN, len(r)):
        fee = 0.0
        if t == BURN_IN or months[t] != months[t - 1]:
            w = target_weights(sleeves.iloc[:t])  # sessions before t only
            fee = float(np.abs(w - held).sum()) * HALF_SPREAD * cost
            held, resets[sleeves.index[t]] = w, w
            paid += fee
        grown = held * (1 + r[t])
        out.append((1 - fee) * grown.sum() - 1)
        held = grown / grown.sum()
    weights = pd.DataFrame.from_dict(resets, orient="index", columns=sleeves.columns)
    return pd.Series(out, index=sleeves.index[BURN_IN:]), weights, paid


def paired(d: pd.Series, block: int = 10, samples: int = 4000, seed: int = 0) -> str:
    """Mean bps a day, naive t, circular block bootstrap P(mean <= 0) (as in 2026-12-21-reversal-overlay)."""
    x = d.to_numpy()
    n = len(x)
    rng = np.random.default_rng(seed)
    offsets = np.arange(block)
    means = np.empty(samples)
    for i in range(samples):
        starts = rng.integers(0, n, int(np.ceil(n / block)))
        means[i] = x[(starts[:, None] + offsets).ravel()[:n] % n].mean()
    t = x.mean() / x.std(ddof=1) * np.sqrt(n)
    return f"{x.mean() * 1e4:+.2f} bps/day (t {t:+.2f}, P {(means <= 0).mean():.2f})"


def intercept(r: pd.Series, spy: pd.Series, lags: int = 5) -> str:
    """OLS intercept on SPY in bps a day with its Newey-West t."""
    x = np.column_stack([np.ones(len(spy)), spy.to_numpy()])
    bread = np.linalg.inv(x.T @ x)
    coef = bread @ x.T @ r.to_numpy()
    u = x * (r.to_numpy() - x @ coef)[:, None]
    meat = u.T @ u
    for k in range(1, lags + 1):
        g = u[k:].T @ u[:-k]
        meat += (1 - k / (lags + 1)) * (g + g.T)
    se = np.sqrt((bread @ meat @ bread)[0, 0])
    return f"{coef[0] * 1e4:+.2f} (t {coef[0] / se:+.2f})"


def report(cost: int) -> None:
    print(f"== {cost}x costs")
    sleeves, spy_all = load(cost)
    spy = spy_all.iloc[BURN_IN:]
    print(f"  reported sessions {spy.index[0]}..{spy.index[-1]} ({len(spy)})")
    books = {}
    for name, cols in {
        "BOOK primary": list(sleeves.columns),
        "BOOK no overnight (secondary)": ["reversal", "gaps", "model"],
    }.items():
        books[name], weights, paid = book(sleeves[cols], cost)
        mean, top = weights.mean().round(3).to_dict(), weights.max().round(3).to_dict()
        print(f"  {name}: mean weights {mean}, max {top}")
        print(f"    {len(weights)} resets, rebalancing cost {paid:.3%} of the book in total")
    shown = sleeves.iloc[BURN_IN:]
    for name, r in {"SPY": spy, **{c: shown[c] for c in shown}, **books}.items():
        s = series_stats(r, spy)
        print(
            f"  {name:30} Sharpe {s.sharpe:+.3f} CAGR {s.cagr:+.2%} maxDD {s.max_drawdown:.2%} vol "
            f"{r.std() * np.sqrt(252):.2%} beta {s.beta:+.3f} corr {s.corr:+.2f} active {(r != 0).mean():.0%}"
        )
        if name != "SPY":
            print(f"      vol-matched {paired(r - r.std() / spy.std() * spy)}; raw {paired(r - spy)}")
            print(f"      intercept on SPY {intercept(r, spy)}")
    print(shown.assign(SPY=spy).corr().round(2).to_string())


if __name__ == "__main__":
    GAPS[2], OVERNIGHT[2] = sys.argv[1:3]
    for level in (1, 2):
        report(level)
