"""Real spreads of the 16 funds just after the open (journal 2026-12-22-yesterdays-losers).

    python <this script>    # from the main checkout: 672 calls, about seven minutes, resumable; then a table

Consolidated quotes of 09:30:30 to 09:32 on four fixed sessions a year (the 10th of January, April, July and
October or the next session), 2016 to 2026. Market data only: no orders, no registry.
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
    "frequent", Path(__file__).with_name("2026-12-22-frequent-etf-rules.py")
)
assert _spec is not None
assert _spec.loader is not None
frequent = importlib.util.module_from_spec(_spec)
sys.modules["frequent"] = frequent
_spec.loader.exec_module(frequent)

OUT = Path("data/odd_ideas/etf/spreads")
FUNDS = [*frequent.SECTORS, *frequent.INDUSTRIES]
MONTHS = [(y, m) for y in range(2016, 2027) for m in (1, 4, 7, 10) if (y, m) < (2026, 6)]
CALLS_PER_MINUTE, LIMIT, WIDEST = 100, 10000, 2000.0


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
    for year, month in MONTHS:
        day = calendar.sessions(pd.Timestamp(year, month, 10).date(), pd.Timestamp(year, month, 20).date())[0]
        path = OUT / f"{day}.parquet"
        if path.exists():
            continue
        opened = pd.Timestamp(calendar.open_close(day)[0]).tz_convert("UTC")
        start, end = opened + pd.Timedelta(seconds=30), opened + pd.Timedelta(minutes=2)
        rows = []
        for s in FUNDS:
            query = {"start": start.isoformat(), "end": end.isoformat(), "feed": "sip", "limit": LIMIT}
            raw = http.get(f"{DATA_URL}/v2/stocks/{s}/quotes", query).get("quotes") or []
            q = pd.DataFrame(raw, columns=["t", "bp", "ap"])
            at = (pd.to_datetime(q["t"], utc=True, format="ISO8601") - start).dt.total_seconds()
            until = (
                float(at.iloc[-1]) if len(q) == LIMIT else (end - start).total_seconds()
            )  # cut by the limit
            h = quoted_half_spread(at, q["bp"], q["ap"], until, WIDEST)
            rows.append({"day": str(day), "symbol": s, "quotes": len(q), "half_bps": h.mean_bps,
                         "median_bps": h.median_bps, "invalid": h.invalid_share})  # fmt: skip
        pd.DataFrame(rows).to_parquet(path)
    d = pd.concat([pd.read_parquet(f) for f in sorted(OUT.glob("*.parquet"))])
    print("rows", len(d), "without a usable quote", int(d["half_bps"].isna().sum()))
    print(d.groupby("symbol")[["half_bps", "median_bps"]].mean().round(2).T.to_string())
    print(
        d.groupby(d["day"].str[:4])["half_bps"].mean().round(2).to_dict(),
        "all",
        round(d["half_bps"].mean(), 2),
    )


if __name__ == "__main__":
    main()
