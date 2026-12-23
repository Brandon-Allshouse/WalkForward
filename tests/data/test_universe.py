"""Tests for the point-in-time universe: ranking, filters, no lookahead, daily tradability."""

from __future__ import annotations

import gc
from datetime import date

import pandas as pd
import pytest

from tests.data.conftest import daily_bars
from walkforward.config import UniverseConfig
from walkforward.data.calendar import MarketCalendar
from walkforward.data.universe import (
    _INDEXED,
    build_universe,
    index_members,
    members_on,
    rebalance_dates,
    symbol_stats,
    tradable_on,
    turnover,
)

CAL = MarketCalendar()
START = date(2024, 1, 2)
END = date(2024, 6, 28)
SESSIONS = CAL.sessions(START, END)
CFG = UniverseConfig(
    core=["SPY"], top_stocks=2, dollar_volume_days=5, min_price=10.0, min_trading_days_since_ipo=10
)


def series(symbol: str, price: float, volume: float, first: date = START, last: date = END) -> pd.DataFrame:
    return daily_bars(symbol, {d: price for d in SESSIONS if first <= d <= last}, volume=volume)


def universe(data: dict[str, pd.DataFrame], end: date = END, cfg: UniverseConfig = CFG) -> pd.DataFrame:
    return build_universe(data.items(), calendar=CAL, history_start=START, start=START, end=end, config=cfg)


def test_rebalance_dates_are_first_session_of_month() -> None:
    assert rebalance_dates(CAL, date(2024, 1, 1), date(2024, 4, 30)) == [
        date(2024, 1, 2),
        date(2024, 2, 1),
        date(2024, 3, 1),
        date(2024, 4, 1),
    ]


def test_symbol_stats_hand_computed() -> None:
    days = SESSIONS[:6]
    bars = daily_bars("X", {days[0]: 10.0, days[1]: 20.0, days[3]: 40.0}, volume=1.0)
    stats = symbol_stats(bars, SESSIONS[:6], [days[3], days[5]], window=3)
    # Dollar volume by session: 10, 20, 0 (no bar), 40, 0, 0.
    assert stats["dollar_volume"].tolist() == pytest.approx([(20 + 0 + 40) / 3, (40 + 0 + 0) / 3])
    assert stats["close"].iloc[0] == 40.0
    assert pd.isna(stats["close"].iloc[1])  # didn't trade on the decision date
    assert stats["history"].tolist() == [3, 3]


def test_ranking_and_filters() -> None:
    data = {
        "BIG": series("BIG", 100.0, 1e6),
        "MID": series("MID", 50.0, 1e6),
        "SMALL": series("SMALL", 20.0, 1e6),
        "PENNY": series("PENNY", 5.0, 1e9),  # huge volume but price < $10
        "IPO": series("IPO", 500.0, 1e6, first=date(2024, 3, 20)),  # needs 10 sessions of history
    }
    uni = universe(data)
    feb = members_on(uni, date(2024, 2, 15))
    assert feb == ["BIG", "MID"]
    assert "PENNY" not in set(uni["symbol"])
    # IPO joins once it has 10 sessions of history before a rebalance: decided Mar 28 (7 sessions) -> not
    # in April; decided Apr 30 -> in May, ranked first by dollar volume.
    assert "IPO" not in members_on(uni, date(2024, 4, 15))
    assert members_on(uni, date(2024, 5, 15)) == ["IPO", "BIG"]
    assert uni["rank"].max() == 2
    first = uni[uni["effective_date"] == date(2024, 2, 1)].iloc[0]
    assert first["decision_date"] == date(2024, 1, 31)
    assert first["dollar_volume"] == pytest.approx(100e6)


def test_no_lookahead_truncation() -> None:
    """The universe on any date is identical whether or not later data exists."""
    closes_a = {d: 100.0 + i for i, d in enumerate(SESSIONS)}
    closes_b = {d: 300.0 - i for i, d in enumerate(SESSIONS)}
    full = {"A": daily_bars("A", closes_a), "B": daily_bars("B", closes_b), "C": series("C", 50.0, 2e6)}
    cut = date(2024, 4, 15)

    def truncated(df: pd.DataFrame) -> pd.DataFrame:
        ts = df.index.get_level_values("timestamp")
        return df[ts < pd.Timestamp(cut, tz="UTC")]

    u_full = universe(full)
    u_cut = universe({k: truncated(v) for k, v in full.items()}, end=cut)
    before = u_full[u_full["effective_date"] <= cut].reset_index(drop=True)
    pd.testing.assert_frame_equal(before, u_cut.reset_index(drop=True))
    # Future crash in B must not affect earlier membership.
    crash = dict(full)
    crash["B"] = daily_bars("B", {d: (1.0 if d > cut else c) for d, c in closes_b.items()})
    u_crash = universe(crash)
    pd.testing.assert_frame_equal(before, u_crash[u_crash["effective_date"] <= cut].reset_index(drop=True))


def test_empty_inputs() -> None:
    assert universe({}).empty
    assert universe({"X": series("X", 100.0, 1.0).iloc[:0]}).empty
    assert universe({"X": series("X", 100.0, 1.0)}, end=date(2024, 1, 1)).empty
    assert members_on(universe({}), date(2024, 3, 1)) == []


def test_indexed_members_are_the_searched_ones() -> None:
    """Same lists with and without the index, a fresh list each time; the index goes with its frame."""
    days = [date(2024, 1, 2), date(2024, 2, 1), date(2024, 3, 1)]
    rows = [(d, s, r) for i, d in enumerate(days) for r, s in enumerate("CABD"[i:], start=1)]
    plain = pd.DataFrame(rows[::-1], columns=["effective_date", "symbol", "rank"])
    indexed = plain.copy()
    index_members(indexed)
    index_members(indexed)  # once is enough
    key = id(indexed)
    assert key in _INDEXED
    for day in (date(2023, 12, 29), *days, date(2024, 2, 29), date(2025, 1, 1)):
        members_on(indexed, day).append("changed by the caller")
        assert members_on(indexed, day) == members_on(plain, day)
    assert members_on(indexed, days[1]) == ["A", "B", "D"]
    del indexed
    gc.collect()
    assert key not in _INDEXED
    stamped = plain.assign(effective_date=pd.to_datetime(plain["effective_date"]))
    index_members(stamped)  # not dates: left to the search
    assert id(stamped) not in _INDEXED


def test_tradable_on_excludes_recent_corporate_actions() -> None:
    uni = universe({"BIG": series("BIG", 100.0, 1e6), "MID": series("MID", 50.0, 1e6)})
    day = date(2024, 3, 12)
    prev = CAL.previous_session(day)
    acts = {"BIG": {prev}, "MID": {CAL.offset_sessions(day, -2)}}
    assert tradable_on(uni, day, CAL, acts, exclusion_days=2) == ["MID"]  # BIG: action yesterday
    assert tradable_on(uni, day, CAL, acts, exclusion_days=3) == []
    assert tradable_on(uni, day, CAL, {"BIG": {day}}, exclusion_days=1) == ["MID"]
    assert tradable_on(uni, day, CAL, acts, exclusion_days=0) == ["BIG", "MID"]


def test_turnover() -> None:
    uni = pd.DataFrame(
        {
            "effective_date": [date(2024, 1, 2)] * 2 + [date(2024, 2, 1)] * 2,
            "symbol": ["A", "B", "A", "C"],
        }
    )
    t = turnover(uni)
    assert pd.isna(t.iloc[0])
    assert t.iloc[1] == pytest.approx(0.5)
