"""The lean 30-minute model's trades bought with resting orders (journal 2026-12-22-passive-orders).

Run with the main checkout as the working directory, after `2026-12-22-passive-orders-collect.py`:

    python <this script> count   # fills and missing quotes; computes no return, writes nothing
    python <this script> run     # the pre-registered run: registered, artifacts in experiments/runs/<id>/

The rules are fixed in the journal and, for the clock and the fill rule, in the collection script.
"""

import argparse
import dataclasses
import hashlib
import json
import math
import sys
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from walkforward.config import SystemConfig, load_system_config
from walkforward.engine.costs import BPS
from walkforward.research.deflated_sharpe import deflated_sharpe
from walkforward.research.intraday_costs import paired_test, risk
from walkforward.research.metrics import max_drawdown, moments, sharpe_ratio
from walkforward.research.registry import Registry, RunRecord, TrialRecord, new_run_id
from walkforward.research.runner import frame_hash, git_commit

RUN = "20261222-075334-efe487a6"
MODEL = "ridge_30m_lean-20261218-023009-fd0478b1"
FOLDER = "passive_orders"
FEE = 0.01 / 100  # one cent on a sale of $100
WEIGHT = 0.10
MIN_FILLED = 200
MIN_PAIRED_T = 2.5
SEED = 20261222
DRAWS = 10_000
STUB_HALF_SPREAD = 500  # bps; a halted stock's quote, whose midpoint means nothing (journal, checks)
RULES: dict[str, Any] = {
    "quote_at_s": 5, "live_from_s": 6, "cancel_at_s": 306, "cross_at_s": 307, "exit_quote_at_s": 1805,
    "limit": "bid", "fill": "regular round-lot exchange print strictly below the limit",
    "exit": "market at the bid",
    "fee": FEE, "weight": WEIGHT,
}  # fmt: skip
VARIANTS = {
    "market_at_quotes": "bought at the ask",
    "passive_bid_skip": "limit at the bid, skipped when unfilled",
    "passive_bid_cross": "limit at the bid, bought at the ask when unfilled",
}
PRIMARY = "passive_bid_skip"


def load(folder: Path, runs: Path) -> pd.DataFrame:
    """One row a signal with its quotes and fill; only sessions whose signals are all collected."""
    parts = pd.concat([pd.read_parquet(p) for p in sorted(folder.glob("signals-*.parquet"))])
    if parts["signal"].duplicated().any():
        raise SystemExit("a signal was collected twice")
    x = pd.read_parquet(folder / "plan.parquet").merge(parts, on="signal", how="left", indicator=True)
    complete = (x["_merge"] == "both").groupby(x["session"]).transform("all")
    x = x[complete].drop(columns="_merge").sort_values("signal").set_index("signal")
    x["filled"] = x["fill_t"].notna()
    x["usable"] = x["entry_bid"].notna() & x["exit_bid"].notna() & (x["filled"] | x["cross_bid"].notna())
    prints = pd.concat([pd.read_parquet(p) for p in sorted(folder.glob("prints-*.parquet"))])
    x["touched"] = x.index.isin(prints["signal"])  # any print at or below the limit
    old = pd.read_parquet(runs / RUN / "trades.parquet")
    if not (old["symbol"].reindex(x.index) == x["symbol"]).all():
        raise SystemExit("the signals are not the run's trades")
    x["iex_gross"] = (old["ret"] + old["cost"]).reindex(x.index)
    return x


def returns(x: pd.DataFrame) -> pd.DataFrame:
    """Net return a signal by variant (`_harsh`: the harsher assumption), 0 where nothing was traded."""
    exit_mid = (x["exit_bid"] + x["exit_ask"]) / 2
    stub = (exit_mid - x["exit_bid"]) / exit_mid > STUB_HALF_SPREAD * BPS
    exit_mid = exit_mid.where(~stub, x["exit_bid"])
    worse_exit = 2 * x["exit_bid"] - exit_mid
    entry_mid = (x["entry_bid"] + x["entry_ask"]) / 2
    out = pd.DataFrame(index=x.index)
    out["mid"] = exit_mid / entry_mid - 1
    out["market_at_quotes"] = x["exit_bid"] / x["entry_ask"] - 1 - FEE
    out["market_at_quotes_harsh"] = out["mid"] - 2 * (out["mid"] - out["market_at_quotes"])
    for name, filled in ((PRIMARY, x["filled"]), ("touch", x["touched"])):
        out[name] = (x["exit_bid"] / x["entry_bid"] - 1 - FEE).where(filled, 0.0)
        out[f"{name}_harsh"] = (worse_exit / x["entry_bid"] - 1 - 2 * FEE).where(filled, 0.0)
    paid = x["entry_bid"].where(x["filled"], x["cross_ask"])
    out["passive_bid_cross"] = x["exit_bid"] / paid - 1 - FEE
    out["passive_bid_cross_harsh"] = worse_exit / paid - 1 - 2 * FEE
    return out.where(x["usable"], 0.0)


def by_day(values: pd.Series, sessions: pd.Series) -> dict[str, float]:
    """Mean a signal in bps; its standard error and a 95% interval treat a day's signals as one draw."""
    days = pd.DataFrame({"sum": values, "n": 1}).groupby(sessions.reindex(values.index)).sum()
    total, n = days["sum"].to_numpy(dtype=float), days["n"].to_numpy(dtype=float)
    if len(days) < 2:
        return {
            "mean": math.nan,
            "se": math.nan,
            "low": math.nan,
            "high": math.nan,
            "signals": float(n.sum()),
        }
    mean = float(total.sum()) / float(n.sum())
    k = len(days)
    se = math.sqrt(float(np.sum((total - mean * n) ** 2)) * k / (k - 1)) / float(n.sum())
    pick = np.random.default_rng(SEED).integers(0, k, size=(DRAWS, k))
    draws: np.ndarray = np.sum(total[pick], axis=1) / np.sum(n[pick], axis=1)
    low, high = np.percentile(draws, [2.5, 97.5])
    stats = {"mean": mean / BPS, "se": se / BPS, "low": low / BPS, "high": high / BPS}
    return {k: round(float(v), 3) for k, v in stats.items()} | {"signals": float(n.sum())}


def calendar_returns(x: pd.DataFrame, runs: Path) -> pd.Series:
    """SPY's returns on the sessions of the test; the earlier run's, thinned if the collection is partial."""
    spy = pd.read_parquet(runs / RUN / "daily_returns.parquet")["spy"]
    spy.index = pd.Index([date.fromisoformat(d) for d in spy.index], name="session")
    traded = set(pd.read_parquet(runs / RUN / "trades.parquet", columns=["session"])["session"])
    have = set(x["session"])
    if have == traded:
        return spy
    idle = np.array(sorted(set(spy.index) - traded))
    keep = np.random.default_rng(SEED).choice(idle, round(len(idle) * len(have) / len(traded)), replace=False)
    return spy[spy.index.isin(have | set(keep))]


def daily(values: pd.Series, x: pd.DataFrame, spy: pd.Series) -> pd.Series:
    out: pd.Series = (values * WEIGHT).groupby(x["session"]).sum().reindex(spy.index, fill_value=0.0)
    return out


def summarize(r: pd.Series, spy: pd.Series) -> dict[str, Any]:
    return {
        "sharpe": sharpe_ratio(r, 252),
        "spy_sharpe": sharpe_ratio(spy, 252),
        "total_return": float(np.prod(1 + r.to_numpy()) - 1),
        "max_drawdown": max_drawdown((1 + r).cumprod()),
        "paired": dataclasses.asdict(paired_test(r, spy)),
        "risk": dataclasses.asdict(risk(r)),
    }


def describe(x: pd.DataFrame, r: pd.DataFrame) -> dict[str, Any]:
    """The study's per-signal tables, in bps a signal."""
    s, ok = x["session"], x["usable"]
    base, filled = r["market_at_quotes"], x["filled"]
    out: dict[str, Any] = {
        "iex_label_gross": by_day(x["iex_gross"][ok], s),
        "midpoint_gross": by_day(r["mid"][ok], s),
        "midpoint_minus_iex": by_day((r["mid"] - x["iex_gross"])[ok], s),
        "midpoint_gross_filled": by_day(r["mid"][ok & filled], s),
        "midpoint_gross_missed": by_day(r["mid"][ok & ~filled], s),
        "baseline_on_filled": by_day(base[ok & filled], s),
        "baseline_on_missed": by_day(base[ok & ~filled], s),
        "primary_on_filled": by_day(r[PRIMARY][ok & filled], s),
        "cross_on_missed": by_day(r["passive_bid_cross"][ok & ~filled], s),
    }
    for name in ("market_at_quotes", PRIMARY, "passive_bid_cross", "touch"):
        out[name] = by_day(r[name], s)
        out[f"{name}_harsh"] = by_day(r[f"{name}_harsh"], s)
        if name != "market_at_quotes":
            out[f"{name}_minus_market"] = by_day(r[name] - base, s)
    out["by_year"] = {
        str(year): {c: round(float(g[c].mean() / BPS), 2) for c in ("mid", *VARIANTS)}
        for year, g in r.groupby([d.year for d in s])
    }
    return out


def counts(x: pd.DataFrame) -> dict[str, Any]:
    wait = pd.to_datetime(x["fill_t"], utc=True, format="ISO8601") - x["decided"]
    half = (x["entry_ask"] - x["entry_bid"]) / (x["entry_ask"] + x["entry_bid"]) / BPS
    half_exit = (x["exit_ask"] - x["exit_bid"]) / (x["exit_ask"] + x["exit_bid"]) / BPS
    return {
        "signals": len(x),
        "sessions": int(x["session"].nunique()),
        "unusable": int((~x["usable"]).sum()),
        "filled": int((x["filled"] & x["usable"]).sum()),
        "fill_rate": round(float(x["filled"][x["usable"]].mean()), 4),
        "touch_rate": round(float(x["touched"][x["usable"]].mean()), 4),
        "median_wait_s": float(wait.dt.total_seconds().median()),
        "half_spread_entry": {k: round(float(v), 2) for k, v in half.describe().items()},
        "half_spread_exit": {k: round(float(v), 2) for k, v in half_exit.describe().items()},
    }


def clean(value: Any) -> Any:
    """JSON-safe: NaN and infinity become null."""
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items()}
    return None if isinstance(value, float) and not math.isfinite(value) else value


def run(system: SystemConfig, x: pd.DataFrame) -> None:
    runs = system.research.runs_dir
    registry = Registry(system.research.registry)
    r, spy = returns(x), calendar_returns(x, runs)
    windows = json.loads((Path("experiments/models") / MODEL / "summary.json").read_text(encoding="utf-8"))[
        "windows"
    ]
    ends = np.array(sorted(date.fromisoformat(w["test_end"]) for w in windows))
    window = np.searchsorted(ends, np.array(spy.index))
    shared = {"counts": counts(x), "bps_a_signal": describe(x, r)}
    print(json.dumps(shared, indent=2))
    ids = {}
    for name, text in VARIANTS.items():
        config = {
            "signals_of": RUN,
            "model": MODEL,
            "variant": name,
            "entry": text,
            "rules": RULES,
            "seed": SEED,
        }
        digest = hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()
        ids[name] = (new_run_id(digest), config, digest)
        d = daily(r[name], x, spy)
        for i in sorted(set(window)):  # one counted trial per test window, as in the earlier study
            part = d[window == i]
            registry.record_trial(
                TrialRecord(
                    run_id=ids[name][0], kind="walk_forward_test", name=name, strategy="model:ridge:30m",
                    author="human", params={"variant": name, **RULES}, start=str(part.index[0]),
                    end=str(part.index[-1]), sharpe=clean(sharpe_ratio(part, 252)),
                    daily_sharpe=clean(sharpe_ratio(part, 1)),
                    total_return=float(np.prod(1 + part.to_numpy()) - 1), sessions=len(part),
                )
            )  # fmt: skip
    for name, (run_id, config, digest) in ids.items():
        d, harsh = daily(r[name], x, spy), daily(r[f"{name}_harsh"], x, spy)
        one, two = summarize(d, spy), summarize(harsh, spy)
        dsr = deflated_sharpe(sharpe_ratio(d, 1), len(d), *moments(d), registry.trial_count(),
                              registry.trial_sharpe_variance())  # fmt: skip
        traded = int((x["filled"] & x["usable"]).sum()) if name == PRIMARY else int(x["usable"].sum())
        checks = {
            "sharpe_above_spy": one["sharpe"] > one["spy_sharpe"],
            "paired_t": one["paired"]["tstat"] >= MIN_PAIRED_T,
            "positive_when_harsher": two["sharpe"] > 0,
            "enough_trades": traded >= MIN_FILLED,
        }
        metrics = clean({"1x": one, "harsher": two, "deflated_sharpe": dsr.probability, "trials": dsr.trials,
                         "trades": traded, **shared})  # fmt: skip
        folder = runs / run_id
        folder.mkdir(parents=True)
        x.assign(ret=r[name], ret_harsh=r[f"{name}_harsh"], mid=r["mid"]).to_parquet(
            folder / "trades.parquet"
        )
        pd.DataFrame({"1x": d, "harsher": harsh, "spy": spy}).rename(index=str).to_parquet(
            folder / "daily_returns.parquet"
        )
        (folder / "summary.json").write_text(
            json.dumps({"metrics": metrics, "checks": checks, "config": config}, indent=2), encoding="utf-8"
        )
        registry.record_run(
            RunRecord(
                run_id=run_id, kind="walk_forward", name=name, strategy="model:ridge:30m", author="human",
                config=config, config_hash=digest, git_commit=git_commit(), data_hash=frame_hash(x),
                feature_hash="none", seed=SEED, start=str(spy.index[0]), end=str(spy.index[-1]),
                metrics={**metrics, "sharpe": {"1.0": clean(one["sharpe"]), "2.0": clean(two["sharpe"])}},
                checks=[{"name": k, "passed": v} for k, v in checks.items()], artifacts_path=str(folder),
            )
        )  # fmt: skip
        verdict = (
            "holds 1-4: undecided until the random-stock control" if all(checks.values()) else "falsified"
        )
        print(
            f"\n{name}: run {run_id}, {traded} trades, deflated Sharpe {dsr.probability:.3f} of {dsr.trials}"
        )
        print(
            json.dumps({"1x": one, "harsher": two}, indent=2),
            json.dumps(checks),
            f"VERDICT: {verdict}",
            sep="\n",
        )


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("command", choices=["count", "run"])
    args = parser.parse_args()
    system = load_system_config()
    x = load(Path(system.data.root) / FOLDER, system.research.runs_dir)
    if args.command == "count":
        print(json.dumps(counts(x), indent=2))
    else:
        run(system, x)
    return 0


if __name__ == "__main__":
    sys.exit(main())
