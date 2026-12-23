"""Quoted spreads from the collector's IEX quotes (`data/collected/quotes`), summarized per day, and the
reading of any such summaries. Recording is off by default now, and the cost report uses the sampled
full-market quotes (`nbbo.py`, same columns, another folder).

Raw quotes are large (hundreds of MB a day), so each session is reduced once to one row per symbol
and time-of-day bucket: the median and 90th-percentile half-spread in bps, sampled once a second
(time-weighted: a quote counts for as long as it stood) during regular hours, and the share of
seconds with a usable two-sided quote. IEX shows only its own book: for the liquid ETFs that is close
to the national best bid/offer, for single stocks it is often far wider, so stock costs come from
fills, not from these quotes (`max_half_spread_bps` drops thin-book artifacts).
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from walkforward.data.calendar import MarketCalendar

NY = "America/New_York"
SUMMARY_COLUMNS = ["session", "symbol", "bucket", "half_spread_bps", "half_spread_p90_bps", "quoted_share"]


def quote_files(root: Path, session: date) -> dict[str, list[Path]]:
    """Parquet parts per symbol under `<root>/date=<session>/symbol=<SYM>/`."""
    day = root / f"date={session.isoformat()}"
    return {
        d.name.split("=", 1)[1]: sorted(d.glob("*.parquet"))
        for d in sorted(day.glob("symbol=*"))
        if d.is_dir()
    }


def half_spreads(quotes: pd.DataFrame, open_: pd.Timestamp, close: pd.Timestamp) -> pd.Series:
    """Half-spread (bps) each second of the session from the latest quote; NaN without a valid one."""
    q = quotes[(quotes["bid_price"] > 0) & (quotes["ask_price"] > quotes["bid_price"])]
    grid = pd.date_range(open_, close, freq="1s", inclusive="left")
    if q.empty:
        return pd.Series(np.nan, index=grid)
    q = q.set_index(pd.DatetimeIndex(q["timestamp"])).sort_index()
    q = q[~q.index.duplicated(keep="last")]
    # the quote standing at each second: the last one at or before it (stale after the session too)
    last = q[["bid_price", "ask_price"]].reindex(q.index.union(grid)).ffill().reindex(grid)
    mid = (last["ask_price"] + last["bid_price"]) / 2
    out: pd.Series = (last["ask_price"] - last["bid_price"]) / 2 / mid * 1e4
    return out


def summarize_session(
    root: Path, session: date, calendar: MarketCalendar, bucket_minutes: int, max_half_spread_bps: float
) -> pd.DataFrame:
    """One row per symbol and time-of-day bucket (minutes since the open, bucket start)."""
    if not calendar.is_session(session):
        return pd.DataFrame(columns=SUMMARY_COLUMNS)
    open_, close = calendar.open_close(session)
    rows = []
    for symbol, files in quote_files(root, session).items():
        cols = ["timestamp", "bid_price", "ask_price"]
        quotes = pd.concat([pd.read_parquet(f, columns=cols) for f in files], ignore_index=True)
        hs = half_spreads(quotes, open_, close)
        usable = hs.where(hs <= max_half_spread_bps)
        seconds = (pd.DatetimeIndex(hs.index).as_unit("ns").asi8 - open_.as_unit("ns").value) // 1_000_000_000
        bucket = pd.Index((seconds // 60) // bucket_minutes * bucket_minutes)
        for b, part in usable.groupby(bucket):
            valid = part.dropna()
            rows.append(
                (
                    session, symbol, int(b),
                    float(valid.median()) if len(valid) else np.nan,
                    float(valid.quantile(0.9)) if len(valid) else np.nan,
                    len(valid) / len(part),
                )
            )  # fmt: skip
    return pd.DataFrame(rows, columns=SUMMARY_COLUMNS)


def summary_path(spreads_dir: Path, session: date) -> Path:
    return spreads_dir / f"{session.isoformat()}.parquet"


def summarize(
    root: Path,
    spreads_dir: Path,
    sessions: list[date],
    calendar: MarketCalendar,
    bucket_minutes: int,
    max_half_spread_bps: float,
    *,
    rebuild: bool = False,
) -> list[Path]:
    """Write each session's summary once (skips existing ones unless `rebuild`); returns written files."""
    written = []
    for session in sessions:
        path = summary_path(spreads_dir, session)
        if path.exists() and not rebuild:
            continue
        df = summarize_session(root, session, calendar, bucket_minutes, max_half_spread_bps)
        if df.empty:
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        df.to_parquet(path, index=False)
        written.append(path)
    return written


def load_spreads(spreads_dir: Path, start: date | None = None, end: date | None = None) -> pd.DataFrame:
    """Stored session summaries in `[start, end]`."""
    frames = []
    for path in sorted(spreads_dir.glob("*.parquet")):
        day = date.fromisoformat(path.stem)
        if (start is None or day >= start) and (end is None or day <= end):
            frames.append(pd.read_parquet(path))
    if not frames:
        return pd.DataFrame(columns=SUMMARY_COLUMNS)
    return pd.concat(frames, ignore_index=True)


def symbol_spreads(spreads: pd.DataFrame) -> pd.Series:
    """Typical half-spread (bps) per symbol: the median over sessions and buckets, weighted by coverage."""
    df = spreads.dropna(subset=["half_spread_bps"])
    df = df[df["quoted_share"] > 0]
    if df.empty:
        return pd.Series(dtype=float, name="half_spread_bps")
    out: dict[str, float] = {}
    for symbol, g in df.groupby("symbol"):
        order = g.sort_values("half_spread_bps")
        cum = order["quoted_share"].cumsum() / order["quoted_share"].sum()
        out[str(symbol)] = float(
            order["half_spread_bps"].to_numpy()[int(np.searchsorted(cum.to_numpy(), 0.5))]
        )
    return pd.Series(out, name="half_spread_bps").sort_index()
