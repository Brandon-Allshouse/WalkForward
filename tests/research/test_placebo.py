"""The shuffled-data helper for study scripts: made-up numbers only."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from walkforward.research import placebo as module
from walkforward.research.deflated_sharpe import gain_test
from walkforward.research.placebo import Bars, placebo


def daily(gain: np.ndarray, **columns: object) -> pd.DataFrame:
    return pd.DataFrame({"date": pd.bdate_range("2020-01-01", periods=len(gain)), "gain": gain, **columns})


def test_by_hand(monkeypatch: pytest.MonkeyPatch) -> None:
    """Three days, the first with two trades. Gains 1 and 3, 2, 6: average 3, sums less 3 a trade: -2, -1, 3."""
    monkeypatch.setattr(module, "MIN_BLOCKS", 1)
    monkeypatch.setattr(module, "MIN_EVEN", 1)
    table = pd.DataFrame(
        {"date": ["2020-01-02", "2020-01-02", "2020-01-03", "2020-01-06"], "gain": [1.0, 3.0, 2.0, 6.0]}
    )
    out = placebo(table, Bars(min_t=1.9), block=1, samples=4000, seed=1)
    assert out.t["rule"] == pytest.approx(12 / math.sqrt((4 + 1 + 9) * 3 / 2))  # 2.62
    assert out.holds == {"rule": True}
    # The eight sign patterns of (-2, -1, 3) sum to 0, 6, -2, 4 and their opposites. The one with 2 + 1 + 3 = 6:
    # average 1.5, rest (-1, -0.5, 1.5), t = 6 / sqrt(3.5 x 1.5) = 2.62. With -2 + 1 + 3 = 2: t 0.4.
    # With 2 - 1 + 3 = 4: average 1, rest (0, -2, 2), t = 4 / sqrt(8 x 1.5) = 1.15. So one pattern in eight.
    assert out.share == out.share_t == pytest.approx(1 / 8, abs=0.02)
    every_day_once = placebo(table, Bars(min_t=0, by_trade=False), block=1, samples=1, seed=1)
    gains = np.array([2.0, 2.0, 6.0])
    assert every_day_once.t["rule"] == pytest.approx(gains.mean() / (gains.std(ddof=1) / math.sqrt(3)))


def test_the_t_is_the_registrys() -> None:
    gain = np.random.default_rng(3).standard_t(4, size=300) * 0.01 + 0.0005
    for lags in (0, 5):
        ours = placebo(daily(gain), Bars(min_t=2, lags=lags), block=5, samples=1, seed=1).t["rule"]
        assert ours == pytest.approx(gain_test(gain, 300, lags=lags, full_events=100, error_factor=1.0).t)
    d = np.tile([1.0, -1.0], 150) + gain  # days that offset each other: the floor decides
    floored, plain = (
        placebo(daily(d), Bars(min_t=2, lags=5, floor=f), block=5, samples=1, seed=1).t["rule"]
        for f in (True, False)
    )
    assert abs(plain) > 2 * abs(floored)


def test_each_bar(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(module, "MIN_BLOCKS", 1)
    monkeypatch.setattr(module, "MIN_EVEN", 1)
    gain = np.full(40, 0.01)
    gain[::2] = 0.012  # above zero every day, 1.1% on average
    table = daily(gain, extra_cost=0.005)

    def holds(t: pd.DataFrame, **bars: object) -> bool:
        return placebo(t, Bars(min_t=1, **bars), block=1, samples=1, seed=1).holds["rule"]  # type: ignore[arg-type]

    assert holds(table, min_gain=0.0109, stress=True, parts=4, without_best_days=5)
    assert not holds(table, min_gain=0.0111)
    assert not holds(table.assign(extra_cost=0.0111), stress=True)
    late = daily(np.where(np.arange(40) < 20, -0.001, gain))
    assert holds(late)
    assert not holds(late, parts=2)
    lucky = daily(np.r_[0.5, 0.5, np.full(38, -0.001)])
    assert holds(lucky)
    assert not holds(lucky, without_best_days=2)


def test_noise_passes_at_about_the_nominal_rate() -> None:
    """Independent days: t 1.645 one-sided is 5%, on average over tables. A second bar can only lower it."""
    rng, bars = np.random.default_rng(5), Bars(min_t=1.645, parts=2)
    tables = [daily(rng.normal(0.002, 0.01, size=1000)) for _ in range(100)]
    out = [placebo(t, bars, block=5, samples=1000, seed=i) for i, t in enumerate(tables)]
    assert np.mean([r.share_t for r in out]) == pytest.approx(0.05, abs=0.005)
    assert 0 < np.mean([r.share for r in out]) < 0.05


def overlapping(rng: np.random.Generator, effect: float = 0.0) -> pd.DataFrame:
    """Ten trades a day held for five days, in one market: neighbours share four of their five days."""
    market = rng.normal(0, 0.01, size=(604, 1)) + rng.normal(0, 0.01, size=(604, 10))
    held = sum(market[k : k + 600] for k in range(5)) + effect
    day = np.repeat(pd.bdate_range("2020-01-01", periods=600), 10)
    return pd.DataFrame({"date": day, "gain": np.asarray(held).ravel()})


def test_it_shows_a_t_that_ignores_the_overlap() -> None:
    """Five-day holds and an error by day: the rate must be near the true one, measured on fresh noise (0.23), not
    the 5% that the t promises. Blocks only as long as the hold cut the overlap and must fall short visibly."""
    rng, bars = np.random.default_rng(7), Bars(min_t=1.645)

    def held(rows: int) -> np.ndarray:
        shocks = rng.normal(size=(rows, 1004))
        return np.asarray(sum(shocks[:, k : k + 1000] for k in range(5)))

    fresh = held(6000)
    true = module._judge(fresh, module._Days(np.arange(1000), fresh[0], np.ones(1000), 0.0), bars)[1].mean()
    tables = [daily(g) for g in held(100)]
    told = {
        block: np.mean([placebo(x, bars, block=block, samples=400, seed=1).share_t for x in tables])
        for block in (5, 20)
    }
    assert true == pytest.approx(0.23, abs=0.02)
    assert told[20] == pytest.approx(true, abs=0.025)
    assert told[5] < true - 0.025


def test_a_true_effect_is_noticed_and_does_not_raise_the_rate() -> None:
    bars = Bars(min_t=2.5, lags=5, parts=2)
    useless, good = (overlapping(np.random.default_rng(9), effect) for effect in (0.0, 0.01))
    a, b = (placebo(t, bars, block=10, samples=2000, seed=1) for t in (useless, good))
    assert b.holds["rule"]
    assert b.t["rule"] > 5
    assert b.share == a.share < 0.05  # the average is taken out first


def test_variants_are_shuffled_together() -> None:
    rng = np.random.default_rng(11)
    base = daily(rng.normal(size=600))
    bars = Bars(min_t=1.645)

    def share(gains: list[np.ndarray]) -> float:
        table = pd.concat([base.assign(gain=g, variant=i) for i, g in enumerate(gains)], ignore_index=True)
        return placebo(table, bars, block=5, samples=10_000, seed=1).share

    alone = share([base["gain"].to_numpy()])
    assert share([base["gain"].to_numpy() * s for s in (1, 2, 3)]) == alone  # copies cost nothing
    assert share([rng.normal(size=600) for _ in range(10)]) == pytest.approx(1 - 0.95**10, abs=0.05)


def test_text_and_repeatability() -> None:
    table = daily(np.random.default_rng(13).normal(size=200))
    a, b = (
        placebo(table.sample(frac=1, random_state=s), Bars(min_t=1), block=4, samples=700, seed=3)
        for s in (1, 2)
    )
    assert (a.share, a.samples, a.blocks) == (b.share, 700, 50)  # the order of the rows doesn't matter
    assert "This is not a pass" in a.text()
    assert "not the p-value of this result" in a.text()
    assert f"{a.share:.2%} of 700 shuffles" in a.text()
    never = placebo(table, Bars(min_t=9), block=4, samples=700, seed=3)
    assert never.share == never.share_t == 0
    assert "in below 0.43% of 700 shuffles, the t alone in below 0.43%" in never.text()  # 3 / 700


def test_every_variant_needs_its_own_blocks() -> None:
    """Ten days in a row beside a long variant are two blocks: their shuffles say nothing."""
    gain = np.random.default_rng(15).normal(size=500)
    long = daily(gain, variant="long")
    with pytest.raises(ValueError, match="short: 2 blocks of 5 days, at least 50"):
        placebo(
            pd.concat([long, long[:10].assign(variant="short")]), Bars(min_t=2), block=5, samples=1, seed=1
        )
    seldom = pd.concat([long, long[::8].assign(variant="seldom")])  # 63 days in 63 blocks
    assert placebo(seldom, Bars(min_t=2), block=5, samples=1, seed=1).blocks == 63


def test_a_few_busy_blocks_are_not_enough() -> None:
    """60 blocks of 5 days: 10 with 9 trades a day, 50 with one. (10*45 + 50*5)^2 / (10*45^2 + 50*5^2) = 22.8."""
    gain, days = np.random.default_rng(16).normal(size=300), np.arange(300)

    def table(trades: int, busy: int) -> pd.DataFrame:
        one = daily(gain)
        return one.loc[one.index.repeat(np.where(days < 5 * busy, trades, 1))]

    result = placebo(table(9, 10), Bars(min_t=2), block=5, samples=10, seed=1)
    assert result.even == pytest.approx(700**2 / (10 * 45**2 + 50 * 5**2))
    assert "60 blocks of days, worth 23 equally busy ones" in result.text()
    with pytest.raises(ValueError, match=r"a few blocks hold most trades: worth rule: 3\.3 equal"):
        placebo(table(100, 2), Bars(min_t=2), block=5, samples=10, seed=1)
    # counted by day, the same table is even
    assert placebo(table(100, 2), Bars(min_t=2, by_trade=False), block=5, samples=10, seed=1).even == 60


def test_a_date_is_a_day() -> None:
    """Entry times would make every trade its own day, and one shock look like many."""
    table, bars = daily(np.random.default_rng(17).normal(size=100)), Bars(min_t=2)

    def judge(dates: pd.Series) -> float:
        return placebo(table.assign(date=dates), bars, block=2, samples=1, seed=1).t["rule"]

    days = table["date"]
    assert judge(days) == judge(days.dt.date) == judge(days.dt.strftime("%Y-%m-%d"))
    for wrong in (
        days + pd.Timedelta("9h30min"),
        days.dt.tz_localize("UTC"),
        days.dt.strftime("%Y-%m-%d 09:30"),
    ):
        with pytest.raises(ValueError, match="New York day of the trade, without a time"):
            judge(wrong)


def test_what_it_refuses() -> None:
    table, bars = daily(np.arange(100.0)), Bars(min_t=2)
    for bad, kw, why in (
        (table.drop(columns="gain"), {}, "lacks gain"),
        (table, {"bars": Bars(min_t=2, stress=True)}, "lacks extra_cost"),
        (table.assign(gain=np.nan), {}, "missing values"),
        (table, {"block": 10}, "10 blocks of 10 days, at least 50"),
        (table, {"samples": 0}, "at least 1"),
        (table, {"bars": Bars(min_t=2, parts=101)}, "too few days: rule"),
        (table.assign(gain=0.1), {}, "the gain is the same every day: rule"),
    ):
        with pytest.raises(ValueError, match=why):
            placebo(bad, **{"bars": bars, "block": 2, "samples": 10, "seed": 1, **kw})  # type: ignore[arg-type]
