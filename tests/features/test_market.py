"""`wf market` on a fake cache: trend, volatility, breadth, dispersion, correlation, sectors."""

from __future__ import annotations

import math
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pandas as pd
import pytest

from tests.models.conftest import CAL
from walkforward.data.bars import daily_timestamp
from walkforward.features.market import SECTORS, MarketState, market_state

DAY = date(2027, 6, 30)


def ctx(tmp_path: Path, with_universe: bool = True, trend: float = 0.001) -> SimpleNamespace:
    rng = np.random.default_rng(0)
    symbols = ["SPY", *SECTORS, "AAA", "BBB", "CCC"]

    def get_bars(syms: list[str], start: date, end: date, *a: Any, **k: Any) -> pd.DataFrame:
        days = CAL.sessions(start, end)
        rows = []
        for s in syms:
            if s not in symbols:
                continue
            closes = 100 * np.cumprod(1 + trend + rng.normal(0, 0.01, len(days)))
            rows += [(daily_timestamp(d), s, c) for d, c in zip(days, closes, strict=True)]
        df = pd.DataFrame(rows, columns=["timestamp", "symbol", "close"])
        return df.set_index(["timestamp", "symbol"])

    if with_universe:
        (tmp_path / "universe").mkdir(parents=True, exist_ok=True)
        pd.DataFrame(
            {"effective_date": [date(2027, 6, 1)] * 3, "symbol": ["AAA", "BBB", "CCC"], "rank": [1, 2, 3]}
        ).to_parquet(tmp_path / "universe" / "universe.parquet")
    return SimpleNamespace(
        calendar=CAL, cache=SimpleNamespace(get_bars=get_bars), actions=None, root=tmp_path
    )


def test_state(tmp_path: Path) -> None:
    s = market_state(ctx(tmp_path), DAY, ["SPY", *SECTORS])  # type: ignore[arg-type]
    assert s.session == DAY
    assert s.trend == "uptrend"  # steady drift up
    assert set(s.spy_vs_ma) == {20, 50, 200}
    assert 0 <= s.breadth_50d <= 1
    assert 0 <= s.advancers <= 1
    assert s.vol_20d > 0
    assert set(s.sectors_20d) == set(SECTORS)
    text = "\n".join(s.lines())
    assert "Market state as of 2027-06-30" in text
    assert "volatility:" in text


def test_down_and_no_universe(tmp_path: Path) -> None:
    s = market_state(ctx(tmp_path, with_universe=False, trend=-0.003), DAY, ["SPY"])  # type: ignore[arg-type]
    assert s.trend == "downtrend"
    assert math.isnan(s.breadth_50d)
    assert math.isnan(s.dispersion)


def test_missing_spy(tmp_path: Path) -> None:
    c = ctx(tmp_path)
    c.cache.get_bars = lambda *a, **k: pd.DataFrame()
    with pytest.raises(ValueError, match="no SPY"):
        market_state(c, DAY, ["SPY"])  # type: ignore[arg-type]


def test_labels() -> None:
    base = {"session": DAY, "spy_close": 1, "spy_ret_20d": 0, "spy_drawdown": 0, "breadth_50d": 0.5,
            "advancers": 0.5, "dispersion": 0.01, "correlation_60d": 0.3}  # fmt: skip
    mixed = MarketState(spy_vs_ma={20: 0.01, 50: -0.01}, vol_20d=0.3, vol_median_1y=0.15, **base)  # type: ignore[arg-type]
    assert mixed.trend == "mixed"
    assert mixed.volatility == "high"
    calm = MarketState(spy_vs_ma={20: 0.01}, vol_20d=0.1, vol_median_1y=0.15, **base)  # type: ignore[arg-type]
    assert calm.volatility == "low"
    unknown = MarketState(spy_vs_ma={20: 0.01}, vol_20d=float("nan"), vol_median_1y=0.15, **base)  # type: ignore[arg-type]
    assert unknown.volatility == "unknown"
    normal = MarketState(spy_vs_ma={20: 0.01}, vol_20d=0.15, vol_median_1y=0.15, **base)  # type: ignore[arg-type]
    assert normal.volatility == "normal"
