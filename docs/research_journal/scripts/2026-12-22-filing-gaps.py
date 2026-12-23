"""Overnight gaps with and without a non-earnings 8-K (journal 2026-12-22-filing-gaps).

Run with the main checkout as the working directory (it holds `data/`, `experiments/` and the keys):

    python <this script> check             # made-up data with hand-computed answers; no files, no network
    python <this script> count             # events and downloads needed; no return, writes nothing
    python <this script> fetch             # plan, minute bars 09:30-09:33 and quotes from 09:35; resumable
    python <this script> study [run id]    # offline, registered once; an id completes an interrupted run

Market data only, before the research cutoff: no orders. The rules are the constants below.
"""

import gzip
import importlib.util
import json
import re
import sys
from collections.abc import Callable, Sequence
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
from walkforward.data.sources.alpaca import DATA_URL
from walkforward.data.universe import tradable_on
from walkforward.research.metrics import max_drawdown, sharpe_ratio
from walkforward.research.splits import research_cutoff


def load(name: str, file: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(file))
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


same = load("same", "2026-12-22-insider-same-day.py")
stage1, auction = same.stage1, same.auction

FOLDER = Path("data/filing_gaps")
FILINGS = Path("data/earnings_broad")
START, END, HALF = stage1.START, stage1.END, "2021"
BANDS = ["large", "mid", "small"]
MATERIAL = {"1.01", "7.01", "8.01"}  # agreements, Regulation FD news, other events
RESULTS = "2.02"
PERIODIC = {"10-Q", "10-K", "10-QT", "10-KT"}
ROUTINE = {
    "3", "4", "5", "3/A", "4/A", "5/A", "144", "144/A", "SC 13G", "SC 13G/A", "SCHEDULE 13G",
    "SCHEDULE 13G/A",
    "13F-HR", "13F-HR/A", "424B2", "FWP", "S-8", "S-8 POS", "11-K", "ARS", "SD", "CORRESP", "UPLOAD",
    "CT ORDER", "EFFECT",
}  # fmt: skip  # holders' reports, structured notes, staff plans and letters: not news about the company
BEFORE_OPEN = pd.Timedelta(minutes=15)
RESULT_DAYS, SAME_REPORT, YEAR, DUE_MARGIN, FILES_8K = 3, 45, 364, 7, 200
MIN_PRICE, MIN_VOLUME = 10.0, 25e6
MIN_GAP, MAX_GAP, FLAT = 0.02, 0.15, 0.01
BIG_GAP, HUGE_GAP, MIN_RANGE = 0.08, 0.50, 0.01
SIZE_RATIO, CONTROLS, DROPS = 1.5, 3, 5
SLOT, OPEN_TOLERANCE = "0935", 0.001
HOLD = {"A": 1, "B": 1, "C": 5, "D": 1}
SLOTS = {"A": 5, "B": 5, "C": 10, "D": 2}  # positions the account is divided into
MIN_T, SEED, ACCOUNT = 2.5, 20261222, 1000.0
BLOCK, YEARS, SESSIONS = 10, 10_000, 252
CALLS_PER_MINUTE = 100
CHUNK = 300  # symbols read at a time: keeps memory under 3 GB
KEY = ["session", "symbol"]
same.FOLDER = FOLDER
same.FIRST_LOOK = pd.Timedelta(seconds=5)
auction.CALLS_PER_MINUTE = CALLS_PER_MINUTE


# ---------------------------------------------------------------- what is known at 09:34
def at_open(opened: pd.DataFrame, close: pd.DataFrame, dollars: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Last close, gap and volume by session and symbol. Uses session t's open and nothing later."""
    last = close.shift(1)
    volume = dollars.rolling(60, min_periods=20).mean().shift(1)
    return {"last": last, "gap": opened / last - 1, "volume": volume}


def filings() -> pd.DataFrame:
    """Every non-routine filing of our companies since 2015, from the stored lists of the earnings study."""
    names = pd.read_parquet(FILINGS / "tickers.parquet")
    ciks = {str(c).zfill(10) for c in names["cik"]}
    rows = []
    for f in sorted((FILINGS / "evidence/submissions").glob("CIK*.gz")):
        cik = re.findall(r"\d{10}", f.name)[0]
        if cik not in ciks:
            continue
        with gzip.open(f, "rt", encoding="utf-8") as stream:
            page = json.load(stream)
        r = page.get("filings", {}).get("recent", page)
        rows += [
            (cik, form, at, items)
            for form, at, items, day in zip(
                r["form"], r["acceptanceDateTime"], r["items"], r["filingDate"], strict=True
            )
            if form not in ROUTINE and "2015-01-01" <= day <= "2026-06-22"
        ]
    out = pd.DataFrame(rows, columns=["cik", "form", "at", "items"])
    out["at"] = pd.to_datetime(out["at"], utc=True).astype("datetime64[ns, UTC]")
    return out


def tag(c: pd.DataFrame, f: pd.DataFrame, calendar: MarketCalendar, days: Sequence[date]) -> pd.DataFrame:
    """Adds `kind` ("filed", "quiet" or "") to candidates with `session` (ISO date) and `cik`.

    filed: a material 8-K accepted from the last close to 15 minutes before the open.
    quiet: no filing at all from the last session's open to this open.
    Both: the company files 8-Ks, and results are neither just out nor due.
    """
    opens = pd.DatetimeIndex([calendar.open_close(d)[0] for d in days]).tz_convert("UTC").as_unit("ns")
    closes = pd.DatetimeIndex([calendar.open_close(d)[1] for d in days]).tz_convert("UTC").as_unit("ns")
    iso = np.array([str(d) for d in days])
    place = pd.Series(range(len(iso)), index=iso)
    i = c["session"].map(place).to_numpy()
    assert (i > 0).all()
    c = c.assign(open_at=opens[i], open_before=opens[i - 1])

    eight = f[f["form"] == "8-K"]
    k = opens.searchsorted(pd.DatetimeIndex(eight["at"]), side="left")
    inside = (k > 0) & (k < len(iso))
    night, k = eight[inside], k[inside]
    at = pd.DatetimeIndex(night["at"])
    keep = (at >= closes[k - 1]) & (at <= opens[k] - BEFORE_OPEN)
    items = night.assign(session=iso[k])[keep].groupby(["cik", "session"])["items"].agg(",".join)
    c = c.join(items.rename("items"), on=["cik", "session"]).fillna({"items": ""})

    def latest(x: pd.DataFrame, name: str, lag: int = 0) -> None:
        """Time of the company's last such filing up to the open, or up to `lag` days before it."""
        nonlocal c
        right = x[["cik", "at"]].rename(columns={"at": name}).sort_values(name)
        left = c.assign(_until=c["open_at"] - pd.Timedelta(days=lag)).sort_values("_until")
        c = pd.merge_asof(left, right, left_on="_until", right_on=name, by="cik").drop(columns="_until")

    results = eight[eight["items"].str.split(",").map(lambda s: RESULTS in s)]
    latest(f, "news_at")
    latest(f[f["form"].isin(PERIODIC)], "periodic_at")
    latest(eight, "eight_at")
    latest(results, "result_at")
    latest(results, "year_ago_at", YEAR - DUE_MARGIN)
    ago = (c["open_at"] - c["result_at"]) / pd.Timedelta(days=1)
    year = (c["open_at"] - c["year_ago_at"]) / pd.Timedelta(days=1)
    due = (year <= YEAR + DUE_MARGIN) & ~(ago < SAME_REPORT)
    usable = (
        ~(ago <= RESULT_DAYS)
        & ~due
        & ((c["open_at"] - c["eight_at"]) <= pd.Timedelta(days=FILES_8K))
        & ~(c["periodic_at"] >= c["open_before"])
    )
    material = c["items"].str.split(",").map(lambda s: bool(set(s) & MATERIAL) and RESULTS not in s)
    quiet = ~(c["news_at"] >= c["open_before"])
    c["kind"] = np.select([usable & material, usable & quiet], ["filed", "quiet"], default="")
    return c.sort_values(KEY).reset_index(drop=True)


def with_cik(c: pd.DataFrame) -> pd.DataFrame:
    names = pd.read_parquet(FILINGS / "tickers.parquet").rename(columns={"ticker": "symbol"})
    names["cik"] = names["cik"].astype(str).str.zfill(10)
    x = c.merge(names[["symbol", "cik", "valid_from", "valid_to"]], on="symbol")
    since, until = x["valid_from"].astype("string").fillna("0"), x["valid_to"].astype("string").fillna("9")
    ok = (since <= x["session"]) & (until >= x["session"])
    out: pd.DataFrame = x[ok.to_numpy()].drop(columns=["valid_from", "valid_to"]).drop_duplicates(KEY)
    return out


def choose(c: pd.DataFrame) -> pd.DataFrame:
    """Events with their controls. `use` says what a row is for: "up" (rules A, C, D) or "down" (rule B)."""
    rows = []
    for t, day in c.groupby("session", sort=True):
        quiet_up = day[(day["kind"] == "quiet") & (day["excess"] >= MIN_GAP)]
        for e in day[(day["kind"] == "filed") & (day["excess"] >= MIN_GAP)].to_dict("records"):
            ratio = np.log(quiet_up["excess"] / e["excess"]).abs()
            ratio = ratio[ratio <= np.log(SIZE_RATIO)]
            own_band = ratio[quiet_up.loc[ratio.index, "band"] == e["band"]]
            near = (ratio if own_band.empty else own_band).nsmallest(CONTROLS).index
            rows.append({**e, "use": "up", "controls": ",".join(quiet_up.loc[near, "symbol"])})
        fell = day[(day["kind"] == "quiet") & day["excess"].between(-MAX_GAP, -MIN_GAP)]
        used: dict[str, int] = {}
        for e in fell.sort_values(["excess", "symbol"]).head(DROPS).to_dict("records"):
            pool_flat = day[(day["kind"] == "flat") & (day["band"] == e["band"])]["symbol"].tolist()
            n = used.get(e["band"], 0)
            used[e["band"]] = n + 1
            rows.append({**e, "use": "down", "controls": pool_flat[n] if n < len(pool_flat) else ""})
        assert day["session"].eq(t).all()
    return pd.DataFrame(rows)


def wide_bars(
    ctx: service.DataContext, symbols: list[str], days: list[date], **adjust: Any
) -> dict[str, pd.DataFrame]:
    """Open, close and dollar volume by session and symbol, read in chunks."""
    parts: dict[str, list[pd.DataFrame]] = {"open": [], "close": [], "dollars": []}
    for k in range(0, len(symbols), CHUNK):
        bars = ctx.cache.get_bars(
            symbols[k : k + CHUNK], days[0], END, Timeframe.DAY1, feed=Feed.SIP, offline=True, **adjust
        )
        bars = bars[bars["volume"] > 0]
        for name, x in (
            ("open", bars["open"]),
            ("close", bars["close"]),
            ("dollars", bars["close"] * bars["volume"]),
        ):
            w = x.unstack("symbol")
            w.index = pd.DatetimeIndex(w.index).tz_convert(NY).date
            parts[name].append(w.reindex(index=days).astype("float64"))
    return {name: pd.concat(frames, axis=1).sort_index(axis=1) for name, frames in parts.items()}


def panels(ctx: service.DataContext, symbols: list[str], days: list[date]) -> dict[str, pd.DataFrame]:
    b = wide_bars(ctx, symbols, days)
    return at_open(b["open"], b["close"], b["dollars"])


def candidates(calendar: MarketCalendar) -> pd.DataFrame:
    """Every eligible gap of 2% beyond SPY's, and a few flat stocks a session, in all bands."""
    system = load_system_config()
    warm = calendar.offset_sessions(START, -70)
    days = calendar.sessions(warm, END)
    rng, parts = np.random.default_rng(SEED), []
    for band in BANDS:
        ctx = service.bind_universe(service.open_data(system, None, offline=True), f"us_broad:{band}")
        symbols = service.resolve_symbols(ctx, f"us_broad:{band}")
        spy = panels(ctx, ["SPY"], days)["gap"]["SPY"]
        p = panels(ctx, symbols, days)
        actions = ctx.actions.read(symbols)
        ex: dict[str, set[date]] = {}
        for s, d in zip(actions["symbol"], actions["ex_date"], strict=True):
            ex.setdefault(str(s), set()).add(d)
        uni = pd.read_parquet(service.universe_path(ctx))
        for t in days:
            if t < START:
                continue
            members = [
                s
                for s in tradable_on(uni, t, calendar, ex, system.universe.corporate_action_exclusion_days)
                if s in p["gap"].columns
            ]
            x = pd.DataFrame({k: v.loc[t, members] for k, v in p.items()}).dropna()
            x = x[(x["last"] >= MIN_PRICE) & (x["volume"] >= MIN_VOLUME)]
            x["excess"] = x["gap"] - spy.loc[t]
            gaps = x[x["excess"].abs().between(MIN_GAP, HUGE_GAP)].assign(kind="")
            flat = x[x["excess"].abs() < FLAT]
            flat = flat.iloc[rng.permutation(len(flat))[:DROPS]].assign(kind="flat")
            both = pd.concat([gaps, flat]).rename_axis("symbol").reset_index()
            parts.append(both.assign(session=str(t), band=band))
        ctx.close()
    return pd.concat(parts, ignore_index=True)


def plan() -> pd.DataFrame:
    calendar = MarketCalendar()
    days = calendar.sessions(calendar.offset_sessions(START, -5), END)
    c = candidates(calendar)
    gaps = c[c["kind"] != "flat"]
    named = with_cik(gaps)
    tagged = tag(named, filings(), calendar, days)
    print(len(gaps), "gaps,", len(named), "with a known company,", tagged["kind"].value_counts().to_dict())
    e = choose(pd.concat([tagged, c[c["kind"] == "flat"]], ignore_index=True))
    e["half_spread"] = stage1.half_spreads(e["volume"].to_numpy(), e["last"].to_numpy())
    return e.drop(columns=["open_at", "open_before"])


def wanted(e: pd.DataFrame) -> dict[date, list[str]]:
    controls = e.assign(symbol=e["controls"].str.split(",")).explode("symbol")
    every = pd.concat([e[KEY], controls[KEY]])
    every = every[every["symbol"].fillna("") != ""].drop_duplicates()
    return {date.fromisoformat(str(t)): sorted(g["symbol"]) for t, g in every.groupby("session")}


def count() -> None:
    e = plan()
    up, need = e["use"] == "up", wanted(e)
    masks = {
        "A and C": up & (e["excess"] <= MAX_GAP),
        "B": ~up,
        "D (before the range rule)": up & (e["excess"] >= BIG_GAP),
    }
    for name, mask in masks.items():
        x = e[mask]
        print(name, len(x), "events on", x["session"].nunique(), "sessions; without a control",
              int((x["controls"] == "").sum()), "; median table half-spread, bps",
              round(1e4 * x["half_spread"].median(), 1))  # fmt: skip
        print("   ", x.groupby(x["session"].str[:4]).size().to_dict(), x["band"].value_counts().to_dict())
    print("items, A:", e[masks["A and C"]]["items"].value_counts().head(12).to_dict())
    print(len(need), "sessions,", sum(map(len, need.values())), "stock-mornings to download")


# ---------------------------------------------------------------- download
def fetch() -> None:
    FOLDER.mkdir(exist_ok=True)
    path = FOLDER / "plan.parquet"
    if not path.exists():
        plan().to_parquet(path, index=False)
    need = wanted(pd.read_parquet(path))
    same.wanted = lambda: need
    http = auction.client()

    def bars(t: date, symbols: list[str]) -> pd.DataFrame:
        start = pd.Timestamp(f"{t} 09:30", tz=NY).tz_convert("UTC")
        params = {
            "symbols": ",".join(symbols), "timeframe": "1Min", "feed": "sip", "adjustment": "raw",
            "start": start.strftime("%Y-%m-%dT%H:%M:%SZ"), "limit": 10_000,
            "end": (start + pd.Timedelta(minutes=3)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }  # fmt: skip
        rows = [
            {"session": str(t), "symbol": s, "t": b["t"], **{k: float(b[k]) for k in "ohlc"}}
            for page in http.pages(f"{DATA_URL}/v2/stocks/bars", params)
            for s, items in (page.get("bars") or {}).items()
            for b in items
        ]
        return pd.DataFrame(rows, columns=["session", "symbol", "t", *"ohlc"])

    same.by_month("bars", bars)
    same.fetch_quotes(http, SLOT)
    print(http.calls, "calls")


# ---------------------------------------------------------------- returns
def first_minutes(b: pd.DataFrame) -> pd.DataFrame:
    """Open and range of 09:30 to 09:33, known at 09:34."""
    g = b.sort_values("t").groupby(KEY)
    return pd.DataFrame({"first": g["o"].first(), "range": (g["h"].max() - g["l"].min()) / g["o"].first()})


def entry_prices() -> pd.DataFrame:
    """By session and symbol: midpoint and half-spread of the first valid quote from 09:35, and the range."""

    def stored(name: str) -> pd.DataFrame:
        return pd.concat([pd.read_parquet(f) for f in sorted(FOLDER.glob(f"{name}-*.parquet"))])

    q = stored(f"quotes-{SLOT}").set_index(KEY)
    mid = (q["bid"] + q["ask"]) / 2
    x = pd.DataFrame({"mid": mid, "cost_in": q["ask"] / mid - 1})
    return x.join(first_minutes(stored("bars")), how="left")


def legs(ctx: service.DataContext, symbols: list[str], days: list[date]) -> pd.DataFrame:
    """Close-to-close total returns; a vanished stock pays what the endings table says, then nothing."""
    c = wide_bars(ctx, symbols, days, adjusted=True, actions=ctx.actions)["close"]
    settled = c.ffill(limit=max(HOLD.values()))
    endings = service.load_endings(ctx)
    assert endings is not None
    for s, last, loss in zip(endings["symbol"], endings["last_session"], endings["loss"], strict=True):
        if s in c.columns and days[0] <= last < END:
            i = days.index(last)
            settled.iloc[i + 1 : i + 2 + max(HOLD.values()), settled.columns.get_loc(s)] = c.at[last, s] * (
                1 - loss
            )
    return settled / settled.shift(1) - 1


def returns(
    e: pd.DataFrame, x: pd.DataFrame, close: pd.Series, daily: pd.DataFrame, days: list[date], hold: int
) -> pd.DataFrame:
    """Adds own1..n and control1..n: from the 09:35 midpoint to the close, then close to close."""
    first = (close.reindex(x.index) / x["mid"] - 1).to_dict()
    place = {str(d): i for i, d in enumerate(days)}
    column = {s: j for j, s in enumerate(daily.columns)}
    table = daily.to_numpy()

    def path(t: str, s: str) -> np.ndarray:
        out = np.full(hold, np.nan)
        out[0] = first.get((t, s), np.nan)
        i, j = place[t], column.get(s)
        if hold > 1 and j is not None:
            later = table[i + 1 : i + hold, j]
            out[1 : 1 + len(later)] = later
        return out

    own, control = [], []
    for t, s, names in zip(e["session"], e["symbol"], e["controls"], strict=True):
        own.append(path(t, s))
        others = [path(t, n) for n in names.split(",") if n and np.isfinite(first.get((t, n), np.nan))]
        control.append(np.mean(others, axis=0) if others else np.full(hold, np.nan))
    frame = pd.DataFrame(index=e.index)
    frame[[f"own{n}" for n in range(1, hold + 1)]] = np.array(own)
    frame[[f"control{n}" for n in range(1, hold + 1)]] = np.array(control)
    return e.join(frame)


def tradable(e: pd.DataFrame, x: pd.DataFrame) -> pd.DataFrame:
    """Events that had opened by 09:34 at the price the gap was measured from, with a valid quote."""
    e = e.join(x[["cost_in", "range", "first"]], on=KEY)
    as_known = (e["first"] / (e["last"] * (1 + e["gap"])) - 1).abs() <= OPEN_TOLERANCE
    return e[as_known & e["cost_in"].notna()]


def pick(e: pd.DataFrame, rule: str, days: list[date]) -> pd.DataFrame:
    """The events a rule buys."""
    if rule == "B":
        return e[e["use"] == "down"]
    up = e[e["use"] == "up"]
    if rule == "D":
        big = up[(up["excess"] >= BIG_GAP) & (up["range"] >= MIN_RANGE)]
        return big.sort_values(["session", "excess"], ascending=[True, False]).groupby("session").head(2)
    small = up[up["excess"] <= MAX_GAP].sort_values(KEY)
    if rule == "A":
        return small
    dated = small.assign(session=[date.fromisoformat(t) for t in small["session"]])
    kept: pd.DataFrame = small.loc[stage1.fresh_only(dated, days, HOLD["C"] - 1).index]
    return kept


def series(d: pd.DataFrame, spy: pd.DataFrame, days: list[date], hold: int, slots: int) -> dict[str, Any]:
    """Daily means over open positions, and an account of `slots` equal parts (idle parts earn nothing)."""
    place = {str(t): i for i, t in enumerate(days)}
    start = d["session"].map(place).to_numpy()
    parts = []
    for n in range(1, hold + 1):
        cost = d["cost_in"].to_numpy() * (n == 1) + d["half_spread"].to_numpy() * (n == hold)
        own, control = d[f"own{n}"].to_numpy(), d[f"control{n}"].to_numpy()
        i = start + n - 1
        ok = i < len(days)
        market = np.full(len(d), np.nan)
        market[ok] = spy["day" if n == 1 else "total"].to_numpy()[i[ok]]
        parts.append(pd.DataFrame({
            "i": i, "gross": own - control, "1x": own - control - cost, "2x": own - control - 2 * cost,
            "alone": own - cost, "alone2": own - 2 * cost, "beyond_spy": own - cost - market,
        }))  # fmt: skip
    x = pd.concat(parts)
    x = x[x["i"] < len(days)]

    def dated(y: pd.DataFrame) -> pd.DataFrame:
        y.index = pd.DatetimeIndex([days[int(i)] for i in y.index])
        return y

    held = x.dropna(subset=["alone"])
    matched = dated(held.dropna(subset=["gross"]).groupby("i")[["gross", "1x", "2x"]].mean())
    alone = dated(held.groupby("i")[["alone", "alone2", "beyond_spy"]].mean())
    g = held.groupby("i")
    account = g[["alone", "alone2"]].sum().div(np.maximum(g.size(), slots), axis=0)
    first = next(i for i, t in enumerate(days) if t >= START)
    account = dated(account.reindex(range(first, len(days)), fill_value=0.0))
    return {"matched": matched, "alone": alone, "account": account.set_axis(["1x", "2x"], axis=1)}


def ruin(r: pd.Series) -> float:
    """Share of resampled years (blocks of 10 sessions) in which the account falls to half or less."""
    rng, x = np.random.default_rng(SEED), r.to_numpy()
    blocks = int(np.ceil(SESSIONS / BLOCK))
    begin = rng.integers(0, len(x) - BLOCK + 1, size=(YEARS, blocks))
    index = (begin[:, :, None] + np.arange(BLOCK)).reshape(YEARS, -1)[:, :SESSIONS]
    return float((np.cumprod(1 + x[index], axis=1).min(axis=1) <= 0.5).mean())


def describe(d: pd.DataFrame, s: dict[str, Any], hold: int) -> dict[str, float]:
    t, m, a, account = stage1.first.mean_t, s["matched"], s["alone"], s["account"]
    steps = range(1, hold + 1)
    own = np.prod([1 + d[f"own{n}"].fillna(0) for n in steps], axis=0) - 1
    return {
        "events": len(d), "days": len(m), "own_bps": 1e4 * own.mean(),
        "cost_bps": 1e4 * (d["cost_in"] + d["half_spread"]).mean(),
        "gross_day": 1e4 * m["gross"].mean(), "gross_t": t(m["gross"]),
        "net_day": 1e4 * m["1x"].mean(), "net_t": t(m["1x"]), "net2_day": 1e4 * m["2x"].mean(),
        "alone_day": 1e4 * a["alone"].mean(), "alone_t": t(a["alone"]),
        "alone2_day": 1e4 * a["alone2"].mean(), "beyond_spy": 1e4 * a["beyond_spy"].mean(),
        "account_sharpe": sharpe_ratio(account["1x"], 252),
        "account_total_pct": 100 * float(np.prod(1 + account["1x"]) - 1),
    }  # fmt: skip


def judge(rule: str, whole: dict[str, float], halves: list[dict[str, float]]) -> dict[str, bool]:
    """A, B, C are judged against their controls; D as an account would feel it, alone."""
    main, twice = ("alone", "alone2_day") if rule == "D" else ("net", "net2_day")
    return {
        f"{rule}_1_net_t": bool(whole[f"{main}_day"] > 0 and whole[f"{main}_t"] >= MIN_T),
        f"{rule}_2_net_2x": bool(whole[twice] > 0),
        f"{rule}_3_both_halves": all(h[f"{main}_day"] > 0 for h in halves),
        f"{rule}_4_beats_spy": bool(whole["beyond_spy"] > 0),
    }


def spy_returns(ctx: service.DataContext, days: list[date], close: pd.Series) -> pd.DataFrame:
    """SPY from 09:35 to the close (`day`) and from close to close with dividends (`total`)."""
    m = ctx.cache.get_bars(["SPY"], days[0], END, Timeframe.MIN1, feed=Feed.SIP, offline=True)
    local = pd.DatetimeIndex(m.index.get_level_values(0)).tz_convert(NY)
    at = m["open"].to_numpy()[local.strftime("%H:%M") == "09:35"]
    price = pd.Series(at, index=local[local.strftime("%H:%M") == "09:35"].strftime("%Y-%m-%d"))
    iso = [str(d) for d in days]
    day = pd.Series([close.get((t, "SPY"), np.nan) for t in iso], index=iso) / price.reindex(iso) - 1
    total = legs(ctx, ["SPY"], days)["SPY"].to_numpy()
    return pd.DataFrame({"day": day.to_numpy(), "total": total}, index=days)


def closes(e: pd.DataFrame) -> pd.Series:
    """Official closing prices of the sessions and stocks we need, by (session, symbol)."""
    need = {(str(t), s) for t, names in wanted(e).items() for s in [*names, "SPY"]}
    parts = []
    for f in sorted(Path("data/official_closes").glob("*.parquet")):
        o = pd.read_parquet(f, columns=["session", "symbol", "price"])
        o["session"] = o["session"].astype(str)
        o = o.drop_duplicates(KEY)
        parts.append(o[[k in need for k in zip(o["session"], o["symbol"], strict=True)]])
    return pd.concat(parts).set_index(KEY)["price"]


def study(run_id: str) -> None:
    calendar, system = MarketCalendar(), load_system_config()
    days = calendar.sessions(START, END)
    planned, x = pd.read_parquet(FOLDER / "plan.parquet"), entry_prices()
    price = closes(planned)
    tables, spy = [], pd.DataFrame()
    for band in BANDS:
        ctx = service.bind_universe(service.open_data(system, None, offline=True), f"us_broad:{band}")
        if spy.empty:
            spy = spy_returns(ctx, days, price)
        e = planned[planned["band"] == band]
        names = sorted({s for group in wanted(e).values() for s in group})
        daily = legs(ctx, names, days)
        # a stock without an official close that day: its daily bar's close
        raw = wide_bars(ctx, names, days)["close"].stack()
        raw.index = pd.MultiIndex.from_arrays(
            [raw.index.get_level_values(0).astype(str), raw.index.get_level_values(1)], names=KEY
        )
        backup = raw.reindex(x.index)
        final = price.reindex(x.index).fillna(backup)
        tables.append(returns(tradable(e, x), x, final, daily, days, max(HOLD.values())))
        ctx.close()
    e = pd.concat(tables, ignore_index=True)
    rows: dict[str, dict[str, float]] = {}
    checks: dict[str, bool] = {}
    done: dict[str, dict[str, Any]] = {}
    frames: dict[str, pd.DataFrame] = {}
    for rule, hold in HOLD.items():
        d = pick(e, rule, days)
        halves = [d[d["session"] < HALF], d[d["session"] >= HALF]]
        done[rule] = series(d, spy, days, hold, SLOTS[rule])
        rows[rule] = describe(d, done[rule], hold)
        for name, part in zip(("2016-2020", "2021-2026"), halves, strict=True):
            rows[f"{rule} {name}"] = describe(part, series(part, spy, days, hold, SLOTS[rule]), hold)
        checks |= judge(rule, rows[rule], [rows[f"{rule} 2016-2020"], rows[f"{rule} 2021-2026"]])
        frames[f"events_{rule}"] = d
    risky = done["D"]["account"]
    extra = {
        "no_trade": len(planned) - len(e),
        "D_worst_day": float(risky["1x"].min()), "D_max_drawdown": max_drawdown((1 + risky["1x"]).cumprod()),
        "D_final_dollars_1x": ACCOUNT * float(np.prod(1 + risky["1x"])),
        "D_final_dollars_2x": ACCOUNT * float(np.prod(1 + risky["2x"])),
        "D_half_lost_1x": ruin(risky["1x"]), "D_half_lost_2x": ruin(risky["2x"]),
        "spy_sharpe": sharpe_ratio(spy["total"].fillna(0), 252),
    }  # fmt: skip
    config = {
        "journal": "2026-12-22-filing-gaps", "material": sorted(MATERIAL), "gap": [MIN_GAP, MAX_GAP],
        "big_gap": [BIG_GAP, HUGE_GAP, MIN_RANGE], "min_volume": MIN_VOLUME, "min_price": MIN_PRICE,
        "hold": HOLD, "slots": SLOTS, "controls": CONTROLS, "size_ratio": SIZE_RATIO, "drops": DROPS,
        "entry": SLOT, "min_t": MIN_T, "seed": SEED,
    }  # fmt: skip
    others = {
        "filing_gaps_B": done["B"]["matched"]["1x"], "filing_gaps_C": done["C"]["matched"]["1x"],
        "filing_gaps_D": risky["1x"],
    }  # fmt: skip
    main = done["A"]["matched"]
    stage1.first.register("filing_gaps_A", "event_study:filing_gaps", config, {"rows": rows, **extra}, checks,
                          main, others, frames, main, run_id=run_id)  # fmt: skip
    print(pd.DataFrame(rows).T.round(2).to_string())
    print(extra)
    for rule in HOLD:
        ok = all(v for k, v in checks.items() if k.startswith(rule))
        print(
            rule, "candidate" if ok else "falsified", {k: v for k, v in checks.items() if k.startswith(rule)}
        )


# ---------------------------------------------------------------- check
def check_times() -> None:
    calendar = MarketCalendar()
    days = calendar.sessions(date(2023, 1, 3), date(2024, 12, 31))

    def kind(session: str, *extra: tuple[str, str, str], form: str = "8-K") -> str:
        """Kind of a gap when the company filed an old 8-K and `extra` (New York time, items)."""
        rows = [("1", "8-K", pd.Timestamp(session, tz=NY) - pd.Timedelta(days=100), "5.02")]
        rows += [("1", form if f == "" else f, pd.Timestamp(at, tz=NY), items) for at, items, f in extra]
        f = pd.DataFrame(rows, columns=["cik", "form", "at", "items"])
        f["at"] = pd.to_datetime(f["at"], utc=True).astype("datetime64[ns, UTC]")
        c = pd.DataFrame({"session": [session], "symbol": ["X"], "cik": ["1"]})
        return str(tag(c, f, calendar, days)["kind"].iloc[0])

    def one(session: str, at: str, items: str = "8.01,9.01", form: str = "8-K") -> str:
        return kind(session, (at, items, form))

    assert kind("2024-01-03") == "quiet"
    # around midnight: 19:30 in New York is already the next day in UTC
    assert one("2024-01-03", "2024-01-02 19:30") == "filed"
    assert one("2024-01-04", "2024-01-02 19:30") == "quiet"  # not carried to the session after
    assert one("2024-01-03", "2024-01-02 16:00") == "filed"  # at the close
    assert one("2024-01-03", "2024-01-02 15:59:59") == ""  # during the last session: neither group
    assert one("2024-01-03", "2024-01-03 09:15") == "filed"
    assert one("2024-01-03", "2024-01-03 09:15:01") == ""  # too close to the open: neither
    assert one("2024-01-03", "2024-01-03 09:30:01") == "quiet"  # later than the open: not known, not used
    # the clocks change on Sunday 2024-03-10: 09:15 is 14:15 UTC on Friday and 13:15 on Monday
    assert one("2024-03-08", "2024-03-08 09:15") == "filed"
    assert one("2024-03-11", "2024-03-11 09:15") == "filed"
    assert one("2024-03-11", "2024-03-11 09:20") == ""
    assert one("2024-03-11", "2024-03-08 16:05") == "filed"  # over the weekend
    assert one("2024-11-04", "2024-11-04 09:15") == "filed"  # and back
    assert one("2024-11-04", "2024-11-04 09:16") == ""
    # Independence Day: Wednesday closes at 13:00, Thursday is a holiday
    assert one("2024-07-05", "2024-07-03 13:05") == "filed"
    assert one("2024-07-05", "2024-07-03 12:55") == ""
    assert one("2024-07-05", "2024-07-04 12:00") == "filed"
    # what is filed
    assert one("2024-01-03", "2024-01-02 17:00", "5.02") == ""  # not material by our list, but not quiet
    assert one("2024-01-03", "2024-01-02 17:00", "2.02,8.01") == ""
    assert one("2024-01-03", "2024-01-02 17:00", "", "10-Q") == ""
    both = [("2024-01-02 17:00", "8.01", "8-K"), ("2024-01-02 17:10", "", "10-Q")]
    assert kind("2024-01-03", *both) == ""
    both = [("2024-01-02 17:00", "8.01", "8-K"), ("2024-01-02 17:10", "2.02", "8-K")]
    assert kind("2024-01-03", *both) == ""
    # results due: last year's report 364 days ago, none in the last 45 days
    assert one("2024-05-01", "2023-05-03 08:00", "2.02") == ""
    assert one("2024-05-01", "2023-05-20 08:00", "2.02") == "quiet"
    assert one("2024-05-01", "2023-04-10 08:00", "2.02") == "quiet"
    early = [("2023-05-03 08:00", "2.02", "8-K"), ("2024-04-20 08:00", "2.02", "8-K")]
    assert kind("2024-05-01", *early) == "quiet"  # already reported
    assert kind("2024-04-22", *early[1:]) == ""  # just reported


def check_signals() -> None:
    days = [d.date() for d in pd.bdate_range("2020-01-01", periods=40)]
    rng = np.random.default_rng(1)
    close = pd.DataFrame(rng.uniform(20, 40, (40, 3)), days, ["A", "B", "C"])
    opened, dollars = close * 1.01, close * 1e6
    opened.iloc[30] = close.iloc[29] * 1.05
    full = at_open(opened, close, dollars)
    assert np.allclose(full["gap"].iloc[30], 0.05)
    assert np.allclose(full["volume"].iloc[30], dollars.iloc[:30].mean())
    # truncation: whatever comes after the open of session 30 changes nothing up to it
    o, c, v = opened.copy(), close.copy(), dollars.copy()
    o.iloc[31:], c.iloc[30:], v.iloc[30:] = 999.0, 1.0, 9e12
    cut = at_open(o, c, v)
    for k, frame in full.items():
        pd.testing.assert_frame_equal(frame.iloc[:31], cut[k].iloc[:31])

    base = {"session": "2020-02-03", "band": "mid", "last": 20.0, "volume": 1e8}
    rows = [("E", "filed", 0.04), ("Q1", "quiet", 0.05), ("Q2", "quiet", 0.03), ("Q3", "quiet", 0.07),
            ("Q4", "quiet", 0.041), ("Q5", "quiet", 0.039), ("D1", "quiet", -0.03), ("D2", "quiet", -0.05),
            ("D3", "quiet", -0.20), ("D4", "", -0.06), ("F1", "flat", 0.0),
            ("F2", "flat", 0.001)]  # fmt: skip
    day = pd.DataFrame([{**base, "symbol": s, "kind": k, "excess": x} for s, k, x in rows])
    e = choose(day).set_index("symbol")
    assert list(e.index) == ["E", "D2", "D1"]
    assert e.loc["E", "controls"] == "Q4,Q5,Q1"  # nearest in size; 7% is more than 1.5 times 4%
    assert e.loc["D2", "controls"] == "F1"
    assert e.loc["D1", "controls"] == "F2"
    other = day.assign(band=["mid" if k == "filed" else "small" for k in day["kind"]])
    assert choose(other)["controls"].iloc[0] == "Q4,Q5,Q1"  # none in its band: any band
    need = wanted(e.reset_index())
    assert need == {date(2020, 2, 3): ["D1", "D2", "E", "F1", "F2", "Q1", "Q4", "Q5"]}


def check_returns() -> None:
    calendar = MarketCalendar()
    days = calendar.sessions(START, END)[:12]
    iso = [str(d) for d in days]
    e = pd.DataFrame({"session": [iso[0], iso[0], iso[2]], "symbol": ["X", "Y", "X"],
                      "controls": ["K,L", "", "K"], "half_spread": 0.001,
                      "last": 10.0, "gap": 0.1, "excess": 0.1, "use": "up"})  # fmt: skip
    b = pd.DataFrame({"session": iso[0], "symbol": "X", "t": ["2", "1"], "o": [11.2, 11.0], "h": [11.3, 11.1],
                      "l": [11.1, 10.9], "c": 11.0})  # fmt: skip
    minutes = first_minutes(b)
    assert np.isclose(minutes["first"].iloc[0], 11.0)
    assert np.isclose(minutes["range"].iloc[0], 0.4 / 11)
    keys = pd.MultiIndex.from_tuples(
        [(iso[0], "X"), (iso[0], "Y"), (iso[2], "X"), (iso[0], "K"), (iso[0], "L"), (iso[2], "K")], names=KEY
    )
    x = pd.DataFrame({"mid": 100.0, "cost_in": 0.002, "first": 11.0, "range": 0.02}, index=keys)
    x.loc[(iso[0], "Y"), "first"] = 11.5  # opened later or elsewhere: the gap was not known
    assert tradable(e, x)["session"].tolist() == [iso[0], iso[2]]
    x["first"] = 11.0
    close = pd.Series([102.0, 101.0, 100.0, 101.0, 99.0, 98.0], index=keys)
    daily = pd.DataFrame(0.01, days, ["X", "Y", "K", "L"])
    daily["K"] = daily["L"] = 0.0
    d = returns(tradable(e, x), x, close, daily, days, 5)
    assert np.allclose(d["own1"], [0.02, 0.01, 0.0])
    assert np.allclose(d["control1"].dropna(), [0.0, -0.02])
    assert np.allclose(d["own5"], 0.01)
    spy = pd.DataFrame({"day": 0.003, "total": 0.001}, index=days)
    s = series(d, spy, days, 1, 5)
    # first session: X alone has a control, +2% less 0.3%; the account holds X and Y in two of five parts
    assert np.allclose(s["matched"]["1x"], [0.017, 0.017])
    assert np.allclose(s["matched"]["2x"], [0.014, 0.014])
    assert np.allclose(s["alone"]["alone"], [(0.017 + 0.007) / 2, -0.003])
    assert np.allclose(s["alone"]["beyond_spy"], [0.012 - 0.003, -0.006])
    assert np.allclose(s["account"]["1x"].iloc[:4], [0.024 / 5, 0.0, -0.003 / 5, 0.0])
    week = pick(d, "C", days)
    assert week["session"].tolist() == [iso[0], iso[0]]  # X is still held on the third session
    s = series(week, spy, days, 5, 10)
    assert np.allclose(s["matched"]["1x"], [0.02 - 0.002, 0.01, 0.01, 0.01, 0.01 - 0.001])
    assert np.allclose(s["account"]["1x"].iloc[:6], [0.026 / 10, 0.002, 0.002, 0.002, 0.018 / 10, 0.0])
    sizes = ((0.1, 0.02), (0.3, 0.002), (0.09, 0.02), (0.2, 0.03), (0.05, 0.03))
    three = pd.concat([d.iloc[[0]].assign(excess=g, range=r) for g, r in sizes])
    assert pick(three, "D", days)["excess"].tolist() == [0.2, 0.1]
    assert ruin(pd.Series(np.zeros(50))) == 0.0
    assert ruin(pd.Series(np.full(50, -0.01))) == 1.0
    good = {"net_day": 1.0, "net_t": 2.6, "net2_day": 1.0, "beyond_spy": 1.0, "alone_day": -1.0,
            "alone_t": -1.0, "alone2_day": -2.0}  # fmt: skip
    assert all(judge("A", good, [good, good]).values())
    assert not all(judge("A", {**good, "net_t": 2.4}, [good, good]).values())
    assert not any(judge("D", {**good, "beyond_spy": -1.0}, [good, good]).values())


def main() -> None:
    if research_cutoff(date.today(), 6) < END:
        raise SystemExit("END is past the research cutoff")
    commands: dict[str, Callable[[], None]] = {"count": count, "fetch": fetch}
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "check":
        check_times()
        check_signals()
        check_returns()
        print("ok")
    elif command in commands:
        commands[command]()
    elif command == "study":
        if date.today() < date(2027, 1, 1):  # earlier, its unseen data couldn't earn a research pass
            raise SystemExit("on hold until 2027-01-01 (entry, HOLD)")
        study(sys.argv[2] if len(sys.argv) > 2 else "")
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
