"""Insider purchases, stage 1 (journal 2026-12-22-insider-purchases).

Run with the main checkout as the working directory, offline:

    python <this script> events           # events by band and year; no returns
    python <this script> paths mid        # each event's daily returns, control and costs, to a file
    python <this script> paths small
    python <this script> study            # registered: the verdict and the information rows

Needs data/insiders/purchases.parquet: the code-P rows of the dataset's `pit` files, 2015 to 2026-06-22.
The rules are the constants below, part of the pre-registration.
"""

import importlib.util
import sys
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from walkforward.config import CostConfig, load_system_config, load_yaml
from walkforward.data import service
from walkforward.data.bars import NY, Feed, Timeframe
from walkforward.data.calendar import MarketCalendar
from walkforward.data.universe import tradable_on

ROOT = Path("data/insiders")
START, END = date(2016, 5, 2), date(2026, 6, 18)
BANDS = ["mid", "small"]
MIN_VALUE, BIG_VALUE, MAX_LAG = 100_000.0, 500_000.0, 5
PRICE_RATIO = (0.6, 1.67)
HOLD, LONGEST = 5, 21  # the longest hold studied is 20, plus one session for the late entry
FORMATION, MIN_PRICE = 20, 10.0
BEFORE_CLOSE = pd.Timedelta(minutes=15)
LAGS, MIN_T = 5, 2.0
COST_FILE = Path("configs/costs/us_stocks.yaml")

_spec = importlib.util.spec_from_file_location(
    "first", Path(__file__).with_name("2026-12-22-options-study.py")
)
assert _spec is not None
assert _spec.loader is not None
first = importlib.util.module_from_spec(_spec)
sys.modules["first"] = first
_spec.loader.exec_module(first)
first.LAGS = LAGS


def purchases(calendar: MarketCalendar) -> pd.DataFrame:
    """Original purchases by officers and directors, each with the session it can first be traded in."""
    p = pd.read_parquet(ROOT / "purchases.parquet")
    keep = (
        ~p["is_derivative"].fillna(False).astype(bool)
        & (p["is_officer"].fillna(False).astype(bool) | p["is_director"].fillna(False).astype(bool))
        & (p["amendment_status"] == "original")
        & (p["price"] > 0)
        & (p["shares"] > 0)
        & p["ticker"].notna()
        & p["disclosure_lag_days"].between(0, MAX_LAG)
    )
    p = p[keep].sort_values("knowledge_date").copy()
    p = p.drop_duplicates(["issuer_cik", "event_date", "shares", "price"])  # joint reports of one trade
    days = calendar.sessions(START, END)
    limits = pd.DatetimeIndex([pd.Timestamp(calendar.open_close(d)[1]) - BEFORE_CLOSE for d in days])
    place = limits.tz_convert("UTC").searchsorted(pd.DatetimeIndex(p["knowledge_date"]).tz_convert("UTC"))
    known_from = pd.Timestamp(START, tz=NY)
    p, place = p[place < len(days)], place[place < len(days)]
    p["session"] = [days[i] for i in place]
    p["symbol"] = p["ticker"].str.upper().str.strip()
    p["value"] = p["shares"] * p["price"]
    p["boss"] = p["primary_role"].isin(["CEO", "CFO"])
    return p[p["knowledge_date"] >= known_from]


def summed(p: pd.DataFrame, last_close: pd.DataFrame | None) -> pd.DataFrame:
    """One row per company and session. `last_close`: raw closes of the session before, to drop odd prices."""
    if last_close is not None:
        stacked = last_close.stack().rename("last_close")
        p = p.join(stacked, on=["session", "symbol"])
        p = p[(p["price"] / p["last_close"]).between(*PRICE_RATIO)]
    g = p.groupby(["session", "symbol"])
    out = g.agg(value=("value", "sum"), people=("insider_cik", "nunique"), boss=("boss", "any")).reset_index()
    return out[out["value"] >= MIN_VALUE]


def half_spreads(volume: np.ndarray, price: np.ndarray) -> np.ndarray:
    """Measured half-spread a side, as a fraction, from mean dollar volume and raw price."""
    costs = CostConfig(tiers_file=COST_FILE)
    table = costs.tiered or load_yaml(COST_FILE)
    get = (lambda k: table[k]) if isinstance(table, dict) else (lambda k: getattr(table, k))
    tiers = [t if isinstance(t, dict) else t.model_dump() for t in get("tiers")]
    row = np.argmax(
        np.nan_to_num(volume)[:, None] >= np.array([t["min_dollar_volume"] for t in tiers]), axis=1
    )
    column = np.argmax(price[:, None] >= np.array(get("price_floors")), axis=1)
    return np.array([t["half_spread_bps"] for t in tiers])[row, column] / 1e4


def paths(band: str) -> None:  # noqa: PLR0915
    system = load_system_config()
    ctx = service.bind_universe(service.open_data(system, None, offline=True), f"us_broad:{band}")
    symbols = service.resolve_symbols(ctx, f"us_broad:{band}")
    warm = ctx.calendar.offset_sessions(START, -70)
    days = ctx.calendar.sessions(warm, END)
    bars = ctx.cache.get_bars(symbols, warm, END, Timeframe.DAY1, feed=Feed.SIP, offline=True)
    bars = bars[bars["volume"] > 0]

    def wide(x: pd.Series) -> pd.DataFrame:
        w = x.unstack("symbol")
        w.index = pd.DatetimeIndex(w.index).tz_convert(NY).date
        return w.reindex(index=days).astype("float64")

    raw, dollars = wide(bars["close"]), wide(bars["close"] * bars["volume"])
    del bars
    adjusted = ctx.cache.get_bars(symbols, warm, END, Timeframe.DAY1, feed=Feed.SIP, offline=True,
                                  adjusted=True,
                                  actions=ctx.actions)  # fmt: skip
    c = wide(adjusted[adjusted["volume"] > 0]["close"]).reindex(columns=raw.columns)
    del adjusted
    volume = dollars.rolling(60, min_periods=20).mean().shift(1)
    del dollars
    settled = c.ffill(limit=LONGEST)
    endings = service.load_endings(ctx)
    assert endings is not None
    for s, last, loss in zip(endings["symbol"], endings["last_session"], endings["loss"], strict=True):
        if s in c.columns and warm <= last < END:
            i = days.index(last)
            settled.iloc[i + 1 : i + 2 + LONGEST, settled.columns.get_loc(s)] = c.at[last, s] * (1 - loss)
    daily = (settled / settled.shift(1) - 1).to_numpy()
    formation = (c.shift(1) / c.shift(1 + FORMATION) - 1).to_numpy()

    actions = ctx.actions.read(symbols)
    ex: dict[str, set[date]] = {}
    for s, d in zip(actions["symbol"], actions["ex_date"], strict=True):
        ex.setdefault(str(s), set()).add(d)
    uni = pd.read_parquet(service.universe_path(ctx))
    exclusion = system.universe.corporate_action_exclusion_days
    known = summed(purchases(ctx.calendar), raw.shift(1))
    by_session = {t: g for t, g in known.groupby("session")}  # noqa: C416  # dict() trips on .keys
    column = {s: i for i, s in enumerate(c.columns)}
    prices, rows, own, control = raw.to_numpy(), [], [], []
    held_from: dict[str, int] = {}
    for i, t in enumerate(days):
        if t < START or t not in by_session or i + 1 + HOLD >= len(days):
            continue
        names = [column[s] for s in tradable_on(uni, t, ctx.calendar, ex, exclusion) if s in column]
        ok = np.array([j for j in names if prices[i, j] >= MIN_PRICE and np.isfinite(formation[i, j])])
        if not len(ok):
            continue
        decile = pd.Series(formation[i, ok]).rank(method="first").sub(1).mul(10).floordiv(len(ok)).to_numpy()
        events = by_session[t]
        with_event = {column[s] for s in events["symbol"] if s in column}
        future = daily[i + 1 : i + 1 + LONGEST]
        future = np.vstack([future, np.full((LONGEST - len(future), daily.shape[1]), np.nan)])
        group = {}
        for k in range(10):
            members = [j for j in ok[decile == k] if j not in with_event]
            group[k] = np.nanmean(future[:, members], axis=1) if i + LONGEST < len(days) else np.array(
                [np.nanmean(r[members]) if np.isfinite(r[members]).any() else np.nan for r in future]
            )  # fmt: skip
        position = dict(zip(ok, decile, strict=True))
        for e in events.to_dict("records"):
            j = column.get(e["symbol"])
            if j is None or j not in position:
                continue
            fresh = i - held_from.get(e["symbol"], -99) > HOLD
            if fresh:
                held_from[e["symbol"]] = i
            before = prices[i - 1, j]
            rows.append({**e, "band": band, "fresh": fresh, "day0": daily[i, j], "formation": formation[i, j],
                         "price": prices[i, j], "before": before, "volume": volume.iat[i, j]})  # fmt: skip
            own.append(future[:, j])
            control.append(group[position[j]])
    out = pd.DataFrame(rows)
    out["half_spread"] = half_spreads(out["volume"].to_numpy(), out["price"].to_numpy())
    for name, block in (("own", own), ("control", control)):
        out[[f"{name}{n}" for n in range(1, LONGEST + 1)]] = np.array(block)
    out.to_parquet(ROOT / f"paths_{band}.parquet")
    print(band, "events", len(out), "fresh", int(out["fresh"].sum()), "median half-spread bps",
          round(out["half_spread"].median() * 1e4, 1), "missing first return",
          int(out["own1"].isna().sum()))  # fmt: skip


def series(e: pd.DataFrame, days: list[date], hold: int = HOLD, late: int = 0) -> pd.DataFrame:
    """Calendar-time daily means over open positions: gross excess, 1x, 2x, and the stocks alone at 1x."""
    where = {d: i for i, d in enumerate(days)}
    start = e["session"].map(where).to_numpy() + late
    parts = []
    for n in range(1, hold + 1):
        own, control = e[f"own{n + late}"].to_numpy(), e[f"control{n + late}"].to_numpy()
        cost = e["half_spread"].to_numpy() * ((n == 1) + (n == hold))
        parts.append(pd.DataFrame({"i": start + n, "gross": own - control, "1x": own - control - cost,
                                   "2x": own - control - 2 * cost, "long": own - cost}))  # fmt: skip
    x = pd.concat(parts)
    x = x[(x["i"] < len(days)) & x["gross"].notna()]
    out = x.groupby("i").mean()
    out.index = pd.DatetimeIndex([days[i] for i in out.index])
    return out


def fresh_only(e: pd.DataFrame, days: list[date], hold: int) -> pd.DataFrame:
    """Drops an event while the company's previous kept one is still held."""
    where, last, keep = {d: i for i, d in enumerate(days)}, {}, []
    for s, t in zip(e["symbol"], e["session"], strict=True):
        ok = where[t] - last.get(s, -99) > hold
        keep.append(ok)
        if ok:
            last[s] = where[t]
    return e[keep]


def describe(d: pd.DataFrame, e: pd.DataFrame, hold: int, late: int = 0) -> dict[str, float]:
    steps = range(1 + late, hold + 1 + late)
    own = np.prod([1 + e[f"own{n}"].fillna(0) for n in steps], axis=0) - 1
    control = np.prod([1 + e[f"control{n}"].fillna(0) for n in steps], axis=0) - 1
    gross = (own - control) * 1e4
    return {
        "events": len(e), "gross_bps": float(gross.mean()), "median_bps": float(np.median(gross)),
        "cost_bps": float(2e4 * e["half_spread"].mean()),
        "gross_t": first.mean_t(d["gross"]), "net_day_bps": float(d["1x"].mean() * 1e4),
        "net_t": first.mean_t(d["1x"]),
        "net2_day_bps": float(d["2x"].mean() * 1e4),
    }  # fmt: skip


def study() -> None:
    calendar = MarketCalendar()
    days = calendar.sessions(START, END)
    e = pd.concat([pd.read_parquet(ROOT / f"paths_{b}.parquet") for b in BANDS], ignore_index=True)
    e = e.sort_values(["session", "symbol"]).reset_index(drop=True)
    main = e[e["fresh"]]
    whole = series(main, days)
    rows: dict[str, dict[str, float]] = {"primary": describe(whole, main, HOLD)}
    others: dict[str, pd.Series] = {}
    part_means = {}
    for name, x in {
        "mid": main[main["band"] == "mid"], "small": main[main["band"] == "small"],
        "2016-2020": main[main["session"] < date(2021, 1, 1)],
        "2021-2026": main[main["session"] >= date(2021, 1, 1)],
    }.items():  # fmt: skip
        d = series(x, days)
        rows[name] = describe(d, x, HOLD)
        part_means[name] = float(d["1x"].mean())
        if name in BANDS:
            others[f"insider_{name}"] = d["1x"]
    late = series(main, days, late=1)
    rows["one session later"] = describe(late, main, HOLD, late=1)
    for hold in (1, 10, 20):
        x = fresh_only(e, days, hold)
        d = series(x, days, hold)
        rows[f"hold {hold}"] = describe(d, x, hold)
        others[f"insider_hold_{hold}"] = d["1x"]
    for name, mask in {
        "500k": main["value"] >= BIG_VALUE,
        "two_people": main["people"] >= 2,
        "boss": main["boss"],
    }.items():
        d = series(main[mask], days)
        rows[name] = describe(d, main[mask], HOLD)
        others[f"insider_{name}"] = d["1x"]
    checks = {
        "net_t": rows["primary"]["net_t"] >= MIN_T and rows["primary"]["net_day_bps"] > 0,
        "net_2x": rows["primary"]["net2_day_bps"] > 0,
        "every_part": all(v > 0 for v in part_means.values()),
        "late_entry_gross": bool(late["gross"].mean() > 0),
    }
    metrics: dict[str, Any] = {"rows": rows}
    metrics["entry_day_bps"] = float(main["day0"].mean() * 1e4)  # up to our purchase: not ours
    metrics["formation_pct"] = float(main["formation"].mean() * 100)
    by_year = main.assign(year=[d.year for d in main["session"]])
    metrics["net_by_year"] = {
        int(y): describe(series(x, days), x, HOLD)["gross_bps"] - 2e4 * x["half_spread"].mean()
        for y, x in by_year.groupby("year")
    }
    config = {"journal": "2026-12-22-insider-purchases", "stage": 1, "min_value": MIN_VALUE, "hold": HOLD,
              "max_lag": MAX_LAG, "min_price": MIN_PRICE, "bands": BANDS,
              "costs": str(COST_FILE)}  # fmt: skip
    first.register("insider_purchases", "event_study:insider_purchases", config, metrics, checks,
                   whole, others,
                   {"events": main.drop(columns=[c for c in main if c[:3] in ("own", "con")])},
                   whole)  # fmt: skip
    print(pd.DataFrame(rows).T.round(2).to_string())


def main() -> None:
    if sys.argv[1] == "events":
        s = summed(purchases(MarketCalendar()), None)
        print(
            len(s), "company-sessions, any stock;", s.groupby([d.year for d in s["session"]]).size().to_dict()
        )
    elif sys.argv[1] == "paths":
        paths(sys.argv[2])
    else:
        study()


if __name__ == "__main__":
    main()
