"""Five option rules on relative prices, weekends and short moves, journal 2026-12-22-options-third-batch.

Run with the main checkout as the working directory:

    python <this script> check                # made-up quotes with known answers; no real data
    python <this script> build SPY            # chains -> legs and their quotes, a file a year; no profit
    python <this script> count                # trades, spreads and gaps by rule (after the three builds)
    python <this script> study                # registered: all rules
    python <this script> study W3 [run id]    # one rule; the run id completes an interrupted run

`build` stops after about 45 seconds; run it again until it says "complete". Data and costs as in the
earlier batches, whose functions are reused. Writes data/options/third_<symbol>_*.parquet.
The rules are the constants below, part of the pre-registration.
"""

import importlib.util
import io
import json
import sys
import time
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
    "expiry", Path(__file__).with_name("2026-12-22-options-to-expiry.py")
)
assert _spec is not None
assert _spec.loader is not None
expiry = importlib.util.module_from_spec(_spec)
sys.modules["expiry"] = expiry
_spec.loader.exec_module(expiry)
second, old, first = expiry.second, expiry.old, expiry.first

W1, W2, W3, W4, W5 = "W1_forecast_gap", "W2_fund_pair", "W3_weekend_put_spread", "W4_rebound_call_spread", (
    "W5_calls_after_fear"
)  # fmt: skip
RULES = [W1, W2, W3, W4, W5]
FLY = "FL_iron_fly"  # the position of both W1 and W2, followed from every session
HOLD = {FLY: 10, W3: 1, W4: 5}  # sessions from the fill to the exit; W5 is held until it expires
LEGS = {FLY: 4, W3: 2, W4: 2, W5: 1}
HEDGED = {FLY, W3}
WEEKEND, FORTNIGHT = (10, 6, 16), (14, 13, 24)  # target, lowest and highest days to expiry
expiry.LIFE[W5] = (6, 10)  # sessions from the fill to the settlement, the shortest; its functions read this
CALL_DELTA = 0.20
MONTH, FIT = 21, 252  # W1: sessions forecast, and the fewest past outcomes the forecast is fitted on
PAST, FEWEST, FAR_OUT = 252, 200, 1.0  # W1, W2: standard deviations away from the past year's average
FALL = 3  # W4: sessions of the fall, which must reach one implied standard deviation
CALMER, RECENT = 0.85, 10  # W5
PAIRS = {"IWM-SPY": ("IWM", "SPY"), "QQQ-SPY": ("QQQ", "SPY"), "IWM-QQQ": ("IWM", "QQQ")}
SHARE_COST = 1e-4  # of the shares traded, a side
OPTION_RULES = 23  # 2 + 7 + 5 + 4 earlier ones and these five
MIN_T, MIN_T_ADD = 2.0, round(float(norm.ppf(1 - 0.05 / OPTION_RULES / 2)), 2)
MAX_RUIN = 0.10  # W5: chance that $10,000 loses half in 50 trades, one contract at a time
PERIODS = old.PERIODS
MAX_DAYS, TAIL = 45, 16  # calendar days to expiry kept; sessions of the next year that finish a year's trades
BUDGET = 45.0  # seconds of a build step
KEY = old.KEY


# ---------------------------------------------------------------- prices and signals
def prices(symbol: str) -> pd.DataFrame:
    """`expiry.prices` with the day's high and low."""
    raw = json.loads((old.ROOT / f"yahoo_{symbol}.json").read_text(encoding="utf-8"))["chart"]["result"][0]
    stamps = pd.to_datetime(raw["timestamp"], unit="s", utc=True).tz_convert("America/New_York")
    days, quote = stamps.tz_localize(None).normalize(), raw["indicators"]["quote"][0]
    p = expiry.prices(symbol)
    return p.assign(**{c: pd.Series(quote[c], days).reindex(p.index) for c in ("high", "low")})


def day_variance(p: pd.DataFrame) -> pd.Series:
    """Variance of one session: the night's move squared plus Garman and Klass's estimate for the day."""
    night = np.log((p["open"] + p["dividend"]) / p["close"].shift(1))
    day = 0.5 * np.log(p["high"] / p["low"]) ** 2 - (2 * np.log(2) - 1) * np.log(p["close"] / p["open"]) ** 2
    return (night**2 + day).clip(lower=1e-8)


def forecast(p: pd.DataFrame) -> pd.Series:
    """Yearly volatility expected over the next MONTH sessions: the log of the average variance regressed on
    those of the last 1, 5 and 22 sessions. On date t only months that ended by t are used in the fit."""
    v = day_variance(p)
    x = np.column_stack([np.ones(len(v)), *(np.log(v.rolling(n).mean()) for n in (1, 5, 22))])
    y = np.log(v.rolling(MONTH).mean().shift(-MONTH)).to_numpy()
    usable = np.isfinite(x).all(axis=1) & np.isfinite(y)
    a, b = np.where(usable[:, None], x, 0.0), np.where(usable, y, 0.0)

    def ended(z: np.ndarray) -> np.ndarray:
        """Sums over the rows whose month is over."""
        total = np.cumsum(z, axis=0)
        return np.concatenate([np.zeros((MONTH, *z.shape[1:])), total[:-MONTH]])

    n, xx = ended(usable.astype(float)), ended(a[:, :, None] * a[:, None, :])
    xy, yy = ended(a * b[:, None]), ended(b**2)
    out = np.full(len(v), np.nan)
    for i in np.flatnonzero((n >= FIT) & np.isfinite(x).all(axis=1)):
        coef = np.linalg.solve(xx[i], xy[i])
        noise = (yy[i] - coef @ xy[i]) / n[i]
        out[i] = np.sqrt(252 * np.exp(x[i] @ coef + noise / 2))
    return pd.Series(out, p.index)


def score(x: pd.Series) -> pd.Series:
    """Distance from the average of the PAST sessions before, in their standard deviations."""
    before = x.shift(1).rolling(PAST, min_periods=FEWEST)
    return (x - before.mean()) / before.std()


def extreme(z: pd.Series) -> pd.Series:
    """+1 where rich, -1 where cheap, 0 between; dates without a score are left out."""
    z = z.dropna()
    return pd.Series(np.where(z >= FAR_OUT, 1, np.where(z <= -FAR_OUT, -1, 0)), z.index)


def forecast_gap(vol: pd.Series, p: pd.DataFrame) -> pd.Series:
    return extreme(score(np.log(vol / forecast(p).reindex(vol.index))))


def fund_gap(one: pd.DataFrame, two: pd.DataFrame) -> pd.Series:
    """+1 where the first fund's volatility is rich against the second's, for the same expiry."""
    both = one.add_suffix("_1").join(two.add_suffix("_2"), how="inner")
    both = both[both["expiration_1"] == both["expiration_2"]]
    return extreme(score(np.log(both["vol_1"] / both["vol_2"])))


def fell(vol: pd.Series, close: pd.Series) -> pd.Series:
    """1 where the last FALL sessions lost one standard deviation, as implied when they began."""
    then = vol.reindex(close.index).ffill(limit=FALL).shift(FALL)
    move = np.log(close / close.shift(FALL)) / (then * np.sqrt(FALL / 252))
    move = move.reindex(vol.index).dropna()
    return (move <= -1).astype(int)


def calmer(vol: pd.Series) -> pd.Series:
    """1 where a recent high, above the past year's average, is over by a good part."""
    high, usual = vol.rolling(RECENT).max(), vol.shift(1).rolling(PAST, min_periods=FEWEST).mean()
    known = high.notna() & usual.notna()
    return ((high > usual) & (vol <= CALMER * high))[known].astype(int)


# ---------------------------------------------------------------- choosing the contracts
def before_weekends(market: pd.DatetimeIndex, quoted: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """Decision dates of W3: the fill is the next session's close, and the one after comes three or more
    calendar days later. The exchange calendar is known beforehand. Both need quotes."""
    out = [market[i] for i in range(len(market) - 2)
           if (market[i + 2] - market[i + 1]).days >= 3 and market[i : i + 3].isin(quoted).all()]  # fmt: skip
    return pd.DatetimeIndex(out)


def select(
    d: pd.DataFrame, spot: pd.Series, market: pd.DatetimeIndex, weekends: pd.DatetimeIndex
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """One row a leg for every position and decision date, from that date's quotes alone; side +1 is bought.
    The fly is written as sold; W1 and W2 choose the side later. Also each date's near volatility."""
    near = old.at_the_money(d, old.nearest_expiry(d, old.NEAR), spot)
    week = old.at_the_money(d, old.nearest_expiry(d, WEEKEND), spot)
    two = old.at_the_money(d, old.nearest_expiry(d, FORTNIGHT), spot)
    lives = expiry.expiry_for(expiry.lives(d, market), W5)
    last = old.at_the_money(d, lives["expiration"], spot)
    pick = second.closest
    x = second.out_of_the_money(d, near)
    low, high = pick(x, "p", 0.10)["strike"], pick(x, "c", 0.10)["strike"]
    plan = {
        FLY: (near, [("p", -1, near["strike"]), ("c", -1, near["strike"]), ("p", 1, low), ("c", 1, high)])
    }
    x = second.out_of_the_money(d[d["date"].isin(weekends)], week)
    plan[W3] = week, [("p", -1, pick(x, "p", 0.25)["strike"]), ("p", 1, pick(x, "p", 0.10)["strike"])]
    x = second.out_of_the_money(d, two)
    plan[W4] = two, [("c", 1, pick(x, "c", 0.50)["strike"]), ("c", -1, pick(x, "c", 0.25)["strike"])]
    plan[W5] = last, [("c", 1, pick(second.out_of_the_money(d, last), "c", CALL_DELTA)["strike"])]
    out = []
    for rule, (atm, legs) in plan.items():
        strikes = pd.concat([k for *_, k in legs], axis=1, sort=True).dropna()
        k = strikes.to_numpy()
        if rule == FLY:
            strikes = strikes[(k[:, 2] < k[:, 0]) & (k[:, 1] < k[:, 3])]
        elif len(legs) == 2:
            strikes = strikes[k[:, 0] != k[:, 1]]
        life = lives["life"].reindex(strikes.index).to_numpy() if rule == W5 else HOLD[rule]
        for n, (right, side, _) in enumerate(legs):
            out.append(pd.DataFrame({
                "decision": strikes.index, "rule": rule, "leg": n, "type": right, "side": side,
                "strike": strikes.iloc[:, n].to_numpy(),
                "expiration": atm["expiration"].reindex(strikes.index).to_numpy(), "life": life,
            }))  # fmt: skip
    legs = pd.concat(out, ignore_index=True)
    return legs.astype({"life": int}), near[["expiration", "vol"]]


# ---------------------------------------------------------------- following their quotes
def follow(
    d: pd.DataFrame, spot: pd.Series, market: pd.DatetimeIndex, quoted: pd.DatetimeIndex,
    decisions: pd.DatetimeIndex,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:  # fmt: skip
    """Positions decided on `decisions`, by session: step -1 is the decision, 0 the fill, `life` the exit or
    settlement. `d` also holds the sessions after them. W5 lives on the exchange calendar, the others on
    the sessions with quotes. Also the near volatilities, and by position whether it was opened."""
    legs, signal = select(d[d["date"].isin(decisions)], spot, market, before_weekends(market, quoted))
    parts = []
    for rule, every in legs.groupby("rule"):
        calendar = market[market <= quoted[-1]] if rule == W5 else quoted
        place = calendar.get_indexer(every["decision"])
        keep = place + 1 + every["life"].to_numpy() < len(calendar)
        x, place = every[keep].reset_index(drop=True), place[keep]
        rows = x.loc[x.index.repeat(x["life"] + 2)]
        rows = rows.assign(step=rows.groupby(level=0).cumcount() - 1)
        rows["date"] = calendar[np.repeat(place, x["life"] + 2) + 1 + rows["step"].to_numpy()]
        parts.append(rows)
    path = pd.concat(parts, ignore_index=True)
    path = path.merge(d[[*KEY, "bid", "ask"]], on=KEY, how="left", validate="many_to_one")
    path["trade"] = path["rule"].str[:2] + path["decision"].dt.strftime("%Y%m%d")
    settles = path["rule"] == W5
    assert (path.loc[~settles, "date"] < path.loc[~settles, "expiration"]).all(), "would reach its expiry"
    path["missing"] = path["ask"].isna() & ~(settles & (path["step"] == path["life"]))
    # opened only if every leg has a bid and an ask at the fill
    unfilled = (path["step"] == 0) & ~((path["bid"] > 0) & path["ask"].notna())
    wanted = path.drop_duplicates("trade")[["trade", "rule", "decision"]]
    wanted = wanted.assign(opened=~wanted["trade"].isin(path.loc[unfilled, "trade"]))
    path = path[~path["trade"].isin(path.loc[unfilled, "trade"])].reset_index(drop=True)
    path["delta"] = np.nan
    hedged = path["rule"].isin(HEDGED).to_numpy()
    path.loc[hedged, "delta"] = second.position_deltas(path[hedged], d, spot)
    path = path.sort_values(["trade", "leg", "step"]).reset_index(drop=True)
    columns = ["bid", "ask", "delta"]
    path[columns] = path.groupby(["trade", "leg"], sort=False)[columns].ffill()
    path["spot"] = spot.reindex(path["decision"]).to_numpy()
    size = path[path["step"] == 0].groupby(["rule", "trade"]).size().reset_index(name="legs")
    assert (size["legs"] == size["rule"].map(LEGS)).all()
    return path, signal, wanted.reset_index(drop=True)


# ---------------------------------------------------------------- real files
def quotes(path: Path, last: str = "9999") -> pd.DataFrame:
    """A year's quotes up to `last` with at most MAX_DAYS to expiry, with the first study's filters."""
    text = ["date", "expiration", "type"]
    parts = []
    for batch in pq.ParquetFile(path, read_dictionary=text).iter_batches(
        batch_size=500_000, columns=[*KEY, "bid", "ask"]
    ):
        d = batch.to_pandas()
        names = d["date"].cat.categories.astype(str)
        d = d[(names <= last)[d["date"].cat.codes]]
        for c in ("date", "expiration"):
            d[c] = pd.to_datetime(d[c].cat.categories)[d[c].cat.codes]
        d["dte"] = (d["expiration"] - d["date"]).dt.days.astype("int16")
        d = d[d["dte"].between(1, MAX_DAYS) & (d["ask"] > 0) & (d["ask"] >= d["bid"])]
        parts.append(d.assign(type=d["type"].astype(str).str.lower().str[0]))
    return pd.concat(parts, ignore_index=True)


def step_files(symbol: str, year: str) -> list[Path]:
    return [old.ROOT / f"third_{symbol}_{year}_{part}.parquet" for part in ("signal", "wanted", "path")]


def build(symbol: str) -> bool:
    """A year at a time; a year is done when its last file, the path, is there."""
    began, sources = time.monotonic(), second.files(symbol)
    years = [p.stem[-4:] for p in sources]
    price = expiry.prices(symbol)
    market = pd.DatetimeIndex(price.index)
    dates = [expiry.dates_in(p) for p in sources]
    quoted = dates[0].append(dates[1:])
    quoted = quoted[quoted.isin(market)]
    expiry.save(pd.DataFrame({"session": quoted}), old.ROOT / f"third_{symbol}_sessions.parquet")
    for i, year in enumerate(years):
        targets = step_files(symbol, year)
        if targets[-1].exists():
            continue
        if time.monotonic() - began > BUDGET:
            done = sum(step_files(symbol, y)[-1].exists() for y in years)
            print(f"{symbol}: {done} of {len(years)} years done; run again")
            return False
        parts = [quotes(sources[i])]
        if i + 1 < len(sources):
            parts.append(quotes(sources[i + 1], str(dates[i + 1][:TAIL][-1].date())))
        d = pd.concat(parts, ignore_index=True)
        d = d[d["date"].isin(market)]
        path, signal, wanted = follow(d, price["close"], market, quoted, dates[i])
        for frame, target in zip([signal, wanted, path], targets, strict=True):
            expiry.save(frame, target)
    print(f"{symbol}: complete, {len(years)} years, {len(quoted)} sessions with quotes")
    return True


def read(symbol: str, part: str, rule: str = "") -> pd.DataFrame:
    where = [("rule", "==", rule)] if rule else None
    places = [old.ROOT / f"third_{symbol}_{p.stem[-4:]}_{part}.parquet" for p in second.files(symbol)]
    missing = [p.name for p in places if not p.exists()]
    if missing:
        raise SystemExit(f"build {symbol} first: {missing[0]}")
    x = pd.concat([pd.read_parquet(p, filters=where) for p in places])
    return x if part == "signal" else x.reset_index(drop=True)


def signals(rule: str, name: str) -> dict[str, pd.Series]:
    """By fund, the side of the rule's position on each date it could judge: 1 as written in `select`,
    -1 the opposite, 0 none."""
    if rule == W2:
        one, two = PAIRS[name]
        side = fund_gap(read(one, "signal"), read(two, "signal"))
        return {one: side, two: -side}
    vol = read(name, "signal")["vol"]
    if rule == W1:
        return {name: forecast_gap(vol, prices(name))}
    if rule == W4:
        return {name: fell(vol, prices(name)["close"])}
    if rule == W5:
        return {name: calmer(vol)}
    return {name: pd.Series(1, vol.index)}


def chosen(rule: str, name: str) -> tuple[dict[str, pd.Series], dict[str, pd.Series]]:
    """`signals`, and by fund the side of each opened trade (of a pair: opened in both funds)."""
    sides, position = signals(rule, name), FLY if rule in (W1, W2) else rule
    opened = {}
    for symbol, side in sides.items():
        x = read(symbol, "wanted")
        x = x[(x["rule"] == position) & x["opened"]].set_index("trade")["decision"]
        s = x.map(side).fillna(0).astype(int)
        opened[symbol] = s[s != 0]
    common = set.intersection(*(set(s.index) for s in opened.values()))
    return sides, {k: s[s.index.isin(common)] for k, s in opened.items()}


def names(rule: str) -> list[str]:
    """The test first, then the two replications."""
    return list(PAIRS) if rule == W2 else list(old.SYMBOLS)


def count() -> None:
    """Trades by year, spreads at the fill and gaps in the quotes. No profit."""
    for rule in RULES:
        table, notes = {}, []
        for name in names(rule):
            sides, trades = chosen(rule, name)
            wanted = int((next(iter(sides.values())) != 0).sum())
            if rule == W3:  # only the sessions before a weekend
                wanted = int((read(name, "wanted")["rule"] == W3).sum())
            for symbol, s in trades.items():
                p = read(symbol, "path", FLY if rule in (W1, W2) else rule)
                p = p[p["trade"].isin(s.index)]
                fill, later = p[p["step"] == 0], p[p["step"] > 0]
                spread = (fill["ask"] - fill["bid"]).groupby(fill["trade"]).sum()
                exits = later[later["step"] == later["life"]]
                notes.append({
                    "test": name, "fund": symbol, "signals": wanted, "opened": len(s),
                    "as written": int((s > 0).sum()), "spread, all legs": round(spread.median(), 3),
                    "p90": round(spread.quantile(0.9), 3), "missing marks": round(later["missing"].mean(), 4),
                    "missing exits": round(exits["missing"].mean(), 4),
                })  # fmt: skip
            year = pd.to_datetime(s.index.str[2:]).year
            table[name] = pd.Series(year).value_counts().sort_index()
        print(f"\n{rule}\n{pd.DataFrame(notes).to_string(index=False)}")
        print(pd.DataFrame(table).fillna(0).astype(int).T.to_string())


# ---------------------------------------------------------------- profit
def account(
    path: pd.DataFrame, sides: pd.Series, price: pd.DataFrame, bill: pd.Series, start: Any, end: Any,
    lag: int = 1,
) -> tuple[pd.DataFrame, pd.DataFrame]:  # fmt: skip
    """Positions closed at quotes (all but W5). Daily excess returns on (sessions held) x the shares' value at
    0x, 1x and 2x costs, and one row a trade in dollars a contract. `sides` turns a trade around with -1.
    Hedged ones own minus their delta in shares: traded at a session's close, with the delta seen `lag`
    sessions before. No hedge is traded at the exit but its closing."""
    p = path[path["trade"].isin(sides.index)].copy()
    rule, hold = p["rule"].iloc[0], int(p["life"].iloc[0])
    side = p["side"] * p["trade"].map(sides)
    p["value"] = side * (p["bid"] + p["ask"]) / 2
    p["fee"] = np.where(p["step"].isin([0, hold]), (p["ask"] - p["bid"]) / 2 + old.FEE, 0.0)
    p["delta"] = side * p["delta"]
    g = p.groupby(["trade", "step"])
    t = g.agg(decision=("decision", "first"), date=("date", "first"), spot=("spot", "first"),
              value=("value", "sum"), cost=("fee", "sum")).reset_index()  # fmt: skip
    t["delta"] = g["delta"].sum(min_count=LEGS[rule]).to_numpy()
    g = t.groupby("trade")
    owned = t["step"] >= 1
    known = bill.reindex(price.index, method="ffill").shift(1).bfill() / 100  # the yield of the day before
    interest = known.reindex(t["date"]).to_numpy() * (t["date"] - g["date"].shift(1)).dt.days / 360
    before = g["value"].shift(1)
    t["pnl"] = (t["value"] - before * (1 + interest)).where(owned, 0.0)
    if rule in HEDGED:
        close, total = (
            pd.Series(price[c].reindex(t["date"]).to_numpy(), t.index) for c in ("close", "total")
        )
        shares = (-g["delta"].shift(lag)).where(t["step"].between(0, hold - 1), 0.0)
        had = shares.groupby(t["trade"]).shift(1).fillna(0.0)
        growth = total / total.groupby(t["trade"]).shift(1) - 1 - interest
        t["pnl"] += (had * close.groupby(t["trade"]).shift(1) * growth).where(owned, 0.0)
        t["cost"] += (shares - had).abs() * close * SHARE_COST
    assert not t[["pnl", "cost", "spot"]].isna().any().any(), rule
    days = pd.DatetimeIndex(price.index[(price.index >= start) & (price.index <= end)])
    t = t[t["step"] >= 0]
    assert t["date"].isin(days).all()
    scaled = t[["pnl", "cost"]].div(t["spot"] * hold, axis=0).groupby(t["date"]).sum()
    scaled = scaled.reindex(days, fill_value=0.0)
    daily = pd.DataFrame({f"{n}x": scaled["pnl"] - n * scaled["cost"] for n in range(3)})
    trades = t.groupby("trade").agg(
        decision=("decision", "first"), entry=("date", "first"), exit=("date", "last"),
        spot=("spot", "first"), premium=("value", "first"), entry_cost=("cost", "first"),
        pnl=("pnl", "sum"), cost=("cost", "sum"),
    )  # fmt: skip
    trades[["premium", "entry_cost", "pnl", "cost"]] *= 100
    trades["phase"] = pd.Index(price.index).get_indexer(trades["decision"]) % hold
    return daily, trades.assign(side=sides.reindex(trades.index))


def together(parts: list[tuple[pd.DataFrame, pd.DataFrame]]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """A pair with the same dollars in both funds: returns on the capital of one of them, dollars per
    contract of the second. The side is the first fund's."""
    (d1, t1), (d2, t2) = parts
    money = ["premium", "entry_cost", "pnl", "cost"]
    scale = t2["spot"] / t1["spot"]
    trades = t2.assign(side=t1["side"], **{c: t2[c] + t1[c] * scale for c in money})
    return d1 + d2, trades


def load(rule: str, name: str, lag: int = 1) -> tuple[pd.DataFrame, pd.DataFrame, pd.Series]:
    """Daily returns, trades and the shares' excess return (a pair: its second fund's). The sample starts the
    session after the rule could first judge; later sessions without a position count."""
    sides, opened = chosen(rule, name)
    quoted = pd.read_parquet(old.ROOT / f"third_{next(iter(sides))}_sessions.parquet")["session"]
    start = quoted[quoted > next(iter(sides.values())).index[0]].iloc[0]
    end = min(pd.read_parquet(old.ROOT / f"third_{s}_sessions.parquet")["session"].iloc[-1] for s in sides)
    bill = first.history()["TBILL"].dropna()
    parts = []
    for symbol, s in opened.items():
        path = read(symbol, "path", FLY if rule in (W1, W2) else rule)
        price = expiry.prices(symbol)
        if rule == W5:
            path = path[path["trade"].isin(s.index)]
            daily, trades = expiry.account(path, rule, price, bill, start, end)
            parts.append((daily[["0x", "1x", "2x"]], trades.assign(side=1)))
        else:
            parts.append(account(path, s, price, bill, start, end, lag))
    daily, trades = together(parts) if len(parts) == 2 else parts[0]
    shares = old.share_excess(list(sides)[-1], pd.DatetimeIndex(daily.index))
    assert shares.notna().all()
    return daily, trades, shares


# ---------------------------------------------------------------- the registered study
def judge(
    one: dict[str, float], two: dict[str, float], periods: list[dict[str, float]],
    others: list[dict[str, float]], ruin: float | None = None,
) -> dict[str, bool]:  # fmt: skip
    checks = {
        "replaces_spy_sharpe": one["sharpe"] > one["spy_sharpe"],
        "replaces_spy_paired_t": one["paired_t"] >= MIN_T,
        "replaces_spy_2x": two["sharpe"] > max(two["spy_sharpe"], 0.0),
        "adds_t": one["alpha_t"] >= MIN_T_ADD, "adds_2x": two["alpha_bps"] > 0,
        "adds_every_period": all(p["alpha_bps"] > 0 for p in periods),
        "adds_twins": all(p["alpha_bps"] > 0 for p in others),
    }  # fmt: skip
    return checks if ruin is None else checks | {"small_account_survives": ruin <= MAX_RUIN}


def study_rule(rule: str, run_id: str = "") -> dict[str, Any]:
    test, *rest = names(rule)
    daily, trades, spy = load(rule, test)
    twins = {n: load(rule, n) for n in rest}
    gross, one, two = (first.compare(daily[c], spy) for c in ("0x", "1x", "2x"))
    periods = {f"{a}-{b}": first.compare(daily["1x"][a:b], spy[a:b]) for a, b in PERIODS}
    others = {n: first.compare(d["1x"], own) for n, (d, _, own) in twins.items()}
    net = trades["pnl"] - trades["cost"]
    now = float(old.closes("SPY")["close"].loc[: daily.index[-1]].iloc[-1])
    stats = {"trades": len(trades), "gross": trades["pnl"].mean(), "cost": trades["cost"].mean(),
             "net": net.mean(), "net_median": net.median(), "won": (net > 0).mean(), "worst": net.min(),
             "worst_now": (net / trades["spot"]).min() * now, "premium": trades["premium"].mean(),
             }  # fmt: skip
    by_side = {str(k): {"trades": len(x), "gross": trades["pnl"][x.index].mean(), "net": x.mean()}
               for k, x in net.groupby(trades["side"])}  # fmt: skip
    near_by = pd.concat([spy, spy.shift(1), spy.shift(-1)], axis=1).dropna()
    m = np.column_stack([np.ones(len(near_by)), near_by.to_numpy()])
    three = first.newey_west(daily["0x"].reindex(near_by.index).to_numpy(), m)[0]
    entries = pd.Series(1, pd.DatetimeIndex(trades["entry"])).sort_index()
    metrics: dict[str, Any] = {
        "gross": gross, "1x": one, "2x": two, "periods": periods, "twins": others, "trade": stats,
        "by_side": by_side, "gross_alpha_t_three_days": three,
        "max_drawdown": old.max_drawdown(1 + daily["1x"].cumsum()), "worst_day": daily["1x"].min(),
        "skew": old.moments(daily["1x"])[0], "by_year": daily["1x"].groupby(daily.index.year).sum().to_dict(),
        "trades_by_period": {f"{a}-{b}": int(entries[a:b].sum()) for a, b in PERIODS},
    }  # fmt: skip
    row = {"from": daily.index[0].date(), "sharpe gross": gross["sharpe"], "1x": one["sharpe"],
           "2x": two["sharpe"], "shares": one["spy_sharpe"], "paired t": one["paired_t"], "beta": one["beta"],
           "alpha t gross": gross["alpha_t"], "alpha t": one["alpha_t"], "alpha t 2x": two["alpha_t"],
           **{k: v["alpha_t"] for k, v in (periods | others).items()}, "alpha t gross, 3 days": three,
           **stats, **{f"net, side {k}": v["net"] for k, v in by_side.items()}}  # fmt: skip
    if rule in (W1, W2, W3):  # a diagnostic, not a way to pass
        same = first.compare(load(rule, test, lag=0)[0]["0x"], spy)
        metrics["gross_hedged_at_the_same_close"] = same
        row["alpha t gross, same-close hedge"] = same["alpha_t"]
    ruin = None
    if rule in (W4, W5):
        metrics["account"] = second.risk_table(trades, now)
        row |= metrics["account"]
        ruin = metrics["account"]["half_lost_10000"] if rule == W5 else None
    checks = judge(one, two, list(periods.values()), list(others.values()), ruin)
    config = {
        "journal": "2026-12-22-options-third-batch", "rule": rule, "near": old.NEAR, "weekend": WEEKEND,
        "fortnight": FORTNIGHT, "life": expiry.LIFE[W5], "hold": HOLD.get(FLY if rule in (W1, W2) else rule),
        "forecast": [MONTH, FIT], "score": [PAST, FEWEST, FAR_OUT], "fall": FALL, "calmer": [CALMER, RECENT],
        "call_delta": CALL_DELTA, "fee_a_contract": old.FEE * 100, "share_cost": SHARE_COST,
        "min_t": [MIN_T, MIN_T_ADD], "max_ruin": MAX_RUIN,
        "account": [second.ACCOUNTS, second.YEAR_TRADES, second.TRADE_BLOCK, second.PATHS],
    }  # fmt: skip
    frame, label = daily.assign(spy=spy), rule.lower()
    first.register(
        f"options_{test.lower()}_{label}", "options:eod_quotes", config, metrics, checks, frame,
        {f"options_{n.lower()}_{label}": d["1x"] for n, (d, _, _) in twins.items()}, {"trades": trades},
        frame, run_id=run_id,
    )  # fmt: skip
    return row


def study(which: str = "", run_id: str = "") -> None:
    rules = [r for r in RULES if r.startswith(which)]
    if not rules or (run_id and len(rules) != 1):
        raise SystemExit("name one rule, W1 to W5")
    for symbol in old.SYMBOLS:
        read(symbol, "signal")  # stops here if a build is not complete, before anything is logged
        for year in second.files(symbol):
            assert all(p.exists() for p in step_files(symbol, year.stem[-4:])), "build first"
    rows = {rule: study_rule(rule, run_id) for rule in rules}
    for rule, row in rows.items():
        print(f"\n{rule}")
        print(pd.Series({k: round(v, 3) if isinstance(v, float) else v for k, v in row.items()}).to_string())


# ---------------------------------------------------------------- made-up data with known answers
Made = tuple[pd.DataFrame, pd.DataFrame, pd.DatetimeIndex, pd.DatetimeIndex]


def made_up(seed: int = 0) -> Made:
    """Chains priced by Black-76 with no interest, a spread of 2 cents, strikes a dollar apart and Friday
    expiries, over New Year. Christmas and a Monday are holidays, one Friday has no quotes. The price file
    starts earlier."""
    days = pd.bdate_range("2019-01-01", "2020-03-20")
    market = days[~days.isin(pd.to_datetime(["2019-12-25", "2020-01-20"]))]
    rng = np.random.default_rng(seed)
    sigma = 0.008 * (1 + 0.5 * np.sin(np.arange(len(market)) / 9 + seed))
    close = pd.Series(100 * np.exp(np.cumsum(rng.normal(0, sigma))), market)
    close = 100 + (close - close.mean()).clip(-9, 9)
    opens = close.shift(1).fillna(100.0) * np.exp(rng.normal(0, 0.003, len(market)))
    top, low = np.maximum(opens, close), np.minimum(opens, close)
    price = pd.DataFrame({"close": close, "total": close, "open": opens,
                          "high": top * np.exp(sigma / 2), "low": low * np.exp(-sigma / 2)})  # fmt: skip
    price = expiry.with_dividends(price)
    quoted = market[(market >= "2019-10-15") & (market != "2019-11-22")]
    fridays = pd.date_range(quoted[0], quoted[-1] + pd.Timedelta(days=46), freq="W-FRI")
    rows = pd.MultiIndex.from_product([quoted, fridays, np.arange(70.0, 131.0), ["c", "p"]], names=KEY)
    d = rows.to_frame(index=False)
    d["dte"] = (d["expiration"] - d["date"]).dt.days
    d = d[d["dte"].between(1, MAX_DAYS)].reset_index(drop=True)
    level = pd.Series(0.2 + 0.06 * np.sin(np.arange(len(quoted)) / (4 + seed)), quoted)
    vol, f = level.reindex(d["date"]).to_numpy(), close.reindex(d["date"]).to_numpy()
    k, t, sign = d["strike"].to_numpy(), d["dte"].to_numpy() / 365, np.where(d["type"] == "c", 1.0, -1.0)
    d1 = np.log(f / k) / (vol * np.sqrt(t)) + vol * np.sqrt(t) / 2
    middle = sign * (f * norm.cdf(sign * d1) - k * norm.cdf(sign * (d1 - vol * np.sqrt(t))))
    d["bid"], d["ask"], d["true"] = np.maximum(middle - 0.01, 0.0), middle + 0.01, norm.cdf(sign * d1)
    return d, price, market, quoted


def check_signals() -> None:
    _, p, market, _ = made_up()
    # one session by hand: 1% overnight, a range of 2%, 0.5% from open to close
    two = pd.DataFrame({"close": [100.0, 101.0 * np.exp(0.005)], "open": [100.0, 101.0],
                        "dividend": 0.0,
                        "high": [100.0, 101.0 * np.exp(0.01)],
                        "low": [100.0, 101.0 * np.exp(-0.01)]})  # fmt: skip
    want = np.log(1.01) ** 2 + 0.5 * 0.02**2 - (2 * np.log(2) - 1) * 0.005**2
    assert np.isclose(day_variance(two).iloc[1], want)
    paid = two.assign(open=[100.0, 100.0], dividend=[0.0, 1.0])  # a dividend is not a move
    assert np.isclose(day_variance(paid).iloc[1], np.log(1.01) ** 2 + 0.5 * 0.02**2
                      - (2 * np.log(2) - 1) * np.log(1.01 * np.exp(0.005)) ** 2)  # fmt: skip

    # the forecast against a slow independent fit; nothing before a full past
    with patch.dict(globals(), {"FIT": 60}):
        f, v = forecast(p), day_variance(p).to_numpy()
        assert f.first_valid_index() == market[22 + 60 + MONTH - 1]
        for i in (120, 200, len(p) - 1):
            rows = range(22, i - MONTH + 1)
            x = [[1, *(np.log(v[s - n + 1 : s + 1].mean()) for n in (1, 5, 22))] for s in [*rows, i]]
            y = [np.log(v[s + 1 : s + 1 + MONTH].mean()) for s in rows]
            coef, *_ = np.linalg.lstsq(np.array(x[:-1]), np.array(y), rcond=None)
            noise = np.mean((np.array(y) - np.array(x[:-1]) @ coef) ** 2)
            assert np.isclose(f.iloc[i], np.sqrt(252 * np.exp(np.dot(x[-1], coef) + noise / 2)), rtol=1e-6)
        # it recovers a constant volatility, and does not move when the future does
        later = p.copy()
        later.iloc[200:] *= np.random.default_rng(1).uniform(0.7, 1.4, (len(p) - 200, p.shape[1]))
        pd.testing.assert_series_equal(forecast(later).iloc[:200], f.iloc[:200])
        assert not np.allclose(forecast(later).iloc[230:], f.iloc[230:])

    with patch.dict(globals(), {"PAST": 4, "FEWEST": 3}):
        z = score(pd.Series([9.0, 1.0, 2.0, 3.0, 4.0, 100.0]))
        assert z.iloc[:3].isna().all()
        assert np.isclose(z.iloc[3], (3 - 4) / np.std([9, 1, 2], ddof=1))
        assert np.isclose(z.iloc[5], (100 - 2.5) / np.std([1, 2, 3, 4], ddof=1))
    assert extreme(pd.Series([np.nan, 1.0, 0.99, -1.0, -0.99])).tolist() == [1, 0, -1, 0]

    # a pair needs the same expiry in both funds; rich means the first fund
    days = pd.bdate_range("2020-01-06", periods=6)
    one = pd.DataFrame({"expiration": days[-1], "vol": [0.2, 0.21, 0.2, 0.21, 0.3, 0.1]}, days)
    two = pd.DataFrame({"expiration": days[-1], "vol": 0.2}, days)
    two.loc[days[1], "expiration"] = days[0]
    with patch.dict(globals(), {"PAST": 4, "FEWEST": 3}):
        assert fund_gap(one, two).to_dict() == {days[4]: 1, days[5]: -1}
        assert fund_gap(two, one).to_dict() == {days[4]: -1, days[5]: 1}
        same = pd.DataFrame({"vol": 0.2}, days)["vol"]
        with patch.dict(globals(), {"forecast": lambda _: one["vol"]}):
            assert forecast_gap(same, one).to_dict() == {days[3]: -1, days[4]: -1, days[5]: 1}

    # a fall of one standard deviation, as implied three sessions before, not today
    vol = pd.Series([0.2, 0.2, 0.2, 0.2, 0.9, 0.9], days)
    need = 0.2 * np.sqrt(3 / 252)
    for size, want in ((1.01, 1), (0.99, 0)):
        close = pd.Series(100.0, days)
        close.iloc[4:] = 100 * np.exp(-need * size)
        assert fell(vol, close).to_dict() == {days[3]: 0, days[4]: want, days[5]: want}
    for past, want in ((2, [0, 1, 0, 0]), (3, [0, 0, 0, 0])):  # over three sessions 0.90 is no high
        with patch.dict(globals(), {"RECENT": 3, "PAST": past, "FEWEST": 1}):
            x = calmer(pd.Series([1.0, 0.9, 0.86, 0.76, 0.76, 0.9], days))
            assert x.tolist() == want


def check_no_lookahead() -> None:
    """Every signal up to a date stays the same when all prices and volatilities after it change."""
    _, p, market, _ = made_up()
    rng = np.random.default_rng(2)
    one, two = (
        pd.DataFrame({"expiration": market[-1], "vol": rng.uniform(0.1, 0.3, len(market))}, market)
        for _ in range(2)
    )
    cut = 220
    others = [x.copy() for x in (p, one, two)]
    for x in others:
        numbers = x.select_dtypes("number").columns
        x.loc[market[cut:], numbers] *= rng.uniform(0.5, 2, (len(market) - cut, len(numbers)))

    def every(p: pd.DataFrame, one: pd.DataFrame, two: pd.DataFrame) -> list[pd.Series]:
        vol = one["vol"]
        return [forecast_gap(vol, p), fund_gap(one, two), fell(vol, p["close"]), calmer(vol)]

    with patch.dict(globals(), {"FIT": 60, "PAST": 20, "FEWEST": 15}):
        for a, b in zip(every(p, one, two), every(*others), strict=True):
            pd.testing.assert_series_equal(a[a.index < market[cut]], b[b.index < market[cut]])
            assert a[a.index < market[cut]].nunique() > 1
            assert not a.equals(b)


def check_choice() -> None:
    d, price, market, quoted = made_up()
    spot, truth = price["close"], d.set_index(KEY)
    weekends = before_weekends(market, quoted)
    # Thursdays, but Wednesday before a Friday without quotes is dropped, and the holiday Monday counts
    assert pd.Timestamp("2020-01-16") in weekends  # filled on Friday, closed on Tuesday
    assert pd.Timestamp("2019-11-21") not in weekends
    assert pd.Timestamp("2019-12-23") not in weekends  # Christmas is one day off, two calendar days
    assert set(weekends.day_of_week) == {3}
    fridays = market[(market.day_of_week == 4) & (market >= quoted[1]) & (market < market[-1])]
    assert len(weekends) == len(fridays) - 1

    legs, signal = select(d, spot, market, weekends)
    windows = {FLY: (30, 21, 45), W3: (10, 6, 16), W4: (14, 13, 24)}
    wants = {FLY: [("p", -1, None), ("c", -1, None), ("p", 1, 0.10), ("c", 1, 0.10)],
             W3: [("p", -1, 0.25), ("p", 1, 0.10)], W4: [("c", 1, 0.50), ("c", -1, 0.25)],
             W5: [("c", 1, 0.20)]}  # fmt: skip
    counted = dict.fromkeys(wants, 0)
    for date in quoted[:-12:3].union(weekends[:-2]):
        ends = pd.DatetimeIndex(d.loc[d["date"] == date, "expiration"].unique())
        for rule, want in wants.items():
            x = legs[(legs["decision"] == date) & (legs["rule"] == rule)].sort_values("leg")
            if rule == W3 and date not in weekends:
                assert x.empty
                continue
            if rule == W5:
                here = market.get_loc(date)
                left = {max(m for m in range(len(market)) if market[m] <= e) - here - 1: e
                        for e in ends if e <= market[-1]}  # fmt: skip
                life = min(n for n in left if 6 <= n <= 10)
                end = left[life]
                assert x["life"].tolist() == [life]
            else:
                target, low, high = windows[rule]
                fits = [e for e in ends if low <= (e - date).days <= high]
                end = min(fits, key=lambda e, t=target, day=date: (abs((e - day).days - t), e))
                assert (x["life"] == HOLD[rule]).all()
            assert (x["expiration"] == end).all()
            assert list(zip(x["type"], x["side"], strict=True)) == [(r, s) for r, s, _ in want]
            q = truth.loc[(date, end)]
            for (right, _, delta), strike in zip(want, x["strike"], strict=True):
                c = q.xs(right, level="type")
                if delta is None:
                    assert strike == min(c.index, key=lambda k, s=spot[date]: (abs(k - s), k))
                    continue
                c = c[((c.index > spot[date]) if right == "c" else (c.index < spot[date])) & (c["bid"] > 0)]
                assert strike == (c["true"] - delta).abs().idxmin(), (rule, date, right)
            counted[rule] += 1
    assert min(counted.values()) >= 15, counted
    level = 0.2 + 0.06 * np.sin(np.arange(len(quoted)) / 4)
    assert np.allclose(signal["vol"], level[: len(signal)], rtol=0.03)


def check_path() -> None:  # noqa: PLR0915
    d, price, market, quoted = made_up()
    spot = price["close"]
    path, _, wanted = follow(d, spot, market, quoted, quoted)
    # W5 alone counts the Friday without quotes: a fill there is no trade, later it is a missing quote
    assert wanted.loc[~wanted["opened"], "trade"].tolist() == ["W520191121"]
    assert set(path.loc[path["missing"], "date"]) == {pd.Timestamp("2019-11-22")}
    for rule, x in path.groupby("rule"):
        calendar = market if rule == W5 else quoted
        place = calendar.get_indexer(x["date"]) - calendar.get_indexer(x["decision"])
        assert (place == x["step"] + 1).all()  # decided at step -1, filled a session later
        assert (x.groupby("trade")["step"].max() == x.groupby("trade")["life"].first()).all()
        assert (x["life"] == HOLD[rule]).all() if rule != W5 else set(x["life"]) <= set(range(6, 11))
    ends = path[(path["rule"] == W5) & (path["step"] == path["life"])]
    assert (ends["date"] == ends["expiration"]).all()
    x = path[path["rule"] == W3]
    gap = x[x["step"] == 1]["date"].to_numpy() - x[x["step"] == 0]["date"].to_numpy()
    assert set(gap.astype("timedelta64[D]").astype(int)) == {3, 4}
    # quotes and deltas are those of the row's own date
    seen = path[~path["missing"]].merge(d[[*KEY, "bid", "ask", "true"]], on=KEY, suffixes=("", "_raw"))
    seen = seen[seen["step"] < seen["life"]]
    assert (seen["bid"] == seen["bid_raw"]).all()
    assert (seen["ask"] == seen["ask_raw"]).all()
    x = seen[seen["rule"].isin(HEDGED) & (seen["bid"] > 0.02)]
    assert len(x) > 2000
    assert np.allclose(x["delta"], x["true"] * np.where(x["type"] == "c", 1, -1), atol=0.012)
    assert path.loc[path["rule"] == W4, "delta"].isna().all()

    # nothing up to a date depends on what comes after it
    cut = quoted[45]
    rng = np.random.default_rng(1)
    after, noise = d["date"] > cut, d.copy()
    noise.loc[after, "bid"] = rng.uniform(0.1, 5, after.sum())
    noise.loc[after, "ask"] = noise.loc[after, "bid"] + 0.5
    other = spot.copy()
    other[other.index > cut] *= rng.uniform(0.5, 1.5, (other.index > cut).sum())
    again, *_ = follow(noise, other, market, quoted, quoted)
    a, b = (x[x["date"] <= cut].drop(columns="missing").reset_index(drop=True) for x in (path, again))
    pd.testing.assert_frame_equal(a, b)

    # quotes: none at the fill, or a leg nobody bids for, no trade; later the last one
    trade = path[path["trade"] == path.loc[path["rule"] == W4, "trade"].iloc[3]]
    leg = trade[trade["leg"] == 1].set_index("step")

    def without(step: int, bid: float | None = None) -> tuple[pd.DataFrame, bool]:
        at = np.logical_and.reduce([d[c] == leg.loc[step, c] for c in KEY])
        assert at.sum() == 1
        holes = d[~at] if bid is None else d.assign(bid=d["bid"].where(~at, bid))
        x, _, w = follow(holes, spot, market, quoted, quoted)
        name = leg["trade"].iloc[0]
        x = x[(x["trade"] == name) & (x["leg"] == 1)].set_index("step")
        return x, bool(w.set_index("trade").loc[name, "opened"])

    for bid in (None, 0.0):
        x, opened = without(0, bid)
        assert x.empty
        assert not opened
    for step in (2, 5):
        x, opened = without(step)
        assert opened
        assert x["missing"].tolist() == [n == step for n in range(-1, 6)]
        assert x.loc[step, ["bid", "ask"]].tolist() == x.loc[step - 1, ["bid", "ask"]].tolist()

    refused = ""
    with patch.dict(HOLD, {W4: 12}):
        try:
            follow(d, spot, market, quoted, quoted)
        except AssertionError as error:
            refused = str(error)
    assert "expiry" in refused


def by_hand(
    rule: str, legs: list[tuple[str, int, list[tuple[float, float]]]], net_delta: list[float] | None = None
) -> tuple[pd.DataFrame, pd.DatetimeIndex]:
    """One trade with quotes given from the decision (a Monday) on. The net delta is put on the first leg."""
    n = HOLD[rule] + 2
    days, delta = pd.bdate_range("2020-01-06", periods=n), net_delta or [0.0] * n
    rows = [
        {"rule": rule, "trade": "x", "decision": days[0], "leg": i, "step": k - 1, "date": days[k],
         "type": right, "side": side, "strike": 100.0, "life": n - 2, "bid": bid, "ask": ask, "spot": 100.0,
         "delta": side * delta[k] if i == 0 else 0.0}
        for i, (right, side, q) in enumerate(legs) for k, (bid, ask) in enumerate(q)
    ]  # fmt: skip
    return pd.DataFrame(rows), days


def check_profit() -> None:
    def flat(days: pd.DatetimeIndex) -> pd.DataFrame:
        return pd.DataFrame({"close": 100.0, "total": 100.0}, days)

    as_written, turned = pd.Series({"x": 1}), pd.Series({"x": -1})
    # bought at 2.10, sold at 0.90: 1.50 out. Closed at 3.00 and 1.30: 1.70 in. Four fees
    bought = [(9, 9.5), (2.0, 2.1), (2.0, 2.1), (2.0, 2.1), (2.0, 2.1), (2.0, 2.1), (3.0, 3.2)]
    sold = [(5, 5.5), (0.9, 1.0), (0.9, 1.0), (0.9, 1.0), (0.9, 1.0), (0.9, 1.0), (1.2, 1.3)]
    path, days = by_hand(W4, [("c", 1, bought), ("c", -1, sold)])
    free = pd.Series(0.0, days)
    daily, t = account(path, as_written, flat(days), free, days[1], days[-1])
    assert np.isclose((t["pnl"] - t["cost"]).iloc[0], 100 * (3.0 - 1.3 - 2.1 + 0.9) - 0.28)
    assert np.isclose(t["premium"].iloc[0], 110)
    cost = 0.05 + 0.05 + 0.1 + 0.05 + 4 * 0.0007
    assert np.isclose(t["cost"].iloc[0], 100 * cost)
    assert np.allclose(daily["0x"] * 500, [0, 0, 0, 0, 0, 0.75])
    assert np.allclose(daily.sum() * 500, [0.75, 0.75 - cost, 0.75 - 2 * cost])
    assert np.isclose(daily["1x"].iloc[0] * 500, -0.1 - 2 * 0.0007)
    # turned around: the opposite before costs, the same costs, and still sold at the bid
    daily, t = account(path, turned, flat(days), free, days[1], days[-1])
    assert np.isclose((t["pnl"] - t["cost"]).iloc[0], 100 * (2.0 - 1.0 - 3.2 + 1.2) - 0.28)
    # 1.10 paid costs 3.6% / 360 a day; Friday to Monday counts three
    daily, _ = account(path, as_written, flat(days), pd.Series(3.6, days), days[1], days[-1])
    assert np.isclose(daily["0x"].sum() * 500, 0.75 - 1e-4 * 1.10 * 7)

    # hedge over ten sessions: delta seen from the decision on; the shares follow it a session later
    still = [(1.0, 1.0)] * 12
    seen = [0.5, 0.4, 0.6, *[0.0] * 9]
    path, days = by_hand(FLY, [("p", -1, still), ("c", -1, still), ("p", 1, still), ("c", 1, still)], seen)
    close = [99.0, 100.0, 101.0, 103.0, 104.0, *[104.0] * 7]
    price = pd.DataFrame({"close": close, "total": close}, days)
    free = pd.Series(0.0, days)
    daily, t = account(path, as_written, price, free, days[1], days[-1])
    assert np.allclose(daily["0x"].iloc[:6] * 1000, [0, -0.5 * 1, -0.4 * 2, -0.6 * 1, 0, 0])
    traded = 0.5 * 100 + 0.1 * 101 + 0.2 * 103 + 0.6 * 104
    assert np.isclose(t["cost"].iloc[0], 100 * (8 * 0.0007 + 1e-4 * traded))
    daily, _ = account(path, turned, price, free, days[1], days[-1])
    assert np.allclose(daily["0x"].iloc[:4] * 1000, [0, 0.5, 0.8, 0.6])
    daily, _ = account(path, as_written, price, free, days[1], days[-1], lag=0)
    assert np.allclose(daily["0x"].iloc[:4] * 1000, [0, -0.4, -1.2, 0])

    # a weekend: 0.50 taken in for puts whose delta makes the holder short 0.15 shares
    puts = [("p", -1, [(1.0, 1.1), (1.0, 1.1), (0.7, 0.8)]), ("p", 1, [(0.4, 0.5), (0.4, 0.5), (0.3, 0.4)])]
    path, days = by_hand(W3, puts, [0.15, 0.2, 0.3])
    close = [100.0, 100.0, 98.0]
    price = pd.DataFrame({"close": close, "total": [100.0, 100.0, 99.0]}, days)  # a dividend of 1
    daily, t = account(path, as_written, price, pd.Series(0.0, days), days[1], days[-1])
    assert np.isclose(t["pnl"].iloc[0], 100 * (0.6 - 0.4 + 0.15 * 1))
    assert np.isclose(t["cost"].iloc[0], 100 * (4 * 0.05 + 4 * 0.0007 + 1e-4 * 0.15 * 198))
    assert np.isclose(daily["0x"].iloc[-1] * 100, 0.35)  # one position at a time: all of the capital

    # W5: bought at 0.60, settled at the close of the last session
    for end, pnl, cost in ((104.0, 2.0 - 0.55, 0.05 + 2 * 0.0007 + 104e-4), (101.0, -0.55, 0.05 + 0.0007)):
        q = [(0.5, 0.6)] * 6
        close = [100.0] * 7 + [end] * 2
        _, t = expiry.by_hand(W5, [("c", 1, 102.0, q)], close)
        assert np.isclose(t["pnl"], 100 * pnl)
        assert np.isclose(t["cost"], 100 * cost)


def check_overlap() -> None:
    """Overlapping positions add up, each on its share of the capital; a pair is the sum of its funds."""
    d, price, market, quoted = made_up()
    path, *_ = follow(d, price["close"], market, quoted, quoted)
    free, results = pd.Series(0.0, market), {}
    for rule in (FLY, W3, W4):
        p = path[path["rule"] == rule]
        sides = pd.Series(1, p["trade"].unique())
        sides.iloc[::2] = -1 if rule == FLY else 1
        daily, t = results[rule] = account(p, sides, price, free, quoted[0], quoted[-1])
        each = (t["pnl"] - t["cost"]) / 100 / t["spot"] / HOLD[rule]
        assert np.isclose(daily["1x"].sum(), each.sum())
        assert max(((t["entry"] <= x) & (t["exit"] > x)).sum() for x in market) == HOLD[rule]
    # one trade from the raw quotes, and the hedge removes most of a one-sided price move
    t = results[W4][1].iloc[5]
    x = path[(path["trade"] == t.name) & (path["step"].isin([0, 5]))].set_index(["leg", "step"])
    cash = x["bid"][1, 0] - x["ask"][0, 0] + x["bid"][0, 5] - x["ask"][1, 5]
    assert np.isclose(t["pnl"] - t["cost"], 100 * cash - 0.28)
    daily, t = together([results[FLY], results[FLY]])
    assert np.allclose(daily, 2 * results[FLY][0])
    assert np.allclose(t["pnl"], 2 * results[FLY][1]["pnl"])
    half = results[FLY][1].assign(spot=lambda y: y["spot"] / 2)
    _, t = together([(daily, half), results[FLY]])
    assert np.allclose(t["cost"], 3 * results[FLY][1]["cost"])  # two contracts of the cheaper fund

    good = {"sharpe": 1.0, "spy_sharpe": 0.5, "paired_t": 2.1, "alpha_t": 3.2, "alpha_bps": 1.0}
    assert all(judge(good, good, [good], [good], 0.1).values())
    bad = good | {"alpha_bps": -1.0, "alpha_t": 3.0, "paired_t": 1.9, "sharpe": 0.4}
    assert not any(judge(bad, bad, [good, bad], [good, bad], 0.11).values())
    assert "small_account_survives" not in judge(good, good, [good], [good])
    assert MIN_T_ADD == 3.07


def check_commands() -> None:  # noqa: PLR0915
    """The commands on made-up files in a temporary folder; the registry is replaced by a list."""
    made = {s: made_up(n) for n, s in enumerate(old.SYMBOLS)}
    history = pd.DataFrame({"TBILL": 3.6}, made["SPY"][2])
    logged: list[tuple[Any, ...]] = []
    said = io.StringIO()
    half = [("2019-10-01", "2020-01-20"), ("2020-01-21", "2020-12-31")]

    def price_of(symbol: str) -> pd.DataFrame:
        return made[symbol][1]

    with (
        TemporaryDirectory() as folder, redirect_stdout(said), np.errstate(all="ignore"),
        patch.object(old, "ROOT", Path(folder)), patch.object(old, "closes", price_of),
        patch.object(expiry, "prices", price_of), patch.object(first, "history", lambda: history),
        patch.object(second, "TRADE_BLOCK", 1), patch.object(second, "YEAR_TRADES", 5),
        patch.object(first, "register", lambda *a, run_id: logged.append((*a, run_id))),
        patch.dict(globals(), {"prices": price_of, "PERIODS": half, "FIT": 60, "PAST": 20, "FEWEST": 15}),
    ):  # fmt: skip
        root = Path(folder)
        for symbol, (d, *_) in made.items():
            raw = d.drop(columns=["dte", "true"]).assign(type=d["type"].map({"c": "call", "p": "put"}))
            for c in ("date", "expiration"):
                raw[c] = raw[c].dt.strftime("%Y-%m-%d")
            where = root / "eod_public" / "repo" / symbol.lower()
            where.mkdir(parents=True)
            for year, x in raw.groupby(raw["date"].str[:4]):
                x.to_parquet(where / f"options_{year}.parquet")
        with patch.dict(globals(), {"BUDGET": -1.0}):
            assert not build("SPY")  # out of time at once: no year written
        assert "0 of 2 years done" in said.getvalue()
        stopped = ""
        try:
            study()
        except SystemExit as error:
            stopped = str(error)
        assert "build SPY first" in stopped
        assert not logged
        assert all(build(s) for s in old.SYMBOLS)
        assert not list(root.glob("*.tmp"))
        # a year at a time gives the same as all at once, and so does a resumed build
        d, price, market, quoted = made["SPY"]
        path, signal, _ = follow(d, price["close"], market, quoted, quoted)
        order = ["trade", "leg", "step"]
        for _ in range(2):
            whole = read("SPY", "path").sort_values(order).reset_index(drop=True)
            pd.testing.assert_frame_equal(whole, path, check_dtype=False)
            pd.testing.assert_frame_equal(read("SPY", "signal"), signal, check_dtype=False, check_freq=False)
            step_files("SPY", "2020")[-1].unlink()
            assert build("SPY")
        count()
        study()
        study("W2", "earlier-run")
        # a pair takes opposite sides in its two funds, on the same dates
        _, opened = chosen(W2, "IWM-SPY")
        assert len(opened["IWM"]) > 5
        assert (opened["IWM"] == -opened["SPY"]).all()
        sides, opened = chosen(W1, "SPY")
        wanted = sides["SPY"][sides["SPY"] != 0]
        dates = pd.DatetimeIndex(pd.to_datetime(opened["SPY"].index.str[2:]))
        assert set(wanted.index[wanted.index < quoted[-12]]) <= set(dates) <= set(wanted.index)
        assert (opened["SPY"].to_numpy() == wanted.reindex(dates).to_numpy()).all()
        # the sample starts the session after the first judgement
        assert load(W1, "SPY")[0].index[0] == quoted[quoted.get_loc(sides["SPY"].index[0]) + 1]
        shares = load(W2, "IWM-QQQ")[2]
        assert np.allclose(shares, old.share_excess("QQQ", pd.DatetimeIndex(shares.index)))
    assert [x[0].split("_")[2] for x in logged] == ["w1", "w2", "w3", "w4", "w5", "w2"]
    assert [x[-1] for x in logged] == [""] * 5 + ["earlier-run"]
    for x in logged:
        assert {"1x", "2x"} <= set(x[5].columns)
        assert len(x[6]) == 2
        assert not x[5].isna().any().any()
        assert ("small_account_survives" in x[4]) == ("w5" in x[0])


def check() -> None:
    check_signals()
    check_no_lookahead()
    check_profit()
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
    elif command == "count":
        count()
    elif command == "study":
        study(*sys.argv[2:4])
    else:
        raise SystemExit(__doc__)
