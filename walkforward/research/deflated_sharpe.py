"""Luck or not (SPEC §7.2): the main test's p-value, and the probabilistic and deflated Sharpe ratios.

`gain_test` decides whether a study's main test passes. The Sharpe ratios below are information only since
2026-12-22: with every trial counted, the deflated Sharpe asks for more than any realistic strategy has.

Bailey and López de Prado, "The Deflated Sharpe Ratio" (2014). All Sharpe ratios here are
per period (daily, not annualized), as in the paper.

- `probabilistic_sharpe`: the probability that the true Sharpe exceeds `benchmark`, given the
  observed Sharpe, the number of observations and the returns' skew and kurtosis.
- `expected_max_sharpe`: the Sharpe the best of `n_trials` unskilled trials would show by luck,
  given the variance of Sharpe ratios across trials.
- `deflated_sharpe`: the probabilistic Sharpe against that luck threshold. The trial count is the
  registry's **global** count (every backtest by anyone), so searching harder raises the bar.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from statistics import NormalDist

import numpy as np
from scipy.stats import t as student_t

ROUNDING = 1e-9  # relative size below which a spread is only floating-point noise
EULER_GAMMA = 0.5772156649015329
_N = NormalDist()


@dataclass(frozen=True)
class DeflatedSharpe:
    """Result of `deflated_sharpe` (Sharpe ratios per period)."""

    sharpe: float
    threshold: float  # expected maximum Sharpe from luck alone
    probability: float  # the deflated Sharpe ratio: P(true Sharpe > threshold)
    trials: int
    trial_variance: float
    observations: int


@dataclass(frozen=True)
class GainTest:
    """One-sided test that the mean daily gain over the benchmark is above zero."""

    t: float
    p_value: float
    sessions: int
    events: int


def gain_test(
    gain: np.ndarray, events: int, *, lags: int, full_events: int, error_factor: float,
    losses: Sequence[float] = (),
) -> GainTest:  # fmt: skip
    """`gain`: the daily returns minus the benchmark's, after 1x costs, in session order, marked to market
    every day.

    The standard error is Newey-West's with `lags` lags, and never below the one for independent days (days
    that offset each other may be luck too). The p-value comes from Student's t with the number of
    sessions as sample size, or the number of `events` (separate trades or dates) if below `full_events`.
    `error_factor` widens the error: Newey-West's is too small when days depend on each other. `losses`:
    rare losses (positive shares) that the sample may lack; each is added as one more session, spread evenly
    from before the first day to after the last. `sessions` counts the real ones only."""
    x = np.asarray(gain, dtype=float)
    n = len(x)
    if not np.isfinite(x).all():
        raise ValueError("the daily gain has missing values")
    size = min(events, n) if events < full_events else n
    if size < 2:
        return GainTest(0.0, 1.0, n, events)
    x = np.insert(x, np.linspace(0, n, len(losses)).astype(int), -np.asarray(losses, dtype=float))
    m = len(x)
    d = x - x.mean()
    plain = float(d @ d)
    total = plain + 2 * sum(
        (1 - k / (lags + 1)) * float(d[k:] @ d[:-k]) for k in range(1, min(lags, m - 1) + 1)
    )
    error = error_factor * math.sqrt(max(total, plain) / (m * (m - 1)))
    if error <= abs(float(x.mean())) * ROUNDING:  # the same gain every day: no test possible
        return GainTest(0.0, 1.0, n, events)
    t = float(x.mean()) / error
    return GainTest(t, float(student_t.sf(t, size - 1)), n, events)


def largest_autocorrelation(returns: np.ndarray, lags: int) -> float:
    """The largest autocorrelation over the first `lags` sessions. A k-day return booked on every day shares
    k - 1 of its k days with the next one: about 1 - 1/k. Daily marked-to-market returns are near 0."""
    d = np.asarray(returns, dtype=float) - np.mean(returns)
    plain = float(d @ d)
    if plain <= 0:
        return 0.0
    return max((float(d[k:] @ d[:-k]) / plain for k in range(1, min(lags, len(d) - 1) + 1)), default=0.0)


def without_exposure(gain: np.ndarray, *factors: np.ndarray) -> np.ndarray:
    """The gain less what its exposure to the factors (stocks, bonds) earned. One regression on every factor's
    return of the same and of the previous session (exposure may be booked a day late); the sum of a factor's
    two betas, times the factor, comes off. A negative sum counts as zero: a hedge isn't credited with the
    drift it gave up. The first session has no previous one, so only the regression leaves it out. Nothing
    but rounding left: exactly zero."""
    x = np.column_stack([np.ones(len(gain) - 1), *(c for f in factors for c in (f[1:], f[:-1]))])
    betas = np.linalg.lstsq(x, gain[1:], rcond=None)[0][1:]
    rest = gain.copy()
    for i, factor in enumerate(factors):
        rest = rest - max(float(betas[2 * i] + betas[2 * i + 1]), 0.0) * factor
    return without_rounding(rest, gain)


def without_rounding(rest: np.ndarray, of: np.ndarray, share: float = ROUNDING) -> np.ndarray:
    """`rest`, or zeros if it hardly varies (at most `share`) next to the series `of` it was computed from: a
    difference of two equal series is rounding noise, whose t means nothing."""
    return np.zeros(len(rest)) if rest.std() <= share * of.std() else rest


def probabilistic_sharpe(
    sharpe: float, benchmark: float, n: int, skew: float = 0.0, kurtosis: float = 3.0
) -> float:
    """P(true Sharpe > benchmark). `kurtosis` is not excess (3 for normal returns)."""
    if n < 2:
        return math.nan
    var = 1 - skew * sharpe + (kurtosis - 1) / 4 * sharpe**2
    if var <= 0:
        return math.nan
    return _N.cdf((sharpe - benchmark) * math.sqrt(n - 1) / math.sqrt(var))


def expected_max_sharpe(n_trials: int, trial_variance: float) -> float:
    """Expected maximum of `n_trials` Sharpe ratios drawn with zero mean and `trial_variance`."""
    if n_trials <= 1 or trial_variance <= 0:
        return 0.0
    a = _N.inv_cdf(1 - 1 / n_trials)
    b = _N.inv_cdf(1 - 1 / (n_trials * math.e))
    return math.sqrt(trial_variance) * ((1 - EULER_GAMMA) * a + EULER_GAMMA * b)


def deflated_sharpe(
    sharpe: float, n: int, skew: float, kurtosis: float, n_trials: int, trial_variance: float
) -> DeflatedSharpe:
    """The deflated Sharpe ratio of the selected trial."""
    threshold = expected_max_sharpe(n_trials, trial_variance)
    return DeflatedSharpe(
        sharpe=sharpe,
        threshold=threshold,
        probability=probabilistic_sharpe(sharpe, threshold, n, skew, kurtosis),
        trials=n_trials,
        trial_variance=trial_variance,
        observations=n,
    )
