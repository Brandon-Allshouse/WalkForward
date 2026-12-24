"""Demotion floors and invested share of stored runs (journal 2026-12-24-demotion-reference).

Reads run folders only, no database:

    uv run python docs/research_journal/scripts/2026-12-24-demotion-reference.py <new run> <old reference>
"""

import sys

import numpy as np
import pandas as pd

from walkforward.config import load_system_config
from walkforward.live.promotion import backtest_band, returns_from_equity

SESSIONS = (10, 21, 42, 63, 126, 252)  # fixed in the entry


def invested(trades: pd.DataFrame, equity: pd.Series) -> pd.Series:
    """Share invested at each close, held shares at their purchase price (the run stores no positions)."""
    days = pd.to_datetime(pd.Index(equity.index))
    first, last = pd.to_datetime(trades["entry_session"]), pd.to_datetime(trades["exit_session"])
    cost = trades["quantity"] * trades["entry_price"]
    held = [float(cost[(first <= day) & (day < last)].sum()) for day in days]
    return pd.Series(held, index=equity.index) / equity


def main(run_ids: list[str]) -> None:
    system = load_system_config()
    cfg = system.paper.promotion
    for run_id in run_ids:
        folder = system.research.runs_dir / run_id
        equity = pd.read_parquet(folder / "daily_equity.parquet")["strategy"]
        returns = returns_from_equity(equity)
        share = invested(pd.read_parquet(folder / "trades.parquet"), equity)
        print(f"{run_id}: {len(returns)} daily returns, {equity.index[0]} to {equity.index[-1]}")
        print(f"  invested {share.mean():.0%} on average, under 25% on {(share < 0.25).mean():.0%} of days")
        for n in SESSIONS:
            _, totals = backtest_band(returns, n, cfg)
            low, middle = np.quantile(totals, [cfg.demote_percentile, 0.5])
            print(f"  {n:4d} sessions: floor {low:+.1%}, median {middle:+.1%}")


if __name__ == "__main__":
    main(sys.argv[1:])
