"""The day's losers in the last half hour (journal 2026-12-22-last-half-hour).

Run with the main checkout as the working directory (it holds `data/`, `experiments/` and the keys):

    python <this script> check            # the rule on hand-made data; no files, no network
    python <this script> fetch            # SIP minute bars, a minute a call: repeat until "0 months left"
    python <this script> build            # offline: one compact table and its coverage; prints no return
    python <this script> study [run id]   # offline, registered; an id completes an interrupted run

`fetch` reads market data only, before the research cutoff: no orders. The rules are the constants below.
"""

import importlib.util
import sys
import time
from datetime import date
from pathlib import Path
from types import ModuleType
from typing import Any

import numpy as np
import pandas as pd

from walkforward.config import TieredCosts, load_config, load_system_config
from walkforward.data import service
from walkforward.data.bars import NY, Feed, Timeframe
from walkforward.data.service import DataContext
from walkforward.data.sources.alpaca import DATA_URL
from walkforward.data.universe import members_on, tradable_on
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

FOLDER = Path("data/last_half_hour")
COST_FILE = Path("configs/costs/us_stocks_intraday.yaml")
BAND = "us_broad:large"
START, END = date(2016, 5, 2), date(2026, 6, 18)
MINUTE = pd.Timedelta(minutes=1)
# minutes before the close: the ranking price is the last trade in [90, 60), the purchase the first in
# [30, 25)
SIGNAL_FROM, SIGNAL_TO, ENTRY_FROM, ENTRY_TO = 90, 60, 30, 25
VERSIONS = {"ten_worst": 10, "two_worst": 2}
ACCOUNT, SALE_FEE = 1_000.0, 0.01  # dollars; the fee is a sale's regulatory charge, rounded up to a cent
VOLUME_DAYS, VOLUME_MIN = 60, 20
MIN_GROSS, MIN_T = 5e-4, 2.0
DRAWS, SEED = 500, 20261222
# a price is odd if it lies outside its day's range by more than ODD_MARGIN; the stock is then not ranked
# that day. `build` stops if a symbol has more odd rows than ODD_FREE and than MAX_ODD_SYMBOL of its rows, or
# if the odd rows are more than MAX_ODD of all rows.
ODD_MARGIN, ODD_FREE, MAX_ODD_SYMBOL, MAX_ODD = 0.01, 2, 0.01, 0.0002
# tickers in the sample that were another security's at another time
REUSED = ("ANAC", "APC", "ARIA", "BBBY", "CA", "EMC", "LB", "MBLY", "MON", "NIO", "SE", "XL")
CALLS_PER_MINUTE, SECONDS = 100, 50
KEY = ["session", "symbol"]


# ---------------------------------------------------------------- the rule
def reduce(bars: pd.DataFrame, end: pd.Timestamp) -> pd.DataFrame:
    """One session's minute bars (timestamp = start, symbol, open, close) to the two prices the rule uses.
    `signal`: close of the last bar in its window. `entry`: open of the first bar in its window."""
    bars = bars.sort_values("timestamp")
    left = (end - bars["timestamp"]) / MINUTE  # a bar's start, in minutes before the close
    bars = bars.assign(left=left)
    s = bars[(left <= SIGNAL_FROM) & (left > SIGNAL_TO)].groupby("symbol").last()
    e = bars[(left <= ENTRY_FROM) & (left > ENTRY_TO)].groupby("symbol").first()
    return pd.DataFrame({"signal": s["close"], "signal_left": s["left"], "entry": e["open"],
                         "entry_left": e["left"]}).rename_axis("symbol").reset_index()  # fmt: skip


def bucket(table: TieredCosts, before_close: int) -> np.ndarray:
    """Half-spreads (tier by price column, as fractions) from `before_close` minutes before the close on."""
    assert table.time_of_day is not None
    found = [b for b in table.time_of_day if b.before_close == before_close]
    return np.array(found[0].half_spread_bps, dtype=float) / 1e4


def half_spreads(table: TieredCosts, volume: np.ndarray, price: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Buying 30 minutes before the close, and selling in the closing auction at the last minutes' spread."""
    floors = np.array([t.min_dollar_volume for t in table.tiers])
    row = np.argmax(np.nan_to_num(volume)[:, None] >= floors, axis=1)
    column = np.argmax(np.nan_to_num(price)[:, None] >= np.array(table.price_floors), axis=1)
    return bucket(table, 30)[row, column], bucket(table, 5)[row, column]


def ranked(p: pd.DataFrame) -> pd.DataFrame:
    """Eligible names with their rank, 1 = worst. Uses nothing later than the ranking price: a name that
    can't be bought afterwards keeps its rank and its slot stays in cash."""
    p = p[(p["previous"] > 0) & (p["signal"] > 0)].copy()
    p["day_return"] = p["signal"] / p["previous"] - 1
    p = p.sort_values(["session", "day_return", "symbol"])
    p["rank"] = p.groupby("session").cumcount() + 1
    p["gross"] = p["close"] / p["entry"] - 1  # NaN when either is missing
    return p


def guard(p: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """`p` with odd rows marked (`odd`) and their ranking price removed, and the counts by symbol of those
    that have any. The day's range is known only after the close, but a real trade always lies inside it: this
    finds wrong data and can't tell winners from losers."""
    low, high = (1 - ODD_MARGIN) * p["low"], (1 + ODD_MARGIN) * p["high"]
    ranking = (p["signal"] < low) | (p["signal"] > high)
    purchase = (p["entry"] < low) | (p["entry"] > high)
    out = p.assign(odd=ranking | purchase)
    out["signal"] = out["signal"].mask(out["odd"])
    rows = pd.DataFrame({"symbol": p["symbol"], "ranking": ranking, "purchase": purchase, "odd": out["odd"]})
    table = rows.groupby("symbol").agg(rows=("odd", "size"), ranking=("ranking", "sum"),
                                       purchase=("purchase", "sum"), odd=("odd", "sum"))  # fmt: skip
    return out, table[table["odd"] > 0].sort_values("odd", ascending=False)


def unchecked(p: pd.DataFrame) -> int:
    """Rows with a ranking price but no daily range: `guard` can't check them."""
    return int((p["signal"].notna() & (p["low"].isna() | p["high"].isna())).sum())


def too_odd(counts: pd.DataFrame, total: int) -> list[str]:
    """Why the odd rows (`counts` from `guard`, of `total` rows) are too many; empty if they aren't."""
    allowed = np.maximum(ODD_FREE, MAX_ODD_SYMBOL * counts["rows"])
    out = [f"{s}: {n} of its rows" for s, n in counts.loc[counts["odd"] > allowed, "odd"].items()]
    if counts["odd"].sum() > MAX_ODD * total:
        out.append(f"all: {counts['odd'].sum()} of {total} rows")
    return out


def doubtful(p: pd.DataFrame, renames: pd.DataFrame) -> pd.DataFrame:
    """Rows, prices found and odd rows (`p` from `guard`) of names whose bars could be another company's:
    those that traded under an earlier ticker then, and tickers used by more than one security."""
    parts = {
        f"renamed {r.dropped} > {r.kept}": p[
            (p["symbol"] == r.kept) & (p["session"] >= r.start) & (p["session"] <= r.end)
        ]
        for r in renames.itertuples()
    } | {f"reused {s}": p[p["symbol"] == s] for s in REUSED}
    return pd.DataFrame(
        [
            (k, len(x), int(x["signal"].notna().sum()), int(x["odd"].sum()))
            for k, x in parts.items()
            if len(x)
        ],
        columns=["name", "rows", "ranked", "odd"],
    ).set_index("name")


def trade(p: pd.DataFrame, n: int, sessions: list[date]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Daily returns of holding the `n` worst with 1/n each, and the trades. `p` comes from `ranked`."""
    t = p[(p["rank"] <= n) & p["gross"].notna()].copy()
    t["cost"] = t["cost_in"] + t["cost_out"] + SALE_FEE / (ACCOUNT / n)
    by = t.groupby("session")

    def daily(x: pd.Series) -> pd.Series:
        return x.reindex(sessions).fillna(0.0)

    gross, cost = daily(by["gross"].sum() / n), daily(by["cost"].sum() / n)
    # every name costs the same slot of the day, so the comparison is before costs on both sides
    average = daily(p.groupby("session")["gross"].mean())
    invested = daily(by.size() / n)
    d = pd.DataFrame({"gross": gross, "1x": gross - cost, "2x": gross - 2 * cost, "average": average,
                      "over_average": gross - invested * average, "invested": invested})  # fmt: skip
    d.index = pd.DatetimeIndex(d.index)
    return d, t


def random_picks(p: pd.DataFrame, n: int, days: int, draws: int = DRAWS) -> np.ndarray:
    """Mean gross daily return of `draws` runs that hold `n` random eligible names each session."""
    rng, total = np.random.default_rng(SEED), np.zeros(draws)
    for _, g in p.groupby("session")["gross"]:
        x = g.to_numpy()
        pick = np.argsort(rng.random((draws, len(x))), axis=1)[:, :n]
        total += np.nansum(x[pick], axis=1) / n
    return np.asarray(total / days)


def longest_losing_run(r: pd.Series) -> int:
    lost = (r < 0).astype(int)
    return int(lost.groupby((lost == 0).cumsum()).sum().max())


def row(d: pd.DataFrame, t: pd.DataFrame, draws: np.ndarray, spy: pd.Series) -> dict[str, float]:
    one, two, mean_t = first.compare(d["1x"], spy), first.compare(d["2x"], spy), first.mean_t
    danger = risk(d["1x"])
    return {
        "trades": len(t), "gross_bps_trade": 1e4 * t["gross"].mean(),
        "cost_bps_trade": 1e4 * t["cost"].mean(),
        "gross_t": mean_t(d["gross"]), "net_bps_day": 1e4 * d["1x"].mean(), "net_t": mean_t(d["1x"]),
        "net2_bps_day": 1e4 * d["2x"].mean(), "sd_bps_day": 1e4 * d["1x"].std(),
        "average_bps_day": 1e4 * d["average"].mean(), "over_average_bps_day": 1e4 * d["over_average"].mean(),
        "over_average_t": mean_t(d["over_average"]), "random_p95_bps_day": 1e4 * np.percentile(draws, 95),
        "random_beaten": float(np.mean(draws < d["gross"].mean())), "invested": d["invested"].mean(),
        "sharpe": one["sharpe"], "sharpe_2x": two["sharpe"], "spy_sharpe": one["spy_sharpe"],
        "paired_t": one["paired_t"], "beta": one["beta"], "won": float((d["1x"] > 0).mean()),
        "worst_day_pct": 100 * danger.worst_day, "deepest_fall_pct": 100 * danger.max_drawdown,
        "losing_run_days": longest_losing_run(d["1x"]), "half_lost_in_a_year": danger.prob_half_lost,
        "losing_year": danger.prob_loss,
    }  # fmt: skip


def judge(d: pd.DataFrame, r: dict[str, float]) -> dict[str, bool]:
    early = d.index < "2021"
    return {
        "0_gate_gross": r["gross_bps_trade"] >= 1e4 * MIN_GROSS,
        "1_net": r["net_bps_day"] > 0 and r["net_t"] >= MIN_T,
        "2_net_2x": r["net2_bps_day"] > 0,
        "3_both_halves": min(d["1x"][early].mean(), d["1x"][~early].mean()) > 0,
        "4_beats_average": r["over_average_bps_day"] > 0 and r["over_average_t"] >= MIN_T,
        "5_beats_spy": r["sharpe"] > r["spy_sharpe"] and r["paired_t"] >= MIN_T,
    }


# ---------------------------------------------------------------- data
def opened() -> tuple[DataContext, pd.DataFrame, dict[str, list[date]]]:
    """The offline context bound to the top 100, its membership, and the sessions by month."""
    ctx = service.bind_universe(service.open_data(load_system_config(), None, offline=True), BAND)
    months: dict[str, list[date]] = {}
    for d in ctx.calendar.sessions(START, END):
        months.setdefault(f"{d:%Y-%m}", []).append(d)
    return ctx, pd.read_parquet(service.universe_path(ctx)), months


def fetch_session(http: Any, day: date, end: pd.Timestamp, symbols: list[str]) -> pd.DataFrame:
    """Both windows of one session in one request; the API's `end` includes a bar that starts then."""
    params = {
        "symbols": ",".join(symbols), "timeframe": "1Min", "limit": 10_000, "adjustment": "raw",
        "feed": "sip", "sort": "asc",
        "start": (end - SIGNAL_FROM * MINUTE).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "end": (end - (ENTRY_TO + 1) * MINUTE).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }  # fmt: skip
    rows = [
        {"timestamp": b["t"], "symbol": s, "open": float(b["o"]), "close": float(b["c"])}
        for page in http.pages(f"{DATA_URL}/v2/stocks/bars", params)
        for s, bars in (page.get("bars") or {}).items()
        for b in bars
    ]
    if not rows:
        raise SystemExit(f"{day}: no bars at all")
    frame = pd.DataFrame(rows)
    frame["timestamp"] = pd.to_datetime(frame["timestamp"], utc=True)
    return reduce(frame, end).assign(session=str(day))


def fetch() -> None:
    auction = load("auction", "2026-12-22-opening-auction-collect.py")
    auction.CALLS_PER_MINUTE = CALLS_PER_MINUTE  # the live services share the account's 200
    ctx, universe, months = opened()
    FOLDER.mkdir(parents=True, exist_ok=True)
    todo = [m for m in months if not (FOLDER / f"minutes-{m}.parquet").exists()]
    http, begun = auction.client(), time.monotonic()
    while todo and time.monotonic() - begun < SECONDS:
        month = todo.pop(0)
        frames = [
            fetch_session(http, d, pd.Timestamp(ctx.calendar.open_close(d)[1]), members_on(universe, d))
            for d in months[month]
        ]
        partial = FOLDER / f"minutes-{month}.partial"
        pd.concat(frames, ignore_index=True).to_parquet(partial, index=False)
        partial.replace(FOLDER / f"minutes-{month}.parquet")  # a stopped call leaves no half month
        print(month, len(frames), "sessions", flush=True)
    print(http.calls, "calls;", len(todo), "months left")


def build() -> None:
    """Eligible names by session with the prices and charges of the rule. Prints coverage, no return."""
    ctx, universe, months = opened()
    missing = [m for m in months if not (FOLDER / f"minutes-{m}.parquet").exists()]
    if missing:
        raise SystemExit(f"{len(missing)} months are not fetched yet, first {missing[0]}")
    symbols = service.resolve_symbols(ctx, BAND)
    warm = ctx.calendar.offset_sessions(START, -VOLUME_DAYS - 1)
    days = ctx.calendar.sessions(warm, END)
    bars = ctx.cache.get_bars(symbols, warm, END, Timeframe.DAY1, feed=Feed.SIP, offline=True)
    bars = bars[bars["volume"] > 0]

    def long(x: pd.Series, name: str, shift: bool = False, mean: bool = False) -> pd.Series:
        w = x.unstack("symbol")
        w.index = pd.DatetimeIndex(w.index).tz_convert(NY).date
        w = w.reindex(index=days).astype("float64")
        if mean:
            w = w.rolling(VOLUME_DAYS, min_periods=VOLUME_MIN).mean()
        out: pd.Series = (w.shift(1) if shift else w).stack().rename_axis(KEY).rename(name)
        return out

    columns = [
        long(bars["close"], "previous", shift=True), long(bars["close"], "close"),
        long(bars["high"], "high"), long(bars["low"], "low"),
        long(bars["close"] * bars["volume"], "volume", shift=True, mean=True),
    ]  # fmt: skip
    del bars
    actions = ctx.actions.read(symbols)
    ex: dict[str, set[date]] = {}
    for s, d in zip(actions["symbol"], actions["ex_date"], strict=True):
        ex.setdefault(str(s), set()).add(d)
    skip = load_system_config().universe.corporate_action_exclusion_days
    sessions = [d for m in months.values() for d in m]
    names = [(d, s) for d in sessions for s in tradable_on(universe, d, ctx.calendar, ex, skip)]
    minutes = pd.concat([pd.read_parquet(FOLDER / f"minutes-{m}.parquet") for m in months])
    minutes["session"] = pd.to_datetime(minutes["session"]).dt.date
    p = pd.DataFrame(names, columns=KEY).join(minutes.set_index(KEY), on=KEY)
    for c in columns:
        p = p.join(c, on=KEY)
    table = load_config(COST_FILE, TieredCosts)
    p["cost_in"], p["cost_out"] = half_spreads(table, p["volume"].to_numpy(), p["previous"].to_numpy())
    p, counts = guard(p)
    year = p["session"].map(lambda d: d.year)
    members = pd.Series([len(members_on(universe, d)) for d in sessions], [d.year for d in sessions])
    can = p["previous"].notna() & p["signal"].notna()
    cover = pd.DataFrame({
        "sessions": p.groupby(year)["session"].nunique(), "member_days": members.groupby(level=0).sum(),
        "no_action": p.groupby(year).size(), "ranked": can.groupby(year).sum(),
        "buyable": (can & p["entry"].notna() & p["close"].notna()).groupby(year).sum(),
        "bought_first_minute": (can & (p["entry_left"] == ENTRY_FROM)).groupby(year).sum(),
        "odd_price": p["odd"].groupby(year).sum(),
    })  # fmt: skip
    print(cover.to_string())
    print("\nrows with a ranking price but no daily range, not checked:", unchecked(p))
    print("\nsymbols with a price outside the day's range:", len(counts))
    print(counts.to_string())
    renames = pd.read_parquet(service.universe_path(ctx).with_name("renames.parquet"))
    print("\nrenamed and reused tickers")
    print(doubtful(p, renames).to_string())
    if why := too_odd(counts, len(p)):
        raise SystemExit("prices outside the day's range, wrong company or wrong bars: " + "; ".join(why))
    p.drop(columns=["high", "low"]).to_parquet(FOLDER / "panel.parquet", index=False)
    cover.to_parquet(FOLDER / "coverage.parquet")


# ---------------------------------------------------------------- the verdict
def study(run_id: str) -> None:
    ctx, _, months = opened()
    sessions = [d for m in months.values() for d in m]
    panel = pd.read_parquet(FOLDER / "panel.parquet")
    if "odd" not in panel.columns:
        raise SystemExit("the panel is from before the check of its prices: run `build` again")
    p = ranked(panel)
    before = ctx.calendar.previous_session(START)
    bars = ctx.cache.get_bars(["SPY"], before, END, Timeframe.DAY1, feed=Feed.SIP, offline=True,
                              adjusted=True, actions=ctx.actions).reset_index()  # fmt: skip
    closes = bars.set_index(pd.DatetimeIndex(bars["timestamp"]).tz_convert(NY).date)["close"]
    spy = closes.reindex([before, *sessions]).pct_change().iloc[1:]
    if spy.isna().any():
        raise SystemExit("SPY has missing sessions")
    spy.index = pd.DatetimeIndex(spy.index)
    done = {k: trade(p, n, sessions) for k, n in VERSIONS.items()}
    rows = {k: row(d, t, random_picks(p, VERSIONS[k], len(sessions)), spy) for k, (d, t) in done.items()}
    verdicts = {k: judge(done[k][0], rows[k]) for k in VERSIONS}
    year = [d.year for d in sessions]
    years = pd.DataFrame({f"{k} {c}": 1e4 * d[c].groupby(year).mean() for k, (d, _) in done.items()
                          for c in ("gross", "1x", "over_average")})  # fmt: skip
    config = {
        "journal": "2026-12-22-last-half-hour", "band": BAND, "versions": VERSIONS, "account": ACCOUNT,
        "sale_fee": SALE_FEE, "windows": [SIGNAL_FROM, SIGNAL_TO, ENTRY_FROM, ENTRY_TO],
        "costs": str(COST_FILE.as_posix()), "min_gross": MIN_GROSS, "min_t": MIN_T, "seed": SEED,
        "odd": [ODD_MARGIN, ODD_FREE, MAX_ODD_SYMBOL, MAX_ODD],
    }  # fmt: skip
    main, second = (done[k][0] for k in VERSIONS)
    frames = {k: d.rename(index=str).rename_axis("session") for k, (d, _) in done.items()}
    frames |= {f"trades_{k}": t.astype({"session": str}) for k, (_, t) in done.items()}
    checks = {f"{k}_{c}": v for k, own in verdicts.items() for c, v in own.items()}
    by_year = {str(y): v for y, v in years.to_dict("index").items()}
    first.register("last_half_hour_ten_worst", "intraday:last_half_hour_reversal", config,
                   {"rows": rows, "by_year": by_year}, checks, main,
                   {"last_half_hour_two_worst": second["1x"]}, frames, frames["ten_worst"],
                   run_id=run_id)  # fmt: skip
    print(pd.DataFrame(rows).round(2).to_string())
    print(years.round(1).T.to_string())
    for k, own in verdicts.items():
        print(k, "passes" if all(own.values()) else "falsified", {c: bool(v) for c, v in own.items()})


# ---------------------------------------------------------------- hand-made data
def check_timing() -> None:
    """Windows, missing minutes and half-days, through a stand-in for the API."""

    class Fake:
        def __init__(self, bars: dict[str, list[tuple[str, int, int]]], day: str) -> None:
            self.bars, self.day = bars, day
            self.asked: dict[str, Any] = {}

        def pages(self, _url: str, params: dict[str, Any]) -> list[dict[str, Any]]:
            self.asked = params
            stamp = {s: [(str(pd.Timestamp(f"{self.day} {c}", tz=NY).tz_convert("UTC")), o, x)
                         for c, o, x in rows] for s, rows in self.bars.items()}  # fmt: skip
            return [
                {"bars": {s: [{"t": t, "o": o, "c": x} for t, o, x in rows]}} for s, rows in stamp.items()
            ]

    bars = {
        "A": [("14:58", 1, 50), ("14:59", 1, 51), ("15:00", 999, 999), ("15:29", 998, 998), ("15:30", 52, 1)],
        "LATE": [("14:31", 1, 20), ("15:33", 21, 1), ("15:34", 22, 1)],  # no trade for minutes
        "HALTED": [("14:29", 1, 7), ("15:35", 8, 8)],  # neither window has a trade
        "STOPS": [("14:59", 1, 30), ("15:36", 31, 31)],  # ranked, can't be bought
    }
    fake = Fake(bars, "2024-07-05")
    out = fetch_session(fake, date(2024, 7, 5), pd.Timestamp("2024-07-05 16:00", tz=NY).tz_convert("UTC"),
                        list(bars)).set_index("symbol")  # fmt: skip
    assert (fake.asked["start"], fake.asked["end"]) == ("2024-07-05T18:30:00Z", "2024-07-05T19:34:00Z")
    assert out.loc["A", ["signal", "signal_left", "entry", "entry_left"]].tolist() == [51, 61, 52, 30]
    assert out.loc["LATE", ["signal", "entry", "entry_left"]].tolist() == [20, 21, 27]
    assert "HALTED" not in out.index
    assert out.loc["STOPS", "signal"] == 30
    assert np.isnan(out.loc["STOPS", "entry"])
    # the ranking price does not change when everything from 15:00 on is taken away
    known = {s: [b for b in rows if b[0] < "15:00"] for s, rows in bars.items()}
    cut = fetch_session(Fake(known, "2024-07-05"), date(2024, 7, 5),
                        pd.Timestamp("2024-07-05 16:00", tz=NY).tz_convert("UTC"), list(bars))  # fmt: skip
    assert cut.set_index("symbol")["signal"].equals(out["signal"])
    half = {"A": [("11:59", 1, 40), ("12:00", 999, 999), ("12:30", 41, 1), ("15:30", 77, 77)]}
    fake = Fake(half, "2024-11-29")
    out = fetch_session(fake, date(2024, 11, 29), pd.Timestamp("2024-11-29 13:00", tz=NY).tz_convert("UTC"),
                        ["A"])  # fmt: skip
    assert (fake.asked["start"], fake.asked["end"]) == ("2024-11-29T16:30:00Z", "2024-11-29T17:34:00Z")
    assert out[["signal", "entry"]].to_numpy().tolist() == [[40, 41]]


def check_costs() -> None:
    table = load_config(COST_FILE, TieredCosts)
    volume = np.array([2e8, 2e8, 6e7, 2e8, np.nan])
    price = np.array([60.0, 250.0, 500.0, 20.0, 60.0])
    buy, sell = half_spreads(table, volume, price)
    assert np.allclose(1e4 * buy, [2, 3, 6, 3, 114])  # an unknown volume pays the dearest tier
    assert np.allclose(1e4 * sell, [1, 2, 4, 3, 101])


def check_trades() -> None:
    days = [date(2024, 1, 2), date(2024, 1, 3), date(2024, 1, 4)]
    # day 1: C -4%, A -3%, D -2%, B +1%; day 2: A can't be bought; day 3: nobody can be ranked
    p = pd.DataFrame(
        [(days[0], "A", 100, 97, 97, 97.97), (days[0], "B", 100, 101, 100, 100.0),
         (days[0], "C", 100, 96, 50, 49.0), (days[0], "D", 100, 98, 100, 103.0),
         (days[0], "E", np.nan, 10, 10, 20.0), (days[0], "F", 100, np.nan, 10, 20.0),
         (days[1], "A", 100, 90, np.nan, 90.0), (days[1], "B", 100, 95, 100, 102.0),
         (days[1], "C", 100, 99, 100, 101.0), (days[2], "A", 100, np.nan, 90, 91.0)],
        columns=[*KEY, "previous", "signal", "entry", "close"],
    ).assign(cost_in=2e-4, cost_out=1e-4)  # fmt: skip
    r = ranked(p)
    order = r.sort_values("rank").groupby("session")["symbol"].agg("".join)
    assert order.to_dict() == {days[0]: "CADB", days[1]: "ABC"}
    # later prices can't change the order
    later = p.assign(entry=p["entry"].iloc[::-1].to_numpy(), close=1.0)
    assert ranked(later)["symbol"].tolist() == r["symbol"].tolist()
    d, t = trade(r, 2, days)
    assert t["symbol"].tolist() == ["C", "A", "B"]
    # day 1: (-2% + 1%) / 2; day 2: A's slot is cash and C does not take it; day 3: no trade
    assert np.allclose(d["gross"], [-0.005, 0.01, 0])
    cost = 3e-4 + 0.01 / 500
    assert np.allclose(d["gross"] - d["1x"], [cost, cost / 2, 0])
    assert np.allclose(d["gross"] - d["2x"], [2 * cost, cost, 0])
    assert np.allclose(d["average"], [0.02 / 4, 0.03 / 2, 0])
    assert np.allclose(d["over_average"], [-0.01, 0.01 - 0.0075, 0])
    # holding everyone at random is the average (day 2: over three slots, one of them empty)
    assert np.allclose(random_picks(r, 4, 3, 20), (0.02 / 4 + 0.03 / 4) / 3)
    one = random_picks(r[r["session"] == days[0]], 1, 1, 4000)
    assert set(one.round(6)) == {-0.02, 0.0, 0.01, 0.03}
    assert abs(one.mean() - 0.005) < 0.001


def check_guard() -> None:
    d = date(2024, 1, 2)
    columns = [*KEY, "previous", "signal", "entry", "close", "low", "high"]
    p = pd.DataFrame(
        [(d, "OK", 100, 98, 97, 98, 96, 101), (d, "EDGE", 100, 95.1, 101.9, 98, 96, 101),
         (d, "RANK", 100, 20, 97, 98, 96, 101),  # another company's price: would be the day's worst
         (d, "BUY", 100, 97, 20, 98, 96, 101), (d, "BOTH", 100, 300, 300, 98, 96, 101),
         (d, "NOBUY", 100, 97, np.nan, 98, 96, 101), (d, "NONE", 100, np.nan, np.nan, 98, 96, 101)],
        columns=columns,
    )  # fmt: skip
    out, counts = guard(p)
    assert out.loc[out["odd"], "symbol"].tolist() == ["RANK", "BUY", "BOTH"]
    assert counts.loc[["RANK", "BUY", "BOTH"], ["ranking", "purchase", "odd"]].to_numpy().tolist() == [
        [1, 0, 1], [0, 1, 1], [1, 1, 1]]  # fmt: skip
    assert ranked(p)["symbol"].iloc[0] == "RANK"
    assert ranked(out)["symbol"].tolist() == ["EDGE", "NOBUY", "OK"]

    assert unchecked(p) == 0
    gap = p.assign(low=p["low"].mask(p["symbol"].isin(["OK", "NONE"])))  # NONE has no ranking price
    assert unchecked(guard(gap)[0]) == 1

    def limit(rows: int, odd: int, total: int = 250_000) -> bool:
        table = pd.DataFrame({"rows": [rows], "odd": [odd]}, index=["X"])
        return bool(too_odd(table, total))

    assert [limit(19, 2), limit(19, 3), limit(5, 5)] == [False, True, True]  # a month, and the shortest pair
    assert [limit(2500, 25), limit(2500, 26)] == [False, True]
    many = pd.DataFrame({"rows": 2500, "odd": 2}, index=range(26))  # 52 rows, nobody too many alone
    assert too_odd(many, 250_000) == ["all: 52 of 250000 rows"]
    assert too_odd(many.iloc[:25], 250_000) == []
    assert too_odd(many.iloc[:0], 250_000) == []
    renames = pd.DataFrame({"dropped": ["OLD", "GONE"], "kept": ["NEW", "ELSE"],
                            "start": date(2016, 1, 4), "end": date(2024, 1, 2)})  # fmt: skip
    rows = [(d, "NEW", 100, 20, 97, 98, 96, 101), (date(2024, 1, 3), "NEW", 100, 98, 97, 98, 96, 101),
            (d, "NIO", 100, 98, 97, 98, 96, 101)]  # fmt: skip
    listed = doubtful(guard(pd.DataFrame(rows, columns=columns))[0], renames)
    assert listed.index.tolist() == ["renamed OLD > NEW", "reused NIO"]
    assert listed.to_numpy().tolist() == [[1, 0, 1], [1, 1, 0]]


def check_verdict() -> None:
    index = pd.bdate_range("2019-01-01", periods=1000)
    noise = np.random.default_rng(1).normal(0, 1e-3, 1000)
    spy = pd.Series(np.random.default_rng(2).normal(3e-4, 1e-2, 1000), index)
    t = pd.DataFrame({"gross": [2e-3], "cost": [5e-4]})
    good = pd.DataFrame({"gross": 2e-3 + noise, "1x": 1.5e-3 + noise, "2x": 1e-3 + noise, "average": 0.0,
                         "over_average": 2e-3 + noise, "invested": 1.0}, index)  # fmt: skip
    assert all(judge(good, row(good, t, np.zeros(10), spy)).values())
    small = t.assign(gross=4e-4)
    assert not judge(good, row(good, small, np.zeros(10), spy))["0_gate_gross"]
    late = good.assign(**{"1x": good["1x"].where(good.index >= "2021", -1e-3)})
    assert not judge(late, row(late, t, np.zeros(10), spy))["3_both_halves"]
    falling = good.assign(**{"1x": -0.01})
    r = row(falling, t, np.zeros(10), spy)
    assert (r["losing_run_days"], r["half_lost_in_a_year"]) == (1000, 1.0)  # 0.99^252 = 0.08
    assert np.isclose(r["deepest_fall_pct"], 100 * (0.99**1000 - 1))
    assert row(good, t, np.zeros(10), spy)["half_lost_in_a_year"] == 0
    assert longest_losing_run(pd.Series([-1.0, 0.0, -1.0, -1.0, 1.0])) == 2


def main() -> None:
    if research_cutoff(date.today(), load_system_config().evaluator.research_cutoff_months) < END:
        raise SystemExit("END is past the research cutoff")
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "check":
        for part in (check_timing, check_costs, check_trades, check_guard, check_verdict):
            part()
        print("ok")
    elif command == "fetch":
        fetch()
    elif command == "build":
        build()
    elif command == "study":
        study(sys.argv[2] if len(sys.argv) > 2 else "")
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
