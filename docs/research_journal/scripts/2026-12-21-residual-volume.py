"""Residual and volume-conditioned reversal (journals 2026-12-21-residual-reversal and -volume-reversal).

Run from the repo root (it reads experiments/runs and the registry read-only):

    python <this script> compare <champion run> <candidate run> [<candidate run> ...]
    python <this script> skipped <volume 1x run> <config yaml>

`compare`: Sharpe, CAGR, max DD, beta and correlation to SPY, and the paired test vs the champion rerun
(vol-matched and raw daily differences, naive t, 10-day circular block bootstrap P, 4,000 draws, seed 0).
`skipped`: replays each registered walk-forward test window of a volume run (no new trials) and compares the
forward holding-span returns of skipped and kept names.
"""

import json
import sqlite3
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from walkforward.config import load_run_config, load_system_config
from walkforward.data.service import open_data
from walkforward.engine.backtest import Backtest
from walkforward.engine.costs import DefaultCostModel
from walkforward.research.runner import WarmupGate, load_inputs, resolve, strategy_env
from walkforward.strategies.base import ADJ_FACTOR
from walkforward.strategies.registry import build_strategy

RUNS = "experiments/runs"
REGISTRY = "experiments/registry.db"
P = 252


def daily(run: str) -> pd.DataFrame:
    eq = pd.read_parquet(f"{RUNS}/{run}/daily_equity.parquet")
    return eq.pct_change().dropna()


def stats(r: pd.Series, spy: pd.Series) -> dict[str, float]:
    eq = (1 + r).cumprod()
    cov = np.cov(r, spy)
    return {
        "sharpe": r.mean() / r.std() * np.sqrt(P),
        "cagr": eq.iloc[-1] ** (P / len(r)) - 1,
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
        idx = (starts[:, None] + np.arange(block)[None, :]).ravel()[:n] % n
        means[i] = x[idx].mean()
    return {"bps": x.mean() * 1e4, "t": t, "p": float((means <= 0).mean())}


def compare(champion: str, candidates: list[str]) -> None:
    base = daily(champion)
    spy = base["benchmark"]
    print("SPY", json.dumps({k: round(float(v), 4) for k, v in stats(spy, spy).items()}), len(spy))
    rows = {champion: base["strategy"]}
    for run in candidates:
        d = daily(run)
        assert d.index.equals(base.index), f"{run}: different sessions"
        assert np.allclose(d["benchmark"], spy), f"{run}: different benchmark"
        rows[run] = d["strategy"]
    for run, r in rows.items():
        out = stats(r, spy)
        if run != champion:
            c = rows[champion]
            k = r.std() / c.std()
            out |= {f"vm_{a}": b for a, b in paired(r - k * c).items()}
            out |= {f"raw_{a}": b for a, b in paired(r - c).items()}
        print(run, json.dumps({k: round(float(v), 4) for k, v in out.items()}))


def summarize(diffs: list[float], skip_all: list[float], keep_all: list[float]) -> None:
    d = np.array(diffs)
    sa, ka = np.array(skip_all), np.array(keep_all)
    welch = (sa.mean() - ka.mean()) / np.sqrt(sa.var(ddof=1) / len(sa) + ka.var(ddof=1) / len(ka))
    print(
        json.dumps(
            {
                "rebalances_with_skips": len(d),
                "mean_d_bps": d.mean() * 1e4,
                "t_d": d.mean() / d.std(ddof=1) * np.sqrt(len(d)),
                "skipped_names": len(sa),
                "kept_names": len(ka),
                "skipped_mean_bps": sa.mean() * 1e4,
                "kept_mean_bps": ka.mean() * 1e4,
                "welch_t": welch,
            }
        )
    )


def skipped(run: str, config: str) -> None:
    con = sqlite3.connect(f"file:{REGISTRY}?mode=ro", uri=True)
    created = con.execute("select created_at from runs where run_id = ?", (run,)).fetchone()[0]
    tests = con.execute(
        "select params_json, start, end, total_return from trials"
        " where run_id = ? and kind = 'walk_forward_test' order by start",
        (run,),
    ).fetchall()
    system = load_system_config()
    resolved = resolve(load_run_config(Path(config)), system, date.fromisoformat(created[:10]))
    ctx = open_data(system, None, offline=True)
    try:
        inputs = load_inputs(ctx, resolved)
    finally:
        ctx.close()
    bars = inputs.bars
    opens = (bars["open"] * bars[ADJ_FACTOR]).unstack("symbol")
    stamps = opens.index
    session_pos = {ts.tz_convert("America/New_York").date(): i for i, ts in enumerate(stamps)}
    diffs, skip_all, keep_all = [], [], []
    for params_json, start, end, total in tests:
        params = json.loads(params_json)
        first, last = date.fromisoformat(start), date.fromisoformat(end)
        sessions = inputs.calendar.sessions(first, last)
        data_start = inputs.calendar.offset_sessions(sessions[0], -resolved.run.warmup_sessions)
        env = strategy_env(resolved, inputs)
        strategy = build_strategy(resolved.run.strategy, params, env)
        result = Backtest(
            WarmupGate(strategy, sessions[0]),
            inputs.slice(data_start, last),
            calendar=inputs.calendar,
            portfolio=resolved.portfolio,
            execution=resolved.execution,
            cost_model=DefaultCostModel(resolved.costs),
            actions=inputs.actions,
        ).run()
        eq = result.equity["equity"]
        eq = eq[[ts.tz_convert("America/New_York").date() >= sessions[0] for ts in eq.index]]
        replay = eq.iloc[-1] / eq.iloc[0] - 1
        print(
            f"window {start} params h{params['hold_sessions']} k{params['lookback_sessions']}: replay "
            f"{replay:+.4f} registry {total:+.4f}"
        )
        hold = params["hold_sessions"]
        for dec in strategy.decisions:
            if dec.session < first or not dec.skipped or dec.session not in session_pos:
                continue
            i = session_pos[dec.session]
            if i + 1 + hold >= len(stamps):
                continue
            fwd = opens.iloc[i + 1 + hold] / opens.iloc[i + 1] - 1
            s = fwd.reindex(list(dec.skipped)).dropna()
            k = fwd.reindex(list(dec.kept)).dropna()
            if s.empty or k.empty:
                continue
            diffs.append(s.mean() - k.mean())
            skip_all.extend(s.tolist())
            keep_all.extend(k.tolist())
    summarize(diffs, skip_all, keep_all)


if __name__ == "__main__":
    if sys.argv[1] == "compare":
        compare(sys.argv[2], sys.argv[3:])
    else:
        skipped(sys.argv[2], sys.argv[3])
