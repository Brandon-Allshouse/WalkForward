"""Can the published edge of opening-range breakouts pay the real spread? (journal 2026-12-23-stocks-in-play)

    python <this script> check      # the arithmetic on made-up data
    python <this script> collect    # minute bars and quotes of 44 random days (about 1,800 calls); resumes
    python <this script> report     # measured costs against the kill line

Run it with the main checkout as the working directory (it holds `data/` and `.env`). No return of any trade
is computed: `collect` keeps when a stock broke out and its spreads, not the prices after the opening range.
It opens no database. The limits are the constants below, written down before the first quote was read.
"""

import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from walkforward.config import load_system_config
from walkforward.data.bars import NY
from walkforward.data.calendar import MarketCalendar
from walkforward.data.ratelimit import IntervalLimiter, RateLimiter
from walkforward.data.reserve import OpenHalf
from walkforward.data.sources.alpaca import DATA_URL, AlpacaHttp
from walkforward.secrets import load_secrets

DATA = Path("data")
OWN = DATA / "stocks_in_play"
FIRST, END = date(2016, 5, 2), date(2026, 6, 18)
SEED, PER_YEAR, CALLS_A_MINUTE, THREADS = 20261223, 4, 88, 4

# the paper's selection
LOOKBACK, MIN_PRICE, MIN_SHARES, MIN_ATR, MIN_RELATIVE, NAMES = 14, 5.0, 1e6, 0.50, 1.0, 20
STOP_ATR, RISK, MAX_LEVERAGE = 0.10, 0.01, 4.0

# the paper's result (tables 1 and 2) and the kill line
GROWTH, VOLATILITY, COMMISSION = 0.416, 0.148, 0.0035  # a year, a year, dollars a share and side
CAP = 250.0  # bps, limit of one half-spread
FILTER_SHARE, STOPPED, MIN_FILTERED = 0.25, 0.80, 1.0
WINDOW = 20.0  # seconds of quotes


# ---------------------------------------------------------------- selection
def ranked(
    opening: pd.DataFrame, past: pd.DataFrame, daily: pd.DataFrame, splits: pd.DataFrame, day: date
) -> pd.DataFrame:
    """The day's stocks in play. `opening`: today's five first minute bars; `past`: shares traded in those
    minutes by symbol and earlier session; `daily`: the bars of the LOOKBACK + 1 sessions before. All raw;
    earlier values are put on today's share basis with the splits known today."""
    now = (
        opening.sort_values("t")
        .groupby("symbol")
        .agg(
            open=("open", "first"),
            high=("high", "max"),
            low=("low", "min"),
            close=("close", "last"),
            volume=("volume", "sum"),
        )
    )
    past = past.reindex(now.index).fillna(0.0).astype(float)
    x = daily[daily["symbol"].isin(now.index)].astype({"volume": float})
    recent = splits[(splits["ex_date"] > x["day"].min()) & (splits["ex_date"] <= day)]
    for symbol, ex, ratio in recent.itertuples(index=False):
        old = (x["symbol"] == symbol) & (x["day"] < ex)
        x.loc[old, ["high", "low", "close"]] /= ratio
        x.loc[old, "volume"] *= ratio
        if symbol in past.index:
            past.loc[symbol, [c for c in past.columns if c < ex]] *= ratio
    x = x.sort_values(["symbol", "day"])
    before = x.groupby("symbol")["close"].shift()
    x["range"] = np.maximum(x["high"], before) - np.minimum(x["low"], before)
    g = x[before.notna()].groupby("symbol")
    now = now.join(pd.DataFrame({"atr": g["range"].mean(), "shares": g["volume"].mean(), "n": g.size()}))
    with np.errstate(divide="ignore"):
        now["relative"] = now["volume"] / past.mean(axis=1)
    ok = (
        (now["open"] > MIN_PRICE)
        & (now["shares"] >= MIN_SHARES)
        & (now["atr"] > MIN_ATR)
        & (now["n"] == LOOKBACK)
        & (now["relative"] >= MIN_RELATIVE)
        & np.isfinite(now["relative"])
    )
    top = now[ok].sort_values("relative", ascending=False).head(NAMES).reset_index()
    return pd.DataFrame(top.assign(rank=range(1, len(top) + 1), eligible=int(ok.sum())))


def breakout(bars: pd.DataFrame, high: float, low: float, side: int) -> Any:
    """The first minute after the opening range that trades beyond it in the direction of the first candle."""
    beyond = bars["high"] > high if side > 0 else bars["low"] < low
    return bars.loc[beyond, "t"].min() if side and beyond.any() else pd.NaT


def half_spread(quotes: list[dict[str, Any]], at: pd.Timestamp, full_page: bool = False) -> float:
    """Time-weighted quoted half-spread in bps over WINDOW seconds from `at`; one-sided and crossed quotes
    don't count, locked ones are zero. A full page of quotes ends with its last one."""
    if not quotes:
        return float("nan")
    d = pd.DataFrame(quotes, columns=["t", "bp", "ap"])
    s = (pd.to_datetime(d["t"], utc=True, format="ISO8601") - at).dt.total_seconds().clip(0, WINDOW)
    weight = s.shift(-1, fill_value=s.iloc[-1] if full_page else WINDOW) - s
    ok = (d["bp"] > 0) & (d["ap"] >= d["bp"])
    half = (d["ap"] - d["bp"]) / (d["ap"] + d["bp"]) * 1e4
    return float((half * weight)[ok].sum() / weight[ok].sum()) if weight[ok].sum() > 0 else float("nan")


# ---------------------------------------------------------------- the kill line
def weighted(x: pd.Series, by: pd.Series) -> float:
    return float(np.average(x, weights=by)) if len(x) else float("nan")


def judge(x: pd.DataFrame) -> dict[str, float]:
    """`x`: one row for each selected name. Edge and costs in bps of the amount traded."""
    days = x["day"].nunique()
    x = x.assign(stop=1e4 * STOP_ATR * x["atr"] / x["price"])
    x["leverage"] = np.minimum(MAX_LEVERAGE, 1e4 * RISK / x["stop"])
    on = x[x["broke"].notna()]
    a_day = 1e4 * (np.log1p(GROWTH) + VOLATILITY**2 / 2) / 252
    traded = on["leverage"].sum() / NAMES / days
    commission = weighted(2e4 * COMMISSION / on["price"], on["leverage"])
    edge, stop = a_day / traded + commission, weighted(on["stop"], on["leverage"])
    long = on[on["side"] > 0].dropna(subset=["entry", "plus5", "exit"]).copy()
    for c in ("entry", "plus5", "exit"):
        long[c] = long[c].clip(upper=CAP)
    long["kind"] = long["entry"] + long["exit"]
    long["likely"] = long["entry"] + STOPPED * long["plus5"] + (1 - STOPPED) * long["exit"]
    long["edge"] = edge * long["stop"] / stop
    cheap = long[2 * long["entry"] <= FILTER_SHARE * long["edge"]]
    cost, w = weighted(long["kind"], long["leverage"]), cheap["leverage"]
    return {
        "days": days,
        "names": len(x),
        "broke_out": len(on) / len(x),
        "long_a_day": len(long) / days,
        "traded_a_day": traded,
        "stop": stop,
        "net_edge": a_day / traded,
        "commission": commission,
        "published_edge": edge,
        "edge_r": a_day / traded / stop,
        "cost": cost,
        "cost_median": long["kind"].median(),
        "cost_likely": weighted(long["likely"], long["leverage"]),
        "entry_median": long["entry"].median(),
        "exit_median": long["exit"].median(),
        "filtered_a_day": len(cheap) / days,
        "filtered_cost": weighted(cheap["likely"], w),
        "filtered_edge": weighted(cheap["edge"], w),
        "main_closed": cost >= edge,
        "filter_closed": not (
            len(cheap) / days >= MIN_FILTERED
            and weighted(cheap["likely"], w) <= weighted(cheap["edge"], w) / 2
        ),
    }


# ---------------------------------------------------------------- data
class SharedLimiter(RateLimiter):
    """Even spacing over several threads."""

    def __init__(self, per_minute: int) -> None:
        super().__init__(per_minute)
        self.inner, self.lock = IntervalLimiter(per_minute / 60), threading.Lock()

    def acquire(self) -> None:
        with self.lock:
            self.inner.acquire()


def must_stop(now: pd.Timestamp) -> bool:
    """01:40 to 02:30 (backups), and on weekdays 08:45 to 16:30 New York time."""
    minute = now.hour * 60 + now.minute
    return 100 <= minute < 150 or (now.weekday() < 5 and 525 <= minute < 990)


class Source:
    def __init__(self) -> None:
        keys = load_secrets(Path(".env"))
        self.http = AlpacaHttp(
            keys.require("alpaca_api_key"),
            keys.require("alpaca_secret_key"),
            limiter=SharedLimiter(CALLS_A_MINUTE),
            retries=6,
            timeout=60,
        )
        self.calendar = MarketCalendar()
        self.days = self.calendar.sessions(date(2016, 1, 4), END)
        half, broad = OpenHalf.load(DATA, load_system_config().reserve), DATA / "universe/us_broad"
        lists = pd.concat([pd.read_parquet(broad / f"{b}.parquet") for b in ("large", "mid", "small")])
        lists = lists[lists["effective_date"] <= END]
        reserved = lists["symbol"].map(lambda s: half.company(s)[1]).astype(bool)  # also the large ones
        self.lists = lists[~reserved]
        self.starts = sorted(self.lists["effective_date"].unique())
        parts = []
        for symbol in sorted(self.lists["symbol"].unique()):
            path = DATA / f"bars/sip/1Day/symbol={symbol}/all.parquet"
            if path.exists():
                parts.append(pd.read_parquet(path, columns=["high", "low", "close", "volume"]).reset_index())
        daily = pd.concat(parts)
        daily["day"] = daily["timestamp"].dt.tz_convert(NY).dt.date
        self.daily = daily[(daily["volume"] > 0) & (daily["day"] <= END)].drop(columns="timestamp")
        actions = pd.concat(
            [
                pd.read_parquet(DATA / "actions/actions.parquet"),
                pd.read_parquet(broad / "inherited_actions.parquet"),
            ]
        )
        fixes = pd.read_parquet(broad / "action_fixes.parquet")[["id", "symbol", "fix"]]
        s = actions.merge(fixes, on=["id", "symbol"], how="left")
        s = s[(s["kind"] == "split") & s["fix"].isna() & (s["ratio"] > 0) & (s["ex_date"] <= END)]
        self.splits = s[["symbol", "ex_date", "ratio"]].drop_duplicates()
        self.guard, self.busy = threading.Lock(), {d: threading.Lock() for d in self.days}

    def listed(self, day: date) -> set[str]:
        start = max(s for s in self.starts if s <= day)
        return set(self.lists.loc[self.lists["effective_date"] == start, "symbol"])

    def times(self, day: date) -> tuple[pd.Timestamp, pd.Timestamp]:
        first, last = self.calendar.open_close(day)
        return pd.Timestamp(first).tz_convert("UTC"), pd.Timestamp(last).tz_convert("UTC")

    def bars(self, names: list[str], start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
        """Raw SIP minute bars from `start` up to and without `end`."""
        query = {
            "symbols": ",".join(names),
            "timeframe": "1Min",
            "start": start.isoformat(),
            "end": (end - pd.Timedelta(seconds=1)).isoformat(),
            "limit": 10_000,
            "adjustment": "raw",
            "feed": "sip",
            "sort": "asc",
        }
        rows = [
            (s, b["t"], b["o"], b["h"], b["l"], b["c"], b["v"])
            for page in self.http.pages(f"{DATA_URL}/v2/stocks/bars", query)
            for s, found in (page.get("bars") or {}).items()
            for b in found
        ]
        out = pd.DataFrame(rows, columns=["symbol", "t", "open", "high", "low", "close", "volume"])
        return out.assign(t=pd.to_datetime(out["t"], utc=True))

    def opening(self, day: date) -> pd.DataFrame:
        """The five first minutes of everybody on the list then or up to LOOKBACK sessions later."""
        path = OWN / f"open/{day}.parquet"
        with self.busy[day]:
            if not path.exists():
                later = self.days[min(self.days.index(day) + LOOKBACK, len(self.days) - 1)]
                start = self.times(day)[0]
                found = self.bars(
                    sorted(self.listed(day) | self.listed(later)), start, start + pd.Timedelta(minutes=5)
                )
                path.parent.mkdir(parents=True, exist_ok=True)
                found.to_parquet(path.with_suffix(".tmp"))
                path.with_suffix(".tmp").replace(path)
            return pd.read_parquet(path)

    def spread(self, symbol: str, at: pd.Timestamp) -> float:
        query = {
            "feed": "sip",
            "start": (at - pd.Timedelta(seconds=10)).isoformat(),
            "end": (at + pd.Timedelta(seconds=WINDOW)).isoformat(),
            "limit": 10_000,
            "sort": "asc",
        }
        found = self.http.get(f"{DATA_URL}/v2/stocks/{symbol}/quotes", query).get("quotes") or []
        return half_spread(found, at, len(found) >= 10_000)

    def measure(self, day: date) -> pd.DataFrame:
        i, (start, end) = self.days.index(day), self.times(day)
        with ThreadPoolExecutor(THREADS) as pool:
            openings = list(pool.map(self.opening, self.days[i - LOOKBACK : i + 1]))
        past = pd.DataFrame(
            {
                d: o.groupby("symbol")["volume"].sum()
                for d, o in zip(self.days[i - LOOKBACK : i], openings, strict=False)
            }
        )
        listed = openings[-1][openings[-1]["symbol"].isin(self.listed(day))]
        before = self.daily[self.daily["day"].isin(set(self.days[i - LOOKBACK - 1 : i]))]
        x = ranked(listed, past, before, self.splits, day)
        x["side"] = np.sign(x["close"] - x["open"]).astype(int)
        later = self.bars(list(x["symbol"]), start + pd.Timedelta(minutes=5), end - pd.Timedelta(minutes=10))
        x["broke"] = [
            breakout(later[later["symbol"] == s], high, low, side)
            for s, high, low, side in zip(x["symbol"], x["high"], x["low"], x["side"], strict=True)
        ]
        x["price"] = np.where(x["side"] > 0, x["high"], x["low"])
        last = end - pd.Timedelta(minutes=5)

        def spreads(row: tuple[str, int, pd.Timestamp]) -> list[float]:
            symbol, side, broke = row
            if side <= 0 or pd.isna(broke):
                return [float("nan")] * 3
            entry = broke + pd.Timedelta(minutes=1)
            return [self.spread(symbol, t) for t in (entry, min(entry + pd.Timedelta(minutes=5), last), last)]

        with ThreadPoolExecutor(THREADS) as pool:
            x[["entry", "plus5", "exit"]] = list(
                pool.map(spreads, zip(x["symbol"], x["side"], x["broke"], strict=True))
            )
        keep = [
            "symbol",
            "rank",
            "eligible",
            "relative",
            "price",
            "atr",
            "shares",
            "side",
            "broke",
            "entry",
            "plus5",
            "exit",
        ]
        return x[keep].assign(day=day)

    def sample(self) -> list[date]:
        """PER_YEAR random full sessions of each year, in random order."""
        rng, out = np.random.default_rng(SEED), []
        for year in range(FIRST.year, END.year + 1):
            full = [
                d
                for d in self.days
                if d.year == year
                and d >= FIRST
                and self.times(d)[1] - self.times(d)[0] == pd.Timedelta(hours=6.5)
            ]
            out += list(rng.choice(np.array(full, dtype=object), PER_YEAR, replace=False))
        rng.shuffle(out)
        return out


def collect() -> None:
    source = Source()
    (OWN / "costs").mkdir(parents=True, exist_ok=True)
    for day in source.sample():
        path = OWN / f"costs/{day}.parquet"
        if path.exists():
            continue
        if must_stop(pd.Timestamp.now(tz=NY)):
            print("stopped by the clock: run it again later")
            return
        source.measure(day).to_parquet(path.with_suffix(".tmp"))
        path.with_suffix(".tmp").replace(path)
        print(day, source.http.calls, flush=True)
    print("complete")


def report() -> None:
    x = pd.concat([pd.read_parquet(f) for f in sorted((OWN / "costs").glob("*.parquet"))])
    r = judge(x)
    print(pd.Series(r).to_string())
    days = [d for _, d in x.groupby("day")]
    rng = np.random.default_rng(SEED)
    drawn = [
        judge(pd.concat([days[i].assign(day=n) for n, i in enumerate(rng.integers(0, len(days), len(days)))]))
        for _ in range(1000)
    ]
    beyond = [d["cost"] - d["published_edge"] for d in drawn]
    for name in ("published_edge", "cost", "cost_likely"):
        print(f"{name}: 95% interval", np.percentile([d[name] for d in drawn], [2.5, 97.5]).round(1))
    print(
        "cost less edge: 95% interval",
        np.percentile(beyond, [2.5, 97.5]).round(1),
        "| share of draws with cost below edge",
        np.mean(np.array(beyond) < 0),
    )
    long = x[(x["side"] > 0) & x["broke"].notna()].dropna(subset=["entry", "plus5", "exit"])
    long = long.assign(kind=long["entry"] + long["exit"], stop=1e3 * long["atr"] / long["price"])
    print("quotes missing:", int(((x["side"] > 0) & x["broke"].notna()).sum() - len(long)))
    print(
        long[["entry", "plus5", "exit", "kind", "stop", "relative"]]
        .describe(percentiles=[0.1, 0.25, 0.5, 0.75, 0.9])
        .round(1)
    )
    clock = long["broke"].dt.tz_convert(NY)
    minute = clock.dt.hour * 60 + clock.dt.minute - 575
    year = pd.to_datetime(long["day"]).dt.year
    for name, by in (
        ("rank", pd.cut(long["rank"], [0, 5, 10, 20])),
        ("relative volume", pd.cut(long["relative"], [0, 3, 10, 30, 1e9])),
        ("dollars a day, millions", pd.cut(long["shares"] * long["price"] / 1e6, [0, 50, 100, 250, 1e9])),
        ("minutes after 09:35", pd.cut(minute, [-1, 0, 5, 30, 400])),
        ("year", pd.cut(year, [2015, 2019, 2023, 2026])),
    ):
        g = long.groupby(by.rename(name), observed=True)
        print(
            g[["entry", "plus5", "exit", "kind", "stop"]]
            .median()
            .round(1)
            .assign(trades=g.size())
            .to_string()
        )
    for part, what in (
        (0.5, "half of the quoted spread"),
        (0.56, "56% of it, the backlog's bar for reopening"),
    ):
        print(f"cost if fills paid {what}: {part * r['cost']:.1f} kind, {part * r['cost_likely']:.1f} likely")


# ---------------------------------------------------------------- made-up data
def check() -> None:
    day, earlier = date(2024, 1, 31), [d.date() for d in pd.bdate_range("2024-01-10", periods=15)]
    minutes = pd.date_range("2024-01-31 14:30", periods=5, freq="min", tz="UTC")

    def five(symbol: str, volume: float, price: float = 50.0) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "symbol": symbol,
                "t": minutes,
                "open": price,
                "high": price + 1,
                "low": price - 1,
                "close": price + 0.5,
                "volume": volume,
            }
        )

    opening = pd.concat(
        [five("A", 300), five("SPLIT", 400), five("QUIET", 50), five("CHEAP", 900, 4.0), five("NEW", 900)]
    )
    past = pd.DataFrame(500.0, index=["A", "SPLIT", "QUIET", "CHEAP", "NEW"], columns=earlier[1:])
    daily = pd.concat(
        [
            pd.DataFrame(
                {"symbol": s, "day": earlier, "high": 51.0, "low": 49.0, "close": 50.0, "volume": 2_000_000}
            )
            for s in past.index
        ]
    )
    daily = daily[(daily["symbol"] != "NEW") | (daily["day"] > earlier[3])]
    ex = earlier[8]
    old = (daily["symbol"] == "SPLIT") & (daily["day"] < ex)
    daily.loc[old, ["high", "low", "close"]] *= 2
    daily.loc[old, "volume"] //= 2
    past.loc["SPLIT", [d for d in earlier[1:] if d < ex]] /= 2
    splits = pd.DataFrame(
        [("SPLIT", ex, 2.0), ("A", date(2024, 2, 5), 2.0)], columns=["symbol", "ex_date", "ratio"]
    )
    x = ranked(opening, past, daily, splits, day)
    assert x["symbol"].tolist() == ["SPLIT", "A"]  # CHEAP, QUIET and NEW are out; a later split is not used
    assert np.allclose(x["relative"], [4.0, 3.0])
    assert np.allclose(x["atr"], 2.0)
    assert np.allclose(x["shares"], 2e6)
    assert x["eligible"].tolist() == [2, 2]

    later = pd.DataFrame({"t": minutes, "high": [51, 51, 51.1, 52, 50], "low": [49, 48.9, 50, 50, 50]})
    assert breakout(later, 51.0, 49.0, 1) == minutes[2]
    assert breakout(later, 51.0, 49.0, -1) == minutes[1]
    assert pd.isna(breakout(later, 51.0, 49.0, 0))
    assert pd.isna(breakout(later, 60.0, 49.0, 1))

    at = minutes[0]

    def quote(second: float, bid: float, ask: float) -> dict[str, Any]:
        return {"t": (at + pd.Timedelta(seconds=second)).isoformat(), "bp": bid, "ap": ask}

    standing = [quote(-5, 99.9, 100.1), quote(5, 99.7, 100.3), quote(10, 0, 100), quote(15, 100, 100)]
    assert np.isclose(half_spread(standing, at), (5 * 10 + 5 * 30 + 5 * 0) / 15)
    assert np.isnan(half_spread([], at))
    assert np.isnan(half_spread([quote(0, 101, 100)], at))

    # 20 names a day, stop 50 bps: twice the part, 1.5 times the account if three in four break out
    def book(entry: float, exit_: float) -> pd.DataFrame:
        n = NAMES * 10
        return pd.DataFrame(
            {
                "day": np.repeat(range(10), NAMES),
                "price": 100.0,
                "atr": 5.0,
                "side": 1,
                "broke": [pd.NaT if k % 4 == 0 else at for k in range(n)],
                "entry": entry,
                "plus5": entry,
                "exit": exit_,
            }
        )

    dear, fair, tight = judge(book(10, 2)), judge(book(4, 1)), judge(book(0.5, 0.5))
    day_bps = 1e4 * (np.log(1.416) + 0.148**2 / 2) / 252
    assert np.isclose(dear["traded_a_day"], 1.5)
    assert np.isclose(dear["published_edge"], day_bps / 1.5 + 0.7)
    assert np.isclose(dear["cost"], 12)
    assert (dear["main_closed"], dear["filter_closed"]) == (True, True)
    assert (fair["main_closed"], fair["filter_closed"]) == (False, True)
    assert (tight["main_closed"], tight["filter_closed"]) == (False, False)
    assert must_stop(pd.Timestamp("2026-12-26 01:45"))
    assert must_stop(pd.Timestamp("2026-12-23 09:00"))
    assert not must_stop(pd.Timestamp("2026-12-26 09:00"))
    print("ok")


if __name__ == "__main__":
    commands = {"check": check, "collect": collect, "report": report}
    if len(sys.argv) != 2 or sys.argv[1] not in commands:
        raise SystemExit(__doc__)
    commands[sys.argv[1]]()
