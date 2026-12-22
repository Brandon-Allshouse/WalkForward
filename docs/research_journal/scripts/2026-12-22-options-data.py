"""Data for journal 2026-12-22-options: Cboe indexes, SPY and T-bill history, SPY option minute bars.

Run with the main checkout as the working directory (it holds `data/` and the keys):

    python <this script> history   # public files: Cboe index histories, SPY (Yahoo), 3-month T-bill (FRED)
    python <this script> plan      # offline: strikes for every session, from prices known at 15:30
    python <this script> bars      # network, resumable, 55 calls a minute: bars of the planned contracts
    python <this script> snapshot  # current quotes of six underlyings, to measure spreads only
    python <this script> sample    # how often puts trade in 30 random afternoons, and how far prints bounce

Everything goes to `data/options/`. Nothing after the research cutoff is kept, except the snapshot's quotes.
Market data only: no orders, no returns, no registry.
"""

import argparse
import io
import math
import sys
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pandas as pd

from walkforward.config import load_system_config
from walkforward.data import service
from walkforward.data.bars import NY, Feed, Timeframe
from walkforward.data.ratelimit import IntervalLimiter
from walkforward.data.service import DataContext
from walkforward.data.sources.alpaca import DATA_URL, AlpacaHttp
from walkforward.research.splits import research_cutoff
from walkforward.secrets import load_secrets

ROOT = Path("data/options")
CBOE = "https://cdn.cboe.com/api/global/us_indices/daily_prices/{}_History.csv"
INDEXES = ["WPUT", "PUT", "PUTY", "BXM", "BXMD", "CNDR", "BFLY", "CMBO", "CLL", "PPUT", "VIX"]
TBILL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DTB3"
FIRST = date(2024, 1, 18)  # Alpaca's first option bars
HOLD, MOVE, WIDTH = 5, 0.5, 5  # sessions; expected moves out of the money; dollars
SESSIONS_A_YEAR = 252
CALLS_PER_MINUTE = 55
OPTION_BARS = f"{DATA_URL}/v1beta1/options/bars"
OPTION_TRADES = f"{DATA_URL}/v1beta1/options/trades"


def cutoff() -> date:
    return research_cutoff(date.today(), load_system_config().evaluator.research_cutoff_months)


def client() -> AlpacaHttp:
    keys = load_secrets()
    return AlpacaHttp(
        keys.require("alpaca_api_key"), keys.require("alpaca_secret_key"),
        limiter=IntervalLimiter(CALLS_PER_MINUTE / 60), retries=6,  # type: ignore[arg-type]
    )  # fmt: skip


def utc(stamp: pd.Timestamp) -> str:
    return stamp.tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%SZ")


def occ(expiry: date, right: str, strike: int) -> str:
    return f"SPY{expiry:%y%m%d}{right}{strike * 1000:08d}"


def history() -> None:
    import yfinance  # noqa: PLC0415 - network only

    ROOT.mkdir(parents=True, exist_ok=True)
    last = pd.Timestamp(cutoff())
    columns = {}
    with httpx.Client(follow_redirects=True, timeout=60) as http:
        for name in INDEXES:
            raw = pd.read_csv(io.StringIO(http.get(CBOE.format(name)).raise_for_status().text))
            raw.index = pd.DatetimeIndex(pd.to_datetime(raw["DATE"]))
            columns[name] = raw["CLOSE" if name == "VIX" else name].astype(float)
        bill = pd.read_csv(io.StringIO(http.get(TBILL).raise_for_status().text), na_values=".")
    bill.index = pd.DatetimeIndex(pd.to_datetime(bill.iloc[:, 0]))
    columns["TBILL"] = bill["DTB3"].astype(float)
    spy = yfinance.download(
        "SPY", start="1993-01-01", end=str((last + pd.Timedelta(days=1)).date()), auto_adjust=True,
        progress=False, multi_level_index=False,
    )  # fmt: skip
    columns["SPY_TR"] = spy["Close"].astype(float)
    table = pd.DataFrame(columns).sort_index()
    table = table[(table.index >= "1986-01-01") & (table.index <= last)]
    table.index.name = "session"
    table.to_parquet(ROOT / "history.parquet")
    print(table.apply(lambda c: f"{c.first_valid_index()} .. {c.last_valid_index()}, {c.count()} rows"))


def spy_minutes(ctx: DataContext, start: date, end: date) -> pd.DataFrame:
    bars = ctx.cache.get_bars(["SPY"], start, end, Timeframe.MIN1, feed=Feed.SIP, offline=True)
    return bars.droplevel("symbol")


def plan(ctx: DataContext) -> None:
    """One row a session; the decision uses the last SPY price at 15:30 and the VIX of the previous close."""
    vix = pd.read_parquet(ROOT / "history.parquet")["VIX"].dropna()
    cal, last = ctx.calendar, cutoff()
    sessions = cal.sessions(FIRST, last)
    minutes = spy_minutes(ctx, sessions[0], sessions[-1])
    rows = []
    for t, expiry in zip(sessions, sessions[HOLD:], strict=False):
        early = pd.Timedelta(hours=3 if cal.is_half_day(t) else 0)
        early_exit = pd.Timedelta(hours=3 if cal.is_half_day(expiry) else 0)
        decision = pd.Timestamp(f"{t} 15:30", tz=NY) - early
        seen = minutes[(minutes.index < decision) & (minutes.index >= decision - pd.Timedelta(minutes=10))]
        price = float(seen["close"].iloc[-1])  # bars are stamped at their start: the last one has ended
        level = float(vix[vix.index < pd.Timestamp(t)].iloc[-1])
        move = MOVE * level / 100 * math.sqrt(HOLD / SESSIONS_A_YEAR)
        put, call = round(price * (1 - move)), round(price * (1 + move))
        rows.append(
            {
                "session": t, "expiry": expiry, "decision": decision, "price": price, "vix": level,
                "put_short": occ(expiry, "P", put), "put_long": occ(expiry, "P", put - WIDTH),
                "call_short": occ(expiry, "C", call), "call_long": occ(expiry, "C", call + WIDTH),
                "exit": pd.Timestamp(f"{expiry} 15:00", tz=NY) - early_exit,
            }
        )  # fmt: skip
    table = pd.DataFrame(rows)
    table.to_parquet(ROOT / "plan.parquet", index=False)
    print(f"{len(table)} sessions, {table['session'].iloc[0]} .. {table['session'].iloc[-1]}")
    print(((table["price"] - table["put_short"].str[-8:].astype(int) / 1000) / table["price"]).describe())


def bars() -> None:
    folder = ROOT / "minutes"
    folder.mkdir(exist_ok=True)
    table, http = pd.read_parquet(ROOT / "plan.parquet"), client()
    for i, p in enumerate(table.to_dict("records")):
        path = folder / f"{p['session']}.parquet"
        if path.exists():
            continue
        symbols = [p[k] for k in ("put_short", "put_long", "call_short", "call_long")]
        params = {"symbols": ",".join(symbols), "timeframe": "1Min", "start": utc(p["decision"]),
                  "end": utc(p["exit"] + pd.Timedelta(minutes=59)), "limit": 10_000}  # fmt: skip
        rows: list[dict[str, Any]] = []
        for page in http.pages(OPTION_BARS, params):
            for symbol, found in (page.get("bars") or {}).items():
                rows += [{"symbol": symbol, **b} for b in found]
        frame = pd.DataFrame(rows, columns=["symbol", "t", "o", "h", "l", "c", "v", "n", "vw"])
        frame["t"] = pd.to_datetime(frame["t"], utc=True)
        frame.to_parquet(path, index=False)
        if i % 50 == 0:
            print(f"{i + 1}/{len(table)} sessions, {http.calls} calls", flush=True)
    print(f"done, {http.calls} calls")


def snapshot() -> None:
    http, rows = client(), []
    today = pd.Timestamp.today()
    window = {"expiration_date_gte": str((today + pd.Timedelta(days=2)).date()),
              "expiration_date_lte": str((today + pd.Timedelta(days=9)).date())}  # fmt: skip
    for name in ["SPY", "IWM", "SLV", "GDX", "EEM", "XLF"]:
        params = {"feed": "indicative", "type": "put", "limit": 1000, **window}
        for page in http.pages(f"{DATA_URL}/v1beta1/options/snapshots/{name}", params):
            for symbol, s in page["snapshots"].items():
                quote, greeks = s.get("latestQuote") or {}, s.get("greeks") or {}
                rows.append({"underlying": name, "symbol": symbol, "bid": quote.get("bp"),
                             "ask": quote.get("ap"), "delta": greeks.get("delta")})  # fmt: skip
    d = pd.DataFrame(rows)
    d.to_parquet(ROOT / f"snapshot_{today:%Y%m%d_%H%M}.parquet", index=False)
    d["spread"], d["mid"] = d["ask"] - d["bid"], (d["ask"] + d["bid"]) / 2
    d["delta"] = pd.cut(d["delta"].abs(), [0.02, 0.10, 0.20, 0.35, 0.55])
    print(
        d.groupby(["underlying", "delta"], observed=True)[["spread", "mid"]]
        .quantile(np.array([0.5, 0.75]))
        .round(3)
    )


def sample(ctx: DataContext) -> None:
    cal, http = ctx.calendar, client()
    days = [d for d in cal.sessions(FIRST, cutoff()) if not cal.is_half_day(d)][:-HOLD]
    rng = np.random.default_rng(1)
    counts, prints = [], []
    for i in sorted(rng.choice(len(days), 30, replace=False)):
        t, expiry = days[i], cal.offset_sessions(days[i], HOLD)
        at = pd.Timestamp(f"{t} 15:30", tz=NY)
        price = float(spy_minutes(ctx, t, t)["open"][at.tz_convert("UTC")])
        near = {round(price * (1 - k / 100)) for k in range(4)}
        strikes = sorted(near | {k - WIDTH for k in near})
        symbols = [occ(expiry, "P", k) for k in strikes]
        span = {"start": utc(at), "end": utc(at + pd.Timedelta(minutes=29)), "limit": 10_000}
        found: dict[str, int] = {}
        for page in http.pages(OPTION_BARS, {"symbols": ",".join(symbols), "timeframe": "1Min", **span}):
            for symbol, b in (page.get("bars") or {}).items():
                found[symbol] = found.get(symbol, 0) + len(b)
        counts += [
            {"below_pct": round((1 - k / price) * 100), "minutes": found.get(s, 0)}
            for k, s in zip(strikes, symbols, strict=True)
        ]
        middle = symbols[len(symbols) // 2]
        page = http.get(OPTION_TRADES, {"symbols": middle, **span})
        prints += [
            {"symbol": middle, "t": x["t"], "p": x["p"]} for x in (page.get("trades") or {}).get(middle, [])
        ]
    print(pd.DataFrame(counts).groupby("below_pct")["minutes"].describe().round(1).to_string())
    d = pd.DataFrame(prints)
    d["t"] = pd.to_datetime(d["t"], format="ISO8601")
    d = d.sort_values(["symbol", "t"])
    g = d.groupby("symbol")
    close = g["t"].diff().dt.total_seconds() <= 1
    print("price change between prints at most 1 s apart:")
    print(g["p"].diff().abs()[close].describe(percentiles=[0.5, 0.9, 0.95]).round(4).to_string())


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("command", choices=["history", "plan", "bars", "snapshot", "sample"])
    command = parser.parse_args().command
    if command == "history":
        history()
    elif command == "bars":
        bars()
    elif command == "snapshot":
        snapshot()
    else:
        ctx = service.open_data(load_system_config(), None, offline=True)
        (plan if command == "plan" else sample)(ctx)
    return 0


if __name__ == "__main__":
    sys.exit(main())
