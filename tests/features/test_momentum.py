"""Family C against hand-computed values."""

from __future__ import annotations

import math

import pandas as pd
import pytest

from tests.features.conftest import at, frame, price
from walkforward.features import momentum

F = frame()


def val(fn, k: int, m: int) -> float:  # type: ignore[no-untyped-def]
    return float(fn(F).iloc[at(F, k, m)])


def test_rsi_all_up_is_100() -> None:
    assert val(momentum.rsi_30m, 3, 100) == pytest.approx(100.0)
    assert math.isnan(val(momentum.rsi_30m, 3, 29))


def test_rsi_balanced_is_50() -> None:
    from walkforward.features.base import SymbolFrame

    closes = [100 + (1 if i % 2 else 0) for i in range(40)]
    df = F.df.iloc[:40].copy()
    df["close"] = closes
    f = SymbolFrame(df, F.kind)
    assert float(momentum.rsi_30m(f).iloc[39]) == pytest.approx(50.0, abs=2)


def test_momentum_acceleration() -> None:
    now = price(3, 100) / price(3, 85) - 1
    before = price(3, 85) / price(3, 70) - 1
    assert val(momentum.mom_accel_15m, 3, 100) == pytest.approx(now - before)
    assert math.isnan(val(momentum.mom_accel_15m, 3, 29))


def test_macd_hist_matches_a_hand_rolled_ema() -> None:
    closes = F.close.to_numpy()

    def ema(xs: list[float], span: int) -> list[float]:
        a, out = 2 / (span + 1), [xs[0]]
        for x in xs[1:]:
            out.append(a * x + (1 - a) * out[-1])
        return out

    fast, slow = ema(list(closes), 12), ema(list(closes), 26)
    macd = [f - s for f, s in zip(fast, slow, strict=True)]
    hist = [m - s for m, s in zip(macd, ema(macd, 9), strict=True)]
    i = at(F, 3, 100)
    assert val(momentum.macd_hist, 3, 100) == pytest.approx(hist[i] / closes[i])
    assert isinstance(momentum.macd_hist(F), pd.Series)
