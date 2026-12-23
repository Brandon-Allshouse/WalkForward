"""How often would each multiple-testing rule pass a useless idea, and how often a good one?

Made-up returns only (docs/multiple_testing_proposal.md). Reads no market data and no registry.

python <this script>              # about a minute
python <this script> --quick      # a tenth of the programmes, to check that it runs

One "programme" is 60 studies: 50 with 1 to 8 rules each (2 to 20 years) and 10 engine studies with a
24-point grid, refitted in walk-forward windows (2 years of training, 6 months of testing) as `wf run`
does. Returns are weekly and are gains over a benchmark, so a Sharpe of 0 means "no better than it".
"""

import argparse
import math

import numpy as np
import pandas as pd
from scipy import stats

from walkforward.config import PromotionConfig
from walkforward.live.promotion import beat_confidence
from walkforward.research.deflated_sharpe import expected_max_sharpe

SEED = 20261222
PROGRAMMES, PATHS, GATE_CASES = 2000, 20_000, 400
WEEKS, YEARS_MAX = 52, 20
N_SCRIPT, N_GRID, GRID, GRID_YEARS = 50, 10, 24, 10
TRAIN, TEST = 104, 26
COMMON, WITHIN_SCRIPT, WITHIN_GRID = 0.10, 0.50, 0.70  # variance shares: all studies, one study
VOL_OF_VOL = 0.4  # weekly volatility regimes shared by everything (fat tails)
DRAG = 1.9  # costs: engine studies' mean annual Sharpe loss (three of the ten have none)
TESTED_YEARS = (5, 10, 20)  # the three studies used to measure power (four rules each)
GAINS = (0.3, 0.5, 1.0)
ERROR, POINTS = 0.10, 200  # proposal: 10% a calendar year, shared out as 200 points
POINT = ERROR / POINTS
SESSIONS, FIRST_LOOK = 252, 40


class Layout:
    """Which column is which rule of which study; the same in every programme."""

    def __init__(self, rng: np.random.Generator) -> None:
        self.rules = rng.integers(1, 9, N_SCRIPT)
        self.years = rng.choice([2, 3, 5, 7, 10, 15, 20], N_SCRIPT)
        self.rules[: len(TESTED_YEARS)] = 4
        self.years[: len(TESTED_YEARS)] = TESTED_YEARS
        self.study = np.repeat(np.arange(N_SCRIPT), self.rules)  # study of each script rule
        self.first = np.concatenate([[0], np.cumsum(self.rules)[:-1]])  # each study's registered rule
        self.scripts = len(self.study)
        self.n = np.concatenate([self.years[self.study] * WEEKS, np.full(N_GRID, GRID_YEARS * WEEKS - TRAIN)])
        self.family = np.concatenate([self.study, N_SCRIPT + np.arange(N_GRID)])
        self.size = np.bincount(self.family)[self.family]  # rules in the same study
        self.primary = np.concatenate([self.first, self.scripts + np.arange(N_GRID)])


def moments(cs: np.ndarray, cs2: np.ndarray, a: int, b: int) -> np.ndarray:
    """Weekly Sharpe of every column between two rows, from running sums."""
    n = b - a
    mean = (cs[b] - cs[a]) / n
    return mean / np.sqrt(((cs2[b] - cs2[a]) / n - mean**2) * n / (n - 1))


def programme(rng: np.random.Generator, lay: Layout) -> tuple[np.ndarray, np.ndarray, float]:
    """Weekly Sharpes of each study's rules, all trial Sharpes, effective trials."""
    rows, cols = WEEKS * YEARS_MAX, lay.scripts + N_GRID * GRID
    common = rng.standard_normal((rows, 1), dtype=np.float32)
    own = rng.standard_normal((rows, N_SCRIPT + N_GRID), dtype=np.float32)
    group = np.concatenate([lay.study, N_SCRIPT + np.repeat(np.arange(N_GRID), GRID)])
    within = np.where(group < N_SCRIPT, WITHIN_SCRIPT, WITHIN_GRID).astype(np.float32)
    x = rng.standard_normal((rows, cols), dtype=np.float32) * np.sqrt(1 - COMMON - within)
    x += common * math.sqrt(COMMON) + own[:, group] * np.sqrt(within)
    x *= np.exp(VOL_OF_VOL * rng.standard_normal((rows, 1), dtype=np.float32) - VOL_OF_VOL**2)
    z = (x - x.mean(axis=0)) / x.std(axis=0)
    corr = z.T @ z / rows
    effective = cols**2 / float((corr**2).sum())  # from the eigenvalues: (sum)^2 / sum of squares

    drag = rng.exponential(DRAG, N_GRID) * (np.arange(N_GRID) >= 3)
    x[:, lay.scripts :] -= np.repeat(drag, GRID).astype(np.float32) / math.sqrt(WEEKS)
    cs = np.vstack([np.zeros(cols), np.cumsum(x, axis=0, dtype=np.float64)])
    cs2 = np.vstack([np.zeros(cols), np.cumsum(x**2, axis=0, dtype=np.float64)])
    script = np.empty(lay.scripts)
    for years in np.unique(lay.years):
        pick = lay.years[lay.study] == years
        script[pick] = moments(cs, cs2, rows - years * WEEKS, rows)[: lay.scripts][pick]

    trials, stitched = [script], []
    begin = rows - GRID_YEARS * WEEKS
    offset = lay.scripts + np.arange(N_GRID) * GRID
    for a in range(begin, rows - TRAIN - TEST + 1, TEST):
        mid, end = a + TRAIN, a + TRAIN + TEST
        train = moments(cs, cs2, a, mid)[lay.scripts :]
        best = offset + train.reshape(N_GRID, GRID).argmax(axis=1)
        trials += [train, moments(cs, cs2, mid, end)[best]]
        stitched.append(x[mid:end, best])
    oos = np.concatenate(stitched)
    rules = np.concatenate([script, oos.mean(axis=0) / oos.std(axis=0, ddof=1)])
    return rules, np.concatenate(trials), effective


def probability(sr: np.ndarray, n: np.ndarray, hurdle: np.ndarray | float) -> np.ndarray:
    """The deflated Sharpe's probability for normal returns (`probabilistic_sharpe`, for arrays)."""
    return stats.norm.cdf((sr - hurdle) * np.sqrt(n - 1) / np.sqrt(1 + sr**2 / 2))


def step_up(p: np.ndarray, level: float) -> np.ndarray:
    """Benjamini-Hochberg: which hypotheses are discoveries at this false discovery rate."""
    order = np.argsort(p)
    ok = np.nonzero(p[order] <= level * np.arange(1, len(p) + 1) / len(p))[0]
    out = np.zeros(len(p), dtype=bool)
    if len(ok):
        out[order[: ok[-1] + 1]] = True
    return out


def judge(sr: np.ndarray, lay: Layout, trials: np.ndarray, effective: float) -> dict[str, np.ndarray]:
    """Every method's verdict per rule (True = passes)."""
    n, studies = lay.n, N_SCRIPT + N_GRID
    t = sr * np.sqrt(n)
    p = stats.t.sf(t, n - 1)
    null = 1 / np.sqrt(n)  # a Sharpe's standard deviation when nothing works
    lowest = np.full(studies, 1.0)
    np.minimum.at(lowest, lay.family, p)
    by_study = np.minimum(1, lowest * np.bincount(lay.family))
    yekutieli = ERROR / float((1 / np.arange(1, studies + 1)).sum())
    named = np.zeros(len(sr), dtype=bool)
    named[lay.primary] = True
    luck = {m: expected_max_sharpe(int(m), 1.0) for m in np.unique(lay.size)}
    in_family = probability(sr, n, np.array([luck[m] for m in lay.size]) * null)
    return {
        "0  no correction: any rule with t >= 2": t >= 2,
        "1  today: all trials, their spread": probability(
            sr, n, expected_max_sharpe(len(trials), float(trials.var(ddof=1)))
        )
        >= 0.95,
        "2a all trials, spread of pure luck": probability(sr, n, expected_max_sharpe(len(trials), 1.0) * null)
        >= 0.95,
        "2b effective trials, spread of luck": probability(
            sr, n, expected_max_sharpe(max(2, round(effective)), 1.0) * null
        )
        >= 0.95,
        "3a each study on its own": in_family >= 0.95,
        "3b 3a, corrected across studies": in_family >= 1 - ERROR / studies,
        "4a false discoveries 10% (BH)": step_up(by_study, ERROR)[lay.family],
        "4b false discoveries 10% (BY)": step_up(by_study, yekutieli)[lay.family],
        "5  any rule with t >= 3": t >= 3,
        "6a one named test, 1 point each": named & (p <= POINT),
        "6b one named test, 3 points each": named & (p <= 3 * POINT),
        "6c one named test, 10 points": named & (p <= 10 * POINT),
        "6x 6b cheated: best rule named later": p <= 3 * POINT,
    }


def research(rng: np.random.Generator, programmes: int) -> None:
    lay = Layout(rng)
    names: list[str] = []
    false = np.zeros(0)
    power = np.zeros(0)
    spread, count, effective, hurdle, trimmed = [], 0, [], [], []
    for _ in range(programmes):
        sr, trials, eff = programme(rng, lay)
        verdicts = judge(sr, lay, trials, eff)
        if not names:
            names = list(verdicts)
            false = np.zeros(len(names))
            power = np.zeros((len(names), len(TESTED_YEARS), len(GAINS)))
        false += [v.any() for v in verdicts.values()]
        for i in range(len(TESTED_YEARS)):
            for j, gain in enumerate(GAINS):
                good = sr.copy()
                good[lay.first[i]] += gain / math.sqrt(WEEKS)
                found = judge(good, lay, trials, eff).values()
                power[:, i, j] += [v[lay.first[i]] for v in found]
        count, year = len(trials), math.sqrt(WEEKS)
        spread.append(trials.std(ddof=1) * year)
        effective.append(eff)
        hurdle.append(expected_max_sharpe(count, float(trials.var(ddof=1))) * year)
        kept = trials[trials * year > -1]
        trimmed.append(expected_max_sharpe(len(kept), float(kept.var(ddof=1))) * year)
    print(f"{programmes} programmes of {N_SCRIPT + N_GRID} studies, {len(lay.n)} rules, {count} trials;")
    print(f"spread of annual trial Sharpes {np.mean(spread):.2f}, effective trials {np.mean(effective):.0f}")
    print(f"today's hurdle {np.mean(hurdle):.1f} a year; {np.mean(trimmed):.1f} without trials below -1")
    print("\nFalse = any useless idea passes in the whole programme; power by years of data and true gain")
    head = " ".join(f"{y:>2}y/{g}" for y in TESTED_YEARS for g in GAINS)
    print(f"{'method':<38}{'false':>6}  {head}")
    for k, name in enumerate(names):
        row = " ".join(f"{v / programmes:>6.0%}" for v in power[k].ravel())
        print(f"{name:<38}{false[k] / programmes:>6.1%}  {row}")


def forward(rng: np.random.Generator, paths: int, cases: int) -> None:
    """The existing champion gate (90% confidence, looked at every evening), without its band check."""
    print("\nForward gate, chance to pass within a year; confidence rule only")
    days = np.arange(1, SESSIONS + 1)
    need = stats.norm.isf(0.10)
    looks = {
        "every evening from session 40": np.arange(FIRST_LOOK, SESSIONS + 1),
        "once a quarter": np.array([63, 126, 189, 252]),
        "once, after a year": np.array([252]),
        "once, after 8 weeks": np.array([40]),
    }
    walk = np.cumsum(rng.standard_normal((paths, SESSIONS), dtype=np.float32), axis=1) / np.sqrt(days)
    for name, at in looks.items():
        chance = [
            float((walk[:, at - 1] + gain * np.sqrt(at / SESSIONS) >= need).any(axis=1).mean())
            for gain in (0.0, *GAINS)
        ]
        six = 1 - (1 - chance[0]) ** 6
        gains = ", ".join(f"{g}: {c:.0%}" for g, c in zip(GAINS, chance[1:], strict=True))
        print(f"  {name:<30} useless {chance[0]:.0%} (one of six {six:.0%}); gain {gains}")

    cfg, passed = PromotionConfig(), 0
    for _ in range(cases):
        shared, a, b = rng.standard_normal((3, FIRST_LOOK)) * 0.01 * math.sqrt(0.5)
        pnl, sharpe, _n = beat_confidence(pd.Series(shared + a), pd.Series(shared + b), cfg)
        passed += pnl >= cfg.confidence and sharpe >= cfg.confidence
    print(f"  own bootstrap, one look at 40 sessions: useless {passed / cases:.0%} ({cases} cases)")
    print("Chance that the forward year's gain is above zero: ", end="")
    print(", ".join(f"{g}: {stats.norm.cdf(g):.0%}" for g in (0.0, *GAINS)))


def years_needed() -> None:
    print("\nYears for an 80% chance to pass, by true gain (tests on the gain itself)")
    for name, alpha in (("one test at 5%", 0.05), ("10 points", 10 * POINT), ("1 point", POINT)):
        z = stats.norm.isf(alpha)
        need = ", ".join(f"{g}: {((z + stats.norm.isf(0.2)) / g) ** 2:.0f}" for g in (*GAINS, 1.5, 2.0))
        print(f"  {name:<15} t >= {z:.2f}  {need}")
    print("Gain per unit of tracking risk when Sharpe rises by 0.3 / 0.5, by correlation with the benchmark")
    for rho in (0.0, 0.5, 0.8, 0.9, 0.95):
        scale = 1 / math.sqrt(2 * (1 - rho))
        print(f"  {rho:.2f}: {0.3 * scale:.2f} / {0.5 * scale:.2f}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--quick", action="store_true")
    part = 10 if parser.parse_args().quick else 1
    rng = np.random.default_rng(SEED)
    research(rng, PROGRAMMES // part)
    forward(rng, PATHS // part, GATE_CASES // part)
    years_needed()


if __name__ == "__main__":
    main()
