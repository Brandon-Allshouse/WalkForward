"""Probabilistic and deflated Sharpe ratios (SPEC §7.2).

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
from dataclasses import dataclass
from statistics import NormalDist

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
