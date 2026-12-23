"""Insider purchases at real quotes, only events already seen (journal 2026-12-22-insider-real-costs).

Run with the main checkout as the working directory (it holds `data/`, `experiments/` and the keys):

    python <this script> check      # the calculations on made-up data; reads nothing real
    python <this script> coverage   # how many events have their quotes; no prices, no returns
    python <this script> fetch      # quotes five minutes before the close, seen events only, resumable
    python <this script> study      # registered, once: the main question and three information rows

Two groups are out of reach: the 1,692 events of the second sample, kept for the main test in January, and the
843 events of the main sample that the first study never measured from open to close (`first_look`).
The list of allowed events is fixed by its hash (EVENTS_HASH), and every step
stops at any other event (`refuse_others`).
The rules are the constants below, part of the pre-registration.
"""

import hashlib
import importlib.util
import math
import subprocess
import sys
import tempfile
from datetime import date
from itertools import islice
from pathlib import Path
from types import ModuleType
from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import t as student_t

from walkforward.config import StudyBudgetConfig, load_system_config
from walkforward.data import service
from walkforward.data.bars import NY
from walkforward.data.calendar import MarketCalendar
from walkforward.research.deflated_sharpe import gain_test, without_exposure
from walkforward.research.runner import bill_returns, bond_returns
from walkforward.research.splits import research_cutoff

ENTRY = "2026-12-22-insider-real-costs"
START, END = date(2016, 5, 2), date(2026, 6, 18)
INSIDERS = Path("data/insiders")
FOLDER = INSIDERS / "same_day"  # plans, opening quotes and auctions of the study on hold
OWN = INSIDERS / "real_costs"  # what this script fetches and writes
SPY = Path("data/bars/sip/1Min/symbol=SPY")
KEY = ["session", "symbol"]

BANDS = ["mid", "small"]
MIN_VALUE, MIN_VOLUME = 100_000.0, 50e6
PLANNED = 3_943  # the whole main sample as counted before; any other number means that the plan has changed
HELD = 5  # sessions for which the first study held a company, and skipped its next events
EVENTS, JANUARY = 3_100, 1_692  # events seen from open to close; not measured, for the main test in January
CLOSED = 843  # neither: partly seen in other forms, a secondary figure in January
EVENTS_HASH = (
    "c4857e7f44b120a3c1fee28c0e4d24cd9262eff4df66585e1bb918549445a700"  # of the list of allowed events
)

SLOTS = ["0931", "0935", "0945"]
BEFORE_CLOSE = pd.Timedelta(minutes=5)
MAX_SPREAD = 0.05
ODD_PRICE = (0.5, 2.0)  # an ask outside this multiple of the last close is a data error: no trade
NO_QUOTE, NO_CLOSE = (
    0.025,
    0.10,
)  # lost when selling without a quote: off the official close, off the price paid
# on sales: share of the proceeds (highest SEC rate found for 2019 to 2026), dollars a share (unconfirmed)
SEC_FEE, TAF = 27.80e-6, 0.000195
MIN_COVERAGE = 0.95

ACCOUNT, PARTS = 1_000.0, 5
POINTS = 10
MIN_NET = 17.1e-4


def load(name: str, file: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(file))
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------- the events, and nothing but them
ALLOWED: set[tuple[str, str]] = set()  # (session, symbol); empty, so nothing is allowed, until `main_events`


def refuse_others(e: pd.DataFrame) -> pd.DataFrame:
    """Stops unless every row is an event that was already seen from open to close."""
    others = sum(k not in ALLOWED for k in zip(e["session"], e["symbol"], strict=True))
    if others:
        raise SystemExit(f"refused: {others} events are not of the sample already seen")
    if e.duplicated(KEY).any():
        raise SystemExit("refused: an event is there twice")
    return e


def read_plan(folder: Path) -> pd.DataFrame:
    """The whole main sample. The large band's plan isn't opened, smaller purchases aren't read."""
    only = [("value", ">=", MIN_VALUE), ("volume", ">=", MIN_VOLUME)]
    columns = [*KEY, "band", "value", "volume", "last"]
    parts = [pd.read_parquet(folder / f"plan-{b}.parquet", columns=columns, filters=only) for b in BANDS]
    e = pd.concat(parts, ignore_index=True)
    e["session"] = e["session"].astype(str)
    return e.sort_values(KEY).reset_index(drop=True)


def first_look(e: pd.DataFrame, kept: pd.DataFrame, late: pd.DataFrame, days: list[str]) -> pd.Series:
    """Would the first study's open-to-close look have taken the event, going by dates alone? `kept`: the
    events it held; `late`: those with a purchase filed too late to be known before the open. Not if the
    company had a kept event in the same band in the five sessions before, if a filing was late, or in the
    last six sessions.
    The first study also left out stocks that closed below $10 that day. That depends on the outcome, so it
    decides nothing here: such events stay on the side where their dates put them."""
    where = {d: i for i, d in enumerate(days)}
    held: dict[tuple[str, str], list[int]] = {}  # by band, because the first study ran each band alone
    for b, s, d in zip(kept["band"], kept["symbol"], kept["session"], strict=True):
        held.setdefault((b, s), []).append(where[d])
    others = set(zip(late["session"], late["symbol"], strict=True))
    out = []
    for b, d, s in zip(e["band"], e["session"], e["symbol"], strict=True):
        i = where[d]
        again = any(0 < i - j <= HELD for j in held.get((b, s), []))
        out.append(not again and (d, s) not in others and i + 1 + HELD < len(days))
    return pd.Series(out, index=e.index, dtype=bool)


def list_hash(e: pd.DataFrame) -> str:
    """Of the events and of what decides the account and the checks: band, dollar value, last close."""
    columns = [e[c] for c in (*KEY, "band", "value", "last")]
    rows = [f"{d} {s} {b} {v:.2f} {p:.4f}" for d, s, b, v, p in zip(*columns, strict=True)]
    return hashlib.sha256("\n".join(sorted(rows)).encode()).hexdigest()


def main_events() -> pd.DataFrame:
    """The events already seen from open to close. From now on every step accepts these and no others."""
    e, calendar = read_plan(FOLDER), MarketCalendar()
    if len(e) != PLANNED:
        raise SystemExit(f"{len(e)} events in the plan, {PLANNED} expected")
    # only dates are read from the first study's files, not the returns stored next to them
    parts = [pd.read_parquet(INSIDERS / f"paths_{b}.parquet", columns=[*KEY, "band", "fresh"]) for b in BANDS]
    kept = pd.concat(parts)
    kept = kept[kept["fresh"]].astype({"session": str})
    held = load("same_day", "2026-12-22-insider-same-day.py")
    p = held.stage1.purchases(calendar)
    late = p[~held.early(p, calendar)][KEY].drop_duplicates().astype({"session": str})
    e = e[first_look(e, kept, late, [str(d) for d in calendar.sessions(START, END)])].reset_index(drop=True)
    if (len(e), list_hash(e)) != (EVENTS, EVENTS_HASH):
        raise SystemExit(f"refused: {len(e)} events with hash {list_hash(e)}, not the list fixed here")
    ALLOWED.update(zip(e["session"], e["symbol"], strict=True))
    return refuse_others(e)


def stored(e: pd.DataFrame, name: str, folder: Path) -> pd.DataFrame:
    """The rows of the monthly files `name` that belong to the events `e`; all others are dropped here."""
    refuse_others(e)
    keys = e[KEY]
    files = [folder / f"{name}-{m}.parquet" for m in sorted(set(keys["session"].str[:7]))]
    parts = [pd.read_parquet(f).merge(keys, on=KEY) for f in files if f.exists()]
    parts = [p for p in parts if len(p)]
    return pd.concat(parts, ignore_index=True) if parts else keys.iloc[:0]


def official(a: pd.DataFrame, kind: str) -> pd.DataFrame:
    """The listing exchange's opening ("o") or closing ("c") print, by event. As `official` in
    2026-12-22-opening-auction-collect, for rows that are already chosen."""
    a = a.assign(time=pd.to_datetime(a["time"], utc=True, format="ISO8601"))
    a = a[a["time"].dt.tz_convert(NY).dt.hour >= 9]  # a few records are stamped midnight
    a["exchange"] = a["exchange"].replace("T", "Q")
    sizes = a.groupby([*KEY, "exchange", "kind"])["size"].max().groupby([*KEY, "exchange"]).sum()
    listing = sizes.reset_index().sort_values("size").drop_duplicates(KEY, keep="last")
    a = a.merge(listing[[*KEY, "exchange"]], on=[*KEY, "exchange"])
    trade, price = ("O", "Q") if kind == "o" else ("6", "M")
    a = a[(a["kind"] == kind) & a["condition"].isin([trade, price])]
    a = a.assign(second=a["condition"] == price).sort_values(["second", "size"], ascending=[True, False])
    return a.drop_duplicates(KEY)[[*KEY, "price", "time"]]


def with_prices(e: pd.DataFrame, folder: Path = FOLDER, own: Path = OWN) -> pd.DataFrame:
    """The events with their opening time, quotes at each slot and before the close, and official close."""
    a = stored(e, "auctions", folder)
    out = e.merge(
        official(a, "o").rename(columns={"time": "opened"}).drop(columns="price"), how="left", on=KEY
    )
    out = out.merge(
        official(a, "c").rename(columns={"price": "close"}).drop(columns="time"), how="left", on=KEY
    )
    for slot in [*SLOTS, "close"]:
        q = stored(e, f"quotes-{slot}", own if slot == "close" else folder)
        q = q.assign(t=pd.to_datetime(q["t"], utc=True, format="ISO8601"))
        out = out.merge(q.rename(columns={k: f"{k}_{slot}" for k in ("t", "bid", "ask")}), how="left", on=KEY)
    return refuse_others(out)


# ---------------------------------------------------------------- trades
def close_look(calendar: MarketCalendar, session: str) -> pd.Timestamp:
    """When to start looking for the price to sell at: 15:55 New York time, 12:55 on half-days."""
    return pd.Timestamp(calendar.open_close(date.fromisoformat(session))[1]).tz_convert("UTC") - BEFORE_CLOSE


def trades(x: pd.DataFrame, slot: str, spy: pd.Series, calendar: MarketCalendar) -> pd.DataFrame:
    """Each event bought at the ask of `slot` and sold at the bid before the close; NaN without a trade.
    `spy`: opening prices of SPY's minute bars, by the bar's start."""
    refuse_others(x)
    bid, ask = x[f"bid_{slot}"], x[f"ask_{slot}"]
    start = pd.DatetimeIndex([pd.Timestamp(f"{s} {slot[:2]}:{slot[2:]}", tz=NY) for s in x["session"]])
    leave = pd.DatetimeIndex([close_look(calendar, s) for s in x["session"]])
    spy_in = spy.reindex(start.tz_convert("UTC")).to_numpy()  # no bar: the whole market was halted
    spy_out = spy.reindex(leave).to_numpy()
    why = pd.Series("", index=x.index)
    why[~(ask / x["last"]).between(*ODD_PRICE)] = "odd price"
    why[~np.isfinite(spy_in)] = "market halted"
    why[~(x["opened"] <= x[f"t_{slot}"])] = "not open yet"
    why[ask.isna()] = "no valid quote"
    ok = why == ""
    half_in, half_out = (ask - bid) / 2, (x["ask_close"] - x["bid_close"]) / 2
    middle_in, middle_out = (ask + bid) / 2, (x["ask_close"] + x["bid_close"]) / 2
    how = np.select([x["bid_close"].notna(), x["close"].notna()], ["quote", "official close"], "nothing")
    # what a share brought, without costs and with single and double ones
    free = middle_out.fillna(x["close"]).fillna(ask * (1 - NO_CLOSE))
    once = (middle_out - half_out).fillna(x["close"] * (1 - NO_QUOTE)).fillna(ask * (1 - NO_CLOSE))
    twice = (
        (middle_out - 2 * half_out).fillna(x["close"] * (1 - 2 * NO_QUOTE)).fillna(ask * (1 - 2 * NO_CLOSE))
    )
    out = x[[*KEY, "band", "value", "volume"]].assign(why=why, sold=np.where(ok, how, ""), buy=ask, sell=once)
    out["gross"] = free / middle_in - 1
    out["1x"] = (once * (1 - SEC_FEE) - TAF) / ask - 1
    out["2x"] = (twice * (1 - 2 * SEC_FEE) - 2 * TAF) / (ask + half_in) - 1
    out["spy"] = spy_out / spy_in - 1
    out["over_spy"] = out["1x"] - out["spy"]
    numbers = ["buy", "sell", "gross", "1x", "2x", "spy", "over_spy"]
    out[numbers] = out[numbers].where(ok)
    return out


def cents_up(dollars: pd.Series) -> pd.Series:
    return np.ceil((dollars * 100).round(6)) / 100


def account(t: pd.DataFrame, days: list[date]) -> pd.DataFrame:
    """Daily returns of $1,000 in five equal parts, for every session (0 when idle). More than five events:
    the largest purchases. The choice is made before the open, so a part whose trade fails stays idle."""
    refuse_others(t)
    chosen = t.sort_values(["session", "value", "symbol"], ascending=[True, False, True])
    chosen = chosen[chosen.groupby("session").cumcount() < PARTS]
    part = ACCOUNT / PARTS
    shares = np.floor(part / chosen["buy"])
    fees = cents_up(SEC_FEE * shares * chosen["sell"]) + cents_up(TAF * shares)
    each = pd.DataFrame({
        "1x": chosen["1x"] / PARTS, "2x": chosen["2x"] / PARTS,
        "whole": (shares * (chosen["sell"] - chosen["buy"]) - fees) / ACCOUNT,
        "invested": shares * chosen["buy"] / ACCOUNT,
    }).fillna(0.0)  # fmt: skip
    daily = each.groupby(chosen["session"]).sum().reindex([str(d) for d in days], fill_value=0.0)
    daily.index = pd.DatetimeIndex(daily.index)
    return daily


# ---------------------------------------------------------------- the kill rule
def needed_t(sessions: int, rules: StudyBudgetConfig) -> float:
    """The t (already divided by the error factor) that this sample must reach so that a second one with the
    same gain and noise an event, but fewer events, has an even chance to pass at 10 points."""
    line = float(student_t.isf(POINTS * rules.point_probability, sessions - 1))
    return line / math.sqrt(JANUARY / EVENTS)


def worse_t(gain: pd.Series, factors: pd.DataFrame, events: int, rules: StudyBudgetConfig) -> float:
    """The registry's test of a gain over cash (SPEC 7.2): with and without its exposure to stocks and long
    bonds, the worse one. Interest on idle cash is in the account and in the benchmark, so it cancels."""
    g = gain.to_numpy(float)
    f = [factors[c].reindex(gain.index).to_numpy(float) for c in ("market", "bonds")]
    if not np.isfinite(f).all():
        raise SystemExit("SPY's or the bond fund's daily returns are missing")
    how = {"lags": rules.lags, "full_events": rules.full_events, "error_factor": rules.error_factor}
    return min(gain_test(v, events, **how).t for v in (g, without_exposure(g, *f)))


def describe(
    t: pd.DataFrame, d: pd.DataFrame, factors: pd.DataFrame, rules: StudyBudgetConfig
) -> dict[str, float]:
    done = t.dropna(subset=["1x"])
    alone, beyond = 1e4 * done["1x"].mean(), 1e4 * done["over_spy"].mean()
    return {
        "events": len(t), "trades": len(done), "gross_bps": 1e4 * done["gross"].mean(),
        "cost_bps": 1e4 * (done["gross"] - done["1x"]).mean(), "net_bps": alone, "over_spy_bps": beyond,
        "deciding_bps": min(alone, beyond), "median_bps": 1e4 * done["1x"].median(),
        "net2_bps": 1e4 * done["2x"].mean(), "noise_bps": 1e4 * done["over_spy"].std(),
        "t": worse_t(d["1x"], factors, len(done), rules), "account_year_pct": 252e2 * d["1x"].mean(),
        "account2_year_pct": 252e2 * d["2x"].mean(), "worst_day_pct": 100 * d["1x"].min(),
    }  # fmt: skip


def judge(row: dict[str, float], sessions: int, rules: StudyBudgetConfig) -> dict[str, bool]:
    return {
        "1_mean_net": row["deciding_bps"] >= 1e4 * MIN_NET,
        "2_t_for_january": row["t"] >= needed_t(sessions, rules),
        "cost_stress": row["net2_bps"] > 0 and row["account2_year_pct"] > 0,
    }


# ---------------------------------------------------------------- data
def spy_minutes() -> pd.Series:
    """SPY's minute opens by bar start, straight from the bar files."""
    months = [str(m) for m in pd.period_range(START, END, freq="M")]
    b = pd.concat([pd.read_parquet(SPY / f"{m}.parquet", columns=["open"]) for m in months])
    b = b.droplevel("symbol").sort_index()
    return b.loc[b.index < pd.Timestamp(END, tz=NY) + pd.Timedelta(days=1), "open"]


def daily_factors(rules: StudyBudgetConfig) -> pd.DataFrame:
    """What SPY and the bond fund earned beyond T-bills on each session, with distributions: the project's
    own functions, as in a main test. They refuse if a bar, a distribution or a yield is missing."""
    ctx = service.open_data(load_system_config(), None, offline=True)
    try:
        bills = bill_returns(rules, ctx.calendar, START, END)
        spy = bond_returns(ctx, rules.model_copy(update={"bonds": rules.market}), START, END)
        out = pd.DataFrame({"market": spy - bills, "bonds": bond_returns(ctx, rules, START, END) - bills})
    finally:
        ctx.close()
    out.index = pd.DatetimeIndex(out.index)
    return out


def coverage(e: pd.DataFrame, folder: Path = FOLDER, own: Path = OWN) -> pd.DataFrame:
    """How much is there: files and events only, never a price."""
    refuse_others(e)
    months = e["session"].str[:7]
    rows = {}
    for name, place in [
        ("auctions", folder),
        *((f"quotes-{s}", folder) for s in SLOTS),
        ("quotes-close", own),
    ]:
        there = {m for m in set(months) if (place / f"{name}-{m}.parquet").exists()}
        found = len(stored(e, name, place)[KEY].drop_duplicates())
        rows[name] = {"months": len(there), "of": months.nunique(), "events_found": found,
                      "no_valid_quote": int(months.isin(there).sum()) - found,
                      "not_downloaded": int((~months.isin(there)).sum()),
                      "share": found / len(e)}  # fmt: skip
    return pd.DataFrame(rows).T


def enough(c: pd.DataFrame) -> bool:
    return bool((c["months"] == c["of"]).all() and (c["share"] >= MIN_COVERAGE).all())


def valid(q: dict[str, Any]) -> bool:
    """Not empty, locked or crossed, and a spread below 5%."""
    bid, ask = float(q["bp"]), float(q["ap"])
    return bid > 0 and ask > bid and (ask - bid) / ((ask + bid) / 2) < MAX_SPREAD


def closing_quotes(http: Any, url: str, e: pd.DataFrame, start: pd.Timestamp) -> pd.DataFrame:
    """First valid quote of each stock: two seconds for all together, then one by one until the close."""
    refuse_others(e)
    (session,), symbols = e["session"].unique(), sorted(e["symbol"])
    found: dict[str, dict[str, Any]] = {}

    def look(names: list[str], length: pd.Timedelta, pages: int | None) -> None:
        params = {"start": start.strftime("%Y-%m-%dT%H:%M:%SZ"), "symbols": ",".join(names), "feed": "sip",
                  "end": (start + length).strftime("%Y-%m-%dT%H:%M:%SZ"), "sort": "asc",
                  "limit": 10_000}  # fmt: skip
        for page in islice(http.pages(f"{url}/v2/stocks/quotes", params), pages):
            for s, items in (page.get("quotes") or {}).items():
                if s not in found and (q := next(filter(valid, items), None)):
                    found[s] = q
            if len(found.keys() & set(names)) == len(names):
                return

    look(symbols, pd.Timedelta(seconds=2), None)
    for s in symbols:
        if s not in found:
            look([s], BEFORE_CLOSE - pd.Timedelta(seconds=1), 10)
    rows = [{"session": session, "symbol": s, "t": q["t"], "bid": float(q["bp"]), "ask": float(q["ap"])}
            for s, q in found.items()]  # fmt: skip
    return pd.DataFrame(rows, columns=[*KEY, "t", "bid", "ask"])


def fetch() -> None:
    e, calendar = main_events(), MarketCalendar()
    auction = load("auction", "2026-12-22-opening-auction-collect.py")
    http = auction.client()
    OWN.mkdir(exist_ok=True)
    for month, group in e.groupby(e["session"].str[:7]):
        path = OWN / f"quotes-close-{month}.parquet"
        if path.exists():
            continue
        parts = [
            closing_quotes(http, auction.DATA_URL, g, close_look(calendar, str(s)))
            for s, g in group.groupby("session")
        ]
        part = path.with_suffix(".tmp")  # renamed when complete: a stopped run leaves no broken month
        pd.concat(parts, ignore_index=True).to_parquet(part, index=False)
        part.replace(path)
        print(month, len(group), "events", flush=True)


# ---------------------------------------------------------------- the one run
def committed() -> bool:
    """Are the entry and this script in git, unchanged?"""
    here = Path(__file__).resolve()
    files = [str(here), str(here.parents[1] / f"{ENTRY}.md")]
    for f in files:
        for ask in (["ls-files", "--error-unmatch"], ["diff", "--quiet", "HEAD", "--"]):
            if subprocess.run(["git", *ask, f], cwd=here.parent, capture_output=True, check=False).returncode:
                return False
    return True


def study(run_id: str) -> None:
    ran = OWN / "ran.txt"
    if not committed():
        raise SystemExit("commit the entry and this script first")
    if ran.exists() and not run_id:
        raise SystemExit("this check has already run")
    e = main_events()
    c = coverage(e)
    print(c.round(4).to_string())
    if not enough(c):
        raise SystemExit(f"not enough quotes: every month and {MIN_COVERAGE:.0%} of the events are needed")
    calendar, rules = MarketCalendar(), load_system_config().study_budget
    days = calendar.sessions(START, END)
    spy, factors = spy_minutes(), daily_factors(rules)  # refuses before any trade is computed
    x = with_prices(e)
    table = {s: trades(x, s, spy, calendar) for s in SLOTS}
    daily = {s: account(t, days) for s, t in table.items()}
    rows = {s: describe(table[s], daily[s], factors, rules) for s in SLOTS}
    t, d = table[SLOTS[0]], daily[SLOTS[0]]
    checks = judge(rows[SLOTS[0]], len(days), rules)
    early = t["session"] < "2021"
    metrics = {
        "rows": rows, "needed_t": needed_t(len(days), rules), "coverage": c["share"].to_dict(),
        "no_trade": {s: v["why"][v["why"] != ""].value_counts().to_dict() for s, v in table.items()},
        "sold": t["sold"][t["sold"] != ""].value_counts().to_dict(),
        "net_bps_2016_2020": 1e4 * t.loc[early, "1x"].mean(),
        "net_bps_2021_2026": 1e4 * t.loc[~early, "1x"].mean(),
        "whole_shares": {"year_pct": 252e2 * d["whole"].mean(), "dollars_total": ACCOUNT * d["whole"].sum(),
                         "invested_pct": 100 * d["invested"].mean(),
                         "t": worse_t(d["whole"], factors, int((d["invested"] > 0).sum()), rules)},
    }  # fmt: skip
    config = {"journal": ENTRY, "sample": "already seen only", "events_hash": EVENTS_HASH,
              "events": EVENTS, "min_net": MIN_NET, "parts": PARTS,
              "account": ACCOUNT, "sec_fee": SEC_FEE, "taf": TAF, "max_spread": MAX_SPREAD,
              "no_quote": NO_QUOTE, "no_close": NO_CLOSE, "points": POINTS}  # fmt: skip
    others = {f"insider_real_costs_{s}": daily[s]["1x"] for s in SLOTS[1:]}
    others["insider_real_costs_whole_shares"] = d["whole"]
    OWN.mkdir(exist_ok=True)
    ran.write_text("the check has run: see the registry\n", encoding="utf-8")
    options = load("first", "2026-12-22-options-study.py")
    options.register("insider_real_costs_0931", "event_study:insider_real_costs", config, metrics, checks, d,
                     others, {"events": refuse_others(t)}, d, run_id)  # fmt: skip
    print(pd.DataFrame(rows).T.round(2).to_string())
    print("formal test in January is worth preparing" if all(checks.values()) else "STOP: the idea is closed")


# ---------------------------------------------------------------- checks on made-up data
def made_up() -> pd.DataFrame:
    return pd.DataFrame(
        [("2024-07-02", "AAA", "mid", 2e5, 9e7, 99.0), ("2024-07-02", "BBB", "small", 1e5, 5e7, 49.0),
         ("2024-07-03", "AAA", "mid", 5e5, 9e7, 99.0)],
        columns=[*KEY, "band", "value", "volume", "last"],
    )  # fmt: skip


def stopped(action: Any) -> str:
    try:
        action()
    except SystemExit as stop:
        return str(stop)
    return ""


def refused(action: Any) -> bool:
    return "refused" in stopped(action)


def check_first_look() -> None:
    days = [f"2024-07-{d:02d}" for d in (1, 2, 3, 5, 8, 9, 10, 11, 12, 15, 16, 17, 18, 19)]
    rows = [("2024-07-01", "AAA"), ("2024-07-08", "AAA"), ("2024-07-09", "AAA"), ("2024-07-02", "BBB"),
            ("2024-07-02", "FELL"), ("2024-07-11", "END"), ("2024-07-12", "END")]  # fmt: skip
    e = pd.DataFrame(rows, columns=KEY).assign(band="mid")
    kept = pd.DataFrame([("2024-07-01", "AAA"), ("2024-07-09", "AAA")], columns=KEY).assign(band="mid")
    late = pd.DataFrame([("2024-07-02", "BBB")], columns=KEY)
    # AAA is still held four and five sessions after its kept event; BBB has a late filing
    got = first_look(e, kept, late, days)
    assert got.tolist() == [True, False, False, False, True, True, False]
    assert first_look(e, kept.assign(band="small"), late, days)[1]  # the other band held nothing for this one
    kept.loc[1, "session"] = "2024-07-19"  # a later event decides nothing
    e.loc[2, "session"] = "2024-07-10"  # the sixth session after
    assert first_look(e, kept, late, days).tolist() == [True, False, True, False, True, True, False]


def check_lock() -> None:
    e, calendar, nothing = made_up(), MarketCalendar(), Path("does/not/exist")
    fixed = list_hash(e)
    assert list_hash(e.iloc[::-1]) == fixed  # the order doesn't matter, everything else does
    for change in (
        {"value": 100_001.0},
        {"band": "large"},
        {"last": 49.01},
        {"symbol": "BBC"},
        {"session": "2024-07-05"},
    ):
        other = pd.concat([e.iloc[[0, 2]], e.iloc[[1]].assign(**change)])
        assert list_hash(other) != fixed
    assert list_hash(e.iloc[:2]) != fixed
    ALLOWED.clear()
    assert refused(lambda: refuse_others(e))  # nothing is allowed before the list is checked
    ALLOWED.update(zip(e["session"], e["symbol"], strict=True))
    assert len(refuse_others(e)) == 3
    assert refused(lambda: refuse_others(pd.concat([e, e])))
    row = e.iloc[[1]]
    changes = [
        row.assign(symbol="CCC", band="large"),  # the second sample: large companies ...
        row.assign(symbol="CCC", value=5e4),  # ... and smaller purchases
        row.assign(
            session="2024-07-03"
        ),  # the main sample's unmeasured events: an allowed company, another day
    ]
    http = object()  # would fail if it were asked
    for change in changes:  # one such row among good ones stops every step
        bad = pd.concat([e, change], ignore_index=True)
        assert refused(lambda x=bad: refuse_others(x))
        assert refused(lambda x=bad: stored(x, "quotes-0931", nothing))
        assert refused(lambda x=bad: with_prices(x, nothing, nothing))
        assert refused(lambda x=bad: coverage(x, nothing, nothing))
        assert refused(lambda x=bad: trades(x, "0931", pd.Series(dtype=float), calendar))
        assert refused(lambda x=bad: account(x, []))
        assert refused(lambda x=bad: closing_quotes(http, "", x, pd.Timestamp(0)))
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        small = pd.concat([row, row.assign(symbol="CCC", value=5e4), row.assign(symbol="DDD", volume=49e6)])
        small.to_parquet(folder / "plan-small.parquet")
        e[e["band"] == "mid"].to_parquet(folder / "plan-mid.parquet")
        (folder / "plan-large.parquet").write_text("not to be opened")
        got = read_plan(folder)
        assert got["symbol"].tolist() == ["AAA", "BBB", "AAA"]
        quotes = [("2024-07-02", s, "2024-07-02T13:31:00Z", 1.0, 1.01) for s in ("AAA", "CCC", "CONTROL")]
        frame = pd.DataFrame(quotes, columns=[*KEY, "t", "bid", "ask"])
        frame.to_parquet(folder / "quotes-0931-2024-07.parquet")
        assert stored(got, "quotes-0931", folder)["symbol"].tolist() == ["AAA"]
        c = coverage(got, folder, folder)
        assert c.loc["quotes-0931", ["events_found", "no_valid_quote", "not_downloaded"]].tolist() == [
            1,
            2,
            0,
        ]
        assert c.loc["quotes-close", ["events_found", "no_valid_quote", "not_downloaded"]].tolist() == [
            0,
            0,
            3,
        ]
        assert not enough(c)
        assert enough(c.assign(months=c["of"], share=0.95))
        assert not enough(c.assign(months=c["of"], share=0.949))
    held = load("same_day", "2026-12-22-insider-same-day.py")  # the same sample and quotes as planned there
    assert (MIN_VALUE, MIN_VOLUME, MAX_SPREAD) == (held.MIN_MAIN, held.MIN_VOLUME, held.MAX_SPREAD)
    assert (held.SLOTS, held.stage1.HOLD) == (SLOTS, HELD)
    assert EVENTS + CLOSED == PLANNED


def priced() -> tuple[pd.DataFrame, pd.Series]:
    x = made_up()
    utc = [pd.Timestamp(f"{s} 13:31:00.5", tz="UTC") for s in x["session"]]
    x["opened"] = [t - pd.Timedelta(seconds=30) for t in utc]
    x["close"] = [101.0, 50.0, 100.0]
    x["t_0931"], x["bid_0931"], x["ask_0931"] = utc, [99.9, 49.9, 99.9], [100.1, 50.1, 100.1]
    x["bid_close"], x["ask_close"] = [101.0, 50.0, 100.0], [101.1, 50.1, 100.1]
    stamps = ["2024-07-02 13:31", "2024-07-02 19:55", "2024-07-03 13:31", "2024-07-03 16:55"]
    return x, pd.Series([500.0, 505.0, 500.0, 495.0], pd.DatetimeIndex(stamps, tz="UTC"))


def check_trades() -> None:
    calendar = MarketCalendar()
    assert str(close_look(calendar, "2024-07-02")) == "2024-07-02 19:55:00+00:00"
    assert str(close_look(calendar, "2024-07-03")) == "2024-07-03 16:55:00+00:00"  # a half-day
    x, spy = priced()
    t = trades(x, "0931", spy, calendar)
    assert np.isclose(t["gross"][0], 101.05 / 100 - 1)
    assert np.isclose(t["1x"][0], (101.0 * (1 - 27.8e-6) - 0.000195) / 100.1 - 1)
    assert np.isclose(t["2x"][0], (100.95 * (1 - 55.6e-6) - 0.00039) / 100.2 - 1)
    assert np.allclose(t["spy"], [0.01, 0.01, -0.01])
    assert np.allclose(t["over_spy"], t["1x"] - t["spy"])
    # no trade, by reason
    y = x.copy()
    y.loc[0, ["t_0931", "bid_0931", "ask_0931"]] = [pd.NaT, np.nan, np.nan]
    y.loc[1, "opened"] = y.loc[1, "t_0931"] + pd.Timedelta(seconds=1)
    y.loc[2, "last"] = 10.0
    bad = trades(y, "0931", spy, calendar)
    assert bad["why"].tolist() == ["no valid quote", "not open yet", "odd price"]
    assert bad[["buy", "sell", "gross", "1x", "2x", "spy", "over_spy"]].isna().all().all()
    halted = trades(x, "0931", spy.drop(spy.index[0]), calendar)
    assert halted["why"].tolist() == ["market halted", "market halted", ""]
    # nobody to sell to: the official close less 2.5%, and without one 10% are lost; never dropped
    y = x.copy()
    y.loc[[0, 1], ["bid_close", "ask_close"]] = np.nan
    y.loc[1, "close"] = np.nan
    stuck = trades(y, "0931", spy, calendar)
    assert stuck["sold"].tolist() == ["official close", "nothing", "quote"]
    assert np.allclose(stuck["sell"], [101 * 0.975, 50.1 * 0.9, 100.0])
    # what happens later can't change who is bought, or at which price
    z = x.assign(bid_close=1.0, ask_close=1.01, close=1.0)
    assert trades(z, "0931", spy, calendar)[["why", "buy"]].equals(t[["why", "buy"]])


def check_quotes() -> None:
    quote = {"t": "2024-07-02T19:55:00Z"}
    good, crossed, locked = (
        {**quote, "bp": 10, "ap": 10.01},
        {**quote, "bp": 11, "ap": 10},
        {**quote, "bp": 10, "ap": 10},
    )
    empty, wide = {**quote, "bp": 0, "ap": 10}, {**quote, "bp": 10, "ap": 11}
    assert [valid(q) for q in (good, crossed, locked, empty, wide)] == [True, False, False, False, False]

    class Fake:
        def __init__(self) -> None:
            self.asked: list[tuple[str, str, str]] = []

        def pages(self, _url: str, p: dict[str, Any]) -> list[dict[str, Any]]:
            self.asked.append((p["symbols"], p["start"], p["end"]))
            if "," in p["symbols"]:
                return [{"quotes": {"AAA": [crossed, good], "BBB": [wide]}}]
            return (
                [{"quotes": {"BBB": [empty]}}, {"quotes": {"BBB": [good]}}] if p["symbols"] == "BBB" else [{}]
            )

    asked = pd.DataFrame({"session": "2024-07-02", "symbol": ["HALTED", "AAA", "BBB"]})
    ALLOWED.update(zip(asked["session"], asked["symbol"], strict=True))
    fake = Fake()
    start = pd.Timestamp("2024-07-02 19:55", tz="UTC")
    out = closing_quotes(fake, "", asked, start)
    assert out["symbol"].tolist() == ["AAA", "BBB"]
    assert out["bid"].tolist() == [10, 10]
    assert fake.asked[0] == ("AAA,BBB,HALTED", "2024-07-02T19:55:00Z", "2024-07-02T19:55:02Z")
    assert fake.asked[1:] == [(s, "2024-07-02T19:55:00Z", "2024-07-02T19:59:59Z") for s in ("BBB", "HALTED")]


def check_official() -> None:
    day = "2024-07-02T"
    rows = [("o", "O", 10.0, 500, f"{day}13:30:01Z", "N"), ("o", "O", 9.0, 5, f"{day}13:30:00Z", "P"),
            ("o", "Q", 10.1, 500, f"{day}13:30:02Z", "N"), ("c", "6", 11.0, 900, f"{day}20:00:01Z", "N"),
            ("o", "O", 1.0, 9999, f"{day}04:00:00Z", "N")]  # fmt: skip
    a = pd.DataFrame(rows, columns=["kind", "condition", "price", "size", "time", "exchange"])
    a = a.assign(session="2024-07-02", symbol="AAA")
    assert official(a, "o")["price"].tolist() == [10.0]
    assert official(a, "o")["time"].tolist() == [pd.Timestamp("2024-07-02 13:30:01", tz="UTC")]
    assert official(a, "c")["price"].tolist() == [11.0]


def check_account() -> None:
    days = [date(2024, 7, 1), date(2024, 7, 2), date(2024, 7, 3)]
    rows = [("2024-07-02", f"S{i}", 1e5 * (i + 1), 60.0, 63.0, 0.05) for i in range(7)]
    rows += [
        ("2024-07-03", "DEAR", 1e5, 300.0, 330.0, 0.1),
        ("2024-07-03", "NONE", 1e5, np.nan, np.nan, np.nan),
    ]
    t = pd.DataFrame(rows, columns=[*KEY, "value", "buy", "sell", "1x"]).assign(**{"2x": 0.02})
    t.loc[t["symbol"].isin(["S0", "S1"]), "1x"] = -9.0  # the two smallest of seven must not be bought
    ALLOWED.update(zip(t["session"], t["symbol"], strict=True))
    d = account(t, days)
    assert np.allclose(d["1x"], [0, 0.05, 0.02])  # an idle session is 0, a failed part stays idle
    # three shares of $60 a part, sold at $63: $9 less a cent for each of the two fees
    assert np.allclose(d["whole"], [0, 5 * (9 - 0.02) / 1000, 0])  # no whole share of $300 in a $200 part
    assert np.allclose(d["invested"], [0, 0.9, 0])
    assert cents_up(pd.Series([0.0, 0.0001, 0.01, 0.0101])).tolist() == [0, 0.01, 0.01, 0.02]


def check_rule() -> None:
    rules = StudyBudgetConfig(start=date(2027, 1, 1))
    # the arithmetic of the entry, from the first study's published numbers and the counts of its events
    noise = 27.3 / 5.88 * 1_699 / math.sqrt(1_011.4)
    line = float(student_t.isf(POINTS * rules.point_probability, 2_547)) * rules.error_factor
    assert round(noise) == 248
    assert round(line, 2) == 2.84
    assert round(line * noise / math.sqrt(JANUARY), 1) == 17.1
    assert round((line + 0.8416) * noise / math.sqrt(JANUARY), 1) == 22.2
    assert round(needed_t(2_548, rules), 2) == 3.49
    row = {"deciding_bps": 17.2, "t": 3.5, "net2_bps": 0.1, "account2_year_pct": 0.1}
    assert all(judge(row, 2_548, rules).values())
    for change in ({"deciding_bps": 17.0}, {"t": 3.48}, {"net2_bps": -0.1}, {"account2_year_pct": -0.1}):
        assert not all(judge({**row, **change}, 2_548, rules).values())
    # what only follows stocks or bonds is no gain
    days = pd.bdate_range("2017-01-02", periods=2_000)
    rng = np.random.default_rng(1)
    factors = pd.DataFrame(rng.normal(1e-3, 1e-2, (2_000, 2)), days, ["market", "bonds"])
    for name in factors:
        follower = factors[name] / 2 + rng.normal(0, 1e-3, 2_000)
        assert gain_test(follower.to_numpy(), 2_000, lags=5, full_events=100, error_factor=1.1).t > 2.5
        assert abs(worse_t(follower, factors, 2_000, rules)) < 2
    assert "missing" in stopped(lambda: worse_t(follower, factors.iloc[1:], 2_000, rules))


def main() -> None:
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "check":
        for part in (
            check_first_look,
            check_lock,
            check_trades,
            check_quotes,
            check_official,
            check_account,
            check_rule,
        ):
            part()
        print("ok")
        return
    if research_cutoff(date.today(), load_system_config().evaluator.research_cutoff_months) < END:
        raise SystemExit("END is past the research cutoff")
    if command == "coverage":
        c = coverage(main_events())
        print(c.round(4).to_string())
        print("enough" if enough(c) else "not enough")
    elif command == "fetch":
        fetch()
    elif command == "study":
        study(sys.argv[2] if len(sys.argv) > 2 else "")
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
