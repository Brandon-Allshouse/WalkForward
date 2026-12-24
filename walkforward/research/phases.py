"""Phase-averaged results: one strategy run at several rebalance phases, combined into one book.

A strategy that rebalances every few sessions has a phase (which sessions it trades on). In `wf run` the
phase is set by the warm-up length, which is arbitrary, and it moves the walk-forward Sharpe by 0.1-0.3 for
the champion (journal 2026-12-21-phase-averaged-champion). This module reads several registered runs of the
same strategy at different phases (their stored daily equity, read-only) and reports

- each run's Sharpe, CAGR, max drawdown, beta and correlation to the benchmark;
- the mean, min, max and spread (max - min) of Sharpe, CAGR and max drawdown across the runs;
- the **phase-averaged book**: on each session the mean of the runs' daily returns, i.e. an equal-weight
  book of the phases rebalanced to equal weights daily. Its statistics are the phase-free reference;
- the benchmark (buy and hold SPY, stored with every run) on the same sessions;
- with an even number of runs, the book of the first half of them minus that of the second half (paired by
  session, Newey-West t): give a variant's phases first, then its control's.

Conventions match `research/metrics.py`: daily returns with the first session measured against the run's
starting equity, Sharpe annualized with 252 sessions and a zero risk-free rate, CAGR from the compounded
returns, drawdown on the daily equity. Beta is the full-sample OLS slope of the daily returns on the
benchmark's.

    wf phases <run id> <run id> ...
    python -m walkforward.research.phases <run id> <run id> ... [--runs-dir experiments/runs]
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from walkforward.research.metrics import cagr, daily_returns, max_drawdown, sharpe_ratio

DEFAULT_RUNS_DIR = Path("experiments/runs")
EQUITY_FILE = "daily_equity.parquet"
CONFIG_FILE = "resolved_config.json"
SUMMARY_FIELDS = ("sharpe", "cagr", "max_drawdown")
NW_LAGS = 5  # sessions of dependence allowed for: the longest hold of the daily strategies


@dataclass(frozen=True)
class SeriesStats:
    sessions: int
    sharpe: float
    cagr: float
    max_drawdown: float
    beta: float
    corr: float


@dataclass(frozen=True)
class Spread:
    mean: float
    min: float
    max: float

    @property
    def spread(self) -> float:
        return self.max - self.min


@dataclass(frozen=True)
class PhaseResult:
    runs: dict[str, SeriesStats]
    spread: dict[str, Spread]  # keys: SUMMARY_FIELDS
    book: SeriesStats
    benchmark: SeriesStats
    book_returns: pd.Series  # the phase-averaged daily returns
    benchmark_returns: pd.Series
    differences: dict[str, PairedDifference] = field(default_factory=dict)  # `group_differences`


def series_stats(returns: pd.Series, benchmark: pd.Series, periods: int = 252) -> SeriesStats:
    """Sharpe, CAGR, max drawdown, and beta / correlation to `benchmark` (same index) of daily returns."""
    if not returns.index.equals(benchmark.index):
        raise ValueError("returns and benchmark must share their sessions")
    r = returns.astype(float)
    b = benchmark.astype(float)
    equity = (1 + r).cumprod()
    var_b = float(b.var(ddof=1)) if len(b) > 1 else 0.0
    beta = float(r.cov(b) / var_b) if var_b > 0 else math.nan
    corr = float(r.corr(b)) if len(r) > 1 and r.std() > 0 and b.std() > 0 else math.nan
    end = float(equity.iloc[-1]) if len(equity) else 1.0
    return SeriesStats(
        sessions=len(r),
        sharpe=sharpe_ratio(r, periods),
        cagr=cagr(1.0, end, len(r), periods),
        max_drawdown=max_drawdown(pd.concat([pd.Series([1.0]), equity], ignore_index=True)),
        beta=beta,
        corr=corr,
    )


def returns_from_equity(daily_equity: pd.DataFrame, starting_equity: float) -> pd.DataFrame:
    """Daily returns of each column (strategy, benchmark) of a run's stored session equity."""
    return pd.DataFrame(
        {c: daily_returns(daily_equity[c].astype(float), starting_equity) for c in daily_equity.columns},
        index=daily_equity.index,
    )


def load_run(run_id: str, runs_dir: Path = DEFAULT_RUNS_DIR) -> pd.DataFrame:
    """A registered run's daily returns (columns `strategy`, `benchmark`), read-only from its run folder."""
    folder = runs_dir / run_id
    path = folder / EQUITY_FILE
    if not path.exists():
        raise FileNotFoundError(f"{path}: no stored daily equity for run {run_id}")
    equity = pd.read_parquet(path)
    missing = {"strategy", "benchmark"} - set(equity.columns)
    if missing:
        raise ValueError(f"{path}: missing columns {sorted(missing)}")
    start = float(equity["strategy"].iloc[0])
    config = folder / CONFIG_FILE
    if config.exists():
        start = float(json.loads(config.read_text(encoding="utf-8"))["portfolio"]["starting_cash"])
    return returns_from_equity(equity[["strategy", "benchmark"]], start)


def phase_average(runs: Mapping[str, pd.DataFrame], periods: int = 252) -> PhaseResult:
    """Combine runs (daily returns with columns `strategy`, `benchmark`) of one strategy at different phases.

    Every run must cover the same sessions with the same benchmark returns (else they are not phases of one
    experiment)."""
    if len(runs) < 2:
        raise ValueError("phase averaging needs at least two runs")
    items = list(runs.items())
    base_id, base = items[0]
    for run_id, df in items[1:]:
        if not df.index.equals(base.index):
            raise ValueError(f"{run_id}: different sessions from {base_id}")
        if not np.allclose(df["benchmark"].to_numpy(), base["benchmark"].to_numpy(), rtol=0, atol=1e-10):
            raise ValueError(f"{run_id}: different benchmark returns from {base_id}")
    bench = base["benchmark"].astype(float)
    per_run = {run_id: series_stats(df["strategy"], bench, periods) for run_id, df in items}
    spread = {}
    for name in SUMMARY_FIELDS:
        values = [float(getattr(s, name)) for s in per_run.values()]
        spread[name] = Spread(float(np.mean(values)), min(values), max(values))
    book = pd.concat([df["strategy"].astype(float) for _, df in items], axis=1).mean(axis=1)
    book.name = "phase_average"
    return PhaseResult(
        runs=per_run,
        spread=spread,
        book=series_stats(book, bench, periods),
        benchmark=series_stats(bench, bench, periods),
        book_returns=book,
        benchmark_returns=bench,
        differences=group_differences(runs),
    )


@dataclass(frozen=True)
class PairedDifference:
    """Mean daily difference of two return series on the same sessions."""

    mean_bps: float
    tstat: float  # Newey-West, `NW_LAGS` lags
    sessions: int


def paired_difference(a: pd.Series, b: pd.Series, lags: int = NW_LAGS) -> PairedDifference:
    """`a` minus `b` (daily returns, same sessions): the mean in bps a day and its Newey-West t."""
    if not a.index.equals(b.index):
        raise ValueError("paired returns must share their sessions")
    d = (a.astype(float) - b.astype(float)).to_numpy()
    n = len(d)
    if n < 2:
        return PairedDifference(math.nan, math.nan, n)
    e = d - d.mean()
    total = float(e @ e) + 2 * sum(
        (1 - k / (lags + 1)) * float(e[k:] @ e[:-k]) for k in range(1, min(lags, n - 1) + 1)
    )
    error = math.sqrt(max(total, 0.0) / (n * (n - 1)))
    t = float(d.mean()) / error if error > 0 else math.nan
    return PairedDifference(float(d.mean()) * 1e4, t, n)


def group_differences(runs: Mapping[str, pd.DataFrame]) -> dict[str, PairedDifference]:
    """The equal-weight book of the first half of `runs` minus that of the second half (variant phases first,
    then the control's): all sessions, and the earlier and later half of them. Empty for an odd number."""
    items = [df["strategy"].astype(float) for df in runs.values()]
    if len(items) % 2:
        return {}
    half = len(items) // 2
    a, b = (pd.concat(part, axis=1).mean(axis=1) for part in (items[:half], items[half:]))
    mid = len(a) // 2
    return {
        "all sessions": paired_difference(a, b),
        "earlier half": paired_difference(a.iloc[:mid], b.iloc[:mid]),
        "later half": paired_difference(a.iloc[mid:], b.iloc[mid:]),
    }


def format_differences(differences: Mapping[str, PairedDifference]) -> str:
    lines = ["", f"{'first half of runs - second':28}{'bps/day':>9}{'t (NW)':>9}{'sessions':>9}"]
    lines += [f"{k:28}{d.mean_bps:>+9.2f}{d.tstat:>9.2f}{d.sessions:>9,}" for k, d in differences.items()]
    return "\n".join(lines)


def _row(label: str, s: SeriesStats) -> str:
    return (
        f"{label:28}{s.sharpe:>8.2f}{s.cagr:>+9.1%}{s.max_drawdown:>+9.1%}{s.beta:>7.2f}{s.corr:>7.2f}"
        f"{s.sessions:>9,}"
    )


def format_report(result: PhaseResult) -> str:
    lines = [f"{'run':28}{'Sharpe':>8}{'CAGR':>9}{'max DD':>9}{'beta':>7}{'corr':>7}{'sessions':>9}"]
    lines += [_row(run_id, s) for run_id, s in result.runs.items()]
    lines.append(_row(f"phase-averaged book ({len(result.runs)})", result.book))
    lines.append(_row("benchmark (SPY)", result.benchmark))
    lines.append("")
    lines.append(f"{'across runs':28}{'mean':>9}{'min':>9}{'max':>9}{'spread':>9}")
    for name, sp in result.spread.items():
        fmt = ">9.2f" if name == "sharpe" else ">+9.1%"
        lines.append(f"{name:28}{sp.mean:{fmt}}{sp.min:{fmt}}{sp.max:{fmt}}{sp.spread:{fmt}}")
    if result.differences:
        lines.append(format_differences(result.differences))
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Phase-averaged result of several registered runs.")
    parser.add_argument("runs", nargs="+", help="registry run ids (the same strategy at different phases)")
    parser.add_argument("--runs-dir", type=Path, default=DEFAULT_RUNS_DIR)
    args = parser.parse_args(argv)
    try:
        result = phase_average({r: load_run(r, args.runs_dir) for r in args.runs})
    except (FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(format_report(result))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
