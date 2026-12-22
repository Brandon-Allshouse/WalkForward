"""Spread estimates for mid and small caps from cached daily bars (journal 2026-12-21-small-cap-costs).

Read-only and offline: opens the parquet cache directly, one symbol at a time (a few hundred MB of RAM), makes
no API call, runs no strategy and writes nothing to the registry. Run with the main checkout as the working
directory (it holds `data/`):

    python <this script> estimate --out <file.parquet>   # one row per stock and month (a few minutes)
    python <this script> tables <file.parquet>           # pooled tables by bucket and year
    python <this script> validate                        # ETFs and large caps, daily and minute bars
    python <this script> control <file.parquet>          # stocks whose spread is about one cent, minute bars

To rerun after adding symbols (e.g. delisted stocks): every `symbol=*` directory in the cache is read, so
fetch their bars and corporate actions, then repeat `estimate` and `tables`.

Buckets are point in time: a month's stock is placed by its 60-session mean dollar volume and raw close as of
the last session of the previous month. Estimates are pooled squared and signed (never truncated at zero).
"""

import argparse
import sys
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from walkforward.config import load_system_config
from walkforward.data.bars import session_dates
from walkforward.data.calendar import MarketCalendar
from walkforward.data.symbols import select_candidates
from walkforward.data.universe import rebalance_dates, symbol_stats
from walkforward.research.splits import research_cutoff
from walkforward.research.spread_estimates import BPS, abdi_ranaldo, edge, pool

HISTORY, END = date(2016, 1, 4), date(2026, 6, 18)
ADV_WINDOW, MIN_HISTORY, MIN_PAIRS, MIN_PRICE = 60, 60, 15, 1.0
ADV_EDGES = [0, 0.5e6, 1e6, 2e6, 5e6, 10e6, 25e6, 50e6, 100e6, 500e6, np.inf]
ADV_LABELS = ["<0.5M", "0.5-1M", "1-2M", "2-5M", "5-10M", "10-25M", "25-50M", "50-100M", "100-500M", ">500M"]
PRICE_EDGES = [1, 2, 5, 10, 20, 50, np.inf]
PRICE_LABELS = ["$1-2", "$2-5", "$5-10", "$10-20", "$20-50", "$50+"]
ETFS = [
    "SPY",
    "IWM",
    "QQQ",
    "XLV",
    "XLP",
    "XLI",
    "GLD",
    "XLK",
    "TLT",
    "XLE",
    "XLY",
    "XLF",
    "XLB",
    "DIA",
    "XLU",
]
LARGE = [
    "AAPL",
    "MSFT",
    "NVDA",
    "AMZN",
    "GOOGL",
    "META",
    "JPM",
    "XOM",
    "JNJ",
    "WMT",
    "PG",
    "KO",
    "BAC",
    "INTC",
]
PRICES = ["open", "high", "low", "close"]


def daily_dir(root: Path) -> Path:
    return root / "bars" / "sip" / "1Day"


def load_daily(root: Path, symbol: str) -> pd.DataFrame:
    """Raw daily bars up to END, indexed by session date."""
    b = pd.read_parquet(daily_dir(root) / f"symbol={symbol}" / "all.parquet", columns=[*PRICES, "volume"])
    days = session_dates(pd.DatetimeIndex(b.index.get_level_values("timestamp")))
    b = b[days <= END].copy()
    b["session"] = days[days <= END]
    return b


def ex_dates(root: Path) -> dict[str, set[date]]:
    a = pd.read_parquet(root / "actions" / "actions.parquet", columns=["symbol", "ex_date"])
    return {str(s): set(g) for s, g in a.groupby("symbol")["ex_date"]}


def stocks(root: Path) -> list[str]:
    """Cached common stocks and ADRs (the universe's own candidate filter: no funds, warrants, units)."""
    ref = root / "reference"
    changes = pd.read_parquet(ref / "sp500_changes.parquet")
    candidates, _ = select_candidates(
        pd.read_parquet(ref / "alpaca_assets.parquet"),
        pd.read_parquet(ref / "symbol_directory.parquet"),
        changes.loc[changes["removed"] != "", "removed"],
    )
    cached = {p.name.removeprefix("symbol=") for p in daily_dir(root).glob("symbol=*")}
    return sorted(cached & set(candidates))


def month_rows(b: pd.DataFrame, ex: set[date]) -> Iterator[dict[str, object]]:
    """Signed squared spreads per calendar month; the first pair links to the previous month's last bar."""
    sessions = b["session"].to_numpy()
    month = np.array([d.year * 12 + d.month - 1 for d in sessions])
    o, h, lo, c = (b[p].to_numpy() for p in PRICES)
    linked = np.array([d not in ex for d in sessions])
    starts = np.flatnonzero(np.r_[True, month[1:] != month[:-1]])
    for i, j in zip(starts, [*starts[1:], len(b)], strict=True):
        w = slice(max(i - 1, 0), j)
        e = edge(o[w], h[w], lo[w], c[w], linked[w])
        if e.pairs < MIN_PAIRS:
            continue
        r = np.diff(np.log(c[w]))[linked[w][1:]]
        yield {
            "month": int(month[i]),
            "edge": e.squared,
            "ar": abdi_ranaldo(h[w], lo[w], c[w], linked[w]).squared,
            "vol": float(np.std(r)),
            "pairs": e.pairs,
        }


def estimate(root: Path, out: Path) -> None:
    calendar = MarketCalendar()
    effective = [d for d in rebalance_dates(calendar, HISTORY, END) if d > HISTORY]
    decisions = [calendar.previous_session(d) for d in effective]
    sessions = calendar.sessions(HISTORY, decisions[-1])
    keys = [d.year * 12 + d.month - 1 for d in effective]
    ex = ex_dates(root)
    names = stocks(root)

    def one(symbol: str) -> pd.DataFrame | None:
        b = load_daily(root, symbol)
        if len(b) < MIN_HISTORY:
            return None
        rows = pd.DataFrame(list(month_rows(b, ex.get(symbol, set()))))
        if rows.empty:
            return None
        s = symbol_stats(b.drop(columns="session"), sessions, decisions, ADV_WINDOW)
        s["month"] = keys
        s = s[(s["history"] >= MIN_HISTORY) & (s["close"] >= MIN_PRICE) & (s["dollar_volume"] > 0)]
        rows = rows.merge(s, on="month")
        rows.insert(0, "symbol", symbol)
        return rows

    with ThreadPoolExecutor(4) as pool_:
        frames = [f for f in pool_.map(one, names) if f is not None and len(f)]
    df = pd.concat(frames, ignore_index=True)
    df.to_parquet(out, index=False)
    print(f"{len(names)} stocks, {df['symbol'].nunique()} with estimates, {len(df)} stock-months -> {out}")


def net_of_large(df: pd.DataFrame) -> pd.Series:
    """`edge` minus the same month's mean over stocks trading >= $100M a day.

    True large-cap spreads are a few bps, so what daily bars show there is market-wide price reversal, not
    spread. Subtracting it (squared, same month) removes that common part and its sampling noise.
    """
    large = df[df["dollar_volume"] >= 100e6].groupby("month")["edge"].mean()
    return df["edge"] - df["month"].map(large)


def cell(g: pd.DataFrame, column: str = "edge") -> str:
    """Pooled half-spread per side in bps with its 95% interval."""
    p = pool(g[column], g["month"].to_numpy())
    low, high = p.half_spread_interval_bps()
    return f"{p.half_spread_bps:.0f} [{low:.0f}, {high:.0f}]"


def tables(path: Path) -> None:
    df = pd.read_parquet(path)
    df["adv"] = pd.cut(df["dollar_volume"], ADV_EDGES, labels=ADV_LABELS, right=False)
    df["price"] = pd.cut(df["close"], PRICE_EDGES, labels=PRICE_LABELS, right=False)
    df["year"] = df["month"] // 12
    df["net"] = net_of_large(df)
    pd.set_option("display.width", 250, "display.max_columns", 30)
    print("half-spread per side, bps, pooled signed, [95% interval clustered by month]\n")
    rows = []
    for label, g in df.groupby("adv", observed=True):
        naive = np.sqrt(g["edge"].clip(lower=0)).mean() / 2 / BPS
        rows.append(
            {
                "adv": label,
                "stock-months": len(g),
                "stocks/month": len(g) / g["month"].nunique(),
                "median price": g["close"].median(),
                "median vol %": g["vol"].median() * 100,
                "EDGE": cell(g),
                "net of large caps": cell(g, "net"),
                "AR": cell(g, "ar"),
                "neg %": (g["edge"] < 0).mean() * 100,
                "truncated (biased)": naive,
                "1c tick floor (median)": (0.5 / g["close"]).median() * 100,
            }
        )
    print(pd.DataFrame(rows).round(1).to_string(index=False))
    for column in ("edge", "net", "ar"):
        print(f"\n{column} by dollar volume and price")
        cells = df.groupby(["adv", "price"], observed=True).apply(
            lambda g, col=column: cell(g, col) if len(g) >= 500 else "-", include_groups=False
        )
        print(cells.unstack("price").to_string())
    for column in ("edge", "net"):
        print(f"\n{column} by dollar volume and year")
        cells = df.groupby(["adv", "year"], observed=True).apply(
            lambda g, col=column: f"{pool(g[col], g['month'].to_numpy()).half_spread_bps:.0f}",
            include_groups=False,
        )
        print(cells.unstack("year").to_string())


def minute_sessions(
    root: Path, feed: str, symbol: str, calendar: MarketCalendar, months: list[str]
) -> tuple[list[float], list[date]]:
    """EDGE per session on one-minute bars, regular hours, never linking bars across sessions."""
    values: list[float] = []
    days: list[date] = []
    for m in months:
        path = root / "bars" / feed / "1Min" / f"symbol={symbol}" / f"{m}.parquet"
        if not path.exists():
            continue
        b = pd.read_parquet(path, columns=PRICES)
        ts = pd.DatetimeIndex(b.index.get_level_values("timestamp"))
        b = b[calendar.is_regular_hours(ts).to_numpy()]
        session = session_dates(pd.DatetimeIndex(b.index.get_level_values("timestamp")))
        for d, g in b.groupby(np.asarray(session)):
            if d <= END:
                values.append(edge(*(g[p].to_numpy() for p in PRICES)).squared)
                days.append(d)
    return values, days


def minute_estimate(root: Path, feed: str, symbol: str, calendar: MarketCalendar, months: list[str]) -> str:
    values, days = minute_sessions(root, feed, symbol, calendar, months)
    if not values:
        return "-"
    p = pool(values, days)
    low, high = p.half_spread_interval_bps()
    return f"{p.half_spread_bps:.2f} [{low:.2f}, {high:.2f}]"


def recent_months() -> list[str]:
    return [f"{p.year:04d}-{p.month:02d}" for p in pd.period_range("2025-07", "2026-06", freq="M")]


def control(root: Path, path: Path) -> None:
    """Positive control: liquid low-priced stocks quote about a cent wide, so half a cent / price is known."""
    calendar = MarketCalendar()
    df = pd.read_parquet(path)
    cached = {p.name.removeprefix("symbol=") for p in (root / "bars" / "iex" / "1Min").glob("symbol=*")}
    keys = {int(m[:4]) * 12 + int(m[5:]) - 1: m for m in recent_months()}
    df = df[df["symbol"].isin(cached) & df["month"].isin(list(keys))]
    rows = []
    for symbol, month, close, adv in zip(
        df["symbol"], df["month"], df["close"], df["dollar_volume"], strict=True
    ):
        values, days = minute_sessions(root, "iex", symbol, calendar, [keys[month]])
        rows += [(symbol, d, 50 / close, adv, v) for v, d in zip(values, days, strict=True)]
    m = pd.DataFrame(rows, columns=["symbol", "session", "tick", "adv", "edge"])
    m["tick bucket"] = pd.cut(m["tick"], [0, 0.25, 0.5, 1, 2, 3, 5, 10, 50])
    m["adv bucket"] = pd.cut(m["adv"], ADV_EDGES, labels=ADV_LABELS, right=False)
    out = []
    for by in ("tick bucket", "adv bucket"):
        for label, g in m.groupby(by, observed=True):
            p = pool(g["edge"], g["session"].to_numpy())
            low, high = p.half_spread_interval_bps()
            out.append(
                {
                    "bucket": label,
                    "stocks": g["symbol"].nunique(),
                    "half a cent / price, rms bps": np.sqrt((g["tick"] ** 2).mean()),
                    "minute EDGE (IEX) half-spread, bps": f"{p.half_spread_bps:.1f} [{low:.1f}, {high:.1f}]",
                }
            )
    print(pd.DataFrame(out).round(2).to_string(index=False))


def validate(root: Path) -> None:
    calendar = MarketCalendar()
    ex = ex_dates(root)
    months = recent_months()
    print("half-spread per side, bps; daily bars 2016-01..2026-06, minute bars 2025-07..2026-06")
    rows = []
    for group, symbols, feed in (("ETF", ETFS, "sip"), ("large cap", LARGE, "iex")):
        parts = []
        for symbol in symbols:
            r = pd.DataFrame(list(month_rows(load_daily(root, symbol), ex.get(symbol, set()))))
            parts.append(r)
            rows.append(
                {
                    "group": group,
                    "symbol": symbol,
                    "daily EDGE": cell(r),
                    "daily AR": cell(r, "ar"),
                    f"minute EDGE ({'SIP' if group == 'ETF' else 'IEX'})": minute_estimate(
                        root, feed, symbol, calendar, months
                    ),
                }
            )
        a = pd.concat(parts)
        rows.append({"group": group, "symbol": "POOLED", "daily EDGE": cell(a), "daily AR": cell(a, "ar")})
    print(pd.DataFrame(rows).fillna("").to_string(index=False))


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("estimate").add_argument("--out", type=Path, required=True)
    sub.add_parser("tables").add_argument("path", type=Path)
    sub.add_parser("validate")
    sub.add_parser("control").add_argument("path", type=Path)
    args = parser.parse_args()
    system = load_system_config()
    if research_cutoff(date.today(), system.evaluator.research_cutoff_months) < END:
        raise SystemExit("END is past the research cutoff")
    root = Path(system.data.root)
    if args.command == "estimate":
        estimate(root, args.out)
    elif args.command == "tables":
        tables(args.path)
    elif args.command == "control":
        control(root, args.path)
    else:
        validate(root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
