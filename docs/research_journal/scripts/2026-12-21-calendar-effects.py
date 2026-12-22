"""Calendar effects on SPY (journal 2026-12-21-calendar-effects): run statistics, overlay, paired test.

Run from the repo root (reads experiments/runs read-only; no new trials):

    python <this script> <1x run id> <2x run id> [<1x run id> <2x run id> ...]

Per run (the "in cash otherwise" strategy itself): trades, average net and gross bps per trade, hit rate,
Sharpe, CAGR, max drawdown, exposure, beta / correlation to SPY, SPY's Sharpe on the same sessions, the
runner's random-entry check, and the paired test `r - k r_SPY` (k = sd(r) / sd(r_SPY)): mean bps/day, naive
t, P(mean <= 0) from a 10-day circular block bootstrap (4,000 draws, seed 0).

Per pair, the overlay ("in SPY otherwise", an analysis, not an engine run): daily return
`0.5 r_SPY + 0.5 r_run`, i.e. 50% of equity always in SPY and the other 50% in SPY only inside the windows
(100% invested in the windows, 50% outside), rebalanced daily at no cost; r_SPY is the run's own benchmark
column (buy and hold SPY through the engine, same costs). Same statistics, paired against SPY.
"""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from walkforward.research.phases import load_run, series_stats

RUNS = Path("experiments/runs")


def paired(d: pd.Series, block: int = 10, samples: int = 4000, seed: int = 0) -> dict[str, float]:
    x = d.to_numpy()
    n = len(x)
    t = x.mean() / x.std(ddof=1) * np.sqrt(n)
    rng = np.random.default_rng(seed)
    nb = int(np.ceil(n / block))
    means = np.empty(samples)
    for i in range(samples):
        starts = rng.integers(0, n, nb)
        idx = (starts[:, None] + np.arange(block)[None, :]).ravel()[:n] % n
        means[i] = x[idx].mean()
    return {"bps": x.mean() * 1e4, "t": t, "p": float((means <= 0).mean())}


def stats(s: pd.Series, b: pd.Series) -> dict[str, object]:
    st, spy = series_stats(s, b), series_stats(b, b)
    k = s.std() / b.std()
    out: dict[str, object] = {
        "sessions": len(s),
        "first": str(s.index[0]),
        "last": str(s.index[-1]),
        "sharpe": st.sharpe,
        "cagr": st.cagr,
        "max_dd": st.max_drawdown,
        "beta": st.beta,
        "corr": st.corr,
        "spy_sharpe": spy.sharpe,
        "spy_cagr": spy.cagr,
        "spy_max_dd": spy.max_drawdown,
    }
    out |= {f"vm_{a}": v for a, v in paired(s - k * b).items()}
    return out


def report(run: str) -> tuple[dict[str, object], pd.Series, pd.Series]:
    r = load_run(run, RUNS)
    s, b = r["strategy"], r["benchmark"]
    trades = pd.read_parquet(RUNS / run / "trades.parquet")
    summary = json.loads((RUNS / run / "summary.json").read_text(encoding="utf-8"))
    checks = {c["name"]: c for c in summary["checks"]}
    notional = trades["quantity"] * trades["entry_price"]
    out: dict[str, object] = {
        "run": run,
        "trades": len(trades),
        "avg_net_bps": float((trades["pnl"] / notional).mean() * 1e4),
        "avg_gross_bps": float(((trades["pnl"] + trades["costs"]) / notional).mean() * 1e4),
        "hit_rate": float((trades["pnl"] > 0).mean()),
        "exposure": summary["metrics"]["exposure"],
        "random_entry": {k: checks["random_entry"][k] for k in ("passed", "value", "threshold")},
        "exit_reasons": trades["exit_reason"].value_counts().to_dict(),
        "sessions_held": trades["sessions_held"].value_counts().sort_index().to_dict(),
    }
    out |= stats(s, b)
    return out, s, b


if __name__ == "__main__":
    ids = sys.argv[1:]
    for one, two in zip(ids[::2], ids[1::2], strict=True):
        for run in (one, two):
            row, s, b = report(run)
            print(json.dumps(row, default=float))
            overlay = 0.5 * b + 0.5 * s
            print(json.dumps({"overlay_of": run} | stats(overlay, b), default=float))
