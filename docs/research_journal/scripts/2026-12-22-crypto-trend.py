"""Short trend following in bitcoin and ether through US funds (journal 2026-12-22-crypto-trend).

From the main checkout:
    python <this script> check            # made-up data: signals, clock changes, returns, costs, no lookahead
    python <this script> fetch            # resumable: hourly coin prices from Coinbase's public market data
    python <this script> count            # offline: coverage, data checks, power; prints no return of a rule
    python <this script> study [run id]   # offline, registered once; an id completes an interrupted run
"""

import importlib.util
import math
import sys
import time
from datetime import date
from pathlib import Path

import httpx
import numpy as np
import pandas as pd

from walkforward.data.calendar import MarketCalendar
from walkforward.research.splits import research_cutoff

_spec = importlib.util.spec_from_file_location(
    "timing", Path(__file__).with_name("2026-12-22-weekly-market-timing.py")
)
assert _spec is not None
assert _spec.loader is not None
timing = importlib.util.module_from_spec(_spec)
sys.modules["timing"] = timing
_spec.loader.exec_module(timing)
first = timing.first
_spec = importlib.util.spec_from_file_location("ten", Path(__file__).with_name("2026-12-22-ten-odd-ideas.py"))
assert _spec is not None
assert _spec.loader is not None
ten = importlib.util.module_from_spec(_spec)
sys.modules["ten"] = ten
_spec.loader.exec_module(ten)

FOLDER = Path("data/crypto_trend")
URL = "https://api.exchange.coinbase.com/products/{}/candles"
END, SPLIT = date(2026, 6, 18), "2021-01-01"
COINS = {"BTC": "2015-07-20", "ETH": "2016-05-18"}  # first day of hourly prices
START = {"BTC": date(2015, 9, 1), "ETH": date(2016, 7, 1)}  # first session judged
FUND = {"BTC": "IBIT", "ETH": "ETHA"}
PAUSE, CHUNK = 1.5, 300  # seconds between requests, candles a request
STALE = pd.Timedelta(hours=14)  # the longest silence at a needed time: 13 hours on 2018-08-10
NY, HOUR = "America/New_York", pd.Timedelta(hours=1)
TRADE = pd.Timedelta(minutes=30)  # traded at 10:00
FOUR_WEEKS, ONE_WEEK, AVERAGE = 28, 7, 20  # calendar days
COST, FEE = 5e-4, 0.0025  # a side at 1x; a year
MIN_T, POWER_Z, MOST_GAP = 2.39, 0.84, 0.01  # one-sided 2.5% shared by three rules; 80% power
RULES = ("four_weeks", "one_week", "average_20")


# ---------------------------------------------------------------- data
def months(coin: str) -> list[str]:
    return [str(m) for m in pd.period_range(COINS[coin], END, freq="M")]


def file(coin: str, month: str) -> Path:
    return FOLDER / f"{coin}-{month}.parquet"


def fetch() -> None:
    FOLDER.mkdir(parents=True, exist_ok=True)
    stop = pd.Timestamp(END, tz="UTC") + pd.Timedelta(days=1)
    with httpx.Client(timeout=30) as http:
        for coin, begin in COINS.items():
            for month in months(coin):
                path = file(coin, month)
                if path.exists():
                    continue
                at = max(pd.Timestamp(f"{month}-01", tz="UTC"), pd.Timestamp(begin, tz="UTC"))
                until = min(pd.Timestamp(f"{month}-01", tz="UTC") + pd.offsets.MonthBegin(1), stop)
                rows: list[list[float]] = []
                while at < until:
                    last = min(at + (CHUNK - 1) * HOUR, until - HOUR)
                    rows += candles(http, coin, at, last)
                    at = last + HOUR
                write(rows, path, until)
                print(path.name, len(rows), flush=True)


def candles(http: httpx.Client, coin: str, start: pd.Timestamp, end: pd.Timestamp) -> list[list[float]]:
    query = {"granularity": 3600, "start": start.isoformat(), "end": end.isoformat()}
    for attempt in range(6):
        time.sleep(PAUSE * 2**attempt)
        try:
            r = http.get(URL.format(f"{coin}-USD"), params=query)
        except httpx.TransportError:
            continue
        if r.status_code == 429 or r.status_code >= 500:
            continue
        r.raise_for_status()
        return list(r.json())
    raise SystemExit("no answer after six tries; run fetch again later")


def write(rows: list[list[float]], path: Path, until: pd.Timestamp) -> None:
    d = pd.DataFrame(rows, columns=["start", "low", "high", "open", "close", "volume"])
    d["start"] = pd.to_datetime(d["start"], unit="s", utc=True)
    d = d[d["start"] < until].drop_duplicates("start").sort_values("start")
    if d.empty:
        raise SystemExit(f"no prices for {path.name}")
    part = path.with_suffix(".part")
    d.to_parquet(part, index=False)
    part.replace(path)


def hourly(coin: str) -> pd.Series:
    """Last trade of each hour, indexed by the END of the hour: known from that moment on."""
    missing = [m for m in months(coin) if not file(coin, m).exists()]
    if missing:
        raise SystemExit(f"{coin}: {len(missing)} months not fetched")
    d = pd.concat([pd.read_parquet(file(coin, m)) for m in months(coin)])
    return pd.Series(d["close"].to_numpy(dtype=float), pd.DatetimeIndex(d["start"]) + HOUR).sort_index()


def price_at(prices: pd.Series, moments: pd.DatetimeIndex) -> np.ndarray:
    """The last price known at each moment, at most STALE old."""
    return prices.reindex(moments, method="ffill", tolerance=STALE).to_numpy(dtype=float)


def sessions(start: date, end: date) -> pd.DataFrame:
    calendar = MarketCalendar()
    days = calendar.sessions(start, end)
    hours = [calendar.open_close(d) for d in days]
    return pd.DataFrame({k: pd.DatetimeIndex([h[i] for h in hours]) for i, k in enumerate(("open", "close"))},
                        index=pd.DatetimeIndex(days))  # fmt: skip


# ---------------------------------------------------------------- rules
def days_before(close: pd.Series, days: int) -> pd.DatetimeIndex:
    """The same New York clock time that many calendar days earlier."""
    local = pd.DatetimeIndex(close).tz_convert(NY).tz_localize(None) - pd.Timedelta(days=days)
    return local.tz_localize(NY).tz_convert("UTC")


def signals(prices: pd.Series, close: pd.Series) -> pd.DataFrame:
    """Wanted position (0 or 1) known at each session's close; NaN without enough history."""
    past = {k: price_at(prices, days_before(close, k)) for k in {*range(AVERAGE), ONE_WEEK, FOUR_WEEKS}}
    now = past[0]
    level = {"four_weeks": past[FOUR_WEEKS], "one_week": past[ONE_WEEK],
             "average_20": np.mean([past[k] for k in range(AVERAGE)], axis=0)}  # fmt: skip
    out = pd.DataFrame(
        {k: np.where(np.isnan(now + v), np.nan, now > v) for k, v in level.items()}, close.index
    )
    week = pd.Series(close.index.to_period("W-SUN"), close.index)
    decides = week != week.shift(1)  # the week's first session, so the weekend is in the price
    for k in ("four_weeks", "one_week"):
        out[k] = out[k].where(decides).ffill()
    return out


def coin_returns(prices: pd.Series, s: pd.DataFrame) -> pd.DataFrame:
    """`night` (last close to 10:00, weekends included), `day` (10:00 to the close), the fund's fee."""
    close, ten_am = (price_at(prices, pd.DatetimeIndex(x)) for x in (s["close"], s["open"] + TRADE))
    before = np.concatenate([[np.nan], close[:-1]])
    gap = pd.Series(s.index, s.index).diff().dt.days
    return pd.DataFrame({"night": ten_am / before - 1, "day": close / ten_am - 1, "fee": FEE * gap / 365},
                        index=s.index)  # fmt: skip


def earn(a: pd.DataFrame, bill: pd.Series, wanted: pd.Series) -> pd.DataFrame:
    """Daily returns above T-bills. Decided at a close, traded at 10:00 of the next session."""
    day = wanted.shift(1)
    night = day.shift(1)
    trade = (day - night).abs()
    week = pd.Series(a.index.to_period("W-SUN"), a.index)
    renewed = ((week != week.shift(1)) & (day == 1) & (night == 1)).astype(float)
    gross = (1 + night * a["night"]) * (1 + day * a["day"]) - 1 - night * a["fee"]
    out = pd.DataFrame({"weight": (night + day) / 2, "trade": trade, "fund": gross})
    out["gross"] = gross - out["weight"] * bill
    for k, times in (("1x", 1), ("2x", 2)):
        out[k] = out["gross"] - times * COST * trade
    out["renewed"] = out["1x"] - 2 * COST * renewed  # sold and bought back every week
    out["no_interest"] = gross - COST * trade  # idle cash earns nothing
    return out


# ---------------------------------------------------------------- measures
def under_water(total: pd.Series) -> tuple[int, float]:
    """Longest time below an earlier peak in calendar days (the end counts), and the share of sessions."""
    wealth = np.concatenate([[1.0], (1 + total).cumprod()])
    days = pd.DatetimeIndex([total.index[0] - pd.Timedelta(days=1), *total.index])
    at_peak = wealth >= np.maximum.accumulate(wealth)
    peaks = pd.Series(days.where(at_peak)).ffill()
    return int((pd.Series(days) - peaks).dt.days.max()), float(1 - at_peak[1:].mean())


def fall(total: pd.Series) -> float:
    return float(first.max_drawdown(pd.Series(np.concatenate([[1.0], (1 + total).cumprod()]))))


def yearly(total: pd.Series) -> float:
    return float(100 * (np.prod(1 + total) ** (252 / len(total)) - 1))


def week_low(total: pd.Series) -> float:
    return float(100 * ((1 + total).groupby(total.index.to_period("W-SUN")).prod() - 1).min())


def judge(x: pd.DataFrame, held: pd.Series, spy: pd.Series, bill: pd.Series) -> dict[str, float]:
    """`x`, `held` (the coin less the fund's fee) and `spy` above T-bills, one period."""
    held, spy, bill = (k.reindex(x.index) for k in (held, spy, bill))
    mix = x["weight"].mean() * held
    against, market = first.compare(x["1x"], held), first.compare(x["1x"], spy)
    total = x["1x"] + bill
    longest, share = under_water(total)
    small = 1000 * np.concatenate([[1.0], (1 + x["no_interest"]).cumprod()])
    return {
        "sessions": len(x), "exposure": float(x["weight"].mean()),
        "switches_year": float(252 * x["trade"].mean()),
        "sharpe": against["sharpe"], "sharpe_2x": float(first.sharpe_ratio(x["2x"], 252)),
        "sharpe_renewed": float(first.sharpe_ratio(x["renewed"], 252)),
        "coin_sharpe": against["spy_sharpe"], "coin_t": against["paired_t"],
        "spy_sharpe": market["spy_sharpe"], "spy_t": market["paired_t"],
        "extra_pct": float(252e2 * (x["1x"] - mix).mean()), "extra_t": first.mean_t(x["1x"] - mix),
        "extra_2x_pct": float(252e2 * (x["2x"] - mix).mean()),
        "year_pct": yearly(total), "mix_year_pct": yearly(mix + bill), "coin_year_pct": yearly(held + bill),
        "spy_year_pct": yearly(spy + bill),
        "drawdown": fall(total), "drawdown_2x": fall(x["2x"] + bill), "mix_drawdown": fall(mix + bill),
        "coin_drawdown": fall(held + bill), "spy_drawdown": fall(spy + bill),
        "worst_day_pct": float(100 * total.min()), "worst_week_pct": week_low(total),
        "coin_worst_day_pct": float(100 * (held + bill).min()), "coin_worst_week_pct": week_low(held + bill),
        "longest_under_water_days": longest, "under_water_share": share,
        "usd1000_end": float(small[-1]), "usd1000_low": float(small.min()),
        "usd1000_biggest_fall": float((np.maximum.accumulate(small) - small).max()),
    }  # fmt: skip


def verdict(rows: dict[str, dict[str, float]], rule: str) -> dict[str, bool]:
    def good(name: str) -> bool:
        r = rows[f"{name} {rule}"]
        return r["extra_pct"] > 0 and r["sharpe"] > r["coin_sharpe"]

    whole, late = rows[f"BTC whole {rule}"], rows[f"BTC late {rule}"]
    return {
        "beats_mix": whole["extra_pct"] > 0 and whole["extra_t"] >= MIN_T,
        "sharpe_above_coin_2x": whole["extra_2x_pct"] > 0
        and min(whole["sharpe"], whole["sharpe_2x"]) > whole["coin_sharpe"],
        "both_periods": good("BTC early") and good("BTC late"),
        "smaller_fall_than_mix": all(
            min(r["drawdown"], r["drawdown_2x"]) > r["mix_drawdown"] for r in (whole, late)
        ),
        "ether": good("ETH whole") and good("ETH late"),
        "sharpe_above_spy": all(min(r["sharpe"], r["sharpe_2x"]) > r["spy_sharpe"] for r in (whole, late)),
    }


# ---------------------------------------------------------------- the real data
def load(coin: str) -> tuple[pd.Series, pd.DataFrame, pd.DataFrame]:
    """Hourly prices, sessions from the first usable one, wanted positions."""
    if research_cutoff(date.today(), 6) < END:
        raise SystemExit("END lies after the research cutoff")
    prices = hourly(coin)
    s = sessions(date.fromisoformat(COINS[coin]), END)
    return prices, s, signals(prices, s["close"])


def from_start(coin: str, d: pd.DataFrame) -> pd.DataFrame:
    return d[d.index >= pd.Timestamp(START[coin])]


def detectable(exposure: float, vol: float, years: float) -> float:
    """Smallest true gain a year over the constant mix found with 80% power, if days were independent."""
    return (MIN_T + POWER_Z) * math.sqrt(exposure * (1 - exposure)) * vol / math.sqrt(years)


def count() -> None:
    for coin in COINS:
        prices, s, wanted = load(coin)
        a = coin_returns(prices, s)
        use = from_start(coin, a).index
        grid = pd.date_range(prices.index[0], prices.index[-1], freq="h")
        moments = pd.DatetimeIndex([*s.loc[use, "close"], *(s.loc[use, "open"] + TRADE)])
        assert not a.loc[use].isna().any().any()
        assert not wanted.shift(2).loc[use].isna().any().any()
        silent, late = len(grid.difference(prices.index)), int((~moments.isin(prices.index)).sum())
        print(f"\n{coin}: {prices.index[0]} to {prices.index[-1]}, {len(prices)} hours, {silent} silent")
        print(f"  {len(use)} sessions from {use[0]:%Y-%m-%d}; {late} of {len(moments)} prices are older")
        vol = float(((1 + a["night"]) * (1 + a["day"]) - 1).loc[use].std() * math.sqrt(252))
        for rule in RULES:
            day = wanted[rule].shift(1).loc[use]
            for part, d in (("whole", day), ("late", day[day.index >= SPLIT])):
                p, years = float(d.mean()), len(d) / 252
                gain = detectable(p, vol, years)
                switches, ratio = 252 * d.diff().abs().mean(), gain / (vol * math.sqrt(p))
                print(
                    f"  {rule:11s} {part:5s} in {p:.0%}, {switches:.0f} switches a year, {years:.1f} years, "
                    f"volatility {vol:.0%}, detectable {100 * gain:.0f}% a year = Sharpe {ratio:.2f}"
                )
        fund = ten.asset(FUND[coin])["total"]
        close = pd.Series(price_at(prices, pd.DatetimeIndex(s["close"])), s.index)
        both = pd.DataFrame({"fund": fund, "coin": close.pct_change() - a["fee"]}).dropna()
        gap = float(np.prod((1 + both["fund"]) / (1 + both["coin"])) ** (252 / len(both)) - 1)
        print(f"  {FUND[coin]} against the coin less its fee: {len(both)} sessions, correlation "
              f"{both.corr().iloc[0, 1]:.4f}, gap {1e4 * gap:.0f} bps a year, "
              f"{'fits' if abs(gap) < MOST_GAP else 'DOES NOT FIT'}")  # fmt: skip
        other = sorted(Path("data/lead_lag").glob("bitcoin-*.parquet"))
        if coin == "BTC" and other:
            b = pd.concat([pd.read_parquet(f) for f in other]).drop_duplicates("timestamp")
            alpaca = b.set_index(pd.DatetimeIndex(b["timestamp"]) + pd.Timedelta(minutes=5))[
                "close"
            ].sort_index()
            off = (alpaca.reindex(moments).to_numpy(dtype=float) / price_at(prices, moments) - 1) * 1e4
            off = np.abs(off[~np.isnan(off)])
            print(f"  against Alpaca at {len(off)} moments: median {np.median(off):.1f} bps apart, "
                  f"99% within {np.quantile(off, 0.99):.1f}, most {off.max():.0f}")  # fmt: skip


def study(run_id: str) -> None:
    bill = timing.french()["bill"]
    spy_total = ten.asset("SPY")["total"]
    rows: dict[str, dict[str, float]] = {}
    series: dict[str, pd.DataFrame] = {}
    years = {}
    for coin in COINS:
        prices, s, wanted = load(coin)
        a = coin_returns(prices, s)
        cash = bill.reindex(a.index)
        spy = spy_total.reindex(a.index) - cash
        always = earn(a, cash, pd.Series(1.0, a.index))
        for rule in RULES:
            x = from_start(coin, earn(a, cash, wanted[rule]))
            assert not x.isna().any().any()
            assert not spy.reindex(x.index).isna().any()
            series[f"{coin}_{rule}"] = x
            late = x.index >= SPLIT
            for part, mask in (("whole", late | ~late), ("early", ~late), ("late", late)):
                rows[f"{coin} {part} {rule}"] = judge(x[mask], always["gross"], spy, cash)
            years[f"{coin} {rule}"] = x["1x"] + cash.reindex(x.index)
        years[f"{coin} held"] = (always["gross"] + cash).reindex(x.index)
        years[f"SPY from {coin} start"] = (spy + cash).reindex(x.index)
    checks = {f"{rule}_{k}": v for rule in RULES for k, v in verdict(rows, rule).items()}
    config = {"journal": "2026-12-22-crypto-trend", "end": str(END), "split": SPLIT, "cost": COST, "fee": FEE,
              "days": [FOUR_WEEKS, ONE_WEEK, AVERAGE], "min_t": MIN_T,
              "start": {k: str(v) for k, v in START.items()}}  # fmt: skip
    main = f"BTC_{RULES[0]}"
    others = {f"crypto_trend_{k}": x["1x"] for k, x in series.items() if k != main}
    frames = {k: x.rename(index=str).rename_axis("session") for k, x in series.items()}
    first.register(f"crypto_trend_{main}", "etf:crypto_trend", config, {"rows": rows}, checks, series[main],
                   others, frames, frames[main], run_id=run_id)  # fmt: skip
    print(pd.DataFrame(rows).round(2).to_string())
    table = {k: (1 + v).groupby(v.index.year).prod() - 1 for k, v in years.items()}
    print((100 * pd.DataFrame(table)).round(0).to_string())
    for rule in RULES:
        print(rule, "passes" if all(verdict(rows, rule).values()) else "falsified", verdict(rows, rule))


# ---------------------------------------------------------------- made-up data
def flat_hours(start: str, end: str, value: float = 100.0) -> pd.Series:
    return pd.Series(value, pd.date_range(start, end, freq="h", tz="UTC"))


def check_signals() -> None:
    # clock change: 16:00 is 21:00 UTC until Friday 2024-03-08 and 20:00 UTC from Monday the 11th
    s = sessions(date(2024, 2, 1), date(2024, 3, 29))
    assert s.loc["2024-03-08", "close"] == pd.Timestamp("2024-03-08 21:00", tz="UTC")
    assert s.loc["2024-03-11", "close"] == pd.Timestamp("2024-03-11 20:00", tz="UTC")
    assert days_before(s["close"].loc[["2024-03-11"]], 7)[0] == pd.Timestamp("2024-03-04 21:00", tz="UTC")
    half = sessions(date(2023, 11, 24), date(2023, 11, 24))  # closes at 13:00
    assert days_before(half["close"], 28)[0] == pd.Timestamp("2023-10-27 17:00", tz="UTC")

    # returns: Friday close 100, Monday 10:00 (14:00 UTC) 110 after a weekend, Monday close 99
    p = flat_hours("2024-01-01", "2024-04-01")
    p.loc["2024-03-09 12:00+00:00":"2024-03-11 14:00+00:00"] = 110.0
    p.loc["2024-03-11 15:00+00:00":] = 99.0
    a = coin_returns(p, s)
    assert np.isclose(a.loc["2024-03-11", "night"], 0.10)
    assert np.isclose(a.loc["2024-03-11", "day"], -0.10)
    assert np.isclose(a.loc["2024-03-11", "fee"], 3 * 0.0025 / 365)
    assert a.loc["2024-03-08", "fee"] == 0.0025 / 365

    # signals: a week is decided at its first close. Monday 99 < 100 a week, four weeks ago and on average
    w = signals(p, s["close"])
    assert (w.loc["2024-03-11":"2024-03-15", ["four_weeks", "one_week"]] == 0).all().all()
    p2 = p.copy()
    p2.loc["2024-03-12 15:00+00:00":] = 120.0  # Tuesday: the daily rule reacts, the weekly ones wait
    w2 = signals(p2, s["close"])
    assert w2.loc["2024-03-11":"2024-03-12", "average_20"].tolist() == [0, 1]
    assert w2.loc["2024-03-12":"2024-03-18", "one_week"].tolist() == [0, 0, 0, 0, 1]
    # Monday 25th: 120 a week before and 120 now is not above it; four weeks before it was 100
    assert w2.loc["2024-03-25", ["one_week", "four_weeks"]].tolist() == [0, 1]
    # the average holds 20 calendar days, today included: the day 19 days ago counts, the one before does not
    for value, wanted in ((119.5, 0), (118.5, 1)):  # averages 101.025 and 100.975 against 101 now
        q = flat_hours("2024-01-01", "2024-04-01")
        q.loc["2024-02-20 00:00+00:00":"2024-02-20 23:00+00:00"] = 1000.0
        q.loc["2024-02-21 00:00+00:00":"2024-02-21 23:00+00:00"] = value
        q.loc["2024-03-11 00:00+00:00":] = 101.0
        assert signals(q, s["close"]).loc["2024-03-11", "average_20"] == wanted


def check_accounts() -> None:
    s = sessions(date(2024, 2, 1), date(2024, 3, 29))
    p = flat_hours("2024-01-01", "2024-04-01")
    # returns and costs by hand: wanted at Friday's close, bought Monday 10:00, sold Tuesday 10:00
    days = s.loc["2024-03-07":"2024-03-14"].index
    a = pd.DataFrame({"night": 0.10, "day": -0.05, "fee": 0.001}, days)
    x = earn(a, pd.Series(0.0002, days), pd.Series([0.0, 1, 0, 0, 0, 0], days))
    assert x["weight"].iloc[2:].tolist() == [0.5, 0.5, 0, 0]
    assert np.isclose(x["1x"].iloc[2], -0.05 - 0.0001 - COST)
    assert np.isclose(x["1x"].iloc[3], 0.10 - 0.001 - 0.0001 - COST)
    assert np.isclose(x["2x"].iloc[3], x["gross"].iloc[3] - 2 * COST)
    assert np.isclose(x["no_interest"].iloc[2], -0.05 - COST)
    held = earn(a, pd.Series(0.0002, days), pd.Series(1.0, days))
    assert np.isclose(held["gross"].iloc[3], 1.10 * 0.95 - 1 - 0.001 - 0.0002)
    # renewed once, on Monday the 11th, although nothing was switched
    assert np.isclose((held["1x"] - held["renewed"]).iloc[2:], [2 * COST, 0, 0, 0]).all()

    # a price older than 14 hours is not used
    holes = p.drop(p.loc["2024-02-14 06:00+00:00":"2024-02-14 23:00+00:00"].index)
    assert np.isnan(price_at(holes, pd.DatetimeIndex(["2024-02-14 21:00+00:00"]))[0])
    assert price_at(holes, pd.DatetimeIndex(["2024-02-14 19:00+00:00"]))[0] == 100

    # changing later prices changes nothing earlier, neither signals nor returns
    rng = np.random.default_rng(1)
    r = p * np.exp(np.cumsum(rng.normal(0, 0.01, len(p))))
    changed = r.copy()
    cut = s.loc["2024-03-13", "close"]
    changed[changed.index > cut] *= rng.uniform(0.5, 2, int((changed.index > cut).sum()))
    pair = []
    for z in (r, changed, r[r.index <= cut]):
        wanted, coin = signals(z, s["close"]), coin_returns(z, s)
        out = pd.concat([wanted, coin, *(earn(coin, 0 * coin["fee"], wanted[k]) for k in RULES)], axis=1)
        pair.append(out.loc[:"2024-03-13"])
    pd.testing.assert_frame_equal(pair[0], pair[1])
    pd.testing.assert_frame_equal(pair[0], pair[2])
    assert (
        not signals(r, s["close"]).loc["2024-03-14":].equals(signals(changed, s["close"]).loc["2024-03-14":])
    )

    # measures: a rule always half invested is the mix itself; peak on day 1, never regained by day 4
    t = pd.Series(
        [0.1, -0.5, 0.2, 0.1], pd.DatetimeIndex(["2024-03-07", "2024-03-08", "2024-03-11", "2024-03-12"])
    )
    assert under_water(t) == (5, 0.75)
    assert np.isclose(fall(t), -0.5)
    assert np.isclose(week_low(t), 100 * (1.1 * 0.5 - 1))
    noise = pd.Series(rng.normal(0, 0.03, 300), pd.bdate_range("2020-01-06", periods=300))
    cash = 0 * noise
    same = pd.DataFrame(
        {"weight": 0.5, "trade": 0.0, **dict.fromkeys(("1x", "2x", "renewed", "no_interest"), noise / 2)}
    )
    j = judge(same, noise, noise, cash)
    assert np.isclose(j["extra_pct"], 0)
    assert np.isclose(j["sharpe"], j["coin_sharpe"])
    assert np.isclose(j["drawdown"], j["mix_drawdown"])
    assert np.isclose(detectable(0.5, 0.6, 9), 3.23 * 0.5 * 0.6 / 3)


def check() -> None:
    check_signals()
    check_accounts()
    print("ok")


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else ""
    if what == "study":
        study(sys.argv[2] if len(sys.argv) > 2 else "")
    elif what in ("check", "fetch", "count"):
        {"check": check, "fetch": fetch, "count": count}[what]()
    else:
        raise SystemExit(__doc__)
