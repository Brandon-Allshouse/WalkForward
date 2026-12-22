"""Opening and closing auctions of the top 100, and first quotes (journal 2026-12-22-opening-auction-cost).

Run with the main checkout as the working directory (it holds `data/`, `experiments/` and the keys):

    python <this script> auctions   # every member and traded symbol by month, resumable, about 110 calls
    python <this script> quotes     # 1,200 champion fills at two times, resumable, 2,400 calls
    python <this script> bars       # minute bars 09:30-09:45 for buys and sells beyond the live limit
    python <this script> etfs       # auctions of the core ETFs, for the check of the daily bars
    python <this script> origin     # which trade set the bar's open, 16 champion fills that differ by 3 bps

Market data only, up to the research cutoff: no orders, strategies or registry. 50 calls a minute.
"""

import argparse
import sys
from datetime import date
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd

from walkforward.data.ratelimit import IntervalLimiter
from walkforward.data.sources.alpaca import DATA_URL, AlpacaHttp
from walkforward.research.splits import research_cutoff
from walkforward.secrets import load_secrets

OPEN_RUN, CLOSE_RUN = "20261222-061947-eebcf655", "20261222-061748-3378f404"
START, END = date(2018, 5, 1), date(2026, 6, 18)
FOLDER = Path("data/opening_auction")
SEED, PER_SIDE = 20261222, 600
CALLS_PER_MINUTE = 50
CORE = "DIA,GLD,IWM,QQQ,SPY,TLT,XLB,XLE,XLF,XLI,XLK,XLP,XLU,XLV,XLY"
PART = 100
NY = ZoneInfo("America/New_York")


def client() -> AlpacaHttp:
    keys = load_secrets()
    return AlpacaHttp(
        keys.require("alpaca_api_key"),
        keys.require("alpaca_secret_key"),
        limiter=IntervalLimiter(CALLS_PER_MINUTE / 60),  # type: ignore[arg-type]  # same interface
        retries=6,
        timeout=60,
    )


def run_fills(run: str) -> pd.DataFrame:
    """A stored run's fills with their New York session (ISO date) and time."""
    fills = pd.read_parquet(f"experiments/runs/{run}/fills.parquet")
    local = pd.DatetimeIndex(fills.index).tz_convert(NY)
    return fills.assign(session=local.strftime("%Y-%m-%d"), clock=local.strftime("%H:%M")).reset_index(
        drop=True
    )


def fetch_auctions(http: AlpacaHttp, params: dict[str, Any]) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for page in http.pages(f"{DATA_URL}/v2/stocks/auctions", params):
        for symbol, days in (page.get("auctions") or {}).items():
            for day in days:
                for kind in ("o", "c"):
                    rows += [
                        {"symbol": symbol, "session": day["d"], "kind": kind, **p}
                        for p in day.get(kind) or []
                    ]
    names = {"p": "price", "s": "size", "x": "exchange", "c": "condition", "t": "time"}
    return pd.DataFrame(rows).rename(columns=names)


def etfs(http: AlpacaHttp) -> None:
    params = {"symbols": CORE, "start": "2018-05-01", "end": END.isoformat(), "feed": "sip"}
    frame = fetch_auctions(http, {**params, "limit": 10_000})
    frame.to_parquet(FOLDER / "etf-auctions.parquet", index=False)
    print(http.calls, "calls,", len(frame), "prints")


def auctions(http: AlpacaHttp) -> None:
    traded = pd.concat([run_fills(OPEN_RUN), run_fills(CLOSE_RUN)])
    universe = pd.read_parquet("data/universe/us_broad/large.parquet")
    for month in pd.period_range(START, END, freq="M"):
        path = FOLDER / f"auctions-{month}.parquet"
        if path.exists():
            continue
        effective = pd.to_datetime(universe["effective_date"]).dt.to_period("M")
        symbols = set(universe.loc[effective == month, "symbol"])
        symbols |= set(traded.loc[traded["session"].str[:7] == str(month), "symbol"])
        params = {
            "symbols": ",".join(sorted(symbols)),
            "start": month.start_time.date().isoformat(),
            "end": min(month.end_time.date(), END).isoformat(),
            "feed": "sip",
            "limit": 10_000,
        }
        frame = fetch_auctions(http, params)
        frame.to_parquet(path, index=False)
        print(month, len(symbols), "symbols,", frame["symbol"].nunique(), "answered,", len(frame), flush=True)


def official(kind: str, files: str = "auctions-*.parquet") -> pd.DataFrame:
    """One row a symbol and session: the listing exchange's auction price, shares and time."""
    a = pd.concat([pd.read_parquet(p) for p in sorted(FOLDER.glob(files))])
    a["time"] = pd.to_datetime(a["time"], utc=True, format="ISO8601")
    a = a[a["time"].dt.tz_convert(NY).dt.hour >= 9]  # a few records are stamped midnight
    a["exchange"] = a["exchange"].replace("T", "Q")
    key = ["symbol", "session"]
    # each auction can be reported several times (trade and official price): its largest print counts once
    sizes = a.groupby([*key, "exchange", "kind"])["size"].max().groupby([*key, "exchange"]).sum()
    listing = sizes.reset_index().sort_values("size").drop_duplicates(key, keep="last")
    a = a.merge(listing[[*key, "exchange"]], on=[*key, "exchange"])
    trade, price = ("O", "Q") if kind == "o" else ("6", "M")
    a = a[(a["kind"] == kind) & a["condition"].isin([trade, price])]
    a = a.assign(second=a["condition"] == price).sort_values(["second", "size"], ascending=[True, False])
    one: pd.DataFrame = a.drop_duplicates(key).set_index(key)
    return one[["price", "size", "time", "exchange", "condition"]]


def quotes(http: AlpacaHttp) -> None:
    path = FOLDER / "quote-plan.parquet"
    if not path.exists():
        fills = run_fills(OPEN_RUN)[["symbol", "session", "side"]].drop_duplicates()
        opens = official("o")[["price", "time"]].rename(columns={"price": "auction", "time": "printed"})
        fills = fills.join(opens, on=["symbol", "session"], how="inner")
        picked = pd.concat(
            [fills[fills["side"] == s].sample(PER_SIDE, random_state=SEED) for s in ("buy", "sell")]
        )
        both = pd.concat([picked.assign(slot="1s"), picked.assign(slot="09:31")])
        plan = both.sample(frac=1, random_state=SEED).reset_index(drop=True)
        plan.to_parquet(path, index=False)
    plan = pd.read_parquet(path)
    for first in range(0, len(plan), PART):
        out = FOLDER / f"quotes-{first:04d}.parquet"
        if out.exists():
            continue
        rows = []
        for i, row in plan.iloc[first : first + PART].iterrows():
            start = row["printed"] + pd.Timedelta(seconds=1)
            if row["slot"] == "09:31":
                start = max(start, pd.Timestamp(f"{row['session']} 09:31", tz=NY).tz_convert("UTC"))
            params = {
                "start": start.strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
                "end": (start + pd.Timedelta(seconds=10)).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
                "feed": "sip",
                "sort": "asc",
                "limit": 50,
            }
            page = http.get(f"{DATA_URL}/v2/stocks/{row['symbol']}/quotes", params)
            for q in page.get("quotes") or []:
                rows.append({"plan": i, "t": q["t"], "bid": float(q["bp"]), "ask": float(q["ap"])})
        pd.DataFrame(rows, columns=["plan", "t", "bid", "ask"]).to_parquet(out, index=False)
        print(first + PART, "of", len(plan), flush=True)


def bars(http: AlpacaHttp) -> None:
    missed = pd.read_parquet(FOLDER / "missed.parquet")  # written by the report
    rows = []
    for session, group in missed.groupby("session"):
        start = pd.Timestamp(f"{session} 09:30", tz=NY).tz_convert("UTC")
        params = {
            "symbols": ",".join(sorted(set(group["symbol"]))),
            "timeframe": "1Min",
            "start": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "end": (start + pd.Timedelta(minutes=14)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "limit": 10_000,
            "adjustment": "raw",
            "feed": "sip",
        }
        for page in http.pages(f"{DATA_URL}/v2/stocks/bars", params):
            for symbol, items in (page.get("bars") or {}).items():
                rows += [{"symbol": symbol, "session": session, **b} for b in items]
    pd.DataFrame(rows).to_parquet(FOLDER / "missed-bars.parquet", index=False)
    print(len(rows), "bars")


def origin(http: AlpacaHttp) -> None:
    o = official("o")[["price", "time"]].rename(columns={"price": "price_auction"})
    f = run_fills(OPEN_RUN).join(o, on=["symbol", "session"])
    f = f.dropna(subset=["price_auction"])
    f = f[(1e4 * (f["price_auction"] / f["reference_price"] - 1)).abs() > 3]
    not_eligible = set("ITUZ47BWCNRVPHM9QL")  # odd lots, late, extended hours, averaged, contingent, official
    for row in f.drop_duplicates(["symbol", "session"]).sample(16, random_state=3).to_dict("records"):
        start = pd.Timestamp(f"{row['session']} 09:30", tz=NY).tz_convert("UTC")
        params = {
            "start": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "end": (start + pd.Timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "feed": "sip",
            "limit": 3000,
        }
        trades = http.get(f"{DATA_URL}/v2/stocks/{row['symbol']}/trades", params).get("trades") or []
        first = next((t for t in trades if not not_eligible & set(t["c"])), None)
        print(row["symbol"], row["session"], "bar", row["reference_price"], end=" ")
        print("auction", row["price_auction"], f"{row['time']:%H:%M:%S.%f}", "first round-lot trade", first)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("command", choices=["auctions", "quotes", "bars", "etfs", "origin"])
    args = parser.parse_args()
    if research_cutoff(date.today(), 6) < END:
        raise SystemExit("END is past the research cutoff")
    FOLDER.mkdir(exist_ok=True)
    commands = {"auctions": auctions, "quotes": quotes, "bars": bars, "etfs": etfs, "origin": origin}
    commands[args.command](client())
    return 0


if __name__ == "__main__":
    sys.exit(main())
