"""Five options strategies on end-of-day quotes, journal 2026-12-22-options-strategies.

Run with the main checkout as the working directory:

    python <this script> build SPY   # chains -> chosen legs and their quotes; prints counts, no profit
    python <this script> study       # registered: all rules on SPY, QQQ and IWM (after three builds)
    ... slow                         # the same two commands for the second round

Data: data/options/eod_public/repo (the GitHub dataset), data/options/yahoo_<symbol>.json (Yahoo's chart API)
and history.parquet from `2026-12-22-options-data.py`. The rules are the constants below, part of the
pre-registration.
"""

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from scipy.stats import norm

from walkforward.research.metrics import max_drawdown, moments, sharpe_ratio

ROOT = Path("data/options")
SYMBOLS = ["SPY", "QQQ", "IWM"]
NEAR, FAR = (30, 21, 45), (90, 60, 130)  # target, lowest and highest days to expiry
SHORT_DELTA, LONG_DELTA = 0.25, 0.10
HOLD, REALISED = 5, 20
FEE = 0.07 / 100  # dollars a share a leg
MIN_T, MIN_T_ADD = 2.0, 2.58
PERIODS = [("2008", "2013"), ("2014", "2019"), ("2020", "2025")]
RULES = ["P1_put_spread", "P2_calm_put_spread", "P3_calm_condor", "P4_cheap_straddle", "P5_calendar"]
SECOND = {"P1_put_spread": "P6_slow_put_spread", "P3_calm_condor": "P7_slow_condor"}  # the second round
SUFFIX = ""
KEY = ["date", "expiration", "strike", "type"]

_spec = importlib.util.spec_from_file_location(
    "first", Path(__file__).with_name("2026-12-22-options-study.py")
)
assert _spec is not None
assert _spec.loader is not None
first = importlib.util.module_from_spec(_spec)
sys.modules["first"] = first
_spec.loader.exec_module(first)


def chains(symbol: str) -> pd.DataFrame:
    folder = ROOT / "eod_public" / "repo" / symbol.lower()
    parts = []
    for path in sorted(folder.glob("options_*.parquet")):
        d = pq.read_table(path, columns=[*KEY, "bid", "ask"]).to_pandas()
        d["date"], d["expiration"] = pd.to_datetime(d["date"]), pd.to_datetime(d["expiration"])
        d["dte"] = (d["expiration"] - d["date"]).dt.days.astype("int16")
        d = d[d["dte"].between(1, FAR[2]) & (d["ask"] > 0) & (d["ask"] >= d["bid"])].copy()
        d["type"] = d["type"].str.lower().str[0]
        parts.append(d)
    return pd.concat(parts, ignore_index=True)


def nearest_expiry(d: pd.DataFrame, window: tuple[int, int, int]) -> pd.Series:
    target, low, high = window
    e = d.loc[d["dte"].between(low, high), ["date", "expiration", "dte"]].drop_duplicates()
    e = e.assign(gap=(e["dte"] - target).abs()).sort_values(["date", "gap", "dte"])
    return e.groupby("date")["expiration"].first()


def black_vol(price: np.ndarray, f: np.ndarray, k: np.ndarray, t: np.ndarray, sign: np.ndarray) -> np.ndarray:
    """Black-76 volatility by bisection between 1% and 400% (undiscounted: at most four months)."""
    low, high = np.full(len(price), 0.01), np.full(len(price), 4.0)
    for _ in range(40):
        vol = (low + high) / 2
        d1 = np.log(f / k) / (vol * np.sqrt(t)) + vol * np.sqrt(t) / 2
        value = sign * (f * norm.cdf(sign * d1) - k * norm.cdf(sign * (d1 - vol * np.sqrt(t))))
        low, high = np.where(value < price, vol, low), np.where(value < price, high, vol)
    return (low + high) / 2


def at_the_money(d: pd.DataFrame, expiry: pd.Series, spot: pd.Series) -> pd.DataFrame:
    """By date: the strike nearest the spot with both quotes, the forward and the straddle's volatility."""
    x = d[d["expiration"].to_numpy() == expiry.reindex(d["date"]).to_numpy()]
    x = x.assign(mid=(x["bid"] + x["ask"]) / 2)
    both = x[x["type"] == "c"].merge(x[x["type"] == "p"], on=KEY[:3], suffixes=("_c", "_p"))
    both = both[(both["bid_c"] > 0) & (both["bid_p"] > 0)]
    both["gap"] = (both["strike"] - spot.reindex(both["date"]).to_numpy()).abs()
    a = both.sort_values(["date", "gap", "strike"]).groupby("date").first()
    forward = a["strike"] + a["mid_c"] - a["mid_p"]
    years = a["dte_c"] / 365
    vol = (a["mid_c"] + a["mid_p"]) / (forward * np.sqrt(years)) * np.sqrt(np.pi / 2)
    return pd.DataFrame(
        {"expiration": a["expiration"], "strike": a["strike"], "forward": forward, "vol": vol}
    )


def closes(symbol: str) -> pd.DataFrame:
    raw = json.loads((ROOT / f"yahoo_{symbol}.json").read_text(encoding="utf-8"))["chart"]["result"][0]
    stamps = pd.to_datetime(raw["timestamp"], unit="s", utc=True).tz_convert("America/New_York")
    index = stamps.tz_localize(None).normalize()
    quote = raw["indicators"]
    return pd.DataFrame(
        {"close": quote["quote"][0]["close"], "total": quote["adjclose"][0]["adjclose"]}, index=index
    ).dropna()


def legs_of(d: pd.DataFrame, spot: pd.Series) -> pd.DataFrame:
    """One row a leg for every rule and decision date: contract, and +1 for bought or -1 for sold."""
    near = at_the_money(d, nearest_expiry(d, NEAR), spot)
    far = at_the_money(d, nearest_expiry(d, FAR), spot)
    up = near["vol"] < far["vol"].reindex(near.index)
    realised = np.log(spot).diff().rolling(REALISED).std() * np.sqrt(252)
    cheap = near["vol"] < realised.reindex(near.index)

    x = d[d["expiration"].to_numpy() == near["expiration"].reindex(d["date"]).to_numpy()].copy()
    x = x[x["bid"] > 0]
    f = near["forward"].reindex(x["date"]).to_numpy()
    sign = np.where(x["type"] == "c", 1.0, -1.0)
    x, f, sign = (
        x[sign * (x["strike"] - f) > 0],
        f[sign * (x["strike"] - f) > 0],
        sign[sign * (x["strike"] - f) > 0],
    )
    k, t = x["strike"].to_numpy(), x["dte"].to_numpy() / 365
    vol = black_vol(((x["bid"] + x["ask"]) / 2).to_numpy(), f, k, t, sign)
    x["delta"] = norm.cdf(sign * (np.log(f / k) / (vol * np.sqrt(t)) + vol * np.sqrt(t) / 2))

    def closest(right: str, delta: float) -> pd.DataFrame:
        y = x[x["type"] == right]
        y = y.assign(gap=(y["delta"] - delta).abs()).sort_values(["date", "gap", "strike"])
        return y.groupby("date").first()[["expiration", "strike"]]

    out = []

    def add(rules: dict[str, pd.Series], right: str, side: int, chosen: pd.DataFrame) -> None:
        for rule, when in rules.items():
            keep = chosen[when.reindex(chosen.index, fill_value=False).to_numpy(dtype=bool)]
            out.append(keep.reset_index().assign(rule=rule, type=right, side=side))

    always = pd.Series(True, index=near.index)
    for right, rules in {
        "p": {RULES[0]: always, RULES[1]: up, RULES[2]: up}, "c": {RULES[2]: up},
    }.items():  # fmt: skip
        sold, bought = closest(right, SHORT_DELTA), closest(right, LONG_DELTA)
        fine = (sold["strike"] != bought["strike"].reindex(sold.index)) & bought["strike"].reindex(
            sold.index
        ).notna()
        add(rules, right, -1, sold[fine])
        add(rules, right, 1, bought.reindex(sold.index[fine]))
    atm = near[["expiration", "strike"]]
    back = atm.assign(expiration=far["expiration"].reindex(atm.index)).dropna()
    for right in "cp":
        add({RULES[3]: cheap}, right, 1, atm)
        add({RULES[4]: up}, right, -1, atm.loc[back.index])
        add({RULES[4]: up}, right, 1, back)
    return pd.concat(out, ignore_index=True).rename(columns={"date": "decision"})


def build(symbol: str) -> None:
    d = chains(symbol)
    sessions = pd.DatetimeIndex(sorted(d["date"].unique()))
    spot = closes(symbol)["close"]
    legs = legs_of(d, spot)
    legs["trade"] = legs["rule"] + legs["decision"].dt.strftime("%Y%m%d")
    place = sessions.get_indexer(legs["decision"])
    legs = legs[place + 1 + HOLD < len(sessions)]
    place = place[place + 1 + HOLD < len(sessions)]
    path = pd.concat(
        [legs.assign(step=n, date=sessions[place + 1 + n]) for n in range(HOLD + 1)], ignore_index=True
    )
    path = path.merge(d[[*KEY, "bid", "ask"]], on=KEY, how="left")
    path = path.sort_values(["trade", "side", "type", "expiration", "strike", "step"])
    # a position is opened only if every leg has a quote at the fill
    first_quote = path[path["step"] == 0].groupby("trade")["ask"].apply(lambda s: s.notna().all())
    size = path[path["step"] == 0].groupby("trade").size()
    whole = (size == 4) | ~size.index.str.startswith(RULES[2])  # a condor needs all four legs
    path = path[path["trade"].map(first_quote & whole).to_numpy(dtype=bool)].reset_index(drop=True)
    path["missing"] = path["ask"].isna()
    contract = ["trade", "side", "type", "expiration", "strike"]
    path[["bid", "ask"]] = path.groupby(contract, sort=False)[["bid", "ask"]].ffill()
    path["spot"] = spot.reindex(path["decision"]).to_numpy()
    path.to_parquet(ROOT / f"strategies_{symbol}{SUFFIX}.parquet")
    print(
        symbol,
        sessions[0].date(),
        sessions[-1].date(),
        len(sessions),
        "sessions; no spot:",
        path["spot"].isna().sum(),
    )
    opened = path[path["step"] == 0].groupby("rule")["trade"].nunique()
    wanted = legs.groupby("rule")["trade"].nunique()
    count = pd.DataFrame({"chosen": wanted, "opened": opened,
                          "legs": path[path.step == 0].groupby("rule").size() / opened,
                          "missing_marks": path.groupby("rule")["missing"].mean().round(4),
                          "missing_exits": path[path.step == HOLD].groupby("rule")["missing"].mean().round(4)
                          })  # fmt: skip
    print(count.to_string())


def returns(symbol: str, rule: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Daily excess returns on 5 x the shares' value (gross, 1x, 2x), and one row a trade
    in dollars a contract."""
    p = pd.read_parquet(ROOT / f"strategies_{symbol}{SUFFIX}.parquet")
    p = p[p["rule"] == rule].copy()
    price = closes(symbol)
    sessions = pd.DatetimeIndex(
        price.index[(price.index >= p["date"].min()) & (price.index <= p["date"].max())]
    )
    p["value"] = p["side"] * (p["bid"] + p["ask"]) / 2
    p["cost"] = np.where(p["step"].isin([0, HOLD]), (p["ask"] - p["bid"]) / 2 + FEE, 0.0)
    t = p.groupby(["trade", "step"]).agg(date=("date", "first"), spot=("spot", "first"),
                                         value=("value", "sum"),
                                         cost=("cost", "sum")).reset_index()  # fmt: skip
    before = t.groupby("trade")["value"].shift(1)
    days = (t["date"] - t.groupby("trade")["date"].shift(1)).dt.days
    bill = first.history()["TBILL"].dropna().reindex(sessions, method="ffill").shift(1).bfill() / 100
    interest = before * bill.reindex(t["date"]).to_numpy() * days / 360
    t["pnl"] = (t["value"] - before - interest).fillna(0.0)
    scaled = (
        t[["pnl", "cost"]]
        .div(t["spot"] * HOLD, axis=0)
        .groupby(t["date"])
        .sum()
        .reindex(sessions, fill_value=0.0)
    )
    daily = pd.DataFrame({f"{n}x": scaled["pnl"] - n * scaled["cost"] for n in range(3)})
    trades = t.groupby("trade").agg(entry=("date", "first"), premium=("value", "first"), pnl=("pnl", "sum"),
                                    cost=("cost", "sum"))  # fmt: skip
    trades[["premium", "pnl", "cost"]] *= 100
    return daily, trades


def share_excess(symbol: str, sessions: pd.DatetimeIndex) -> pd.Series:
    r = closes(symbol)["total"].pct_change()
    return (r - first.bill_returns(first.history()["TBILL"].dropna(), pd.DatetimeIndex(r.index))).reindex(
        sessions
    )


def study() -> None:
    table, lagged = {}, {}
    for rule in SECOND if SUFFIX else RULES:
        label = SECOND[rule] if SUFFIX else rule
        daily, trades = returns("SPY", rule)
        spy = share_excess("SPY", pd.DatetimeIndex(daily.index))
        keep = spy.notna()
        daily, spy = daily[keep], spy[keep]
        gross, one, two = (first.compare(daily[c], spy) for c in ("0x", "1x", "2x"))
        periods = {f"{a}-{b}": first.compare(daily["1x"][a:b], spy[a:b]) for a, b in PERIODS}
        others, twins = {}, {}
        for symbol in SYMBOLS[1:]:
            r = returns(symbol, rule)[0]["1x"]
            own = share_excess(symbol, pd.DatetimeIndex(r.index))
            r, own = r[own.notna()], own[own.notna()]
            others[f"options_{symbol.lower()}_{label.lower()}"] = r
            twins[symbol] = first.compare(r, own)
        net = trades["pnl"] - trades["cost"]
        stats = {"trades": len(trades), "gross": trades["pnl"].mean(), "cost": trades["cost"].mean(),
                 "net": net.mean(),
                 "hit_rate": (net > 0).mean(), "worst": net.min(),
            "premium": trades["premium"].mean()}  # fmt: skip
        checks = {
            "replaces_spy_sharpe": one["sharpe"] > one["spy_sharpe"],
            "replaces_spy_paired_t": one["paired_t"] >= MIN_T,
            "replaces_spy_2x": two["sharpe"] > 0,
            "adds_t": one["alpha_t"] >= MIN_T_ADD, "adds_2x": two["alpha_bps"] > 0,
            "adds_every_period": all(p["alpha_bps"] > 0 for p in periods.values()),
            "adds_twins": all(p["alpha_bps"] > 0 for p in twins.values()),
        }  # fmt: skip
        metrics: dict[str, Any] = {
            "gross": gross, "1x": one, "2x": two, "periods": periods, "twins": twins, "trade": stats,
            "max_drawdown": max_drawdown(1 + daily["1x"].cumsum()), "worst_day": daily["1x"].min(),
            "skew": moments(daily["1x"])[0], "by_year": daily["1x"].groupby(daily.index.year).sum().to_dict(),
        }  # fmt: skip
        config = {"journal": "2026-12-22-options-strategies", "rule": label, "near": NEAR,
                  "far": FAR, "hold": HOLD,
                  "deltas": [SHORT_DELTA, LONG_DELTA], "realised": REALISED,
                  "fee_a_contract": FEE * 100}  # fmt: skip
        name = f"options_spy_{label.lower()}"
        frame = daily.assign(spy=spy)
        first.register(
            name, "options:eod_quotes", config, metrics, checks, frame, others, {"trades": trades}, frame
        )
        near_by = pd.concat([spy, spy.shift(1), spy.shift(-1)], axis=1).dropna()
        m = np.column_stack([np.ones(len(near_by)), near_by.to_numpy()])
        lagged[label] = first.newey_west(daily["0x"].reindex(near_by.index).to_numpy(), m)[0]
        table[label] = {
            "sharpe gross": gross["sharpe"], "1x": one["sharpe"], "2x": two["sharpe"],
            "SPY": one["spy_sharpe"],
            "paired t": one["paired_t"], "alpha t gross": gross["alpha_t"], "alpha t": one["alpha_t"],
            "beta": one["beta"],
            **{k: p["alpha_t"] for k, p in periods.items()}, **{k: p["alpha_t"] for k, p in twins.items()},
            "sharpe QQQ": sharpe_ratio(next(iter(others.values())), 252), **stats,
        }  # fmt: skip
    print(pd.DataFrame(table).round(2).to_string())
    print(
        "gross alpha t with SPY's previous and next session:",
        {k: round(float(v), 2) for k, v in lagged.items()},
    )


if __name__ == "__main__":
    if sys.argv[-1] == "slow":  # the second round
        NEAR, HOLD, MIN_T_ADD, SUFFIX = (45, 32, 60), 15, 2.69, "_slow"
    if sys.argv[1] == "build":
        build(sys.argv[2])
    else:
        study()
