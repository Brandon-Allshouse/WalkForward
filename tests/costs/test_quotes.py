"""Quoted spread summaries from collected IEX quotes (hand-computed)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from walkforward.costs import quotes
from walkforward.data.calendar import MarketCalendar

CAL = MarketCalendar()
DAY = date(2027, 1, 5)  # a regular session, 14:30-21:00 UTC


def write_quotes(root: Path, symbol: str, rows: list[tuple[str, float, float]], part: str = "a") -> None:
    folder = root / f"date={DAY.isoformat()}" / f"symbol={symbol}"
    folder.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame(
        {
            "symbol": symbol,
            "timestamp": pd.to_datetime([r[0] for r in rows], utc=True),
            "bid_price": [r[1] for r in rows],
            "bid_size": 100.0,
            "ask_price": [r[2] for r in rows],
            "ask_size": 100.0,
        }
    )
    df.to_parquet(folder / f"part-{part}.parquet", index=False)


def test_half_spreads_hold_the_standing_quote() -> None:
    open_, close = pd.Timestamp("2027-01-05 14:30", tz="UTC"), pd.Timestamp("2027-01-05 14:30:04", tz="UTC")
    q = pd.DataFrame(
        {
            "timestamp": pd.to_datetime(
                [
                    "2027-01-05 14:29:59.0",
                    "2027-01-05 14:30:01.5",
                    "2027-01-05 14:30:02.1",
                    "2027-01-05 14:30:02.2",
                ],
                utc=True,
                format="ISO8601",
            ),
            "bid_price": [99.99, 0.0, 99.98, 99.98],  # a zero bid is invalid and ignored
            "ask_price": [100.01, 100.02, 100.02, 100.02],
        }
    )
    hs = quotes.half_spreads(q, open_, close)
    assert len(hs) == 4  # one per second
    assert hs.iloc[0] == pytest.approx(1.0)  # the pre-open quote stands: 0.01 / 100
    assert hs.iloc[1] == pytest.approx(1.0)  # the invalid 14:30:01.5 quote doesn't replace it
    assert hs.iloc[2] == pytest.approx(1.0)  # 14:30:02.1 arrives after the 14:30:02 sample
    assert hs.iloc[3] == pytest.approx(2.0)  # 0.02 / 100
    empty = quotes.half_spreads(q.iloc[:0], open_, close)
    assert empty.isna().all()


def test_summarize_session_buckets_and_coverage(tmp_path: Path) -> None:
    root = tmp_path / "quotes"
    # SPY: 1 bp half-spread from the open; 3 bps from 10:00 ET (bucket 30)
    write_quotes(root, "SPY", [("2027-01-05 14:30:00", 99.99, 100.01)], "a")
    write_quotes(root, "SPY", [("2027-01-05 15:00:00", 99.97, 100.03)], "b")
    # THIN: a 100 bps half-spread is above the cap: no usable seconds
    write_quotes(root, "THIN", [("2027-01-05 14:30:00", 99.0, 101.0)])
    df = quotes.summarize_session(root, DAY, CAL, 30, 50.0)
    spy = df[df["symbol"] == "SPY"].set_index("bucket")
    assert spy.loc[0, "half_spread_bps"] == pytest.approx(1.0)
    assert spy.loc[30, "half_spread_bps"] == pytest.approx(3.0)
    assert spy.loc[360, "quoted_share"] == 1.0
    assert sorted(spy.index) == list(range(0, 390, 30))
    thin = df[df["symbol"] == "THIN"]
    assert thin["half_spread_bps"].isna().all()
    assert (thin["quoted_share"] == 0).all()
    assert quotes.summarize_session(root, date(2027, 1, 9), CAL, 30, 50.0).empty  # Saturday


def test_summarize_writes_once_and_loads(tmp_path: Path) -> None:
    root, out = tmp_path / "quotes", tmp_path / "spreads"
    write_quotes(root, "SPY", [("2027-01-05 14:30:00", 99.99, 100.01)])
    assert quotes.summarize(root, out, [DAY, date(2027, 1, 6)], CAL, 60, 50.0) == [out / "2027-01-05.parquet"]
    assert quotes.summarize(root, out, [DAY], CAL, 60, 50.0) == []  # kept
    assert len(quotes.summarize(root, out, [DAY], CAL, 60, 50.0, rebuild=True)) == 1
    loaded = quotes.load_spreads(out, date(2027, 1, 1), date(2027, 1, 31))
    assert len(loaded) == 7  # 390 minutes / 60 -> 7 buckets
    assert quotes.load_spreads(out, date(2027, 2, 1)).empty
    assert quotes.load_spreads(tmp_path / "none").empty


def test_symbol_spreads_weighted_median() -> None:
    df = pd.DataFrame(
        {
            "session": DAY,
            "symbol": ["A", "A", "A", "B", "C"],
            "bucket": [0, 30, 60, 0, 0],
            "half_spread_bps": [1.0, 2.0, 9.0, 4.0, np.nan],
            "quoted_share": [0.1, 0.8, 0.1, 1.0, 0.0],
        }
    )
    s = quotes.symbol_spreads(df)
    assert s.to_dict() == {"A": 2.0, "B": 4.0}  # A's busiest bucket dominates; C has no quotes
    assert quotes.symbol_spreads(df.iloc[:0]).empty
