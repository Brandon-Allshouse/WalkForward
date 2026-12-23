"""A ranking model on many weak daily signals in mid and small caps (journal 2026-12-23-ml-small-caps).

Run with the main checkout as the working directory (it holds `data/` and `experiments/`):

    python <this script> check            # made-up data: finds a planted signal, and none where there is none
    python <this script> build [folder]   # features and labels of the open companies; prints counts and data
                                          # quality, never a feature next to a return
    python <this script> prove [folder]   # on the host, in the checkout that is mounted: all is committed;
                                          # writes the proof to the experiments folder that the container sees
    python <this script> study            # in a container, once: models, books, verdict, registry
    python <this script> register         # in a container: only if `study` could not finish its registration
    python <this script> report           # prints the stored result again

Half of the companies ranked 101 to 1,500 are reserved (walkforward/data/reserve.py). `build` takes the
open half and stops if a reserved company is among the names; the other commands see what `build` wrote.
The rules are the constants below, part of the pre-registration.
"""

import gzip
import hashlib
import importlib.util
import itertools
import json
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterable
from contextlib import redirect_stdout, suppress
from dataclasses import dataclass, replace
from datetime import date
from io import StringIO
from pathlib import Path
from types import ModuleType
from typing import Any
from unittest.mock import patch

import lightgbm as lgb
import numpy as np
import pandas as pd

from walkforward.config import StudyBudgetConfig, TieredCosts, load_config, load_system_config
from walkforward.data import service
from walkforward.data.adjustments import adjustment_factors, apply_factors
from walkforward.data.bars import NY, Feed, Timeframe
from walkforward.data.calendar import MarketCalendar
from walkforward.data.container import in_container
from walkforward.data.reserve import ALWAYS, BROAD, OpenHalf
from walkforward.research.deflated_sharpe import gain_test, without_exposure
from walkforward.research.metrics import sharpe_ratio
from walkforward.research.registry import Registry, new_run_id
from walkforward.research.runner import bond_returns
from walkforward.research.splits import research_cutoff

ENTRY = Path("docs/research_journal/2026-12-23-ml-small-caps.md")
SCRIPT = Path("docs/research_journal/scripts/2026-12-23-ml-small-caps.py")
HELPERS = ["2026-12-22-options-study.py", "2026-12-22-insider-purchases.py",
           "2026-12-22-volatility-gate-clean-list.py"]  # fmt: skip
FOLDER = Path("data/ml_small_caps")
COST_FILE = Path("configs/costs/us_stocks_intraday.yaml")
FILINGS = Path("data/earnings_broad")

# the sample
FIRST_BAR, LISTS_START = date(2016, 1, 4), date(2016, 5, 2)
TEST_START, END = date(2018, 5, 2), date(2026, 6, 18)
MIN_PRICE, MIN_VOLUME, MIN_AGE = 10.0, 10e6, 60
HALT = 20  # sessions a stock without trades keeps its last price
# A break: the stored price jumps although a holder gained or lost nothing like it. Return zero, no label
# across it, and the stock is out for the next AFTER_BREAK sessions. All spin-offs on file, and these, found
# among the largest moves without looking at any input (the entry has the reasons; AQB, EVHC, HRI and UHAL:
# journal 2026-12-22-frequent-stock-rules)
AFTER_BREAK = 21
BREAKS = {
    "AQB": [f"2017-01-{d:02d}" for d in (9, 10, 11, 12, 13, 17, 18, 19, 20, 23, 24)],
    "EVHC": ["2016-12-02"], "HRI": ["2016-07-01"], "UHAL": ["2022-11-10"],
    "ETP": ["2017-05-01"], "SLGN": ["2017-05-30"], "TWO": ["2017-11-02"], "ALV": ["2018-07-02"],
    "DDR": ["2018-07-02"], "GCI": ["2019-11-20"], "ARNC": ["2020-04-01"],
    "PPLI": ["2020-07-01"], "AAN": ["2020-12-01"], "BAM": ["2022-12-12"], "AZN": ["2026-02-02"],
    "RNA": ["2026-02-27"],
}  # fmt: skip

# the trade
HOLD = 5  # sessions between two decisions, and of the label
NAMES, KEEP = 20, 0.20  # names held; a held one stays while its prediction is in the best fifth
MAX_WEIGHT = 0.10
ACCOUNT, SALE_FEE = 1_000.0, 0.02  # dollars; SEC and FINRA fees of a sale, each rounded up to a cent
COST_BUCKET = 30  # half-spreads of the table's part that starts 30 minutes before the close

# the models
REFIT, EMBARGO = 126, 5  # sessions; besides the purge of labels that end after the first prediction
LABEL_CLIP = 0.01  # of the day's labels at each end, in training only
RIDGE = 0.01  # penalty for each row, on inputs with variance 1/12
TREES = {
    "n_estimators": 300, "learning_rate": 0.02, "num_leaves": 8, "min_child_samples": 5000, "subsample": 0.5,
    "subsample_freq": 1, "colsample_bytree": 0.5, "reg_lambda": 10.0,
}  # fmt: skip
SEED, THREADS = 20261223, 12
ATTEMPTS, PAUSE = 20, 15  # seconds between two tries if another job holds the registry
MAIN, BASELINE = "ml_small_caps_lgbm", "ml_small_caps_ridge"
FORCED = "ml_small_caps_lgbm_five_session_limit"

# the verdict
MIN_T = 2.58
SHUFFLES, RANDOM_BOOKS, RANDOM_PERCENTILE, BEST_NAMES = 10, 500, 95, 5
HARSH_LOSS = 0.60  # for unexplained endings, instead of 0.30

FEATURES = [
    "ret_1", "ret_5", "ret_21", "ret_63", "mom_126_21", "mom_252_21",
    "ret_5_sector", "ret_21_sector", "sector_ret_21",
    "night_21", "day_21", "place_in_range",
    "vol_21", "vol_own_126", "beta_126", "range_21", "max_day_21",
    "volume_1_60", "volume_5_60", "volume_21_126", "dollar_volume_60", "impact_21", "price",
    "from_high_252", "from_low_252",
    "since_results", "results_move", "results_due",
    "insider_value_21", "insider_buys_63",
    "same_month",
]  # fmt: skip
Array = np.ndarray


def load(name: str, file: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(file))
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------- what is known at each close
@dataclass(frozen=True)
class Known:
    """Session by symbol; row t holds nothing that was unknown at the close of session t."""

    open: Array  # prices adjusted for splits and dividends, up to a constant factor a symbol
    high: Array
    low: Array
    close: Array
    raw: Array  # unadjusted close
    dollars: Array  # raw close times volume
    age: Array  # sessions since the ticker's present life began
    member: Array  # on the list in force of the mid or small band
    breaks: Array  # the price jumped without a gain or loss (a spin-off, an exchange of shares)
    results: Array  # a results filing became known since the last close
    insider_value: Array  # dollars bought by officers and directors, filed since the last close
    insider_buys: Array  # such purchases, one a person and session
    spy: Array  # SPY's daily return, one value a session
    sector: Array  # industry group of each symbol (-1: unknown), one value a symbol

    def until(self, t: int) -> "Known":
        """Everything up to and including row t."""
        cut = {k: v if k == "sector" else v[: t + 1] for k, v in self.__dict__.items()}
        return Known(**cut)


def rolling(x: Array, n: int, how: str) -> Array:
    r = pd.DataFrame(x).rolling(n, min_periods=max(2, 3 * n // 4))
    return np.asarray(getattr(r, how)().to_numpy())


def back(x: Array, n: int) -> Array:
    """`x` as it was n sessions before."""
    out = np.full(x.shape, np.nan)
    if n < len(x):
        out[n:] = x[: len(x) - n]
    return out


def eligible(k: Known) -> Array:
    recent = pd.DataFrame(k.breaks.astype(float)).rolling(AFTER_BREAK, min_periods=1).max().to_numpy() > 0
    with np.errstate(invalid="ignore"):
        return np.asarray(
            k.member & (k.raw >= MIN_PRICE) & (rolling(k.dollars, 60, "mean") >= MIN_VOLUME)
            & (k.age >= MIN_AGE) & ~recent
        )  # fmt: skip


def group_means(x: Array, ok: Array, group: Array, least: int = 5) -> Array:
    """For each stock the mean of `x` over the eligible stocks of its group; of all stocks if the group is
    unknown or has fewer than `least`."""
    use = ok & np.isfinite(x)
    value = np.where(use, x, 0.0)
    with np.errstate(invalid="ignore", divide="ignore"):
        out = np.repeat((value.sum(1) / use.sum(1))[:, None], x.shape[1], axis=1)
        for g in np.unique(group[group >= 0]):
            mine = group == g
            n = use[:, mine].sum(1)
            mean = value[:, mine].sum(1) / n
            out[:, mine] = np.where((n >= least)[:, None], mean[:, None], out[:, mine])
    return out


def features(k: Known) -> dict[str, Array]:  # noqa: PLR0915
    """The 31 inputs before ranking, in the order of `FEATURES`."""
    ok, c = eligible(k), k.close

    def ret(n: int, skip: int = 0) -> Array:
        """Return over the n sessions that ended `skip` sessions ago, within the ticker's present life."""
        return np.where(k.age >= n + skip, back(c, skip) / back(c, n + skip) - 1, np.nan)

    def within(x: Array, n: int) -> Array:
        return np.where(k.age >= n * 3 // 4, x, np.nan)

    out: dict[str, Array] = {}
    with np.errstate(invalid="ignore", divide="ignore"):
        one = ret(1)
        out["ret_1"] = one
        for n in (5, 21, 63):
            out[f"ret_{n}"] = ret(n)
        out["mom_126_21"], out["mom_252_21"] = ret(105, 21), ret(231, 21)
        for n in (5, 21):
            group = group_means(out[f"ret_{n}"], ok, k.sector)
            out[f"ret_{n}_sector"] = out[f"ret_{n}"] - group
        out["sector_ret_21"] = np.where(k.sector >= 0, group, np.nan)
        night = np.where(k.age >= 1, np.log(k.open / back(c, 1)), np.nan)
        out["night_21"] = within(rolling(night, 21, "sum"), 21)
        out["day_21"] = within(rolling(np.log(c / k.open), 21, "sum"), 21)
        spread = k.high - k.low
        out["place_in_range"] = np.where(spread > 0, (c - k.low) / spread, np.nan)

        out["vol_21"] = within(rolling(one, 21, "std"), 21)
        market = np.where(np.isfinite(one), k.spy[:, None], np.nan)
        m1, m2 = rolling(market, 126, "mean"), rolling(market**2, 126, "mean")
        r1, r2 = rolling(one, 126, "mean"), rolling(one**2, 126, "mean")
        both = rolling(one * market, 126, "mean")
        variance = m2 - m1**2
        beta = (both - m1 * r1) / variance
        out["vol_own_126"] = within(np.sqrt(np.maximum(r2 - r1**2 - beta**2 * variance, 0)), 126)
        out["beta_126"] = within(beta, 126)
        out["range_21"] = within(rolling(spread / c, 21, "mean"), 21)
        out["max_day_21"] = within(rolling(one, 21, "max"), 21)

        d60 = rolling(k.dollars, 60, "mean")
        out["volume_1_60"] = k.dollars / d60
        out["volume_5_60"] = rolling(k.dollars, 5, "mean") / d60
        out["volume_21_126"] = within(rolling(k.dollars, 21, "mean") / rolling(k.dollars, 126, "mean"), 126)
        out["dollar_volume_60"] = d60
        out["impact_21"] = within(rolling(1e9 * np.abs(one) / k.dollars, 21, "mean"), 21)
        out["price"] = k.raw
        out["from_high_252"] = np.where(k.age >= 126, c / rolling(k.high, 252, "max") - 1, np.nan)
        out["from_low_252"] = np.where(k.age >= 126, c / rolling(k.low, 252, "min") - 1, np.nan)
        for name in ("from_high_252", "from_low_252"):  # a window that reaches into an earlier life
            out[name] = np.where((k.age < 252) & (k.age < np.arange(len(c))[:, None]), np.nan, out[name])

        rows = np.arange(len(c))[:, None]
        last = np.maximum.accumulate(np.where(k.results, rows, -1), axis=0)
        since = np.where(last >= 0, rows - last, np.nan)
        since = np.where((since <= 126) & (since <= k.age), since, np.nan)
        out["since_results"] = since
        everyone = np.where(ok, one, np.nan)
        some = np.isfinite(everyone).any(axis=1)
        middle = np.zeros(len(c))
        middle[some] = np.nanmean(everyone[some], axis=1)
        moved = np.take_along_axis(one - middle[:, None], np.maximum(last, 0), axis=0)
        out["results_move"] = np.where(since <= 63, moved, np.nan)
        # a year ago results came within the sessions that are now the next six
        year = np.zeros(c.shape)
        for n in range(1, 7):
            lag = 252 - n
            year += np.nan_to_num(back(k.results.astype(float), lag))
        out["results_due"] = (year > 0).astype(float)

        out["insider_value_21"] = rolling_sum(k.insider_value, 21) / d60
        out["insider_buys_63"] = rolling_sum(k.insider_buys, 63)
        past = []
        for y in (1, 2, 3):  # the 21 sessions that followed this date one, two and three years ago
            past.append(np.where(k.age >= 252 * y, back(c, 252 * y - 21) / back(c, 252 * y) - 1, np.nan))
        n = np.isfinite(past).sum(axis=0)
        out["same_month"] = np.where(n > 0, np.nansum(past, axis=0) / n, np.nan)
    assert set(out) == set(FEATURES)
    # rounded, so that equal values stay equal whatever constant factor adjusted the prices
    return {name: np.round(out[name], 9) for name in FEATURES}


def rolling_sum(x: Array, n: int) -> Array:
    return np.asarray(pd.DataFrame(x).rolling(n, min_periods=1).sum().to_numpy())


def ranked(x: Array, ok: Array) -> Array:
    """Rank among the day's eligible stocks, from -0.5 to 0.5; 0 (the middle) when unknown."""
    r = pd.DataFrame(np.where(ok & np.isfinite(x), x, np.nan)).rank(axis=1, pct=True).to_numpy()
    n = np.isfinite(r).sum(axis=1)[:, None]
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.asarray(np.nan_to_num(r - (n + 1) / (2 * n)))


# ---------------------------------------------------------------- what comes after
@dataclass(frozen=True)
class Panel:
    """What the study needs. `x`, `y`: one row for each eligible stock and session, `at` its (row, column)."""

    days: list[date]
    symbols: list[str]
    x: Array
    y: Array  # return from the next close to the close five sessions later, less the day's mean; NaN: unknown
    at: Array
    returns: Array  # a holder's return from the close before, endings included (0 when nothing traded)
    with_breaks: Array  # the same as `returns`, but the days of a break count as stored
    harsh: Array  # the same as `returns`, but with unexplained endings at -60%
    jumps: Array  # a move that looks like a split, though many are real news
    traded: Array  # has a close
    gone: Array  # the series has ended and was settled
    spread: Array  # cost a side of a small order, as a fraction, from what is known at the close
    spy: Array
    bonds: Array


def settled(close: Array, last: Iterable[tuple[int, int, float]]) -> tuple[Array, Array]:
    """Closes with a halted stock at its last price and an ended one at what its holders got; and where a
    series has ended. `last`: (row, column, loss) of each ending."""
    out = pd.DataFrame(close).ffill(limit=HALT).to_numpy(copy=True)
    gone = np.zeros(close.shape, dtype=bool)
    for i, j, loss in last:
        after = slice(i + 1, i + 2 + HALT)
        out[after, j] = close[i, j] * (1 - loss)
        gone[after, j] = True
    return out, gone


def changes(price: Array) -> Array:
    out = np.zeros(price.shape)
    with np.errstate(invalid="ignore", divide="ignore"):
        out[1:] = np.nan_to_num(price[1:] / price[:-1] - 1, posinf=0.0)
    return out


def labels(returns: Array, traded: Array, ok: Array, hidden: Array) -> Array:
    """Return from the close of t + 1 to that of t + 1 + HOLD less the mean of the day's stocks. Bought only
    if the stock trades at t + 1. `hidden`: returns that are wrong in the data: no label."""
    n = len(returns)
    logs = np.log1p(np.maximum(returns, -0.9999))
    growth = np.vstack([np.zeros(returns.shape[1]), np.cumsum(logs, axis=0)])
    bad = np.vstack([np.zeros(returns.shape[1]), np.cumsum(hidden, axis=0)])
    out = np.full(returns.shape, np.nan)
    for t in range(n - 1 - HOLD):
        a, b = t + 2, t + 2 + HOLD  # rows t + 2 ... t + 1 + HOLD
        good = ok[t] & traded[t + 1] & (bad[b] == bad[a])
        if good.any():
            r = np.expm1(growth[b, good] - growth[a, good])
            out[t, good] = r - r.mean()
    return out


# ---------------------------------------------------------------- models
def refits(first: int, end: int) -> list[tuple[int, int, int]]:
    """(last training row, first and last row predicted): the label of row t ends at t + 1 + HOLD, which must
    lie EMBARGO sessions before the first prediction."""
    return [
        (a - 1 - HOLD - EMBARGO, a, min(a + REFIT, end) - 1) for a in range(first, end, REFIT)
    ]  # fmt: skip


def clipped(y: Array, row: Array) -> Array:
    """Labels limited to the day's 1st and 99th percentile."""
    by = pd.Series(y).groupby(row)
    low, high = by.transform("quantile", LABEL_CLIP), by.transform("quantile", 1 - LABEL_CLIP)
    return np.asarray(np.clip(y, low, high))


Fit = Callable[[Array, Array], Callable[[Array], Array]]


def ridge(x: Array, y: Array) -> Callable[[Array], Array]:
    x = x.astype(float)
    mean, level = x.mean(axis=0), y.mean()
    z = x - mean
    w = np.linalg.solve(z.T @ z / len(z) + RIDGE * np.eye(x.shape[1]), z.T @ (y - level) / len(z))
    return lambda new: np.asarray((new - mean) @ w + level)


def trees(x: Array, y: Array) -> Callable[[Array], Array]:
    model = lgb.LGBMRegressor(**TREES, random_state=SEED, deterministic=True, force_row_wise=True,
                              n_jobs=THREADS, verbose=-1)  # fmt: skip
    model.fit(x, y)
    return lambda new: np.asarray(model.booster_.predict(new, num_threads=THREADS))


def predict(p: Panel, fit: Fit, first: int, shuffle: int | None = None) -> Array:
    """Predictions by session and symbol, NaN where a stock isn't eligible. Each model has only seen labels
    that were over before its first prediction. `shuffle`: a seed; labels are mixed within each day."""
    row, y = p.at[:, 0], p.y
    if shuffle is not None:
        y = y.copy()
        rng = np.random.default_rng(shuffle)
        edges = np.flatnonzero(np.r_[True, row[1:] != row[:-1], True])
        for a, b in itertools.pairwise(edges):
            y[a:b] = rng.permutation(y[a:b])
    out = np.full(p.returns.shape, np.nan)
    for last, a, b in refits(first, len(p.days)):
        train = (row <= last) & np.isfinite(y)
        model = fit(p.x[train], clipped(y[train], row[train]))
        test = (row >= a) & (row <= b)
        out[row[test], p.at[test, 1]] = model(p.x[test])
    return out


# ---------------------------------------------------------------- books
@dataclass
class Book:
    """Daily results of one book. `cost`: of the day's trades at 1x; `limit_cost`: what selling and buying
    back every kept name would add; `weights`: (row, columns, share of the account) at each fill."""

    gross: Array
    cost: Array
    limit_cost: Array
    replaced: list[int]
    weights: list[tuple[int, Array, Array]]


# keeps: (decision, columns held) -> which stay; buys: (decision, columns that stay, how many) -> columns
Keeps = Callable[[int, Array, int], Array]
Buys = Callable[[int, Array, int], Array]


def run_book(p: Panel, returns: Array, first: int, keeps: Keeps, buys: Buys) -> Book:
    """Decide at the close of row `first` and every HOLD sessions, trade at the next close."""
    n = len(p.days)
    book = Book(np.zeros(n), np.zeros(n), np.zeros(n), [], [])
    held, value, cash = np.array([], dtype=int), np.array([]), 1.0
    for number, i in enumerate(range(first, n - 1, HOLD)):
        f = i + 1
        total = cash + value.sum()
        gone, stuck = p.gone[f, held], ~p.traded[f, held] & ~p.gone[f, held]
        stay = (keeps(i, held, number) | stuck) & ~gone
        sold = ~stay & ~gone
        cash += value[~stay].sum()
        cost = (value[sold] * p.spread[i, held[sold]]).sum() / total + sold.sum() * SALE_FEE / ACCOUNT
        limit = (2 * value[stay] * p.spread[i, held[stay]]).sum() / total + stay.sum() * SALE_FEE / ACCOUNT
        slots = NAMES - int(stay.sum())
        new = buys(i, held[stay], slots)
        book.replaced.append(slots)
        held, value = held[stay], value[stay]
        if slots:
            each = min(cash / slots, MAX_WEIGHT * total)
            new = new[p.traded[f, new]]  # no close, no purchase: the part stays in cash
            held, value = np.r_[held, new], np.r_[value, np.full(len(new), each)]
            cash -= each * len(new)
            cost += each * p.spread[i, new].sum() / total
        book.cost[f], book.limit_cost[f] = cost, limit
        book.weights.append((f, held, value / total))
        ahead = slice(f + 1, min(f + 1 + HOLD, n))
        path = value * np.cumprod(1 + returns[ahead][:, held], axis=0)
        worth = np.r_[total, cash + path.sum(axis=1)]
        book.gross[ahead] = worth[1:] / worth[:-1] - 1
        value = path[-1] if len(path) else value
    return book


def by_model(p: Panel, prediction: Array) -> tuple[Keeps, Buys]:
    place = pd.DataFrame(prediction).rank(axis=1, pct=True, ascending=False).to_numpy()
    score = prediction - 2 * p.spread  # what is left after buying and selling

    def keeps(i: int, held: Array, number: int) -> Array:
        return np.nan_to_num(place[i, held], nan=1.0) <= KEEP

    def buys(i: int, held: Array, slots: int) -> Array:
        s = np.where(np.isfinite(score[i]), score[i], -np.inf)
        s[held] = -np.inf
        best = np.argsort(-s, kind="stable")[:slots]
        return np.asarray(best[np.isfinite(s[best])])

    return keeps, buys


def at_random(prediction: Array, like: Book, rng: np.random.Generator) -> tuple[Keeps, Buys]:
    """Random stocks from the same list, as many replaced at each date as in the book `like`."""
    names = {}

    def keeps(i: int, held: Array, number: int) -> Array:
        good = np.flatnonzero(np.isfinite(prediction[i, held]))
        out = np.zeros(len(held), dtype=bool)
        out[rng.permutation(good)[: NAMES - like.replaced[number]]] = True
        return out

    def buys(i: int, held: Array, slots: int) -> Array:
        if i not in names:
            names[i] = np.flatnonzero(np.isfinite(prediction[i]))
        drawn = rng.choice(names[i], min(len(names[i]), slots + len(held)), replace=False)
        return np.asarray(drawn[~np.isin(drawn, held)][:slots])

    return keeps, buys


def basket(p: Panel, returns: Array, prediction: Array, first: int) -> tuple[Array, Array]:
    """The equal-weighted basket of all eligible stocks at the same dates and prices: gross returns and costs
    (the same spreads on what it trades, no cent fees: it holds hundreds of names)."""
    n = len(p.days)
    gross, cost = np.zeros(n), np.zeros(n)
    now = np.zeros(returns.shape[1])  # shares of the basket's value
    for i in range(first, n - 1, HOLD):
        f = i + 1
        want = np.isfinite(prediction[i]) & p.traded[f]
        target = want / max(want.sum(), 1)
        moved = np.where(p.gone[f], 0.0, np.abs(target - now))
        cost[f] = np.nansum(np.where(moved > 0, moved * np.nan_to_num(p.spread[i], nan=0.01), 0.0))
        ahead = slice(f + 1, min(f + 1 + HOLD, n))
        path = target * np.cumprod(1 + returns[ahead], axis=0)
        worth = np.r_[1.0, path.sum(axis=1)]
        gross[ahead] = worth[1:] / worth[:-1] - 1
        now = path[-1] / worth[-1] if len(path) else target
    return gross, cost


def five_books(p: Panel, returns: Array, prediction: Array, first: int, how: Any) -> list[Book]:
    """One book for each of the five start sessions; `how(k)` gives its rules."""
    return [run_book(p, returns, first + k, *how(k)) for k in range(HOLD)]


def average(books: list[Book], what: str) -> Array:
    return np.asarray(np.mean([getattr(b, what) for b in books], axis=0))


# ---------------------------------------------------------------- numbers
def t_value(gain: Array, rules: StudyBudgetConfig) -> float:
    """The registry's own test: Newey-West, the error widened by 10%."""
    how = {"lags": rules.lags, "full_events": rules.full_events, "error_factor": rules.error_factor}
    return float(gain_test(gain, len(gain), **how).t)


def t_against_spy(own: Array, spy: Array, bonds: Array, rules: StudyBudgetConfig) -> float:
    """As a main test against SPY: the gain, and the gain less its exposure to SPY and TLT; the worse one."""
    gain = own - spy
    return min(t_value(gain, rules), t_value(without_exposure(gain, spy, bonds), rules))


def information(prediction: Array, p: Panel) -> dict[str, float]:
    """Mean daily rank correlation of predictions and labels, and its t from every fifth session."""
    row, col = p.at[:, 0], p.at[:, 1]
    f = pd.DataFrame({"row": row, "a": prediction[row, col], "b": p.y}).dropna()
    r = f.groupby("row")[["a", "b"]].rank()
    daily = r.groupby(f["row"]).apply(lambda g: g["a"].corr(g["b"])).dropna()
    t = [d.mean() / d.std() * np.sqrt(len(d)) for d in (daily.iloc[k::HOLD] for k in range(HOLD))]
    return {"ic": float(daily.mean()), "ic_t": float(np.mean(t))}


def by_name(books: list[Book], returns: Array, base: Array) -> Array:
    """What each stock added beyond the basket, before costs, summed over the sample."""
    out = np.zeros(returns.shape[1])
    for b in books:
        for f, cols, w in b.weights:
            ahead = slice(f + 1, f + 1 + HOLD)
            r = returns[ahead][:, cols] - base[ahead][:, None]
            np.add.at(out, cols, (w * r).sum(axis=0) / len(books))
    return out


def worst_fall(r: Array) -> float:
    worth = np.cumprod(1 + r)
    return float((worth / np.maximum.accumulate(np.r_[1.0, worth])[1:] - 1).min())


def year_pct(r: Array) -> float:
    return float(100 * (np.prod(1 + r) ** (252 / len(r)) - 1))


@dataclass
class Result:
    rows: dict[str, dict[str, float]]
    daily: pd.DataFrame  # columns 1x, 2x, gross, basket, spy, and each other trial's 1x
    checks: dict[str, bool]
    extra: dict[str, Any]


def experiment(  # noqa: PLR0915
    p: Panel,
    first: int,
    rules: StudyBudgetConfig,
    shuffles: int = SHUFFLES,
    draws: int = RANDOM_BOOKS,
    say: Callable[[str], None] = print,
) -> Result:
    """Everything the entry declares, from the panel. `first`: row of the first prediction. The books are
    compared from the first session on which all five are invested."""
    start = first + HOLD + 1
    days = p.days[start:]
    spy, bonds = p.spy[start:], p.bonds[start:]

    def bases(returns: Array, prediction: Array) -> tuple[Array, Array]:
        parts = [basket(p, returns, prediction, first + k) for k in range(HOLD)]
        return np.mean([a for a, _ in parts], axis=0), np.mean([b for _, b in parts], axis=0)

    rows, books, series = {}, {}, {}
    prediction = {}
    for name, fit in ((MAIN, trees), (BASELINE, ridge)):
        prediction[name] = predict(p, fit, first)
        say(f"{name}: predictions done")
    base, base_cost = bases(p.returns, prediction[MAIN])
    base1, base2 = (base - base_cost)[start:], (base - 2 * base_cost)[start:]
    for name, z in prediction.items():
        books[name] = five_books(p, p.returns, z, first, lambda _, z=z: by_model(p, z))

    def describe(name: str, gross: Array, cost: Array, replaced: float) -> dict[str, float]:
        one, two = gross - cost, gross - 2 * cost
        series[name] = one
        edge = one - base1
        return {
            "gross_year": year_pct(gross), "net_year": year_pct(one), "net2_year": year_pct(two),
            "basket_year": year_pct(base1), "spy_year": year_pct(spy), "cost_year": 252e2 * cost.mean(),
            "replaced": replaced, "sharpe": sharpe_ratio(pd.Series(one), 252),
            "basket_sharpe": sharpe_ratio(pd.Series(base1), 252),
            "spy_sharpe": sharpe_ratio(pd.Series(spy), 252),
            "edge_day_bps": 1e4 * edge.mean(), "edge_t": t_value(edge, rules),
            "edge2_day_bps": 1e4 * (two - base2).mean(), "spy_day_bps": 1e4 * (one - spy).mean(),
            "spy2_day_bps": 1e4 * (two - spy).mean(), "spy_t": t_against_spy(one, spy, bonds, rules),
            "worst_fall": 100 * worst_fall(one), "worst_day": 100 * one.min(),
        }  # fmt: skip

    for name, five in books.items():
        gross, cost = average(five, "gross")[start:], average(five, "cost")[start:]
        turned = float(np.mean([np.mean(b.replaced[1:]) for b in five]))
        rows[name] = describe(name, gross, cost, turned) | information(prediction[name], p)
        single = [sharpe_ratio(pd.Series((b.gross - b.cost)[start:]), 252) for b in five]
        rows[name] |= {"single_sharpe_low": min(single), "single_sharpe_high": max(single)}
        if name == MAIN:
            main_gross, main_cost = gross, cost
            limited = cost + average(five, "limit_cost")[start:]
            rows[FORCED] = describe(FORCED, gross, limited, float(NAMES))
    say("books done")

    # luck: random stocks with the same number of changes, and models trained on mixed labels
    rng = np.random.default_rng(SEED)
    chance = []
    for _ in range(draws):
        five = five_books(
            p, p.returns, prediction[MAIN], first,
            lambda k: at_random(prediction[MAIN], books[MAIN][k], rng),
        )  # fmt: skip
        chance.append(float((average(five, "gross") - average(five, "cost"))[start:].mean()))
    say("random books done")
    mixed = []
    for s in range(shuffles):
        z = predict(p, trees, first, shuffle=SEED + 1 + s)
        five = five_books(p, p.returns, z, first, lambda _, z=z: by_model(p, z))
        mixed.append(float((average(five, "gross")[start:] - base[start:]).mean()))
        say(f"mixed labels {s + 1} of {shuffles} done")

    # wrong data: unexplained endings at -60%, split-like jumps left out, and both, which is what counts
    z = prediction[MAIN]
    hard = {}
    for name, returns in (
        ("harsh_endings", p.harsh),
        ("without_jumps", np.where(p.jumps, 0.0, p.returns)),
        ("both", np.where(p.jumps, 0.0, p.harsh)),
    ):
        five = five_books(p, returns, z, first, lambda _: by_model(p, z))
        hard_base, hard_cost = bases(returns, z)
        gain = average(five, "gross") - average(five, "cost") - hard_base + hard_cost
        hard[name] = 1e4 * float(gain[start:].mean())
    # information only: what the days of a break, set to zero everywhere else, would have added
    five = five_books(p, p.with_breaks, z, first, lambda _: by_model(p, z))
    broken_book = average(five, "gross")[start:] - main_gross
    broken_base = bases(p.with_breaks, z)[0][start:] - base[start:]

    one = main_gross - main_cost
    edge, half = one - base1, len(one) // 2
    years = np.array([d.year for d in days])
    left_out = {int(y): 1e4 * float(edge[years != y].mean()) for y in np.unique(years)}
    alone = {int(y): float(np.prod(1 + one[years == y]) - np.prod(1 + base1[years == y])) for y in left_out}
    added = by_name(books[MAIN], p.returns, base)
    order = np.argsort(-added)
    without = edge.sum() - added[order[:BEST_NAMES]].sum()
    ended = float(sum((w[p.gone[min(f + HOLD, len(p.days) - 1), c]]).size
                      for b in books[MAIN] for f, c, w in b.weights)) / HOLD  # fmt: skip
    m = rows[MAIN]
    checks = {
        "1_beats_basket": m["edge_t"] >= MIN_T,
        "2_beats_spy": m["spy_t"] >= MIN_T and m["sharpe"] > m["spy_sharpe"],
        "cost_stress": m["edge2_day_bps"] > 0 and m["spy2_day_bps"] > 0,
        "4_both_halves": edge[:half].mean() > 0 and edge[half:].mean() > 0,
        "5_without_any_year": min(left_out.values()) > 0,
        "6_random_books": one.mean() > np.percentile(chance, RANDOM_PERCENTILE),
        "7_mixed_labels": (main_gross - base[start:]).mean() > max(mixed),
        "8_without_best_names": without > 0,
        "9_wrong_data": hard["both"] > 0,
    }
    extra = {
        "edge_half_1_bps": 1e4 * edge[:half].mean(), "edge_half_2_bps": 1e4 * edge[half:].mean(),
        "edge_without_year_bps": left_out, "year_beyond_basket": alone,
        "random_day_bps": [1e4 * float(np.percentile(chance, q)) for q in (5, 50, 95)],
        "net_day_bps": 1e4 * one.mean(), "gross_edge_day_bps": 1e4 * (main_gross - base[start:]).mean(),
        "mixed_labels_gross_edge_bps": [1e4 * v for v in mixed], "wrong_data_edge_day_bps": hard,
        "break_days_would_add_pct": {"book": 100 * broken_book.sum(), "basket": 100 * broken_base.sum()},
        "best_names": {p.symbols[j]: 100 * added[j] for j in order[:10]},
        "worst_names": {p.symbols[j]: 100 * added[j] for j in order[::-1][:10]},
        "names_held": int((added != 0).sum()), "endings_held": ended,
        "edge_sum_pct": 100 * edge.sum(), "edge_sum_without_best_pct": 100 * without,
    }  # fmt: skip
    daily = pd.DataFrame(
        {"1x": one, "2x": main_gross - 2 * main_cost, "gross": main_gross, "basket": base1,
         "basket_gross": base[start:], "spy": spy, "bonds": bonds,
         **{k: v for k, v in series.items() if k != MAIN}}, index=pd.DatetimeIndex(days),
    )  # fmt: skip
    return Result(rows, daily, {k: bool(v) for k, v in checks.items()}, extra)


def verdict(checks: dict[str, bool]) -> str:
    if all(checks.values()):
        return "LEAD: worth one main test on the reserved half in 2027"
    return "CLOSED: " + ", ".join(k for k, v in checks.items() if not v)


# ---------------------------------------------------------------- the open half, and nothing but it
def refuse_reserved(symbols: Iterable[str], half: OpenHalf) -> list[str]:
    names = sorted(set(symbols))
    closed = [s for s in names if half.company(s)[1]]
    if closed:
        raise SystemExit(f"refused: {len(closed)} tickers belong to reserved companies")
    return names


def open_ciks(half: OpenHalf, symbols: list[str]) -> pd.DataFrame:
    """Ticker, company number and the days on which they belong together, for open companies only."""
    t = pd.read_parquet(FILINGS / "tickers.parquet", columns=["ticker", "cik", "valid_from", "valid_to"])
    t = t[t["ticker"].isin(symbols)]
    return t[[half.window_of_cik(str(c)) == ALWAYS for c in t["cik"]]].rename(columns={"ticker": "symbol"})


def valid_on(e: pd.DataFrame, day: pd.Series) -> pd.DataFrame:
    since, until = e["valid_from"].astype("string"), e["valid_to"].astype("string")
    keep = (since.isna() | (since <= day)).to_numpy() & (until.isna() | (until >= day)).to_numpy()
    return e[keep]


def sectors(names: pd.DataFrame, symbols: list[str]) -> Array:
    """First two digits of the SEC's industry code. It is today's code: a company that changed its business is
    filed under the new one in all years."""
    code = {}
    files: dict[str, list[Path]] = {}
    for f in sorted((FILINGS / "evidence/submissions").glob("CIK*.gz")):
        files.setdefault(f.name[3:13], []).append(f)
    for symbol, cik in zip(names["symbol"], names["cik"].astype(str).str.zfill(10), strict=True):
        for f in files.get(cik, []):
            with gzip.open(f, "rt", encoding="utf-8") as stream:
                found = re.search(r'"sic":\s*"(\d{3,4})"', stream.read(4000))
            if found:
                code[symbol] = int(found[1].zfill(4)[:2])
                break
    return np.array([code.get(s, -1) for s in symbols])


def flags(e: pd.DataFrame, rows: Array, symbols: list[str], shape: tuple[int, int],
          value: Array | None = None) -> Array:  # fmt: skip
    """Sum of `value` (or 1) by session and symbol; events outside the sample's sessions are dropped."""
    out = np.zeros(shape)
    column = e["symbol"].map({s: j for j, s in enumerate(symbols)})
    ok = column.notna().to_numpy() & (rows > 0) & (rows < shape[0])
    what = np.ones(len(e)) if value is None else value
    np.add.at(out, (rows[ok], column[ok].astype(int).to_numpy()), what[ok])
    return out


@dataclass(frozen=True)
class Source:
    """The stored tables of the open companies."""

    days: list[date]
    symbols: list[str]
    bars: pd.DataFrame
    actions: pd.DataFrame
    endings: pd.DataFrame
    jumps: pd.DataFrame
    fixed: dict[str, Array]  # the parts of Known that need no price
    spy: Array
    bonds: Array


def wide(x: pd.Series, days: list[date], symbols: list[str]) -> Array:
    w = x.unstack("symbol")
    w.index = pd.DatetimeIndex(w.index).tz_convert(NY).date
    return np.asarray(w.reindex(index=days, columns=symbols).astype("float64").to_numpy())


def known_from(s: Source, as_of: date) -> Known:
    """Prices as they could be adjusted on `as_of`, and everything else."""
    bars = s.bars
    raw = pd.DataFrame(wide(bars["close"], s.days, s.symbols), index=s.days, columns=s.symbols)
    mine = dict(list(s.actions.groupby("symbol")))
    factors = {
        k: adjustment_factors(a, raw[k].dropna(), as_of) for k, a in mine.items() if raw[k].notna().any()
    }
    fair = apply_factors(bars, factors)
    price = {c: wide(fair[c], s.days, s.symbols) for c in ("open", "high", "low", "close")}
    return Known(**price, raw=raw.to_numpy(), dollars=wide(bars["close"] * bars["volume"], s.days, s.symbols),
                 spy=s.spy, **s.fixed)  # fmt: skip


def read_source() -> Source:  # noqa: PLR0915
    system = load_system_config()
    if research_cutoff(date.today(), system.evaluator.research_cutoff_months) < END:
        raise SystemExit("the sample ends after the research cutoff")
    half = OpenHalf.load()
    root = system.data.root
    ctx = service.open_data(system, None, offline=True)
    try:
        lists = []
        for band in ("mid", "small"):
            rel = f"{BROAD}/{band}.parquet"
            lists.append(half.members(rel, pd.read_parquet(root / rel)))
        member_table = pd.concat(lists)
        member_table = member_table[member_table["effective_date"] <= END]
        symbols = refuse_reserved(member_table["symbol"], half)
        days = ctx.calendar.sessions(FIRST_BAR, END)
        shape = (len(days), len(symbols))
        bound = service.bind_universe(ctx, "us_broad:small")
        parts = []
        for k in range(0, len(symbols), 400):
            b = ctx.cache.get_bars(symbols[k : k + 400], days[0], END, Timeframe.DAY1, feed=Feed.SIP,
                                   offline=True)  # fmt: skip
            parts.append(b.loc[b["volume"] > 0, ["open", "high", "low", "close", "vwap", "volume"]])
        bars = pd.concat(parts)
        refuse_reserved(bars.index.get_level_values("symbol").unique(), half)
        actions = bound.actions.read(symbols)
        actions = actions[actions["ex_date"] <= END]
        endings = service.load_endings(bound)
        assert endings is not None
        endings = endings[endings["symbol"].isin(symbols) & (endings["last_session"] < END)]
        rules = system.study_budget
        spy = bond_returns(ctx, rules.model_copy(update={"bonds": rules.market}), days[0], END).to_numpy(
            float
        )
        bonds = bond_returns(ctx, rules, days[0], END).to_numpy(float)
        calendar = ctx.calendar
    finally:
        ctx.close()
    place = {s: j for j, s in enumerate(symbols)}
    row = {d: i for i, d in enumerate(days)}

    member = np.zeros(shape, dtype=bool)
    starts = sorted(set(member_table["effective_date"]))
    ends = [*(np.searchsorted(days, d) for d in starts[1:]), len(days)]
    for d, b in zip(starts, ends, strict=True):
        names = member_table.loc[member_table["effective_date"] == d, "symbol"].map(place).to_numpy()
        member[np.searchsorted(days, d) : b, names] = True
    member[: np.searchsorted(days, LISTS_START)] = False

    lives = pd.read_parquet(root / BROAD / "lives.parquet", columns=["symbol", "start"])
    age = np.zeros(shape)
    age[:] = np.arange(len(days))[:, None]
    lives = lives[lives["symbol"].isin(symbols)].sort_values("start")
    for s, began in zip(lives["symbol"], lives["start"], strict=True):
        i = int(np.searchsorted(days, began))
        if i:
            age[i:, place[s]] = np.arange(len(days) - i)

    spun = actions[(actions["kind"] == "spinoff") & actions["ex_date"].isin(row)]
    breaks = np.zeros(shape, dtype=bool)
    breaks[spun["ex_date"].map(row), spun["symbol"].map(place)] = True
    for symbol, when in BREAKS.items():
        if symbol in place:
            breaks[[row[date.fromisoformat(d)] for d in when], place[symbol]] = True

    # what was filed up to 15 minutes before the close belongs to that session, the rest to the next
    limits = pd.DatetimeIndex([pd.Timestamp(calendar.open_close(d)[1]) for d in days]).tz_convert("UTC")
    limits = limits - pd.Timedelta(minutes=15)
    names = open_ciks(half, symbols)
    f = pd.read_parquet(FILINGS / "filings.parquet", columns=["cik", "form", "filing_date", "available_at"])
    f = f[(f["form"] == "8-K") & f["cik"].isin(set(names["cik"]))].merge(names, on="cik")
    f = valid_on(f, f["filing_date"].astype("string"))
    results = (
        flags(f, np.asarray(limits.searchsorted(pd.DatetimeIndex(f["available_at"]))), symbols, shape) > 0
    )

    insiders = load("insiders", HELPERS[1])
    q = insiders.purchases(MarketCalendar())
    q = q[q["symbol"].isin(symbols)]
    q = q[[half.window_of_cik(str(c)) == ALWAYS for c in q["issuer_cik"]]]
    at = q["session"].map(row).to_numpy()
    value = flags(q, at, symbols, shape, q["value"].to_numpy(float))
    people = ~q.duplicated(["symbol", "session", "insider_cik"])
    buys = flags(q[people], at[people.to_numpy()], symbols, shape)

    jumps = pd.read_parquet(root / BROAD / "jumps.parquet")
    jumps = jumps[jumps["symbol"].isin(symbols) & jumps["day"].isin(row)]
    fixed = {"age": age, "member": member, "breaks": breaks, "results": results, "insider_value": value,
             "insider_buys": buys, "sector": sectors(names, symbols)}  # fmt: skip
    return Source(days, symbols, bars, actions, endings, jumps, fixed, spy, bonds)


def spreads(volume: Array, price: Array, table: TieredCosts, order: float) -> Array:
    """Cost a side of a small market order shortly before the close: half-spread and impact, as a fraction."""
    assert table.time_of_day is not None
    (part,) = [b for b in table.time_of_day if b.before_close == COST_BUCKET]
    floors = np.array([t.min_dollar_volume for t in table.tiers])
    tier = np.argmax(np.nan_to_num(volume)[..., None] >= floors, axis=-1)
    column = np.argmax(np.nan_to_num(price)[..., None] >= np.array(table.price_floors), axis=-1)
    half = np.array(part.half_spread_bps, dtype=float)[tier, column]
    impact = np.array([t.impact_bps for t in table.tiers])[tier]
    size = np.sqrt(100 * order / np.maximum(np.nan_to_num(volume), 1.0))
    return np.asarray((half + impact * size) / 1e4)


def make_panel(k: Known, days: list[date], symbols: list[str], last: list[tuple[int, int, float]],
               harsher: list[tuple[int, int, float]], jumps: Array, bonds: Array,
               table: TieredCosts) -> Panel:  # fmt: skip
    """`last`, `harsher`: endings with their losses; `jumps`: moves that might be missing splits."""
    ok = eligible(k)
    row, col = np.nonzero(ok)
    x = np.empty((len(row), len(FEATURES)), dtype=np.float32)
    for n, v in enumerate(features_cache(k).values()):
        x[:, n] = ranked(v, ok)[row, col]
    price, gone = settled(k.close, last)
    stored = changes(price)
    returns = np.where(k.breaks, 0.0, stored)
    hard = np.where(k.breaks, 0.0, changes(settled(k.close, harsher)[0]))
    traded = np.isfinite(k.raw)
    y = labels(returns, traded, ok, k.breaks)[row, col]
    volume, raw = rolling(k.dollars, 60, "mean"), pd.DataFrame(k.raw).ffill(limit=HALT).to_numpy()
    cost = spreads(volume, raw, table, ACCOUNT / NAMES)
    return Panel(days, symbols, x, y, np.column_stack([row, col]), returns, stored, hard, jumps, traded, gone,
                 cost, k.spy, bonds)  # fmt: skip


def day_of(k: Known, t: int) -> tuple[Array, dict[str, Array]]:
    """The eligible stocks and the ranked inputs of session t."""
    ok = eligible(k)[t : t + 1]
    return ok, {name: ranked(v[t : t + 1], ok) for name, v in features_cache(k).items()}


def same_when_cut(full: tuple[Array, dict[str, Array]], cut: Known) -> list[str]:
    """Inputs of a session that change when nothing later is there. `full`: `day_of` that session with all
    data; `cut`: what was known at its close."""
    ok, inputs = full
    now, short = day_of(cut, len(cut.close) - 1)
    bad = [] if (now == ok).all() else ["eligible"]
    near = 2.5 / max(ok.sum(), 1)  # rounding may swap two neighbours
    return bad + [name for name in FEATURES if not np.allclose(inputs[name], short[name], atol=near)]


def script_hash() -> str:
    """Of this script and the helpers; line ends don't count."""
    files = [Path(__file__), *(Path(__file__).with_name(h) for h in HELPERS)]
    return hashlib.sha256(b"".join(f.read_bytes().replace(b"\r\n", b"\n") for f in files)).hexdigest()


def panel_hash(p: Panel) -> str:
    h = hashlib.sha256("|".join([*map(str, p.days), *p.symbols]).encode())
    for v in (
        p.x,
        p.y,
        p.at,
        p.returns,
        p.with_breaks,
        p.harsh,
        p.jumps,
        p.traded,
        p.gone,
        p.spread,
        p.spy,
        p.bonds,
    ):
        h.update(np.ascontiguousarray(v).tobytes())
    return h.hexdigest()


def build(folder: Path) -> None:
    began, code, commit = time.time(), script_hash(), proven()
    s = read_source()
    print(f"{len(s.symbols)} open tickers, {len(s.days)} sessions, read in {time.time() - began:.0f} s")
    k = known_from(s, END)
    place, row = {v: j for j, v in enumerate(s.symbols)}, {d: i for i, d in enumerate(s.days)}
    last, harsher = [], []
    for symbol, d, loss in s.endings[["symbol", "last_session", "loss"]].itertuples(index=False):
        if d in row and np.isfinite(k.close[row[d], place[symbol]]):
            last.append((row[d], place[symbol], loss))
            harsher.append((row[d], place[symbol], HARSH_LOSS if loss == 0.30 else loss))
    if halts := long_halts(np.isfinite(k.raw), eligible(k), {(i, j) for i, j, _ in last}):
        raise SystemExit("reopened after a long halt without a settlement, the return would be lost: "
                         + ", ".join(f"{s.symbols[j]} {s.days[i]}" for i, j in halts))  # fmt: skip
    print(f"no stock that could be held reopened after more than {HALT} sessions without being settled")
    split_like = s.jumps[s.jumps["split_like"]]
    jumps = np.zeros(k.close.shape, dtype=bool)
    jumps[split_like["day"].map(row), split_like["symbol"].map(place)] = True
    p = make_panel(k, s.days, s.symbols, last, harsher, jumps, s.bonds,
                   load_config(COST_FILE, TieredCosts))  # fmt: skip

    quality(p, k, s)
    # lookahead: the same inputs from prices, actions and events up to the day only
    first = row[TEST_START]
    full = {t: day_of(k, t) for t in (first - 200, first + 700, first + 1500)}
    del k
    _CACHE.clear()
    for t, one in full.items():
        if bad := same_when_cut(one, known_from(s, s.days[t]).until(t)):
            raise SystemExit(f"lookahead on {s.days[t]}: {bad}")
    print("no input changes when the future is removed:", *(s.days[t] for t in full))
    folder.mkdir(parents=True, exist_ok=True)
    np.savez(folder / "panel.npz", x=p.x, y=p.y, at=p.at, returns=p.returns,
             with_breaks=p.with_breaks, harsh=p.harsh, jumps=p.jumps, traded=p.traded,
             gone=p.gone, spread=p.spread, spy=p.spy, bonds=p.bonds, symbols=np.array(p.symbols),
             days=np.array([d.isoformat() for d in p.days]))  # fmt: skip
    meta = {
        "script": code,
        "commit": commit,
        "panel": panel_hash(p),
        "rows": len(p.y),
        "tickers": len(p.symbols),
    }
    (folder / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    print(meta, f"\nbuilt in {time.time() - began:.0f} s")


def long_halts(traded: Array, ok: Array, ended: set[tuple[int, int]]) -> list[tuple[int, int]]:
    """(row, column) of the last trade before more than HALT sessions without one, if a book could hold the
    stock then and the gap isn't a settled ending. `settled` keeps a price for HALT sessions only."""
    out = []
    for j in range(traded.shape[1]):
        rows = np.flatnonzero(traded[:, j])
        for i in rows[:-1][np.diff(rows) > HALT + 1]:
            if ok[max(i - 2 * HOLD - 1, 0) : i + 1, j].any() and (int(i), j) not in ended:
                out.append((int(i), j))
    return out


def quality(p: Panel, k: Known, s: Source) -> None:
    """Counts, coverage and extreme returns. Nothing here puts an input next to a return."""
    ok = eligible(k)
    year = np.array([d.year for d in p.days])
    use = ok.any(axis=1)
    volume = rolling(k.dollars, 60, "mean")
    table = {}
    for y in np.unique(year[use]):
        a = ok & (use & (year == y))[:, None]
        n = (use & (year == y)).sum()
        table[int(y)] = {
            "stocks_a_day": a.sum() / n, "volume_10_25m": (a & (volume < 25e6)).sum() / a.sum(),
            "round_trip_bps": 2e4 * p.spread[a].mean(), "with_results": np.isfinite(
                np.where(a, features_cache(k)["since_results"], np.nan)).sum() / a.sum(),
            "with_insider_buy": (a & (features_cache(k)["insider_buys_63"] > 0)).sum() / a.sum(),
            "with_sector": (a & (k.sector >= 0)[None, :]).sum() / a.sum(),
        }  # fmt: skip
    print("\nby year\n", pd.DataFrame(table).T.round(3).to_string())
    missing = {n: 1 - np.isfinite(v[ok]).mean() for n, v in features_cache(k).items()}
    print("\ninputs unknown, share of rows\n", pd.Series(missing).loc[lambda v: v > 0].round(3).to_string())
    held = np.zeros(ok.shape, dtype=bool)  # sessions on which a book could hold the stock
    for n in range(2, 2 + 2 * HOLD):
        held[n:] |= ok[:-n]
    r = np.where(held, p.returns, 0.0)
    print(f"\nlabels: {np.isfinite(p.y).sum()} of {len(p.y)} rows; missing in the last {HOLD + 1} sessions, "
          f"without a trade at the next close, or across a break")  # fmt: skip
    print("daily moves while a stock could be held:", {
        f"over {int(100 * v)}%": int((np.abs(r) > v).sum()) for v in (0.25, 0.5, 1.0)})  # fmt: skip
    print("breaks while a stock could be held:", int((held & k.breaks).sum()))
    explained = {(a, d) for a, d in zip(s.actions["symbol"], s.actions["ex_date"], strict=True)}
    rows = []
    for i, j in np.argwhere(np.abs(r) > 0.5):
        rows.append((p.symbols[j], p.days[i], round(float(r[i, j]), 3), bool(p.gone[i, j]),
                     (p.symbols[j], p.days[i]) in explained, bool(p.jumps[i, j]),
                     round(float(k.dollars[i, j] / volume[i - 1, j]), 1)))  # fmt: skip
    x = pd.DataFrame(rows, columns=["symbol", "day", "return", "ending", "action", "split_like", "volume_x"])
    x = x.sort_values("return")
    print("\nmoves over 50%\n", x.to_string(index=False) if len(x) < 60 else pd.concat(
        [x.head(30), x.tail(30)]).to_string(index=False))  # fmt: skip
    quiet = x[~x["ending"] & (x["volume_x"] < 3)]
    print(f"\nof {len(x)} such moves, {len(quiet)} on less than three times the usual volume (errors?)\n",
          quiet.to_string(index=False))  # fmt: skip
    ends = s.endings.copy()
    place, row = {v: j for j, v in enumerate(s.symbols)}, {d: i for i, d in enumerate(s.days)}
    near = [
        d in row and held[row[d], place[a]] for a, d in zip(ends["symbol"], ends["last_session"], strict=True)
    ]
    print("\nendings while a stock could be held\n",
          ends[near].groupby(["cause", "loss"]).size().to_string())  # fmt: skip


_CACHE: list[tuple[Known, dict[str, Array]]] = []  # the last one only


def features_cache(k: Known) -> dict[str, Array]:
    if not _CACHE or _CACHE[0][0] is not k:
        _CACHE.clear()
        _CACHE.append((k, features(k)))
    return _CACHE[0][1]


def load_panel(folder: Path) -> tuple[Panel, dict[str, Any]]:
    if not (folder / "meta.json").exists():
        raise SystemExit("nothing built yet: run `build`")
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    if meta["script"] != script_hash():
        raise SystemExit("the panel was built by another version of this script: run `build` again")
    with np.load(folder / "panel.npz") as z:
        v = {name: z[name] for name in z.files}
    p = Panel(days=[date.fromisoformat(d) for d in v.pop("days")], symbols=[str(q) for q in v.pop("symbols")],
              **v)  # fmt: skip
    if panel_hash(p) != meta["panel"]:
        raise SystemExit("the panel was changed after it was built")
    refuse_reserved(p.symbols, OpenHalf.load())
    return p, meta


# ---------------------------------------------------------------- the one run
def gate() -> ModuleType:
    """The proof of an earlier study: committed files on the host, compared by hash in the container."""
    g = load("gate", HELPERS[2])
    g.ENTRY, g.SCRIPT, g.CONFIGS = ENTRY, SCRIPT, {}
    g.PROOF = Path("experiments/ml_small_caps_proof.json")
    return g


def proven() -> str:
    """The commit whose code, configs and cost table are the ones in use; "" if that isn't shown. `build` then
    still works, for checking data, but `study` refuses its panel."""
    try:
        return str(gate().proven_commit())
    except SystemExit as why:
        print(f"NOT PROVEN, `study` will refuse this panel: {why}")
        return ""


def prove(experiments: Path) -> None:
    """Reads the checkout in the working directory; the proof goes to `experiments`."""
    folder = SCRIPT.parent.as_posix()
    names = [f"{folder}/{h}" for h in HELPERS]
    changed = subprocess.run(["git", "status", "--porcelain", "--", *names], check=True, capture_output=True,
                             text=True).stdout.strip()  # fmt: skip
    if changed:
        raise SystemExit(f"commit these first:\n{changed}")
    g = gate()
    g.PROOF = experiments / g.PROOF.name
    g.prove()
    print("proof:", g.PROOF.resolve())


def study() -> None:
    if not in_container():
        raise SystemExit("the registry is open in the containers: run this in one (see the entry)")
    commit = gate().proven_commit()
    if (FOLDER / "ran.txt").exists():
        raise SystemExit("this study has already run: see `report`")
    p, meta = load_panel(FOLDER)
    if meta["commit"] != commit:
        raise SystemExit("the panel wasn't built from the proven commit: run `build` again")
    began = time.time()
    # from here on the study counts as run
    (FOLDER / "ran.txt").write_text(f"started {pd.Timestamp.now(tz='UTC')}, {commit}\n", encoding="utf-8")
    result = experiment(p, p.days.index(TEST_START), load_system_config().study_budget,
                        say=lambda s: print(f"{time.time() - began:.0f} s: {s}", flush=True))  # fmt: skip
    save(result, meta, commit, FOLDER)  # before the registry is touched: a locked one loses nothing
    try:
        finish(FOLDER)
    finally:
        report()


def run_config(meta: dict[str, Any]) -> dict[str, Any]:
    return {"journal": ENTRY.stem, **meta, "features": FEATURES, "trees": TREES, "ridge": RIDGE,
            "names": NAMES, "keep": KEEP, "hold": HOLD, "refit": REFIT, "embargo": EMBARGO,
            "min_price": MIN_PRICE, "min_volume": MIN_VOLUME, "cost_file": COST_FILE.as_posix(),
            "cost_bucket": COST_BUCKET, "sale_fee": SALE_FEE, "account": ACCOUNT, "min_t": MIN_T,
            "seed": SEED}  # fmt: skip


def write(path: Path, content: dict[str, Any]) -> None:
    part = path.with_suffix(".tmp")
    part.write_text(json.dumps(content, indent=1, default=float), encoding="utf-8")
    part.replace(path)


def save(result: Result, meta: dict[str, Any], commit: str, folder: Path) -> None:
    """Everything the registration needs, with the run's id: a repeated one logs no trial twice."""
    config = run_config(meta)
    digest = hashlib.sha256(json.dumps(config, sort_keys=True, default=str).encode()).hexdigest()
    result.daily.to_parquet(folder / "daily.parquet")
    write(folder / "result.json", {
        "run_id": new_run_id(digest), "registered": False, "commit": commit, "config": config,
        "verdict": verdict(result.checks), "rows": result.rows, "checks": result.checks,
        "extra": result.extra,
    })  # fmt: skip


def finish(folder: Path, made_up: Path | None = None) -> None:
    """Three trials and one run in the experiment registry, from the stored result; what is there already is
    skipped. `made_up`: the folder of another registry, for `check`."""
    r = json.loads((folder / "result.json").read_text(encoding="utf-8"))
    daily = pd.read_parquet(folder / "daily.parquet")
    system, options = load_system_config(), load("first", HELPERS[0])
    if made_up is not None:
        paths = {"registry": made_up / "registry.db", "runs_dir": made_up / "runs"}
        system = system.model_copy(update={"research": system.research.model_copy(update=paths)})
    options.load_system_config = lambda: system
    options.git_commit = lambda: r["commit"]  # the image has no git
    others = {name: daily[name] for name in (BASELINE, FORCED)}
    for attempt in range(1, ATTEMPTS + 1):
        try:
            if not in_registry(Registry(system.research.registry), r["run_id"]):
                options.register(MAIN, "model:ml_small_caps", r["config"], {"rows": r["rows"], **r["extra"]},
                                 r["checks"], daily, others, {}, daily, r["run_id"])  # fmt: skip
            break
        except sqlite3.OperationalError as error:
            print(f"registry: {error} (attempt {attempt} of {ATTEMPTS})", flush=True)
            if attempt == ATTEMPTS:
                raise
            time.sleep(PAUSE)
    write(folder / "result.json", {**r, "registered": True})


def in_registry(registry: Registry, run_id: str) -> bool:
    """Is the run there? It is recorded last, after its trials."""
    runs = registry.runs()
    return not runs.empty and run_id in set(runs["run_id"])


def register() -> None:
    if not in_container():
        raise SystemExit("the registry is open in the containers: run this in one (see the entry)")
    if not (FOLDER / "result.json").exists():
        raise SystemExit("no result to register")
    finish(FOLDER)
    report()


def report() -> None:
    path = FOLDER / "result.json"
    if not path.exists():
        started = (FOLDER / "ran.txt").exists()
        raise SystemExit("the study was started but has no result" if started else "no result yet")
    r = json.loads(path.read_text(encoding="utf-8"))
    print(pd.DataFrame(r["rows"]).round(2).to_string())
    print(json.dumps(r["extra"], indent=1))
    for name, good in r["checks"].items():
        print(f"{'holds' if good else 'FAILS':6} {name}")
    print(f"run {r['run_id']}: {r['verdict']}")
    if not r["registered"]:
        print("\n" + "!" * 80 + "\nNOT FULLY IN THE REGISTRY: run `register` in the container before "
              "anything is written about this result.\n" + "!" * 80)  # fmt: skip


# ---------------------------------------------------------------- checks on made-up data
def made_up(signal: float, seed: int, sessions: int = 1500, names: int = 150) -> tuple[Known, Array]:
    """Prices with, or without, a pull back towards the group after a week's move (as `ret_5` sees it)."""
    rng = np.random.default_rng(seed)
    market = rng.normal(3e-4, 0.01, sessions)
    r = np.zeros((sessions, names))
    noise = rng.normal(0, 0.02, r.shape)
    for t in range(sessions):
        week = r[max(t - 6, 0) : max(t - 1, 0)].sum(axis=0)  # known at t - 2: the trade comes a day later
        z = (week - week.mean()) / (week.std() + 1e-9)
        r[t] = market[t] + noise[t] - signal * z
    close = 50 * np.exp(np.cumsum(r - 2e-4, axis=0))
    gap = np.exp(rng.normal(0, 0.005, r.shape))
    open_ = np.vstack([close[:1], close[:-1]]) * gap
    high, low = np.maximum(open_, close) * 1.004, np.minimum(open_, close) * 0.996
    shape = r.shape
    k = Known(
        open=open_, high=high, low=low, close=close, raw=np.full(shape, 50.0),
        dollars=np.exp(rng.normal(18.0, 0.4, shape)), age=np.repeat(np.arange(sessions)[:, None], names, 1),
        member=np.ones(shape, dtype=bool), breaks=np.zeros(shape, dtype=bool),
        results=np.repeat((np.arange(sessions) % 63 == 5)[:, None], names, 1),
        insider_value=np.where(rng.random(shape) < 0.01, 1e5, 0.0),
        insider_buys=(rng.random(shape) < 0.01).astype(float), spy=market, sector=np.arange(names) % 7,
    )  # fmt: skip
    return k, rng.normal(0, 0.005, sessions)


def made_panel(signal: float, seed: int) -> tuple[Known, Panel]:
    k, bonds = made_up(signal, seed)
    days = [d.date() for d in pd.bdate_range("2018-01-01", periods=len(k.close))]
    none = np.zeros(k.close.shape, dtype=bool)
    p = make_panel(k, days, [f"S{j}" for j in range(k.close.shape[1])], [], [], none, bonds,
                   load_config(COST_FILE, TieredCosts))  # fmt: skip
    return k, p


def check_registration(r: Result, folder: Path) -> None:
    """A registration that is interrupted after a trial, repeated, and repeated once more."""
    save(r, {"script": "made up"}, "no commit", folder)

    def state() -> bool:
        return bool(json.loads((folder / "result.json").read_text(encoding="utf-8"))["registered"])

    def record(registry: Registry, trial: Any) -> int:
        if trial.name != MAIN:
            raise RuntimeError("stopped")
        return whole(registry, trial)

    whole = Registry.record_trial
    with patch.object(Registry, "record_trial", record), suppress(RuntimeError):
        finish(folder, folder)
    assert len(Registry(folder / "registry.db").trials()) == 1
    assert not state()
    locked = [sqlite3.OperationalError("database is locked")] * 2
    with (
        patch.object(Registry, "record_run", side_effect=locked),
        patch.object(time, "sleep"),
        patch.dict(globals(), ATTEMPTS=2),
        suppress(sqlite3.OperationalError),
    ):
        finish(folder, folder)
    assert len(Registry(folder / "registry.db").trials()) == 3
    assert not state()
    for _ in range(2):
        finish(folder, folder)
        assert state()


def check_signal() -> None:
    """The whole chain finds a planted signal and calls it a lead; without one it is closed."""
    rules = load_system_config().study_budget
    for signal, seed in ((3e-3, 1), (0.0, 2), (0.0, 3)):
        _, p = made_panel(signal, seed)
        r = experiment(p, 500, rules, shuffles=2, draws=20, say=lambda _: None)
        m, b = r.rows[MAIN], r.rows[BASELINE]
        print(f"signal {signal}: ic {m['ic']:.3f} / {b['ic']:.3f}, t {m['edge_t']:.1f} / {b['edge_t']:.1f}, "
              f"spy t {m['spy_t']:.1f}; {verdict(r.checks)}")  # fmt: skip
        if signal:
            assert min(m["ic"], b["ic"]) > 0.03
            assert min(m["edge_t"], b["edge_t"]) > MIN_T
            assert all(r.checks.values())
        else:
            assert max(abs(m["ic"]), abs(b["ic"])) < 0.02
            assert max(m["edge_t"], b["edge_t"]) < 2
            assert not all(r.checks.values())
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as name:
            with redirect_stdout(StringIO()):
                check_registration(r, Path(name))
            registry = Registry(Path(name) / "registry.db")
            assert len(registry.trials()) == 3
            assert set(registry.trials()["name"]) == {MAIN, BASELINE, FORCED}
            assert registry.runs()["name"].tolist() == [MAIN]
        assert r.daily.index.is_monotonic_increasing
        assert np.isfinite(r.daily.to_numpy()).all()


def check_lookahead() -> None:
    k, _ = made_panel(3e-3, 4)
    assert same_when_cut(day_of(k, 900), k.until(900)) == []
    late = k.close.copy()
    late[:-1] = k.close[1:]  # tomorrow's close
    assert "ret_5" in same_when_cut(day_of(replace(k, close=late), 900), k.until(900))
    for last, a, b in refits(500, 1200):
        assert last + 1 + HOLD < a - EMBARGO + 1
        assert b < a + REFIT
    assert [a for _, a, _ in refits(500, 1200)] == list(range(500, 1200, REFIT))


def check_labels() -> None:
    n = 12
    r = np.zeros((n, 3))
    r[2:7, 0] = 0.01  # rows t + 2 ... t + 6 of t = 0
    r[1, 1] = 0.5  # the day of the purchase: not earned
    r[7, 1] = 0.5  # after the sale
    traded, ok, bad = np.ones((n, 3), bool), np.ones((n, 3), bool), np.zeros((n, 3), bool)
    y = labels(r, traded, ok, bad)
    week = 1.01**5 - 1
    assert np.allclose(y[0], [week - week / 3, -week / 3, -week / 3])
    assert np.isnan(y[n - 1 - HOLD :]).all()
    assert np.isfinite(y[n - 2 - HOLD]).all()
    traded[1, 2], bad[4, 1] = False, True
    y = labels(r, traded, ok, bad)
    assert np.isnan(y[0, 1:]).all()
    assert np.isclose(y[0, 0], 0)
    price, gone = settled(np.array([[10.0], [11.0], [np.nan], [np.nan]]), [(1, 0, 0.3)])
    assert np.allclose(price[:, 0], [10, 11, 7.7, 7.7])
    assert gone[:, 0].tolist() == [False, False, True, True]
    assert np.allclose(changes(price)[:, 0], [0, 0.1, -0.3, 0])


def check_halts() -> None:
    traded = np.ones((80, 4), dtype=bool)
    traded[21:42, 0] = traded[21:42, 1] = traded[21:41, 2] = traded[21:42, 3] = False
    ok = np.ones((80, 4), dtype=bool)
    ok[:, 3] = False  # no book could hold it; column 1 was settled; column 2 kept its price long enough
    assert long_halts(traded, ok, {(20, 1)}) == [(20, 0)]


def check_book() -> None:
    """One book by hand: 20 names bought at row 1, one replaced at row 6, one that ends."""
    n, s = 12, 22
    r = np.zeros((n, s))
    r[2, 0], r[6, 0], r[7, 0] = 0.10, 0.20, 0.50  # held to the close of row 6
    r[7, 20] = 0.10  # bought at the close of row 6
    r[4, 1] = -0.30  # an ending
    gone = np.zeros((n, s), dtype=bool)
    gone[4:, 1] = True
    traded = ~gone
    p = Panel([], [], r, r, r, r, r, r, gone, traded, gone, np.full((n, s), 0.001), r[:, 0], r[:, 0])
    p = replace(p, days=[date(2024, 1, 1)] * n)
    z = np.full((n, s), np.nan)
    z[0] = np.r_[np.linspace(1, 0.5, 20), 0.1, 0.0]
    z[5] = np.r_[-1.0, np.nan, np.linspace(1, 0.5, 18), 2.0, 0.4]

    def keeps(i: int, held: Array, number: int) -> Array:
        return np.nan_to_num(z[i, held], nan=-1) > 0

    _, buys = by_model(p, z)
    b = run_book(p, r, 0, keeps, buys)
    assert np.isclose(b.gross[2], 0.10 / 20)
    assert np.isclose(b.cost[1], 0.001)
    assert np.isclose(b.gross[4], -0.30 * 0.05 / 1.005)
    before = 1.005 - 0.015  # name 0 at 0.055, name 1 at 0.035
    assert np.isclose(b.gross[6], 0.055 * 0.20 / before)
    total = before + 0.011
    assert b.replaced[:2] == [20, 2]
    # the sale of name 0 (0.066) and what name 1 left (0.035) buy names 20 and 21
    assert np.isclose(b.cost[6], (0.066 + 0.101) * 0.001 / total + SALE_FEE / ACCOUNT)
    assert np.isclose(b.gross[7], 0.10 * 0.101 / 2 / total)
    kept = 18 * 0.05
    assert np.isclose(b.limit_cost[6], 2 * kept * 0.001 / total + 18 * SALE_FEE / ACCOUNT)
    gross, cost = basket(p, r, np.where(np.isfinite(z), 1.0, np.nan), 0)
    assert np.isclose(gross[2], 0.10 / 22)
    assert np.isclose(cost[1], 0.001)
    place = by_model(p, z)[0](0, np.arange(s), 0)
    assert place.sum() == int(KEEP * s)


def check_costs() -> None:
    table = load_config(COST_FILE, TieredCosts)
    got = 1e4 * spreads(np.array([12e6, 30e6, 60e6, 200e6]), np.array([20.0, 20.0, 60.0, 60.0]), table, 0.0)
    assert np.allclose(got, [8, 6, 6, 2])
    one = 1e4 * spreads(np.array([10e6]), np.array([20.0]), table, 50.0)
    assert np.isclose(one[0], 8 + 16 * np.sqrt(100 * 50 / 10e6))
    x = ranked(np.array([[3.0, 1.0, np.nan, 2.0, 9.0]]), np.array([[True, True, True, True, False]]))
    assert np.allclose(x, [[1 / 3, -1 / 3, 0, 0, 0]])


def check_refusals() -> None:
    class Half:
        def company(self, symbol: str) -> tuple[str, bool]:
            return symbol, symbol == "CLOSED"

    assert refuse_reserved(["B", "A", "A"], Half()) == ["A", "B"]

    def stops(action: Callable[[], Any]) -> bool:
        try:
            action()
        except SystemExit:
            return True
        return False

    assert stops(lambda: refuse_reserved(["A", "CLOSED"], Half()))
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        assert stops(lambda: load_panel(folder))
        (folder / "meta.json").write_text('{"script": "another"}', encoding="utf-8")
        assert stops(lambda: load_panel(folder))
    if not in_container():
        assert stops(study)


def main() -> None:
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "check":
        for part in (
            check_labels,
            check_halts,
            check_book,
            check_costs,
            check_lookahead,
            check_refusals,
            check_signal,
        ):
            part()
        print("ok")
    elif command == "build":
        build(Path(sys.argv[2]) if len(sys.argv) > 2 else FOLDER)
    elif command == "prove":
        prove(Path(sys.argv[2]) if len(sys.argv) > 2 else Path("experiments"))
    elif command == "register":
        register()
    elif command == "study":
        study()
    elif command == "report":
        report()
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
