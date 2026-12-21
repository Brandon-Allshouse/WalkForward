"""Post-earnings drift (journal 2026-12-21-earnings-drift): per-run statistics and the paired test vs SPY.

Run from the repo root (reads experiments/runs read-only):

    python <this script> <run id> [<run id> ...]

Per run: trades, average net bps per trade (P&L over entry notional, costs included), hit rate, Sharpe,
CAGR, max drawdown, exposure, beta / correlation to SPY, SPY's Sharpe on the same sessions, the runner's
random-entry check, and the paired test `r - k r_SPY` (k = sd(r) / sd(r_SPY)): mean bps/day, naive t, and
P(mean <= 0) from a 10-day circular block bootstrap (4,000 draws, seed 0).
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


def report(run: str) -> dict[str, object]:
    r = load_run(run, RUNS)
    s, b = r["strategy"], r["benchmark"]
    st, spy = series_stats(s, b), series_stats(b, b)
    trades = pd.read_parquet(RUNS / run / "trades.parquet")
    summary = json.loads((RUNS / run / "summary.json").read_text(encoding="utf-8"))
    checks = {c["name"]: c for c in summary["checks"]}
    notional = trades["quantity"] * trades["entry_price"]
    net = trades["pnl"] / notional
    k = s.std() / b.std()
    out: dict[str, object] = {
        "run": run,
        "trades": len(trades),
        "avg_net_bps": float(net.mean() * 1e4),
        "hit_rate": float((trades["pnl"] > 0).mean()),
        "sharpe": st.sharpe,
        "cagr": st.cagr,
        "max_dd": st.max_drawdown,
        "beta": st.beta,
        "corr": st.corr,
        "exposure": summary["metrics"]["exposure"],
        "spy_sharpe": spy.sharpe,
        "random_entry": {k2: checks["random_entry"][k2] for k2 in ("passed", "value", "threshold")},
        "exit_reasons": trades["exit_reason"].value_counts().to_dict(),
    }
    out |= {f"vm_{a}": v for a, v in paired(s - k * b).items()}
    return out


if __name__ == "__main__":
    for run_id in sys.argv[1:]:
        print(json.dumps(report(run_id), default=float))
