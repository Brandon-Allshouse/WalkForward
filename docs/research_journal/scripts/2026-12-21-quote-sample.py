"""Real half-spreads from a sample of historical SIP quotes (journal 2026-12-21-small-cap-costs).

Run with the main checkout as the working directory (it holds `data/` and the keys):

    python <this script> plan <est.parquet> [--sweep sweep.jsonl]   # draw the sample once
    python <this script> collect                                    # resumable; one to four hours
    python <this script> report <est.parquet>                       # offline tables

`est.parquet` is the output of `2026-12-21-small-cap-costs.py estimate` (point-in-time dollar volume and close
per stock and month). Everything is stored under `data/quote_sample/`: `plan.parquet` (one row per
window), `quotes-*.parquet` and `trades-*.parquet` (100 windows a part, only changes of the bid or ask)
and `done-*.parquet` (one row per finished window). Market data only: no orders, strategies or registry.
"""

import argparse
import json
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from walkforward.config import load_system_config
from walkforward.data.calendar import MarketCalendar
from walkforward.data.ratelimit import IntervalLimiter
from walkforward.data.sources.alpaca import DATA_URL, AlpacaHttp
from walkforward.data.symbols import exclusion_reason
from walkforward.research.splits import research_cutoff
from walkforward.research.spread_estimates import BPS, pool, quoted_half_spread
from walkforward.secrets import load_secrets

SEED = 20261221
END = date(2026, 6, 18)
CALLS_PER_MINUTE = 110  # 40 for the first 1,940 windows; the plan's cap is 200, shared with live services
SLOW_CALLS_PER_MINUTE = 60  # for the rest of a run once any call had to be retried (429 or 5xx)
QUOTE_LIMIT = 3000
MAX_HALF_BPS = 2000.0  # wider is a placeholder ("stub") quote
PART = 100
TRADE_SHARE = 0.5  # of stock windows; ETFs and large caps always
LOOKBACK_LIMIT = 1000
ETFS = ["SPY", "IWM", "QQQ", "XLV", "XLP", "XLI", "GLD", "XLK", "TLT", "XLE", "XLY", "XLF", "XLB", "DIA"]
ETFS += ["XLU"]
STRESS = [date(2018, 2, 6), date(2020, 3, 12), date(2020, 3, 18), date(2025, 4, 7)]
SLOTS = ["09:31", "09:50", "12:30", "15:30", "15:57"]
MAIN_SLOTS = SLOTS[1:]
ADV_EDGES = [0, 0.5e6, 1e6, 2e6, 5e6, 10e6, 25e6, 50e6, 100e6, np.inf]
ADV_LABELS = ["<0.5M", "0.5-1M", "1-2M", "2-5M", "5-10M", "10-25M", "25-50M", "50-100M", ">=100M"]
PRICE_EDGES = [2, 5, 10, np.inf]
PRICE_LABELS = ["$2-5", "$5-10", "$10+"]
NY = ZoneInfo("America/New_York")
# trade conditions kept for effective spreads: regular, automatic execution, intermarket sweep, odd lot
REGULAR_TRADE = set(" @EFI")


def buckets(df: pd.DataFrame) -> pd.DataFrame:
    df["adv"] = pd.cut(df["dollar_volume"], ADV_EDGES, labels=ADV_LABELS, right=False).astype(str)
    df["price"] = pd.cut(df["close"], PRICE_EDGES, labels=PRICE_LABELS, right=False).astype(str)
    return df[df["price"] != "nan"]


def month_of(d: date) -> int:
    return d.year * 12 + d.month - 1


def draw_plan(root: Path, est: Path, sweep: Path | None) -> pd.DataFrame:  # noqa: PLR0912
    rng = np.random.default_rng(SEED)
    calendar = MarketCalendar()
    full_days = [d for d in calendar.sessions(date(2016, 4, 1), END) if not calendar.is_half_day(d)]
    by_month: dict[int, list[date]] = {}
    for d in full_days:
        by_month.setdefault(month_of(d), []).append(d)
    by_year: dict[int, list[date]] = {}
    for d in full_days:
        by_year.setdefault(d.year, []).append(d)
    days: list[dict[str, object]] = []

    def add(group: str, symbol: str, session: date, adv: str, price: str, stress: bool) -> None:
        days.append(
            {
                "group": group,
                "symbol": symbol,
                "session": session,
                "adv": adv,
                "price": price,
                "stress": stress,
            }
        )

    for y in (2016, 2018, 2020, 2022, 2024, 2026):
        d = by_year[y][rng.integers(len(by_year[y]))]
        for s in ETFS:
            add("etf", s, d, "etf", "etf", False)
    for d in STRESS[1:3]:
        for s in ETFS:
            add("etf", s, d, "etf", "etf", True)

    uni = pd.read_parquet(root / "universe" / "universe.parquet")
    large_days = [(y[i], False) for y in by_year.values() for i in rng.choice(len(y), 2, replace=False)]
    for d, stress in [*large_days, *((d, True) for d in STRESS)]:
        members = uni[uni["effective_date"] == uni.loc[uni["effective_date"] <= d, "effective_date"].max()]
        for s in rng.choice(members["symbol"].to_numpy(str), 8, replace=False):
            add("large", str(s), d, "top100", "top100", stress)

    e = buckets(pd.read_parquet(est, columns=["symbol", "month", "dollar_volume", "close"]))
    e["year"] = e["month"] // 12
    for (adv, price, _), g in e.groupby(["adv", "price", "year"]):
        n = 4 if price == "$10+" else 2
        for i in rng.choice(len(g), min(n, len(g)), replace=False):
            r = g.iloc[i]
            options = by_month[int(r["month"])]
            add("stock", r["symbol"], options[rng.integers(len(options))], adv, price, False)
    for d in STRESS:
        for (adv, price), g in e[e["month"] == month_of(d)].groupby(["adv", "price"]):
            add("stock", g.iloc[rng.integers(len(g))]["symbol"], d, adv, price, True)

    if sweep is not None:
        frame = delisted(root, sweep)
        for (_, _), g in frame.groupby(["adv", "price"]):
            for i in rng.choice(len(g), min(5, len(g)), replace=False):
                r = g.iloc[i]
                options = by_year[int(r["year"])]
                add("delisted", r["symbol"], options[rng.integers(len(options))], r["adv"], r["price"], False)

    plan = pd.DataFrame(days).drop_duplicates(["symbol", "session"])
    plan = plan.merge(pd.DataFrame({"slot": SLOTS}), how="cross")
    liquid = plan["group"].isin(["etf", "large"]).to_numpy()
    plan["trades"] = (rng.random(len(plan)) < TRADE_SHARE) | liquid
    # random order: a run that stops early still leaves a balanced sample
    plan = plan.iloc[rng.permutation(len(plan))].reset_index(drop=True)
    plan.insert(0, "window", np.arange(len(plan)))
    return plan


def delisted(root: Path, sweep: Path) -> pd.DataFrame:
    """Tickers with bars at Alpaca that our cache lacks and that stopped trading before 2026.

    Yearly bars only, so a year's stock is placed by the year before: volume x close / 252 and the last close.
    Tickers unknown to the asset list can't be typed, so some may be funds.
    """
    bars: dict[str, list[list[object]]] = {}
    for line in sweep.read_text(encoding="utf-8").splitlines():
        try:
            bars.update(json.loads(line)["bars"])
        except json.JSONDecodeError:
            continue  # the last line of a file still being written
    cached = {p.name.removeprefix("symbol=") for p in (root / "bars" / "sip" / "1Day").glob("symbol=*")}
    assets = pd.read_parquet(root / "reference" / "alpaca_assets.parquet")
    names = dict(zip(assets["symbol"], assets["name"].astype(str), strict=True))
    directory = pd.read_parquet(root / "reference" / "symbol_directory.parquet")
    etfs = set(directory.loc[directory["etf"], "symbol"])
    rows = []
    for symbol, years in bars.items():
        if symbol in cached or exclusion_reason(symbol, names.get(symbol, ""), None, etfs) is not None:
            continue
        by = {int(str(b[0])[:4]): b for b in years}
        if max(by) >= END.year:
            continue
        for y, (_, close, volume) in by.items():
            if y + 1 in by:
                rows.append((symbol, y + 1, float(close) * float(volume) / 252, float(close)))  # type: ignore[arg-type]
    return buckets(pd.DataFrame(rows, columns=["symbol", "year", "dollar_volume", "close"]))


def window_bounds(calendar: MarketCalendar, row: pd.Series) -> tuple[pd.Timestamp, float]:
    """Start (UTC) and length in seconds: shorter for liquid names, whose quotes come by the thousand."""
    start = pd.Timestamp(f"{row['session']} {row['slot']}", tz=NY).tz_convert("UTC")
    if row["adv"] in ("etf", "top100", ">=100M"):
        return start, 20.0
    if row["adv"] in ("25-50M", "50-100M"):
        return start, 60.0
    return start, 120.0


def iso(ts: pd.Timestamp) -> str:
    return ts.strftime("%Y-%m-%dT%H:%M:%SZ")


def wait_if_blocked() -> None:
    """No collection 01:40-02:31 ET (nightly jobs) or from 08:45 ET on a weekday."""
    now = datetime.now(NY)
    if (1, 40) <= (now.hour, now.minute) < (2, 31):
        resume = now.replace(hour=2, minute=31, second=0)
        print(f"pausing until {resume:%H:%M} ET", flush=True)
        time.sleep((resume - now).total_seconds())
    elif (8, 45) <= (now.hour, now.minute) < (17, 35) and now.weekday() < 5:
        raise SystemExit("inside the 08:45-17:35 ET quiet period; run `collect` again later")


def collect(folder: Path, limit: int | None) -> None:  # noqa: PLR0912, PLR0915
    plan = pd.read_parquet(folder / "plan.parquet")
    if max(plan["session"]) > END:
        raise SystemExit("plan goes past the research cutoff")
    parts = sorted(folder.glob("done-*.parquet"))
    done = set(pd.concat([pd.read_parquet(p) for p in parts])["window"]) if parts else set()
    todo = plan[~plan["window"].isin(done)].head(limit) if limit else plan[~plan["window"].isin(done)]
    calendar = MarketCalendar()
    keys = load_secrets()
    limiter = IntervalLimiter(CALLS_PER_MINUTE / 60)  # evenly spaced, no bursts
    http = AlpacaHttp(
        keys.require("alpaca_api_key"),
        keys.require("alpaca_secret_key"),
        limiter=limiter,  # same interface as RateLimiter
        retries=6,
        timeout=60,
    )
    print(f"{len(done)} windows done, {len(todo)} to do", flush=True)
    next_part = len(parts)
    for first in range(0, len(todo), PART):
        quotes, trades, finished = [], [], []
        for row in todo.iloc[first : first + PART].to_dict("records"):
            wait_if_blocked()
            before = http.calls
            start, length = window_bounds(calendar, row)
            end = start + timedelta(seconds=length)
            url = f"{DATA_URL}/v2/stocks/{row['symbol']}"
            params = {"start": iso(start), "end": iso(end), "feed": "sip", "sort": "asc"}
            thin = length == 120.0
            if thin:  # newest first, back to the open: also finds the quote standing when the window starts
                since = pd.Timestamp(f"{row['session']} 09:30", tz=NY).tz_convert("UTC")
                query = {**params, "start": iso(since), "sort": "desc", "limit": LOOKBACK_LIMIT}
            else:
                query = {**params, "limit": QUOTE_LIMIT}
            page = http.get(f"{url}/quotes", query)
            raw = page.get("quotes") or []
            stop = end
            if raw:
                q = pd.DataFrame(raw)
                q["t"] = pd.to_datetime(q["t"], utc=True, format="ISO8601")
                if thin:
                    q = q.iloc[::-1].reset_index(drop=True)
                    q = q.iloc[max(int((q["t"] <= start).sum()) - 1, 0) :]
                elif page.get("next_page_token"):
                    stop = min(end, q["t"].iloc[-1])
                # negative: seconds the standing quote was already old at the window's start
                q["s"] = (q["t"] - start).dt.total_seconds()
                changed = (q[["bp", "ap"]] != q[["bp", "ap"]].shift()).any(axis=1)
                q = q.loc[changed, ["s", "bp", "ap", "bs", "as", "bx", "ax"]]
                quotes.append(q.assign(window=row["window"]))
            wanted = 1
            if row["trades"] and raw:
                wanted = 2
                t = pd.DataFrame(
                    http.get(f"{url}/trades", {**params, "limit": QUOTE_LIMIT}).get("trades") or []
                )
                if len(t):
                    t["size"] = t["s"]
                    t["s"] = (pd.to_datetime(t["t"], utc=True, format="ISO8601") - start).dt.total_seconds()
                    t["c"] = t["c"].map(lambda c: "".join(c or [])) if "c" in t else ""
                    trades.append(t[["s", "p", "size", "x", "c"]].assign(window=row["window"]))
            finished.append(
                {"window": row["window"], "raw": len(raw), "seconds": (stop - start).total_seconds()}
            )
            if http.calls - before > wanted:  # something was retried (429 or 5xx): give the others room
                limiter.interval = 60 / SLOW_CALLS_PER_MINUTE
                print(f"retry seen; waiting 30 s, then {SLOW_CALLS_PER_MINUTE} calls a minute", flush=True)
                time.sleep(30)
        if quotes:
            pd.concat(quotes).to_parquet(
                folder / f"quotes-{next_part:04d}.parquet", index=False, compression="zstd"
            )
        if trades:
            pd.concat(trades).to_parquet(
                folder / f"trades-{next_part:04d}.parquet", index=False, compression="zstd"
            )
        pd.DataFrame(finished).to_parquet(folder / f"done-{next_part:04d}.parquet", index=False)
        next_part += 1
        print(f"{datetime.now(NY):%H:%M} {len(done) + first + len(finished)}/{len(plan)}", flush=True)


def load(folder: Path, kind: str) -> pd.DataFrame:
    return pd.concat(
        [pd.read_parquet(p) for p in sorted(folder.glob(f"{kind}-*.parquet"))], ignore_index=True
    )


def effective(quotes: pd.DataFrame, trades: pd.DataFrame) -> pd.Series:
    """Mean effective half-spread (bps) per window over regular trades, against the latest earlier quote."""
    t = trades[trades["c"].map(lambda c: set(c) <= REGULAR_TRADE)].sort_values("s")
    q = quotes[["window", "s", "bp", "ap"]].sort_values("s")
    m = pd.merge_asof(t, q, on="s", by="window", allow_exact_matches=False)
    m = m[(m["bp"] > 0) & (m["ap"] > m["bp"])]
    mid = (m["bp"] + m["ap"]) / 2
    return ((m["p"] - mid).abs() / mid / BPS).groupby(m["window"]).mean()


def windows(root: Path, folder: Path) -> pd.DataFrame:
    """One row per finished window: plan columns, quoted and effective half-spread, and checks."""
    df = pd.read_parquet(folder / "plan.parquet").merge(load(folder, "done"), on="window")
    quotes, trades = load(folder, "quotes"), load(folder, "trades")
    length = df.set_index("window")["seconds"]
    rows = []
    for w, q in quotes.groupby("window"):
        h = quoted_half_spread(q["s"].clip(lower=0), q["bp"], q["ap"], float(length[w]), MAX_HALF_BPS)
        good = q[(q["bp"] > 0) & (q["ap"] > q["bp"])]
        mid = float((good["bp"] + good["ap"]).median() / 2) if len(good) else np.nan
        rows.append((w, h.median_bps, h.mean_bps, h.invalid_share, mid))
    out = df.merge(
        pd.DataFrame(rows, columns=["window", "median", "mean", "invalid", "mid"]), on="window", how="left"
    )
    out["effective"] = out["window"].map(effective(quotes, trades))
    out["year"] = [d.year for d in out["session"]]
    out["off_price"] = off_price(root, out)
    # a delisted name's bucket comes from last year's close; use the price seen on the day instead
    gone = out["group"] == "delisted"
    day_mid = out.groupby(["symbol", "session"])["mid"].transform("median")
    price = pd.cut(day_mid, PRICE_EDGES, labels=PRICE_LABELS, right=False).astype(str)
    out.loc[gone, "price"] = price[gone]
    return out


def off_price(root: Path, w: pd.DataFrame) -> list[bool]:
    """True where the quotes' midpoint is more than 5% outside the day's bar: a wrong ticker or bad quotes."""
    ranges: dict[tuple[str, date], tuple[float, float]] = {}
    for symbol, days in w[w["group"] != "delisted"].groupby("symbol")["session"]:
        path = root / "bars" / "sip" / "1Day" / f"symbol={symbol}" / "all.parquet"
        if path.exists():
            b = pd.read_parquet(path, columns=["low", "high"])
            stamps = pd.DatetimeIndex(b.index.get_level_values("timestamp")).tz_convert(NY)
            wanted = set(days)
            for d, lo, hi in zip(stamps.date, b["low"], b["high"], strict=True):
                if d in wanted:
                    ranges[symbol, d] = (lo, hi)
    out = []
    for symbol, d, mid in zip(w["symbol"], w["session"], w["mid"], strict=True):
        lo, hi = ranges.get((symbol, d), (0.0, np.inf))
        out.append(bool(mid < lo * 0.95 or mid > hi * 1.05))
    return out


def interval(g: pd.DataFrame, column: str, q: float, rng: np.random.Generator) -> str:
    """95% bootstrap interval of a quantile over stock-days, resampling symbols."""
    values = [x.to_numpy() for _, x in g.groupby("symbol")[column]]
    draws = [
        np.quantile(np.concatenate([values[i] for i in rng.integers(len(values), size=len(values))]), q)
        for _ in range(1000)
    ]
    low, high = np.quantile(draws, [0.025, 0.975])
    return f"[{low:.1f}, {high:.1f}]"


def show(folder: Path, name: str, title: str, table: pd.DataFrame, digits: int = 2) -> None:
    """Print a table and keep it as `table-<name>.csv` beside the sample."""
    print(f"\n{title}\n{table.round(digits).to_string(index=False)}")
    table.round(4).to_csv(folder / f"table-{name}.csv", index=False, lineterminator="\n")


def by_slot(w: pd.DataFrame) -> pd.DataFrame:
    """Round trips (twice the half-spread) by time of day."""
    rows = []
    for slot, g in w.groupby("slot"):
        x, e = 2 * g["mean"].dropna(), 2 * g["effective"].dropna()
        rows.append(
            {
                "slot": slot,
                "windows": len(x),
                "quoted p25": x.quantile(0.25),
                "quoted median": x.median(),
                "quoted mean": x.mean(),
                "quoted p75": x.quantile(0.75),
                "quoted p90": x.quantile(0.9),
                "effective n": len(e),
                "effective median": e.median(),
                "effective mean": e.mean(),
                "effective p75": e.quantile(0.75),
                "quoted under 4 bps": (x < 4).mean(),
                "quoted under 8 bps": (x < 8).mean(),
                "effective under 4 bps": (e < 4).mean(),
            }
        )
    return pd.DataFrame(rows)


def liquid_tables(folder: Path, w: pd.DataFrame) -> None:
    calm = w[~w["stress"]]
    etf, large = calm[calm["group"] == "etf"], calm[calm["group"] == "large"]
    per_etf = etf.groupby("symbol")[["median", "mean", "effective"]].median().reset_index()
    show(folder, "etf-control", "ETF control, median half-spread per side, bps", per_etf)
    for name, part in (
        ("etf", etf),
        ("etf-stress", w[w["stress"] & (w["group"] == "etf")]),
        ("large", large),
        ("large-2023-2026", large[large["year"] >= 2023]),
        ("large-stress", w[w["stress"] & (w["group"] == "large")]),
    ):
        show(folder, f"round-trip-{name}", f"{name}: ROUND TRIP by time of day, bps", by_slot(part))
    m = large[large["slot"].isin(MAIN_SLOTS)]
    years = (2 * m.groupby("year")[["mean", "effective"]].median()).reset_index()
    show(folder, "round-trip-large-by-year", "large caps, median ROUND TRIP by year, main slots, bps", years)


def cell_tables(folder: Path, small: pd.DataFrame, rng: np.random.Generator) -> None:
    rows = []
    for (adv, price), g in small.groupby(["adv", "price"]):
        x, e = g["quoted"], g["effective"]
        rows.append(
            {
                "adv": adv,
                "price": price,
                "days": len(g),
                "stocks": g["symbol"].nunique(),
                "median": x.median(),
                "median 95%": interval(g, "quoted", 0.5, rng),
                "mean": x.mean(),
                "p75": x.quantile(0.75),
                "p75 95%": interval(g, "quoted", 0.75, rng),
                "p90": x.quantile(0.9),
                "eff n": e.count(),
                "eff median": e.median(),
                "eff p75": e.quantile(0.75),
            }
        )
    cells = pd.DataFrame(rows)
    order = {k: i for i, k in enumerate([*ADV_LABELS, *PRICE_LABELS])}
    cells = cells.sort_values(["adv", "price"], key=lambda c: c.map(order))
    show(folder, "cells", "half-spread PER SIDE by cell, bps, regular stock-days, main slots", cells, 1)
    if (cells["days"] < 20).any():
        print("cells under 20 stock-days keep their old value:", cells[cells["days"] < 20][["adv", "price"]])
    grid = np.ceil(cells.pivot(index="adv", columns="price", values="p75"))
    grid = grid.reindex(index=ADV_LABELS, columns=PRICE_LABELS[::-1])
    # never cheaper with less volume (rows run from thin to liquid) or a lower price
    grid = grid.iloc[::-1].cummax().iloc[::-1].cummax(axis=1)
    show(folder, "proposed", "75th percentile, rounded up, made monotone", grid.reset_index(), 0)

    late = small[small["price"] == "$10+"].copy()
    late["period"] = pd.cut(late["year"], [2015, 2019, 2022, 2026], labels=["2016-19", "2020-22", "2023-26"])
    periods = late.groupby(["adv", "period"], observed=True)["quoted"].median().unstack()
    show(folder, "by-period", "$10 and up, median per side by period, bps", by_adv(periods), 1)
    gone = small.groupby(["adv", "group"])["quoted"].agg(["median", "count"]).unstack()
    gone.columns = [f"{b} {a}" for a, b in gone.columns]
    show(folder, "delisted", "delisted vs cached, quoted per side, bps", by_adv(gone), 1)


def by_adv(table: pd.DataFrame) -> pd.DataFrame:
    labels = [x for x in ["etf", "top100", *ADV_LABELS[::-1]] if x in table.index]
    out = table.loc[labels]
    out.columns = [str(c) for c in out.columns]
    return out.rename_axis("adv").reset_index()


def opening_multiplier(folder: Path, calm: pd.DataFrame, rng: np.random.Generator) -> None:
    """09:31 half-spread over the mean of the same stock-day's later windows; the pooled figure is pre-set."""
    keys = ["group", "symbol", "session", "adv", "price"]
    later = (
        calm[calm["slot"].isin(MAIN_SLOTS)].groupby(keys).agg(later=("mean", "mean"), mid=("mid", "median"))
    )
    first = calm[calm["slot"] == SLOTS[0]].groupby(keys)["mean"].first().rename("first")
    d = later.join(first).dropna(subset=["later", "first"]).reset_index()
    d["ratio"] = d["first"] / d["later"]
    liquid = d["adv"].isin(["10-25M", "25-50M", "50-100M", ">=100M"]) & (d["price"] == "$10+")
    pooled = d[liquid | ((d["group"] == "large") & (d["mid"] >= 10))]
    parts = [("PRE-SET: $10+, $10M+ a day, large caps in, ETFs out", pooled)]
    parts += [(a, d[d["adv"] == a]) for a in ["etf", "top100", *ADV_LABELS[::-1]]]
    rows = [
        {
            "group": name,
            "stock-days": len(g),
            "symbols": g["symbol"].nunique(),
            "median ratio": g["ratio"].median(),
            "95%": interval(g, "ratio", 0.5, rng),
            "p75": g["ratio"].quantile(0.75),
        }
        for name, g in parts
        if len(g)
    ]
    show(folder, "opening-multiplier", "09:31 half-spread / mean of the later windows", pd.DataFrame(rows))


def report(root: Path, folder: Path, est: Path) -> None:
    pd.set_option("display.width", 220, "display.max_columns", 40, "display.max_rows", 200)
    rng = np.random.default_rng(SEED)
    w = windows(root, folder)
    w["missing"] = w["mean"].isna()
    print(f"{len(w)} windows; {w['missing'].sum()} without a usable quote; {w['off_price'].sum()} off price")
    checks = w.groupby("adv")[["missing", "off_price", "invalid"]].mean()
    checks.insert(0, "windows", w.groupby("adv").size())
    show(folder, "checks", "share missing, off price, and invalid time by tier", by_adv(checks), 4)
    w = w[~w["off_price"]]
    liquid_tables(folder, w)

    keys = ["group", "symbol", "session", "adv", "price", "stress", "year"]
    day = w[w["slot"].isin(MAIN_SLOTS)].groupby(keys, observed=True)
    day = day.agg(quoted=("mean", "mean"), effective=("effective", "mean"), used=("mean", "count"))
    day = day[day["used"] > 0].reset_index()
    small = day[day["group"].isin(["stock", "delisted"]) & ~day["stress"] & (day["price"] != "nan")]
    cell_tables(folder, small, rng)
    opening_multiplier(folder, w[~w["stress"]], rng)
    stress = day.groupby(["adv", "stress"])["quoted"].median().unstack()
    stress.columns = ["regular", "stress"]
    show(folder, "stress", "median per side, regular and stress days, bps", by_adv(stress), 1)
    versus_daily(folder, day, est)


def versus_daily(folder: Path, day: pd.DataFrame, est: Path) -> None:
    """Quoted half-spreads against the daily-bar estimates of the same stock and month."""
    e = pd.read_parquet(est, columns=["symbol", "month", "edge", "ar"])
    d = day[~day["stress"] & (day["group"] == "stock")].copy()
    d["month"] = [month_of(x) for x in d["session"]]
    d = d.merge(e, on=["symbol", "month"])
    d["true_sq"] = (2 * d["quoted"] * BPS) ** 2
    rows = []
    for adv in ["all", *ADV_LABELS[::-1]]:
        g = d if adv == "all" else d[d["adv"] == adv]
        month = g["month"].to_numpy()
        rows.append(
            {
                "adv": adv,
                "stock-months": len(g),
                "quoted median": g["quoted"].median(),
                "quoted rms": pool(g["true_sq"], month).half_spread_bps,
                "EDGE pooled": pool(g["edge"], month).half_spread_bps,
                "AR pooled": pool(g["ar"], month).half_spread_bps,
                "EDGE rank corr": g["true_sq"].corr(g["edge"], method="spearman"),
                "AR rank corr": g["true_sq"].corr(g["ar"], method="spearman"),
            }
        )
    show(folder, "daily-estimators", "daily-bar estimators against quotes, per side, bps", pd.DataFrame(rows))


def main() -> int:
    raw = argparse.RawDescriptionHelpFormatter
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=raw)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("plan")
    p.add_argument("est", type=Path)
    p.add_argument("--sweep", type=Path)
    sub.add_parser("collect").add_argument("--limit", type=int)
    sub.add_parser("report").add_argument("est", type=Path)
    args = parser.parse_args()
    system = load_system_config()
    if research_cutoff(date.today(), system.evaluator.research_cutoff_months) < END:
        raise SystemExit("END is past the research cutoff")
    root = Path(system.data.root)
    folder = root / "quote_sample"
    if args.command == "plan":
        if (folder / "plan.parquet").exists():
            raise SystemExit("a plan exists already; the sample is drawn once")
        plan = draw_plan(root, args.est, args.sweep)
        folder.mkdir(parents=True, exist_ok=True)
        plan.to_parquet(folder / "plan.parquet", index=False)
        d = plan.drop_duplicates(["symbol", "session"])
        print(len(plan), "windows,", len(d), "stock-days,", plan["symbol"].nunique(), "symbols")
        print(d.groupby(["group", "stress"]).size())
        print(d[d["group"].isin(["stock", "delisted"])].groupby(["group", "adv", "price"]).size().unstack())
    elif args.command == "collect":
        collect(folder, args.limit)
    else:
        report(root, folder, args.est)
    return 0


if __name__ == "__main__":
    sys.exit(main())
