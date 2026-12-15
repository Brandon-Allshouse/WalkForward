"""Tests for split/dividend adjustment against hand-computed factors."""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from tests.data.conftest import daily_bars
from walkforward.data.adjustments import Factors, action_dates, adjustment_factors, apply_factors
from walkforward.data.sources.base import ActionKind

D1, D2, D3, D4, D5 = (date(2024, 1, d) for d in (2, 3, 4, 5, 8))
CLOSES = pd.Series([100.0, 102.0, 51.0, 52.0, 50.0], index=pd.Index([D1, D2, D3, D4, D5], dtype=object))


def actions(*rows: tuple[str, date, str, float, float]) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"id": str(i), "symbol": s, "ex_date": d, "kind": k, "ratio": r, "amount": a, "detail": ""}
            for i, (s, d, k, r, a) in enumerate(rows)
        ]
    )


SPLIT_AND_DIVIDEND = actions(
    ("X", D3, ActionKind.SPLIT.value, 2.0, 0.0),  # 2-for-1 on D3
    ("X", D5, ActionKind.DIVIDEND.value, 1.0, 1.0),  # $1 dividend on D5, prior raw close 52
    ("X", D4, ActionKind.SPINOFF.value, 1.0, 0.0),  # flagged only
)


def test_split_and_dividend_factors() -> None:
    f = adjustment_factors(SPLIT_AND_DIVIDEND, CLOSES, as_of=D5)
    div = 1 - 1 / 52
    assert f.price.tolist() == pytest.approx([0.5 * div, 0.5 * div, div, div, 1.0])
    assert f.volume.tolist() == pytest.approx([2, 2, 1, 1, 1])
    assert f.skipped == []
    adjusted = CLOSES * f.price
    # The split no longer shows as a -50% move: D2 -> D3 is 102/2 -> 51 = 0%.
    assert adjusted[D3] / adjusted[D2] - 1 == pytest.approx(0.0)


def test_point_in_time_as_of_ignores_later_actions() -> None:
    f = adjustment_factors(SPLIT_AND_DIVIDEND, CLOSES, as_of=D4)
    assert f.price.tolist() == pytest.approx([0.5, 0.5, 1, 1, 1])
    f2 = adjustment_factors(SPLIT_AND_DIVIDEND, CLOSES, as_of=D2)
    assert f2.price.tolist() == pytest.approx([1, 1, 1, 1, 1])


def test_reverse_split_and_actions_before_data() -> None:
    acts = actions(("X", D2, ActionKind.SPLIT.value, 0.125, 0.0), ("X", D1, ActionKind.SPLIT.value, 3.0, 0.0))
    f = adjustment_factors(acts, CLOSES, as_of=D5)
    assert f.price.tolist() == pytest.approx([8, 1, 1, 1, 1])  # 1-for-8: earlier prices x8
    assert f.volume.tolist() == pytest.approx([0.125, 1, 1, 1, 1])


def test_unusable_actions_are_skipped_and_reported() -> None:
    acts = actions(
        ("X", D3, ActionKind.SPLIT.value, 0.0, 0.0),
        ("X", D3, ActionKind.DIVIDEND.value, 1.0, 500.0),  # dividend above the price
    )
    f = adjustment_factors(acts, CLOSES, as_of=D5)
    assert f.price.tolist() == pytest.approx([1] * 5)
    assert len(f.skipped) == 2


def test_apply_factors_scales_prices_and_volume_by_session() -> None:
    bars = pd.concat(
        [daily_bars("X", dict(zip(CLOSES.index, CLOSES, strict=True))), daily_bars("Y", {D1: 10.0})]
    )
    f = adjustment_factors(SPLIT_AND_DIVIDEND, CLOSES, as_of=D5)
    out = apply_factors(bars, {"X": f, "Z": Factors(f.price, f.volume)})
    x = out.xs("X", level="symbol")
    assert x["close"].tolist() == pytest.approx((CLOSES * f.price).tolist())
    assert x["high"].iloc[0] == pytest.approx(101.0 * f.price.iloc[0])
    assert x["vwap"].iloc[0] == pytest.approx(100.0 * f.price.iloc[0])
    assert x["volume"].tolist() == pytest.approx([2e6, 2e6, 1e6, 1e6, 1e6])
    assert x["trade_count"].tolist() == [100.0] * 5
    y = out.xs("Y", level="symbol")
    assert y["close"].tolist() == [10.0]  # no factors -> unchanged
    assert bars.xs("X", level="symbol")["close"].tolist() == CLOSES.tolist()  # input untouched
    assert apply_factors(bars.iloc[:0], {"X": f}).empty


def test_action_dates() -> None:
    assert action_dates(SPLIT_AND_DIVIDEND) == {"X": {D3, D4, D5}}
