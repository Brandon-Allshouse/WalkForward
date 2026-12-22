"""Five more options rules on end-of-day quotes, journal 2026-12-22-options-second-batch.

Run with the main checkout as the working directory:

    python <this script> check                # made-up chains with known answers; no real data
    python <this script> build SPY            # chains -> chosen legs and their quotes; counts only, no profit
    python <this script> study                # registered: all rules (after the builds of SPY, QQQ and IWM)
    python <this script> study O3 [run id]    # one rule; the run id completes an interrupted run

Data as in `2026-12-22-options-strategies.py`, whose functions are reused, and configs/calendar/
fomc_statements.yaml. Writes data/options/second_<symbol>.parquet. The rules are the constants below.
"""

import importlib.util
import io
import sys
from collections.abc import Iterable, Iterator
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from unittest.mock import patch

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import yaml
from scipy.stats import norm

_spec = importlib.util.spec_from_file_location(
    "old", Path(__file__).with_name("2026-12-22-options-strategies.py")
)
assert _spec is not None
assert _spec.loader is not None
old = importlib.util.module_from_spec(_spec)
sys.modules["old"] = old
_spec.loader.exec_module(old)
first = old.first

O1, O2, O3, O4, O5 = "O1_stormy_put_spread", "O2_event_straddle", "O3_hedged_skew", "O4_trend_call_spread", (
    "O5_crash_insurance"
)  # fmt: skip
HOLD = {O1: 5, O2: 1, O3: 5, O4: 5, O5: 21}  # sessions from the fill to the exit
LEGS = {O1: 2, O2: 2, O3: 2, O4: 2, O5: 1}
AVERAGE = 200  # sessions, O4
SHARE_COST = 1e-4  # of the shares traded, a side, O3
MIN_T, MIN_T_ADD = 2.0, 2.58
EVENTS_FROM = "2016-01-01"
PERIODS = dict.fromkeys(HOLD, old.PERIODS) | {O2: [("2016", "2019"), ("2020", "2025")]}
STATEMENTS = Path("configs/calendar/fomc_statements.yaml")
# O5
MONTH, WORST, SMALLER, MAX_LUCK, BLOCK, DRAWS = 21, 0.05, 0.9, 0.005, 63, 2000
# O4
ACCOUNTS, YEAR_TRADES, TRADE_BLOCK, PATHS = (1000, 5000, 10000), 50, 10, 2000
KEY = old.KEY


# ---------------------------------------------------------------- choosing the contracts
def out_of_the_money(d: pd.DataFrame, atm: pd.DataFrame) -> pd.DataFrame:
    """Quoted out-of-the-money options of each date's expiry in `atm`, with their delta (absolute value)."""
    x = d[d["expiration"].to_numpy() == atm["expiration"].reindex(d["date"]).to_numpy()]
    f = atm["forward"].reindex(x["date"]).to_numpy()
    sign = np.where(x["type"] == "c", 1.0, -1.0)
    keep = (sign * (x["strike"].to_numpy() - f) > 0) & (x["bid"].to_numpy() > 0)
    x = x[keep]
    return x.assign(delta=np.abs(deltas(x, f[keep])))


def deltas(x: pd.DataFrame, forward: np.ndarray) -> np.ndarray:
    """Black-76 deltas (puts negative) at each option's own volatility, from the middle price."""
    k, t, sign = x["strike"].to_numpy(), x["dte"].to_numpy() / 365, np.where(x["type"] == "c", 1.0, -1.0)
    vol = old.black_vol(((x["bid"] + x["ask"]) / 2).to_numpy(), forward, k, t, sign)
    return sign * norm.cdf(sign * (np.log(forward / k) / (vol * np.sqrt(t)) + vol * np.sqrt(t) / 2))


def closest(x: pd.DataFrame, right: str, delta: float) -> pd.DataFrame:
    y = x[x["type"] == right]
    y = y.assign(gap=(y["delta"] - delta).abs()).sort_values(["date", "gap", "strike"])
    return y.groupby("date").first()[["expiration", "strike"]]


def select(d: pd.DataFrame, spot: pd.Series, events: pd.DatetimeIndex) -> pd.DataFrame:
    """One row a leg for every rule and decision date, from that date's quotes alone; side +1 is bought."""
    near = old.at_the_money(d, old.nearest_expiry(d, old.NEAR), spot)
    far = old.at_the_money(d, old.nearest_expiry(d, old.FAR), spot)
    gap = near["vol"] - far["vol"].reindex(near.index)  # no far expiry: neither up nor down
    trend = (spot > spot.rolling(AVERAGE).mean()).reindex(near.index, fill_value=False)
    always = pd.Series(True, near.index)
    x, y = out_of_the_money(d, near), out_of_the_money(d, far)
    atm = near[["expiration", "strike"]]
    is_event = pd.Series(near.index.isin(events), near.index)
    plan = [
        (O1, gap > 0, [("p", -1, closest(x, "p", 0.25)), ("p", 1, closest(x, "p", 0.10))]),
        (O2, is_event, [("c", 1, atm), ("p", 1, atm)]),
        (O3, always, [("p", -1, closest(x, "p", 0.25)), ("c", 1, closest(x, "c", 0.25))]),
        (O4, trend, [("c", 1, closest(x, "c", 0.50)), ("c", -1, closest(x, "c", 0.25))]),
        (O5, gap < 0, [("p", 1, closest(y, "p", 0.10))]),
    ]
    out = []
    for rule, when, legs in plan:
        both = pd.concat([c["strike"] for *_, c in legs], axis=1, sort=True).dropna()
        same = both.nunique(axis=1) < len(legs)
        dates = both.index if rule == O2 else both.index[~same]
        dates = dates[when.reindex(dates).to_numpy(dtype=bool)]
        for right, side, chosen in legs:
            leg = chosen.loc[dates].reset_index(names="decision")
            out.append(leg.assign(rule=rule, type=right, side=side))
    return pd.concat(out, ignore_index=True)


def events_of(
    statements: Iterable[Any], market: pd.DatetimeIndex, quoted: pd.DatetimeIndex
) -> pd.DatetimeIndex:
    """Decision dates of O2: three sessions before each statement, so that the fill is two and the exit one
    session before. Dropped when any of the three sessions has no quotes."""
    out = []
    for day in pd.to_datetime(list(statements)):
        place = market.get_indexer([day])[0]
        if place >= 3 and market[place - 3 : place].isin(quoted).all():
            out.append(market[place - 3])
    return pd.DatetimeIndex(out)


# ---------------------------------------------------------------- following their quotes
def position_deltas(rows: pd.DataFrame, d: pd.DataFrame, spot: pd.Series) -> np.ndarray:
    """Delta of each contract of `rows` on its date, from that date's quotes; NaN without a quote."""
    pairs = rows[["date", "expiration"]].drop_duplicates()
    rank = pairs.groupby("date").cumcount()
    parts = []
    for n in range(int(rank.max()) + 1 if len(pairs) else 0):  # at_the_money takes one expiry a date
        a = old.at_the_money(d, pairs[rank == n].set_index("date")["expiration"], spot)
        parts.append(a.set_index("expiration", append=True)["forward"])
    out = np.full(len(rows), np.nan)
    if parts:
        forward = pd.concat(parts).reindex(pd.MultiIndex.from_frame(rows[["date", "expiration"]])).to_numpy()
        good = np.isfinite(forward) & rows["ask"].notna().to_numpy()
        x = rows[good].assign(dte=(rows["expiration"] - rows["date"]).dt.days[good])
        out[good] = deltas(x, forward[good])
    return out


def assemble(
    frames: Iterable[pd.DataFrame], spot: pd.Series, sessions: pd.DatetimeIndex, events: pd.DatetimeIndex
) -> tuple[pd.DataFrame, pd.Series]:
    """Every opened position by session: step -1 is the decision, 0 the fill, HOLD the exit. `frames` are the
    chains in order of time, for instance a year each. Also the number of positions wanted by rule."""
    done, later = [], pd.DataFrame()
    for frame in frames:
        d = frame[frame["date"].isin(sessions)]
        legs = select(d, spot, events)
        place = sessions.get_indexer(legs["decision"])
        for rule, hold in HOLD.items():
            keep = (legs["rule"] == rule).to_numpy() & (place + 1 + hold < len(sessions))
            steps = [
                legs[keep].assign(step=n, date=sessions[place[keep] + 1 + n]) for n in range(-1, hold + 1)
            ]
            later = pd.concat([later, *steps], ignore_index=True)
        now = later["date"] <= d["date"].max()
        rows = later[now].merge(d[[*KEY, "bid", "ask"]], on=KEY, how="left", validate="many_to_one")
        later = later[~now]
        hedged = (rows["rule"] == O3).to_numpy()
        rows["delta"] = np.nan
        rows.loc[hedged, "delta"] = position_deltas(rows[hedged], d, spot)
        done.append(rows)
    assert later.empty
    path = pd.concat(done, ignore_index=True)
    assert (path["date"] < path["expiration"]).all(), "a position would reach its expiry"
    path["trade"] = path["rule"].str[:2] + path["decision"].dt.strftime("%Y%m%d")
    wanted = path.groupby("rule")["trade"].nunique()
    path["missing"] = path["ask"].isna()
    unfilled = path.loc[(path["step"] == 0) & path["missing"], "trade"]
    path = path[~path["trade"].isin(unfilled)]  # opened only if every leg has a quote at the fill
    contract = ["trade", "side", "type", "strike"]
    path = path.sort_values([*contract, "step"]).reset_index(drop=True)
    columns = ["bid", "ask", "delta"]
    path[columns] = path.groupby(contract, sort=False)[columns].ffill()
    path["spot"] = spot.reindex(path["decision"]).to_numpy()
    size = path[path["step"] == 0].groupby(["rule", "trade"]).size().reset_index(name="legs")
    assert (size["legs"] == size["rule"].map(LEGS)).all()
    return path, wanted


# ---------------------------------------------------------------- real files
def files(symbol: str) -> list[Path]:
    return sorted((old.ROOT / "eod_public" / "repo" / symbol.lower()).glob("options_*.parquet"))


def chains(symbol: str) -> Iterator[pd.DataFrame]:
    """A year at a time, with the first study's filters."""
    for path in files(symbol):
        d = pq.read_table(path, columns=[*KEY, "bid", "ask"]).to_pandas()
        d["date"], d["expiration"] = pd.to_datetime(d["date"]), pd.to_datetime(d["expiration"])
        d["dte"] = (d["expiration"] - d["date"]).dt.days.astype("int16")
        d = d[d["dte"].between(1, old.FAR[2]) & (d["ask"] > 0) & (d["ask"] >= d["bid"])].copy()
        d["type"] = d["type"].str.lower().str[0]
        yield d


def statement_days() -> list[Any]:
    rows = yaml.safe_load(STATEMENTS.read_text(encoding="utf-8"))["statements"]
    assert all(str(r["time"]) >= "10:00" for r in rows)
    return [r["date"] for r in rows]


def build(symbol: str) -> None:
    market = pd.DatetimeIndex(old.closes(symbol).index)
    days: set[str] = set()
    for path in files(symbol):
        column = pq.read_table(path, columns=["date"], read_dictionary=["date"]).column(0)
        days |= set(column.unique().to_pylist())
    quoted = pd.DatetimeIndex(sorted(pd.to_datetime(list(days))))
    sessions = quoted[quoted.isin(market)]
    statements = [x for x in statement_days() if sessions[3] < pd.Timestamp(x) <= sessions[-1]]
    events = events_of(statements, market, sessions)
    path, wanted = assemble(chains(symbol), old.closes(symbol)["close"], sessions, events)
    path.to_parquet(old.ROOT / f"second_{symbol}.parquet")
    pd.DataFrame({"session": sessions}).to_parquet(old.ROOT / f"second_{symbol}_sessions.parquet")
    print(f"{symbol} {sessions[0].date()} to {sessions[-1].date()}: {len(sessions)} sessions, "
          f"{len(quoted) - len(sessions)} quoted days not in the price file; "
          f"{len(statements)} statements, {len(events)} with quotes on all three sessions")  # fmt: skip
    held, g = path[path["step"] >= 0], path.groupby("rule")
    exits = held[held["step"] == held["rule"].map(HOLD)]
    count = pd.DataFrame({
        "wanted": wanted, "opened": g["trade"].nunique(), "first": g["decision"].min().dt.date,
        "last": g["decision"].max().dt.date,
        "missing_marks": held.groupby("rule")["missing"].mean().round(4),
        "missing_exits": exits.groupby("rule")["missing"].mean().round(4),
    })  # fmt: skip
    print(count.to_string())
    print("O3 legs without a delta:", int(held.loc[held["rule"] == O3, "delta"].isna().sum()))
    same_as_first_study(symbol, path)


def same_as_first_study(symbol: str, path: pd.DataFrame) -> None:
    """O1 must be P1's trades on a subset of its days, with the same quotes."""
    p1 = pd.read_parquet(old.ROOT / f"strategies_{symbol}.parquet")
    p1 = p1[p1["rule"] == "P1_put_spread"]
    key = ["decision", "type", "side", "expiration", "strike", "step"]
    both = path[(path["rule"] == O1) & (path["step"] >= 0)].merge(
        p1[[*key, "bid", "ask"]], on=key, how="left", suffixes=("", "_first")
    )
    same = (both["bid"] == both["bid_first"]) & (both["ask"] == both["ask_first"])
    print(f"O1 rows equal to P1's in the first study: {same.mean():.2%} of {len(both)}")


# ---------------------------------------------------------------- profit
def account(
    path: pd.DataFrame, rule: str, price: pd.DataFrame, bill: pd.Series, start: Any, end: Any, lag: int = 1
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Daily excess returns on HOLD x the shares' value (0x, 1x, 2x costs), and one row a trade in dollars a
    contract. O3 owns minus the options' delta in shares: traded at a session's close, with the delta seen
    `lag` sessions before."""
    hold = HOLD[rule]
    p = path[path["rule"] == rule].copy()
    p["value"] = p["side"] * (p["bid"] + p["ask"]) / 2
    p["fee"] = np.where(p["step"].isin([0, hold]), (p["ask"] - p["bid"]) / 2 + old.FEE, 0.0)
    p["delta"] = p["side"] * p["delta"]
    t = p.groupby(["trade", "step"]).agg(
        decision=("decision", "first"), date=("date", "first"), spot=("spot", "first"),
        value=("value", "sum"), cost=("fee", "sum"), delta=("delta", lambda s: s.sum(min_count=LEGS[rule])),
    ).reset_index()  # fmt: skip
    g = t.groupby("trade")
    owned = t["step"] >= 1
    known = bill.reindex(price.index, method="ffill").shift(1).bfill() / 100  # the yield of the day before
    interest = known.reindex(t["date"]).to_numpy() * (t["date"] - g["date"].shift(1)).dt.days / 360
    before = g["value"].shift(1)
    t["pnl"] = (t["value"] - before * (1 + interest)).where(owned, 0.0)
    if rule == O3:
        close, total = (
            pd.Series(price[c].reindex(t["date"]).to_numpy(), t.index) for c in ("close", "total")
        )
        t["shares"] = (-g["delta"].shift(lag)).where(t["step"].between(0, hold - 1), 0.0)
        had = g["shares"].shift(1).fillna(0.0)
        value_before = close.groupby(t["trade"]).shift(1)
        growth = total / total.groupby(t["trade"]).shift(1) - 1 - interest
        t["pnl"] += (had * value_before * growth).where(owned, 0.0)
        t["cost"] += (t["shares"] - had).abs() * close * SHARE_COST
    assert not t[["pnl", "cost", "spot"]].isna().any().any(), rule
    days = pd.DatetimeIndex(price.index[(price.index >= start) & (price.index <= end)])
    t = t[t["step"] >= 0]
    assert t["date"].isin(days).all()
    scaled = t[["pnl", "cost"]].div(t["spot"] * hold, axis=0).groupby(t["date"]).sum()
    scaled = scaled.reindex(days, fill_value=0.0)
    daily = pd.DataFrame({f"{n}x": scaled["pnl"] - n * scaled["cost"] for n in range(3)})
    trades = t.groupby("trade").agg(
        decision=("decision", "first"), entry=("date", "first"), spot=("spot", "first"),
        premium=("value", "first"), entry_cost=("cost", "first"), pnl=("pnl", "sum"), cost=("cost", "sum"),
    )  # fmt: skip
    trades[["premium", "entry_cost", "pnl", "cost"]] *= 100
    return daily, trades


def load(symbol: str, rule: str, lag: int = 1) -> tuple[pd.DataFrame, pd.DataFrame, pd.Series]:
    """`account` on the built files, with the shares' excess return on the same sessions. The sample starts
    when the rule could first trade, not at its first trade, so idle time counts."""
    path = pd.read_parquet(old.ROOT / f"second_{symbol}.parquet", filters=[("rule", "==", rule)])
    sessions = pd.read_parquet(old.ROOT / f"second_{symbol}_sessions.parquet")["session"]
    price = old.closes(symbol)
    start = sessions.iloc[1]
    if rule == O2:
        start = max(start, pd.Timestamp(EVENTS_FROM))
    if rule == O4:
        ready = price["close"].rolling(AVERAGE).mean().first_valid_index()
        start = max(start, sessions[sessions > ready].iloc[0])
    bill = first.history()["TBILL"].dropna()
    daily, trades = account(path, rule, price, bill, start, sessions.iloc[-1], lag)
    trades["phase"] = pd.Index(sessions).get_indexer(trades["decision"]) % HOLD[rule]
    shares = old.share_excess(symbol, pd.DatetimeIndex(daily.index))
    assert shares.notna().all()
    return daily, trades, shares


# ---------------------------------------------------------------- O4: what one contract does to an account
def risk_table(trades: pd.DataFrame, price_now: float) -> dict[str, float]:
    """Per dollar of premium at risk (what was paid, spread and fees included), and in dollars at today's
    share price, one position at a time from each of the five starting days."""
    net = trades["pnl"] - trades["cost"]
    at_risk = trades["premium"] + trades["entry_cost"]
    per_dollar, dollars = net / at_risk, net / trades["spot"] * price_now
    runs, lost = [], {a: [] for a in ACCOUNTS}
    rng = np.random.default_rng(0)
    for _, x in dollars.groupby(trades["phase"]):
        losing = (x <= 0).astype(int)
        runs.append(int(losing.groupby((losing == 0).cumsum()).sum().max()))
        starts = rng.integers(0, len(x) - TRADE_BLOCK + 1, size=(PATHS, YEAR_TRADES // TRADE_BLOCK))
        order = (starts[..., None] + np.arange(TRADE_BLOCK)).reshape(PATHS, -1)
        low = x.to_numpy()[order].cumsum(axis=1).min(axis=1)
        for a in ACCOUNTS:
            lost[a].append(float((low <= -a / 2).mean()))
    return {
        "per_dollar_mean": float(per_dollar.mean()), "per_dollar_median": float(per_dollar.median()),
        "per_dollar_worst": float(per_dollar.min()), "worst_trade_now": float(dollars.min()),
        "at_risk_now": float((at_risk / trades["spot"]).mean() * price_now), "longest_losing_run": max(runs),
        **{f"half_lost_{a}": float(np.mean(v)) for a, v in lost.items()},
    }  # fmt: skip


# ---------------------------------------------------------------- O5: is it better than owning less SPY?
def bad_month(r: np.ndarray) -> float:
    """Average of the worst 5% of the 21-session returns (overlapping, simple sums)."""
    total = np.cumsum(np.insert(r, 0, 0.0))
    months = total[MONTH:] - total[:-MONTH]
    return float(np.partition(months, n := max(int(len(months) * WORST), 1))[:n].mean())


def fall(r: pd.Series) -> float:
    return float(old.max_drawdown((1 + r).cumprod()))


def insurance(r: pd.Series, spy: pd.Series, weight: float | None = None) -> dict[str, float]:
    """The insured position against a constant SPY weight, by default the one with the same average return."""
    w = max(float(r.mean() / spy.mean()), 0.0) if weight is None else weight
    return {"weight": w, "mean_year": float(252 * r.mean()),
            "weighted_mean_year": float(252 * w * spy.mean()),
            "fall": fall(r), "weighted_fall": fall(w * spy), "month": bad_month(r.to_numpy()),
            "weighted_month": bad_month(w * spy.to_numpy())}  # fmt: skip


def luck(r: pd.Series, spy: pd.Series, weight: float) -> float:
    """Share of resampled histories (blocks of a quarter) in which the insured bad month is no better."""
    a, b = r.to_numpy(), weight * spy.to_numpy()
    rng, worse = np.random.default_rng(0), 0
    for _ in range(DRAWS):
        starts = rng.integers(0, len(a) - BLOCK + 1, size=len(a) // BLOCK + 1)
        order = (starts[:, None] + np.arange(BLOCK)).ravel()[: len(a)]
        worse += bad_month(a[order]) <= bad_month(b[order])
    return worse / DRAWS


def smaller(x: dict[str, float], factor: float = 1.0) -> bool:
    """Are both the deepest fall and the bad month smaller than `factor` times those of the plain weight?"""
    return x["fall"] > factor * x["weighted_fall"] and x["month"] > factor * x["weighted_month"]


# ---------------------------------------------------------------- the registered study
def study_rule(rule: str, run_id: str = "") -> dict[str, Any]:
    daily, trades, spy = load("SPY", rule)
    twins = {s: load(s, rule) for s in old.SYMBOLS[1:]}
    if rule == O5:  # the puts on top of the shares
        daily = daily.add(spy, axis=0)
        twins = {s: (d.add(own, axis=0), t, own) for s, (d, t, own) in twins.items()}
    gross, one, two = (first.compare(daily[c], spy) for c in ("0x", "1x", "2x"))
    periods = {f"{a}-{b}": first.compare(daily["1x"][a:b], spy[a:b]) for a, b in PERIODS[rule]}
    others = {s: first.compare(d["1x"], own) for s, (d, _, own) in twins.items()}
    net = trades["pnl"] - trades["cost"]
    stats = {"trades": len(trades), "gross": trades["pnl"].mean(), "cost": trades["cost"].mean(),
             "net": net.mean(), "won": (net > 0).mean(), "worst": net.min(),
             "premium": trades["premium"].mean()}  # fmt: skip
    metrics: dict[str, Any] = {
        "gross": gross, "1x": one, "2x": two, "periods": periods, "twins": others, "trade": stats,
        "max_drawdown": old.max_drawdown(1 + daily["1x"].cumsum()), "worst_day": daily["1x"].min(),
        "skew": old.moments(daily["1x"])[0], "by_year": daily["1x"].groupby(daily.index.year).sum().to_dict(),
    }  # fmt: skip
    row = {"from": daily.index[0].date(), "sharpe gross": gross["sharpe"], "1x": one["sharpe"],
           "2x": two["sharpe"], "SPY": one["spy_sharpe"], "paired t": one["paired_t"], "beta": one["beta"],
           "alpha t gross": gross["alpha_t"], "alpha t": one["alpha_t"],
           **{k: v["alpha_t"] for k, v in (periods | others).items()}, **stats}  # fmt: skip
    if rule == O5:
        i1 = insurance(daily["1x"], spy)
        i2 = insurance(daily["2x"], spy)
        parts = {k: insurance(daily["1x"][a:b], spy[a:b], i1["weight"])
                 for k, (a, b) in zip(periods, PERIODS[rule], strict=True)}  # fmt: skip
        own = {s: insurance(d["1x"], x) for s, (d, _, x) in twins.items()}
        chance = luck(daily["1x"], spy, i1["weight"])
        checks = {
            "ten_percent_smaller_risk": i1["weight"] > 0 and smaller(i1, SMALLER),
            "not_luck": chance <= MAX_LUCK,
            "smaller_risk_2x": i2["weight"] > 0 and smaller(i2),
            "better_month_every_period": all(x["month"] > x["weighted_month"] for x in parts.values()),
            "smaller_risk_twins": all(x["weight"] > 0 and smaller(x) for x in own.values()),
        }  # fmt: skip
        metrics["insurance"] = {
            "1x": i1, "2x": i2, "luck": chance, "periods": parts, "twins": own,
            "same_beta": insurance(daily["1x"], spy, one["beta"]),
        }  # fmt: skip
        row |= {**{f"1x {k}": v for k, v in i1.items()}, "luck": chance}
    else:
        checks = {
            "replaces_spy_sharpe": one["sharpe"] > one["spy_sharpe"],
            "replaces_spy_paired_t": one["paired_t"] >= MIN_T, "replaces_spy_2x": two["sharpe"] > 0,
            "adds_t": one["alpha_t"] >= MIN_T_ADD, "adds_2x": two["alpha_bps"] > 0,
            "adds_every_period": all(p["alpha_bps"] > 0 for p in periods.values()),
            "adds_twins": all(p["alpha_bps"] > 0 for p in others.values()),
        }  # fmt: skip
        near_by = pd.concat([spy, spy.shift(1), spy.shift(-1)], axis=1).dropna()
        m = np.column_stack([np.ones(len(near_by)), near_by.to_numpy()])
        row["alpha t gross, 3 days"] = first.newey_west(daily["0x"].reindex(near_by.index).to_numpy(), m)[0]
        metrics["gross_alpha_t_three_days"] = row["alpha t gross, 3 days"]
    if rule == O3:  # a diagnostic, not a way to pass
        same = first.compare(load("SPY", rule, lag=0)[0]["0x"], spy)
        metrics["gross_hedged_at_the_same_close"] = same
        row["alpha t gross, same-close hedge"] = same["alpha_t"]
    if rule == O4:
        metrics["account"] = risk_table(
            trades, float(old.closes("SPY")["close"].loc[: daily.index[-1]].iloc[-1])
        )
        row |= metrics["account"]
    config = {
        "journal": "2026-12-22-options-second-batch", "rule": rule, "near": old.NEAR, "far": old.FAR,
        "hold": HOLD[rule], "fee_a_contract": old.FEE * 100, "share_cost": SHARE_COST, "average": AVERAGE,
        "events_from": EVENTS_FROM, "min_t": [MIN_T, MIN_T_ADD],
        "insurance": [MONTH, WORST, SMALLER, MAX_LUCK, BLOCK, DRAWS],
        "account": [ACCOUNTS, YEAR_TRADES, TRADE_BLOCK, PATHS],
    }  # fmt: skip
    frame = daily.assign(spy=spy)
    label = rule.lower()
    first.register(
        f"options_spy_{label}", "options:eod_quotes", config, metrics, checks, frame,
        {f"options_{s.lower()}_{label}": d["1x"] for s, (d, _, _) in twins.items()}, {"trades": trades},
        frame, run_id=run_id,
    )  # fmt: skip
    return row


def study(which: str = "", run_id: str = "") -> None:
    rules = [r for r in HOLD if r.startswith(which)]
    if not rules or (run_id and len(rules) != 1):
        raise SystemExit("name one rule, O1 to O5")
    rows = {rule: study_rule(rule, run_id) for rule in rules}
    for rule, row in rows.items():
        print(f"\n{rule}")
        print(pd.Series({k: round(v, 3) if isinstance(v, float) else v for k, v in row.items()}).to_string())


# ---------------------------------------------------------------- made-up data with known answers
def made_up() -> tuple[pd.DataFrame, pd.Series, pd.DatetimeIndex, pd.Series]:
    """Chains priced by Black-76 with no interest: a spread of 4 cents, weekly expiries, strikes a dollar
    apart. The price is above its average first and below it later; the curve turns every seven sessions."""
    days = pd.bdate_range("2019-01-01", periods=310)
    spot = pd.Series(100 + 3 * np.sin(np.arange(310) / 4), days)
    spot.iloc[270:] -= 8
    sessions = pd.DatetimeIndex(days[230:])
    down = pd.Series((np.arange(len(sessions)) // 7) % 2 == 0, sessions)
    fridays = pd.date_range(sessions[0], sessions[-1] + pd.Timedelta(days=130), freq="W-FRI")
    rows = pd.MultiIndex.from_product([sessions, fridays, np.arange(60.0, 141.0), ["c", "p"]], names=KEY)
    d = rows.to_frame(index=False)
    d["dte"] = (d["expiration"] - d["date"]).dt.days
    d = d[d["dte"].between(1, 130)].reset_index(drop=True)
    vol = 0.25 + np.where(down.reindex(d["date"]), -1, 1) * (d["dte"].to_numpy() - 60) / 1000
    f, k, t = spot.reindex(d["date"]).to_numpy(), d["strike"].to_numpy(), d["dte"].to_numpy() / 365
    sign = np.where(d["type"] == "c", 1.0, -1.0)
    d1 = np.log(f / k) / (vol * np.sqrt(t)) + vol * np.sqrt(t) / 2
    middle = sign * (f * norm.cdf(sign * d1) - k * norm.cdf(sign * (d1 - vol * np.sqrt(t))))
    d["bid"], d["ask"], d["true"] = np.maximum(middle - 0.02, 0.0), middle + 0.02, norm.cdf(sign * d1)
    return d, spot, sessions, down


def check_choice() -> None:
    d, spot, sessions, down = made_up()
    market = pd.DatetimeIndex(spot.index)
    events = events_of([sessions[20], sessions[41]], market, sessions)
    assert list(events) == [sessions[17], sessions[38]]
    gap = sessions.delete(18)  # no quotes two sessions before the statement: no trade, not a later one
    assert list(events_of([sessions[20], sessions[41]], market, gap)) == [sessions[38]]
    assert len(events_of(["2019-12-25", "2030-01-02"], market[market != "2019-12-25"], sessions)) == 0

    path, wanted = assemble([d], spot, sessions, events)
    decided = path[path["step"] == -1]
    by_rule = dict(iter(decided.groupby("rule")))
    usable = {r: sessions[: len(sessions) - 1 - h] for r, h in HOLD.items()}
    high = (spot > spot.rolling(200).mean()).reindex(sessions)
    assert set(by_rule[O1]["decision"]) == set(usable[O1][down[usable[O1]]])  # near above far
    assert set(by_rule[O5]["decision"]) == set(usable[O5][~down[usable[O5]]])
    assert set(by_rule[O4]["decision"]) == set(usable[O4][high[usable[O4]]])
    assert 0 < by_rule[O4]["decision"].nunique() < len(usable[O4])
    assert set(by_rule[O2]["decision"]) == set(events)
    assert by_rule[O3]["decision"].nunique() == wanted[O3] == len(usable[O3])

    # each leg: right, side, days to expiry and the strike whose true delta is the closest
    wants = {(O1, "p", -1): 0.25, (O1, "p", 1): 0.10, (O3, "p", -1): 0.25, (O3, "c", 1): 0.25,
             (O4, "c", 1): 0.50, (O4, "c", -1): 0.25, (O5, "p", 1): 0.10}  # fmt: skip
    seen = {k for k, _ in decided[decided["rule"] != O2].groupby(["rule", "type", "side"])}
    assert seen == set(wants)
    truth = d.set_index(KEY)["true"]
    for (rule, right, side), target in wants.items():
        x = decided[(decided["rule"] == rule) & (decided["type"] == right) & (decided["side"] == side)]
        low, top = old.FAR[1:] if rule == O5 else old.NEAR[1:]
        assert (x["expiration"] - x["date"]).dt.days.between(low, top).all()
        for r in x.iloc[::5].itertuples():
            c = truth.loc[(r.date, r.expiration)].xs(right, level="type")
            c = c[(c.index > spot[r.date]) if right == "c" else (c.index < spot[r.date])]
            assert r.strike == (c - target).abs().idxmin(), (rule, right, side)
    x = by_rule[O2]
    assert x.groupby("trade")["type"].apply(sorted).tolist() == [["c", "p"]] * 2
    assert (x["side"] == 1).all()
    assert ((x["strike"] - x["spot"]).abs() <= 0.5).all()

    # O1 is the first study's P1
    p1 = old.legs_of(d, spot)
    p1 = p1[(p1["rule"] == "P1_put_spread") & p1["decision"].isin(by_rule[O1]["decision"])]
    key = ["decision", "side", "expiration", "strike"]
    assert len(p1) == len(by_rule[O1]) == len(p1.merge(by_rule[O1][key], on=key))


def check_path() -> None:
    d, spot, sessions, _ = made_up()
    market, events = pd.DatetimeIndex(spot.index), sessions[[17, 38]]
    path, wanted = assemble([d], spot, sessions, events)

    # timing, and the delta used for hedging (where the made-up bid is not cut off at zero)
    for r, h in HOLD.items():
        x = path[path["rule"] == r]
        assert (sessions.get_indexer(x["date"]) - sessions.get_indexer(x["decision"]) == x["step"] + 1).all()
        assert (x.groupby("trade")["step"].max() == h).all()
    x = path[(path["rule"] == O3) & (path["bid"] > 0)].merge(d[[*KEY, "true"]], on=KEY)
    assert len(x) > 900
    assert np.allclose(x["delta"], x["true"] * np.where(x["type"] == "c", 1, -1), atol=1e-3)

    # a year at a time gives the same as all at once
    parts = [d[d["date"] < sessions[30]], d[d["date"] >= sessions[30]]]
    pd.testing.assert_frame_equal(assemble(parts, spot, sessions, events)[0], path)

    # nothing up to a date depends on what comes after it
    cut = sessions[40]
    rng = np.random.default_rng(1)
    after = d["date"] > cut
    noise = d.copy()
    noise.loc[after, "bid"] = rng.uniform(0.1, 5, after.sum())
    noise.loc[after, "ask"] = noise.loc[after, "bid"] + 0.5
    other = spot.copy()
    other[other.index > cut] *= rng.uniform(0.5, 1.5, (other.index > cut).sum())
    again, _ = assemble([noise], other, sessions, events)
    a, b = (x[x["date"] <= cut].reset_index(drop=True) for x in (path, again))
    pd.testing.assert_frame_equal(a, b)

    # missing quotes: none at the fill, no trade; none later, the last quote; none at the exit, the same
    key = ["date", "expiration", "strike", "type"]
    trade = path[(path["rule"] == O1) & (path["decision"] == sessions[0]) & (path["side"] == -1)]
    for step in (0, 2, 5):
        gone = trade[trade["step"] == step][key]
        holes = d.merge(gone, how="left", on=key, indicator=True)
        holes = holes[holes["_merge"] == "left_only"].drop(columns="_merge")
        x, want = assemble([holes], spot, sessions, events)
        x = x[(x["trade"] == trade["trade"].iloc[0]) & (x["side"] == -1)].set_index("step")
        assert want[O1] == wanted[O1]
        assert len(x) == (0 if step == 0 else 7)
        if step:
            assert x["missing"].tolist() == [n == step for n in range(-1, 6)]
            assert x.loc[step, "ask"] == x.loc[step - 1, "ask"]

    # expiry: no rule can hold an option to it
    refused = ""
    with patch.dict(HOLD, {O1: 30}):
        try:
            assemble([d], spot, sessions, events)
        except AssertionError as error:
            refused = str(error)
    assert "expiry" in refused

    # the whole way: with prices at the model's middle, fills are at the quotes of the right sessions
    price = pd.DataFrame({"close": spot, "total": spot})
    daily, trades = account(path, O1, price, pd.Series(0.0, market), sessions[1], sessions[-1])
    q = d.set_index(KEY)
    x = path[(path["rule"] == O1) & (path["decision"] == sessions[1]) & (path["step"] == -1)].set_index(
        "side"
    )
    sold, bought = ((x.loc[s, "expiration"], x.loc[s, "strike"], "p") for s in (-1, 1))
    cash = (q.loc[(sessions[2], *sold), "bid"] - q.loc[(sessions[2], *bought), "ask"]
            - q.loc[(sessions[7], *sold), "ask"] + q.loc[(sessions[7], *bought), "bid"])  # fmt: skip
    t = trades.loc[x["trade"].iloc[0]]
    assert np.isclose(t["pnl"] - t["cost"], 100 * cash - 0.28)
    assert np.isclose(daily["1x"].sum(), ((trades["pnl"] - trades["cost"]) / 500 / trades["spot"]).sum())


def by_hand(rule: str, legs: list[tuple[str, int, list[tuple[float, float]]]], net_delta: list[float]) -> Any:
    """One trade with quotes given from the decision on. Net delta is put on the first leg."""
    days = pd.bdate_range("2020-01-06", periods=HOLD[rule] + 2)  # a Monday
    rows = [
        {"rule": rule, "trade": "x", "decision": days[0], "step": n - 1, "date": days[n], "type": right,
         "side": side, "bid": bid, "ask": ask, "spot": 100.0, "delta": side * net_delta[n] if i == 0 else 0.0}
        for i, (right, side, quotes) in enumerate(legs) for n, (bid, ask) in enumerate(quotes)
    ]  # fmt: skip
    return pd.DataFrame(rows), days


def check_profit() -> None:
    # sold at 2.00, bought at 0.60: 1.40 in. Bought back at 1.20, sold at 0.20: 1.00 out. Four fees: 0.28
    sold = [(9, 9.5), (2.0, 2.1), (2.1, 2.2), (2.1, 2.2), (2.1, 2.2), (2.1, 2.2), (1.0, 1.2)]
    bought = [(5, 5.5), (0.5, 0.6), (0.5, 0.6), (0.5, 0.6), (0.5, 0.6), (0.5, 0.6), (0.2, 0.3)]
    path, days = by_hand(O1, [("p", -1, sold), ("p", 1, bought)], [0.0] * 7)
    flat = pd.DataFrame({"close": 100.0, "total": 100.0}, days)
    daily, trades = account(path, O1, flat, pd.Series(0.0, days), days[1], days[-1])
    assert np.isclose(trades["pnl"].iloc[0], 65)
    assert np.isclose(trades["cost"].iloc[0], 25.28)
    assert np.isclose(trades["premium"].iloc[0], -150)
    assert np.allclose(daily["0x"] * 500, [0, -0.1, 0, 0, 0, 0.75])
    assert np.allclose(daily.sum() * 500, [0.65, 0.65 - 0.2528, 0.65 - 2 * 0.2528])
    assert np.isclose(daily["1x"].iloc[0] * 500, -(0.05 + 0.05 + 2 * 0.0007))
    # the credit of 1.50 (then 1.60) earns 3.6% / 360 a day; Friday to Monday counts three
    daily, _ = account(path, O1, flat, pd.Series(3.6, days), days[1], days[-1])
    assert np.isclose(daily["0x"].sum() * 500, 0.65 + 1e-4 * (1.5 + 1.6 + 1.6 + 3 * 1.6 + 1.6))

    # hedge: the options never change; the net delta seen is 0.5, 0.5, 0.6, 0.4, 0.4, 0.4 from the decision on
    still = [(1.0, 1.0)] * 7
    legs = [("p", -1, still), ("c", 1, still)]
    path, days = by_hand(O3, legs, [0.5, 0.5, 0.6, 0.4, 0.4, 0.4, 0.4])
    close = [99.0, 100.0, 101.0, 102.0, 102.0, 103.0, 105.0]
    price = pd.DataFrame({"close": close, "total": close}, days)
    none = pd.Series(0.0, days)
    daily, trades = account(path, O3, price, none, days[1], days[-1])
    # shares after each close: -0.5, -0.5, -0.6, -0.4, -0.4, 0
    assert np.allclose(daily["0x"] * 500, [0, -0.5, -0.5, 0, -0.4, -0.8])
    traded = 0.5 * 100 + 0.1 * 102 + 0.2 * 102 + 0.4 * 105
    assert np.isclose(trades["cost"].iloc[0], 100 * (4 * 0.0007 + 1e-4 * traded))
    assert np.isclose((daily["1x"] - daily["2x"]).sum() * 500, 4 * 0.0007 + 1e-4 * traded)
    same = account(path, O3, price, none, days[1], days[-1], lag=0)[0]
    assert np.allclose(same["0x"] * 500, [0, -0.5, -0.6, 0, -0.4, -0.8])
    # short shares pay the dividend and earn interest on the sale
    paid = pd.DataFrame({"close": 100.0, "total": [100, 100, 101, 101, 101, 101, 101]}, days)
    daily, _ = account(path, O3, paid, none, days[1], days[-1])
    assert np.allclose(daily["0x"] * 500, [0, -0.5, 0, 0, 0, 0])
    flat = pd.DataFrame({"close": 100.0, "total": 100.0}, days)
    daily, _ = account(path, O3, flat, pd.Series(3.6, days), days[1], days[-1])
    assert np.isclose(daily["0x"].sum() * 500, 1e-2 * (0.5 + 0.5 + 0.6 + 3 * 0.4 + 0.4))
    # calls that move like the shares, hedged with a delta of one, make nothing
    moving = [(c, c) for c in close]
    path, days = by_hand(O3, [("c", 1, moving), ("p", -1, still)], [1.0] * 7)
    daily, _ = account(path, O3, price, none, days[1], days[-1])
    assert np.allclose(daily["0x"], 0)


def check_judges() -> None:
    # O4: ten dollars at risk and all of it lost, or all of it won, each time
    n = 200
    trades = pd.DataFrame({"pnl": -90.0, "cost": 10.0, "premium": 95.0, "entry_cost": 5.0, "spot": 100.0,
                           "phase": np.arange(n) % 5}, range(n))  # fmt: skip
    t = risk_table(trades, 100.0)
    assert [t["per_dollar_mean"], t["worst_trade_now"], t["longest_losing_run"]] == [-1, -100, 40]
    assert [t[f"half_lost_{a}"] for a in ACCOUNTS] == [1, 1, 1]  # fifty losses of $100 are $5,000
    assert [risk_table(trades, 50.0)[f"half_lost_{a}"] for a in ACCOUNTS] == [1, 1, 0]
    assert risk_table(trades.assign(pnl=110.0), 100.0)["half_lost_1000"] == 0

    # O5: half of SPY is no insurance; losing half as much only on bad days is
    days = pd.bdate_range("2010-01-01", periods=2000)
    spy = pd.Series(np.random.default_rng(3).normal(0.0005, 0.01, 2000), days)
    x = insurance(0.5 * spy, spy)
    assert np.isclose(x["weight"], 0.5)
    assert np.isclose(x["fall"], x["weighted_fall"])
    assert np.isclose(x["month"], x["weighted_month"])
    assert not smaller(insurance(0.5 * spy, spy), SMALLER)
    capped = spy.clip(lower=-0.01)
    capped = capped - capped.mean() + 0.8 * spy.mean()  # the premium
    x = insurance(capped, spy)
    assert np.isclose(x["weight"], 0.8)
    crash = pd.Series(0.001, days)
    crash.iloc[100::400] = -0.2
    covered = crash.clip(lower=-0.05) - 0.0003
    x = insurance(covered, crash)
    assert smaller(x, SMALLER)
    assert luck(covered, crash, x["weight"]) < luck(crash, covered, 1.0)
    assert insurance(-spy, spy)["weight"] == 0
    assert np.isclose(bad_month(np.r_[np.zeros(100), -0.21, np.zeros(100)]), -0.21)


def check_commands() -> None:
    """`build` and `study` on made-up files in a temporary folder; the registry is replaced by a list."""
    d, spot, sessions, _ = made_up()
    price = pd.DataFrame({"close": spot, "total": spot})
    history = pd.DataFrame({"TBILL": 3.6}, price.index)
    half = [("2019-12-01", "2020-01-20"), ("2020-01-21", "2020-12-31")]
    logged: list[tuple[Any, ...]] = []
    said = io.StringIO()
    with (
        TemporaryDirectory() as folder, redirect_stdout(said), np.errstate(all="ignore"),
        patch.object(old, "ROOT", Path(folder)),
        patch.object(old, "closes", lambda _: price), patch.object(first, "history", lambda: history),
        patch.object(first, "register", lambda *a, run_id: logged.append((*a, run_id))),
        patch.dict(PERIODS, dict.fromkeys(HOLD, half)), patch.dict(globals(), {"TRADE_BLOCK": 2}),
        patch.dict(globals(), {"statement_days": lambda: [sessions[20], sessions[41]]}),
    ):  # fmt: skip
        raw = d.drop(columns=["dte", "true"]).assign(type=d["type"].map({"c": "call", "p": "put"}))
        for c in ("date", "expiration"):
            raw[c] = raw[c].dt.strftime("%Y-%m-%d")
        for symbol in old.SYMBOLS:
            where = Path(folder) / "eod_public" / "repo" / symbol.lower()
            where.mkdir(parents=True)
            for year, x in raw.groupby(raw["date"].str[:4]):
                x.to_parquet(where / f"options_{year}.parquet")
            old.build(symbol)
            build(symbol)
        mine = load("SPY", O1)[1]
        theirs = old.returns("SPY", "P1_put_spread")[1]
        theirs = theirs[theirs["entry"].isin(mine["entry"])]
        for c in ("premium", "pnl", "cost"):
            assert np.allclose(mine.sort_values("entry")[c], theirs.sort_values("entry")[c])
        study()
        study("O3", "earlier-run")
    assert said.getvalue().count("equal to P1's in the first study: 100.00%") == 3
    assert [x[0][12:14] for x in logged] == ["o1", "o2", "o3", "o4", "o5", "o3"]
    assert [x[-1] for x in logged] == [""] * 5 + ["earlier-run"]
    for x in logged:
        assert {"1x", "2x"} <= set(x[5].columns)
        assert len(x[6]) == 2
        assert not x[5].isna().any().any()


def check() -> None:
    check_profit()
    check_judges()
    check_choice()
    check_path()
    check_commands()
    print("ok")


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "check":
        check()
    elif command == "build" and len(sys.argv) == 3 and sys.argv[2] in old.SYMBOLS:
        build(sys.argv[2])
    elif command == "study":
        study(*sys.argv[2:4])
    else:
        raise SystemExit(__doc__)
