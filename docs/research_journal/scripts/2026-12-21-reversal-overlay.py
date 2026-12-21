"""Study B analysis (journal 2026-12-21-reversal-overlay): blends of SPY and the reversal, paired vs SPY."""

import json
import sys

import numpy as np
import pandas as pd

RUNS = "experiments/runs"  # run from the repo root
P = 252


def daily(run: str) -> pd.DataFrame:
    eq = pd.read_parquet(f"{RUNS}/{run}/daily_equity.parquet")
    return eq.pct_change().dropna()


def stats(r: pd.Series, spy: pd.Series) -> dict[str, float]:
    eq = (1 + r).cumprod()
    years = len(r) / P
    cov = np.cov(r, spy)
    return {
        "sharpe": r.mean() / r.std() * np.sqrt(P),
        "cagr": eq.iloc[-1] ** (1 / years) - 1,
        "maxdd": (eq / eq.cummax() - 1).min(),
        "corr": float(np.corrcoef(r, spy)[0, 1]),
        "beta": cov[0, 1] / cov[1, 1],
    }


def paired(d: pd.Series, block: int = 10, samples: int = 4000, seed: int = 0) -> dict[str, float]:
    x = d.to_numpy()
    n = len(x)
    t = x.mean() / x.std(ddof=1) * np.sqrt(n)
    rng = np.random.default_rng(seed)
    nb = int(np.ceil(n / block))
    means = np.empty(samples)
    for i in range(samples):
        starts = rng.integers(0, n, nb)
        idx = (starts[:, None] + np.arange(block)[None, :]).ravel()[:n] % n  # circular blocks
        means[i] = x[idx].mean()
    p = float((means <= 0).mean())  # share of resampled means at or below zero
    return {"bps": x.mean() * 1e4, "t": t, "p": p}


def compare(r: pd.Series, spy: pd.Series) -> dict[str, float]:
    k = r.std() / spy.std()
    prim = paired(r - k * spy)
    raw = paired(r - spy)
    return {"k": k, **{f"vm_{a}": b for a, b in prim.items()}, **{f"raw_{a}": b for a, b in raw.items()}}


def hedged(rev: pd.Series, spy: pd.Series) -> tuple[pd.Series, pd.Series]:
    cov = rev.rolling(252, min_periods=60).cov(spy)
    var = spy.rolling(252, min_periods=60).var()
    beta = (cov / var).shift(1)  # sessions before t only
    ok = beta.notna()
    return (spy + 0.5 * (rev - beta * spy))[ok], beta[ok]


def main() -> None:
    champ = {"1x": "20261218-180105-1c070dc6", "2x": "20261218-192649-4114df27"}
    blend_c = dict(zip(["1x", "2x"], sys.argv[1:3], strict=False))
    out = {}
    for cost, run in champ.items():
        d = daily(run)
        rev, spy = d["strategy"], d["benchmark"]
        rows = {"SPY": spy, "champion": rev, "A 50/50": 0.5 * spy + 0.5 * rev}
        b, beta = hedged(rev, spy)
        rows["B hedged overlay"] = b
        if cost in blend_c:
            c = daily(blend_c[cost])
            rows["C sectors 50/50 (engine)"] = c["strategy"]
            # the engine run's own benchmark must equal the champion run's SPY on the same sessions
            assert np.allclose(c["benchmark"].reindex(spy.index), spy), "benchmark mismatch"
        res = {}
        for name, r in rows.items():
            s = spy.reindex(r.index)
            res[name] = {
                **stats(r, s),
                **(compare(r, s) if name != "SPY" else {}),
                "sessions": len(r),
                "spy_sharpe_same": stats(s, s)["sharpe"],
            }
        res["B hedged overlay"]["beta_mean"] = float(beta.mean())
        out[cost] = res
    for cost, res in out.items():
        print(f"== {cost}")
        for name, m in res.items():
            print(name, json.dumps({k: round(float(v), 4) for k, v in m.items()}))


if __name__ == "__main__":
    main()
