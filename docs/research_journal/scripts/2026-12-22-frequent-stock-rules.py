"""Five stock rules that trade often (journal 2026-12-22-frequent-stock-rules).

Run with the main checkout as the working directory (it holds `data/` and `experiments/`), offline:

    python <this script> check            # the rules on made-up data; no files, no registry
    python <this script> count            # signals, coverage and costs by year; prints no return
    python <this script> study [run id]   # registered, one table; an id completes an interrupted run

Three rules on daily bars (mid and small caps, bought at the close after the signal, five sessions) and two
within the day (the 100 largest, IEX minute bars). The rules are the constants below.
"""

import gzip
import importlib.util
import json
import re
import sys
from collections.abc import Callable
from contextlib import redirect_stdout
from dataclasses import dataclass, replace
from datetime import date
from io import StringIO
from pathlib import Path
from types import ModuleType
from typing import Any
from unittest.mock import patch

import numpy as np
import pandas as pd

from walkforward.config import TieredCosts, load_config, load_system_config
from walkforward.data import service
from walkforward.data.adjustments import action_dates, adjustment_factors, apply_factors
from walkforward.data.bars import NY, Feed, Timeframe
from walkforward.data.calendar import MarketCalendar
from walkforward.data.service import DataContext
from walkforward.research.intraday_costs import risk
from walkforward.research.splits import research_cutoff


def load(name: str, file: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(file))
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


first = load("first", "2026-12-22-options-study.py")
first.LAGS = 10

START, END = date(2016, 5, 2), date(2026, 6, 18)
MINUTES_START = date(2020, 8, 3)  # the first full month of IEX minute bars
FUNDS_START = date(2022, 10, 10)  # the first list that shows leveraged funds on single stocks is of the 7th
# the middle session of each sample
HALVES = {"daily": date(2021, 5, 24), "minutes": date(2023, 7, 11), "funds": date(2024, 8, 14)}
WARM = 90  # sessions of prices before START
FILINGS = Path("data/earnings_broad")
LISTS = Path("data/universe/us_broad/directories")
MINUTE_BARS = Path("data/bars/iex/1Min")
COST_FILE = Path("configs/costs/us_stocks_intraday.yaml")
BANDS = ["large", "mid", "small"]  # codes 1, 2, 3; 0 is not a member
LARGE, MID, SMALL = 1, 2, 3

ACCOUNT, SALE_FEE = 1_000.0, 0.01
MIN_PRICE, MIN_VOLUME, MIN_T = 10.0, 25e6, 2.58  # 2.58: 5% shared by five rules, two-sided
VOLUME_DAYS, VOLUME_MIN, FORMATION, LONGEST_HALT = 60, 40, 20, 20
BEFORE_CLOSE = pd.Timedelta(minutes=15)  # a later filing belongs to the next session
FILER_DAYS = 250  # a company without any 8-K in this time isn't one that files them (6-K filers)

# sessions with a wrong stored price or a missing split or spin-off: the return is set to zero
BROKEN = {
    "AQB": ["2017-01-09", "2017-01-10", "2017-01-11"], "EVHC": ["2016-12-02"], "HRI": ["2016-07-01"],
    "UHAL": ["2022-11-10"],
}  # fmt: skip
REPORT_WITHIN = 55  # sessions; results older than that are due again, so a big move may be the next ones

HOLD, PER_DAY = 5, 2  # so at most ten positions of a tenth each
# own standard deviations and size, both net of the band's median; the size leaves out takeover targets,
# which hardly move
QUIET_FALL, LEAST_FALL = -3.0, -0.03
FILING_RISE, LEAST_RISE, RESULTS_DAYS = 2.0, 0.02, 10
LEADERS, GROUP_RISE = 5, 0.02

RISE_NOON, NOON_NAMES = 0.5, 5
FUND_RISE = 0.03
# minutes after midnight, New York: price for the decision in [a, b), purchase in [c, d)
WINDOWS = {"noon": ((770, 775), (780, 785)), "late": ((920, 925), (930, 935))}
KNOWN_BY_NOON = pd.Timedelta(hours=12, minutes=45)
FUND_WORDS = {
    "TESLA": "TSLA", "COINBASE": "COIN", "META": "META", "APPLE": "AAPL", "NVIDIA": "NVDA",
    "ALPHABET": "GOOGL", "MICROSOFT": "MSFT", "AMAZON": "AMZN",
}  # fmt: skip
DAILY = ["quiet_fall", "filing_rise", "lagging_small"]
MAIN = [*DAILY, "noon_filing", "fund_close"]
CONTRASTS = ["fall_with_filing", "rise_without_filing", "noon_no_filing", "close_no_fund"]


# ---------------------------------------------------------------- the daily rules
@dataclass(frozen=True)
class Market:
    """Session by symbol. Everything but `daily` (settled returns) is known at the session's close."""

    days: list[date]
    symbols: list[str]
    raw: np.ndarray
    volume: np.ndarray  # mean dollars of the 60 sessions before
    daily: np.ndarray  # a holder's return, dividends and endings included
    move: np.ndarray  # the day's return, NaN when the stock did not trade on both days
    band: np.ndarray  # 0 when not a member or just after a corporate action
    formation: np.ndarray  # return over the 20 sessions before
    group: np.ndarray  # industry code of each symbol, "" when unknown
    filed: np.ndarray  # an 8-K belongs to this session
    results: np.ndarray  # one with results
    filer: np.ndarray  # any 8-K in the last 250 sessions


def settle(close: pd.DataFrame, endings: pd.DataFrame) -> pd.DataFrame:
    """Adjusted closes, a halted stock at its last price, an ended one at what its holders got."""
    out = close.ffill(limit=LONGEST_HALT)
    index = {d: i for i, d in enumerate(close.index)}
    for s, last, loss in zip(endings["symbol"], endings["last_session"], endings["loss"], strict=True):
        if s in out.columns and last in index:
            i = index[last]
            value = close.at[last, s] * (1 - loss)
            out.iloc[i + 1 : i + 2 + LONGEST_HALT, out.columns.get_loc(s)] = value
    return out


def measures(close: pd.DataFrame, dollars: pd.DataFrame) -> dict[str, np.ndarray]:
    """What the rules know at each close, from adjusted closes and dollars traded."""
    return {
        "volume": dollars.rolling(VOLUME_DAYS, min_periods=VOLUME_MIN).mean().shift(1).to_numpy(),
        "move": (close / close.shift(1) - 1).to_numpy(),
        "formation": (close.shift(1) / close.shift(1 + FORMATION) - 1).to_numpy(),
    }


def net_of_band(m: Market) -> np.ndarray:
    """The day's return less the median member's of the same band."""
    out = np.full(m.move.shape, np.nan)
    for code in (LARGE, MID, SMALL):
        inside = (m.band == code) & np.isfinite(m.move)
        some = inside.any(axis=1)
        middle = np.zeros(len(m.move))
        middle[some] = np.nanmedian(np.where(inside, m.move, np.nan)[some], axis=1)
        out = np.where(inside, m.move - middle[:, None], out)
    return out


def scores(m: Market) -> np.ndarray:
    """The day's net return in standard deviations of the stock's own 60 returns before."""
    sd = pd.DataFrame(m.move).rolling(VOLUME_DAYS, min_periods=VOLUME_MIN).std().shift(1).to_numpy()
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.asarray(net_of_band(m) / sd)


def eligible(m: Market) -> np.ndarray:
    good = (m.raw >= MIN_PRICE) & (m.volume >= MIN_VOLUME) & np.isfinite(m.formation)
    return np.asarray(good & np.isfinite(m.move) & (m.band >= MID))


def near(x: np.ndarray, back: int, ahead: int) -> np.ndarray:
    """True where `x` is true in the sessions from `back` before to `ahead` after."""
    out = np.zeros_like(x)
    for k in range(-back, ahead + 1):
        moved = np.zeros_like(x)
        if k > 0:
            moved[:-k] = x[k:]
        elif k < 0:
            moved[-k:] = x[:k]
        else:
            moved = x
        out |= moved
    return out


def signals(m: Market) -> dict[str, np.ndarray]:
    """Strength of each daily rule's signal by session and symbol, NaN without one.

    `filed` is read one session ahead for the quiet rule only: that session's filings are those accepted up to
    15 minutes before its close, when the stock is bought."""
    z, net, ok = scores(m), net_of_band(m), eligible(m)
    out: dict[str, np.ndarray] = {}
    talk = near(m.filed, 1, 1)
    reported = near(m.results, RESULTS_DAYS, 0)
    known = ok & m.filer & near(m.results, REPORT_WITHIN, 0)
    fall = known & (z <= QUIET_FALL) & (net <= LEAST_FALL)
    out["quiet_fall"] = np.where(fall & ~talk, -z, np.nan)
    out["fall_with_filing"] = np.where(fall & talk, -z, np.nan)
    rise = known & (z >= FILING_RISE) & (net >= LEAST_RISE) & ~reported
    out["filing_rise"] = np.where(rise & m.filed, z, np.nan)
    out["rise_without_filing"] = np.where(rise & ~talk, z, np.nan)

    lead = (m.band == LARGE) | (m.band == MID)
    lead &= np.isfinite(m.move)
    market = np.where(lead, m.move, 0).sum(axis=1) / np.maximum(lead.sum(axis=1), 1)
    gap = np.full(m.move.shape, np.nan)
    for g in sorted(set(m.group) - {""}):
        mine = m.group == g
        count = (lead & mine).sum(axis=1)
        if count.max(initial=0) < LEADERS:
            continue
        led = np.where(lead & mine, m.move, 0).sum(axis=1) / np.maximum(count, 1) - market
        hot = (count >= LEADERS) & (led >= GROUP_RISE)
        own = m.move[:, mine] - market[:, None]
        late = hot[:, None] & ok[:, mine] & (m.band[:, mine] == SMALL) & (own < led[:, None] / 2)
        gap[:, mine] = np.where(late, led[:, None] - own, np.nan)
    out["lagging_small"] = gap
    return out


def choose(m: Market, strength: np.ndarray, begin: int) -> pd.DataFrame:
    """At most two new names a session, the strongest first, none that is still held.
    Signal at the close of row i, bought at the close of i + 1, sold at the close of i + 1 + HOLD."""
    until: dict[int, int] = {}
    rows = []
    for i in range(begin, len(m.days) - 1 - HOLD):
        found = np.flatnonzero(np.isfinite(strength[i]))
        taken = 0
        for j in sorted(found, key=lambda k: (-strength[i, k], m.symbols[k])):
            if taken == PER_DAY:
                break
            # no close at i + 1, no purchase; the stock's slot stays in cash
            if until.get(j, -1) > i:
                continue
            taken += 1
            if np.isfinite(m.raw[i + 1, j]):
                until[j] = i + 1 + HOLD
                rows.append((i, int(j), float(strength[i, j])))
    return pd.DataFrame(rows, columns=["i", "j", "strength"])


def follow(m: Market, picks: pd.DataFrame, strength: np.ndarray, spread: np.ndarray) -> pd.DataFrame:
    """The picks with their returns on the five sessions after the purchase, and the control's: the average
    eligible stock of the same band and tenth by 20-session return, on which the rule had no signal."""
    ok = eligible(m)
    own, control = [], []
    for i, j in zip(picks["i"], picks["j"], strict=True):
        names = np.flatnonzero(ok[i] & (m.band[i] == m.band[i, j]))
        tenth = pd.Series(m.formation[i, names]).rank(method="first").sub(1).mul(10).floordiv(len(names))
        mine = tenth.to_numpy()[np.flatnonzero(names == j)[0]]
        peers = names[(tenth.to_numpy() == mine) & ~np.isfinite(strength[i, names])]
        future = np.nan_to_num(m.daily[i + 2 : i + 2 + HOLD])
        own.append(future[:, j])
        control.append(future[:, peers].mean(axis=1) if len(peers) else np.full(HOLD, np.nan))
    out = picks.assign(
        symbol=[m.symbols[j] for j in picks["j"]], session=[str(m.days[i]) for i in picks["i"]],
        band=m.band[picks["i"], picks["j"]], half_spread=spread[picks["i"], picks["j"]],
    )  # fmt: skip
    for name, block in (("own", own), ("control", control)):
        out[[f"{name}{n}" for n in range(1, HOLD + 1)]] = np.array(block).reshape(-1, HOLD)
    return out[out["control1"].notna()].reset_index(drop=True)


def book(t: pd.DataFrame, days: list[date], begin: int) -> pd.DataFrame:
    """Daily returns of the account: ten slots of a tenth, the rest cash. `edge`: against the control."""
    slot = 1 / (PER_DAY * HOLD)
    fee = SALE_FEE / (ACCOUNT * slot)
    d = pd.DataFrame(0.0, index=range(len(days)), columns=["own", "control", "cost", "invested"])
    for n in range(1, HOLD + 1):
        cost = t["half_spread"] * ((n == 1) + (n == HOLD)) + fee * (n == HOLD)
        part = pd.DataFrame({"own": t[f"own{n}"], "control": t[f"control{n}"], "cost": cost, "invested": 1.0})
        d = d.add(slot * part.groupby(t["i"] + 1 + n).sum(), fill_value=0.0)
    d.index = pd.DatetimeIndex(days)
    return account(d.iloc[begin + 2 :])


def account(d: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame({
        "gross": d["own"], "1x": d["own"] - d["cost"], "2x": d["own"] - 2 * d["cost"],
        "edge_gross": d["own"] - d["control"], "edge": d["own"] - d["control"] - d["cost"],
        "edge2": d["own"] - d["control"] - 2 * d["cost"], "invested": d["invested"],
    })  # fmt: skip


# ---------------------------------------------------------------- the rules within the day
def reduce(bars: pd.DataFrame) -> pd.DataFrame:
    """One stock's minute bars (indexed by start) to four prices a session: the last trade before each
    decision (`noon`, `late`) and the first of each purchase (`noon_buy`, `late_buy`)."""
    at = pd.DatetimeIndex(bars.index).tz_convert(NY)
    minute = np.asarray(at.hour * 60 + at.minute)
    first_minute, last_minute = WINDOWS["noon"][0][0], WINDOWS["late"][1][1]
    use = (minute >= first_minute) & (minute < last_minute)
    bars, minute, day = bars[use], minute[use], at[use].normalize()
    out = {}
    for name, (known, buy) in WINDOWS.items():
        a = (minute >= known[0]) & (minute < known[1])
        b = (minute >= buy[0]) & (minute < buy[1])
        out[name] = bars["close"][a].groupby(day[a]).last()
        out[f"{name}_buy"] = bars["open"][b].groupby(day[b]).first()
    frame = pd.DataFrame(out)
    frame.index = pd.DatetimeIndex(frame.index).date
    return frame


def within_day(p: pd.DataFrame) -> dict[str, tuple[pd.DataFrame, int]]:
    """Trades and slots of both rules and their contrasts. `p`: a row for each session and large stock that
    has yesterday's close, with prices, `sd` (60 sessions), `filed`, `mapped`, `fund`."""
    p = p.copy()
    p["noon_move"] = p["noon"] / p["previous"] - 1
    p["late_move"] = p["late"] / p["previous"] - 1
    by = p.groupby("session")
    p["noon_z"] = (p["noon_move"] - by["noon_move"].transform("mean")) / p["sd"]
    p["noon_own"], p["late_own"] = p["close"] / p["noon_buy"] - 1, p["close"] / p["late_buy"] - 1
    by = p.groupby("session")  # the control: the average large stock over the same minutes
    p["noon_control"], p["late_control"] = (by[f"{k}_own"].transform("mean") for k in WINDOWS)
    dear = p["previous"] >= MIN_PRICE
    noon = dear & p["mapped"] & (p["noon_z"] >= RISE_NOON)
    late = dear & (p["late_move"] >= FUND_RISE)
    rules = {
        "noon_filing": (noon & p["filed"], "noon", "noon_z", NOON_NAMES),
        "noon_no_filing": (noon & ~p["filed"], "noon", "noon_z", NOON_NAMES),
        "fund_close": (late & p["fund"], "late", "late_move", 1),
        "close_no_fund": (late & ~p["fund"], "late", "late_move", 1),
    }
    out = {}
    for rule, (mask, at, key, slots) in rules.items():
        t = p[mask].sort_values(["session", key, "symbol"], ascending=[True, False, True])
        t = t[t.groupby("session").cumcount() < slots]
        t = t[t[f"{at}_own"].notna()]  # chosen but without a trade in the five minutes: cash
        out[rule] = (
            t.assign(own=t[f"{at}_own"], control=t[f"{at}_control"], cost=t[f"{at}_cost"]
                     + SALE_FEE / (ACCOUNT / slots), strength=t[key])[
                ["session", "symbol", "strength", "own", "control", "cost"]], slots)  # fmt: skip
    return out


def day_book(t: pd.DataFrame, slots: int, days: list[date]) -> pd.DataFrame:
    g = t.assign(invested=1.0).groupby("session")[["own", "control", "cost", "invested"]].sum() / slots
    d = g.reindex(days).fillna(0.0)
    d.index = pd.DatetimeIndex(days)
    return account(d)


# ---------------------------------------------------------------- data
def parse_funds(files: dict[str, list[str]]) -> dict[str, str]:
    """Stock -> first day (YYYYMMDD) on which a listing directory shows a daily leveraged long fund on it."""
    out: dict[str, str] = {}
    for day in sorted(files):
        for line in files[day]:
            name = line.split("|")[1] if line.count("|") > 1 else ""
            if not re.search(r"\b[12](\.\d+)?X\b", name, re.I) or not re.search(r"\bdaily\b", name, re.I):
                continue
            found = re.search(r"\bLong\s+([A-Za-z]+)\b", name) or re.search(r"\b([A-Z]+)\s+Bull\b", name)
            if found is None or re.search(r"\b(short|inverse|bear)\b", name, re.I):
                continue
            word = found[1].upper()
            out.setdefault(FUND_WORDS.get(word, word), day)
    return out


def funds() -> dict[str, date]:
    files: dict[str, list[str]] = {}
    for f in sorted(LISTS.glob("*.gz")):
        found = re.findall(r"\d{8}", f.name)[0]
        if found >= "2022":
            with gzip.open(f, "rt", encoding="utf-8", errors="replace") as stream:
                files.setdefault(found, []).extend(stream.read().splitlines())
    return {s: pd.Timestamp(d).date() for s, d in parse_funds(files).items()}


def filings() -> tuple[pd.DataFrame, dict[str, str]]:
    """Every 8-K by symbol with its acceptance time, and the industry code of each symbol."""
    rows, industry = [], {}
    for f in sorted((FILINGS / "evidence/submissions").glob("CIK*.gz")):
        cik = re.findall(r"\d{10}", f.name)[0]
        with gzip.open(f, "rt", encoding="utf-8") as stream:
            page = json.load(stream)
        if page.get("sic"):
            industry[cik] = page["sic"]
        r = page.get("filings", {}).get("recent", page)
        rows += [
            (cik, a, at, items)
            for a, form, at, items in zip(
                r["accessionNumber"], r["form"], r["acceptanceDateTime"], r["items"], strict=True
            )
            if form == "8-K" and at[:4] >= "2015"
        ]
    e = pd.DataFrame(rows, columns=["cik", "accession", "at", "items"]).drop_duplicates("accession")
    e["at"] = pd.to_datetime(e["at"], utc=True)
    names = pd.read_parquet(FILINGS / "tickers.parquet").rename(columns={"ticker": "symbol"})
    names["cik"] = names["cik"].astype(str).str.zfill(10)
    e = e.merge(names[["cik", "symbol", "valid_from", "valid_to"]], on="cik")
    day = e["at"].dt.tz_convert(NY).dt.strftime("%Y-%m-%d")
    since, until = e["valid_from"].astype("string"), e["valid_to"].astype("string")
    keep = (since.isna() | (since <= day)).to_numpy() & (until.isna() | (until >= day)).to_numpy()
    codes = {s: industry.get(c, "") for s, c in zip(names["symbol"], names["cik"], strict=True)}
    return e.loc[keep, ["symbol", "at", "items"]], codes


def by_session(e: pd.DataFrame, limits: pd.DatetimeIndex) -> np.ndarray:
    """Row of the first session whose limit is not before the filing; len(limits) when there is none."""
    return np.asarray(limits.tz_convert("UTC").searchsorted(pd.DatetimeIndex(e["at"]), side="left"))


def flags(e: pd.DataFrame, rows: np.ndarray, symbols: list[str], shape: tuple[int, int]) -> np.ndarray:
    out = np.zeros(shape, dtype=bool)
    column = pd.Series({s: j for j, s in enumerate(symbols)})
    j = e["symbol"].map(column)
    ok = j.notna().to_numpy() & (rows < shape[0])
    out[rows[ok], j[ok].astype(int)] = True
    return out


def members(ctx: DataContext, symbols: list[str], days: list[date], ex: dict[str, set[date]],
            skip: int) -> np.ndarray:  # fmt: skip
    """Band codes by session: the list in force, without names that had an action in the last `skip`."""
    column = {s: j for j, s in enumerate(symbols)}
    out = np.zeros((len(days), len(symbols)), dtype=np.int8)
    for code, band in enumerate(BANDS, start=1):
        u = pd.read_parquet(service.universe_path(service.bind_universe(ctx, f"us_broad:{band}")))
        dates = sorted(set(u["effective_date"]))
        where = np.searchsorted(np.array(dates, dtype=object), np.array(days, dtype=object), side="right") - 1
        lists = {k: [column[s] for s in g["symbol"]] for k, g in u.groupby("effective_date") if k <= END}
        for i, k in enumerate(where):
            if k >= 0:
                out[i, lists[dates[k]]] = code
    index = {d: i for i, d in enumerate(days)}
    for s, dates_of in ex.items():
        for d in dates_of:
            if s in column and d in index:
                out[index[d] : index[d] + skip, column[s]] = 0
    return out


def wide(x: pd.Series, days: list[date]) -> pd.DataFrame:
    w = x.unstack("symbol")
    w.index = pd.DatetimeIndex(w.index).tz_convert(NY).date
    return w.reindex(index=days).astype("float64")


def tables(bars: pd.DataFrame, actions: pd.DataFrame, days: list[date]) -> tuple[pd.DataFrame, ...]:
    """Raw closes, adjusted closes and dollars traded, from raw daily bars."""
    bars = bars[bars["volume"] > 0]
    raw = wide(bars["close"], days)
    mine = dict(list(actions.groupby("symbol")))
    factors = {str(s): adjustment_factors(mine[s], raw[s].dropna(), END) for s in raw.columns if s in mine}
    adjusted = wide(apply_factors(bars[["open", "high", "low", "close", "vwap", "volume"]], factors)["close"],
                    days)  # fmt: skip
    return raw, adjusted, wide(bars["close"] * bars["volume"], days)


def market(ctx: DataContext) -> tuple[Market, pd.DataFrame]:
    """The daily tables of every member of the three bands, and the filings."""
    symbols: set[str] = set()
    for band in BANDS:
        bound = service.bind_universe(ctx, f"us_broad:{band}")
        symbols |= set(service.resolve_symbols(bound, f"us_broad:{band}"))
    names = sorted(symbols)
    days = ctx.calendar.sessions(ctx.calendar.offset_sessions(START, -WARM), END)
    days = [d for d in days if d >= date(2016, 1, 4)]
    parts: list[tuple[pd.DataFrame, ...]] = []
    actions = bound.actions.read(names)
    for k in range(0, len(names), 400):
        some = names[k : k + 400]
        bars = ctx.cache.get_bars(some, days[0], END, Timeframe.DAY1, feed=Feed.SIP, offline=True)
        parts.append(tables(bars, actions[actions["symbol"].isin(some)], days))
    raw, close, dollars = (pd.concat(x, axis=1).reindex(columns=names) for x in zip(*parts, strict=True))
    del parts
    endings = service.load_endings(bound)
    assert endings is not None
    daily = settle(close, endings).pct_change(fill_method=None).to_numpy()
    known = measures(close, dollars)
    for s, when in BROKEN.items():
        for d in when:
            at = days.index(date.fromisoformat(d)), names.index(s)
            daily[at] = known["move"][at] = 0.0
    e, codes = filings()
    limits = pd.DatetimeIndex([pd.Timestamp(ctx.calendar.open_close(d)[1]) - BEFORE_CLOSE for d in days])
    rows = by_session(e, limits)
    # filings before the first session would all land on it
    e, rows = e[rows > 0], rows[rows > 0]
    shape = (len(days), len(names))
    filed = flags(e, rows, names, shape)
    with_results = e["items"].str.contains("2.02", regex=False).to_numpy()
    skip = load_system_config().universe.corporate_action_exclusion_days
    m = Market(
        days=days, symbols=names, raw=raw.to_numpy(),
        daily=daily, **known,
        band=members(ctx, names, days, action_dates(actions), skip),
        group=np.array([codes.get(s, "") for s in names]), filed=filed,
        results=flags(e[with_results], rows[with_results], names, shape),
        filer=pd.DataFrame(filed.astype(float)).rolling(FILER_DAYS, min_periods=1).max().to_numpy() > 0,
    )  # fmt: skip
    return m, e


def column_of(table: TieredCosts, volume: np.ndarray, price: np.ndarray, **when: int) -> np.ndarray:
    """Half-spread a side, as a fraction, in the part of the day that `when` names."""
    assert table.time_of_day is not None
    ((key, value),) = when.items()
    (part,) = [b for b in table.time_of_day if getattr(b, key) == value]
    floors = np.array([t.min_dollar_volume for t in table.tiers])
    row = np.argmax(np.nan_to_num(volume)[..., None] >= floors, axis=-1)
    column = np.argmax(np.nan_to_num(price)[..., None] >= np.array(table.price_floors), axis=-1)
    return np.asarray(np.array(part.half_spread_bps, dtype=float)[row, column] / 1e4)


def panel(ctx: DataContext, m: Market, e: pd.DataFrame, table: TieredCosts) -> pd.DataFrame:
    """Large stocks by session with the prices, charges and flags of the rules within the day."""
    funds_since = funds()
    begin = m.days.index(MINUTES_START)
    use = [j for j in range(len(m.symbols)) if (m.band[begin:, j] == LARGE).any()]
    prices = {}
    month = np.array([f"{d:%Y-%m}" for d in m.days[begin:]])
    for j in use:
        needed = set(month[m.band[begin:, j] == LARGE])  # the months in which it is one of the 100
        found = [f for f in sorted((MINUTE_BARS / f"symbol={m.symbols[j]}").glob("*.parquet"))
                 if f.stem in needed]  # fmt: skip
        parts = [reduce(pd.read_parquet(f, columns=["open", "close"]).droplevel("symbol")) for f in found]
        if parts:
            prices[m.symbols[j]] = pd.concat(parts)
    minutes = pd.concat(prices, names=["symbol", "session"])
    sd = pd.DataFrame(net_of_band(m)[:, use]).rolling(VOLUME_DAYS, min_periods=VOLUME_MIN).std().shift(1)
    # filings after yesterday's limit and before 12:45 today
    noon = pd.DatetimeIndex([pd.Timestamp(d, tz=NY) + KNOWN_BY_NOON for d in m.days])
    last = pd.DatetimeIndex([pd.Timestamp(ctx.calendar.open_close(d)[1]) - BEFORE_CLOSE for d in m.days])
    inside = by_session(e, last) == by_session(e, noon)
    plain = ~e["items"].str.contains("2.02", regex=False).to_numpy()
    shape = m.raw.shape
    rows = by_session(e, last)
    filed = flags(e[inside & plain], rows[inside & plain], m.symbols, shape)
    reported = near(m.results, 1, 0)
    out = []
    for i in range(begin, len(m.days)):
        if ctx.calendar.is_half_day(m.days[i]):
            continue
        for k, j in enumerate(use):
            if m.band[i, j] != LARGE or not np.isfinite(m.raw[i - 1, j]):
                continue
            s = m.symbols[j]
            known = funds_since.get(s)
            out.append((m.days[i], s, m.raw[i - 1, j], m.raw[i, j], sd.iat[i, k], m.volume[i, j],
                        filed[i, j] and not reported[i, j], m.filer[i, j] and not reported[i, j],
                        known is not None and known < m.days[i]))  # fmt: skip
    p = pd.DataFrame(out, columns=["session", "symbol", "previous", "close", "sd", "volume", "filed",
                                   "mapped", "fund"])  # fmt: skip
    p = p.join(minutes, on=["symbol", "session"])
    volume, price = p["volume"].to_numpy(), p["previous"].to_numpy()
    sale = column_of(table, volume, price, before_close=5)
    p["noon_cost"] = column_of(table, volume, price, after_open=60) + sale
    p["late_cost"] = column_of(table, volume, price, before_close=30) + sale
    return p


def blinded(p: pd.DataFrame) -> pd.DataFrame:
    """The panel with every price from the purchase on replaced by 1, so that no return can be seen."""
    return p.assign(**{c: p[c].where(p[c].isna(), 1.0) for c in ("close", "noon_buy", "late_buy")})


def everything(
    blind: bool,
) -> tuple[DataContext, Market, dict[str, np.ndarray], dict[str, tuple[Any, ...]], pd.DataFrame]:
    """All trades of all rules: name -> (trades, slots). The last item is the panel within the day.
    `blind` sets every return after a purchase to zero before any rule is applied."""
    ctx = service.open_data(load_system_config(), None, offline=True)
    m, e = market(ctx)
    table = load_config(COST_FILE, TieredCosts)
    if blind:
        m = replace(m, daily=np.zeros(m.daily.shape))
    strength = signals(m)
    begin = m.days.index(START)
    spread = column_of(table, m.volume, m.raw, before_close=5)
    done: dict[str, tuple[Any, ...]] = {}
    for rule, x in strength.items():
        done[rule] = (follow(m, choose(m, x, begin), x, spread), PER_DAY * HOLD)
    p = panel(ctx, m, e, table)
    if blind:
        p = blinded(p)
    done |= within_day(p)
    return ctx, m, strength, done, p


# ---------------------------------------------------------------- count and verdict
def years_of(t: pd.DataFrame) -> pd.Series:
    return t["session"].astype(str).str[:4].value_counts().sort_index()


def count() -> None:
    """Signals, coverage and costs. No return after a purchase is computed: the prices are blanked."""
    _, m, strength, done, p = everything(blind=True)
    raw = {k: pd.Series(np.isfinite(x).sum(axis=1), [str(d.year) for d in m.days]).groupby(level=0).sum()
           for k, x in strength.items()}  # fmt: skip
    print("signals a year, before the limit of two a session\n", pd.DataFrame(raw).T.to_string())
    print("trades a year\n", pd.DataFrame({k: years_of(t) for k, (t, _) in done.items()}).T.to_string())
    cost = {}
    for k, (t, _) in done.items():
        x = 2e4 * t["half_spread"] if "half_spread" in t else 1e4 * t["cost"]
        cost[k] = x.describe(percentiles=[0.5, 0.9])[["mean", "50%", "90%"]]
    print("round trip, bps (daily rules without the fee)\n", pd.DataFrame(cost).T.round(1).to_string())
    ok = eligible(m)
    year = [str(d.year) for d in m.days]
    cover = {"eligible_mid_small": ok.sum(axis=1), "of_these_known_filers": (ok & m.filer).sum(axis=1),
             "of_these_with_industry": (ok & (m.group != "")).sum(axis=1)}  # fmt: skip
    print("a session\n", pd.DataFrame(cover, year).groupby(level=0).mean().round(0).T.to_string())
    g = p.groupby(p["session"].map(lambda d: d.year))
    minutes = pd.DataFrame({
        "large_stocks_a_session": g.size() / g["session"].nunique(), "known_filers": g["mapped"].mean(),
        **{c: g[c].apply(lambda x: x.notna().mean()) for c in ("noon", "noon_buy", "late", "late_buy")},
        "with_a_fund": g["fund"].sum() / g["session"].nunique(),
    })  # fmt: skip
    print("large stocks within the day\n", minutes.round(2).T.to_string())
    known = {s: str(d) for s, d in sorted(funds().items(), key=lambda x: x[1]) if s in set(p["symbol"])}
    print("leveraged long funds on large stocks, first seen:", known)
    print("top names", {k: t["symbol"].value_counts().head(5).to_dict() for k, (t, _) in done.items()})


def row(d: pd.DataFrame, t: pd.DataFrame, spy: pd.Series, middle: date) -> dict[str, float]:
    n = len(t)
    if "own1" in t:
        own, control = (np.prod([1 + t[f"{k}{i}"] for i in range(1, HOLD + 1)], axis=0) - 1
                        for k in ("own", "control"))  # fmt: skip
        cost = 2 * t["half_spread"] + SALE_FEE * PER_DAY * HOLD / ACCOUNT
    else:
        own, control, cost = t["own"], t["control"], t["cost"]
    early = d.index < pd.Timestamp(middle)
    alone = first.compare(d["1x"], spy)
    danger = risk(d["1x"])
    alpha_t = first.newey_west(d["1x"].to_numpy(), np.column_stack([np.ones(len(d)), spy.to_numpy()]))[0]
    return {
        "trades": n, "trades_year": n / (len(d) / 252), "gross_bps": 1e4 * float(np.mean(own)),
        "edge_gross_bps": 1e4 * float(np.mean(own - control)), "cost_bps": 1e4 * float(np.mean(cost)),
        "edge_gross_t": first.mean_t(d["edge_gross"]), "edge_day_bps": 1e4 * d["edge"].mean(),
        "edge_t": first.mean_t(d["edge"]), "edge2_day_bps": 1e4 * d["edge2"].mean(),
        "edge_early_bps": 1e4 * d["edge"][early].mean(), "edge_late_bps": 1e4 * d["edge"][~early].mean(),
        "invested": d["invested"].mean(), "year_pct": 100 * ((1 + d["1x"]).prod() ** (252 / len(d)) - 1),
        "sharpe": alone["sharpe"], "spy_sharpe": alone["spy_sharpe"], "paired_t": alone["paired_t"],
        "beta": alone["beta"], "alpha_t": float(alpha_t), "alpha_day_bps":
        1e4 * float(d["1x"].mean() - alone["beta"] * spy.mean()), "worst_day_pct": 100 * danger.worst_day,
        "drawdown_pct": 100 * danger.max_drawdown, "half_lost_in_a_year": danger.prob_half_lost,
    }  # fmt: skip


def judge(r: dict[str, float]) -> dict[str, bool]:
    return {
        "1_edge": r["edge_day_bps"] > 0 and r["edge_t"] >= MIN_T,
        "2_edge_2x": r["edge2_day_bps"] > 0,
        "3_both_halves": min(r["edge_early_bps"], r["edge_late_bps"]) > 0,
        "4_beyond_spy": r["alpha_day_bps"] > 0,
    }


def verdict(done: dict[str, tuple[Any, ...]], m: Market, spy: pd.Series, run_id: str) -> pd.DataFrame:
    begin = m.days.index(START)
    rows, books, checks = {}, {}, {}
    for rule in [*MAIN, *CONTRASTS]:
        t, slots = done[rule]
        sample = "daily" if "own1" in t else "minutes" if rule.startswith("noon") else "funds"
        since = MINUTES_START if sample == "minutes" else FUNDS_START
        if sample == "daily":
            books[rule] = book(t, m.days, begin)
        else:
            t = t[t["session"] >= since]
            books[rule] = day_book(t, slots, [d for d in m.days if d >= since])
        d = books[rule]
        rows[rule] = row(d, t, spy.reindex(d.index), HALVES[sample])
        if rule in MAIN:
            checks[rule] = judge(rows[rule])
    config = {
        "journal": "2026-12-22-frequent-stock-rules", "rules": MAIN, "contrasts": CONTRASTS, "hold": HOLD,
        "per_day": PER_DAY, "min_price": MIN_PRICE, "min_volume": MIN_VOLUME,
        "quiet_fall": [QUIET_FALL, LEAST_FALL],
        "filing_rise": [FILING_RISE, LEAST_RISE], "results_days": RESULTS_DAYS, "leaders": LEADERS,
        "group_rise": GROUP_RISE, "rise_noon": RISE_NOON, "noon_names": NOON_NAMES, "fund_rise": FUND_RISE,
        "windows": WINDOWS, "costs": COST_FILE.as_posix(), "account": ACCOUNT, "min_t": MIN_T,
    }  # fmt: skip
    others = {k: books[k]["1x"] for k in [*MAIN[1:], *CONTRASTS]}
    frames = {k: b.rename(index=str).rename_axis("session") for k, b in books.items()}
    frames |= {f"trades_{k}": t.astype({"session": str}) for k, (t, _) in done.items()}
    flat = {f"{k}_{c}": bool(v) for k, own in checks.items() for c, v in own.items()}
    first.register(MAIN[0], "stocks:frequent_rules", config, {"rows": rows}, flat, books[MAIN[0]], others,
                   frames, frames[MAIN[0]], run_id=run_id)  # fmt: skip
    table = pd.DataFrame(rows)
    print(table.round(2).to_string())
    for k, own in checks.items():
        print(k, "passes" if all(own.values()) else "falsified", {c: bool(v) for c, v in own.items()})
    return table


def study(run_id: str) -> None:
    ctx, m, _, done, _ = everything(blind=False)
    bars = ctx.cache.get_bars(["SPY"], m.days[0], END, Timeframe.DAY1, feed=Feed.SIP, offline=True,
                              adjusted=True, actions=ctx.actions)  # fmt: skip
    spy = wide(bars["close"], m.days)["SPY"].pct_change().iloc[1:]
    if spy.isna().any():
        raise SystemExit("SPY has missing sessions")
    spy.index = pd.DatetimeIndex(spy.index)
    verdict(done, m, spy, run_id)


# ---------------------------------------------------------------- made-up data
def made_up(days: int = 40, names: int = 30) -> Market:
    """Mid caps that alternate +1% and -1%, trade $50M a day and file an 8-K on the first session."""
    move = np.where(np.add.outer(np.arange(days), np.arange(names)) % 2 == 0, 0.01, -0.01)
    filed = np.zeros((days, names), dtype=bool)
    filed[0] = True
    results = np.zeros((days, names), dtype=bool)
    results[days // 2] = True
    return Market(
        days=MarketCalendar().sessions(date(2024, 1, 2), date(2026, 1, 2))[:days],
        symbols=[f"S{j:02d}" for j in range(names)], raw=np.full((days, names), 50.0),
        volume=np.full((days, names), 5e7), daily=move.copy(), move=move,
        band=np.full((days, names), MID, dtype=np.int8), formation=np.tile(np.arange(names) / 100, (days, 1)),
        group=np.array([""] * names), filed=filed, results=results,
        filer=np.ones((days, names), dtype=bool),
    )  # fmt: skip


def found(x: np.ndarray) -> set[tuple[int, int]]:
    return {(int(i), int(j)) for i, j in zip(*np.nonzero(np.isfinite(x)), strict=True)}


def check_signals() -> None:
    m = made_up(80)
    move, filed, results = m.move.copy(), m.filed.copy(), m.results.copy()
    move[:, 20:22] /= 100  # takeover targets: their moves are many deviations, but tiny
    move[70] = 0.0
    move[70, 20:22] = [-0.02, 0.005]
    filed[70, 21] = True
    for j in (3, 4, 5, 6):
        move[70, j] = -0.20
    filed[69, 4] = filed[71, 5] = filed[72, 6] = True  # before, on the day of the purchase, too late to know
    for j in (10, 11, 12):
        move[70, j] = 0.15
    filed[70, 10] = filed[70, 11] = True
    results[62, 11] = filed[62, 11] = True
    s = signals(replace(m, move=move, filed=filed, results=results))
    assert found(s["quiet_fall"]) == {(70, 3), (70, 6)}
    assert found(s["fall_with_filing"]) == {(70, 4), (70, 5)}
    assert found(s["filing_rise"]) == {(70, 10)}
    assert found(s["rise_without_filing"]) == {(70, 12)}
    # the score by hand: net of the band's average, over the standard deviation of the 60 days before
    net = -0.20 - np.median(move[70])
    assert np.isclose(s["quiet_fall"][70, 3], -net / np.std(move[10:70, 3], ddof=1))
    # results are due again: the fall may be the next ones
    old = np.zeros_like(results)
    old[70 - REPORT_WITHIN - 1] = True
    assert not found(signals(replace(m, move=move, filed=filed, results=old))["quiet_fall"])
    # a cheap stock, a thin one, a foreign filer and one after a corporate action are left alone
    for change in ("raw", "volume", "filer", "band"):
        x = getattr(m, change).copy()
        x[70, 3] = {"raw": 9.99, "volume": 2e7, "filer": False, "band": 0}[change]
        assert (70, 3) not in found(signals(replace(m, move=move, filed=filed, **{change: x}))["quiet_fall"])


def check_leaders() -> None:
    m = made_up(80)
    band, move, group = m.band.copy(), m.move.copy(), m.group.copy()
    group[:9] = "3674"
    band[:, 5:9] = SMALL
    move[70] = 0.0
    move[70, :5] = 0.05  # five leaders; the market of 26 leaders gains 5% x 5 / 26
    move[70, 5:9] = [0.0, 0.04, -0.02, 0.01]
    s = signals(replace(m, band=band, move=move, group=group))["lagging_small"]
    market_ = 0.25 / 26
    assert found(s[70:71]) == {(0, 5), (0, 7), (0, 8)}  # 4% - 1% is more than half of 5% - 1%
    assert np.isclose(s[70, 7], 0.05 - market_ - (-0.02 - market_))
    band[:, 0] = SMALL  # only four leaders left
    assert not found(signals(replace(m, band=band, move=move, group=group))["lagging_small"][70:71])


def check_truncation() -> None:
    """Signals at the close of row 80 don't change when everything later does (filings from row 82)."""
    rng = np.random.default_rng(3)
    m = made_up(100, 300)
    noise = rng.normal(0, 0.02, m.move.shape) * rng.choice([1, 8], m.move.shape, p=[0.95, 0.05])
    noise[::4, ::2] += 0.05  # every other stock, one industry
    close = pd.DataFrame(50 * np.cumprod(1 + noise, axis=0))
    dollars = pd.DataFrame(rng.random(noise.shape) * 1e8)
    whole = measures(close, dollars)
    other = 7.0 * (1 + np.arange(100) % 5)[:, None] * np.ones(noise.shape)
    changed = measures(
        *(x.where((x.index <= 80)[:, None] & np.ones(x.shape, bool), other) for x in (close, dollars))
    )
    assert all(np.array_equal(whole[k][:81], changed[k][:81], equal_nan=True) for k in whole)
    assert not np.array_equal(whole["move"][81:], changed["move"][81:], equal_nan=True)
    band = np.tile(np.repeat(np.array([LARGE, MID, SMALL], dtype=np.int8), 100), (100, 1))
    m = replace(m, move=noise, daily=noise, band=band, filed=rng.random(m.move.shape) < 0.3,
                group=np.array(["1", "2"] * 150), results=rng.random(m.move.shape) < 0.01)  # fmt: skip
    cut = 80
    later = {}
    for name in ("raw", "volume", "daily", "move", "formation"):
        x = getattr(m, name).copy()
        x[cut + 1 :] = rng.random(x[cut + 1 :].shape) * 60
        later[name] = x
    for name, first_row in (("filed", cut + 2), ("results", cut + 1), ("filer", cut + 1), ("band", cut + 1)):
        x = getattr(m, name).copy()
        x[first_row:] = rng.integers(0, 2, x[first_row:].shape).astype(x.dtype)
        later[name] = x
    a, b = signals(m), signals(replace(m, **later))
    for rule in a:
        assert np.array_equal(a[rule][: cut + 1], b[rule][: cut + 1], equal_nan=True), rule
        assert np.isfinite(a[rule][: cut + 1]).sum() > 0, rule
    # choosing and the control use nothing later than the purchase either
    x = a["quiet_fall"]
    one = choose(m, x, 0)
    two = choose(replace(m, daily=later["daily"]), x, 0)
    assert one.equals(two)


def check_trades() -> None:
    m = made_up(20, 30)
    strength = np.full(m.raw.shape, np.nan)
    strength[5, [1, 2, 3]] = [3, 5, 4]  # two a session: S02, S03
    strength[6, [2, 7]] = [9, 1]  # S02 is held: S07 alone
    strength[11, 2] = 1  # sold at the close of row 11: free again
    raw = m.raw.copy()
    strength[7, 8], raw[8, 8] = 1, np.nan  # did not trade when it should be bought
    daily = np.zeros(m.daily.shape)
    daily[6, 2] = 0.5  # the purchase is at this session's close: not ours
    daily[7:12, 2] = [0.10, -0.05, 0, 0, 0.02]
    daily[12, 2] = 0.7  # after the sale
    daily[7, :] += np.where(np.arange(30) == 2, 0, 0.01)
    m = replace(m, raw=raw, daily=daily)
    picks = choose(m, strength, 0)
    assert [(i, j) for i, j in zip(picks["i"], picks["j"], strict=True)] == [(5, 2), (5, 3), (6, 7), (11, 2)]
    t = follow(m, picks, strength, np.full(m.raw.shape, 5e-4))
    assert np.allclose(t.loc[0, [f"own{n}" for n in range(1, 6)]].astype(float), [0.10, -0.05, 0, 0, 0.02])
    # tenths of 30 stocks by past return: S00 to S02 is the lowest, and S01, S02 have a signal
    assert np.isclose(t.loc[0, "control1"], daily[7, 0])
    b = book(t.iloc[:1], m.days, 0)
    at = b.loc[pd.Timestamp(m.days[7])]
    assert np.allclose([at["gross"], at["1x"], at["2x"]], [0.01, 0.01 - 5e-5, 0.01 - 1e-4])
    assert np.isclose(at["edge"], 0.01 - 0.001 - 5e-5)
    sold = b.loc[pd.Timestamp(m.days[11])]
    assert np.isclose(sold["1x"], 0.002 - 5e-5 - 0.1 * 0.01 / 100)
    assert b["invested"].sum() == 0.5
    assert b.loc[pd.Timestamp(m.days[12]), "gross"] == 0


def check_prices() -> None:
    """A split, a dividend, a halt and a delisting while held."""
    days = MarketCalendar().sessions(date(2024, 1, 2), date(2024, 1, 11))
    stamp = pd.DatetimeIndex([pd.Timestamp(d, tz=NY).tz_convert("UTC") for d in days], name="timestamp")
    close = {"SPLT": [100, 100, 51, 51, 51, 51, 51, 51], "DIVI": [50, 50, 49, 49, 49, 49, 49, 49],
             "HALT": [20, 20, np.nan, np.nan, 10, 10, 10, 10],
             "DEAD": [10, 10, 10, *[np.nan] * 5]}  # fmt: skip
    frames = []
    for s, values in close.items():
        x = pd.Series(values, stamp, dtype=float).dropna()
        frame = pd.DataFrame(dict.fromkeys(("open", "high", "low", "close", "vwap"), x)).assign(volume=100.0)
        frames.append(frame.set_index(pd.Index([s] * len(x), name="symbol"), append=True))
    actions = pd.DataFrame({"symbol": ["SPLT", "DIVI"], "ex_date": [days[2]] * 2,
                            "kind": ["split", "dividend"], "ratio": [2.0, 1.0],
                            "amount": [0.0, 1.0]})  # fmt: skip
    raw, adjusted, dollars = tables(pd.concat(frames), actions, days)
    endings = pd.DataFrame({"symbol": ["DEAD"], "last_session": [days[2]], "loss": [0.3]})
    settled = settle(adjusted, endings)
    r = settled / settled.shift(1) - 1
    assert (raw.at[days[1], "SPLT"], dollars.at[days[1], "SPLT"]) == (100, 10_000)
    assert np.isclose(r.at[days[2], "SPLT"], 0.02)  # 100 becomes two shares at 51
    assert np.isclose(r.at[days[2], "DIVI"], 0.0)  # 50 becomes 49 and a dollar
    assert np.allclose(r["HALT"].iloc[2:5], [0, 0, -0.5])
    assert np.allclose(r["DEAD"].iloc[3:6], [-0.3, 0, 0])  # the loss once, then cash


def check_filings() -> None:
    days = [date(2024, 7, 2), date(2024, 7, 3), date(2024, 7, 5)]  # the 3rd closes at 13:00
    calendar = MarketCalendar()
    limits = pd.DatetimeIndex([pd.Timestamp(calendar.open_close(d)[1]) - BEFORE_CLOSE for d in days])
    at = ["2024-07-02 15:45", "2024-07-02 15:46", "2024-07-03 12:45", "2024-07-03 12:46", "2024-07-05 15:46"]
    e = pd.DataFrame({"symbol": ["A", "A", "B", "B", "A"],
                      "at": pd.to_datetime(at).tz_localize(NY).tz_convert("UTC")})  # fmt: skip
    rows = by_session(e, limits)
    assert rows.tolist() == [0, 1, 1, 2, 3]
    assert flags(e, rows, ["A", "B"], (3, 2)).tolist() == [[True, False], [True, True], [False, True]]
    x = np.array([[False], [True], [False], [False]])
    assert near(x, 1, 1).ravel().tolist() == [True, True, True, False]
    assert near(x, 2, 0).ravel().tolist() == [False, True, True, True]


def check_funds() -> None:
    old = ["TSLL|Direxion Daily TSLA Bull 1.5X Shares|P", "NVDS|AXS 1.25X NVDA Bear Daily ETF|Q",
           "SOXL|Direxion Daily Semiconductor Bull 3x Shares|P", "X"]  # fmt: skip
    new = ["TSLT|T-REX 2X Long Tesla Daily Target ETF|Z", "CONL|GraniteShares 2x Long COIN Daily ETF|Q",
           "NVDQ|T-Rex 2X Inverse NVIDIA Daily Target ETF|Z",
           "AVGX|Defiance Daily Target 2X Long AVGO ETF|Q",
           "SPYB|Tradr 2X Long SPY Weekly ETF|Z"]  # fmt: skip
    assert parse_funds({"20240427": new, "20221007": old}) == {
        "TSLA": "20221007", "COIN": "20240427", "AVGO": "20240427"}  # fmt: skip


def check_day() -> None:
    clock = [("12:49", 1, 7), ("12:52", 1, 101), ("12:54", 1, 102), ("12:55", 9, 9), ("13:01", 103, 1),
             ("13:02", 9, 9), ("15:24", 1, 106), ("15:25", 9, 9), ("15:36", 9, 9)]  # fmt: skip
    index = pd.DatetimeIndex([pd.Timestamp(f"2024-07-05 {c}", tz=NY).tz_convert("UTC") for c, _, _ in clock])
    r = reduce(pd.DataFrame({"open": [o for _, o, _ in clock], "close": [c for _, _, c in clock]}, index))
    assert r.iloc[0][["noon", "noon_buy", "late"]].tolist() == [102, 103, 106]
    assert np.isnan(r.iloc[0]["late_buy"])

    day, rest = date(2024, 7, 5), {"sd": 0.01, "mapped": True, "noon_cost": 7e-4, "late_cost": 6e-4}
    p = pd.DataFrame(
        [("A", 100, 104, 110, 107, 110, 112.2, True, True),
         ("B", 100, 103, 100, 105, 100, 99.0, False, False),
         ("C", 100, 100, 100, 104, 100, 101.0, True, True),
         ("D", 100, 101, 100, 100, 100, 100.0, True, False)],
        columns=["symbol", "previous", "noon", "noon_buy", "late", "late_buy", "close", "filed", "fund"],
    ).assign(session=day, **rest)  # fmt: skip
    t = within_day(p)
    # average move at noon 2%: A +2 deviations, B +1, C -2, D -1
    noon, slots = t["noon_filing"]
    assert (noon["symbol"].tolist(), slots) == (["A"], 5)
    assert np.isclose(noon["own"].iloc[0], 0.02)
    assert np.isclose(noon["control"].iloc[0], (0.02 - 0.01 + 0.01 + 0) / 4)
    assert np.isclose(noon["cost"].iloc[0], 7e-4 + 0.01 / 200)
    assert t["noon_no_filing"][0]["symbol"].tolist() == ["B"]
    assert t["fund_close"][0]["symbol"].tolist() == ["A"]  # C rose too, but less
    assert np.isclose(t["fund_close"][0]["cost"].iloc[0], 6e-4 + 0.01 / 1000)
    assert t["close_no_fund"][0]["symbol"].tolist() == ["B"]
    # prices after the decision change no choice; without a purchase price the slot stays in cash
    blind = within_day(blinded(p))
    assert all(blind[k][0]["symbol"].tolist() == t[k][0]["symbol"].tolist() for k in t)
    assert all((blind[k][0]["own"] == 0).all() for k in t)
    late = p.assign(close=p["close"].iloc[::-1].to_numpy(), noon_buy=1.0, late_buy=1.0)
    assert all(within_day(late)[k][0]["symbol"].tolist() == t[k][0]["symbol"].tolist() for k in t)
    assert within_day(p.assign(late_buy=np.nan))["fund_close"][0].empty
    b = day_book(noon, slots, [day, date(2024, 7, 8)])
    assert np.allclose(b["1x"], [(0.02 - 7.5e-4) / 5, 0])
    assert np.allclose(b["edge2"], [(0.02 - 0.005 - 1.5e-3) / 5, 0])


def check_costs() -> None:
    table = load_config(COST_FILE, TieredCosts)
    volume, price = np.array([2e8, 6e7, 3e7, np.nan]), np.array([60.0, 60.0, 20.0, 60.0])
    assert np.allclose(1e4 * column_of(table, volume, price, before_close=5), [1, 3, 4, 101])
    assert np.allclose(1e4 * column_of(table, volume, price, before_close=30), [2, 6, 6, 114])
    assert np.allclose(1e4 * column_of(table, volume, price, after_open=60), [3, 6, 9, 127])


def check_verdict() -> None:
    """The whole table on random prices with one real effect, the registry replaced by a list."""
    rng = np.random.default_rng(5)
    days = [d for d in MarketCalendar().sessions(date(2016, 3, 1), END) if d >= date(2016, 3, 1)]
    shape = (len(days), 30)
    move = rng.normal(0, 0.01, shape)
    strength = np.where(rng.random(shape) < 0.05, 1.0, np.nan)
    planted = move.copy()
    for i, j in zip(*np.nonzero(np.isfinite(strength)), strict=True):
        planted[i + 2 : i + 7, j] += 0.002
    m = replace(made_up(len(days)), days=days, daily=move, move=move)
    begin = days.index(START)
    sessions = [d for d in days if d >= MINUTES_START]
    done: dict[str, tuple[Any, ...]] = {}
    for rule in (*DAILY, *CONTRASTS[:2]):
        x = replace(m, daily=planted) if rule == "quiet_fall" else m
        done[rule] = (follow(x, choose(x, strength, begin), strength, np.full(shape, 4e-4)), PER_DAY * HOLD)
    for rule in ("noon_filing", "fund_close", *CONTRASTS[2:]):
        done[rule] = (pd.DataFrame({"session": sessions, "symbol": "A", "strength": 1.0, "control": 0.0,
                                    "own": rng.normal(0, 0.01, len(sessions)), "cost": 7e-4}), 1)  # fmt: skip
    spy = pd.Series(rng.normal(4e-4, 0.01, len(days)), pd.DatetimeIndex(days))
    logged: list[Any] = []

    def keep(*a: Any, run_id: str) -> None:
        logged.append((a, run_id))

    with patch.object(first, "register", keep), redirect_stdout(StringIO()):
        table = verdict(done, m, spy, "an-id")
    ((args, run_id),) = logged
    assert run_id == "an-id"
    assert len(args[6]) + 1 == len(MAIN) + len(CONTRASTS)  # nine trials
    assert {k for k, v in args[4].items() if not v} & {
        f"quiet_fall_{c}" for c in judge(table["quiet_fall"])
    } == set()
    assert not all(v for k, v in args[4].items() if k.startswith("filing_rise"))
    # 5 days of 20 bps against a control that mostly holds stocks without a signal
    assert 60 < table.at["edge_gross_bps", "quiet_fall"] < 110
    assert np.isclose(table.at["cost_bps", "quiet_fall"], 9)
    good = {"edge_day_bps": 1, "edge_t": 2.6, "edge2_day_bps": 1, "edge_early_bps": 1, "edge_late_bps": 1,
            "alpha_day_bps": 1}  # fmt: skip
    assert all(judge(good).values())
    assert not judge({**good, "edge_t": 2.57})["1_edge"]
    assert not judge({**good, "edge_early_bps": -1})["3_both_halves"]


def main() -> None:
    if research_cutoff(date.today(), load_system_config().evaluator.research_cutoff_months) < END:
        raise SystemExit("END is past the research cutoff")
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    parts: list[Callable[[], None]] = [
        check_signals, check_leaders, check_truncation, check_trades, check_prices, check_filings,
        check_funds, check_day, check_costs, check_verdict,
    ]  # fmt: skip
    if command == "check":
        for part in parts:
            part()
        print("ok")
    elif command == "count":
        count()
    elif command == "study":
        study(sys.argv[2] if len(sys.argv) > 2 else "")
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
