"""The champion's signal at the close against the open (journal 2026-12-22-champion-at-the-close).

Reads stored runs only (experiments/runs), adds no trials. Run from the main checkout:

    python <this script> <close 1x> <open 1x> <close 2x> <open 2x>

Question 1: t of the raw daily difference close minus open, Newey-West with 5 lags. For information, the same
with the opening spread multiplier at 1: each fill at a session's open gets back (multiplier - 1) x the
half-spread of the table's most liquid tier, which every top-100 stock is in (impact stays doubled).
Question 2: Sharpe against SPY on the same sessions, paired and scaled to the strategy's volatility.
"""

import json
import sys
from datetime import date, time
from pathlib import Path

import numpy as np
import pandas as pd

from walkforward.research.phases import load_run
from walkforward.research.splits import walk_forward_windows

RUNS = Path("experiments/runs")
LAGS, YEAR = 5, 252


def nw_t(x: pd.Series) -> float:
    u = (x - x.mean()).to_numpy()
    s = u @ u + 2 * sum((1 - k / (LAGS + 1)) * (u[k:] @ u[:-k]) for k in range(1, LAGS + 1))
    return float(x.mean() / (np.sqrt(s) / len(u)))


def sharpe(s: pd.Series) -> float:
    return float(s.mean() / s.std() * np.sqrt(YEAR))


def flat_open(run: str, returns: pd.Series) -> pd.Series:
    """Daily returns with the opening spread multiplier at 1 instead of the table's."""
    config = json.loads((RUNS / run / "resolved_config.json").read_text(encoding="utf-8"))
    costs, wf = config["costs"], config["run"]["walk_forward"]
    table = costs["tiered"]
    half = table["tiers"][0]["half_spread_bps"][0] * costs["multiplier"] / 1e4
    fills = pd.read_parquet(RUNS / run / "fills.parquet")
    local = pd.DatetimeIndex(fills.index).tz_convert("America/New_York")
    at_open = np.array([t in (time(0), time(9, 30)) for t in local.time])
    fills, day = fills[at_open], local[at_open].strftime("%Y-%m-%d")
    back = (fills["quantity"] * fills["reference_price"]).groupby(day).sum()
    back *= half * (table["open_spread_multiplier"] - 1)
    # stored fills are sized for a window that starts at the starting cash, the stored equity is chained
    equity = pd.read_parquet(RUNS / run / "daily_equity.parquet")["strategy"]
    before = equity.shift(1).fillna(config["portfolio"]["starting_cash"])
    start, end = (date.fromisoformat(d) for d in (config["run"]["start"], config["end"]))
    for w in walk_forward_windows(start, end, wf["train_months"], wf["test_months"]):
        inside = (before.index >= str(w.test_start)) & (before.index <= str(w.test_end))
        before[inside] *= config["portfolio"]["starting_cash"] / before[inside].iloc[0]
    gain = back.reindex(before.index).fillna(0) / before
    return returns + pd.Series(gain.fillna(0).to_numpy(), index=returns.index)


def main(close1: str, open1: str, close2: str, open2: str) -> None:
    for label, c, o in (("1x", close1, open1), ("2x", close2, open2)):
        a, b = load_run(c, RUNS), load_run(o, RUNS)
        assert a.index.equals(b.index)
        for name, x, y in (
            ("table", a["strategy"], b["strategy"]),
            ("open multiplier 1", flat_open(c, a["strategy"]), flat_open(o, b["strategy"])),
        ):
            d = x - y
            print(f"{label} {name}: close - open {1e4 * d.mean():+.2f} bps a day, t {nw_t(d):+.2f}", end="; ")
            print(f"Sharpe close {sharpe(x):.2f}, open {sharpe(y):.2f}")
        spy = a["benchmark"]
        for name, s in (("close", a["strategy"]), ("open", b["strategy"])):
            e = s - spy * s.std() / spy.std()
            t = e.mean() / e.std() * np.sqrt(len(e))
            print(f"{label} {name}: Sharpe {sharpe(s):.2f}, SPY {sharpe(spy):.2f}, paired t {t:+.2f}")


if __name__ == "__main__":
    main(*sys.argv[1:5])
