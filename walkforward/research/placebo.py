"""How often would a useless rule pass a study's own thresholds? A helper for study scripts.

    result = placebo(trades, Bars(min_t=2.0, lags=5, parts=2), block=20, samples=10_000, seed=7)
    print(result.text())

`trades`: one row per trade, or per day, with `date` (the New York day, no time) and `gain` (after 1x costs,
less the benchmark). Optional: `extra_cost` (what 2x costs take on top, for the bar `stress`) and `variant`
(rules tried together).

Each variant's average gain is taken out. Then the sign of whole blocks of days is flipped at random, all
trades and variants of a block together. That keeps what makes luck look like skill: many trades on one day,
holding periods that overlap, variants that resemble each other, and rare large days. Every shuffle goes
through the same bars as the real table.

**What it can't see**
- A choice made before the table (stocks, period, rule) and data faults such as lookahead.
- Lopsided results, such as sold options: flipping turns half of the rare large losses into gains. Made-up
  example, bar t 2, 1,000 days, one in a hundred of them about 33 times the usual daily noise: it said 2.2%,
  but the true rate was 5.4% with rare large losses and 0.9% with rare large gains.
- All of the overlap: with overlapping holds and short blocks the answer is too low. Five-day holds,
  Newey-West with 5 lags, bar 1.645, 1,000 days: true rate 8.1%, answer 7.3% with blocks of 5 days, 7.6% with
  10, 7.9% with 20. So `block` should be several times the longest holding time (four or more), as long as
  every variant keeps `MIN_BLOCKS`.
- Much, if a few blocks hold nearly all trades: it refuses below `MIN_EVEN`, and the text says how many
  equally busy blocks the table is worth.
- Its own error: with independent days it is right on average, but one table is one draw of luck. On made-up
  noise with a true rate of 5%, nine tables in ten gave 3.3 to 6.9% with 200 blocks and 2.3 to 7.6% with 50,
  all equally busy. Near the lower limit (`MIN_EVEN`) it was about 0 to 11%. More shuffles don't help.

It reads and writes nothing, the registry included, and its answer is never a pass.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd

from walkforward.research.deflated_sharpe import ROUNDING

# For every variant. With 20, a true rate of 5% came out from 1 to 9% in nine tables of ten.
MIN_BLOCKS = 50
# Equally busy blocks the trades are worth. With 11, a true 5% came out from 0 to 11% in nine tables of ten.
MIN_EVEN = 20
CHUNK = 500  # shuffles held in memory at a time


@dataclass(frozen=True)
class Bars:
    """A study's own thresholds; all must hold. The t is a mean's, with the error by day (`lags` 0) or
    Newey-West over the table's days, never below the error of independent days if `floor`. It equals the
    registry's `gain_test` only if every session is in the table (zero on days without a trade), and before
    that test's `error_factor` and extra loss days."""

    min_t: float
    lags: int = 0
    by_trade: bool = True  # every trade counts once; False: every day counts once (the day's average)
    floor: bool = True  # as in `gain_test`; False for a script's plain Newey-West t
    min_gain: float = 0.0  # the average gain must be above this
    stress: bool = False  # the average must also stay above zero after `extra_cost`
    parts: int = 1  # the average must be above zero in each of this many equal parts of the days
    without_best_days: int = 0  # ... and without this many best days


@dataclass(frozen=True)
class PlaceboResult:
    share: float  # of the shuffles in which at least one variant holds every bar
    share_t: float  # ... or reaches `min_t` alone
    t: dict[str, float]  # the real table's t, by variant
    holds: dict[str, bool]  # whether the real table holds every bar
    samples: int
    blocks: int  # of the variant with the fewest
    even: float  # equally busy blocks its trades are worth, of the variant with the fewest

    def text(self) -> str:
        error = math.sqrt(self.share * (1 - self.share) / self.samples)
        spread = f" (+/- {2 * error:.2%} from shuffling, more from the table itself)" if self.share else ""
        real = ", ".join(
            f"{v}: t {t:.2f}, {'holds' if self.holds[v] else 'fails'}" for v, t in self.t.items()
        )
        return (
            f"A useless rule holds every bar in {self._rate(self.share)} of {self.samples:,} shuffles"
            f"{spread}, the t alone in {self._rate(self.share_t)}; "
            f"{len(self.t)} variant(s), {self.blocks} blocks of days, worth "
            f"{self.even:.0f} equally busy ones.\n"
            f"The real table: {real}.\n"
            "This is not a pass, not the p-value of this result and no evidence for the rule: it only says "
            "how easily luck clears these bars."
        )

    def _rate(self, share: float) -> str:
        """None in n shuffles: the true share is below 3/n with 95% confidence, not zero."""
        return f"{share:.2%}" if share else f"below {3 / self.samples:.2%}"


@dataclass(frozen=True)
class _Days:
    """One variant by day: the sum of gains, the number of trades (or averages and 1) and the extra cost."""

    at: np.ndarray  # positions among all days of the table
    gain: np.ndarray
    count: np.ndarray
    cost: float


def _dates(column: pd.Series) -> pd.Series:
    """The days. A time of day or a time zone is refused: every entry time would count as a day of its own."""
    dates = pd.to_datetime(column)
    if dates.dt.tz is not None or (dates != dates.dt.normalize()).any():
        raise ValueError("`date` must be the New York day of the trade, without a time or a time zone")
    return dates


def _by_day(table: pd.DataFrame, days: pd.Index, bars: Bars) -> _Days:
    cost = table["extra_cost"] if bars.stress else 0.0
    grouped = table.assign(cost=cost, n=1.0).groupby("date")[["gain", "cost", "n"]].sum()
    if not bars.by_trade:
        grouped = grouped.div(grouped["n"], axis=0)
    gain, costs, n = (grouped[c].to_numpy(dtype=float) for c in ("gain", "cost", "n"))
    return _Days(days.get_indexer(grouped.index), gain, n, float(costs.sum()))


def _judge(gain: np.ndarray, d: _Days, bars: Bars) -> tuple[np.ndarray, np.ndarray]:
    """The t of each row of `gain` (one row = one table by day), and whether the row holds every bar."""
    days, trades = gain.shape[1], d.count.sum()
    total = gain.sum(axis=1)
    rest = gain - np.outer(total / trades, d.count)
    plain = np.einsum("ij,ij->i", rest, rest)
    square = plain.copy()
    for k in range(1, min(bars.lags, days - 1) + 1):
        square += 2 * (1 - k / (bars.lags + 1)) * np.einsum("ij,ij->i", rest[:, k:], rest[:, :-k])
    if bars.floor:
        square = np.maximum(square, plain)
    error = np.sqrt(np.maximum(square, 0.0) * days / (days - 1))
    t = np.divide(total, error, out=np.zeros(len(total)), where=error > 1e-12 * np.abs(gain).sum(axis=1))
    ok = (t >= bars.min_t) & (total / trades > bars.min_gain)
    if bars.stress:
        ok &= total > d.cost
    for part in np.array_split(range(days), bars.parts):
        ok &= gain[:, part].sum(axis=1) > 0
    if (best := bars.without_best_days) > 0:
        ok &= total > np.partition(gain, -best, axis=1)[:, -best:].sum(axis=1)
    return t, ok


def placebo(table: pd.DataFrame, bars: Bars, *, block: int, samples: int, seed: int) -> PlaceboResult:
    """`block`: days of the table whose signs are flipped together."""
    needed = ["date", "gain", *(["extra_cost"] if bars.stress else [])]
    if missing := [c for c in needed if c not in table]:
        raise ValueError(f"the table lacks {', '.join(missing)}")
    if not np.isfinite(table[needed[1:]].to_numpy(dtype=float)).all() or table["date"].isna().any():
        raise ValueError("the table has missing values")
    if block < 1 or samples < 1:
        raise ValueError("block and samples must be at least 1")
    table = table.assign(date=_dates(table["date"]))
    days = pd.Index(table["date"].unique()).sort_values()
    names = table["variant"].astype(str) if "variant" in table else pd.Series("rule", index=table.index)
    variants = {str(v): _by_day(part, days, bars) for v, part in table.groupby(names.to_numpy())}
    fewest = max(2, bars.parts, bars.without_best_days + 1)
    if small := [v for v, d in variants.items() if len(d.gain) < fewest]:
        raise ValueError(f"too few days: {', '.join(small)}")
    own = {v: len(np.unique(d.at // block)) for v, d in variants.items()}
    if few := [f"{v}: {n}" for v, n in own.items() if n < MIN_BLOCKS]:
        raise ValueError(
            f"{', '.join(few)} blocks of {block} days, at least {MIN_BLOCKS} are needed for each"
        )
    busy = {v: np.bincount(d.at // block, weights=d.count) for v, d in variants.items()}
    even = {v: float(w.sum() ** 2 / (w**2).sum()) for v, w in busy.items()}
    if uneven := [f"{v}: {n:.1f}" for v, n in even.items() if n < MIN_EVEN]:
        raise ValueError(
            f"a few blocks hold most trades: worth {', '.join(uneven)} equal blocks, not {MIN_EVEN}"
        )
    real = {v: _judge(d.gain[None, :], d, bars) for v, d in variants.items()}
    noise = {v: d.gain - d.count * (float(d.gain.sum()) / float(d.count.sum())) for v, d in variants.items()}

    if same := [v for v, x in noise.items() if np.abs(x).max() <= ROUNDING * np.abs(variants[v].gain).max()]:
        raise ValueError(f"the gain is the same every day: {', '.join(same)}; there is no luck to shuffle")

    rng, held, reached = np.random.default_rng(seed), 0, 0
    for start in range(0, samples, CHUNK):
        rows = min(CHUNK, samples - start)
        signs = rng.choice([-1.0, 1.0], size=(rows, len(days) // block + 1))
        any_held, any_t = np.zeros(rows, dtype=bool), np.zeros(rows, dtype=bool)
        for v, d in variants.items():
            t, ok = _judge(signs[:, d.at // block] * noise[v], d, bars)
            any_held |= ok
            any_t |= t >= bars.min_t
        held, reached = held + int(any_held.sum()), reached + int(any_t.sum())
    return PlaceboResult(
        held / samples, reached / samples, {v: float(t[0]) for v, (t, _) in real.items()},
        {v: bool(ok[0]) for v, (_, ok) in real.items()}, samples, min(own.values()),
        min(even.values()),
    )  # fmt: skip
