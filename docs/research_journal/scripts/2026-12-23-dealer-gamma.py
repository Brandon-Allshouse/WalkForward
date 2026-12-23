"""Does the last half hour follow the day when option dealers are short? (journal 2026-12-23-dealer-gamma)

Run with the main checkout as the working directory (it holds `data/` and `experiments/`):

    python <this script> check      # made-up data with hand-computed answers; no files of ours
    python <this script> build      # dealer gamma of every session; prints the coverage table for the entry
    python <this script> study      # once: returns, verdict, five trials and one run in the registry
    python <this script> register   # only if the registry was locked during `study`
    python <this script> report     # prints the stored result

Order: commit, build, put the table into the entry, commit, study.
Offline, no broker, no orders. The rules are the constants below, part of the pre-registration.
"""

import hashlib
import importlib.util
import json
import math
import sqlite3
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Sequence
from datetime import date
from pathlib import Path
from types import ModuleType
from typing import Any
from unittest.mock import patch

import numpy as np
import pandas as pd
import pyarrow as pa  # type: ignore[import-untyped]
from scipy.stats import norm

from walkforward.config import load_system_config
from walkforward.data.bars import NY, Feed, Timeframe
from walkforward.data.calendar import MarketCalendar
from walkforward.data.service import open_data
from walkforward.research.registry import Registry, new_run_id
from walkforward.research.splits import research_cutoff

ENTRY = "2026-12-23-dealer-gamma"
CHAINS = Path("data/options/eod_public/repo")
OWN = Path("data/dealer_gamma")
FUNDS = ["SPY", "QQQ", "IWM"]
START, END, HALF = date(2016, 1, 5), date(2025, 12, 31), "2021"
FIRST_CHAIN = 2014  # a year and more of dealer gamma before the first trade, for the reserve rule
MAX_DAYS = 365  # calendar days to expiry
MIN_STRIKES, MIN_EXPIRIES = 100, 3  # a chain with fewer usable ones isn't used
SHARE = (0.15, 0.85)  # days with negative gamma: outside, the reserve rule replaces the sign
LOOK_BACK = 252
DECIDE, BUY, SELL, SHUT = 15 * 60 + 29, 15 * 60 + 30, 15 * 60 + 59, 16 * 60  # minutes, New York time
COST = 1e-4  # a side
MIN_T, LAGS = 2.5, 5
MAIN = "dealer_gamma_SPY"
KEY = ["date", "expiration", "strike"]
ATTEMPTS, PAUSE = 20, 15  # seconds between two tries if another job holds the registry
pa.set_cpu_count(3)


def load(name: str, file: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(file))
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------- dealer gamma
def black_vol(price: np.ndarray, f: np.ndarray, k: np.ndarray, t: np.ndarray, sign: np.ndarray) -> np.ndarray:
    """Black-76 volatility by bisection between 1% and 400%, without discounting."""
    low, high = np.full(len(price), 0.01), np.full(len(price), 4.0)
    for _ in range(30):
        vol = (low + high) / 2
        d1 = np.log(f / k) / (vol * np.sqrt(t)) + vol * np.sqrt(t) / 2
        value = sign * (f * norm.cdf(sign * d1) - k * norm.cdf(sign * (d1 - vol * np.sqrt(t))))
        low, high = np.where(value < price, vol, low), np.where(value < price, high, vol)
    out: np.ndarray = (low + high) / 2
    return out


def pairs(d: pd.DataFrame) -> pd.DataFrame:
    """One row a day, expiry and strike: middle price and open interest of the call and of the put."""
    d = d.drop_duplicates([*KEY, "type"])
    days = (pd.to_datetime(d["expiration"]) - pd.to_datetime(d["date"])).dt.days
    d = d[days.between(1, MAX_DAYS)].assign(days=days)
    fine = (d["bid"] > 0) & (d["ask"] > d["bid"])
    d = d.assign(mid=((d["bid"] + d["ask"]) / 2).where(fine))
    sides = [
        d.loc[d["type"] == side, [*KEY, "days", "mid", "open_interest"]].rename(
            columns={"mid": f"mid_{side}", "open_interest": f"oi_{side}"}
        )
        for side in ("call", "put")
    ]
    x = sides[0].merge(sides[1], on=[*KEY, "days"], how="outer")
    return x.fillna({"oi_call": 0, "oi_put": 0})


def with_gamma(x: pd.DataFrame) -> pd.DataFrame:
    """Adds the forward of each expiry (put-call parity at the strike where call and put cost the most alike)
    and gamma per share, from the option that is out of the money. Rows without a quote there drop out."""
    both = x.dropna(subset=["mid_call", "mid_put"])
    both = both.assign(gap=(both["mid_call"] - both["mid_put"]).abs()).sort_values(["gap", "strike"])
    a = both.drop_duplicates(["date", "expiration"])
    a = a.assign(forward=a["strike"] + a["mid_call"] - a["mid_put"])
    x = x.merge(a[["date", "expiration", "forward"]], on=["date", "expiration"])
    call = x["strike"] >= x["forward"]
    x = x.assign(price=x["mid_call"].where(call, x["mid_put"]), sign=np.where(call, 1.0, -1.0))
    x = x.dropna(subset=["price"])
    f, k, t = (x[c].to_numpy(dtype=float) for c in ("forward", "strike", "days"))
    t = t / 365
    vol = black_vol(x["price"].to_numpy(dtype=float), f, k, t, x["sign"].to_numpy())
    d1 = np.log(f / k) / (vol * np.sqrt(t)) + vol * np.sqrt(t) / 2
    return x.assign(gamma=norm.pdf(d1) / (f * vol * np.sqrt(t)))


def dealer_gamma(d: pd.DataFrame) -> pd.DataFrame:
    """By day of the chain: dealers' gamma, bought calls less sold puts (equations 13 to 15 of the paper)."""
    x = with_gamma(pairs(d))
    shares = 100 * x["forward"]
    x = x.assign(
        net=x["gamma"] * (x["oi_call"] - x["oi_put"]) * shares,
        size=(x["oi_call"] + x["oi_put"]) * shares,
    )
    g = x.groupby("date")
    out = pd.DataFrame(
        {"net": g["net"].sum(), "size": g["size"].sum(), "strikes": g.size(),
         "expiries": g["expiration"].nunique()}
    )  # fmt: skip
    ok = (out["strikes"] >= MIN_STRIKES) & (out["expiries"] >= MIN_EXPIRIES) & (out["size"] > 0)
    return out[ok]


def known(g: pd.DataFrame, days: Sequence[date]) -> pd.DataFrame:
    """Dealer gamma known on each session: from the chain of the session before, never an older one."""
    x = g.reindex([str(d) for d in days]).shift(1)
    x["scaled"] = x["net"] / x["size"]
    have = x["scaled"].dropna()
    # the median of the 252 usable values before this one
    x["median"] = have.rolling(LOOK_BACK).median().shift(1).reindex(x.index)
    return x


def counted(x: pd.DataFrame, start: str) -> tuple[pd.Series, str]:
    """1 on days with short dealers, 0 on the others, missing without a chain; and which rule decided."""
    net = x["net"][x.index >= start].dropna()
    negative = float((net < 0).mean())
    if SHARE[0] <= negative <= SHARE[1]:
        return (x["net"] < 0).astype(float).where(x["net"].notna()), "sign"
    below = (x["scaled"] < x["median"]).astype(float)
    return below.where(x["scaled"].notna() & x["median"].notna()), "median"


# ---------------------------------------------------------------- build
def chain_file(fund: str, year: int) -> Path:
    return CHAINS / fund.lower() / f"options_{year}.parquet"


def year_gamma(fund: str, year: int) -> pd.DataFrame:
    columns = [*KEY, "type", "bid", "ask", "open_interest"]
    return dealer_gamma(pd.read_parquet(chain_file(fund, year), columns=columns))


def sessions(calendar: MarketCalendar) -> list[date]:
    return calendar.sessions(date(FIRST_CHAIN, 1, 2), END)


def full_day(calendar: MarketCalendar, d: date) -> bool:
    shut = calendar.open_close(d)[1].tz_convert(NY)
    return bool(shut.hour * 60 + shut.minute == SHUT)


def build() -> None:
    if (OWN / "ran.txt").exists():
        raise SystemExit("the study has run: its signals stay as they were")
    OWN.mkdir(parents=True, exist_ok=True)
    began, calendar = time.time(), MarketCalendar()
    days = sessions(calendar)
    for fund in FUNDS:
        parts = []
        for year in range(FIRST_CHAIN, END.year + 1):
            parts.append(year_gamma(fund, year))
            print(f"{time.time() - began:.0f} s: {fund} {year}, {len(parts[-1])} chains", flush=True)
        x = known(pd.concat(parts), days)
        x["short"], rule = counted(x, str(START))
        x["full_day"] = [full_day(calendar, d) for d in days]
        x["rule"], x["script"] = rule, script_hash()
        x.to_parquet(OWN / f"signal-{fund}.parquet")
    print("\nThis table goes into the entry, word for word:\n\n" + "\n".join(coverage(read_signals(OWN))))


def script_hash() -> str:
    """SHA-256 of this file, whatever its line endings."""
    return hashlib.sha256(Path(__file__).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def read_signals(folder: Path) -> dict[str, pd.DataFrame]:
    files = {fund: folder / f"signal-{fund}.parquet" for fund in FUNDS}
    if not all(f.exists() for f in files.values()):
        raise SystemExit("run build first")
    return {fund: pd.read_parquet(f) for fund, f in files.items()}


def coverage(signals: dict[str, pd.DataFrame]) -> list[str]:
    """The lines of the entry's coverage table: counts of days, no price and no return."""
    parts = {f: x[(x.index >= str(START)) & x["full_day"]] for f, x in signals.items()}
    rules = ", ".join(f"{f} {x['rule'].iloc[0]}" for f, x in parts.items())
    lines = [
        f"Rule that decides which days count: {rules}. "
        "In each cell: days with a chain / gamma below zero / counted.",
        "",
        "| Year | Full sessions | " + " | ".join(FUNDS) + " |",
        "|---" * (2 + len(FUNDS)) + "|",
    ]
    for year in [*sorted(set(parts[FUNDS[0]].index.str[:4])), ""]:
        some = [x[x.index.str.startswith(year)] for x in parts.values()]
        cells = [f"{x['net'].count():,} / {(x['net'] < 0).sum():,} / {int(x['short'].sum()):,}" for x in some]
        lines.append(f"| {year or 'All'} | {len(some[0]):,} | " + " | ".join(cells) + " |")
    return lines


# ---------------------------------------------------------------- returns
def half_hours(minutes: pd.DataFrame, factor: pd.Series, full: pd.Series) -> pd.DataFrame:
    """By session: the move from the last close to 15:30, and what 15:30 to 15:59 earned.

    `minutes`: raw bars with New York `day` (ISO) and `minute`; `factor`: adjusted over raw daily close.
    """
    regular = minutes[(minutes["minute"] >= 570) & (minutes["minute"] < SHUT)].sort_values(["day", "minute"])
    last = regular.groupby("day")["close"].last()
    at = regular.set_index(["day", "minute"])

    def price(minute: int, column: str) -> pd.Series:
        s = at.xs(minute, level="minute")[column]
        return s.reindex(last.index)

    f = factor.reindex(last.index)
    close = last * f
    out = pd.DataFrame(
        {
            "move": price(DECIDE, "close") * f / close.shift(1) - 1,
            "gain": price(SELL, "open") / price(BUY, "open") - 1,
            "to_close": last / price(BUY, "open") - 1,
            "sigma": close.pct_change().rolling(20).std().shift(1),
        }
    )
    return out[full.reindex(out.index).fillna(False).to_numpy(dtype=bool)]


def newey_west(y: np.ndarray, m: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Coefficients of `y` on the columns of `m`, and their t values with 5 lags."""
    bread = np.linalg.inv(m.T @ m)
    coef = bread @ m.T @ y
    u = m * (y - m @ coef)[:, None]
    meat = u.T @ u
    for k in range(1, LAGS + 1):
        g = u[k:].T @ u[:-k]
        meat += (1 - k / (LAGS + 1)) * (g + g.T)
    return coef, coef / np.sqrt(np.diag(bread @ meat @ bread))


def mean_t(r: pd.Series) -> float:
    if not r.any():
        return 0.0
    return float(newey_west(r.to_numpy(dtype=float), np.ones((len(r), 1)))[1][0])


def traded(h: pd.DataFrame, take: pd.Series, side: int = 0) -> pd.DataFrame:
    """One row a session: position (+1, -1 or 0) and the return before costs, at 1x and at 2x; 0 without a
    trade. `side`: +1 or -1 for only the purchases or only the short sales."""
    position = np.sign(h["move"]).where(take.reindex(h.index) == 1, 0.0)
    position = position.where(h["move"].notna() & h["gain"].notna(), 0.0)
    if side:
        position = position.where(position == side, 0.0)
    gross = (position * h["gain"]).fillna(0.0)
    cost = 2 * COST * position.abs()
    return pd.DataFrame({"position": position, "gross": gross, "1x": gross - cost, "2x": gross - 2 * cost})


def describe(d: pd.DataFrame) -> dict[str, float]:
    on = d[d["position"] != 0]
    early = on.index < HALF
    return {
        "trades": len(on), "sessions": len(d), "gross_bps": 1e4 * on["gross"].mean(),
        "gross_t": mean_t(d["gross"]), "net_bps": 1e4 * on["1x"].mean(), "net_t": mean_t(d["1x"]),
        "net2_bps": 1e4 * on["2x"].mean(), "net_2016_2020": 1e4 * on.loc[early, "1x"].mean(),
        "net_2021_2025": 1e4 * on.loc[~early, "1x"].mean(), "right": float((on["gross"] > 0).mean()),
        "noise_bps": 1e4 * on["gross"].std(),
    }  # fmt: skip


def judge(rows: dict[str, dict[str, float]]) -> dict[str, bool]:
    spy = rows["SPY"]
    checks = {
        "net_t_at_least_2.5": spy["net_t"] >= MIN_T,
        "cost_stress": spy["net2_bps"] > 0,
        "both_halves": spy["net_2016_2020"] > 0 and spy["net_2021_2025"] > 0,
        "QQQ_before_costs": rows["QQQ"]["gross_bps"] > 0,
        "IWM_before_costs": rows["IWM"]["gross_bps"] > 0,
        "purchases_alone": rows["SPY buys only"]["net_bps"] > 0,
    }
    return {name: bool(good) for name, good in checks.items()}


def verdict(rows: dict[str, dict[str, float]], checks: dict[str, bool]) -> str:
    if all(checks.values()):
        return "LEAD"
    if rows["SPY"]["gross_t"] >= MIN_T:
        return "THE EFFECT IS THERE, TOO SMALL TO TRADE"
    return "CLOSED"


def experiment(
    hours: dict[str, pd.DataFrame], short: dict[str, pd.Series]
) -> tuple[dict[str, dict[str, float]], pd.DataFrame, dict[str, float]]:
    """Rows of the table, daily returns of the five trials, and figures that aren't judged."""
    h, s = hours["SPY"], short["SPY"]
    tables = {fund: traded(hours[fund], short[fund]) for fund in FUNDS}
    tables["SPY other days"] = traded(h, 1 - s)
    tables["SPY buys only"] = traded(h, s, 1)
    rows = {name: describe(t) for name, t in tables.items()}
    rows["SPY sales only"] = describe(traded(h, s, -1))
    rows["SPY to the close"] = describe(traded(h.assign(gain=h["to_close"]), s))
    for year, part in tables["SPY"].groupby(tables["SPY"].index.str[:4]):
        rows[f"SPY {year}"] = describe(part)
    daily = tables["SPY"][["1x", "2x"]].copy()
    for name in ("QQQ", "IWM", "SPY other days", "SPY buys only"):
        daily[name] = tables[name]["1x"].reindex(daily.index, fill_value=0.0)

    on = h[(s.reindex(h.index) == 1) & h["move"].notna() & h["gain"].notna()]
    coef, t = newey_west(on["gain"].to_numpy(), np.column_stack([np.ones(len(on)), on["move"]]))
    a, b = (tables[n].loc[tables[n]["position"] != 0, "gross"] for n in ("SPY", "SPY other days"))
    gap = a.mean() - b.mean()
    extra = {
        "slope_pct": 100 * float(coef[1]), "slope_t": float(t[1]), "slope_published_pct": 6.63,
        "difference_bps": 1e4 * float(gap),
        "difference_t": float(gap / math.sqrt(a.var() / len(a) + b.var() / len(b))),
        "share_above_one_sigma": float((on["move"].abs() > on["sigma"]).mean()),
        "no_chain": int(s.reindex(h.index).isna().sum()),
        "no_bars": int((h["move"].isna() | h["gain"].isna()).sum()),
    }  # fmt: skip
    return rows, daily, extra


def read_hours(signals: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    system = load_system_config()
    if research_cutoff(date.today(), system.evaluator.research_cutoff_months) < END:
        raise SystemExit("END is past the research cutoff")
    ctx = open_data(system, None, offline=True)  # on the host: a private copy of the manifest
    out = {}
    for fund in FUNDS:
        first = ctx.calendar.offset_sessions(START, -1)
        b = ctx.cache.get_bars([fund], first, END, Timeframe.MIN1, feed=Feed.SIP, offline=True)
        t = pd.DatetimeIndex(b.index.get_level_values("timestamp")).tz_convert(NY)
        b = b.assign(day=t.strftime("%Y-%m-%d"), minute=t.hour * 60 + t.minute)
        raw = ctx.cache.get_bars([fund], first, END, Timeframe.DAY1, feed=Feed.SIP, offline=True)
        adjusted = ctx.cache.get_bars(
            [fund],
            first,
            END,
            Timeframe.DAY1,
            feed=Feed.SIP,
            offline=True,
            adjusted=True,
            actions=ctx.actions,
        )
        days = pd.DatetimeIndex(raw.index.get_level_values("timestamp")).tz_convert(NY).strftime("%Y-%m-%d")
        factor = pd.Series((adjusted["close"] / raw["close"]).to_numpy(), index=days)
        h = half_hours(b, factor, signals[fund]["full_day"])
        if len(h) != int(signals[fund]["full_day"].loc[str(first) :].sum()):
            raise SystemExit(f"{fund}: minute bars are missing for whole sessions")
        out[fund] = h[h.index >= str(START)]
    ctx.close()
    return out


# ---------------------------------------------------------------- the one run
def committed() -> str:
    """The commit that holds the entry and this script unchanged; stops without one."""
    here = Path(__file__).resolve()

    def git(*ask: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["git", *ask], cwd=here.parent, capture_output=True, text=True, check=False)

    for f in (here, here.parents[1] / f"{ENTRY}.md"):
        for ask in (["ls-files", "--error-unmatch"], ["diff", "--quiet", "HEAD", "--"]):
            if git(*ask, str(f)).returncode:
                raise SystemExit("commit the entry and this script first")
    return git("rev-parse", "HEAD").stdout.strip()


def write(path: Path, content: dict[str, Any]) -> None:
    part = path.with_suffix(".tmp")
    part.write_text(json.dumps(content, indent=1, default=float), encoding="utf-8")
    part.replace(path)


def start_once(folder: Path, commit: str) -> None:
    ran = folder / "ran.txt"
    if ran.exists():
        raise SystemExit("this study has already run: see `report`")
    ran.write_text(f"started {pd.Timestamp.now(tz='UTC')}, {commit}\n", encoding="utf-8")


def ready(signals: dict[str, pd.DataFrame], entry: str) -> None:
    """Stops unless this very script built the signals and the entry holds their coverage table."""
    if any(set(x["script"]) != {script_hash()} for x in signals.values()):
        raise SystemExit("the signals were built by another version of this script: run build again")
    written = {line.strip() for line in entry.splitlines()}
    if not all(line in written for line in coverage(signals)):
        raise SystemExit("the entry doesn't hold the coverage table that build prints: add it and commit")


def study() -> None:
    commit = committed()
    if (OWN / "ran.txt").exists():
        raise SystemExit("this study has already run: see `report`")
    signals = read_signals(OWN)
    ready(signals, Path(__file__).resolve().parents[1].joinpath(f"{ENTRY}.md").read_text(encoding="utf-8"))
    hours = read_hours(signals)  # a technical fault up to here doesn't use up the run
    start_once(OWN, commit)
    rows, daily, extra = experiment(hours, {f: x["short"] for f, x in signals.items()})
    save(OWN, commit, rows, daily, extra, {f: str(x["rule"].iloc[0]) for f, x in signals.items()})
    try:
        finish(OWN)
    finally:
        report(OWN)


def save(
    folder: Path, commit: str, rows: dict[str, dict[str, float]], daily: pd.DataFrame,
    extra: dict[str, float], rules: dict[str, str],
) -> None:  # fmt: skip
    """Everything the registration needs, with the run's id: a repeated one logs no trial twice."""
    config = {
        "journal": ENTRY, "rule": rules, "start": str(START), "end": str(END), "max_days": MAX_DAYS,
        "share": SHARE, "look_back": LOOK_BACK, "cost": COST, "min_t": MIN_T, "lags": LAGS,
        "min_strikes": MIN_STRIKES, "min_expiries": MIN_EXPIRIES,
    }  # fmt: skip
    digest = hashlib.sha256(json.dumps(config, sort_keys=True, default=str).encode()).hexdigest()
    checks = judge(rows)
    daily.to_parquet(folder / "daily.parquet")
    write(folder / "result.json", {
        "run_id": new_run_id(digest), "registered": False, "commit": commit, "config": config,
        "verdict": verdict(rows, checks), "rows": rows, "checks": checks, "extra": extra,
    })  # fmt: skip


def in_registry(registry: Registry, run_id: str) -> bool:
    runs = registry.runs()
    return not runs.empty and run_id in set(runs["run_id"])


def finish(folder: Path, made_up_registry: Path | None = None) -> None:
    """Five trials and one run in the registry, from the stored result; what is there already is skipped."""
    r = json.loads((folder / "result.json").read_text(encoding="utf-8"))
    daily = pd.read_parquet(folder / "daily.parquet")
    system: Any = load_system_config()
    options: Any = load("options_study", "2026-12-22-options-study.py")
    if made_up_registry is not None:
        paths = {"registry": made_up_registry / "registry.db", "runs_dir": made_up_registry / "runs"}
        system = system.model_copy(update={"research": system.research.model_copy(update=paths)})
    options.load_system_config = lambda: system
    options.git_commit = lambda: r["commit"]
    names = {"QQQ": "QQQ", "IWM": "IWM", "SPY other days": "SPY_other_days", "SPY buys only": "SPY_buys_only"}
    others = {f"dealer_gamma_{label}": daily[column] for column, label in names.items()}
    for attempt in range(1, ATTEMPTS + 1):
        try:
            if not in_registry(Registry(system.research.registry), r["run_id"]):
                options.register(
                    MAIN, "etf:dealer_gamma", r["config"], {"rows": r["rows"], **r["extra"]}, r["checks"],
                    daily[["1x", "2x"]], others, {}, daily, r["run_id"],
                )  # fmt: skip
            break
        except sqlite3.OperationalError as error:
            print(f"registry: {error} (attempt {attempt} of {ATTEMPTS})", flush=True)
            if attempt == ATTEMPTS:
                raise
            time.sleep(PAUSE)
    write(folder / "result.json", {**r, "registered": True})


def report(folder: Path) -> None:
    path = folder / "result.json"
    if not path.exists():
        started = (folder / "ran.txt").exists()
        raise SystemExit("the study was started but has no result" if started else "no result yet")
    r = json.loads(path.read_text(encoding="utf-8"))
    print(pd.DataFrame(r["rows"]).T.round(2).to_string())
    print(json.dumps(r["extra"], indent=1))
    for name, good in r["checks"].items():
        print(f"{'holds' if good else 'FAILS':6} {name}")
    print(f"rule: {r['config']['rule']}\nrun {r['run_id']}: {r['verdict']}")
    buys = r["rows"]["SPY buys only"]
    print(
        f"purchases alone, the part we could trade: {buys['net_bps']:.2f} bps after costs, "
        f"t {buys['net_t']:.2f}"
    )
    if not r["registered"]:
        print("NOT IN THE REGISTRY YET: run `register` before anything is written about this result")


# ---------------------------------------------------------------- check
def fair(f: float, k: float, t: float, vol: float, call: bool) -> float:
    """Black-76 price written a second time, without the functions above."""

    def below(z: float) -> float:
        return 0.5 * (1 + math.erf(z / math.sqrt(2)))

    s = vol * math.sqrt(t)
    d1 = math.log(f / k) / s + s / 2
    value = f * below(d1) - k * below(d1 - s)
    return value if call else value - f + k


def quoted(day: str, expiry: str, k: float, call: bool, oi: int, f: float = 100.0, vol: float = 0.2) -> tuple:  # type: ignore[type-arg]
    t = (pd.Timestamp(expiry) - pd.Timestamp(day)).days / 365
    p = fair(f, k, t, vol, call)
    return (day, expiry, k, "call" if call else "put", 0.99 * p, 1.01 * p, oi)


COLUMNS = [*KEY, "type", "bid", "ask", "open_interest"]


def tiny_chain() -> pd.DataFrame:
    day, near, far = "2024-03-04", "2024-04-03", "2024-06-02"  # 30 and 90 days
    rows = [
        quoted(day, near, 100, True, 10), quoted(day, near, 100, False, 40),
        quoted(day, near, 105, True, 50), quoted(day, near, 105, False, 0),
        quoted(day, near, 95, True, 0), quoted(day, near, 95, False, 70),
        quoted(day, far, 100, True, 5), quoted(day, far, 100, False, 5),
        quoted(day, far, 110, True, 20), quoted(day, far, 110, False, 3),
        (day, day, 100.0, "call", 1.0, 1.1, 999_999),  # expires today: over before the day it is used
        (day, day, 100.0, "put", 1.0, 1.1, 999_999),
        (day, "2025-03-05", 100.0, "call", 8.0, 8.1, 999_999),  # 366 days: too far
        (day, near, 120.0, "call", 0.0, 0.01, 999_999),  # nobody bids: no gamma
    ]  # fmt: skip
    return pd.DataFrame(rows, columns=COLUMNS)


def check_gamma() -> None:
    chain = tiny_chain()
    x = with_gamma(pairs(chain)).set_index(["expiration", "strike"])
    assert np.allclose(x["forward"], 100.0)
    # by hand: 100 shares' price, 30 days, 20%: vol x root of time 0.057339, d1 0.028670, density 0.398778
    assert np.isclose(x.loc[("2024-04-03", 100.0), "gamma"], 0.398778 / 5.7339, rtol=1e-3)
    # and as the change of the change of an independently written price
    for row in x.reset_index().to_dict("records"):
        k, t, h = row["strike"], row["days"] / 365, 0.01
        up, mid, down = (fair(100 + s, k, t, 0.2, True) for s in (h, 0, -h))
        assert np.isclose(row["gamma"], (up - 2 * mid + down) / h**2, rtol=2e-3), row
    global MIN_STRIKES, MIN_EXPIRIES
    before = MIN_STRIKES, MIN_EXPIRIES
    assert dealer_gamma(chain).empty  # five strikes are no chain
    MIN_STRIKES, MIN_EXPIRIES = 5, 2
    try:
        g = dealer_gamma(chain)
        gamma = x["gamma"].to_dict()
        # calls count plus, puts minus
        net = {("2024-04-03", 100.0): -30, ("2024-04-03", 105.0): 50, ("2024-04-03", 95.0): -70,
               ("2024-06-02", 100.0): 0, ("2024-06-02", 110.0): 17}  # fmt: skip
        expected = 100 * 100 * sum(n * float(gamma[key]) for key, n in net.items())
        assert np.isclose(g["net"].iloc[0], expected)
        assert g["net"].iloc[0] < 0
        assert np.isclose(g["size"].iloc[0], 100 * 100 * 203)
        more_calls = chain.assign(open_interest=np.where(chain["type"] == "call", 500, 1))
        assert dealer_gamma(more_calls)["net"].iloc[0] > 0
        assert len(pairs(pd.concat([chain, chain]))) == len(pairs(chain))  # double rows count once
    finally:
        MIN_STRIKES, MIN_EXPIRIES = before


def check_known() -> None:
    days = [d.date() for d in pd.bdate_range("2023-01-02", periods=400)]
    rng = np.random.default_rng(3)
    g = pd.DataFrame({"net": rng.normal(0, 1, 400), "size": 2.0, "strikes": 200, "expiries": 5},
                     index=[str(d) for d in days])  # fmt: skip
    x = known(g, days)
    assert x["net"].iloc[10] == g["net"].iloc[9]  # yesterday's
    assert np.isnan(x["net"].iloc[0])
    assert np.isclose(x["median"].iloc[300], np.median(g["net"].iloc[47:299] / 2))  # 252 before its own
    # truncation: whatever later chains hold, the day itself included, changes nothing
    later = g.copy()
    later.iloc[300:] = 1e9
    pd.testing.assert_frame_equal(known(later, days).iloc[:301], x.iloc[:301])
    # a missing chain isn't replaced by an older one
    gone = known(g.drop(str(days[299])), days)
    assert np.isnan(gone["net"].iloc[300])
    assert gone["net"].iloc[301] == g["net"].iloc[300]

    short, rule = counted(x, str(days[0]))
    assert rule == "sign"
    assert short.iloc[10] == float(g["net"].iloc[9] < 0)
    assert np.isnan(short.iloc[0])
    shifted = known(g.assign(net=g["net"] - 100), days)  # always below zero
    short, rule = counted(shifted, str(days[0]))
    assert rule == "median"
    assert np.isnan(short.iloc[200])  # not a year of history yet
    assert short.iloc[300] == float(shifted["net"].iloc[300] < 2 * shifted["median"].iloc[300])
    assert 0.3 < short.mean() < 0.7


def made_up_minutes() -> pd.DataFrame:
    """Three sessions, the second one short; the last closes are 100, 102 and 98."""
    rows = [
        ("2024-07-02", 480, 1.0, 1.0),  # before the open: never used
        ("2024-07-02", 929, 99.0, 99.0), ("2024-07-02", 930, 99.0, 99.0), ("2024-07-02", 959, 100.0, 100.0),
        ("2024-07-02", 961, 7.0, 7.0),  # after the close: never used
        ("2024-07-03", 749, 101.0, 101.5), ("2024-07-03", 779, 102.0, 102.0),
        ("2024-07-05", 929, 100.0, 99.96), ("2024-07-05", 930, 99.0, 90.0), ("2024-07-05", 958, 1.0, 1.0),
        ("2024-07-05", 959, 98.505, 98.0),
    ]  # fmt: skip
    return pd.DataFrame(rows, columns=["day", "minute", "open", "close"])


def check_returns() -> None:
    m = made_up_minutes()
    full = pd.Series({"2024-07-02": True, "2024-07-03": False, "2024-07-05": True})
    factor = pd.Series({"2024-07-02": 1.0, "2024-07-03": 1.0, "2024-07-05": 1.0})
    h = half_hours(m, factor, full)
    assert h.index.tolist() == ["2024-07-02", "2024-07-05"]  # the half-day isn't traded
    assert np.isclose(h.loc["2024-07-05", "move"], 99.96 / 102 - 1)  # but its close counts
    assert np.isclose(h.loc["2024-07-05", "gain"], 98.505 / 99 - 1)
    assert np.isclose(h.loc["2024-07-05", "to_close"], 98 / 99 - 1)
    assert np.isclose(h.loc["2024-07-02", "to_close"], 100 / 99 - 1)  # the bar at 16:01 isn't the close
    # a dividend of 1 on 2024-07-05: the earlier closes count 101/102
    paid = pd.Series({"2024-07-02": 101 / 102, "2024-07-03": 101 / 102, "2024-07-05": 1.0})
    assert np.isclose(half_hours(m, paid, full).loc["2024-07-05", "move"], 99.96 / 101 - 1)
    # truncation: prices from 15:30 on change the gain and nothing that was decided on
    changed = m.copy()
    changed.loc[(m["day"] == "2024-07-05") & (m["minute"] >= 930), ["open", "close"]] = 555.0
    other = half_hours(changed, factor, full).loc["2024-07-05"]
    assert np.allclose(other[["move"]], h.loc["2024-07-05", ["move"]])
    assert other["gain"] == 0

    take = pd.Series({"2024-07-02": 1.0, "2024-07-05": 1.0})
    d = traded(h, take)
    assert d["position"].tolist() == [0, -1]  # no last close before the first day; then a fall
    assert np.allclose(d.loc["2024-07-05", ["gross", "1x", "2x"]].astype(float), [0.005, 0.0048, 0.0046])
    assert (traded(h, take, 1)["position"] == 0).all()
    assert (traded(h, take * 0)["1x"] == 0).all()
    assert (traded(h, take * np.nan)["1x"] == 0).all()
    assert (traded(h, 1 - take * np.nan)["1x"] == 0).all()  # no chain: neither group


def check_statistics() -> None:
    r = pd.Series([1.0, -2.0, 3.0, 0.5, -1.0, 2.0, 4.0, -3.0, 1.0, 0.0])
    u, n = r - r.mean(), len(r)
    total = (u**2).sum() + 2 * sum((1 - k / 6) * (u.iloc[k:].to_numpy() * u.iloc[:-k].to_numpy()).sum()
                                   for k in range(1, 6))  # fmt: skip
    assert np.isclose(mean_t(r), r.mean() / (np.sqrt(total) / n))
    assert mean_t(r * 0) == 0

    good = {"net_t": 2.5, "gross_t": 3.0, "net2_bps": 0.1, "net_2016_2020": 1.0, "net_2021_2025": 1.0,
            "gross_bps": 1.0, "net_bps": 1.0}  # fmt: skip
    rows = {k: dict(good) for k in ("SPY", "QQQ", "IWM", "SPY buys only")}
    assert verdict(rows, judge(rows)) == "LEAD"
    for who, what, bad in (("SPY", "net_t", 2.49), ("SPY", "net2_bps", 0.0), ("SPY", "net_2016_2020", -1.0),
                           ("SPY", "net_2021_2025", -1.0), ("QQQ", "gross_bps", 0.0),
                           ("IWM", "gross_bps", -1.0), ("SPY buys only", "net_bps", -1.0)):  # fmt: skip
        worse = {k: dict(v) for k, v in rows.items()}
        worse[who][what] = bad
        assert verdict(worse, judge(worse)) == "THE EFFECT IS THERE, TOO SMALL TO TRADE", (who, what)
        worse["SPY"]["gross_t"] = 2.49
        assert verdict(worse, judge(worse)) == "CLOSED"


def made_up_world(slope: float) -> tuple[dict[str, pd.DataFrame], dict[str, pd.Series]]:
    rng = np.random.default_rng(5)
    days = [str(d.date()) for d in pd.bdate_range("2016-01-05", "2025-12-31")]
    n = len(days)
    move, short = rng.normal(0, 0.01, n), pd.Series((rng.random(n) < 0.4).astype(float), index=days)
    gain = slope * move * short.to_numpy() + rng.normal(0, 0.003, n)
    h = pd.DataFrame({"move": move, "gain": gain, "to_close": gain, "sigma": 0.01}, index=days)
    return dict.fromkeys(FUNDS, h), dict.fromkeys(FUNDS, short)


def check_run() -> None:
    """An effect that is there is found, one that isn't is not; the registry gets five trials, once."""
    rows, daily, extra = experiment(*made_up_world(0.10))
    assert verdict(rows, judge(rows)) == "LEAD"
    assert abs(extra["slope_pct"] - 10) < 4
    assert extra["difference_t"] > 2
    assert rows["SPY"]["trades"] + rows["SPY other days"]["trades"] == len(daily)
    assert rows["SPY buys only"]["trades"] + rows["SPY sales only"]["trades"] == rows["SPY"]["trades"]
    nothing, _, _ = experiment(*made_up_world(0.0))
    assert verdict(nothing, judge(nothing)) == "CLOSED"

    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        start_once(folder, "abc")
        try:
            start_once(folder, "abc")
            raise AssertionError("a second run must be refused")
        except SystemExit:
            pass
        save(folder, "abc", rows, daily, extra, dict.fromkeys(FUNDS, "sign"))
        for _ in range(2):  # a repeated registration adds nothing
            finish(folder, folder)
            registry = Registry(folder / "registry.db")
            assert len(registry.trials()) == 5
            assert registry.runs()["name"].tolist() == [MAIN]
        assert json.loads((folder / "result.json").read_text(encoding="utf-8"))["registered"]


def made_up_signals() -> dict[str, pd.DataFrame]:
    days = ["2015-12-31", "2016-01-05", "2016-01-06", "2016-01-07", "2017-03-01"]
    x = pd.DataFrame({"net": [-1.0, -2.0, 3.0, np.nan, -1.0], "short": [1.0, 1.0, 0.0, np.nan, 1.0],
                      "full_day": True, "rule": "sign", "script": script_hash()}, index=days)  # fmt: skip
    return {fund: x.copy() for fund in FUNDS}


def refusal(action: Callable[[], object]) -> str:
    try:
        action()
    except SystemExit as stop:
        return str(stop)
    return ""


def check_order() -> None:
    """What `study` refuses, and that a fault before the start leaves the only run unused."""
    signals = made_up_signals()
    table = coverage(signals)
    assert table[4:] == [
        "| 2016 | 3 | 2 / 1 / 1 | 2 / 1 / 1 | 2 / 1 / 1 |",
        "| 2017 | 1 | 1 / 1 / 1 | 1 / 1 / 1 | 1 / 1 / 1 |",
        "| All | 4 | 3 / 2 / 2 | 3 / 2 / 2 | 3 / 2 / 2 |",
    ]  # fmt: skip
    entry = "text\n" + "\n".join(table) + "\nmore"
    assert not refusal(lambda: ready(signals, entry))
    assert "coverage table" in refusal(lambda: ready(signals, "text"))
    assert "coverage table" in refusal(
        lambda: ready(signals, entry.replace("| 2 / 1 / 1 |", "| 2 / 2 / 1 |", 1))
    )
    other = {**signals, "IWM": signals["IWM"].assign(script="another")}
    assert "another version" in refusal(lambda: ready(other, entry))

    def fault(_: object) -> None:
        raise SystemExit("no bars")

    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        here = {"OWN": folder, "committed": lambda: "abc", "ready": lambda *_: None, "read_hours": fault}
        with patch.dict(globals(), here):
            assert refusal(study) == "run build first"
            for fund, x in signals.items():
                x.to_parquet(folder / f"signal-{fund}.parquet")
            assert refusal(study) == "no bars"
            assert not (folder / "ran.txt").exists()
            start_once(folder, "abc")
            assert "already run" in refusal(study)


def main() -> None:
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "check":
        check_gamma()
        check_known()
        check_returns()
        check_statistics()
        check_order()
        check_run()
        print("ok")
    elif command == "build":
        build()
    elif command == "study":
        study()
    elif command == "register":
        if not (OWN / "result.json").exists():
            raise SystemExit("no result to register")
        finish(OWN)
        report(OWN)
    elif command == "report":
        report(OWN)
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
