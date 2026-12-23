"""The two pre-registered studies of journal 2026-12-22-options. Data: `2026-12-22-options-data.py`.

Run with the main checkout as the working directory:

    python <this script> count     # study B's fills and coverage; prints no price or profit
    python <this script> index     # study A: Cboe option-selling indexes against SPY
    python <this script> spread    # study B: SPY put spreads sold five sessions before expiry
    python <this script> diagnostics <run id>   # after study B: what its verdict depends on
    python <this script> trade 2024-08-01   # one trade of study B step by step, for checking by hand

`index` and `spread` are registered, with artifacts in experiments/runs/<id>/. The rules are the constants
below; they are part of the pre-registration, not options.
"""

import argparse
import hashlib
import json
import math
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy.optimize import brentq
from scipy.stats import norm

from walkforward.config import load_system_config
from walkforward.data import service
from walkforward.data.bars import Feed, Timeframe, session_dates
from walkforward.data.service import DataContext
from walkforward.data.sources.base import ActionKind
from walkforward.research.deflated_sharpe import deflated_sharpe
from walkforward.research.intraday_costs import paired_test
from walkforward.research.metrics import max_drawdown, moments, sharpe_ratio
from walkforward.research.registry import Registry, RunRecord, TrialRecord, new_run_id
from walkforward.research.runner import frame_hash, git_commit
from walkforward.research.splits import research_cutoff

ROOT = Path("data/options")
BPS = 1e-4
LAGS = 10
MIN_T = 2.0

# study A
PRIMARY = "WPUT"
LEGS_A_YEAR = {"WPUT": 52, "PUT": 12, "PUTY": 12, "BXM": 12, "BXMD": 12, "CNDR": 48, "BFLY": 48, "CMBO": 24,
               "CLL": 16, "PPUT": 12}  # fmt: skip
GAP_FREE_FROM = {"PUT": "2007-01-04", "CLL": "2013-07-03"}
INDEX_COST = 1.0  # bps of notional a leg
PERIODS = [("2006-01-01", "2012-12-31"), ("2013-01-01", "2019-12-31"), ("2020-01-01", "2026-12-31")]

# study B
WIDTH, HOLD, SHARES = 5.0, 5, 100
HALF_SPREAD, FEE = 0.025, 0.07  # dollars a share a leg; dollars a contract a leg
CAPITAL = HOLD * WIDTH * SHARES
WINDOW = pd.Timedelta(minutes=25)
APART = pd.Timedelta(minutes=5)  # between the trades that price the two legs
NO_PRINT = 0.05  # paid above intrinsic value for a short leg that did not trade
MIN_TRADES, MIN_FILLED = 200, 0.80
YEAR = pd.Timedelta(days=365)
SESSION = pd.Timedelta(hours=6.5)
RIGHTS = {"put": -1, "call": 1}


# ---------------------------------------------------------------- statistics
def regression(r: pd.Series, x: pd.Series) -> dict[str, float]:
    """OLS of `r` on `x`: beta, intercept in bps a day and its Newey-West t."""
    m = np.column_stack([np.ones(len(x)), x.to_numpy(dtype=float)])
    bread = np.linalg.inv(m.T @ m)
    coef = bread @ m.T @ r.to_numpy(dtype=float)
    return {"alpha_bps": float(coef[0] / BPS), "alpha_t": newey_west(r.to_numpy(float), m)[0],
            "beta": float(coef[1])}  # fmt: skip


def newey_west(y: np.ndarray, m: np.ndarray) -> np.ndarray:
    """t values of the OLS coefficients of `y` on the columns of `m`."""
    bread = np.linalg.inv(m.T @ m)
    coef = bread @ m.T @ y
    u = m * (y - m @ coef)[:, None]
    meat = u.T @ u
    for k in range(1, LAGS + 1):
        g = u[k:].T @ u[:-k]
        meat += (1 - k / (LAGS + 1)) * (g + g.T)
    return np.asarray(coef / np.sqrt(np.diag(bread @ meat @ bread)))


def mean_t(r: pd.Series) -> float:
    return float(newey_west(r.to_numpy(dtype=float), np.ones((len(r), 1)))[0])


def compare(r: pd.Series, spy: pd.Series) -> dict[str, float]:
    """Daily excess returns against SPY's on the same sessions."""
    paired = paired_test(r, spy)
    return {
        "sharpe": sharpe_ratio(r, 252), "spy_sharpe": sharpe_ratio(spy, 252), "paired_t": paired.tstat,
        "mean_year": float(r.mean() * 252), "vol_year": float(r.std() * math.sqrt(252)),
        **regression(r, spy), "correlation": float(r.corr(spy)), "sessions": len(r),
    }  # fmt: skip


def clean(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): clean(v) for k, v in value.items()}
    if isinstance(value, (np.bool_, np.integer, np.floating)):
        value = value.item()
    return None if isinstance(value, float) and not math.isfinite(value) else value


def history() -> pd.DataFrame:
    """Public daily data, nothing after the research cutoff."""
    h = pd.read_parquet(ROOT / "history.parquet")
    last = research_cutoff(date.today(), load_system_config().evaluator.research_cutoff_months)
    return h[h.index <= pd.Timestamp(last)]


def bill_returns(bill: pd.Series, sessions: pd.DatetimeIndex) -> pd.Series:
    """T-bill interest from the previous session to each one: yesterday's yield, actual days over 360.
    About 0.06% a year too low at a yield of 5% (it takes the discount for the return); kept so that
    earlier studies reproduce. Main tests use `bill_returns` of `walkforward.research.runner`."""
    y = bill.ffill().reindex(sessions, method="ffill").shift(1)
    days = pd.Series(sessions, index=sessions).diff().dt.days
    return y / 100 * days / 360


def check_study(name: str, study: str) -> None:
    """Call it before anything is computed: refuses unless `name` is the main test that `study` (its entry's
    file name without .md) registered with `wf study register`, and it hasn't run."""
    Registry(load_system_config().research.registry).check_run(name, study)


def register(
    name: str, strategy: str, config: dict[str, Any], metrics: dict[str, Any], checks: dict[str, bool],
    daily: pd.DataFrame, others: dict[str, pd.Series], frames: dict[str, pd.DataFrame], data: pd.DataFrame,
    run_id: str = "", study: str = "", benchmark: pd.Series | None = None, events: int = 0,
    market: pd.Series | None = None, bonds: pd.Series | None = None, held: pd.Series | None = None,
    flat_overnight: bool = False,
) -> str:  # fmt: skip
    """One run for the study, one counted trial for the primary and for every other rule looked at.
    With `study`, the primary is its registered main test: `benchmark` holds the daily returns of the
    benchmark named there, on the sessions of `daily`, and `events` counts the separate trades or dates.
    `market`: SPY's daily returns on those sessions, needed if the benchmark isn't SPY.
    `bonds`: TLT's with distributions, always needed (first return 2002-07-31). `held`: what
    `holding.always_holding` gives for the rule's daily positions, always needed; `flat_overnight`
    says that nothing is ever held at a session's close. With `cash` as benchmark,
    pass the T-bill returns (`bill_returns`; a series of zeros is refused) and let `daily` earn them on idle
    cash too. `daily` must be marked to market every day, never a trade's whole return on every day it is
    held, with a return for every session of the exchange calendar (0 without a position).
    The registry computes the p-value from `daily["1x"]` and the verdict from that and `checks`, by name.
    Without it the run is exploration and can't be a research pass.
    `run_id` completes a run whose trials were logged but whose record was not; they are not logged again."""
    system = load_system_config()
    registry = Registry(system.research.registry)
    digest = hashlib.sha256(json.dumps(config, sort_keys=True, default=str).encode()).hexdigest()
    run_id = run_id or new_run_id(digest)
    if not run_id.endswith(new_run_id(digest)[-8:]):
        raise SystemExit("this run id belongs to another configuration")
    registry.check_run(name, study)
    for label in others:
        registry.check_run(label)
    if study and benchmark is None:
        raise SystemExit("a main test needs its benchmark's daily returns")
    if study and benchmark is not None:  # before the first trial: no result without its record
        registry.check_main_returns(study, daily["1x"], benchmark, market, bonds, held, flat_overnight)
    logged = set(registry.trials(run_id)["name"])
    for label, r in {name: daily["1x"], **others}.items():
        if label in logged:
            continue
        registry.record_trial(
            TrialRecord(
                run_id=run_id, kind="backtest", name=label, strategy=strategy, author="human",
                params=config, start=str(r.index[0])[:10], end=str(r.index[-1])[:10],
                sharpe=sharpe_ratio(r, 252), daily_sharpe=sharpe_ratio(r, 1),
                total_return=float(np.prod(1 + r.to_numpy()) - 1), sessions=len(r),
            )
        )  # fmt: skip
    one = daily["1x"]
    dsr = deflated_sharpe(sharpe_ratio(one, 1), len(one), *moments(one), registry.trial_count(),
                          registry.trial_sharpe_variance())  # fmt: skip
    metrics = clean({**metrics, "deflated_sharpe": dsr.probability, "trials": dsr.trials})
    folder = system.research.runs_dir / run_id
    folder.mkdir(parents=True, exist_ok=True)
    daily.rename(index=str).to_parquet(folder / "daily_returns.parquet")
    for label, frame in frames.items():
        frame.to_parquet(folder / f"{label}.parquet")
    summary = {"metrics": metrics, "checks": clean(checks), "config": config}
    (folder / "summary.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    run = RunRecord(
        run_id=run_id, kind="backtest", name=name, strategy=strategy, author="human", config=config,
        config_hash=digest, git_commit=git_commit(), data_hash=frame_hash(data), feature_hash="none",
        seed=0, start=str(daily.index[0])[:10], end=str(daily.index[-1])[:10],
        metrics={**metrics, "sharpe": {k: sharpe_ratio(daily[f"{k[0]}x"], 252) for k in ("1.0", "2.0")}},
        checks=[{"name": k, "passed": bool(v)} for k, v in checks.items()], artifacts_path=str(folder),
    )  # fmt: skip
    if study and benchmark is not None:
        verdict = registry.record_main_run(
            run,
            study,
            one,
            benchmark,
            events,
            market=market,
            bonds=bonds,
            held=held,
            flat_overnight=flat_overnight,
        ).line()
    else:
        registry.record_run(run)
        verdict = f"{'its bars hold' if all(checks.values()) else 'falsified'} (exploration, never a pass)"
    print(json.dumps({"metrics": metrics, "checks": clean(checks)}, indent=2))
    print(f"run {run_id}: {verdict}")
    return run_id


# ---------------------------------------------------------------- study A
def index_excess(h: pd.DataFrame, name: str, multiple: float) -> tuple[pd.Series, pd.Series]:
    """Daily excess returns of one index after costs, and SPY's on the same sessions."""
    level = h[name].dropna()
    level = level[level.index >= GAP_FREE_FROM.get(name, "1993-01-29")]
    both = pd.DataFrame({"x": level, "spy": h["SPY_TR"]}).dropna()
    bill = bill_returns(h["TBILL"], pd.DatetimeIndex(both.index))
    r = both.pct_change().sub(bill, axis=0).iloc[1:]
    cost = multiple * INDEX_COST * BPS * LEGS_A_YEAR[name] / 252
    return r["x"] - cost, r["spy"]


def tails(r: pd.Series) -> dict[str, float]:
    log = np.log1p(r)
    month = pd.DatetimeIndex(r.index).strftime("%Y-%m")
    return {
        "max_drawdown": max_drawdown((1 + r).cumprod()), "worst_day": float(r.min()),
        "worst_5_days": float(np.expm1(log.rolling(5).sum().min())),
        "worst_month": float(np.expm1(log.groupby(month).sum().min())),
        "skew": float(moments(r)[0]), "compound_year": float(np.expm1(log.mean() * 252)),
    }  # fmt: skip


def index_study(run_id: str) -> None:
    h = history()
    rows: dict[str, dict[str, Any]] = {}
    others = {}
    for name in LEGS_A_YEAR:
        r, spy = index_excess(h, name, 1.0)
        twice, _ = index_excess(h, name, 2.0)
        gross, _ = index_excess(h, name, 0.0)
        up, down = regression(r[spy > 0], spy[spy > 0]), regression(r[spy < 0], spy[spy < 0])
        rows[name] = {
            "from": str(r.index[0])[:10], **compare(r, spy), "sharpe_gross": sharpe_ratio(gross, 252),
            "sharpe_2x": sharpe_ratio(twice, 252), "beta_up": up["beta"], "beta_down": down["beta"],
            **tails(r), **{f"spy_{k}": v for k, v in tails(spy).items()},
        }  # fmt: skip
        if name != PRIMARY:
            others[f"options_index_{name.lower()}"] = r
    table = pd.DataFrame(rows).T
    print(table.T.to_string())
    r, spy = index_excess(h, PRIMARY, 1.0)
    twice, _ = index_excess(h, PRIMARY, 2.0)
    periods = {}
    for a, b in PERIODS:
        keep = (r.index >= a) & (r.index <= b)
        periods[f"{a[:4]}-{b[:4]}"] = compare(r[keep], spy[keep])
    main_row = rows[PRIMARY]
    checks = {
        "sharpe_above_spy": main_row["sharpe"] > main_row["spy_sharpe"],
        "paired_t": main_row["paired_t"] >= MIN_T,
        "positive_at_2x": main_row["sharpe_2x"] > 0,
        "alpha_t": main_row["alpha_t"] >= MIN_T,
        "alpha_positive_every_period": all(p["alpha_bps"] > 0 for p in periods.values()),
    }
    config = {"journal": "2026-12-22-options", "study": "A", "primary": PRIMARY, "cost_bps_a_leg": INDEX_COST,
              "legs_a_year": LEGS_A_YEAR, "benchmark": "SPY total return, both less T-bills"}  # fmt: skip
    daily = pd.DataFrame({"1x": r, "2x": twice, "spy": spy})
    register("options_index_wput", "index:cboe_option_selling", config, {**main_row, "periods": periods},
             checks, daily, others, {"indexes": table.astype(str)}, h, run_id)  # fmt: skip


# ---------------------------------------------------------------- study B
def option_value(spot: float, strike: float, years: float, vol: float, rate: float, sign: int) -> float:
    """Black-Scholes; `sign` is 1 for a call, -1 for a put. SPY's dividend ends up in the volatility."""
    d1 = (math.log(spot / strike) + (rate + vol**2 / 2) * years) / (vol * math.sqrt(years))
    d2 = d1 - vol * math.sqrt(years)
    present = strike * math.exp(-rate * years)
    return float(sign * (spot * norm.cdf(sign * d1) - present * norm.cdf(sign * d2)))


def option_delta(spot: float, strike: float, years: float, vol: float, rate: float, sign: int) -> float:
    d1 = (math.log(spot / strike) + (rate + vol**2 / 2) * years) / (vol * math.sqrt(years))
    return float(sign * norm.cdf(sign * d1))


def implied_vol(price: float, spot: float, strike: float, years: float, rate: float, sign: int) -> float:
    """NaN when no volatility between 1% and 500% gives the price (at or below intrinsic value)."""

    def miss(vol: float) -> float:
        return option_value(spot, strike, years, vol, rate, sign) - price

    if years <= 0 or miss(0.01) > 0 or miss(5.0) < 0:
        return math.nan
    return float(brentq(miss, 0.01, 5.0))


def intrinsic(spot: float, strike: float, sign: int) -> float:
    return max(sign * (spot - strike), 0.0)


@dataclass
class Market:
    ctx: DataContext
    spy: pd.Series  # closes of SPY minute bars, indexed by the bar's start
    closes: pd.Series  # SPY's last regular minute by session
    ends: dict[date, pd.Timestamp]
    dividends: pd.Series  # cash a share by ex-date
    rate: pd.Series  # T-bill yield known on each session (yesterday's), as a fraction
    plan: pd.DataFrame

    def price_at(self, stamp: pd.Timestamp) -> float:
        return float(self.spy.asof(stamp))  # type: ignore[arg-type]


def load_market() -> Market:
    ctx = service.open_data(load_system_config(), None, offline=True)
    plan = pd.read_parquet(ROOT / "plan.parquet")
    first, last = min(plan["session"]), max(plan["expiry"])
    if last > research_cutoff(date.today(), load_system_config().evaluator.research_cutoff_months):
        raise SystemExit("the plan goes past the research cutoff")
    bars = ctx.cache.get_bars(["SPY"], first, last, Timeframe.MIN1, feed=Feed.SIP, offline=True)
    spy = bars["close"].droplevel("symbol").sort_index()
    sessions = ctx.calendar.sessions(first, last)
    ends = {d: pd.Timestamp(ctx.calendar.open_close(d)[1]) for d in sessions}
    last_bars = pd.DatetimeIndex([e - pd.Timedelta(minutes=1) for e in ends.values()])
    closes = pd.Series(spy.reindex(last_bars, method="ffill").to_numpy(dtype=float), index=list(ends))
    actions = ctx.actions.read(["SPY"])
    cash = actions[actions["kind"] == ActionKind.DIVIDEND]
    dividends = cash.groupby(pd.to_datetime(cash["ex_date"]).dt.date)["amount"].sum()
    bill = history()["TBILL"].dropna() / 100
    rate = pd.Series({d: float(bill[bill.index < pd.Timestamp(d)].iloc[-1]) for d in sessions})
    return Market(ctx, spy, closes, ends, dividends.reindex(sessions, fill_value=0.0), rate, plan)


def strike_of(symbol: str) -> float:
    return int(symbol[-8:]) / 1000


def first_pair(
    short: pd.DataFrame, long: pd.DataFrame, start: pd.Timestamp
) -> tuple[pd.Timestamp, pd.Timestamp] | None:
    """The first trade of each leg from `start`, with the two at most `APART` apart: the earliest minute by
    which both have traded, and each leg's latest trade up to then."""
    inside = [x.index[(x.index >= start) & (x.index < start + WINDOW)] for x in (short, long)]
    for at in inside[0].union(inside[1]):
        last = [x[x <= at] for x in inside]
        if all(len(x) and at - x[-1] <= APART for x in last):
            return pd.Timestamp(last[0][-1]), pd.Timestamp(last[1][-1])
    return None


@dataclass
class Spread:
    """One sold spread: minute bars and strikes of the short and the long leg."""

    m: Market
    legs: list[pd.DataFrame]
    strikes: list[float]
    sign: int
    end: pd.Timestamp  # the close of expiry day
    vols: list[float]  # last implied volatility seen for each leg
    bounded: bool = False

    def years(self, at: pd.Timestamp) -> float:
        return float((self.end - at) / YEAR)

    def usable(self) -> list[float]:
        """A leg without a volatility borrows the other's; with neither, 5%."""
        known = [v for v in self.vols if math.isfinite(v)]
        return [v if math.isfinite(v) else max([*known, 0.05]) for v in self.vols]

    def learn(self, leg: int, price: float, at: pd.Timestamp, rate: float) -> None:
        vol = implied_vol(price, self.m.price_at(at), self.strikes[leg], self.years(at), rate, self.sign)
        if math.isfinite(vol):
            self.vols[leg] = vol

    def delta(self, spot: float, at: pd.Timestamp, rate: float) -> float:
        """Delta a share of the sold spread."""
        short, long = (
            option_delta(spot, k, self.years(at), v, rate, self.sign)
            for k, v in zip(self.strikes, self.usable(), strict=True)
        )
        return long - short

    def mark(self, d: date) -> tuple[float, int]:
        """Value at SPY's close on `d`, each leg at its last trade's volatility; and legs with no trade."""
        rate, stale = float(self.m.rate[d]), 0
        for i, x in enumerate(self.legs):
            seen = x[(x.index >= self.m.ends[d] - SESSION) & (x.index < self.m.ends[d])]
            if len(seen):
                self.learn(i, float(seen["c"].iloc[-1]), pd.Timestamp(seen.index[-1]), rate)
            else:
                stale += 1
        spot, left = float(self.m.closes[d]), self.years(self.m.ends[d])
        short, long = (
            option_value(spot, k, left, v, rate, self.sign)
            for k, v in zip(self.strikes, self.usable(), strict=True)
        )
        return min(max(short - long, 0.0), WIDTH), stale

    def settle(self, start: pd.Timestamp) -> tuple[float, pd.Timestamp, bool]:
        """Buying it back: the price, when, and whether both legs' prices are traded ones. A long leg with no
        trade brings only its intrinsic value, a short one costs `NO_PRINT` more than that."""
        short, long = self.legs
        pair = first_pair(short, long, start)
        if pair is not None:
            price = float(short["vw"][pair[0]]) - float(long["vw"][pair[1]])
            return min(max(price, 0.0), WIDTH) if self.bounded else price, max(pair), True
        prints = short.index[(short.index >= start) & (short.index < start + WINDOW)]
        at = pd.Timestamp(prints[0]) if len(prints) else start + WINDOW - pd.Timedelta(minutes=1)
        worth = [intrinsic(self.m.price_at(at), k, self.sign) for k in self.strikes]
        cost = float(short["vw"][at]) if len(prints) else worth[0] + NO_PRINT
        price = cost - worth[1]
        return min(max(price, 0.0), WIDTH) if self.bounded else price, at, False


def follow(
    x: Spread, t: date, expiry: date, pair: tuple[pd.Timestamp, pd.Timestamp], exit_from: pd.Timestamp
) -> pd.DataFrame:
    """The filled spread's profit in dollars by session, raw and with its market exposure removed."""
    m = x.m
    prices = [float(leg["vw"][at]) for leg, at in zip(x.legs, pair, strict=True)]
    for i, at in enumerate(pair):
        x.learn(i, prices[i], at, float(m.rate[t]))
    entry = max(pair)
    value, spot, last = prices[0] - prices[1], m.price_at(entry), t
    delta = x.delta(spot, entry, float(m.rate[t]))
    days = []
    for d in [d for d in m.closes.index if t <= d <= expiry]:
        if d == expiry:
            now, at, _ = x.settle(exit_from)
            stale, price = 0, m.price_at(at)
        else:
            now, stale = x.mark(d)
            price = float(m.closes[d])
        dividend = float(m.dividends[d]) if d != t else 0.0
        carry = spot * float(m.rate[d]) * (d - last).days / 360
        pnl = (value - now) * SHARES
        hedge = delta * (price - spot + dividend - carry) * SHARES
        days.append({"session": d, "trade": t, "pnl": pnl, "hedged": pnl - hedge, "delta": delta,
                     "mark": now, "spot": price, "stale": stale})  # fmt: skip
        if d != expiry:
            delta = x.delta(price, m.ends[d], float(m.rate[d]))
        value, spot, last = now, price, d
    return pd.DataFrame(days)


def simulate(
    m: Market, right: str, trace: date | None = None, bounded: bool = False
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Every session's trade, and the daily profits of the filled ones, in dollars before costs.
    `bounded`: the price paid at the exit is kept between 0 and the width (a diagnostic only)."""
    trades, days = [], []
    for p in m.plan.to_dict("records"):
        t, expiry = p["session"], p["expiry"]
        if trace and t != trace:
            continue
        minutes = pd.read_parquet(ROOT / "minutes" / f"{t}.parquet").set_index("t").sort_index()
        symbols = [p[f"{right}_short"], p[f"{right}_long"]]
        legs = [minutes[minutes["symbol"] == s] for s in symbols]
        x = Spread(m, legs, [strike_of(s) for s in symbols], RIGHTS[right], m.ends[expiry],
                   [math.nan, math.nan], bounded)  # fmt: skip
        pair = first_pair(legs[0], legs[1], p["decision"].tz_convert("UTC") + pd.Timedelta(minutes=1))
        row = {"session": t, "expiry": expiry, "short": x.strikes[0], "long": x.strikes[1],
               "listed": all(len(leg) > 0 for leg in legs), "filled": pair is not None}  # fmt: skip
        if pair is not None:
            credit = float(legs[0]["vw"][pair[0]]) - float(legs[1]["vw"][pair[1]])
            entry = max(pair)
            exit_from = p["exit"].tz_convert("UTC")
            debit, out, real = x.settle(exit_from)
            path = follow(x, t, expiry, pair, exit_from)
            days.append(path)
            row |= {
                "entry": entry, "exit": out, "exit_traded": real, "credit": credit, "debit": debit,
                "spot_entry": m.price_at(entry), "spot_exit": m.price_at(out),
                "gross": (credit - debit) * SHARES, "hedged": path["hedged"].sum(),
                "stale_marks": path["stale"].sum(),
            }  # fmt: skip
        trades.append(row)
    return pd.DataFrame(trades), pd.concat(days, ignore_index=True)


ROUND_TRIP = 4 * (HALF_SPREAD * SHARES + FEE)


def daily_table(m: Market, trades: pd.DataFrame, days: pd.DataFrame) -> pd.DataFrame:
    """Returns on the full collateral. Half of a round trip is paid at the entry, half at the exit."""
    done = trades[trades["filled"]]
    sessions = pd.Index([d for d in m.closes.index if d >= done["session"].min()], name="session")
    legs = done.groupby("session").size().reindex(sessions, fill_value=0) + done.groupby(
        "expiry").size().reindex(sessions, fill_value=0)  # fmt: skip
    cost = legs * ROUND_TRIP / 2
    sums = days.groupby("session")[["pnl", "hedged"]].sum().reindex(sessions, fill_value=0.0)
    return pd.DataFrame(
        {
            "gross": sums["pnl"], "1x": sums["pnl"] - cost, "2x": sums["pnl"] - 2 * cost,
            "hedged_gross": sums["hedged"], "hedged_1x": sums["hedged"] - cost,
        }
    ) / CAPITAL  # fmt: skip


def spy_excess(m: Market, sessions: pd.Index) -> pd.Series:
    days = m.ctx.calendar.sessions(m.ctx.calendar.offset_sessions(sessions[0], -3), sessions[-1])
    bars = m.ctx.cache.get_bars(["SPY"], days[0], days[-1], Timeframe.DAY1, feed=Feed.SIP, offline=True,
                                adjusted=True, actions=m.ctx.actions)  # fmt: skip
    closes = bars["close"].droplevel("symbol")
    closes.index = pd.DatetimeIndex(session_dates(pd.DatetimeIndex(closes.index)))
    r = closes.pct_change() - bill_returns(history()["TBILL"].dropna(), closes.index)
    r.index = pd.Index([x.date() for x in closes.index], name="session")
    return r.reindex(sessions)


def count(m: Market) -> None:
    for right in RIGHTS:
        t, _ = simulate(m, right)
        f = t[t["filled"]]
        print(f"{right}: {len(t)} sessions, both legs ever traded {t['listed'].mean():.1%}, filled "
              f"{len(f)} ({t['filled'].mean():.1%}), exit traded {f['exit_traded'].mean():.1%}, "
              f"stale daily marks {f['stale_marks'].sum() / (len(f) * 2 * HOLD):.1%}")  # fmt: skip
        print("  filled by weekday:", t.groupby(pd.to_datetime(t["expiry"]).dt.day_name())["filled"]
              .mean().round(2).to_dict())  # fmt: skip


def trade_stats(trades: pd.DataFrame) -> dict[str, float]:
    f = trades[trades["filled"]]
    net = f["gross"] - ROUND_TRIP
    return {
        "trades": len(f), "filled": float(trades["filled"].mean()),
        "exit_traded": float(f["exit_traded"].mean()), "credit": float(f["credit"].mean() * SHARES),
        "gross": float(f["gross"].mean()), "net_1x": float(net.mean()),
        "net_2x": float((net - ROUND_TRIP).mean()), "hedged_gross": float(f["hedged"].mean()),
        "hit_rate_1x": float((net > 0).mean()), "worst_trade_1x": float(net.min()),
        "lost_over_400": float((net < -400).mean()), "round_trip": ROUND_TRIP,
    }  # fmt: skip


def spread_study(m: Market) -> None:
    out = {right: simulate(m, right) for right in RIGHTS}
    daily = {right: daily_table(m, *out[right]) for right in RIGHTS}
    d = daily["put"]
    spy = spy_excess(m, d.index)
    one, two = compare(d["1x"], spy), compare(d["2x"], spy)
    trades, days = out["put"]
    stats = trade_stats(trades)
    hedged = {"mean_year": float(d["hedged_1x"].mean() * 252), "t": mean_t(d["hedged_1x"]),
              "gross_mean_year": float(d["hedged_gross"].mean() * 252),
              "gross_t": mean_t(d["hedged_gross"])}  # fmt: skip
    equity = 1 + d["1x"].cumsum()  # fixed stake: profits are not reinvested
    call = daily["call"]
    condor = (d + call.reindex(d.index, fill_value=0.0)) / 2
    by_year = d["1x"].groupby([x.year for x in d.index]).sum()
    metrics = {
        "1x": one, "2x": two, "gross": compare(d["gross"], spy), "trade": stats, "hedged": hedged,
        "max_drawdown_of_start": float((equity - equity.cummax()).min()), "worst_day": float(d["1x"].min()),
        "by_year": by_year.to_dict(), "skew": float(moments(d["1x"])[0]),
        "call": {"1x": compare(call["1x"], spy.reindex(call.index)), "trade": trade_stats(out["call"][0]),
                 "hedged_t": mean_t(call["hedged_1x"]), "hedged_gross_t": mean_t(call["hedged_gross"])},
        "both_sides": {"1x": compare(condor["1x"], spy), "gross": compare(condor["gross"], spy)},
        "spy_max_drawdown": max_drawdown((1 + spy).cumprod()),
    }  # fmt: skip
    checks = {
        "sharpe_above_spy": one["sharpe"] > one["spy_sharpe"], "paired_t": one["paired_t"] >= MIN_T,
        "positive_at_2x": two["sharpe"] > 0, "hedged_profit_t": hedged["t"] >= MIN_T,
        "alpha_t": one["alpha_t"] >= MIN_T, "enough_trades": stats["trades"] >= MIN_TRADES,
        "enough_filled": stats["filled"] >= MIN_FILLED,
    }  # fmt: skip
    config = {"journal": "2026-12-22-options", "study": "B", "width": WIDTH, "hold": HOLD,
              "expected_moves": 0.5, "half_spread": HALF_SPREAD, "fee": FEE, "capital": CAPITAL}  # fmt: skip
    register("options_spy_put_spread", "options:put_credit_spread", config, metrics, checks,
             d.assign(spy=spy), {"options_spy_call_spread": call["1x"]},
             {"trades": trades, "marks": days, "trades_call": out["call"][0]}, m.plan)  # fmt: skip


def diagnostics(m: Market, run_id: str) -> None:
    """After the verdict: how much of it depends on asynchronous prints, costs or one month. Nothing here is a
    candidate; logged as uncounted trials."""
    registry = Registry(load_system_config().research.registry)
    rows = {}
    for right in RIGHTS:
        for bounded in (False, True):
            trades, days = simulate(m, right, bounded=bounded)
            d = daily_table(m, trades, days)
            spy = spy_excess(m, d.index)
            f = trades[trades["filled"]]
            hedged = days.groupby("trade")["hedged"].sum()
            middle = float(d["hedged_gross"].mean())
            error = 1.96 * abs(middle / mean_t(d["hedged_gross"]))
            a_trade = len(d) * CAPITAL / len(f)
            calm = pd.Series([not (x.year == 2025 and x.month in (3, 4)) for x in d.index], index=d.index)
            cheap = d["gross"] - (d["gross"] - d["1x"]) * (4 * (0.01 * SHARES + FEE)) / ROUND_TRIP
            rows[f"{right}{' bounded' if bounded else ''}"] = {
                "gross_a_trade": float(f["gross"].mean()), "hedged_a_trade": float(hedged.mean()),
                "hedged_low": (middle - error) * a_trade, "hedged_high": (middle + error) * a_trade,
                "sharpe_gross": sharpe_ratio(d["gross"], 252), "sharpe_1c_a_leg": sharpe_ratio(cheap, 252),
                "sharpe_1x": sharpe_ratio(d["1x"], 252), "sharpe_2x": sharpe_ratio(d["2x"], 252),
                "paired_t_1x": compare(d["1x"], spy)["paired_t"], "hedged_t_1x": mean_t(d["hedged_1x"]),
                "hedged_t_gross": mean_t(d["hedged_gross"]),
                "gross_alpha_t": compare(d["gross"], spy)["alpha_t"],
                "sharpe_1x_without_2025_03_04": sharpe_ratio(d["1x"][calm], 252),
                "spy_without_2025_03_04": sharpe_ratio(spy[calm], 252),
            }  # fmt: skip
            if bounded:
                registry.record_trial(
                    TrialRecord(
                        run_id=run_id, kind="diagnostic", name=f"options_spy_{right}_spread_bounded",
                        strategy="options:put_credit_spread", author="human", params={"bounded": True},
                        start=str(d.index[0]), end=str(d.index[-1]), sharpe=sharpe_ratio(d["1x"], 252),
                        daily_sharpe=sharpe_ratio(d["1x"], 1), total_return=None, sessions=len(d),
                        counted=False,
                    )
                )  # fmt: skip
            if right == "put" and bounded:
                small_account(f)
    print(pd.DataFrame(rows).round(2).to_string())


def small_account(filled: pd.DataFrame) -> None:
    """One contract at a time from $1,000, a new spread every fifth session, by starting day."""
    sessions = sorted(set(filled["session"]))
    net = filled.set_index("session")["gross"] - ROUND_TRIP
    for phase in range(HOLD):
        part = net.loc[sessions[phase::HOLD]]
        path = 1000 + part.cumsum()
        print(f"$1,000, start {phase + 1}: {len(part)} trades, ends at {path.iloc[-1]:,.0f}, "
              f"low {path.min():,.0f}, worst fall {(path - path.cummax()).min():,.0f}")  # fmt: skip


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("count", "spread"):
        sub.add_parser(name)
    sub.add_parser("index").add_argument("--run-id", default="", help="finish an interrupted run")
    sub.add_parser("diagnostics").add_argument("run_id")
    one = sub.add_parser("trade")
    one.add_argument("session", type=date.fromisoformat)
    one.add_argument("--right", choices=list(RIGHTS), default="put")
    args = parser.parse_args()
    if args.command == "index":
        index_study(args.run_id)
        return 0
    m = load_market()
    if args.command == "count":
        count(m)
    elif args.command == "spread":
        spread_study(m)
    elif args.command == "diagnostics":
        diagnostics(m, args.run_id)
    else:
        for frame in simulate(m, args.right, trace=args.session):
            print(frame.T.to_string() if len(frame) == 1 else frame.to_string())
    return 0


if __name__ == "__main__":
    sys.exit(main())
