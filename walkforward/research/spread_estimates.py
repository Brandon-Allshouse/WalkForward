"""Effective bid-ask spreads estimated from OHLC prices, and quoted spreads measured from quotes.

Two estimators of the squared relative effective spread, `S^2`, where `S` is the full (round-trip) spread
as a fraction of price and the cost per side is `S / 2`:

- `edge`: Ardia, Guidotti and Kroencke (2024, JFE 161, 103916). Combines four moment conditions on
  open/high/low/close with minimum-variance weights and corrects for periods with few trades.
- `abdi_ranaldo`: Abdi and Ranaldo (2017, RFS 30), `S^2 = 4 E[(c[t-1] - m[t-1]) (c[t-1] - m[t])]` with `m`
  the mid of the log high and low. Needs no open, so it is a cross-check on EDGE.

Both estimate `S^2` with noise that is large next to a small spread, so a single estimate is often
negative. Setting negatives to zero, or averaging `sqrt(max(S^2, 0))`, biases the result upward by an amount
driven by volatility (Jahan-Parvar and Zikes 2023). So the estimates here stay squared and signed; average
them with `pool`, over many symbols and months, and only then take the (sign-preserving) root. The pooled
value is a root mean square: with spreads that differ across the pool it is at or above their mean.

Prices must be raw (or adjusted) consistently within each pair of consecutive bars. `linked[t] = False`
drops the pair (t - 1, t): use it on ex-dates of splits and dividends and across sessions of intraday bars.
"""

from __future__ import annotations

import math
from collections.abc import Hashable, Sequence
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

BPS = 1e-4
MIN_PAIRS = 2

FloatArray = npt.NDArray[np.float64]
BoolArray = npt.NDArray[np.bool_]


@dataclass(frozen=True)
class SquaredSpread:
    """A signed estimate of the squared full spread; NaN when the bars don't identify it."""

    squared: float
    pairs: int  # consecutive-bar pairs used

    @property
    def spread(self) -> float:
        """Full spread as a fraction of price, negative when the squared estimate is."""
        return signed_root(self.squared)


@dataclass(frozen=True)
class PooledSpread:
    """Mean of many squared estimates, with a standard error clustered by group."""

    squared: float
    stderr: float  # of `squared`; NaN with fewer than two clusters
    n: int
    negative_share: float

    @property
    def half_spread_bps(self) -> float:
        """Per-side cost in bps, negative when the pooled squared spread is."""
        return signed_root(self.squared) / 2 / BPS

    def half_spread_interval_bps(self, z: float = 1.96) -> tuple[float, float]:
        """`squared` -/+ `z` standard errors, as per-side bps (a negative end means "not above zero")."""
        low, high = self.squared - z * self.stderr, self.squared + z * self.stderr
        return signed_root(low) / 2 / BPS, signed_root(high) / 2 / BPS

    def resolved(self, z: float = 1.96) -> bool:
        """True if the spread is distinguishable from zero."""
        return self.squared - z * self.stderr > 0


def signed_root(x: float) -> float:
    return math.copysign(math.sqrt(abs(x)), x)


def _log_pairs(
    prices: Sequence[npt.ArrayLike], linked: npt.ArrayLike | None
) -> tuple[list[FloatArray], list[FloatArray]]:
    """Log prices at t and at t - 1 for every usable pair of consecutive bars."""
    arrays = [np.asarray(p, dtype=np.float64) for p in prices]
    n = len(arrays[0])
    if any(a.ndim != 1 or len(a) != n for a in arrays):
        raise ValueError("prices must be one-dimensional and of equal length")
    good: BoolArray = np.ones(n, dtype=np.bool_)
    for a in arrays:
        good &= np.isfinite(a) & (a > 0)
    logs = [np.log(np.where(good, a, 1.0)) for a in arrays]
    keep = good[1:] & good[:-1]
    if linked is not None:
        mask = np.asarray(linked, dtype=np.bool_)
        if len(mask) != n:
            raise ValueError("linked must have one entry per bar")
        keep = keep & mask[1:]
    return [x[1:][keep] for x in logs], [x[:-1][keep] for x in logs]


def edge(
    open_: npt.ArrayLike,
    high: npt.ArrayLike,
    low: npt.ArrayLike,
    close: npt.ArrayLike,
    linked: npt.ArrayLike | None = None,
) -> SquaredSpread:
    """EDGE estimate of the squared spread from bars in time order."""
    (o, h, lo, _), (_, h1, l1, c1) = _log_pairs((open_, high, low, close), linked)
    pairs = len(o)
    if pairs < MIN_PAIRS:
        return SquaredSpread(math.nan, pairs)
    m, m1 = (h + lo) / 2, (h1 + l1) / 2

    # a bar carries information unless it printed a single price equal to the previous close
    traded = ((h != lo) | (lo != c1)).astype(np.float64)
    # how often the open and the previous close are not the extremes of their own bars
    p_open = float(np.mean(traded * (o != h)) + np.mean(traded * (o != lo)))
    p_close = float(np.mean(traded * (c1 != h1)) + np.mean(traded * (c1 != l1)))
    if traded.sum() < MIN_PAIRS or p_open == 0 or p_close == 0:
        return SquaredSpread(math.nan, pairs)

    def demean(r: FloatArray) -> FloatArray:
        out: FloatArray = r - r.mean() / traded.mean() * traded
        return out

    d_mid_open, d_mid_close, d_open_close = demean(m - o), demean(m - c1), demean(o - c1)
    x1 = -4 / p_open * d_mid_open * (o - m1) - 4 / p_close * d_mid_close * (c1 - m1)
    x2 = -4 / p_open * d_mid_open * (o - c1) - 4 / p_close * d_open_close * (c1 - m1)
    e1, e2, v1, v2 = float(x1.mean()), float(x2.mean()), float(x1.var()), float(x2.var())
    total = v1 + v2
    # each moment is weighted by the other's variance: the noisier one counts less
    squared = (v2 * e1 + v1 * e2) / total if total > 0 else (e1 + e2) / 2
    return SquaredSpread(squared, pairs)


def abdi_ranaldo(
    high: npt.ArrayLike, low: npt.ArrayLike, close: npt.ArrayLike, linked: npt.ArrayLike | None = None
) -> SquaredSpread:
    """Abdi-Ranaldo (close-high-low) estimate of the squared spread, without the truncation at zero."""
    (h, lo, _), (h1, l1, c1) = _log_pairs((high, low, close), linked)
    pairs = len(h)
    if pairs < MIN_PAIRS:
        return SquaredSpread(math.nan, pairs)
    m, m1 = (h + lo) / 2, (h1 + l1) / 2
    return SquaredSpread(float(4 * np.mean((c1 - m1) * (c1 - m))), pairs)


def pool(squared: npt.ArrayLike, clusters: Sequence[Hashable] | npt.NDArray[np.generic]) -> PooledSpread:
    """Equal-weight mean of signed squared estimates; NaN estimates are dropped.

    `clusters` (e.g. the month of each estimate) groups estimates that share market-wide noise, so the
    standard error allows any correlation within a group.
    """
    values = np.asarray(squared, dtype=np.float64)
    if len(values) != len(clusters):
        raise ValueError("one cluster label per estimate")
    keep = np.isfinite(values)
    x = values[keep]
    n = len(x)
    if n == 0:
        return PooledSpread(math.nan, math.nan, 0, math.nan)
    mean = float(x.mean())
    _, codes = np.unique(np.asarray(clusters)[keep], return_inverse=True)
    sums = np.bincount(codes, weights=x - mean)
    g = len(sums)
    stderr = math.sqrt(g / (g - 1) * float(sums @ sums)) / n if g > 1 else math.nan
    return PooledSpread(mean, stderr, n, float(np.mean(x < 0)))


@dataclass(frozen=True)
class QuotedSpread:
    """Quoted half-spread over one window, each quote weighted by how long it stood."""

    median_bps: float
    mean_bps: float
    seconds: float  # time covered by usable quotes
    invalid_share: float  # share of the observed time with a one-sided, locked, crossed or stub quote


def quoted_half_spread(
    seconds: npt.ArrayLike, bid: npt.ArrayLike, ask: npt.ArrayLike, end: float, max_half_spread_bps: float
) -> QuotedSpread:
    """Time-weighted quoted half-spread from quotes at `seconds` (ascending), the last one standing to `end`.

    One-sided, zero, locked (bid = ask) and crossed quotes, and quotes wider than `max_half_spread_bps`, get
    no weight: the time they stood is reported as `invalid_share`, not filled from the quote before.
    """
    t, b, a = (np.asarray(x, dtype=np.float64) for x in (seconds, bid, ask))
    if not len(t) == len(b) == len(a):
        raise ValueError("seconds, bid and ask must be of equal length")
    if np.any(np.diff(t) < 0):
        raise ValueError("quotes must be in time order")
    stood = np.clip(np.append(t[1:], end), None, end) - np.minimum(t, end)
    total = float(stood.sum())
    if total <= 0:
        return QuotedSpread(math.nan, math.nan, 0.0, math.nan)
    good = (b > 0) & (a > b)
    half = np.full(len(t), np.inf)
    half[good] = (a[good] - b[good]) / (a[good] + b[good]) / BPS
    good &= half <= max_half_spread_bps
    used = float(stood[good].sum())
    if used <= 0:
        return QuotedSpread(math.nan, math.nan, 0.0, 1.0)
    x, w = half[good], stood[good]
    order = np.argsort(x, kind="stable")
    middle = int(np.searchsorted(np.cumsum(w[order]), used / 2))
    return QuotedSpread(float(x[order][middle]), float(x @ w / used), used, 1 - used / total)
