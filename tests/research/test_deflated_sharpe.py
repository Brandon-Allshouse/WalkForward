"""Deflated Sharpe ratio against the published example (Bailey & Lopez de Prado, 2014)."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

from walkforward.config import load_system_config
from walkforward.research.deflated_sharpe import (
    deflated_sharpe,
    expected_max_sharpe,
    gain_test,
    largest_autocorrelation,
    probabilistic_sharpe,
    without_exposure,
    without_rounding,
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


# ---------------------------------------------------------------- the main test's p-value
def test_gain_test_by_hand() -> None:
    """Gains 1..5: mean 3, squared deviations 10, neighbours' products 2 + 0 + 0 + 2 = 4. One lag has weight
    1/2: 10 + 2 x 1/2 x 4 = 14. Error: sqrt(14 / (5 x 4)) = 0.83666, t = 3.58569. With three events it is
    Student's t with 2 degrees of freedom: p = (1 - t / sqrt(2 + t^2)) / 2 = 0.03487."""
    got = gain_test(np.array([1.0, 2, 3, 4, 5]), 3, lags=1, full_events=100, error_factor=1.0)
    assert got.t == pytest.approx(3 / math.sqrt(0.7))
    assert got.p_value == pytest.approx((1 - got.t / math.sqrt(2 + got.t**2)) / 2)
    assert got.p_value == pytest.approx(0.03487, abs=1e-5)
    assert (got.sessions, got.events) == (5, 3)
    # two events: one degree of freedom, p = 1/2 - atan(t) / pi
    two = gain_test(np.array([1.0, 2, 3, 4, 5]), 2, lags=1, full_events=100, error_factor=1.0)
    assert two.p_value == pytest.approx(0.5 - math.atan(two.t) / math.pi)
    # no lags: the plain standard error, sqrt(10 / 20)
    assert gain_test(
        np.array([1.0, 2, 3, 4, 5]), 5, lags=0, full_events=5, error_factor=1.0
    ).t == pytest.approx(3 / math.sqrt(0.5))


def test_offsetting_days_do_not_shrink_the_error() -> None:
    x = np.array([1.0, -1.0] * 50) + 0.1
    plain = gain_test(x, 100, lags=0, full_events=100, error_factor=1.0)
    assert gain_test(x, 100, lags=5, full_events=100, error_factor=1.0).t == plain.t


@pytest.mark.parametrize(("points", "t"), [(1, 3.6195), (3, 3.2645), (10, 2.8334)])
def test_t_that_the_points_buy(points: int, t: float) -> None:
    """3.2905, 2.9677 and 2.5758 (the normal quantiles) times 1.10: a gain of just more plain standard errors
    passes, just less doesn't."""
    n = 1_000_000
    noise = np.where(np.arange(n) % 2 == 0, 1.0, -1.0)
    for shift, passes in ((0.001, True), (-0.001, False)):
        got = gain_test(noise + (t + shift) / math.sqrt(n - 1), n, lags=0, full_events=100, error_factor=1.1)
        assert got.t == pytest.approx((t + shift) / 1.1, abs=1e-6)
        assert (got.p_value <= points * 0.0005) is passes


def test_few_events_need_a_higher_t() -> None:
    x = np.where(np.arange(1000) % 2 == 0, 1.0, -1.0) + 0.1
    many, few = (gain_test(x, e, lags=0, full_events=100, error_factor=1.0) for e in (100, 30))
    assert many.t == few.t
    assert many.p_value < few.p_value


@pytest.mark.parametrize(
    ("gain", "events"), [([0.0] * 9, 9), ([0.1] * 9, 9), ([1.0, 2.0], 1), ([1.0], 9), ([], 0)]
)
def test_no_test_possible_is_never_a_pass(gain: list[float], events: int) -> None:
    got = gain_test(np.array(gain), events, lags=5, full_events=5, error_factor=1.0)
    assert (got.t, got.p_value) == (0.0, 1.0)


def test_missing_days_are_refused() -> None:
    with pytest.raises(ValueError, match="missing values"):
        gain_test(np.array([0.1, math.nan]), 2, lags=5, full_events=100, error_factor=1.0)


def test_rare_losses_are_added_by_hand() -> None:
    """Gains 1 and 3 with two losses of 2: -2, 1, 3, -2 has mean 0 and so t 0; without them t is 2. One loss
    comes first: -2, 1, 3 has mean 2/3 and squared deviations 38/3, error sqrt(38/3 / 6) = 1.45297."""
    x = np.array([1.0, 3.0])
    rules = {"lags": 1, "full_events": 2, "error_factor": 1.0}
    assert gain_test(x, 2, **rules).t == pytest.approx(2.0)  # type: ignore[arg-type]
    two = gain_test(x, 2, **rules, losses=[2.0, 2.0])  # type: ignore[arg-type]
    assert (two.t, two.sessions) == (0.0, 2)
    one = gain_test(x, 2, lags=1, full_events=2, error_factor=1.0, losses=[2.0])
    # neighbours: (-8/3 x 1/3) + (1/3 x 7/3) = -1/9, so the plain error stands
    assert one.t == pytest.approx((2 / 3) / math.sqrt(38 / 3 / 6))


def test_largest_autocorrelation_by_hand() -> None:
    """1..5 less 3: squares 10, neighbours 4, two apart -1 (over 10)."""
    x = np.array([1.0, 2, 3, 4, 5])
    assert largest_autocorrelation(x, 1) == pytest.approx(0.4)
    assert largest_autocorrelation(x, 9) == pytest.approx(0.4)
    assert largest_autocorrelation(np.array([1.0, -1, 1, -1]), 1) == pytest.approx(-0.75)
    assert largest_autocorrelation(np.ones(5), 2) == 0.0
    assert largest_autocorrelation(np.ones(1), 2) == 0.0


def test_without_exposure_by_hand() -> None:
    """Gains made of a market that goes 1, 2, 4, 3, 5: after the first session the regression on today and
    yesterday is exact, and the sum of both betas times the market goes. Shorts keep their gain."""
    market = np.array([1.0, 2.0, 4.0, 3.0, 5.0])
    late = np.array([0.0, 1.0, 2.0, 4.0, 3.0])  # yesterday's market
    assert without_exposure(market + 2 * late, market) == pytest.approx(2 * late - 2 * market)
    assert without_exposure(2 * market - 3 * late, market) == pytest.approx(2 * market - 3 * late)  # sum -1
    assert without_exposure(-2 * market, market) == pytest.approx(-2 * market)
    own = np.array([7.0, 1.0, -1.0, 2.0, -2.0])
    x = np.column_stack([np.ones(4), market[1:], late[1:]])
    own[1:] -= x @ np.linalg.lstsq(x, own[1:], rcond=None)[0]  # unrelated to both
    assert without_exposure(2 * market + own, market) == pytest.approx(own)


def test_two_factors_leave_only_the_rest() -> None:
    """Stocks and bonds with some of it booked a day late, plus an edge: the edge remains exactly when it is
    unrelated to both. A short in one factor stays, whatever the other does."""
    rng = np.random.default_rng(13)
    stocks, bonds = rng.normal(0, 0.01, 400), rng.normal(0, 0.008, 400) - 0.002
    assert not without_exposure(0.6 * stocks + 0.4 * bonds, stocks, bonds).any()
    x = np.column_stack([np.ones(399), stocks[1:], stocks[:-1], bonds[1:], bonds[:-1]])
    edge = rng.normal(0, 0.005, 400)
    edge[1:] -= x @ np.linalg.lstsq(x, edge[1:], rcond=None)[0]
    assert without_exposure(0.6 * stocks + 0.4 * bonds + edge, stocks, bonds) == pytest.approx(edge)
    assert without_exposure(stocks - 0.5 * bonds, stocks, bonds) == pytest.approx(-0.5 * bonds)
    late = np.concatenate([[0.0], bonds[:-1]])
    assert without_exposure(late, stocks, bonds) == pytest.approx(late - bonds)


def test_rounding_noise_is_no_gain() -> None:
    """1.3 times SPY less its beta is 1e-17 a day with SPY's own t. That must be nothing, never a pass."""
    market = np.random.default_rng(6).normal(0.0005, 0.01, 5040)
    for k in (0.7, 1.0, 1.3):
        rest = without_exposure(k * market, market)
        assert not rest.any()
        assert gain_test(rest, 5040, lags=5, full_events=100, error_factor=1.1).p_value == 1.0
    tiny = market * 1e-6  # small but real: kept
    assert without_rounding(tiny, market) is tiny


# ---------------------------------------------------------------- false-pass rates, made-up useless rules
def false_rate(samples: np.ndarray, events: int = 252, losses: tuple[float, ...] = (), factor: float = 1.1,
               alpha: float = 0.005) -> float:  # fmt: skip
    """Share of the samples that pass at `alpha`, over `alpha`: 1 is what was paid for."""
    passed = [
        gain_test(x, events, lags=5, full_events=100, error_factor=factor, losses=losses).p_value <= alpha
        for x in samples
    ]
    return float(np.mean(passed)) / alpha


def test_false_passes_when_days_depend_on_each_other() -> None:
    """Autocorrelation 0.10 over one year at 10 points: about 1.4 times the paid rate with the plain error,
    0.7 with 1.10 (20,000 samples: give or take 0.1)."""
    noise = np.random.default_rng(1).standard_normal((20_000, 282))
    for i in range(1, 282):
        noise[:, i] += 0.1 * noise[:, i - 1]
    assert false_rate(noise[:, 30:]) < 1.0


def test_false_passes_with_one_crash_a_year() -> None:
    """A fair rule with a crash of 10 daily standard deviations once a year on average, which is missing from
    a third of the years: about 1.8 times the paid rate before, 1.0 now. One of 20 needs its declaration."""
    rng = np.random.default_rng(2)
    noise, crash = rng.standard_normal((20_000, 252)), rng.random((20_000, 252)) < 1 / 252
    assert false_rate(noise + 10 / 252 - 10 * crash) < 1.4
    larger = noise + 20 / 252 - 20 * crash
    assert false_rate(larger[:4000]) > 2
    assert false_rate(larger, losses=(20.0, 20.0)) < 0.2


@pytest.mark.parametrize("events", [30, 100])
def test_false_passes_with_rare_losses(events: int) -> None:
    """A fair rule that wins 1 in 95% of its events and loses 19 in the others: without the declared loss, the
    samples that hold none of them all pass."""
    rng = np.random.default_rng(3)
    x = np.zeros((10_000, 252))
    x[:, :: 252 // events][:, :events] = np.where(rng.random((10_000, events)) < 0.05, -19.0, 1.0)
    assert false_rate(x[:2000], events) > 0.9 * 0.95**events / 0.005
    assert false_rate(x, events, losses=(19.0, 19.0)) < 0.2


def test_ordinary_returns_are_not_taken_for_booked_ones() -> None:
    """The limit of 0.40: practically never reached with autocorrelation 0.20 over one year, nearly always
    by the two-day return booked on both days, whose autocorrelation is 0.50."""
    noise = np.random.default_rng(5).standard_normal((5000, 283))
    booked = noise[:, 1:] + noise[:, :-1]
    for i in range(1, 283):
        noise[:, i] += 0.2 * noise[:, i - 1]
    assert np.mean([largest_autocorrelation(x, 5) > 0.4 for x in noise[:, 31:]]) < 0.002
    assert np.mean([largest_autocorrelation(x, 5) > 0.4 for x in booked[:, 30:]]) > 0.9


def test_spy_booked_a_day_late_is_no_gain() -> None:
    """SPY with a Sharpe ratio of 0.8 over 20 years, its return booked on the next day: nearly always a pass
    by its plain gain, never without its beta to yesterday. An edge unrelated to SPY keeps its t."""
    rng = np.random.default_rng(7)
    passed = []
    for _ in range(100):
        spy = rng.normal(0.8 * 0.01 / math.sqrt(252), 0.01, 5041)
        rules = {"lags": 5, "full_events": 100, "error_factor": 1.1}
        late, market = spy[:-1], spy[1:]
        edge = rng.normal(0.8 * 0.01 / math.sqrt(252), 0.01, 5040)
        rest = without_exposure(edge, market)
        tests = [gain_test(x, 5040, **rules) for x in (late, without_exposure(late, market), edge, rest)]  # type: ignore[arg-type]
        passed.append([t.p_value <= 0.005 for t in tests])
    plain, removed, edge_plain, edge_rest = np.mean(passed, axis=0)
    assert plain > 0.6
    assert removed == 0
    assert abs(edge_rest - edge_plain) <= 0.08


def test_useless_studies_stay_within_the_yearly_budget() -> None:
    """Made-up useless studies of one year with 3 points: 66 of them are allowed. With the settings in use a
    year with any false pass has a chance of about 3 to 4%, below the 10% paid for (400 made-up years)."""
    rules = load_system_config(Path(__file__).resolve().parents[2] / "configs" / "system.yaml").study_budget
    alpha = 3 * rules.point_probability
    rng = np.random.default_rng(11)
    false = [
        any(
            gain_test(
                rng.standard_normal(252), 252, lags=rules.lags, full_events=rules.full_events,
                error_factor=rules.error_factor,
            ).p_value <= alpha
            for _ in range(rules.points_per_year // 3)
        )
        for _ in range(400)
    ]  # fmt: skip
    assert 0.005 < np.mean(false) < 0.08
