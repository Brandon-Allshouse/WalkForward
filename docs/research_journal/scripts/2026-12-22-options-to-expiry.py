"""Four option rules held to expiry, one to five sessions, journal 2026-12-22-options-to-expiry.

Run with the main checkout as the working directory:

    python <this script> check                # made-up quotes with known answers; no real data
    python <this script> build SPY            # chains -> legs and their quotes; counts only, no profit
    python <this script> study                # registered: all rules (after the builds of SPY, QQQ and IWM)
    python <this script> study X3 [run id]    # one rule; the run id completes an interrupted run

`build` keeps a small file a year and stops after about 45 seconds; run it again until it prints the table.
Data and costs as in `2026-12-22-options-strategies.py`, whose functions are reused. Writes
data/options/expiry_<symbol>*.parquet. The rules are the constants below, part of the pre-registration.
"""

import importlib.util
import io
import json
import sys
import time
from collections.abc import Iterable, Iterator
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from unittest.mock import patch

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from scipy.stats import norm

_spec = importlib.util.spec_from_file_location(
    "second", Path(__file__).with_name("2026-12-22-options-second-batch.py")
)
assert _spec is not None
assert _spec.loader is not None
second = importlib.util.module_from_spec(_spec)
sys.modules["second"] = second
_spec.loader.exec_module(second)
old, first = second.old, second.first

X1, X2, X3, X4 = "X1_put_spread", "X2_one_night_condor", "X3_weekly_covered_call", "X4_iron_fly"
LIFE = {X1: (1, 3), X2: (1, 1), X3: (3, 5), X4: (1, 3)}  # sessions from the fill to the settlement
LONGEST = {X3}  # takes the longest life in its window, the others the shortest
LEGS = {X1: 2, X2: 4, X3: 1, X4: 4}
SOLD, BOUGHT = 0.25, 0.10  # deltas
WING = 0.5  # X4: distance of the wings, in straddle prices
SHARE_COST = 1e-4  # of the shares traded to settle
CENT = 0.005  # in the money by half a cent or more: exercised
SMALL_DIVIDEND = 0.02  # below it, rounding in the price file
MAX_DAYS = 12  # calendar days to expiry kept
MIN_T, MIN_T_ADD = 2.0, 2.96  # 5% two-sided over sixteen option rules
PERIODS = old.PERIODS
BUDGET = 45.0  # seconds of a build step
KEY = old.KEY


# ---------------------------------------------------------------- choosing the contracts
def lives(d: pd.DataFrame, market: pd.DatetimeIndex) -> pd.DataFrame:
    """Each date's expiries with the session that settles them (the last one up to the expiry date: older
    monthly options expire on a Saturday) and the sessions left after a fill at the next close."""
    e = d[["date", "expiration"]].drop_duplicates()
    e = e[e["expiration"] <= market[-1]]
    settle = market.searchsorted(e["expiration"], side="right") - 1
    return e.assign(settle=market[settle], life=settle - market.get_indexer(e["date"]) - 1)


def expiry_for(e: pd.DataFrame, rule: str) -> pd.DataFrame:
    low, high = LIFE[rule]
    x = e[e["life"].between(low, high)]
    x = x.sort_values(["date", "life", "expiration"], ascending=[True, rule not in LONGEST, True])
    return x.groupby("date").first()


def fly_wings(d: pd.DataFrame, atm: pd.DataFrame) -> pd.DataFrame:
    """Strikes of the put and the call at the same distance from the centre, the one closest to WING times
    the straddle's middle price."""
    x = d[d["expiration"].to_numpy() == atm["expiration"].reindex(d["date"]).to_numpy()]
    x = x[x["bid"] > 0]
    away = x["strike"] - atm["strike"].reindex(x["date"]).to_numpy()
    x = x.assign(width=np.where(x["type"] == "c", away, -away).round(3))
    x = x[x["width"] > 0]
    both = x[x["type"] == "c"].merge(x[x["type"] == "p"], on=["date", "width"], suffixes=("_c", "_p"))
    years = (atm["expiration"] - atm.index).dt.days / 365
    straddle = atm["vol"] * atm["forward"] * np.sqrt(years) * np.sqrt(2 / np.pi)
    both["gap"] = (both["width"] - WING * straddle.reindex(both["date"]).to_numpy()).abs()
    return both.sort_values(["date", "gap", "width"]).groupby("date").first()[["strike_c", "strike_p"]]


def select(d: pd.DataFrame, spot: pd.Series, market: pd.DatetimeIndex) -> pd.DataFrame:
    """One row a leg for every rule and decision date, from that date's quotes alone; side +1 is bought."""
    e, out = lives(d, market), []
    for rule in LIFE:
        when = expiry_for(e, rule)
        atm = old.at_the_money(d, when["expiration"], spot)
        if rule == X4:
            wings = fly_wings(d, atm)
            legs = [("p", -1, atm["strike"]), ("c", -1, atm["strike"]),
                    ("p", 1, wings["strike_p"]), ("c", 1, wings["strike_c"])]  # fmt: skip
        else:
            x = second.out_of_the_money(d, atm)
            wanted = {X1: [("p", -1, SOLD), ("p", 1, BOUGHT)], X3: [("c", -1, SOLD)],
                      X2: [("p", -1, SOLD), ("p", 1, BOUGHT), ("c", -1, SOLD), ("c", 1, BOUGHT)]}  # fmt: skip
            legs = [(r, side, second.closest(x, r, delta)["strike"]) for r, side, delta in wanted[rule]]
        strikes = pd.concat([k for *_, k in legs], axis=1, sort=True).dropna()
        if rule in (X1, X2):  # the sold and the bought strike of a side must differ
            k = strikes.to_numpy()
            strikes = strikes[(k[:, 0::2] != k[:, 1::2]).all(axis=1)]
        chosen = when.reindex(strikes.index)
        for n, (right, side, _) in enumerate(legs):
            out.append(pd.DataFrame({
                "decision": strikes.index, "rule": rule, "leg": n, "type": right, "side": side,
                "strike": strikes.iloc[:, n].to_numpy(), "expiration": chosen["expiration"].to_numpy(),
                "settle": chosen["settle"].to_numpy(), "life": chosen["life"].to_numpy(),
            }))  # fmt: skip
    return pd.concat(out, ignore_index=True)


# ---------------------------------------------------------------- following their quotes
def assemble(
    frames: Iterable[pd.DataFrame], spot: pd.Series, market: pd.DatetimeIndex, last: pd.Timestamp
) -> tuple[pd.DataFrame, pd.Series]:
    """Every opened position by session: step -1 is the decision, 0 the fill, `life` the settlement, which
    needs no quote. `frames` are the chains in order of time. Also the positions wanted by rule."""
    done, later = [], pd.DataFrame()
    for frame in frames:
        d = frame[frame["date"].isin(market)]
        legs = select(d, spot, market)
        legs = legs[legs["settle"] <= last].reset_index(drop=True)
        rows = legs.loc[legs.index.repeat(legs["life"] + 2)]
        rows = rows.assign(step=rows.groupby(level=0).cumcount() - 1)
        rows["date"] = market[market.get_indexer(rows["decision"]) + 1 + rows["step"].to_numpy()]
        later = pd.concat([later, rows], ignore_index=True)
        now = later["date"] <= d["date"].max()
        done.append(later[now].merge(d[[*KEY, "bid", "ask"]], on=KEY, how="left", validate="many_to_one"))
        later = later[~now]
    assert later.empty
    path = pd.concat(done, ignore_index=True)
    path["trade"] = path["rule"].str[:2] + path["decision"].dt.strftime("%Y%m%d")
    wanted = path.groupby("rule")["trade"].nunique()
    path["missing"] = path["ask"].isna() & (path["step"] < path["life"])
    unfilled = path["ask"].isna() | ((path["side"] < 0) & ~(path["bid"] > 0))  # nobody to sell to
    path = path[~path["trade"].isin(path.loc[unfilled & (path["step"] == 0), "trade"])]
    path = path.sort_values(["trade", "leg", "step"]).reset_index(drop=True)
    path[["bid", "ask"]] = path.groupby(["trade", "leg"])[["bid", "ask"]].ffill()
    path["spot"] = spot.reindex(path["decision"]).to_numpy()
    size = path[path["step"] == 0].groupby(["rule", "trade"]).size().reset_index(name="legs")
    assert (size["legs"] == size["rule"].map(LEGS)).all()
    ends = path[path["step"] == path["life"]]
    assert (ends["date"] == ends["settle"]).all()
    return path, wanted


# ---------------------------------------------------------------- real files
def prices(symbol: str) -> pd.DataFrame:
    """Unadjusted open and close, the close with dividends, and each ex-dividend day's dividend."""
    raw = json.loads((old.ROOT / f"yahoo_{symbol}.json").read_text(encoding="utf-8"))["chart"]["result"][0]
    stamps = pd.to_datetime(raw["timestamp"], unit="s", utc=True).tz_convert("America/New_York")
    opens = pd.Series(raw["indicators"]["quote"][0]["open"], stamps.tz_localize(None).normalize())
    p = old.closes(symbol)
    return with_dividends(p.assign(open=opens.reindex(p.index)))


def with_dividends(p: pd.DataFrame) -> pd.DataFrame:
    factor = p["total"] / p["close"]
    paid = p["close"].shift(1) * (1 - factor.shift(1) / factor)
    return p.assign(dividend=paid.where(paid > SMALL_DIVIDEND, 0.0))


def dates_in(path: Path) -> pd.DatetimeIndex:
    column = pq.read_table(path, columns=["date"], read_dictionary=["date"]).column(0)
    return pd.DatetimeIndex(sorted(pd.to_datetime(column.unique().to_pylist())))


def shorten(path: Path) -> pd.DataFrame:
    """A year's quotes with at most MAX_DAYS to expiry, with the first study's filters."""
    text = ["date", "expiration", "type"]
    d = pq.read_table(path, columns=[*KEY, "bid", "ask"], read_dictionary=text).to_pandas()
    for c in ("date", "expiration"):
        d[c] = pd.to_datetime(d[c].cat.categories)[d[c].cat.codes]
    d["dte"] = (d["expiration"] - d["date"]).dt.days.astype("int16")
    d = d[d["dte"].between(1, MAX_DAYS) & (d["ask"] > 0) & (d["ask"] >= d["bid"])].copy()
    d["type"] = d["type"].astype(str).str.lower().str[0]
    return d.reset_index(drop=True)


def save(d: pd.DataFrame, path: Path) -> None:
    """Whole or not at all, so an interrupted step leaves nothing half written."""
    part = path.with_suffix(".tmp")
    d.to_parquet(part)
    part.replace(path)


def build(symbol: str) -> None:
    began, sources = time.monotonic(), second.files(symbol)
    slim = [old.ROOT / f"expiry_{symbol}_{p.stem[-4:]}.parquet" for p in sources]
    for source, target in zip(sources, slim, strict=True):
        if target.exists():
            continue
        if time.monotonic() - began > BUDGET:
            print(f"{symbol}: {sum(p.exists() for p in slim)} of {len(slim)} years done; run again")
            return
        save(shorten(source), target)
    price = prices(symbol)
    market = pd.DatetimeIndex(price.index)
    quoted = pd.DatetimeIndex([dates_in(sources[0])[0], dates_in(sources[-1])[-1]])
    span = market[(market >= quoted[0]) & (market <= quoted[1])]

    def years() -> Iterator[pd.DataFrame]:
        yield from (pd.read_parquet(p) for p in slim)

    path, wanted = assemble(years(), price["close"], market, span[-1])
    save(path, old.ROOT / f"expiry_{symbol}.parquet")
    save(pd.DataFrame({"session": span}), old.ROOT / f"expiry_{symbol}_sessions.parquet")
    counts(symbol, path, wanted, span)


def counts(symbol: str, path: pd.DataFrame, wanted: pd.Series, span: pd.DatetimeIndex) -> None:
    fills = path[path["step"] == 0].assign(spread=lambda x: x["ask"] - x["bid"])
    marks = path[path["step"].between(1, path["life"] - 1)]
    g = fills.groupby("rule")
    table = pd.DataFrame({
        "wanted": wanted, "opened": g["trade"].nunique(), "life": g["life"].mean().round(2),
        "leg_spread": g["spread"].median().round(3), "leg_spread_p90": g["spread"].quantile(0.9).round(3),
        "missing_marks": marks.groupby("rule")["missing"].mean().round(4),
    })  # fmt: skip
    by_year = fills.drop_duplicates("trade").pivot_table(
        index=fills["decision"].dt.year.rename("year"), columns="rule", values="trade", aggfunc="count"
    )
    print(f"{symbol} {span[0].date()} to {span[-1].date()}: {len(span)} sessions of the price file")
    print(table.to_string())
    print(by_year.fillna(0).astype(int).to_string())


# ---------------------------------------------------------------- profit
def account(
    path: pd.DataFrame, rule: str, price: pd.DataFrame, bill: pd.Series, start: Any, end: Any
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Daily excess returns of the options on (longest life) x the shares' value at 0x, 1x and 2x costs, and
    one row a trade in dollars a contract.

    At the settlement a leg is worth its intrinsic value at the close. A sold call in the money the evening
    before an ex-dividend day, with less time value than the dividend, is assigned at that close. Shares
    left over by exercise are traded at the same close; column `gap` is what waiting for the next open adds.
    """
    slots, p = LIFE[rule][1], path[(path["rule"] == rule) & (path["step"] >= 0)].copy()
    p = p.sort_values(["trade", "leg", "step"]).reset_index(drop=True)
    leg = [p["trade"], p["leg"]]
    sign = np.where(p["type"] == "c", 1.0, -1.0)
    close = price["close"].reindex(p["date"]).to_numpy()
    p["inside"] = np.maximum(sign * (close - p["strike"]), 0.0)
    exercised = p["inside"] >= CENT
    mid = (p["bid"] + p["ask"]) / 2
    final = p["step"] == p["life"]
    due = price["dividend"].shift(-1).fillna(0.0).reindex(p["date"]).to_numpy()
    p["early"] = (p["side"] < 0) & (sign > 0) & ~final & exercised & (due > 0) & (mid - p["inside"] < due)
    ended = p["early"] | final
    gone = ended.astype(int).groupby(leg).cumsum() - ended > 0  # after an early assignment
    known = bill.reindex(price.index, method="ffill").shift(1).bfill() / 100  # the yield of the day before
    interest = known.reindex(p["date"]).to_numpy() * p["date"].groupby(leg).diff().dt.days.fillna(0) / 360
    before = mid.groupby(leg).shift(1).where(p["step"] > 0, mid)
    p["value"] = p["side"] * mid
    p["pnl"] = p["side"] * (p["inside"].where(ended, mid) - before * (1 + interest))
    p["cost"] = ((p["ask"] - p["bid"]) / 2 + old.FEE).where(p["step"] == 0, 0.0)
    p["cost"] += old.FEE * (ended & exercised)
    p["shares"] = (sign * p["side"]).where(ended & exercised, 0.0)
    p = p[~gone]
    t = p.groupby(["trade", "step"]).agg(
        decision=("decision", "first"), date=("date", "first"), spot=("spot", "first"),
        value=("value", "sum"), pnl=("pnl", "sum"), cost=("cost", "sum"), shares=("shares", "sum"),
        early=("early", "any"),
    ).reset_index()  # fmt: skip
    t["cost"] += t["shares"].abs() * price["close"].reindex(t["date"]).to_numpy() * SHARE_COST
    move = price["open"].shift(-1) + price["dividend"].shift(-1) - price["close"]
    t["gap"] = t["shares"] * move.fillna(0.0).reindex(t["date"]).to_numpy()
    assert not t[["pnl", "cost", "spot", "gap"]].isna().any().any(), rule

    days = pd.DatetimeIndex(price.index[(price.index >= start) & (price.index <= end)])
    assert t["date"].isin(days).all()
    unit = t["spot"] * slots
    scaled = t[["pnl", "cost", "gap"]].div(unit, axis=0).groupby(t["date"]).sum().reindex(days, fill_value=0)
    daily = pd.DataFrame({f"{n}x": scaled["pnl"] - n * scaled["cost"] for n in range(3)})
    daily["gap"] = scaled["gap"].shift(1).fillna(0.0)  # earned on the next session
    trades = t.groupby("trade").agg(
        decision=("decision", "first"), entry=("date", "first"), exit=("date", "last"),
        spot=("spot", "first"), premium=("value", "first"), entry_cost=("cost", "first"),
        pnl=("pnl", "sum"), cost=("cost", "sum"), gap=("gap", "sum"), early=("early", "any"),
        shares_left=("shares", lambda s: s.ne(0).any()),
    )  # fmt: skip
    strikes = path[path["rule"] == rule].groupby(["trade", "type"])["strike"]
    trades["width"] = (strikes.max() - strikes.min()).groupby("trade").max()
    trades[["premium", "entry_cost", "pnl", "cost", "gap", "width"]] *= 100
    trades["phase"] = pd.Index(price.index).get_indexer(trades["decision"]) % slots
    return daily, trades


def load(symbol: str, rule: str) -> tuple[pd.DataFrame, pd.DataFrame, pd.Series]:
    """`account` on the built files (X3 with its shares), and the shares' excess return on the same sessions.
    Sessions without a position count."""
    path = pd.read_parquet(old.ROOT / f"expiry_{symbol}.parquet", filters=[("rule", "==", rule)])
    span = pd.read_parquet(old.ROOT / f"expiry_{symbol}_sessions.parquet")["session"]
    bill = first.history()["TBILL"].dropna()
    daily, trades = account(path, rule, prices(symbol), bill, span.iloc[1], span.iloc[-1])
    shares = old.share_excess(symbol, pd.DatetimeIndex(daily.index))
    assert shares.notna().all()
    if rule == X3:
        daily[["0x", "1x", "2x"]] = daily[["0x", "1x", "2x"]].add(shares, axis=0)
    return daily, trades, shares


# ---------------------------------------------------------------- the registered study
def judge(
    one: dict[str, float], two: dict[str, float], periods: Iterable[dict[str, float]],
    others: Iterable[dict[str, float]],
) -> dict[str, bool]:  # fmt: skip
    return {
        "replaces_spy_sharpe": one["sharpe"] > one["spy_sharpe"],
        "replaces_spy_paired_t": one["paired_t"] >= MIN_T,
        "replaces_spy_2x": two["sharpe"] > max(two["spy_sharpe"], 0.0),
        "adds_t": one["alpha_t"] >= MIN_T_ADD, "adds_2x": two["alpha_bps"] > 0,
        "adds_every_period": all(p["alpha_bps"] > 0 for p in periods),
        "adds_twins": all(p["alpha_bps"] > 0 for p in others),
    }  # fmt: skip


def study_rule(rule: str, run_id: str = "") -> dict[str, Any]:
    daily, trades, spy = load("SPY", rule)
    twins = {s: load(s, rule) for s in old.SYMBOLS[1:]}
    gross, one, two = (first.compare(daily[c], spy) for c in ("0x", "1x", "2x"))
    periods = {f"{a}-{b}": first.compare(daily["1x"][a:b], spy[a:b]) for a, b in PERIODS}
    others = {s: first.compare(d["1x"], own) for s, (d, _, own) in twins.items()}
    net = trades["pnl"] - trades["cost"]
    now = float(old.closes("SPY")["close"].loc[: daily.index[-1]].iloc[-1])
    stats = {"trades": len(trades), "gross": trades["pnl"].mean(), "cost": trades["cost"].mean(),
             "net": net.mean(), "net_median": net.median(), "won": (net > 0).mean(), "worst": net.min(),
             "worst_now": (net / trades["spot"]).min() * now, "premium": trades["premium"].mean(),
             "width": trades["width"].mean(), "shares_left": trades["shares_left"].mean(),
             "early": int(trades["early"].sum())}  # fmt: skip
    near_by = pd.concat([spy, spy.shift(1), spy.shift(-1)], axis=1).dropna()
    m = np.column_stack([np.ones(len(near_by)), near_by.to_numpy()])
    three = first.newey_west(daily["0x"].reindex(near_by.index).to_numpy(), m)[0]
    next_open = first.compare(daily["1x"] + daily["gap"], spy)
    entries = pd.Series(1, pd.DatetimeIndex(trades["entry"])).sort_index()
    checks = judge(one, two, periods.values(), others.values())
    metrics: dict[str, Any] = {
        "gross": gross, "1x": one, "2x": two, "periods": periods, "twins": others, "trade": stats,
        "gross_alpha_t_three_days": three, "shares_settled_at_the_next_open": next_open,
        "max_drawdown": old.max_drawdown(1 + daily["1x"].cumsum()), "worst_day": daily["1x"].min(),
        "skew": old.moments(daily["1x"])[0], "by_year": daily["1x"].groupby(daily.index.year).sum().to_dict(),
        "trades_by_period": {f"{a}-{b}": int(entries[a:b].sum()) for a, b in PERIODS},
    }  # fmt: skip
    row = {"sharpe gross": gross["sharpe"], "1x": one["sharpe"], "2x": two["sharpe"],
           "SPY": one["spy_sharpe"], "paired t": one["paired_t"], "beta": one["beta"],
           "alpha t gross": gross["alpha_t"], "alpha t": one["alpha_t"], "alpha t 2x": two["alpha_t"],
           **{k: v["alpha_t"] for k, v in (periods | others).items()},
           "alpha t gross, 3 days": three, "alpha t, next open": next_open["alpha_t"], **stats}  # fmt: skip
    if rule == X4:  # what one contract at a time does to an account; at risk is the width less the credit
        metrics["account"] = second.risk_table(
            trades.assign(premium=trades["width"] + trades["premium"]), now
        )
        row |= metrics["account"]
    config = {
        "journal": "2026-12-22-options-to-expiry", "rule": rule, "life": LIFE[rule],
        "longest": rule in LONGEST, "deltas": [SOLD, BOUGHT], "wing": WING, "fee_a_contract": old.FEE * 100,
        "share_cost": SHARE_COST, "min_t": [MIN_T, MIN_T_ADD],
        "account": [second.ACCOUNTS, second.YEAR_TRADES, second.TRADE_BLOCK, second.PATHS],
    }  # fmt: skip
    frame, label = daily.assign(spy=spy), rule.lower()
    first.register(
        f"options_spy_{label}", "options:eod_quotes", config, metrics, checks, frame,
        {f"options_{s.lower()}_{label}": d["1x"] for s, (d, _, _) in twins.items()}, {"trades": trades},
        frame, run_id=run_id,
    )  # fmt: skip
    return row


def study(which: str = "", run_id: str = "") -> None:
    rules = [r for r in LIFE if r.startswith(which)]
    if not rules or (run_id and len(rules) != 1):
        raise SystemExit("name one rule, X1 to X4")
    missing = [s for s in old.SYMBOLS if not (old.ROOT / f"expiry_{s}_sessions.parquet").exists()]
    if missing:
        raise SystemExit(f"build first: {missing}")
    rows = {rule: study_rule(rule, run_id) for rule in rules}
    for rule, row in rows.items():
        print(f"\n{rule}")
        print(pd.Series({k: round(v, 3) if isinstance(v, float) else v for k, v in row.items()}).to_string())


# ---------------------------------------------------------------- made-up data with known answers
def made_up() -> tuple[pd.DataFrame, pd.DataFrame, pd.DatetimeIndex]:
    """Chains priced by Black-76 with no interest, a spread of 2 cents and strikes half a dollar apart.
    Fridays expire first (one on a Saturday, as before 2015), later Mondays and Wednesdays too. One Wednesday
    is a holiday, so its expiry settles on the Tuesday."""
    market = pd.bdate_range("2019-11-04", periods=75)
    holiday = pd.Timestamp("2020-01-15")
    market = market[market != holiday]
    n = np.arange(len(market))
    close = pd.Series(100 + 3 * np.sin(n / 4) + 0.37 * np.cos(n * 1.7), market)
    price = pd.DataFrame({"close": close, "total": close, "open": close.shift(1).fillna(100.0)})
    every = pd.date_range(market[0], market[-1] + pd.Timedelta(days=20))
    expiries = every[(every.day_of_week == 4) | ((every >= "2019-12-20") & every.day_of_week.isin([0, 2]))]
    saturday = pd.Timestamp("2019-11-16")
    expiries = expiries[expiries != "2019-11-15"].append(pd.DatetimeIndex([saturday])).sort_values()
    rows = pd.MultiIndex.from_product([market, expiries, np.arange(80, 120.5, 0.5), ["c", "p"]], names=KEY)
    d = rows.to_frame(index=False)
    d["dte"] = (d["expiration"] - d["date"]).dt.days
    d = d[d["dte"].between(1, MAX_DAYS)].reset_index(drop=True)
    vol, f = 0.2, close.reindex(d["date"]).to_numpy()
    k, t, sign = d["strike"].to_numpy(), d["dte"].to_numpy() / 365, np.where(d["type"] == "c", 1.0, -1.0)
    d1 = np.log(f / k) / (vol * np.sqrt(t)) + vol * np.sqrt(t) / 2
    middle = sign * (f * norm.cdf(sign * d1) - k * norm.cdf(sign * (d1 - vol * np.sqrt(t))))
    d["bid"], d["ask"], d["true"] = np.maximum(middle - 0.01, 0.0), middle + 0.01, norm.cdf(sign * d1)
    return d, with_dividends(price), market


def check_choice() -> None:
    d, price, market = made_up()
    spot, truth = price["close"], d.set_index(KEY)
    legs = select(d, spot, market)
    seen: dict[str, set[int]] = {r: set() for r in LIFE}
    for date in market[:-8]:
        here, i = d[d["date"] == date], market.get_loc(date)
        left = {}
        for e in here["expiration"].unique():
            settle = max(x for x in market if x <= e)
            left[market.get_loc(settle) - i - 1] = e
        for rule, (low, high) in LIFE.items():
            x = legs[(legs["decision"] == date) & (legs["rule"] == rule)].set_index("leg")
            fits = [n for n in left if low <= n <= high]
            if not fits:
                assert x.empty, (date, rule)
                continue
            life = max(fits) if rule == X3 else min(fits)
            c = truth.loc[(date, left[life])]
            c = c[c["bid"] > 0]
            s = spot[date]
            calls, puts = (c.xs(r, level="type")["true"] for r in "cp")
            calls, puts = calls[calls.index > s], puts[puts.index < s]
            near = {
                (r, v): (y - v).abs().idxmin() for r, y in (("c", calls), ("p", puts)) for v in (0.25, 0.1)
            }
            if rule in (X1, X2):
                pairs = [near[r, 0.25] != near[r, 0.1] for r in ("p" if rule == X1 else "pc")]
                if not all(pairs):
                    assert x.empty
                    continue
            assert len(x) == LEGS[rule], (date, rule)
            assert (x["life"] == life).all()
            assert (x["expiration"] == left[life]).all()
            assert (x["settle"] == market[i + 1 + life]).all()
            seen[rule].add(life)
            if rule == X4:
                centre = min(np.arange(80, 120.5, 0.5), key=lambda k: (abs(k - s), k))
                assert x["strike"].iloc[0] == x["strike"].iloc[1] == centre
                assert centre - x["strike"].iloc[2] == x["strike"].iloc[3] - centre > 0
                q = truth.loc[(date, left[life], centre)]
                target = (q["bid"] + q["ask"]).sum() / 2 * WING
                assert abs(x["strike"].iloc[3] - centre - max(target, 0.5)) <= 0.251
            else:
                want = {X1: [("p", 0.25), ("p", 0.1)], X3: [("c", 0.25)],
                        X2: [("p", 0.25), ("p", 0.1), ("c", 0.25), ("c", 0.1)]}[rule]  # fmt: skip
                assert x["strike"].tolist() == [near[w] for w in want], (date, rule)
            assert x["side"].tolist() == {X1: [-1, 1], X2: [-1, 1, -1, 1], X3: [-1], X4: [-1, -1, 1, 1]}[rule]
    assert seen == {X1: {1, 2, 3}, X2: {1}, X3: {3, 4, 5}, X4: {1, 2, 3}}
    # the Saturday expiry settles on the Friday, the holiday's on the Tuesday before
    settle = legs.drop_duplicates("expiration").set_index("expiration")["settle"]
    assert settle[pd.Timestamp("2019-11-16")] == pd.Timestamp("2019-11-15")
    assert settle[pd.Timestamp("2020-01-15")] == pd.Timestamp("2020-01-14")


def check_path() -> None:
    d, price, market = made_up()
    spot, last = price["close"], market[-1]
    path, wanted = assemble([d], spot, market, last)
    place = pd.Series(market.get_indexer(path["date"]) - market.get_indexer(path["decision"]), path.index)
    assert (place == path["step"] + 1).all()  # decided at step -1, filled a session later
    assert (path.groupby("trade")["step"].max() == path.groupby("trade")["life"].first()).all()
    assert path["settle"].max() <= last
    early = market[-10]
    assert assemble([d], spot, market, early)[0]["settle"].max() <= early
    fill = path[path["step"] == 0].merge(d[[*KEY, "bid", "ask"]], on=KEY, suffixes=("", "_raw"))
    assert len(fill) == (path["step"] == 0).sum()
    assert (fill["bid"] == fill["bid_raw"]).all()
    assert (fill["ask"] == fill["ask_raw"]).all()

    # a year at a time gives the same as all at once
    parts = [d[d["date"] < "2020-01-01"], d[d["date"] >= "2020-01-01"]]
    pd.testing.assert_frame_equal(assemble(parts, spot, market, last)[0], path)

    # nothing up to a date depends on quotes or prices after it
    cut = market[40]
    rng = np.random.default_rng(1)
    after, noise = d["date"] > cut, d.copy()
    noise.loc[after, "bid"] = rng.uniform(0.1, 5, after.sum())
    noise.loc[after, "ask"] = noise.loc[after, "bid"] + 0.5
    other = spot.copy()
    other[other.index > cut] *= rng.uniform(0.5, 1.5, (other.index > cut).sum())
    again, _ = assemble([noise], other, market, last)
    a, b = (x[x["date"] <= cut].drop(columns="missing").reset_index(drop=True) for x in (path, again))
    pd.testing.assert_frame_equal(a, b)
    chosen = ["decision", "rule", "leg", "strike", "expiration"]
    a, b = (select(x[x["date"] <= cut], spot, market)[chosen] for x in (d, noise))
    pd.testing.assert_frame_equal(a, b)

    # quotes: none at the fill, or no bid on a sold leg, no trade; later the last one; none needed at the end
    trade = path[(path["rule"] == X3) & (path["life"] == 5)]
    trade = trade[trade["trade"] == trade["trade"].iloc[0]].set_index("step")

    def without(step: int, bid: float | None = None) -> pd.DataFrame:
        r, holes = trade.loc[step], d.copy()
        at = np.logical_and.reduce([holes[c] == r[c] for c in KEY])
        assert at.sum() == (0 if step == 5 else 1)
        holes = holes[~at] if bid is None else holes.assign(bid=holes["bid"].where(~at, bid))
        x, want = assemble([holes], spot, market, last)
        assert want[X3] == wanted[X3]
        return x[x["trade"] == r["trade"]].set_index("step")

    assert without(0).empty
    assert without(0, bid=0.0).empty
    x = without(2)
    assert x["missing"].tolist() == [n == 2 for n in range(-1, 6)]
    assert x.loc[2, "ask"] == x.loc[1, "ask"]
    assert not path["missing"].any()


def by_hand(
    rule: str, legs: list[tuple[str, int, float, list[tuple[float, float]]]], close: list[float],
    dividend: list[float] | None = None, opens: list[float] | None = None, rate: float = 0.0,
) -> tuple[pd.DataFrame, pd.Series]:  # fmt: skip
    """One trade filled on a Tuesday; quotes from the fill to the last session before the settlement."""
    days, life = pd.bdate_range("2020-01-06", periods=len(close)), len(legs[0][3])
    price = pd.DataFrame({"close": close, "open": opens or close, "dividend": dividend or 0.0}, days)
    path = pd.DataFrame([
        {"rule": rule, "trade": "x", "decision": days[0], "leg": i, "step": n, "date": days[n + 1],
         "type": right, "side": side, "strike": strike, "life": life, "spot": 100.0,
         "bid": quotes[min(n, life - 1)][0], "ask": quotes[min(n, life - 1)][1]}
        for i, (right, side, strike, quotes) in enumerate(legs) for n in range(life + 1)
    ])  # fmt: skip
    daily, trades = account(path, rule, price, pd.Series(rate, days), days[1], days[-1])
    return daily, trades.iloc[0]


def check_profit() -> None:
    # sold at 1.00, bought at 0.30: 0.70 in for a spread of 5
    spread = [("p", -1, 98.0, [(1.0, 1.1), (0.8, 0.9)]), ("p", 1, 93.0, [(0.2, 0.3), (0.1, 0.2)])]
    entry = 0.05 + 0.05 + 2 * 0.0007
    # out of the money: the credit is kept and the end costs nothing
    daily, t = by_hand(X1, spread, [100, 100, 100, 99, 99])
    assert np.isclose(t["pnl"] - t["cost"], 100 * 0.70 - 0.14)
    assert np.isclose(t["premium"], -80)
    assert not t["shares_left"]
    assert np.allclose(daily["0x"] * 300, [0, 0.10, 0.70, 0])
    assert np.isclose(daily["1x"].iloc[0] * 300, -entry)
    assert np.isclose(daily["2x"].sum() * 300, 0.80 - 2 * entry)
    # exactly at the strike: not exercised
    assert np.isclose(by_hand(X1, spread, [100, 100, 100, 98, 98])[1]["cost"], 100 * entry)
    # between the strikes: assigned, 2 lost, 100 shares sold at the close; waiting for the open costs 1 more
    daily, t = by_hand(X1, spread, [100, 100, 100, 96, 95], opens=[100, 100, 100, 96, 95])
    assert np.isclose(t["pnl"], 100 * (0.80 - 2))
    assert np.isclose(t["cost"], 100 * (entry + 0.0007 + 96e-4))
    assert t["shares_left"]
    assert np.isclose(t["gap"], -100)
    assert np.isclose(daily["gap"].iloc[-1] * 300, -1)
    # the shares held overnight receive the dividend
    t = by_hand(X1, spread, [100, 100, 100, 96, 95], [0, 0, 0, 0, 0.5], [100, 100, 100, 96, 95])[1]
    assert np.isclose(t["gap"], -50)
    # both in the money: the width is lost, the shares cancel, two fees and no overnight risk
    t = by_hand(X1, spread, [100, 100, 100, 90, 80])[1]
    assert np.isclose(t["pnl"], 100 * (0.80 - 5))
    assert np.isclose(t["cost"], 100 * (entry + 2 * 0.0007))
    assert t["gap"] == 0
    assert t["width"] == 500
    # the credit earns 3.6% / 360 a day
    daily, _ = by_hand(X1, spread, [100, 100, 100, 99, 99], rate=3.6)
    assert np.isclose(daily["0x"].sum() * 300, 0.80 + 1e-4 * (0.80 + 0.70))

    # one night: a condor whose call side ends in the money
    condor = [("p", -1, 98.0, [(0.5, 0.5)]), ("p", 1, 96.0, [(0.1, 0.1)]),
              ("c", -1, 102.0, [(0.5, 0.5)]), ("c", 1, 104.0, [(0.1, 0.1)])]  # fmt: skip
    daily, t = by_hand(X2, condor, [100, 100, 103, 103])
    assert np.isclose(t["pnl"], 100 * (0.80 - 1))
    assert np.allclose(daily["0x"] * 100, [0, -0.2, 0])

    # a fly pays most at its centre, and never loses more than the width less the credit
    fly = [("p", -1, 100.0, [(1.0, 1.0)]), ("c", -1, 100.0, [(1.0, 1.0)]),
           ("p", 1, 99.0, [(0.6, 0.6)]), ("c", 1, 101.0, [(0.6, 0.6)])]  # fmt: skip
    for end, want in ((100, 0.8), (100.5, 0.3), (103, -0.2), (90, -0.2)):
        assert np.isclose(by_hand(X4, fly, [100, 100, end, end])[1]["pnl"], 100 * want)

    # a sold call before an ex-dividend day: assigned when its time value is below the dividend
    for time_value, paid, early in ((0.3, 0.5, True), (0.7, 0.5, False), (0.3, 0.0, False)):
        call = [("c", -1, 101.0, [(1.0, 1.0), (2 + time_value,) * 2, (1.6, 1.6)])]
        close = [100, 100, 103, 102.5, 101, 101]
        daily, t = by_hand(X3, call, close, [0, 0, 0, paid, 0, 0])
        assert t["early"] == early
        assert np.isclose(t["pnl"], 100 * (1 - (2 if early else 0)))
        assert np.isclose(t["cost"], 0.07 + (0.07 + 103e-2 if early else 0))
        if early:
            assert np.allclose(daily["0x"] * 500, [0, -1, 0, 0, 0])
    # out of the money it is never assigned early
    call = [("c", -1, 105.0, [(0.1, 0.1), (0.1, 0.1), (0.1, 0.1)])]
    assert not by_hand(X3, call, [100, 100, 103, 102, 101, 101], [0, 0, 0, 1, 0, 0])[1]["early"]


def check_overlap() -> None:
    """Overlapping positions add up, each on its share of the capital, and never more calls than shares."""
    d, price, market = made_up()
    path, _ = assemble([d], price["close"], market, market[-1])
    none = pd.Series(0.0, market)
    for rule, (_, high) in LIFE.items():
        daily, trades = account(path, rule, price, none, market[0], market[-1])
        each = (trades["pnl"] - trades["cost"]) / 100 / trades["spot"] / high
        assert np.isclose(daily["1x"].sum(), each.sum())
        open_now = [((trades["entry"] <= x) & (trades["exit"] > x)).sum() for x in market]
        assert max(open_now) <= high
        for _, x in trades.groupby("phase"):  # one starting day out of `high` never overlaps itself
            assert (x["entry"].iloc[1:].to_numpy() >= x["exit"].iloc[:-1].to_numpy()).all()
    # dividends are recovered from the two closes
    paid = pd.DataFrame({"close": [100.0, 99.0, 99.0], "total": [98.0, 99.0, 99.0]})
    assert np.allclose(with_dividends(paid)["dividend"], [0, 2, 0])


def check_judge() -> None:
    good = {"sharpe": 1.0, "spy_sharpe": 0.5, "paired_t": 2.1, "alpha_t": 3.0, "alpha_bps": 1.0}
    assert all(judge(good, good, [good], [good]).values())
    bad = good | {"alpha_bps": -1.0, "alpha_t": 2.9, "paired_t": 1.9, "sharpe": 0.4}
    assert not any(judge(bad, bad, [good, bad], [good, bad]).values())


def check_commands() -> None:
    """`build` and `study` on made-up files in a temporary folder; the registry is replaced by a list."""
    d, price, market = made_up()
    history = pd.DataFrame({"TBILL": 3.6}, market)
    logged: list[tuple[Any, ...]] = []
    said = io.StringIO()
    half = [("2019-11-01", "2019-12-20"), ("2019-12-21", "2020-12-31")]
    with (
        TemporaryDirectory() as folder, redirect_stdout(said), np.errstate(all="ignore"),
        patch.object(old, "ROOT", Path(folder)), patch.object(old, "closes", lambda _: price),
        patch.object(first, "history", lambda: history), patch.object(second, "TRADE_BLOCK", 2),
        patch.object(first, "register", lambda *a, run_id: logged.append((*a, run_id))),
        patch.dict(globals(), {"prices": lambda _: price, "PERIODS": half}),
    ):  # fmt: skip
        raw = d.drop(columns=["dte", "true"]).assign(type=d["type"].map({"c": "call", "p": "put"}))
        for c in ("date", "expiration"):
            raw[c] = raw[c].dt.strftime("%Y-%m-%d")
        for symbol in old.SYMBOLS:
            where = Path(folder) / "eod_public" / "repo" / symbol.lower()
            where.mkdir(parents=True)
            for year, x in raw.groupby(raw["date"].str[:4]):
                x.to_parquet(where / f"options_{year}.parquet")
        with patch.dict(globals(), {"BUDGET": -1.0}):
            build("SPY")  # out of time at once: nothing written
        assert "0 of 2 years done" in said.getvalue()
        for symbol in old.SYMBOLS:
            build(symbol)
        whole = pd.read_parquet(Path(folder) / "expiry_SPY.parquet")
        assert not list(Path(folder).glob("*.tmp"))
        (Path(folder) / "expiry_SPY_2020.parquet").unlink()  # resumes with the missing year only
        build("SPY")
        pd.testing.assert_frame_equal(pd.read_parquet(Path(folder) / "expiry_SPY.parquet"), whole)
        pd.testing.assert_frame_equal(whole, assemble([d], price["close"], market, market[-1])[0])
        study()
        study("X3", "earlier-run")
        covered, _, shares = load("SPY", X3)
        assert abs(covered["0x"].corr(shares)) > 0.5  # the shares are in it
    assert [x[0][12:14] for x in logged] == ["x1", "x2", "x3", "x4", "x3"]
    assert [x[-1] for x in logged] == [""] * 4 + ["earlier-run"]
    for x in logged:
        assert {"1x", "2x"} <= set(x[5].columns)
        assert len(x[6]) == 2
        assert not x[5].isna().any().any()


def check() -> None:
    check_profit()
    check_judge()
    check_choice()
    check_path()
    check_overlap()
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
