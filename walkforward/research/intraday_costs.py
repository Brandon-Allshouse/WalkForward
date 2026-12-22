"""A stored intraday model's day trades, priced by stock and time of day (journal 2026-12-22-intraday-costs).

A model's walk-forward predictions and labels are net of one flat round trip (`label_cost`). Here each row
gets its own: the entry's cost plus the exit's, from the engine's `TieredCostModel` (time of day, dollar
volume, price, impact), plus the fees on the sale. A row is traded when its predicted gross return exceeds
`edge_cost_multiple` times that cost, under a cash account's rule: a session's buys never exceed the cash
it started with.

- `day_trades`: the rows that may be traded at all (entry and exit times) with their cost;
- `simulate_day_trades`: the research trade simulation (`walk_forward.simulate`) at those costs;
- `random_controls`: the same trades moved to random stocks or random times;
- `paired_test`: against the benchmark scaled to the strategy's volatility;
- `risk`: worst day and month, and the chance of ruin from resampled years.

Labels are only read by `simulate_day_trades` and `random_controls`, so counting trades needs no result.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd

from walkforward.data.bars import NY
from walkforward.data.calendar import MarketCalendar
from walkforward.engine.costs import BPS, DollarVolume, TieredCostModel
from walkforward.models.registry import TradeRules
from walkforward.research.robustness import block_bootstrap_indices
from walkforward.research.walk_forward import Simulation, session_dates, simulate

MINUTE = pd.Timedelta(minutes=1)
SESSIONS_PER_YEAR = 252
NO_LIMIT = math.inf  # bar volume: these orders are far below any bar's participation limit


@dataclass(frozen=True)
class DayTradeRules:
    """What a small cash account trades. `weight` is a fraction of the session's starting equity."""

    equity: float  # dollars the cost and the fees are worked out for
    weight: float
    edge_cost_multiple: float
    first_entry_minutes: int  # no entry fills earlier than this after the open
    exit_before_close_minutes: int  # every exit at least this long before the close
    sale_fee_dollars: float  # regulatory fees on one sale

    def __post_init__(self) -> None:
        if not 0 < self.weight <= 1 or self.equity <= 0 or self.edge_cost_multiple < 1:
            raise ValueError("weight must be in (0, 1], equity positive and edge_cost_multiple at least 1")

    @property
    def entries_per_session(self) -> int:
        """How many positions the settled cash pays for in one session."""
        return int(1 / self.weight + 1e-9)


def day_trades(
    predictions: pd.DataFrame,
    label_cost: float,
    rules: DayTradeRules,
    costs: TieredCostModel,
    previous_close: DollarVolume,
    calendar: MarketCalendar,
) -> pd.DataFrame:
    """Rows of `predictions` (index [timestamp, symbol] with the decision bar's start; `pred` net of
    `label_cost`; `label_end`) that qualify, with `gross_pred` and `cost` (round trip, as returns).

    `previous_close`: raw closes in a `DollarVolume`'s form, so the price that picks the cost column is the
    last one known before the session. The entry fills at the next bar's open, the exit at `label_end`.
    """
    cheapest = 2 * _cheapest_half_spread(costs) * BPS
    gross = predictions["pred"] + label_cost
    df = predictions.assign(gross_pred=gross)[gross > rules.edge_cost_multiple * cheapest]
    df = df[df["label_end"].notna()]
    entry = pd.DatetimeIndex(df.index.get_level_values("timestamp")) + MINUTE
    exit_ = pd.DatetimeIndex(df["label_end"])
    days = session_dates(df.index)
    bounds = {d: calendar.open_close(d) for d in pd.unique(days)}
    opens = pd.DatetimeIndex([bounds[d][0] for d in days])
    closes = pd.DatetimeIndex([bounds[d][1] for d in days])
    in_hours = (entry >= opens + rules.first_entry_minutes * MINUTE) & (
        exit_ <= closes - rules.exit_before_close_minutes * MINUTE
    )
    df, days = df[np.asarray(in_hours)], days[np.asarray(in_hours)]
    order = rules.weight * rules.equity
    paid = []
    for (stamp, symbol), end, session in zip(df.index, df["label_end"], days, strict=True):
        price = previous_close.before(str(symbol), session)
        if not price > 0:
            paid.append(math.inf)  # no price known before the session: not traded
            continue
        shares = order / price
        buy = costs.slippage_bps(str(symbol), shares, price, NO_LIMIT, stamp + MINUTE, at_bar_open=True)
        sell = costs.slippage_bps(str(symbol), shares, price, NO_LIMIT, end - MINUTE)
        paid.append((buy + sell) * BPS + rules.sale_fee_dollars / order)
    df = df.assign(cost=np.array(paid, dtype=float))
    out: pd.DataFrame = df[df["gross_pred"] > rules.edge_cost_multiple * df["cost"]]
    return out


def _cheapest_half_spread(costs: TieredCostModel) -> float:
    """The least any fill can pay under the table: rows that can't clear it are dropped before pricing."""
    c = costs.config
    assert c.tiered is not None  # TieredCostModel checked it
    tables = [[t.half_spread_bps for t in c.tiered.tiers]]
    if c.tiered.time_of_day is not None:
        tables = [b.half_spread_bps for b in c.tiered.time_of_day]
    values = [x for table in tables for row in table for x in row]
    return min([*values, *c.half_spread_by_symbol.values()]) * c.multiplier


def simulate_day_trades(
    qualifying: pd.DataFrame,
    label_cost: float,
    rules: DayTradeRules,
    sessions: Sequence[date],
    *,
    cost_multiple: float = 1.0,
) -> Simulation:
    """The trades taken from `day_trades`' rows and their daily returns. `ret` is net of `cost_multiple`
    times each trade's cost; the trades themselves are those chosen at 1x. Adds a `cost` column."""
    k = rules.edge_cost_multiple
    frame = pd.DataFrame(
        {
            "pred": qualifying["gross_pred"] - k * qualifying["cost"],
            "label": qualifying["label"] + label_cost - cost_multiple * qualifying["cost"],
            "label_end": qualifying["label_end"],
        },
        index=qualifying.index,
    )
    trade_rules = TradeRules(edge_cost_multiple=1.0, max_positions=rules.entries_per_session)
    # the 10% cap in TradeRules is for the $100k book; this account's weight is set by its own rules
    trade_rules = trade_rules.model_copy(update={"weight": rules.weight})
    sim = simulate(frame, trade_rules, 0.0, sessions, max_entries_per_session=rules.entries_per_session)
    at = pd.MultiIndex.from_arrays([sim.trades["timestamp"], sim.trades["symbol"]])
    sim.trades["cost"] = qualifying["cost"].reindex(at).to_numpy(dtype=float)
    return sim


@dataclass(frozen=True)
class Control:
    """Mean gross return a trade (bps) of the real trades against random ones."""

    actual: float
    median: float
    threshold: float  # the percentile to beat
    rank: float  # share of random draws below the actual
    trades: int

    @property
    def passed(self) -> bool:
        return self.actual > self.threshold


def random_controls(
    trades: pd.DataFrame,
    predictions: pd.DataFrame,
    label_cost: float,
    *,
    samples: int = 500,
    percentile: float = 95.0,
    seed: int = 0,
) -> dict[str, Control]:
    """`stock`: each trade in a random stock at the same decision time. `time`: in the same stock at a random
    decision time of the same clock time on another session. Both pay what the real trade paid, so gross
    returns are compared: does the model pick the right stock, and the right moment?"""
    if trades.empty:
        return {}
    labels = predictions["label"].dropna() + label_cost
    stamps = pd.DatetimeIndex(labels.index.get_level_values("timestamp"))
    symbols = labels.index.get_level_values("symbol").to_numpy(dtype=object)
    values = labels.to_numpy(dtype=float)
    clock = stamps.tz_convert(NY).strftime("%H:%M").to_numpy(dtype=object)
    t_stamps = pd.DatetimeIndex(trades["timestamp"])
    t_symbols = trades["symbol"].to_numpy(dtype=object)
    t_clock = t_stamps.tz_convert(NY).strftime("%H:%M").to_numpy(dtype=object)
    keys: dict[str, tuple[pd.Index, pd.Index]] = {
        "stock": (stamps, t_stamps),
        "time": (
            pd.MultiIndex.from_arrays([symbols, clock]),
            pd.MultiIndex.from_arrays([t_symbols, t_clock]),
        ),
    }
    actual = float((trades["ret"] + trades["cost"]).mean()) / BPS
    rng = np.random.default_rng(seed)
    out = {}
    for name, (pool, wanted) in keys.items():
        rows = pd.Series(np.arange(len(values))).groupby(pool).indices
        totals = np.zeros(samples)
        for key in wanted:
            totals += values[rng.choice(rows[key], size=samples)]
        means = totals / len(trades) / BPS
        out[name] = Control(
            actual,
            float(np.median(means)),
            float(np.percentile(means, percentile)),
            float(np.mean(means < actual)),
            len(trades),
        )
    return out


@dataclass(frozen=True)
class Paired:
    """Mean daily difference to the benchmark at the strategy's volatility (positive: higher Sharpe)."""

    mean_bps: float
    tstat: float
    prob_not_better: float  # share of block-bootstrap means at or below zero


def paired_test(
    returns: pd.Series, benchmark: pd.Series, *, block: int = 10, samples: int = 4000, seed: int = 0
) -> Paired:
    if not returns.index.equals(benchmark.index):
        raise ValueError("returns and benchmark must share their sessions")
    r, b = returns.to_numpy(dtype=float), benchmark.to_numpy(dtype=float)
    if len(r) < 2 or not r.std(ddof=1) > 0 or not b.std(ddof=1) > 0:
        return Paired(math.nan, math.nan, math.nan)
    d = r - r.std(ddof=1) / b.std(ddof=1) * b
    t = float(d.mean() / d.std(ddof=1) * math.sqrt(len(d))) if d.std(ddof=1) > 0 else math.nan
    draws = block_bootstrap_indices(len(d), samples, min(block, len(d)), np.random.default_rng(seed))
    return Paired(float(d.mean()) / BPS, t, float(np.mean(d[draws].mean(axis=1) <= 0)))


@dataclass(frozen=True)
class Risk:
    """What a year of such days could do to the account."""

    log_growth: float  # expected growth a year, as a log return
    max_drawdown: float
    worst_day: float
    worst_month: float
    prob_half_lost: float  # the account is at or below half its start at some point in the year
    prob_loss: float  # the year ends below its start
    year_low: float  # 5th percentile of the year's return
    year_median: float


def risk(returns: pd.Series, *, block: int = 10, samples: int = 10_000, seed: int = 0) -> Risk:
    """`returns`: daily, indexed by session. Years are drawn as circular blocks of `block` sessions, so runs
    of bad days stay together; a year worse than any in the sample is only seen through resampling."""
    r = returns.to_numpy(dtype=float)
    if len(r) < block or not (r > -1).all():
        raise ValueError("risk needs at least one block of daily returns, each above -100%")
    wealth = np.cumprod(1 + r)
    peak = np.maximum.accumulate(np.concatenate([[1.0], wealth]))[1:]
    month_of = np.array([d.year * 12 + d.month for d in returns.index])
    months = pd.Series(np.log1p(r)).groupby(month_of).sum()
    rng = np.random.default_rng(seed)
    starts = rng.integers(0, len(r), size=(samples, math.ceil(SESSIONS_PER_YEAR / block)))
    index = ((starts[:, :, None] + np.arange(block)) % len(r)).reshape(samples, -1)[:, :SESSIONS_PER_YEAR]
    years: np.ndarray = np.exp(np.cumsum(np.log1p(r)[index], axis=1))
    end = years[:, -1] - 1
    return Risk(
        log_growth=float(np.log1p(r).mean() * SESSIONS_PER_YEAR),
        max_drawdown=float(np.min(wealth / peak - 1)),
        worst_day=float(np.min(r)),
        worst_month=float(np.expm1(months.min())),
        prob_half_lost=float(np.mean(np.min(years, axis=1) <= 0.5)),
        prob_loss=float(np.mean(end < 0)),
        year_low=float(np.percentile(end, 5)),
        year_median=float(np.median(end)),
    )
