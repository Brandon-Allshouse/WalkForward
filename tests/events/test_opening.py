"""Opening statistics: hand-computed values, the ex-date share basis, and no lookahead (truncation)."""

from __future__ import annotations

from datetime import date
from typing import Any

import numpy as np
import pandas as pd
import pytest

from walkforward.data.calendar import MarketCalendar
from walkforward.events.opening import (
    COLUMNS,
    adjusted_prev_close,
    context_columns,
    ex_day_adjustments,
    market_scale,
    opening_stats,
    split_basis,
)

CAL = MarketCalendar()


def at(df: pd.DataFrame, row: object, column: str) -> Any:
    """`df.loc[row, column]` (typed: pandas' stubs reject date labels)."""
    return df[column].to_dict()[row]


def row_of(df: pd.DataFrame, row: object) -> list[Any]:
    return list(df.to_dict("index")[row].values())


DAYS = CAL.sessions(date(2027, 1, 4), date(2027, 1, 8))  # Mon..Fri


def minute_bars(
    session: date, rows: list[tuple[float, float, float, float, float]], start_minute: int = 0
) -> pd.DataFrame:
    """Bars from the open + `start_minute`: (open, high, low, close, volume); vwap = close."""
    open_ = CAL.open_close(session)[0]
    idx = pd.DatetimeIndex(
        [open_ + pd.Timedelta(minutes=start_minute + i) for i in range(len(rows))], name="timestamp"
    )
    df = pd.DataFrame(rows, columns=["open", "high", "low", "close", "volume"], index=idx)
    df["vwap"] = df["close"]
    return df


def week(volume: float = 100.0) -> pd.DataFrame:
    """Five sessions, each 5 one-minute bars from the open plus a later bar at minute 30."""
    parts = []
    for d in DAYS:
        rows = [(10.0, 10.2, 9.9, 10.1, volume)] * 5
        parts.append(minute_bars(d, rows))
        parts.append(minute_bars(d, [(10.1, 10.1, 10.1, 10.1, 999.0)], start_minute=30))
    return pd.concat(parts)


def test_ex_day_adjustments() -> None:
    actions = pd.DataFrame(
        {
            "ex_date": [
                date(2027, 1, 6),
                date(2027, 1, 6),
                date(2027, 1, 7),
                date(2027, 1, 8),
                date(2027, 1, 8),
            ],
            "kind": ["split", "dividend", "split", "spinoff", "dividend"],
            "ratio": [4.0, 1.0, 0.5, 1.0, 1.0],
            "amount": [0.0, 0.25, 0.0, 0.0, 0.10],
        }
    )
    adj = ex_day_adjustments(actions)
    assert row_of(adj, date(2027, 1, 6)) == [4.0, 0.25, False]
    assert row_of(adj, date(2027, 1, 7)) == [0.5, 0.0, False]  # a 1-for-2 reverse split
    assert row_of(adj, date(2027, 1, 8)) == [1.0, 0.10, True]  # spin-off: the gap can't be trusted
    assert ex_day_adjustments(actions.iloc[:0]).empty


def test_adjusted_prev_close() -> None:
    closes = pd.Series([100.0, 101.0, 102.0, 103.0], index=DAYS[:4])
    adj = pd.DataFrame({"ratio": [4.0], "dividend": [0.25], "flagged": [False]}, index=[DAYS[2]])
    prev = adjusted_prev_close(DAYS, closes, adj, CAL)
    assert np.isnan(prev.iloc[0])  # the session before the 4th isn't in the closes
    assert prev.iloc[1] == 100.0
    assert prev.iloc[2] == pytest.approx(
        (101.0 - 0.25) / 4
    )  # split and dividend on the 6th: 25.1875, paid for each old share
    assert prev.iloc[3] == 102.0
    assert prev.iloc[4] == 103.0


def test_opening_stats_hand_computed() -> None:
    d = DAYS[0]
    bars = pd.concat(
        [
            minute_bars(
                d,
                [
                    (10.0, 10.5, 9.8, 10.2, 100.0),
                    (10.2, 10.4, 10.1, 10.3, 300.0),
                    (10.3, 10.6, 10.2, 10.6, 200.0),
                ],
            ),
            minute_bars(d, [(10.6, 11.0, 10.6, 11.0, 5_000.0)], start_minute=3),  # outside a 3-minute window
        ]
    )
    prev = pd.Series([10.0], index=[d])
    out = opening_stats(bars, prev, CAL, minutes=3, lookback=1)
    row = out.to_dict("index")[d]
    assert row["known_at"] == CAL.open_close(d)[0] + pd.Timedelta(minutes=3)
    assert (row["open_px"], row["high_k"], row["low_k"], row["close_k"]) == (10.0, 10.6, 9.8, 10.6)
    assert row["volume_k"] == 600.0
    assert row["vwap_k"] == pytest.approx((10.2 * 100 + 10.3 * 300 + 10.6 * 200) / 600)
    assert row["bars_k"] == 3
    assert row["gap_open"] == pytest.approx(0.0)
    assert row["gap_k"] == pytest.approx(0.06)
    assert np.isnan(row["rvol_base"])  # no earlier session
    assert list(out.columns) == COLUMNS


def test_relative_volume_uses_prior_sessions_only() -> None:
    bars = week()
    double = bars.index >= CAL.open_close(DAYS[4])[0]
    bars.loc[double, "volume"] = 200.0  # the last session's window trades twice the volume
    prev = pd.Series(10.0, index=DAYS)
    out = opening_stats(bars, prev, CAL, minutes=5, lookback=3)
    assert out["rvol_base"].isna().tolist() == [True, True, True, False, False]
    assert at(out, DAYS[3], "rvol") == pytest.approx(1.0)
    assert at(out, DAYS[4], "rvol_base") == pytest.approx(500.0)  # 3 earlier sessions x 5 bars x 100
    assert at(out, DAYS[4], "rvol") == pytest.approx(2.0)


def test_no_lookahead_truncation() -> None:
    """Every row equals the row computed from bars that end at its `known_at`."""
    bars = week()
    bars.loc[bars.index >= CAL.open_close(DAYS[2])[0], "close"] = 11.0
    prev = pd.Series(10.0, index=DAYS)
    full = opening_stats(bars, prev, CAL, minutes=5, lookback=2)
    for d in DAYS:
        known = at(full, d, "known_at")
        cut = opening_stats(bars[bars.index < known], prev, CAL, minutes=5, lookback=2)
        pd.testing.assert_frame_equal(cut.loc[[d]], full.loc[[d]])


def test_empty_and_windowless() -> None:
    prev = pd.Series(dtype=float)
    empty = bars = minute_bars(DAYS[0], [(1.0, 1.0, 1.0, 1.0, 1.0)], start_minute=30)
    assert opening_stats(bars.iloc[:0], prev, CAL, 5, 2).empty
    assert opening_stats(empty, prev, CAL, 5, 2).empty  # no bar inside the window
    zero = minute_bars(DAYS[0], [(1.0, 1.0, 1.0, 1.0, 0.0)])
    assert np.isnan(at(opening_stats(zero, prev, CAL, 5, 2), DAYS[0], "vwap_k"))


def test_context_columns() -> None:
    bars = week()
    stats = opening_stats(bars, pd.Series(10.0, index=DAYS), CAL, minutes=5, lookback=2)
    stats = stats.assign(symbol="A").set_index("symbol", append=True).reorder_levels(["symbol", "session"])
    indexed = bars.assign(symbol="A").set_index("symbol", append=True)
    ctx = context_columns(indexed, stats)
    assert list(ctx.columns) == ["prev_close", "rvol_base"]
    assert (ctx["prev_close"] == 10.0).all()
    last = ctx.xs(CAL.open_close(DAYS[4])[0] + pd.Timedelta(minutes=30), level="timestamp")
    assert last["rvol_base"].iloc[0] == pytest.approx(500.0)  # the whole session sees its pre-open context


def test_split_basis() -> None:
    ratios = pd.Series([4.0, 1.0, 0.5], index=[DAYS[1], DAYS[2], DAYS[3]])
    assert split_basis(pd.Index(DAYS), ratios).tolist() == [1.0, 4.0, 4.0, 2.0, 2.0]
    assert split_basis(pd.Index(DAYS), None).tolist() == [1.0] * 5
    assert split_basis(pd.Index(DAYS), ratios.iloc[:0]).tolist() == [1.0] * 5


def test_relative_volume_across_a_split() -> None:
    """A 4:1 split on the 4th session: share volume quadruples, relative volume doesn't jump."""
    bars = week()
    after = bars.index >= CAL.open_close(DAYS[3])[0]
    bars.loc[after, "volume"] = 400.0
    out = opening_stats(bars, pd.Series(10.0, index=DAYS), CAL, 5, 2, pd.Series([4.0], index=[DAYS[3]]))
    assert at(out, DAYS[3], "rvol_base") == pytest.approx(2_000.0)  # 500 pre-split shares x 4
    assert at(out, DAYS[3], "rvol") == pytest.approx(1.0)
    assert at(out, DAYS[4], "rvol") == pytest.approx(1.0)
    cut = opening_stats(bars[bars.index < at(out, DAYS[3], "known_at")], pd.Series(10.0, index=DAYS), CAL, 5, 2,
                        pd.Series([4.0], index=[DAYS[3]]))  # fmt: skip
    assert at(cut, DAYS[3], "rvol") == pytest.approx(1.0)  # known by then: the split was announced


def test_split_basis_ignores_non_splits() -> None:
    only_spinoff_day = pd.Series([1.0], index=[DAYS[1]])  # ex_day_adjustments row for a spin-off or dividend
    assert split_basis(pd.Index(DAYS), only_spinoff_day).tolist() == [1.0] * 5


def test_market_scale_prior_sessions_only() -> None:
    market = pd.Series([4_000.0, 6_000.0, 3_000.0, 5_000.0, 8_000.0], index=DAYS)
    venue = pd.Series([100.0, 100.0, 100.0, 0.0, 100.0], index=DAYS)  # no IEX volume on the 4th session
    scale = market_scale(market, venue, lookback=2)
    assert scale.index.name == "session"
    assert DAYS[3] not in scale.index  # a session without venue volume has no ratio
    assert np.isnan(scale[DAYS[0]])
    assert np.isnan(scale[DAYS[1]])
    assert scale[DAYS[2]] == pytest.approx((40 + 60) / 2)  # the two sessions before
    assert scale[DAYS[4]] == pytest.approx((60 + 30) / 2)  # skips the session without a ratio
    cut = market_scale(market.iloc[:3], venue.iloc[:3], lookback=2)
    assert cut[DAYS[2]] == scale[DAYS[2]]  # later sessions don't change earlier values
