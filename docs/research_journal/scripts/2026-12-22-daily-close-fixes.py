"""Wrong daily closes in the SIP bars, against two other sources (journal 2026-12-22-daily-closes).

Run with the main checkout as the working directory (it holds `data/` and the keys):

    python <this script> collect          # official closing auctions of every band member by month; resumable
    python <this script> build <fixes.csv>  # compare, confirm with Yahoo, write the corrections

Market data only, up to the research cutoff. No orders, strategies or registry.

The rule: a daily close is corrected when it differs by more than 30 bps from the official closing price of
the stock's listing exchange, and Yahoo's close (made comparable by undoing later splits) is within 10 bps of
that official price. Without both, nothing is changed.
"""

import argparse
import sys
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd

from walkforward.data.ratelimit import IntervalLimiter
from walkforward.data.sources.alpaca import DATA_URL, AlpacaHttp
from walkforward.research.splits import research_cutoff
from walkforward.secrets import load_secrets

FOLDER = Path("data/official_closes")
BARS = Path("data/bars/sip/1Day")
START = date(2016, 1, 4)
CORE = [
    "DIA",
    "GLD",
    "IWM",
    "QQQ",
    "SPY",
    "TLT",
    "XLB",
    "XLE",
    "XLF",
    "XLI",
    "XLK",
    "XLP",
    "XLU",
    "XLV",
    "XLY",
]
CALLS_PER_MINUTE = 80
SYMBOLS_PER_CALL = 500
WRONG_BPS, CONFIRM_BPS = 30.0, 10.0
CLOSING = {"6": 0, "M": 1}  # the closing auction's trade first, then the official closing price


def members() -> dict[pd.Period, list[str]]:
    """Every band member of each month, with the core ETFs."""
    parts = [pd.read_parquet(f"data/universe/us_broad/{band}.parquet") for band in ("large", "mid", "small")]
    parts.append(pd.read_parquet("data/universe/universe.parquet"))
    frame = pd.concat([p[["effective_date", "symbol"]] for p in parts])
    month = pd.to_datetime(frame["effective_date"]).dt.to_period("M")
    listed = frame.groupby(month)["symbol"].agg(lambda s: sorted({*s, *CORE})).to_dict()
    # daily bars start before the first membership: its members stand in for those months
    first = min(listed)
    early = dict.fromkeys(pd.period_range(START, first.start_time, freq="M"), listed[first])
    return {**early, **listed}


def collect() -> None:
    keys = load_secrets()
    http = AlpacaHttp(
        keys.require("alpaca_api_key"),
        keys.require("alpaca_secret_key"),
        limiter=IntervalLimiter(CALLS_PER_MINUTE / 60),  # type: ignore[arg-type]  # same interface
        retries=6,
        timeout=60,
    )
    cutoff = research_cutoff(date.today(), 6)
    FOLDER.mkdir(parents=True, exist_ok=True)
    for month, symbols in sorted(members().items()):
        path = FOLDER / f"{month}.parquet"
        first, last = max(month.start_time.date(), START), min(month.end_time.date(), cutoff)
        if path.exists() or first > last:
            continue
        rows: list[dict[str, Any]] = []
        for i in range(0, len(symbols), SYMBOLS_PER_CALL):
            params = {
                "symbols": ",".join(symbols[i : i + SYMBOLS_PER_CALL]),
                "start": first.isoformat(),
                "end": last.isoformat(),
                "feed": "sip",
                "limit": 10_000,
            }
            for page in http.pages(f"{DATA_URL}/v2/stocks/auctions", params):
                for symbol, days in (page.get("auctions") or {}).items():
                    rows += [
                        {
                            "symbol": symbol,
                            "session": d["d"],
                            "price": p["p"],
                            "size": p.get("s", 0),
                            "condition": p.get("c", ""),
                            "exchange": p.get("x", ""),
                        }
                        for d in days
                        for p in d.get("c") or []
                    ]
        pd.DataFrame(rows).to_parquet(path, index=False)
        print(month, len(symbols), "symbols,", len(rows), "prints,", http.calls, "calls", flush=True)


def official() -> pd.DataFrame:
    """One price a symbol and session: the closing print of the exchange with the largest auction."""
    a = pd.concat([pd.read_parquet(p) for p in sorted(FOLDER.glob("*.parquet"))], ignore_index=True)
    a["rank"] = a["condition"].map(CLOSING)
    a = a.dropna(subset=["rank"])
    a["exchange"] = a["exchange"].replace("T", "Q")
    key = ["symbol", "session"]
    largest = a.sort_values("size").drop_duplicates(key, keep="last")[[*key, "exchange"]]
    a = a.merge(largest, on=[*key, "exchange"]).sort_values(["rank", "size"], ascending=[True, False])
    out: pd.DataFrame = a.drop_duplicates(key)[[*key, "price", "size", "exchange"]]
    return out.reset_index(drop=True)


def compared() -> pd.DataFrame:
    """Official prices next to the cached daily close."""
    frames = []
    for symbol, g in official().groupby("symbol"):
        path = BARS / f"symbol={symbol}" / "all.parquet"
        if not path.exists():
            continue
        b = pd.read_parquet(path, columns=["close"]).reset_index()
        day = pd.to_datetime(b["timestamp"]).dt.tz_convert("America/New_York").dt.strftime("%Y-%m-%d")
        frames.append(g.merge(pd.DataFrame({"session": day, "vendor_close": b["close"]}), on="session"))
    out = pd.concat(frames, ignore_index=True)
    out["bps"] = (out["vendor_close"] / out["price"] - 1) * 1e4
    return out


def yahoo(symbol: str, sessions: list[str]) -> dict[str, float]:
    """Yahoo's closes as traded at the time: later splits are undone."""
    import yfinance  # noqa: PLC0415 - optional

    begin = pd.Timestamp(min(sessions)) - pd.Timedelta(days=4)
    try:
        h = yfinance.Ticker(symbol).history(start=begin.date().isoformat(), auto_adjust=False)
    except Exception as exc:
        print(symbol, "Yahoo:", type(exc).__name__)
        return {}
    if h.empty:
        return {}
    ratio = h["Stock Splits"].where(h["Stock Splits"] > 0, 1.0)
    later = ratio[::-1].cumprod()[::-1] / ratio  # splits after each day
    raw = (h["Close"] * later).set_axis(pd.DatetimeIndex(h.index).strftime("%Y-%m-%d"))
    return {s: float(raw[s]) for s in sessions if s in raw.index}


def build(target: Path) -> None:
    c = compared()
    print(
        f"{len(c):,} closes compared, {c['symbol'].nunique():,} symbols, {c['session'].nunique():,} sessions"
    )
    for limit in (30, 100, 300):
        print(f"off by more than {limit} bps: {(c['bps'].abs() > limit).sum():,}")
    bad = c[c["bps"].abs() > WRONG_BPS].copy()
    found = {s: yahoo(str(s), sorted(g["session"])) for s, g in bad.groupby("symbol")}
    bad["yahoo"] = [found[s].get(d) for s, d in zip(bad["symbol"], bad["session"], strict=True)]
    bad["yahoo_bps"] = (bad["yahoo"].astype(float) / bad["price"] - 1).abs() * 1e4
    bad["fixed"] = bad["yahoo_bps"] <= CONFIRM_BPS
    bad.to_parquet(FOLDER.parent / "official_closes_flagged.parquet", index=False)
    print(bad.groupby(bad["session"].str[:4])["fixed"].agg(["size", "sum"]).to_string())
    print("no Yahoo price:", int(bad["yahoo"].isna().sum()))
    print(bad["session"].value_counts().head(12).to_string())
    fixes = bad[bad["fixed"]].sort_values(["session", "symbol"])
    out = fixes[["symbol", "session", "vendor_close"]].assign(close=fixes["price"])
    target.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(target, index=False, lineterminator="\n")
    print(f"{len(out)} corrections written to {target}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("command", choices=["collect", "build"])
    parser.add_argument("target", type=Path, nargs="?")
    args = parser.parse_args()
    if args.command == "collect":
        collect()
    elif args.target is None:
        parser.error("build needs the file to write")
    else:
        build(args.target)
    return 0


if __name__ == "__main__":
    sys.exit(main())
