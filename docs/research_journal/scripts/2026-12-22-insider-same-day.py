"""Insider purchases from open to close at real prices (journal 2026-12-22-insider-same-day).

Run with the main checkout as the working directory (it holds `data/`, `experiments/` and the keys):

    python <this script> plan mid|small|large   # events and their controls; computes no open-to-close return
    python <this script> auctions               # official opening and closing prices, resumable
    python <this script> quotes 0931|0935|0945  # first valid quote from each time on, resumable
    python <this script> study                  # registered: the verdict and the information rows

Market data only, before the research cutoff: no orders. The rules are the constants below.
"""

import importlib.util
import sys
from collections.abc import Callable
from datetime import date
from pathlib import Path
from types import ModuleType
from typing import Any

import numpy as np
import pandas as pd

from walkforward.config import load_system_config
from walkforward.data import service
from walkforward.data.bars import NY, Feed, Timeframe
from walkforward.data.calendar import MarketCalendar
from walkforward.data.sources.alpaca import DATA_URL, AlpacaHttp
from walkforward.data.universe import tradable_on
from walkforward.research.splits import research_cutoff


def load(name: str, file: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(file))
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


stage1 = load("stage1", "2026-12-22-insider-purchases.py")
auction = load("auction", "2026-12-22-opening-auction-collect.py")

FOLDER = Path("data/insiders/same_day")
BANDS = ["mid", "small", "large"]
MIN_ANY, MIN_MAIN, BIG = 25_000.0, 100_000.0, 500_000.0
MIN_VOLUME, TOP_VOLUME = 50e6, 100e6
CONTROLS, SEED = 5, 20261222
MIN_T, MIN_T_SECOND = 2.25, 1.65
MAX_SPREAD = 0.05
SLOTS = ["0931", "0935", "0945"]
KEY = ["session", "symbol"]
FIRST_LOOK, SECOND_LOOK = pd.Timedelta(seconds=2), pd.Timedelta(seconds=60)
auction.CALLS_PER_MINUTE = 40  # four downloads side by side, after the close; the account allows 200
stage1.MIN_VALUE = MIN_ANY  # `summed` keeps the smaller purchases too: they are the second sample


def early(p: pd.DataFrame, calendar: MarketCalendar) -> pd.Series:
    """For each purchase: was it filed after the last close and at least 15 minutes before the open?"""
    sessions = p["session"].unique()
    opens = {d: pd.Timestamp(calendar.open_close(d)[0]) for d in sessions}
    closed = {d: pd.Timestamp(calendar.open_close(calendar.offset_sessions(d, -1))[1]) for d in sessions}
    known = pd.to_datetime(p["knowledge_date"], utc=True)
    ok: pd.Series = (known <= p["session"].map(opens) - pd.Timedelta(minutes=15)) & (
        known >= p["session"].map(closed)
    )
    return ok


def same_company(p: pd.DataFrame) -> pd.Series:
    """False where our ticker table says the ticker was another company's on that day (reused tickers)."""
    t = pd.read_parquet("data/earnings_broad/tickers.parquet")
    q = p[["symbol", "session", "issuer_cik"]].reset_index(drop=True).reset_index(names="row")
    q = q.merge(t[["ticker", "cik", "valid_from", "valid_to"]], left_on="symbol", right_on="ticker")
    day = q["session"].astype(str)
    since, until = q["valid_from"].astype("string").fillna("0"), q["valid_to"].astype("string").fillna("9")
    q = q[((since <= day) & (until >= day)).to_numpy()]
    same = q["issuer_cik"].astype("int64") == q["cik"].astype("int64")
    right = same.groupby(q["row"]).any().reindex(range(len(p)), fill_value=True)
    return pd.Series(right.to_numpy(dtype=bool), index=p.index)


def plan(band: str) -> None:
    system = load_system_config()
    ctx = service.bind_universe(service.open_data(system, None, offline=True), f"us_broad:{band}")
    symbols = service.resolve_symbols(ctx, f"us_broad:{band}")
    warm = ctx.calendar.offset_sessions(stage1.START, -70)
    days = ctx.calendar.sessions(warm, stage1.END)

    def daily(**adjust: Any) -> pd.DataFrame:
        b = ctx.cache.get_bars(
            symbols, warm, stage1.END, Timeframe.DAY1, feed=Feed.SIP, offline=True, **adjust
        )
        return b[b["volume"] > 0]

    def wide(x: pd.Series) -> pd.DataFrame:
        w = x.unstack("symbol")
        w.index = pd.DatetimeIndex(w.index).tz_convert(NY).date
        return w.reindex(index=days).astype("float64")

    bars = daily()
    raw, dollars = wide(bars["close"]), wide(bars["close"] * bars["volume"])
    del bars
    adjusted = wide(daily(adjusted=True, actions=ctx.actions)["close"]).reindex(columns=raw.columns)
    # everything below is known at the previous close
    last = raw.shift(1)
    volume = dollars.rolling(60, min_periods=20).mean().shift(1)
    formation = adjusted.shift(1) / adjusted.shift(1 + stage1.FORMATION) - 1
    actions = ctx.actions.read(symbols)
    ex: dict[str, set[date]] = {}
    for s, d in zip(actions["symbol"], actions["ex_date"], strict=True):
        ex.setdefault(str(s), set()).add(d)
    uni = pd.read_parquet(service.universe_path(ctx))
    p = stage1.purchases(ctx.calendar)
    p = p[same_company(p)]
    known = stage1.summed(p[early(p, ctx.calendar)], last)  # what could be read before the open
    ever = {t: set(g["symbol"]) for t, g in stage1.summed(p, last).groupby("session")}
    rng, rows = np.random.default_rng(SEED), []
    for t, events in known.groupby("session"):
        members = [
            s
            for s in tradable_on(uni, t, ctx.calendar, ex, system.universe.corporate_action_exclusion_days)
            if s in raw.columns
        ]
        day = pd.DataFrame({"last": last.loc[t, members], "volume": volume.loc[t, members],
                            "formation": formation.loc[t, members]}).dropna()  # fmt: skip
        day = day[day["last"] >= stage1.MIN_PRICE]
        if day.empty:
            continue
        day["decile"] = day["formation"].rank(method="first").sub(1).mul(10).floordiv(len(day))
        free = day[(day["volume"] >= MIN_VOLUME) & ~day.index.isin(ever[t])]
        for e in events.to_dict("records"):
            if e["symbol"] not in day.index:
                continue
            own = day.loc[e["symbol"]]
            pool = free.index[free["decile"] == own["decile"]].to_numpy()
            chosen = rng.choice(pool, min(CONTROLS, len(pool)), replace=False) if len(pool) else []
            rows.append({**e, **own.to_dict(), "band": band, "controls": ",".join(chosen)})
    out = pd.DataFrame(rows)
    out["half_spread"] = stage1.half_spreads(out["volume"].to_numpy(), out["last"].to_numpy())
    FOLDER.mkdir(exist_ok=True)
    out.to_parquet(FOLDER / f"plan-{band}.parquet")
    liquid = out[out["volume"] >= MIN_VOLUME]
    print(band, len(out), "events,", len(liquid), "liquid, of them $100,000 or more:",
          int((liquid["value"] >= MIN_MAIN).sum()), "; without control:",
          int((liquid["controls"] == "").sum()))  # fmt: skip


def events() -> pd.DataFrame:
    """All planned events; the less liquid tiers only at $100,000 or more in mid and small."""
    e = pd.concat([pd.read_parquet(FOLDER / f"plan-{b}.parquet") for b in BANDS], ignore_index=True)
    main = (e["value"] >= MIN_MAIN) & (e["band"] != "large")
    return e[(e["volume"] >= MIN_VOLUME) | main].reset_index(drop=True)


def wanted() -> dict[date, list[str]]:
    e = events()
    long = pd.concat([e[KEY], e.assign(symbol=e["controls"].str.split(",")).explode("symbol")[KEY]])
    long = long[long["symbol"].fillna("") != ""].drop_duplicates()
    return {t: sorted(g["symbol"]) for t, g in long.groupby("session")}


def by_month(name: str, fetch: Callable[[date, list[str]], pd.DataFrame]) -> None:
    todo = pd.Series(wanted())
    for month, group in todo.groupby([f"{t:%Y-%m}" for t in todo.index]):
        path = FOLDER / f"{name}-{month}.parquet"
        if path.exists():
            continue
        frame = pd.concat([fetch(t, symbols) for t, symbols in group.items()], ignore_index=True)
        frame.to_parquet(path, index=False)
        print(month, len(group), "sessions,", len(frame), "rows", flush=True)


def fetch_auctions(http: AlpacaHttp) -> None:
    def one(t: date, symbols: list[str]) -> pd.DataFrame:
        params = {
            "symbols": ",".join(symbols),
            "start": str(t),
            "end": str(t),
            "feed": "sip",
            "limit": 10_000,
        }
        return auction.fetch_auctions(http, params)

    by_month("auctions", one)


def valid(q: dict[str, Any]) -> bool:
    bid, ask = float(q["bp"]), float(q["ap"])
    return bid > 0 and ask > bid and (ask - bid) / ((ask + bid) / 2) < MAX_SPREAD


def fetch_quotes(http: AlpacaHttp, slot: str) -> None:
    """First valid quote of each stock: two seconds for all together, then up to a minute one by one."""

    def one(t: date, symbols: list[str]) -> pd.DataFrame:
        start = pd.Timestamp(f"{t} {slot[:2]}:{slot[2:]}", tz=NY).tz_convert("UTC")

        def window(length: pd.Timedelta) -> dict[str, Any]:
            form = "%Y-%m-%dT%H:%M:%SZ"
            return {"start": start.strftime(form), "end": (start + length).strftime(form), "feed": "sip",
                    "sort": "asc"}  # fmt: skip

        found: dict[str, dict[str, Any]] = {}
        params = {**window(FIRST_LOOK), "symbols": ",".join(symbols), "limit": 10_000}
        for page in http.pages(f"{DATA_URL}/v2/stocks/quotes", params):
            for s, items in (page.get("quotes") or {}).items():
                if s not in found and (q := next(filter(valid, items), None)):
                    found[s] = q
        for s in symbols:
            if s not in found:
                page = http.get(f"{DATA_URL}/v2/stocks/{s}/quotes", {**window(SECOND_LOOK), "limit": 1_000})
                if q := next(filter(valid, page.get("quotes") or []), None):
                    found[s] = q
        rows = [{"session": str(t), "symbol": s, "t": q["t"], "bid": float(q["bp"]), "ask": float(q["ap"])}
                for s, q in found.items()]  # fmt: skip
        return pd.DataFrame(rows, columns=["session", "symbol", "t", "bid", "ask"])

    by_month(f"quotes-{slot}", one)


def prices() -> pd.DataFrame:
    """By session (ISO date) and symbol: official open and close, and bid and ask at each slot."""
    auction.FOLDER = FOLDER
    o, c = auction.official("o"), auction.official("c")
    out = o[["price", "size", "time"]].rename(columns={"price": "open", "size": "open_shares"})
    out = out.join(c[["price"]].rename(columns={"price": "close"}), how="outer")
    for slot in SLOTS:
        q = pd.concat([pd.read_parquet(f) for f in sorted(FOLDER.glob(f"quotes-{slot}-*.parquet"))])
        q["t"] = pd.to_datetime(q["t"], utc=True, format="ISO8601")
        q = q.set_index(["symbol", "session"]).rename(columns={k: f"{k}_{slot}" for k in ("t", "bid", "ask")})
        out = out.join(q, how="outer")
        opened = out["time"] <= out[f"t_{slot}"]
        mid = (out[f"bid_{slot}"] + out[f"ask_{slot}"]) / 2
        out[f"mid_{slot}"] = mid.where(opened)
        out[f"half_{slot}"] = (out[f"ask_{slot}"] / mid - 1).where(opened)
    return out


def trades(e: pd.DataFrame, x: pd.DataFrame, way: str) -> pd.DataFrame:
    """Each event's own and control return from `way` (open or a slot) to the close, and its charges."""
    entry = x["open"] if way == "open" else x[f"mid_{way}"]
    returns = (x["close"] / entry - 1).rename("own")
    session = e["session"].astype(str)
    out = e.assign(session=session).join(returns, on=["symbol", "session"])
    pairs = out[["session", "controls"]].assign(symbol=out["controls"].str.split(",")).explode("symbol")
    out["control"] = pairs.join(returns, on=["symbol", "session"])["own"].groupby(level=0).mean()
    if way == "open":
        out["cost_in"] = out["half_spread"]
    else:
        out = out.join(x[f"half_{way}"].rename("cost_in"), on=["symbol", "session"])
    out["cost"] = out["cost_in"] + out["half_spread"]
    return out


def series(d: pd.DataFrame) -> pd.DataFrame:
    d = d.dropna(subset=["own", "control", "cost"])
    gross = d["own"] - d["control"]
    each = pd.DataFrame({"gross": gross, "1x": gross - d["cost"], "2x": gross - 2 * d["cost"],
                         "alone": d["own"] - d["cost"]})  # fmt: skip
    out = each.groupby(d["session"]).mean()
    out.index = pd.DatetimeIndex(out.index)
    return out


def describe(d: pd.DataFrame) -> dict[str, float]:
    s, full = series(d), d.dropna(subset=["own", "control", "cost"])
    t = stage1.first.mean_t
    return {
        "events": len(full), "no_trade": len(d) - len(full), "sessions": len(s),
        "own_bps": 1e4 * full["own"].mean(), "control_bps": 1e4 * full["control"].mean(),
        "excess_median_bps": 1e4 * (full["own"] - full["control"]).median(),
        "cost_in_bps": 1e4 * full["cost_in"].mean(), "cost_bps": 1e4 * full["cost"].mean(),
        "gross_day": 1e4 * s["gross"].mean(), "gross_t": t(s["gross"]),
        "net_day": 1e4 * s["1x"].mean(), "net_t": t(s["1x"]),
        "net2_day": 1e4 * s["2x"].mean(),
        "alone_day": 1e4 * s["alone"].mean(), "alone_t": t(s["alone"]),
    }  # fmt: skip


def judge(main: pd.DataFrame, second: pd.DataFrame) -> dict[str, bool]:
    whole, other = describe(main), describe(second)
    halves = [main[main["session"] < "2021"], main[main["session"] >= "2021"]]
    return {
        "1_net": whole["net_day"] > 0 and whole["net_t"] >= MIN_T,
        "2_net_2x": whole["net2_day"] > 0,
        "3_both_halves": all(describe(h)["net_day"] > 0 for h in halves),
        "4_alone": whole["alone_day"] > 0,
        "5_second_sample": other["gross_day"] > 0 and other["gross_t"] >= MIN_T_SECOND,
    }


def study() -> None:
    e, x = events(), prices()
    liquid = e["volume"] >= MIN_VOLUME
    bands = e["band"] != "large"
    main, second = liquid & bands & (e["value"] >= MIN_MAIN), liquid & ~(bands & (e["value"] >= MIN_MAIN))
    rows: dict[str, dict[str, float]] = {}
    checks: dict[str, bool] = {}
    others: dict[str, pd.Series] = {}
    done = {}
    for label, way in (("A", "open"), ("B", "0931")):
        d = done[label] = trades(e, x, way)
        checks |= {f"{label}_{k}": v for k, v in judge(d[main], d[second]).items()}
        groups = {
            "main": main, "second": second,
            "2016-2020": main & (d["session"] < "2021"), "2021-2026": main & (d["session"] >= "2021"),
            "top tier": main & (e["volume"] >= TOP_VOLUME), "500k": main & (e["value"] >= BIG),
            "every tier": bands & (e["value"] >= MIN_MAIN),
        }  # fmt: skip
        for name, mask in groups.items():
            rows[f"{label} {name}"] = describe(d[mask])
            if name in ("second", "top tier", "500k", "every tier"):
                others[f"insider_day_{label}_{name.replace(' ', '_')}"] = series(d[mask])["1x"]
    for slot in SLOTS[1:]:
        d = trades(e, x, slot)
        rows[f"buy {slot}"] = describe(d[main])
        others[f"insider_day_{slot}"] = series(d[main])["1x"]
    a = done["A"][main].join(x[["open", "open_shares"]], on=["symbol", "session"])
    dollars = (a["open"] * a["open_shares"]).quantile([0.05, 0.5]).tolist()
    metrics = {"rows": rows, "gap_bps": float(1e4 * (a["open"] / a["last"] - 1).mean()),
               "auction_dollars_p5_p50": dollars,
               "gross_by_year": {str(y): describe(g)["gross_day"]
                                 for y, g in a.groupby(a["session"].str[:4])}}  # fmt: skip
    config = {"journal": "2026-12-22-insider-same-day", "min_value": MIN_MAIN, "min_volume": MIN_VOLUME,
              "controls": CONTROLS, "seed": SEED, "min_t": MIN_T, "min_t_second": MIN_T_SECOND,
              "max_spread": MAX_SPREAD}  # fmt: skip
    # each way of buying has its own verdict; `register` also prints one
    for label, table in done.items():
        daily = series(table[main])
        own = {k: v for k, v in checks.items() if k.startswith(label)}
        mine = {k: v for k, v in others.items() if k.startswith(f"insider_day_{label}") == (label == "B")}
        stage1.first.register(f"insider_same_day_{label}", "event_study:insider_same_day",
                              {**config, "way": label}, metrics, own, daily, mine,
                              {f"events_{label}": table}, daily)  # fmt: skip
    print(pd.DataFrame(rows).T.round(2).to_string())
    print(checks, {k: v for k, v in metrics.items() if k != "rows"})


def main() -> None:
    if research_cutoff(date.today(), 6) < stage1.END:
        raise SystemExit("END is past the research cutoff")
    command = sys.argv[1]
    if command == "plan":
        plan(sys.argv[2])
    elif command == "auctions":
        fetch_auctions(auction.client())
    elif command == "quotes":
        fetch_quotes(auction.client(), sys.argv[2])
    elif command == "study":
        # It would use up the unseen second sample without a chance of a research pass (entry, HOLD).
        raise SystemExit("on hold until 2027-01-01, and this script must be split first")
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
