"""Deflated Sharpe ratio against the published example (Bailey & Lopez de Prado, 2014)."""

from __future__ import annotations

import math

import pytest

from walkforward.research.deflated_sharpe import (
    deflated_sharpe,
    expected_max_sharpe,
    probabilistic_sharpe,
)

# The paper's example: annualized SR 2.5 over 1,250 daily observations (250 per year), skew -3,
# kurtosis 10, N = 100 trials whose annualized Sharpe ratios have variance 1/2.
SR = 2.5 / math.sqrt(250)
VAR = 0.5 / 250


def test_expected_max_sharpe_matches_paper() -> None:
    assert expected_max_sharpe(100, VAR) == pytest.approx(0.1132, abs=1e-4)


def test_deflated_sharpe_matches_paper() -> None:
    d = deflated_sharpe(SR, 1250, -3.0, 10.0, 100, VAR)
    assert d.threshold == pytest.approx(0.1132, abs=1e-4)
    assert d.probability == pytest.approx(0.9004, abs=1e-3)
    assert (d.trials, d.observations) == (100, 1250)


def test_probabilistic_sharpe_basics() -> None:
    assert probabilistic_sharpe(0.0, 0.0, 100) == pytest.approx(0.5)
    assert probabilistic_sharpe(0.1, 0.0, 1000) > probabilistic_sharpe(0.1, 0.0, 100)
    # Negative skew and fat tails make the same Sharpe less convincing.
    assert probabilistic_sharpe(0.1, 0.0, 500, -3, 10) < probabilistic_sharpe(0.1, 0.0, 500)
    assert math.isnan(probabilistic_sharpe(0.1, 0.0, 1))
    assert math.isnan(probabilistic_sharpe(1.0, 0.0, 100, skew=5.0, kurtosis=3.0))  # variance term <= 0


def test_more_trials_raise_the_bar() -> None:
    assert expected_max_sharpe(1, VAR) == 0.0
    assert expected_max_sharpe(100, 0.0) == 0.0
    assert expected_max_sharpe(1000, VAR) > expected_max_sharpe(100, VAR) > expected_max_sharpe(10, VAR)
    low = deflated_sharpe(SR, 1250, -3.0, 10.0, 10, VAR).probability
    high = deflated_sharpe(SR, 1250, -3.0, 10.0, 1000, VAR).probability
    assert low > high
