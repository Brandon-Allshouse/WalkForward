"""Simulation for the "always holding the same" bar of a main test (SPEC §7.2): how often rules without skill
pass, and what the bar costs a skilled one. Made-up returns over ten years, fixed seeds; reads no market data
and no registry. `python <this script> [samples] [processes]` prints the table of the SPEC (4,000 samples; the
rows with 300 stocks take a quarter of them)."""

from __future__ import annotations

import sys
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, replace
from math import sqrt

import numpy as np

from walkforward.config import StudyBudgetConfig
from walkforward.research.deflated_sharpe import gain_test, without_exposure, without_rounding
from walkforward.research.holding import always_holding

T, YEAR, WEEK = 2520, 252, 5
WARM = 520  # sessions before the sample, for rules that look back
RULES = StudyBudgetConfig()
Rng = np.random.Generator
Weights = Callable[[Rng, np.ndarray], np.ndarray]
Fund = Callable[["World", bool], np.ndarray]


@dataclass
class World:
    """SPY (Sharpe ratio 0.8), TLT (0.3) and the common credit factor (0.5); everything beyond bills."""

    rng: Rng
    fat: bool
    premium: bool = True

    def __post_init__(self) -> None:
        self.spy, self.tlt = self.noise(0.128, 0.16), self.noise(0.042, 0.14)
        self.credit = self.noise(0.02 * self.premium, 0.04)

    def noise(self, mean: float, vol: float, *names: int) -> np.ndarray:
        """Daily returns with this yearly mean and volatility; fat tails: Student's t with 3 degrees."""
        shape = (T + WARM, *names)
        x = self.rng.standard_t(3, shape) / sqrt(3) if self.fat else self.rng.standard_normal(shape)
        return mean / YEAR + vol / sqrt(YEAR) * x


# ---------------------------------------------------------------- funds and rules
def credit_fund(m: World, paid: bool) -> np.ndarray:
    """High yield. Beyond SPY and TLT: 2.4% a year at a volatility of 4.5%, a Sharpe ratio of about 0.5."""
    return 0.35 * m.spy + 0.7 * m.credit + m.noise(0.01 * paid, 0.035)


def ultra_short(m: World, paid: bool, steady: bool = False) -> np.ndarray:
    """1% a year above bills at a volatility of 0.9% (`steady`: 0.3%)."""
    return 0.005 * m.spy + 0.01 * m.tlt + m.noise(0.01 * paid, 0.003 if steady else 0.009)


def always(rng: Rng, r: np.ndarray) -> np.ndarray:
    return np.ones(r.shape) / r.shape[1]


def second_half(rng: Rng, r: np.ndarray) -> np.ndarray:
    return np.repeat(np.arange(len(r))[:, None] >= WARM + T // 2, r.shape[1], axis=1) / r.shape[1]


def spells(share: float, length: float) -> Weights:
    """In or out at random: in for `share` of the time, drawn anew every `length` sessions on average."""

    def weights(rng: Rng, r: np.ndarray) -> np.ndarray:
        days = np.arange(len(r))
        start = np.maximum.accumulate(np.where(rng.random(len(r)) < 1 / length, days, 0))
        state = (rng.random(len(r)) < share)[start]
        return np.repeat(state[:, None] / r.shape[1], r.shape[1], axis=1)

    return weights


def trailing(r: np.ndarray, days: int) -> np.ndarray:
    """The sum of the last `days` returns; NaN where one of them is unknown."""
    total = np.vstack([np.zeros(r.shape[1]), np.nan_to_num(r).cumsum(axis=0)])
    known = np.vstack([np.zeros(r.shape[1]), np.isfinite(r).cumsum(axis=0)])
    out = np.full(r.shape, np.nan)
    full = known[days:] - known[:-days] == days
    out[days - 1 :] = np.where(full, total[days:] - total[:-days], np.nan)
    return out


def lookback(days: int, sign: int) -> Weights:
    """In while the mean of the last `days` is above (sign 1) or below (-1) the fund's true mean."""

    def weights(rng: Rng, r: np.ndarray) -> np.ndarray:
        return (sign * trailing(r, days) > sign * days * 0.011 / YEAR) / r.shape[1]

    return weights


def cheap(rng: Rng, r: np.ndarray) -> np.ndarray:
    """Always in, with 50 to 100% of the account: more while the last year was worse than usual."""
    z = (trailing(r, 250) - 250 * 0.011 / YEAR) / (0.009 * sqrt(250 / YEAR))
    return np.clip(0.75 - 0.25 * np.nan_to_num(z), 0.5, 1.0) / r.shape[1]


def rotate(rng: Rng, r: np.ndarray) -> np.ndarray:
    """One fund at a time, drawn anew every five sessions."""
    return np.eye(r.shape[1])[np.repeat(rng.integers(r.shape[1], size=len(r) // WEEK + 1), WEEK)[: len(r)]]


@dataclass(frozen=True)
class Case:
    """One row. `skill`: the true Sharpe ratio of the gain beyond SPY and TLT, earned while invested; bond
    funds then pay no premium of their own."""

    name: str
    skill: float = 0.0
    fat: bool = False
    against_spy: bool = False
    # bond funds
    makers: tuple[Fund, ...] = ()
    rule: Weights = always
    steady: bool = False  # then: its volatility is 0.3% instead of 0.9%
    life: int = 0  # if set: this many funds, each listed for twice `life` sessions, held for the second half
    # stocks with beta 1 and a volatility of their own of 30%, bought every `hold` sessions
    names: int = 100
    look: int = 0  # picks by the returns of so many sessions; 0: at random
    sign: int = 1  # 1: the winners, -1: the losers
    hold: int = WEEK
    shorts: bool = False
    invested: float = 1.0  # share of the weeks
    drift: float = 0.0  # what every stock earns a year beyond SPY
    listed: int = 0  # each stock is listed for so many sessions; 0: all the time

    def draw(self, rng: Rng) -> tuple[World, np.ndarray, np.ndarray]:
        m = World(rng, self.fat, premium=not self.skill)
        if self.life:
            r = np.column_stack([ultra_short(m, True, self.steady) for _ in range(T // self.life + 2)])
            w = np.zeros(r.shape)
            for i in range(r.shape[1]):
                start = WARM + (i - 1) * self.life
                r[: max(start, 0), i] = r[start + 2 * self.life :, i] = np.nan
                w[max(start + self.life - 1, 0) : start + 2 * self.life - 1, i] = 1.0
        elif self.makers:
            r = np.column_stack([f(m, not self.skill) for f in self.makers])
            w = self.rule(rng, r)
        else:
            r, w = self.stocks(m)
        if self.skill:
            held = np.vstack([w[:1], w[:-1]])
            rest = without_exposure((held * np.nan_to_num(r)).sum(axis=1), m.spy, m.tlt)
            r = r + self.skill * rest.std() / sqrt(YEAR) / np.abs(held).sum(axis=1).mean() * np.sign(held)
        return m, w, r

    def stocks(self, m: World) -> tuple[np.ndarray, np.ndarray]:
        r = m.spy[:, None] + m.noise(self.drift, 0.30, self.names)
        n, days = len(r), np.arange(len(r))[:, None]
        if self.listed:
            start = m.rng.integers(-self.listed, n, self.names)
            r[(days < start) | (days >= start + self.listed)] = np.nan
        at = np.arange(0, n, self.hold)  # the evenings of the picks
        score = self.sign * trailing(r, self.look)[at] if self.look else m.rng.random((len(at), self.names))
        ahead = np.minimum(at + self.hold, n - 1)
        score = np.where(np.isfinite(r[at]) & np.isfinite(r[ahead]) & np.isfinite(score), score, -np.inf)
        order = np.argsort(-score, axis=1)
        w = np.zeros(score.shape)
        np.put_along_axis(w, order[:, :10], 0.1, axis=1)
        if self.shorts:
            np.put_along_axis(w, order[:, 10:20], -0.1, axis=1)
        w[~np.isfinite(score)] = 0
        w[m.rng.random(len(at)) >= self.invested] = 0
        return r, np.repeat(w, self.hold, axis=0)[:n]

    def judge(self, rng: Rng) -> list[float]:
        """p-values before, with an LQD hedge, with a plain average, and as built; the third test's t."""
        m, w, r = self.draw(rng)
        lqd = (0.1 * m.spy + 0.35 * m.tlt + m.credit)[WARM:]
        spy, tlt, w, r = m.spy[WARM:], m.tlt[WARM:], w[WARM:], r[WARM:]
        own = (np.vstack([np.zeros(w.shape[1]), w[:-1]]) * np.nan_to_num(r)).sum(axis=1)
        own = own + spy if self.against_spy and self.makers else own  # the funds on top of SPY
        gain = own - spy if self.against_spy else own
        before = max(test(gain).p_value, test(without_exposure(gain, spy, tlt)).p_value)
        if self.against_spy and own.mean() / own.std() <= spy.mean() / spy.std():
            before = 1.0
        hedged = max(before, test(without_exposure(gain, spy, tlt, lqd)).p_value)
        over = []
        for gap in (0, RULES.holding_gap_sessions):
            same = always_holding(w, r, gap=gap) + (spy if self.against_spy and self.makers else 0)
            over.append(test(without_rounding(own - same, own, RULES.min_active_share)))
        return [before, hedged, *(max(before, g.p_value) for g in over), over[1].t]


def test(gain: np.ndarray):  # type: ignore[no-untyped-def]
    return gain_test(gain, T, lags=RULES.lags, full_events=RULES.full_events, error_factor=RULES.error_factor)


FUND, ULTRA = (credit_fund,), (ultra_short,)
WINNERS = Case("300 stocks, the month's winners", names=300, look=21)
YEARLY = Case("SKILL 300 stocks, the year's winners", 1.0, names=300, look=252)
LONG = Case("SKILL stocks long, new picks weekly", 1.0)
HALF = Case("ultra-short, in at random half the time", makers=ULTRA, rule=spells(0.5, 10))
CASES = (
    Case("holds a credit fund", makers=FUND),
    Case("holds an ultra-short fund", makers=ULTRA),
    Case("holds both, half each", makers=FUND + ULTRA),
    Case("ultra-short, only in the second half", makers=ULTRA, rule=second_half),
    Case("ultra-short, each in its last year of two", life=252),
    Case("ultra-short, each in its last half year of one", life=126),
    Case("the same, volatility 0.3%", life=126, steady=True),
    HALF,
    Case("ultra-short, in at random 95% of the time", makers=ULTRA, rule=spells(0.95, 10)),
    Case("ultra-short, another of four each week", makers=ULTRA * 4, rule=rotate),
    Case("ultra-short, in after a good month", makers=ULTRA, rule=lookback(20, 1)),
    Case("ultra-short, in after a bad week", makers=ULTRA, rule=lookback(5, -1)),
    Case("ultra-short, in after a bad year", makers=ULTRA, rule=lookback(250, -1)),
    Case("ultra-short, more of it when it's cheap", makers=ULTRA, rule=cheap),
    WINNERS,
    replace(WINNERS, name="300 stocks, the month's losers", sign=-1),
    replace(WINNERS, name="winners, listed one year", listed=252),
    replace(WINNERS, name="losers, listed one year", sign=-1, listed=252),
    replace(WINNERS, name="winners, listed 1.5 years", listed=378),
    replace(WINNERS, name="losers, listed 1.5 years", sign=-1, listed=378),
    replace(WINNERS, name="300 stocks, the year's losers", sign=-1, look=252),
    replace(WINNERS, name="stocks earn 6% more: the month's winners", drift=0.06),
    replace(WINNERS, name="stocks earn 6% more: the month's losers", drift=0.06, sign=-1),
    replace(WINNERS, name="the same, losers, listed 1.5 years", drift=0.06, sign=-1, listed=378),
    replace(WINNERS, name="stocks earn 6% more: losers of two years", drift=0.06, sign=-1, look=504),
    Case("SPY plus an ultra-short fund, against SPY", makers=ULTRA, against_spy=True),
    Case("SPY plus a credit fund, against SPY", makers=FUND, against_spy=True),
    replace(WINNERS, name="the month's losers, against SPY", sign=-1, against_spy=True),
    Case("fat tails: holds a credit fund", makers=FUND, fat=True),
    replace(HALF, name="fat tails: ultra-short, half the time", fat=True),
    replace(WINNERS, name="fat tails: the month's losers", sign=-1, fat=True),
    LONG,
    replace(LONG, name="SKILL stocks long and short, weekly", shorts=True),
    replace(LONG, name="SKILL stocks, in cash 90% of the time", invested=0.1),
    replace(LONG, name="SKILL stocks long, new picks yearly", hold=252),
    YEARLY,
    replace(YEARLY, name="SKILL 300 stocks, the quarter's winners", look=63),
    replace(YEARLY, name="SKILL 300 stocks, the month's losers", look=21, sign=-1),
    Case("SKILL one of four credit funds, weekly", 1.0, makers=FUND * 4, rule=rotate),
    Case("SKILL credit fund, in 10% of the time", 1.0, makers=FUND, rule=spells(0.1, 5)),
    Case("SKILL credit fund, in half the time", 1.0, makers=FUND, rule=spells(0.5, 5)),
    Case("SKILL credit fund, in 80% of the time", 1.0, makers=FUND, rule=spells(0.8, 5)),
    replace(LONG, name="SKILL stocks long, weekly, against SPY", against_spy=True),
    replace(YEARLY, name="SKILL the year's winners, against SPY", against_spy=True),
    replace(LONG, name="SKILL fat tails: stocks long, weekly", fat=True),
    replace(YEARLY, name="SKILL fat tails: the year's winners", fat=True),
)


def row(job: tuple[int, int]) -> str:
    number, samples = job
    case, rng = CASES[number], np.random.default_rng([number, 1])
    samples = samples if case.makers or case.life or case.names < 300 else samples // 4
    got = np.array([case.judge(rng) for _ in range(samples)])
    text = [f"{100 * (p <= 0.0015).mean():.1f} / {100 * (p <= 0.005).mean():.1f}" for p in got[:, :4].T]
    return f"{case.name:48}" + "".join(f"{x:>15}" for x in text) + f"{got[:, 4].mean():>8.2f}{samples:>7}"


if __name__ == "__main__":
    samples = int(sys.argv[1]) if len(sys.argv) > 1 else 4000
    print(
        "% that pass with 3 / 10 points; against cash unless it says SPY; SKILL: a true Sharpe ratio of 1.0"
    )
    print(f"{'':48}{'before':>15}{'LQD hedge too':>15}{'plain average':>15}{'as built':>15}{'mean t':>8}")
    with ProcessPoolExecutor(int(sys.argv[2]) if len(sys.argv) > 2 else 1) as pool:
        for line in pool.map(row, [(i, samples) for i in range(len(CASES))]):
            print(line, flush=True)
