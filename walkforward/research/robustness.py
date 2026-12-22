"""Robustness checks (SPEC §7.2).

Each check returns plain numbers; `Check` records the verdict against the thresholds in
`system.yaml` `research:`. Reruns (2x costs, one-bar delay) are done by the runner; this module
supplies the delay wrapper and the statistics.

- **Block bootstrap:** circular blocks of daily returns (keeps short-range autocorrelation),
  giving intervals for Sharpe and max drawdown and P(Sharpe > 0).
- **Random entries:** each real trade is replaced by one in the same symbol with the same
  holding time (in bars) and size, entered at a random bar's open (inside one session if the
  real trade was intraday), paying a flat round-trip cost. The strategy must beat the chosen
  percentile of the simulated totals. Holds across a split count the new shares, and with `endings`
  a hold that reaches the end of a ticker's life is settled there with its loss, as real ones are.
- **Delay:** the strategy's decisions are executed `bars` bars later. Edge that vanishes with a
  one-bar delay may be real but fragile; a collapse can also point to lookahead.
- **Sub-periods:** monthly and quarterly P&L, the share of positive months, and how much of the
  profit came from the best few days.
- **Plateau:** around the best parameter point, the neighbours' (one grid step away in one
  parameter) average Sharpe as a fraction of the best. Broad plateaus beat sharp peaks.
"""

from __future__ import annotations

import math
from collections import deque
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import date
from typing import Any

import numpy as np
import pandas as pd

from walkforward.data.bars import NY
from walkforward.engine.backtest import Ending
from walkforward.engine.dataview import DataView
from walkforward.strategies.base import Context, Decision, Strategy


@dataclass(frozen=True)
class Check:
    """One robustness verdict. `passed` is None when the check doesn't apply."""

    name: str
    passed: bool | None
    value: float | None
    threshold: float | None
    detail: str

    def to_dict(self) -> dict[str, Any]:
        out = asdict(self)
        for k in ("value", "threshold"):
            v = out[k]
            if isinstance(v, float) and not math.isfinite(v):
                out[k] = None
        return out


# ---------------------------------------------------------------- bootstrap
@dataclass(frozen=True)
class BootstrapResult:
    samples: int
    block: int
    sharpe_low: float
    sharpe_median: float
    sharpe_high: float
    prob_sharpe_positive: float
    drawdown_low: float  # the worse end (more negative)
    drawdown_median: float
    drawdown_high: float


def block_bootstrap_indices(n: int, samples: int, block: int, rng: np.random.Generator) -> np.ndarray:
    """`samples` x `n` index matrix of circular blocks of length `block`."""
    blocks = math.ceil(n / block)
    starts = rng.integers(0, n, size=(samples, blocks))
    idx = (starts[:, :, None] + np.arange(block)[None, None, :]) % n
    out: np.ndarray = idx.reshape(samples, -1)[:, :n]
    return out


def bootstrap(
    returns: pd.Series,
    *,
    samples: int = 1000,
    block: int = 5,
    confidence: float = 0.90,
    seed: int = 0,
    periods: int = 252,
) -> BootstrapResult:
    """Confidence intervals for annualized Sharpe and max drawdown from resampled daily returns."""
    r = returns.to_numpy(dtype=float)
    if len(r) < 2:
        nan = math.nan
        return BootstrapResult(samples, block, nan, nan, nan, nan, nan, nan, nan)
    rng = np.random.default_rng(seed)
    sim = r[block_bootstrap_indices(len(r), samples, min(block, len(r)), rng)]
    sd = sim.std(axis=1, ddof=1)
    sharpe = np.divide(sim.mean(axis=1), sd, out=np.zeros(samples), where=sd > 1e-12) * math.sqrt(periods)
    wealth = np.cumprod(1 + sim, axis=1)
    peak = np.maximum.accumulate(np.concatenate([np.ones((samples, 1)), wealth], axis=1), axis=1)[:, 1:]
    mdd = (wealth / peak - 1).min(axis=1)
    tail = (1 - confidence) / 2 * 100
    lo, hi = tail, 100 - tail
    return BootstrapResult(
        samples=samples,
        block=block,
        sharpe_low=float(np.percentile(sharpe, lo)),
        sharpe_median=float(np.median(sharpe)),
        sharpe_high=float(np.percentile(sharpe, hi)),
        prob_sharpe_positive=float(np.mean(sharpe > 0)),
        drawdown_low=float(np.percentile(mdd, lo)),
        drawdown_median=float(np.median(mdd)),
        drawdown_high=float(np.percentile(mdd, hi)),
    )


# ---------------------------------------------------------------- random entries
@dataclass(frozen=True)
class RandomEntryResult:
    actual: float  # the strategy's net trade P&L (trades that could be simulated)
    threshold: float  # the simulated totals' percentile to beat
    percentile_rank: float  # share of simulations below the actual P&L
    median: float
    samples: int
    trades: int
    skipped: int  # trades with no valid random placement (e.g. holding longer than the data)


@dataclass(frozen=True)
class _Path:
    """One symbol's traded bars: what a hold of `h` bars from bar `i` is worth."""

    times: np.ndarray
    opens: np.ndarray  # split-adjusted
    sessions: np.ndarray  # 0, 1, 2... per session
    end: np.ndarray  # per bar, the last bar of its life (the last bar of all without endings)
    settled: np.ndarray  # per bar, the price a long gets if the life ends first (NaN: it doesn't end)
    last: np.ndarray  # per bar, the life's last close, what a short pays

    def valid(self, h: int, intraday: bool) -> np.ndarray:
        i: np.ndarray = np.arange(len(self.opens))
        inside = i + h <= self.end
        if intraday:
            i = i[inside]
            same: np.ndarray = self.sessions[i] == self.sessions[i + h]
            out: np.ndarray = i[same]
            return out
        keep: np.ndarray = inside | np.isfinite(self.settled)
        found: np.ndarray = i[keep]
        return found

    def returns(self, i: np.ndarray, h: int, long: np.ndarray) -> np.ndarray:
        inside = i + h <= self.end[i]
        after = np.where(long, self.settled[i], self.last[i])
        out: np.ndarray = np.where(inside, self.opens[np.minimum(i + h, len(self.opens) - 1)], after)
        ret: np.ndarray = np.divide(out, self.opens[i]) - 1
        return ret


def _paths(
    bars: pd.DataFrame, actions: pd.DataFrame | None, endings: Mapping[str, Sequence[Ending]] | None
) -> dict[str, _Path]:
    splits: dict[str, list[tuple[date, float]]] = {}
    if actions is not None and len(actions):
        sp = actions[(actions["kind"] == "split") & (actions["ratio"] > 0)]
        for symbol, ex, ratio in zip(sp["symbol"], sp["ex_date"], sp["ratio"], strict=True):
            splits.setdefault(str(symbol), []).append((pd.Timestamp(ex).date(), float(ratio)))
    out: dict[str, _Path] = {}
    traded = bars[bars["volume"].to_numpy() > 0]  # dead tickers can carry repeated prices without trades
    for key, sub in traded[["open", "close"]].groupby(level="symbol"):
        symbol = str(key)
        ts = pd.DatetimeIndex(sub.index.get_level_values("timestamp")).as_unit("ns")  # compared with ns below
        order = np.argsort(ts.asi8, kind="stable")
        days = np.asarray(ts.tz_convert(NY).date, dtype=object)[order]
        factor = np.ones(len(sub))
        for ex, ratio in splits.get(symbol, []):
            factor[days < ex] /= ratio
        opens = sub["open"].to_numpy(dtype=float)[order] * factor
        closes = sub["close"].to_numpy(dtype=float)[order] * factor
        n = len(sub)
        end, settled, last = np.full(n, n - 1), np.full(n, np.nan), np.full(n, np.nan)
        start = 0
        for ending in sorted((endings or {}).get(symbol, ())):
            stop = int(np.searchsorted(days, ending.last_session, side="right"))
            if stop > start:
                end[start:stop] = stop - 1
                last[start:stop] = closes[stop - 1]
                settled[start:stop] = closes[stop - 1] * (1 - ending.loss)
                start = stop
        sessions = pd.Series(days).factorize()[0]
        out[symbol] = _Path(ts.asi8[order], opens, sessions, end, settled, last)
    return out


def random_entry_benchmark(
    trades: pd.DataFrame,
    bars: pd.DataFrame,
    *,
    samples: int = 500,
    percentile: float = 95.0,
    round_trip_cost: float = 0.0008,
    seed: int = 0,
    actions: pd.DataFrame | None = None,
    endings: Mapping[str, Sequence[Ending]] | None = None,
) -> RandomEntryResult:
    """Simulated P&L of random entries with the same symbols, sizes and holding times as `trades`.

    `actions`: the run's corporate actions, for splits. Dividends are left out, as in the trades' own P&L.
    """
    if trades.empty:
        return RandomEntryResult(0.0, math.nan, math.nan, math.nan, samples, 0, 0)
    rng = np.random.default_rng(seed)
    paths = _paths(bars[bars.index.isin(set(trades["symbol"]), level="symbol")], actions, endings)
    groups: dict[tuple[str, int, bool], list[int]] = {}
    skipped = 0
    entry = pd.DatetimeIndex(trades["entry_time"]).as_unit("ns").asi8
    exit_ = pd.DatetimeIndex(trades["exit_time"]).as_unit("ns").asi8
    same_session = trades["sessions_held"].to_numpy() == 0
    for k, symbol in enumerate(trades["symbol"].astype(str)):
        path = paths.get(symbol)
        if path is None:
            skipped += 1
            continue
        i0 = int(np.searchsorted(path.times, entry[k]))
        i1 = int(np.searchsorted(path.times, exit_[k]))
        groups.setdefault((symbol, max(1, i1 - i0), bool(same_session[k])), []).append(k)
    totals = np.zeros(samples)
    used: list[int] = []
    notional = (trades["quantity"] * trades["entry_price"]).to_numpy(dtype=float)
    sign = np.where(trades["side"].to_numpy() == "short", -1.0, 1.0)
    for (symbol, h, intraday), members in sorted(groups.items()):
        path = paths[symbol]
        valid = path.valid(h, intraday)
        if len(valid) == 0:
            skipped += len(members)
            continue
        draws = rng.choice(valid, size=(samples, len(members)))
        ret = path.returns(draws, h, sign[members] > 0)
        size = notional[members]
        totals += (sign[members] * size * ret).sum(axis=1) - size.sum() * round_trip_cost
        used.extend(members)
    actual = float(trades["pnl"].to_numpy(dtype=float)[used].sum()) if used else 0.0
    if not used:
        return RandomEntryResult(actual, math.nan, math.nan, math.nan, samples, 0, skipped)
    return RandomEntryResult(
        actual=actual,
        threshold=float(np.percentile(totals, percentile)),
        percentile_rank=float(np.mean(totals < actual)),
        median=float(np.median(totals)),
        samples=samples,
        trades=len(used),
        skipped=skipped,
    )


# ---------------------------------------------------------------- delay
class Delayed(Strategy):
    """Wraps a strategy so each decision is submitted `bars` bars after it was made."""

    def __init__(self, inner: Strategy, bars: int = 1) -> None:
        if bars < 1:
            raise ValueError("delay must be at least one bar")
        self.inner = inner
        self.bars = bars
        self.name = f"{inner.name}+delay{bars}"
        self.horizon = inner.horizon
        self.benchmark = inner.benchmark
        self.queue: deque[Decision] = deque()

    def required_symbols(self) -> list[str]:
        return self.inner.required_symbols()

    def prepare(self, bars: pd.DataFrame) -> pd.DataFrame | None:
        return self.inner.prepare(bars)

    def on_start(self, ctx: Context) -> None:
        self.inner.on_start(ctx)

    def on_bar(self, ctx: Context, data: DataView) -> Decision:
        self.queue.append(self.inner.on_bar(ctx, data))
        return self.queue.popleft() if len(self.queue) > self.bars else None

    def on_end(self, ctx: Context) -> None:
        self.inner.on_end(ctx)


# ---------------------------------------------------------------- sub-periods
@dataclass(frozen=True)
class SubPeriodResult:
    monthly: pd.Series  # P&L per month (index "YYYY-MM")
    quarterly: pd.Series  # P&L per quarter (index "YYYYQn")
    positive_month_share: float
    positive_quarter_share: float
    top_days_share: float  # best `top_days` days' P&L / total P&L (NaN if total <= 0)


def sub_period_consistency(
    daily_equity: pd.Series, starting_equity: float, *, top_days: int = 5
) -> SubPeriodResult:
    """P&L by month and quarter, and how concentrated the profit is in a few days."""
    if daily_equity.empty:
        empty = pd.Series(dtype=float)
        return SubPeriodResult(empty, empty, math.nan, math.nan, math.nan)
    prev = daily_equity.shift(1)
    prev.iloc[0] = starting_equity
    pnl = daily_equity - prev
    idx = pd.PeriodIndex(pd.to_datetime(list(pnl.index)), freq="D")
    monthly = pnl.groupby(idx.asfreq("M").astype(str)).sum()
    quarterly = pnl.groupby(idx.asfreq("Q").astype(str)).sum()
    total = float(pnl.sum())
    share = float(pnl.nlargest(top_days).sum() / total) if total > 0 else math.nan
    return SubPeriodResult(
        monthly=monthly,
        quarterly=quarterly,
        positive_month_share=float((monthly > 0).mean()),
        positive_quarter_share=float((quarterly > 0).mean()),
        top_days_share=share,
    )


# ---------------------------------------------------------------- parameter plateau
@dataclass(frozen=True)
class PlateauResult:
    best_params: dict[str, Any]
    best: float
    neighbour_mean: float
    ratio: float  # neighbour_mean / best (NaN if best <= 0 or no neighbours)
    neighbours: int


def plateau(
    points: Sequence[tuple[Mapping[str, Any], float]], sweep: Mapping[str, Sequence[Any]]
) -> PlateauResult:
    """How much of the best point's score its grid neighbours keep."""
    if not points:
        return PlateauResult({}, math.nan, math.nan, math.nan, 0)
    finite = [(dict(p), v) for p, v in points if math.isfinite(v)]
    if not finite:
        return PlateauResult(dict(points[0][0]), math.nan, math.nan, math.nan, 0)
    best_params, best = max(finite, key=lambda pv: pv[1])

    def position(key: str, value: Any) -> int:
        return list(sweep[key]).index(value)

    neighbours = []
    for params, value in finite:
        diff = [k for k in sweep if params.get(k) != best_params.get(k)]
        if (
            len(diff) == 1
            and abs(position(diff[0], params[diff[0]]) - position(diff[0], best_params[diff[0]])) == 1
        ):
            neighbours.append(value)
    mean = float(np.mean(neighbours)) if neighbours else math.nan
    ratio = mean / best if neighbours and best > 0 else math.nan
    return PlateauResult(best_params, float(best), mean, ratio, len(neighbours))
