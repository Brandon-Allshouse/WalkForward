"""The hedged skew held until it expires, journal 2026-12-22-hedged-skew-longer.

Run with the main checkout as the working directory:

    python <this script> check                # made-up quotes with known answers; no real data
    python <this script> build SPY            # chains -> legs and their quotes, a file a year; no profit
    python <this script> costs                # what a day costs, from spreads and share trades; no profit
    python <this script> study [run id]       # registered; the run id completes an interrupted run

`build` stops after about 45 seconds; run it again until it says "complete". Reuses the functions of the
earlier batches. Writes data/options/skew_<symbol>_*.parquet. The rule is the constants below, part of the
pre-registration.
"""

import importlib.util
import io
import sys
import time
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from unittest.mock import patch

import numpy as np
import pandas as pd
from scipy.stats import norm

_spec = importlib.util.spec_from_file_location(
    "third", Path(__file__).with_name("2026-12-22-options-third-batch.py")
)
assert _spec is not None
assert _spec.loader is not None
third = importlib.util.module_from_spec(_spec)
sys.modules["third"] = third
_spec.loader.exec_module(third)
expiry, second, old, first = third.expiry, third.second, third.old, third.first

S1 = "S1_hedged_skew_to_expiry"
DELTA = 0.25  # sell this put, buy this call, near expiry (O3's legs)
SLOTS = 32  # the longest life in sessions: 45 calendar days
BORROW = 0.003  # a year, on the value of short shares; assumed
OPTION_RULES = 26
MIN_T_ADD = round(float(norm.ppf(1 - 0.05 / OPTION_RULES / 2)), 2)
third.MIN_T_ADD = MIN_T_ADD  # its `judge` reads this
LEAD_T = 2.0
CRASHES = (2008, 2020)
STAGES = [(1, 5), (6, 10), (11, 15), (16, SLOTS)]  # sessions after the fill, a diagnostic
TAIL = SLOTS + 4  # sessions of the next year that finish a year's trades
KEY = old.KEY


# ---------------------------------------------------------------- choosing and following the contracts
def forwards(rows: pd.DataFrame, d: pd.DataFrame, spot: pd.Series) -> np.ndarray:
    """Forward price for each row's date and expiry, from put-call parity in that date's quotes."""
    pairs = rows[["date", "expiration"]].drop_duplicates()
    rank = pairs.groupby("date").cumcount()
    parts = []
    for n in range(int(rank.max()) + 1):  # at_the_money takes one expiry a date
        a = old.at_the_money(d, pairs[rank == n].set_index("date")["expiration"], spot)
        parts.append(a.set_index("expiration", append=True)["forward"])
    return pd.concat(parts).reindex(pd.MultiIndex.from_frame(rows[["date", "expiration"]])).to_numpy()


def follow(
    d: pd.DataFrame, spot: pd.Series, market: pd.DatetimeIndex, decisions: pd.DatetimeIndex,
    last: pd.Timestamp,
) -> tuple[pd.DataFrame, pd.Series]:  # fmt: skip
    """Positions decided on `decisions`, from that day's quotes alone, by session of the exchange calendar:
    step -1 is the decision, 0 the fill, `life` the settlement, without a quote. Also the near volatility."""
    today = d[d["date"].isin(decisions)]
    near = old.at_the_money(today, old.nearest_expiry(today, old.NEAR), spot)
    x = second.out_of_the_money(today, near)
    e = expiry.lives(today, market).set_index(["date", "expiration"])
    parts = []
    k = pd.concat(
        [second.closest(x, r, DELTA)["strike"] for r in "pc"], axis=1, keys=["p", "c"], sort=True
    ).dropna()
    k = k.join(near["expiration"]).rename_axis("date").set_index("expiration", append=True)
    k = k.join(e).dropna(subset=["settle"]).reset_index("expiration")
    k = k[k["settle"] <= last]
    for n, (right, side) in enumerate((("p", -1), ("c", 1))):
        parts.append(pd.DataFrame({
            "decision": k.index, "leg": n, "type": right, "side": side, "strike": k[right].to_numpy(),
            "expiration": k["expiration"].to_numpy(), "life": k["life"].astype(int).to_numpy(),
        }))  # fmt: skip
    legs = pd.concat(parts, ignore_index=True)
    assert legs["life"].max() <= SLOTS
    path = legs.loc[legs.index.repeat(legs["life"] + 2)]
    path = path.assign(step=path.groupby(level=0).cumcount() - 1).reset_index(drop=True)
    path["date"] = market[market.get_indexer(path["decision"]) + 1 + path["step"].to_numpy()]
    path = path.merge(d[[*KEY, "bid", "ask"]], on=KEY, how="left", validate="many_to_one")
    path["trade"] = path["decision"].dt.strftime("%Y%m%d")
    unfilled = (path["step"] == 0) & ~((path["bid"] > 0) & path["ask"].notna())
    path = path[~path["trade"].isin(path.loc[unfilled, "trade"])].reset_index(drop=True)
    alive = path["step"] < path["life"]
    path["missing"] = path["ask"].isna() & alive
    path["forward"] = np.where(alive, forwards(path, d, spot), np.nan)
    path["delta"] = np.nan
    good = (alive & ~path["missing"] & path["forward"].notna()).to_numpy()
    rows = path[good].assign(dte=lambda y: (y["expiration"] - y["date"]).dt.days)
    path.loc[good, "delta"] = second.deltas(rows, rows["forward"].to_numpy())
    path = path.sort_values(["trade", "leg", "step"]).reset_index(drop=True)
    columns = ["bid", "ask", "delta", "forward"]
    path[columns] = path.groupby(["trade", "leg"], sort=False)[columns].ffill()
    path["spot"] = spot.reindex(path["decision"]).to_numpy()
    return path, near["vol"]


def step_files(symbol: str, year: str) -> list[Path]:
    return [old.ROOT / f"skew_{symbol}_{year}_{part}.parquet" for part in ("vol", "path")]


def build(symbol: str) -> bool:
    began, sources = time.monotonic(), second.files(symbol)
    price = expiry.prices(symbol)
    market = pd.DatetimeIndex(price.index)
    dates = [expiry.dates_in(p) for p in sources]
    dates = [x[x.isin(market)] for x in dates]
    for i, source in enumerate(sources):
        targets = step_files(symbol, source.stem[-4:])
        if targets[-1].exists():
            continue
        if time.monotonic() - began > third.BUDGET:
            print(f"{symbol}: stopped before {source.stem[-4:]}; run again")
            return False
        parts = [third.quotes(source)]
        if i + 1 < len(sources):
            parts.append(third.quotes(sources[i + 1], str(dates[i + 1][:TAIL][-1].date())))
        d = pd.concat(parts, ignore_index=True)
        d = d[d["date"].isin(market)]
        path, vol = follow(d, price["close"], market, dates[i], dates[-1][-1])
        expiry.save(vol.to_frame(), targets[0])
        expiry.save(path, targets[1])
    span = market[(market >= dates[0][0]) & (market <= dates[-1][-1])]
    expiry.save(pd.DataFrame({"session": span}), old.ROOT / f"skew_{symbol}_sessions.parquet")
    print(f"{symbol}: complete, {len(sources)} years, {span[0].date()} to {span[-1].date()}")
    return True


def read(symbol: str, part: str = "path") -> pd.DataFrame:
    if not (old.ROOT / f"skew_{symbol}_sessions.parquet").exists():
        raise SystemExit(f"build {symbol} first")
    years = [p.stem[-4:] for p in second.files(symbol)]
    return pd.concat([pd.read_parquet(step_files(symbol, y)[part == "path"]) for y in years])


# ---------------------------------------------------------------- profit
def positions(path: pd.DataFrame, price: pd.DataFrame, bill: pd.Series, lag: int = 1) -> pd.DataFrame:
    """One row a trade and session, in dollars a share, before costs and with each cost apart.

    The put is sold and the call bought at the middle; they end at their intrinsic value at the close of the
    settlement. The call is exercised at the close before an ex-dividend day when it is in the money with less
    time value than the dividend. `shares` are held after a session's close: minus the delta seen `lag`
    sessions before, of the legs still open. Shares from exercise are netted with them; the rest is traded."""
    p = path[path["step"] >= -lag].reset_index(drop=True)
    leg = [p["trade"], p["leg"]]
    p["seen"] = p["delta"].groupby(leg).shift(lag)
    p = p[p["step"] >= 0].reset_index(drop=True)
    leg, sign = [p["trade"], p["leg"]], np.where(p["type"] == "c", 1.0, -1.0)
    close = price["close"].reindex(p["date"]).to_numpy()
    inside = np.maximum(sign * (close - p["strike"]), 0.0)
    exercised, final, mid = inside >= expiry.CENT, p["step"] == p["life"], (p["bid"] + p["ask"]) / 2
    due = price["dividend"].shift(-1).fillna(0.0).reindex(p["date"]).to_numpy()
    p["early"] = (p["side"] > 0) & ~final & exercised & (due > 0) & (mid - inside < due) & (p["step"] > 0)
    ended = p["early"] | final
    gone = ended.astype(int).groupby(leg).cumsum() - ended > 0
    known = bill.reindex(price.index, method="ffill").shift(1).bfill() / 100  # the yield of the day before
    days = p["date"].groupby(leg).diff().dt.days.fillna(0)
    interest = known.reindex(p["date"]).to_numpy() * days / 360
    before = mid.groupby(leg).shift(1).where(p["step"] > 0, mid)
    p["options"] = p["side"] * (inside.where(ended, mid) - before * (1 + interest))
    p["spreads"] = ((p["ask"] - p["bid"]) / 2 + old.FEE).where(p["step"] == 0, 0.0)
    p["spreads"] += old.FEE * (ended & exercised)
    p["received"] = (sign * p["side"]).where(ended & exercised, 0.0)
    p["shares"] = (-p["side"] * p["seen"]).where(~ended, 0.0)
    p["interest"], p["days"], p["value"] = interest, days, p["side"] * mid
    assert p.loc[~gone & ~ended, "seen"].notna().all()
    p = p[~gone]
    t = p.groupby(["trade", "step"]).agg(
        date=("date", "first"), spot=("spot", "first"), life=("life", "first"), value=("value", "sum"),
        options=("options", "sum"), spreads=("spreads", "sum"), received=("received", "sum"),
        shares=("shares", "sum"), early=("early", "any"), interest=("interest", "first"),
        days=("days", "first"), forward=("forward", "first"),
    ).reset_index()  # fmt: skip
    g = t.groupby("trade")
    had = g["shares"].shift(1).fillna(0.0)
    t["price"] = price["close"].reindex(t["date"]).to_numpy()
    total = pd.Series(price["total"].reindex(t["date"]).to_numpy(), t.index)
    was, growth = (
        g["price"].shift(1).fillna(0.0),
        (total / total.groupby(t["trade"]).shift(1) - 1).fillna(0.0),
    )
    t["hedge"] = had * was * (growth - t["interest"])
    t["trading"] = (t["shares"] - had - t["received"]).abs() * t["price"] * expiry.SHARE_COST
    t["traded"] = (t["shares"] - had - t["received"]).abs()
    short = -had.clip(upper=0.0) * was
    t["borrowing"], t["rebate"] = short * BORROW * t["days"] / 360, short * t["interest"]
    # the same hedge priced from the options' own quotes: free of dividends, interest and the clock
    at = t["forward"].where(t["step"] < t["life"], t["price"])
    t["hedge_forward"] = (had * (at - at.groupby(t["trade"]).shift(1))).fillna(0.0)
    t["cost"] = t["spreads"] + t["trading"] + t["borrowing"]
    t["pnl"] = t["options"] + t["hedge"]
    assert not t[["pnl", "cost", "hedge_forward", "spot"]].isna().any().any()
    return t


def by_day(t: pd.DataFrame, columns: list[str], days: pd.DatetimeIndex) -> pd.DataFrame:
    """Each trade on 1/SLOTS of the capital, the shares' value at its decision."""
    assert t["date"].isin(days).all()
    x = t[columns].div(t["spot"] * SLOTS, axis=0).groupby(t["date"]).sum()
    return x.reindex(days, fill_value=0.0)


def costs_of(x: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame({f"{n}x": x["pnl"] - n * x["cost"] for n in range(3)})


def load(symbol: str, lag: int = 1) -> tuple[pd.DataFrame, pd.DataFrame, pd.Series, pd.DataFrame]:
    """Daily sums, one row a trade in dollars a contract, the shares' excess return, and `positions`."""
    span = pd.DatetimeIndex(pd.read_parquet(old.ROOT / f"skew_{symbol}_sessions.parquet")["session"])
    t = positions(read(symbol), expiry.prices(symbol), first.history()["TBILL"].dropna(), lag)
    x = by_day(t, ["pnl", "cost", "options", "hedge_forward", "rebate"], span[1:])
    trades = t.groupby("trade").agg(
        entry=("date", "first"), exit=("date", "last"), spot=("spot", "first"), life=("life", "first"),
        premium=("value", "first"), pnl=("pnl", "sum"), cost=("cost", "sum"), spreads=("spreads", "sum"),
        trading=("trading", "sum"), borrowing=("borrowing", "sum"), early=("early", "any"),
    )  # fmt: skip
    trades[["premium", "pnl", "cost", "spreads", "trading", "borrowing"]] *= 100
    shares = old.share_excess(symbol, span[1:])
    assert shares.notna().all()
    return x, trades, shares, t


def costs() -> None:
    """Costs by year from spreads, share trades and borrowing. No profit is printed."""
    for symbol in old.SYMBOLS:
        _, trades, _, _ = load(symbol)
        x = trades[["life", "spreads", "trading", "borrowing", "cost"]].assign(early=trades["early"] * 1.0)
        year = trades["entry"].dt.year.rename("year")
        table = x.groupby(year).mean().assign(trades=x.groupby(year).size())
        table.loc["all"] = [*x.mean(), len(x)]
        table["cost a day"] = table["cost"] / table["life"]
        table["2x a day"] = 2 * table["cost a day"]
        missing = read(symbol)["missing"].mean()
        print(f"\n{symbol}, dollars a contract; quotes missing {missing:.2%}\n{table.round(2).to_string()}")


# ---------------------------------------------------------------- the registered study
def intercept_t(y: pd.Series, *factors: pd.Series) -> float:
    x = pd.concat([y, *factors], axis=1).dropna().to_numpy()
    return float(first.newey_west(x[:, 0], np.column_stack([np.ones(len(x)), x[:, 1:]]))[0])


def diagnostics(symbol: str = "SPY") -> dict[str, float]:
    """Is the gross result real? None of this is a way to pass."""
    x, _, spy, t = load(symbol)
    span, gross, one = pd.DatetimeIndex(x.index), x["pnl"], x["pnl"] - x["cost"]
    vol = read(symbol, "vol")["vol"].reindex(span).ffill()
    change = vol.diff().fillna(0.0)
    calm = ~span.year.isin(CRASHES)
    month = one.groupby(span.to_period("M")).sum()
    out = {
        "gross t": intercept_t(gross, spy),
        "gross t, 3 days": intercept_t(gross, spy, spy.shift(1), spy.shift(-1)),
        "gross t, same-close hedge": intercept_t(load(symbol, lag=0)[0]["pnl"], spy),
        "gross t, hedge at the options' forward": intercept_t(x["options"] + x["hedge_forward"], spy),
        "gross t, volatility and tail out": intercept_t(gross, spy, spy**2, change),
        "loading on volatility, t": float(first.newey_west(
            gross.to_numpy(), np.column_stack([np.ones(len(spy)), spy, change]))[2]),
        "net t, no interest on short sales": intercept_t(one - x["rebate"], spy),
        "net t without crash years": intercept_t(one[calm], spy[calm]),
        "gross t without crash years": intercept_t(gross[calm], spy[calm]),
        "worst month": float(month.min()), "bad month": second.bad_month(one.to_numpy()),
    }  # fmt: skip
    for low, high in STAGES:  # per contract and session, in dollars
        out[f"gross a day, sessions {low}-{high}"] = 100 * t.loc[t["step"].between(low, high), "pnl"].mean()
    return out


def study(run_id: str = "") -> None:
    for symbol in old.SYMBOLS:
        read(symbol)  # stops here if a build is not complete, before anything is logged
    data, trades, spy, _ = load("SPY")
    daily, twins = costs_of(data), {s: load(s) for s in old.SYMBOLS[1:]}
    gross, one, two = (first.compare(daily[c], spy) for c in ("0x", "1x", "2x"))
    periods = {f"{a}-{b}": first.compare(daily["1x"][a:b], spy[a:b]) for a, b in old.PERIODS}
    others = {s: first.compare(costs_of(x)["1x"], own) for s, (x, _, own, _) in twins.items()}
    net = trades["pnl"] - trades["cost"]
    now = float(old.closes("SPY")["close"].loc[: daily.index[-1]].iloc[-1])
    stats = {"trades": len(trades), "life": trades["life"].mean(), "gross": trades["pnl"].mean(),
             "cost": trades["cost"].mean(), "net": net.mean(), "net_median": net.median(),
             "gross_a_day": trades["pnl"].sum() / trades["life"].sum(), "won": (net > 0).mean(),
             "worst": net.min(), "worst_now": (net / trades["spot"]).min() * now,
             "early": trades["early"].mean()}  # fmt: skip
    checks = third.judge(one, two, list(periods.values()), list(others.values()))
    rest = [checks[k] for k in ("adds_2x", "adds_every_period", "adds_twins")]
    lead, extra = one["alpha_t"] >= LEAD_T and all(rest), diagnostics()
    metrics: dict[str, Any] = {
        "gross": gross, "1x": one, "2x": two, "periods": periods, "twins": others, "trade": stats,
        "lead_after_costs": lead, "diagnostics": extra, "worst_day": daily["1x"].min(),
        "max_drawdown": old.max_drawdown(1 + daily["1x"].cumsum()), "skew": old.moments(daily["1x"])[0],
        "by_year": daily["1x"].groupby(daily.index.year).sum().to_dict(),
    }  # fmt: skip
    config = {
        "journal": "2026-12-22-hedged-skew-longer", "rule": S1, "near": old.NEAR, "delta": DELTA,
        "slots": SLOTS, "borrow": BORROW, "fee_a_contract": old.FEE * 100, "share_cost": expiry.SHARE_COST,
        "min_t": [third.MIN_T, MIN_T_ADD, LEAD_T],
    }  # fmt: skip
    frame = daily.assign(spy=spy)
    first.register(
        f"options_spy_{S1.lower()}", "options:eod_quotes", config, metrics, checks, frame,
        {f"options_{s.lower()}_{S1.lower()}": costs_of(x)["1x"] for s, (x, *_) in twins.items()},
        {"trades": trades}, frame, run_id=run_id,
    )  # fmt: skip
    row = {"sharpe gross": gross["sharpe"], "1x": one["sharpe"], "2x": two["sharpe"],
           "SPY": one["spy_sharpe"],
           "paired t": one["paired_t"], "beta": one["beta"], "alpha t": one["alpha_t"],
           "alpha t 2x": two["alpha_t"], **{k: v["alpha_t"] for k, v in (periods | others).items()},
           "lead after costs": lead, **stats, **extra}  # fmt: skip
    print(pd.Series({k: round(v, 3) if isinstance(v, float) else v for k, v in row.items()}).to_string())


# ---------------------------------------------------------------- made-up data with known answers
def made_up(years: float = 0.4) -> tuple[pd.DataFrame, pd.DataFrame, pd.DatetimeIndex, pd.DatetimeIndex]:
    """Black-76 chains without interest, a flat volatility, a spread of 2 cents, strikes a dollar apart and
    monthly expiries on Fridays, one on a Saturday. One session has no quotes."""
    market = pd.bdate_range("2019-10-15", periods=int(252 * years))
    market = market[~market.isin(pd.to_datetime(["2019-12-25", "2020-01-01"]))]
    quoted = market[market != "2019-11-26"]
    n = np.arange(len(market))
    close = pd.Series(100 + 4 * np.sin(n / 6) + 0.6 * np.cos(n * 1.9), market)
    price = expiry.with_dividends(pd.DataFrame({"close": close, "total": close, "open": close}))
    ends = pd.to_datetime(["2019-11-16", "2019-12-20", "2020-01-17", "2020-02-21", "2020-03-20"])
    rows = pd.MultiIndex.from_product([quoted, ends, np.arange(70.0, 131.0), ["c", "p"]], names=KEY)
    d = rows.to_frame(index=False)
    d["dte"] = (d["expiration"] - d["date"]).dt.days
    d = d[d["dte"].between(1, third.MAX_DAYS)].reset_index(drop=True)
    f, k, t = close.reindex(d["date"]).to_numpy(), d["strike"].to_numpy(), d["dte"].to_numpy() / 365
    sign, vol = np.where(d["type"] == "c", 1.0, -1.0), 0.2
    d1 = np.log(f / k) / (vol * np.sqrt(t)) + vol * np.sqrt(t) / 2
    middle = sign * (f * norm.cdf(sign * d1) - k * norm.cdf(sign * (d1 - vol * np.sqrt(t))))
    d["bid"], d["ask"] = np.maximum(middle - 0.01, 0.0), middle + 0.01
    d["true"] = sign * norm.cdf(sign * d1)
    return d, price, market, quoted


def check_path() -> None:
    d, price, market, quoted = made_up()
    spot, truth = price["close"], d.set_index(KEY)["true"]
    path, vol = follow(d, spot, market, quoted, market[-1])
    assert np.allclose(vol, 0.2, rtol=0.03)
    place = market.get_indexer(path["date"]) - market.get_indexer(path["decision"])
    assert (place == path["step"] + 1).all()  # decided at step -1, filled a session later
    decided = path[path["step"] == -1]
    assert "20191125" not in set(decided["trade"])  # no quotes at the fill
    ends = path[path["step"] == path["life"]].drop_duplicates("expiration").set_index("expiration")["date"]
    assert ends[pd.Timestamp("2019-11-16")] == pd.Timestamp("2019-11-15")
    assert ends[pd.Timestamp("2019-12-20")] == pd.Timestamp("2019-12-20")
    for r in decided.itertuples():
        chain = d[d["date"] == r.decision]
        fits = [e for e in chain["expiration"].unique() if 21 <= (e - r.decision).days <= 45]
        assert r.expiration == min(fits, key=lambda e, t=r.decision: (abs((e - t).days - 30), e))
        c = truth.loc[(r.decision, r.expiration)].xs(r.type, level="type").abs()
        c = c[(c.index > spot[r.decision]) if r.type == "c" else (c.index < spot[r.decision])]
        assert (r.strike, r.side) == ((c - 0.25).abs().idxmin(), 1 if r.type == "c" else -1)
    q = path[~path["missing"] & (path["step"] < path["life"])].merge(d[[*KEY, "true"]], on=KEY)
    q = q[q["bid"] > 0.05]
    assert len(q) > 1000
    assert np.allclose(q["delta"], q["true"], atol=0.01)
    assert np.allclose(q["forward"], spot.reindex(q["date"]), atol=0.02)
    hole = path[path["date"] == "2019-11-26"]
    assert hole["missing"].all() and len(hole) > 20  # noqa: PT018
    eve = path[path["date"] == "2019-11-25"].set_index(["trade", "leg"])["delta"]
    assert (hole.set_index(["trade", "leg"])["delta"] == eve.reindex(hole[["trade", "leg"]])).all()

    # a year at a time gives the same as all at once
    cut = quoted[30]
    parts = [follow(x, spot, market, y, market[-1])[0]
             for x, y in ((d[d["date"] <= quoted[30 + TAIL]], quoted[quoted <= cut]),
                          (d, quoted[quoted > cut]))]  # fmt: skip
    pd.testing.assert_frame_equal(pd.concat(parts, ignore_index=True), path)
    # nothing up to a date depends on what comes after it, the hedge included
    rng = np.random.default_rng(1)
    after, noise, other = d["date"] > cut, d.copy(), spot.copy()
    noise.loc[after, "bid"] = rng.uniform(0.1, 5, after.sum())
    noise.loc[after, "ask"] = noise.loc[after, "bid"] + 0.5
    other[other.index > cut] *= rng.uniform(0.5, 1.5, (other.index > cut).sum())
    again, _ = follow(noise, other, market, quoted, market[-1])
    a, b = (x[x["date"] <= cut].reset_index(drop=True) for x in (path, again))
    pd.testing.assert_frame_equal(a, b)
    bill = pd.Series(3.6, market)
    a, b = (
        positions(x, p, bill) for x, p in ((path, price), (again, price.assign(close=other, total=other)))
    )
    a, b = (
        x.loc[x["date"] <= cut, ["trade", "shares", "pnl", "cost"]].reset_index(drop=True) for x in (a, b)
    )
    pd.testing.assert_frame_equal(a, b)

    # at a flat volatility the hedge takes out most of what the options move
    t = positions(path, price, pd.Series(0.0, market), lag=0)
    each = t.groupby("trade")[["options", "pnl"]].sum()
    assert each["pnl"].std() < 0.5 * each["options"].std()
    known = ~t["date"].isin(pd.to_datetime(["2019-11-26", "2019-11-27"]))  # the forward waits for a quote
    assert np.allclose(t.loc[known, "hedge"], t.loc[known, "hedge_forward"], atol=0.05)
    x = by_day(t, ["pnl", "cost"], market)
    assert np.isclose(x["pnl"].sum(), (t["pnl"] / t["spot"]).sum() / SLOTS)
    open_now = t[t["step"] < t["life"]].groupby("date")["trade"].nunique()
    assert open_now.max() <= SLOTS


def by_hand(
    close: list[float], deltas: list[tuple[float, float]], quotes: list[tuple[float, float]],
    dividend: list[float] | None = None, rate: float = 0.0, lag: int = 1,
) -> pd.DataFrame:  # fmt: skip
    """Sold put 95 and bought call 105, filled on a Tuesday, spread of 0.10; middles and deltas (put, call)
    from the decision on, prices to the settlement."""
    days, life = pd.bdate_range("2020-01-06", periods=len(close)), len(close) - 2
    paid = pd.Series(dividend or 0.0, days)
    price = pd.DataFrame({"close": close, "dividend": paid}, days)
    price["total"] = ((price["close"] + paid) / price["close"].shift(1)).fillna(1).cumprod()
    path = pd.DataFrame([
        {"trade": "x", "decision": days[0], "leg": i, "type": right, "side": side, "strike": strike,
         "life": life, "step": n - 1, "date": days[n], "bid": quotes[m][i] - 0.05, "ask": quotes[m][i] + 0.05,
         "delta": deltas[m][i], "forward": close[m] + 0.3, "spot": 100.0}
        for i, (right, side, strike) in enumerate((("p", -1, 95.0), ("c", 1, 105.0)))
        for n in range(life + 2) for m in [min(n, life)]
    ])  # fmt: skip
    return positions(path, price, pd.Series(rate, days), lag)


def check_profit() -> None:
    deltas = [(-0.25, 0.25), (-0.20, 0.30), (-0.10, 0.50), (-0.05, 0.60)]
    quotes = [(1.0, 1.0), (0.9, 1.1), (0.5, 2.0), (0.2, 3.0)]
    # shares after each close from the delta a session older: -0.50 at 100, -0.50 at 103, -0.60 at 104, then 0
    t = by_hand([99.0, 100.0, 103.0, 104.0, 107.0], deltas, quotes)
    assert np.allclose(t["shares"], [-0.5, -0.5, -0.6, 0])
    assert np.allclose(t["options"], [0, 0.4 + 0.9, 0.3 + 1.0, 0.2 - 1.0])  # the call ends at 2.00
    assert np.allclose(t["hedge"], [0, -1.5, -0.5, -1.8])
    assert np.allclose(t["traded"], [0.5, 0, 0.1, 0.4])  # 100 shares received, 60 owed: 40 are sold
    assert np.allclose(t["spreads"], [0.1 + 2 * 0.0007, 0, 0, 0.0007])
    assert np.allclose(t["trading"], np.array([50, 0, 10.4, 0.4 * 107]) * 1e-4)
    assert np.allclose(t["borrowing"], np.array([0, 50, 51.5, 62.4]) * 0.003 / 360)
    assert np.allclose(t["cost"], t["spreads"] + t["trading"] + t["borrowing"])
    # the forward hedge meets the close at the settlement: the 0.30 above the price is given back there
    assert np.allclose(t["hedge_forward"], [0, -1.5, -0.5, -0.6 * 2.7])
    assert np.allclose(by_hand([99.0, 100.0, 103.0, 104.0, 107.0], deltas, quotes, lag=0)["shares"],
                       [-0.5, -0.6, -0.65, 0])  # fmt: skip
    # the put ends in the money: 100 shares bought at 95, the 60 owed are netted; no loss limit on the way
    t = by_hand([99.0, 100.0, 103.0, 104.0, 80.0], deltas, quotes)
    assert np.isclose(t["options"].iloc[-1], (0.2 - 15) - 3.0)
    assert np.isclose(t["traded"].iloc[-1], 0.4)
    # both worthless, exactly at the strike: no fee, and the hedge is bought back
    t = by_hand([99.0, 100.0, 103.0, 104.0, 105.0], deltas, quotes)
    assert t["spreads"].iloc[-1] == 0
    assert np.isclose(t["traded"].iloc[-1], 0.6)
    # interest: 0.20 net paid at the fill, 50 dollars received for the shares; a weekend counts three days
    t = by_hand([100.0] * 7, [(-0.25, 0.25)] * 6, [(0.9, 1.1)] * 6, rate=3.6)
    assert np.allclose(t["options"].iloc[:-1], -1e-4 * 0.2 * np.array([0, 1, 1, 1, 3]))
    assert np.allclose(t["hedge"].iloc[:-1], 1e-4 * 50 * np.array([0, 1, 1, 1, 3]))
    assert np.allclose(t["rebate"], t["hedge"])
    # a dividend is owed on the short shares; it does not concern a call out of the money
    paid = [0, 0, 0, 1.0, 0]
    t = by_hand([100.0] * 5, [(-0.25, 0.25)] * 4, [(1.0, 1.0)] * 4, dividend=paid)
    assert np.allclose(t["hedge"], [0, 0, -0.5, 0])
    assert not t["early"].any()
    # the sold put isn't given up before a dividend, however deep it is in the money
    low = [100.0, 100.0, 90.0, 89.0, 89.0]
    t = by_hand(low, deltas, [(1.0, 1.0), (1.0, 1.0), (5.1, 0.1), (6.1, 0.1)], dividend=[0, 0, 0, 1.0, 0])
    assert not t["early"].any()
    # in the money by 5 with 0.40 of time value: exercised before a dividend of 1, not before one of 0.30
    close, quotes = [100.0, 100.0, 110.0, 109.0, 109.0], [(1.0, 1.0), (1.0, 1.0), (0.1, 5.4), (0.1, 4.2)]
    for amount, early in ((1.0, True), (0.3, False)):
        t = by_hand(close, deltas, quotes, dividend=[0, 0, 0, amount, 0])
        assert t["early"].tolist() == [False, early, False, False]
        if early:  # 5.00 for the call; 100 shares come, 50 were owed, 20 stay short for the put
            assert np.isclose(t["options"].iloc[1], 0.9 + (5.0 - 1.0))
            assert np.allclose(t["shares"], [-0.5, -0.2, -0.1, 0])
            assert np.allclose(t["traded"], [0.5, 0.7, 0.1, 0.1])
            assert np.isclose(t["spreads"].iloc[1], 0.0007)
            assert np.isclose(t["options"].iloc[2], 0.0)  # the call is gone
            assert np.isclose(t["hedge"].iloc[2], -0.2 * (109 + 1 - 110))


def check_commands() -> None:
    """The commands on made-up files in a temporary folder; the registry is replaced by a list."""
    d, price, market, quoted = made_up()
    history, logged, said = pd.DataFrame({"TBILL": 3.6}, market), [], io.StringIO()
    half = [("2019-10-01", "2019-12-20"), ("2019-12-21", "2020-12-31")]
    with (
        TemporaryDirectory() as folder, redirect_stdout(said), np.errstate(all="ignore"),
        patch.object(old, "ROOT", Path(folder)), patch.object(old, "closes", lambda _: price),
        patch.object(expiry, "prices", lambda _: price), patch.object(first, "history", lambda: history),
        patch.object(old, "PERIODS", half), patch.dict(globals(), {"CRASHES": (2019,)}),
        patch.object(first, "register", lambda *a, run_id: logged.append((*a, run_id))),
    ):  # fmt: skip
        raw = d.drop(columns=["dte", "true"]).assign(type=d["type"].map({"c": "call", "p": "put"}))
        for c in ("date", "expiration"):
            raw[c] = raw[c].dt.strftime("%Y-%m-%d")
        for symbol in old.SYMBOLS:
            where = Path(folder) / "eod_public" / "repo" / symbol.lower()
            where.mkdir(parents=True)
            for year, x in raw.groupby(raw["date"].str[:4]):
                x.to_parquet(where / f"options_{year}.parquet")
        with patch.object(third, "BUDGET", -1.0):
            assert not build("SPY")
        stopped = ""
        try:
            study()
        except SystemExit as error:
            stopped = str(error)
        assert "build SPY first" in stopped
        assert not logged
        assert all(build(s) for s in old.SYMBOLS)
        path, vol = follow(d, price["close"], market, quoted, quoted[-1])
        pd.testing.assert_frame_equal(read("SPY").reset_index(drop=True), path, check_dtype=False)
        assert np.allclose(read("SPY", "vol")["vol"], vol)
        costs()
        study()
        study("earlier-run")
        x, trades, spy, _ = load("SPY")
        assert x.index[0] == market[1]
        assert np.isclose(x["cost"].sum(), (trades["cost"] / 100 / trades["spot"]).sum() / SLOTS)
        assert np.isclose(diagnostics()["gross t"], first.compare(x["pnl"], spy)["alpha_t"])
        assert np.isclose(costs_of(x)["2x"].sum(), x["pnl"].sum() - 2 * x["cost"].sum())
    assert [x[-1] for x in logged] == ["", "earlier-run"]
    assert all(len(x[6]) == 2 and not x[5].isna().any().any() for x in logged)
    assert MIN_T_ADD == 3.10
    good = {"sharpe": 1.0, "spy_sharpe": 0.5, "paired_t": 2.1, "alpha_t": 3.09, "alpha_bps": 1.0}
    assert not third.judge(good, good, [good], [good])["adds_t"]


def check() -> None:
    check_profit()
    check_path()
    check_commands()
    print("ok")


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "check":
        check()
    elif command == "build" and len(sys.argv) == 3 and sys.argv[2] in old.SYMBOLS:
        build(sys.argv[2])
    elif command == "costs":
        costs()
    elif command == "study":
        study(*sys.argv[2:3])
    else:
        raise SystemExit(__doc__)
