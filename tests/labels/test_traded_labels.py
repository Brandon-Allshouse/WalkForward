"""Labels that buy and sell only in minutes with a trade, against hand-computed values."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from tests.features.conftest import CAL, SESSIONS, at, frame, noisy_bars, price
from walkforward.features.base import minute_grid
from walkforward.labels.forward_returns import intraday_labels, traded_labels

COST = 0.001


def label_grid(f: pd.DataFrame) -> pd.DataFrame:
    out = f[["open", "close", "session"]].copy()
    out["traded"] = f["stale_minutes"].to_numpy() == 0
    return out


def one(skip: set[tuple[int, int]], minute: int, name: str = "15m_traded") -> pd.Series:
    f = frame(SESSIONS[:2], skip)
    return traded_labels(label_grid(f.df), np.array([at(f, 0, minute)]), COST, [name]).iloc[0]


def test_a_trade_every_minute() -> None:
    f = frame(SESSIONS[:2])
    got = one(set(), 14)
    # Bought at the open of minute 15 (= close of 14), sold at the open of minute 30 (= close of 29).
    assert got["label_15m_traded"] == pytest.approx(price(0, 29) / price(0, 14) - 1 - COST)
    assert got["label_end_15m_traded"] == f.index[at(f, 0, 30)] + pd.Timedelta(minutes=1)
    # One minute later in, same exit.
    wait = one(set(), 14, "15m_traded_wait")
    assert wait["label_15m_traded_wait"] == pytest.approx(price(0, 29) / price(0, 15) - 1 - COST)


def test_an_old_price_cannot_be_bought_or_sold() -> None:
    # No trade in minutes 13 to 17 and 28 to 31: the next trades are in minutes 18 and 32.
    skip = {(0, m) for m in (13, 14, 15, 16, 17, 28, 29, 30, 31)}
    got = one(skip, 14)
    assert got["label_15m_traded"] == pytest.approx(price(0, 31) / price(0, 17) - 1 - COST)
    # The published label buys at the close of minute 12 and sells at that of minute 27.
    f = frame(SESSIONS[:2], skip)
    old = intraday_labels(label_grid(f.df), np.array([at(f, 0, 14)]), COST, {"15m": 15})
    assert old["label_15m"].iloc[0] == pytest.approx(price(0, 27) / price(0, 12) - 1 - COST)


def test_no_trade_to_buy_and_the_session_end() -> None:
    nothing = one({(0, m) for m in range(15, 30)}, 14)
    assert math.isnan(nothing["label_15m_traded"])
    assert pd.isna(nothing["label_end_15m_traded"])
    # Decision at 15:44: no bar after the close, so the day's last trade is the exit, never the next day's.
    got = one({(0, 389)}, 374)
    assert got["label_15m_traded"] == pytest.approx(price(0, 388) / price(0, 374) - 1 - COST)
    assert one(set(), 389).isna().all()


def test_the_control_has_the_published_prices_on_the_same_rows() -> None:
    grid = label_grid(minute_grid(noisy_bars(sessions=3), CAL))
    grid.loc[grid.index[15:32], "traded"] = False  # nothing to buy after the first decision
    rows = np.arange(14, len(grid), 15)
    got = traded_labels(grid, rows, COST, ["15m_traded", "15m_carried"])
    published = intraday_labels(grid, rows, COST, {"15m": 15})
    has = got["label_15m_traded"].notna()
    assert not has.iloc[0]
    assert (got["label_15m_carried"].notna() == has).all()
    pd.testing.assert_series_equal(
        got["label_15m_carried"][has], published["label_15m"][has], check_names=False
    )
    pd.testing.assert_series_equal(
        got["label_end_15m_carried"][has], published["label_end_15m"][has], check_names=False
    )


def test_only_bars_up_to_the_label_end_matter() -> None:
    grid = label_grid(minute_grid(noisy_bars(sessions=3), CAL))
    rows = np.arange(14, len(grid) - 20, 97)
    full = traded_labels(grid, rows, COST, ["15m_traded"])
    checked = 0
    for i, row in enumerate(rows):
        end = full["label_end_15m_traded"].iloc[i]
        if pd.isna(end):
            continue
        cut = traded_labels(grid[grid.index < end], np.array([row]), COST, ["15m_traded"])
        assert cut["label_15m_traded"].iloc[0] == pytest.approx(full["label_15m_traded"].iloc[i])
        checked += 1
    assert checked > 5
