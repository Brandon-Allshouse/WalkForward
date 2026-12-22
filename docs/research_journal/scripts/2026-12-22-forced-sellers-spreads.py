"""Real spreads of the municipal funds at past New Years (journal 2026-12-22-forced-sellers).

    python <this script>    # from the main checkout: 500 calls, about six minutes, resumable; then a table

Consolidated quotes from three minutes to one minute before the close, on the purchase and the sale session.
Market data only: no orders, no registry.
"""

import importlib.util
import sys
from pathlib import Path

import pandas as pd

from walkforward.data.calendar import MarketCalendar
from walkforward.data.ratelimit import IntervalLimiter
from walkforward.data.sources.alpaca import DATA_URL, AlpacaHttp
from walkforward.research.spread_estimates import quoted_half_spread
from walkforward.secrets import load_secrets

_spec = importlib.util.spec_from_file_location(
    "sellers", Path(__file__).with_name("2026-12-22-forced-sellers.py")
)
assert _spec is not None
assert _spec.loader is not None
sellers = importlib.util.module_from_spec(_spec)
sys.modules["sellers"] = sellers
_spec.loader.exec_module(sellers)

OUT = Path("data/odd_ideas/muni_cef/spreads")
YEARS = range(2017, 2027)  # of the January; quotes start in 2016
CALLS_PER_MINUTE, LIMIT, WIDEST = 100, 1000, 2000.0


def main() -> None:
    calendar, keys = MarketCalendar(), load_secrets()
    http = AlpacaHttp(
        keys.require("alpaca_api_key"),
        keys.require("alpaca_secret_key"),
        limiter=IntervalLimiter(CALLS_PER_MINUTE / 60),
        retries=6,
        timeout=60,
    )
    OUT.mkdir(exist_ok=True)
    for year in YEARS:
        first = calendar.sessions(pd.Timestamp(year, 1, 1).date(), pd.Timestamp(year, 1, 20).date())
        sides = {
            "buy": calendar.offset_sessions(first[0], -sellers.BEFORE - 1),
            "sell": first[sellers.AFTER - 1],
        }
        for side, day in sides.items():
            path = OUT / f"{year}-{side}.parquet"
            if path.exists():
                continue
            close = pd.Timestamp(calendar.open_close(day)[1]).tz_convert("UTC")
            start, end = close - pd.Timedelta(minutes=3), close - pd.Timedelta(minutes=1)
            rows = []
            for s in sellers.FUNDS:
                query = {"start": start.isoformat(), "end": end.isoformat(), "feed": "sip", "limit": LIMIT,
                         "sort": "desc"}  # fmt: skip
                raw = http.get(f"{DATA_URL}/v2/stocks/{s}/quotes", query).get("quotes") or []
                q = pd.DataFrame(raw[::-1], columns=["t", "bp", "ap", "bs", "as"])
                at = (pd.to_datetime(q["t"], utc=True, format="ISO8601") - start).dt.total_seconds()
                h = quoted_half_spread(at, q["bp"], q["ap"], (end - start).total_seconds(), WIDEST)
                rows.append({"year": year, "side": side, "day": str(day), "symbol": s, "quotes": len(q),
                             "half_bps": h.mean_bps, "invalid": h.invalid_share,
                             "price": float((q["bp"] + q["ap"]).median() / 2)})  # fmt: skip
            pd.DataFrame(rows).to_parquet(path)
            print(year, side, day, flush=True)
    d = pd.concat([pd.read_parquet(f) for f in sorted(OUT.glob("*.parquet"))])
    print(d.pivot_table(index="year", columns="side", values="half_bps", aggfunc=["mean", "median"]).round(1))
    print("no usable quote:", int(d["half_bps"].isna().sum()), "of", len(d))
    print(
        "a side, mean over funds and years:",
        round(d["half_bps"].mean(), 1),
        "bps; assumed",
        1e4 * sellers.SIDE,
    )
    print(d.groupby("symbol")["half_bps"].mean().round(1).sort_values().to_dict())


if __name__ == "__main__":
    main()
