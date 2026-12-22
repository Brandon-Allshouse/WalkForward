"""Spread estimators: hand-computed values, simulated prices with a known spread, and signed pooling."""

from __future__ import annotations

import math

import numpy as np
import pytest

from walkforward.research.spread_estimates import (
    BPS,
    PooledSpread,
    SquaredSpread,
    abdi_ranaldo,
    edge,
    pool,
    quoted_half_spread,
    signed_root,
)

Bars = tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]


def simulate(
    rng: np.random.Generator, bars: int, spread: float, daily_vol: float, trades: int = 390, seen: float = 1.0
) -> Bars:
    """OHLC of trades at mid +/- half the spread, buys and sells equally likely, on a random-walk mid.

    `trades` are the possible trade times per bar; each happens with probability `seen`.
    """
    mid = np.cumsum(rng.normal(0, daily_vol / math.sqrt(trades), bars * trades)).reshape(bars, trades)
    side = rng.choice([-1.0, 1.0], size=mid.shape)
    price = 50 * np.exp(mid) * (1 + side * spread / 2)
    happened = rng.random(mid.shape) < seen
    happened[:, 0] |= ~happened.any(axis=1)
    first = happened.argmax(axis=1)
    last = trades - 1 - happened[:, ::-1].argmax(axis=1)
    rows = np.arange(bars)
    high = np.where(happened, price, -np.inf).max(axis=1)
    low = np.where(happened, price, np.inf).min(axis=1)
    return price[rows, first], high, low, price[rows, last]


def monthly(spread: float, vol: float, months: int, seed: int, seen: float = 1.0) -> list[SquaredSpread]:
    rng = np.random.default_rng(seed)
    return [edge(*simulate(rng, 22, spread, vol, trades=100, seen=seen)) for _ in range(months)]


# Log prices in units of 0.01. Mids m = 0, 1, 2.
OPEN = np.exp(0.01 * np.array([0.0, 0.0, 3.0]))
HIGH = np.exp(0.01 * np.array([2.0, 2.0, 4.0]))
LOW = np.exp(0.01 * np.array([-2.0, 0.0, 0.0]))
CLOSE = np.exp(0.01 * np.array([1.0, 1.0, 2.0]))


def test_edge_by_hand() -> None:
    # Pairs: m-o = 1, -1; o-m1 = 0, 2; m-c1 = 0, 1; c1-m1 = 1, 0; o-c1 = -1, 2.
    # The open is an extreme in one of 2 x 2 comparisons, the close never: p_open = 1.5, p_close = 2.
    # Demeaned: m-o = 1, -1; m-c1 = -.5, .5; o-c1 = -1.5, 1.5.
    # x1 = 1, 16/3 (mean 19/6, variance 169/36); x2 = 17/3, 16/3 (mean 11/2, variance 1/36).
    expected = (1 * 19 / 6 + 169 * 11 / 2) / 170 * 1e-4
    est = edge(OPEN, HIGH, LOW, CLOSE)
    assert est.pairs == 2
    assert est.squared == pytest.approx(expected)
    assert est.spread == pytest.approx(math.sqrt(expected))


def test_edge_of_identical_bars_is_zero() -> None:
    est = edge([100.0] * 3, [101.0] * 3, [99.0] * 3, [100.5] * 3)
    assert est.squared == pytest.approx(0.0, abs=1e-15)


def test_abdi_ranaldo_by_hand() -> None:
    # Mids 0, 0, 1 and closes 1, 1: 4 x (1 x 1) and 4 x (1 x 0), mean 2.
    high = np.exp(0.01 * np.array([2.0, 2.0, 3.0]))
    low = np.exp(0.01 * np.array([-2.0, -2.0, -1.0]))
    close = np.exp(0.01 * np.array([1.0, 1.0, 0.0]))
    assert abdi_ranaldo(high, low, close).squared == pytest.approx(2e-4)


def test_unidentified_bars_give_nan() -> None:
    one = [100.0]
    assert math.isnan(edge(one, one, one, one).squared)
    assert math.isnan(abdi_ranaldo(one, one, one).squared)
    flat = [100.0] * 10  # never trades away from the previous close
    est = edge(flat, flat, flat, flat)
    assert math.isnan(est.squared)
    assert est.pairs == 9
    # the open and the close always sit at an extreme of a single-price bar
    single = [100.0, 101.0, 100.0, 102.0]
    assert math.isnan(edge(single, single, single, single).squared)


def test_bad_prices_and_unlinked_pairs_are_dropped() -> None:
    bars = simulate(np.random.default_rng(0), 30, 0.01, 0.02)
    clean = edge(*bars)
    # a 2:1 split before bar 15: the pair across it must go, the rest is unchanged by the price level
    so, sh, sl, sc = (np.where(np.arange(30) < 15, p * 2, p) for p in bars)
    linked = np.arange(30) != 15
    o, h, lo, c = bars
    kept = edge(so, sh, sl, sc, linked=linked)
    assert kept.squared == pytest.approx(edge(o, h, lo, c, linked=linked).squared)
    assert kept.pairs == clean.pairs - 1
    assert edge(so, sh, sl, sc).squared != pytest.approx(clean.squared, rel=0.5)
    assert abdi_ranaldo(sh, sl, sc, linked=linked).pairs == 28
    # a missing or non-positive price removes both pairs it touches
    for bad in (np.nan, 0.0):
        holed = [p.copy() for p in bars]
        holed[1][10] = bad
        assert edge(*holed).pairs == 27


def test_length_mismatch_raises() -> None:
    with pytest.raises(ValueError, match="equal length"):
        edge([1.0, 2.0], [1.0, 2.0], [1.0], [1.0, 2.0])
    with pytest.raises(ValueError, match="linked"):
        abdi_ranaldo([1.0, 2.0], [1.0, 2.0], [1.0, 2.0], linked=[True])
    with pytest.raises(ValueError, match="cluster"):
        pool([1.0], [1, 2])


@pytest.mark.parametrize("spread", [0.01, 0.03])
def test_recovers_a_known_spread(spread: float) -> None:
    bars = simulate(np.random.default_rng(1), 4000, spread, 0.02)
    assert edge(*bars).spread == pytest.approx(spread, rel=0.12)
    assert abdi_ranaldo(*bars[1:]).spread == pytest.approx(spread, rel=0.15)


def test_edge_holds_up_when_trades_are_few() -> None:
    # about four trades a bar: the close-high-low estimator is biased down, EDGE is not
    bars = simulate(np.random.default_rng(2), 20000, 0.02, 0.02, trades=40, seen=0.1)
    assert edge(*bars).spread == pytest.approx(0.02, rel=0.10)
    assert abdi_ranaldo(*bars[1:]).spread < 0.018


def test_tiny_spread_signed_pooling_is_unbiased_and_truncation_is_not() -> None:
    # true full spread 1 bp, 2% daily volatility: a month of daily bars cannot see it
    months = monthly(1 * BPS, 0.02, 1500, seed=3)
    squared = [m.squared for m in months]
    pooled = pool(squared, range(len(squared)))
    assert 0.35 < pooled.negative_share < 0.65
    assert abs(pooled.squared) < 3 * pooled.stderr  # consistent with zero, as the truth nearly is
    assert not pooled.resolved(z=3)
    low, high = pooled.half_spread_interval_bps(z=3)
    assert low < 0.5 < high
    truncated = float(np.mean([max(m.spread, 0) for m in months]))
    assert truncated / 2 / BPS > 5  # setting negatives to zero claims 10x the true 0.5 bps per side


def test_pooling_months_recovers_a_wide_spread() -> None:
    squared = [m.squared for m in monthly(0.01, 0.03, 1500, seed=4, seen=0.3)]
    pooled = pool(squared, range(len(squared)))
    assert pooled.resolved()
    low, high = pooled.half_spread_interval_bps(z=3)
    assert low < 50 < high
    assert high - low < 20


def test_pool_by_hand() -> None:
    # values 1, 3 | -2, 2 | NaN: mean 1; cluster sums of deviations 2, -2; stderr = sqrt(2/1 x 8) / 4 = 1
    pooled = pool([1.0, 3.0, -2.0, 2.0, math.nan], ["a", "a", "b", "b", "c"])
    assert pooled == PooledSpread(1.0, 1.0, 4, 0.25)
    assert pooled.half_spread_bps == pytest.approx(0.5 / BPS)
    assert not pooled.resolved()
    assert pooled.half_spread_interval_bps(z=2) == pytest.approx((-0.5 / BPS, math.sqrt(3) / 2 / BPS))


def test_pool_degenerate() -> None:
    empty = pool([math.nan], ["a"])
    assert empty.n == 0
    assert math.isnan(empty.squared)
    single = pool([4.0, 4.0], ["a", "a"])
    assert single.squared == 4.0
    assert math.isnan(single.stderr)
    assert not single.resolved()


def test_signed_root() -> None:
    assert signed_root(4.0) == 2.0
    assert signed_root(-9.0) == -3.0


def test_quoted_half_spread_by_hand() -> None:
    # 99/101 (100 bps) for 1 s, 99.5/100.5 (50 bps) for 3 s, locked for 1 s, one-sided 2 s, stub 1 s, 100 bps for 2 s
    t = [0.0, 1.0, 4.0, 5.0, 7.0, 8.0]
    bid = [99.0, 99.5, 100.0, 0.0, 1.0, 99.0]
    ask = [101.0, 100.5, 100.0, 101.0, 199.0, 101.0]
    q = quoted_half_spread(t, bid, ask, end=10.0, max_half_spread_bps=2000)
    assert q.seconds == pytest.approx(6.0)
    assert q.invalid_share == pytest.approx(0.4)
    assert q.mean_bps == pytest.approx((3 * 100 + 3 * 50) / 6)
    assert q.median_bps == pytest.approx(50.0)
    crossed = quoted_half_spread([0.0], [101.0], [99.0], end=1.0, max_half_spread_bps=2000)
    assert math.isnan(crossed.median_bps)
    assert crossed.invalid_share == 1.0


def test_quoted_half_spread_ignores_quotes_after_the_end() -> None:
    early = quoted_half_spread([0.0, 1.0], [99.0, 99.5], [101.0, 100.5], end=2.0, max_half_spread_bps=2000)
    more = quoted_half_spread(
        [0.0, 1.0, 5.0], [99.0, 99.5, 10.0], [101.0, 100.5, 11.0], end=2.0, max_half_spread_bps=2000
    )
    assert more == early
    assert math.isnan(quoted_half_spread([], [], [], end=1.0, max_half_spread_bps=2000).mean_bps)
    with pytest.raises(ValueError, match="time order"):
        quoted_half_spread([1.0, 0.0], [1.0, 1.0], [2.0, 2.0], end=2.0, max_half_spread_bps=2000)
    with pytest.raises(ValueError, match="equal length"):
        quoted_half_spread([1.0], [1.0, 1.0], [2.0], end=2.0, max_half_spread_bps=2000)
