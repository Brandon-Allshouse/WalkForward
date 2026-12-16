"""Model strategy: entries at the next open, timed exits, ranking, limits, causality."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from tests.engine.conftest import CAL, bars_from, sessions
from tests.strategies.conftest import assert_causal
from walkforward.config import CostConfig, PortfolioConfig
from walkforward.data.bars import Timeframe
from walkforward.engine.backtest import Backtest
from walkforward.engine.costs import DefaultCostModel
from walkforward.strategies.base import StrategyEnv
from walkforward.strategies.model_strategy import ModelParams, ModelStrategy

D = sessions(date(2024, 1, 2), 2)


def minute_bars(symbol: str, base: float) -> pd.DataFrame:
    stamps = [ts for d in D for ts in CAL.bar_starts(d, Timeframe.MIN1)]
    prices = [base + 0.01 * (i % 390) for i in range(len(stamps))]
    return bars_from(symbol, stamps, prices)


BARS = pd.concat([minute_bars("AAA", 50.0), minute_bars("BBB", 80.0), minute_bars("CCC", 20.0)]).sort_index()
STAMPS = BARS.index.get_level_values("timestamp").unique().sort_values()


def predictions(tmp_path: Path, rows: list[tuple[int, str, float]]) -> Path:
    idx = pd.MultiIndex.from_tuples([(STAMPS[i], s) for i, s, _ in rows], names=["timestamp", "symbol"])
    path = tmp_path / "pred.parquet"
    pd.DataFrame({"pred": [p for *_, p in rows]}, index=idx).to_parquet(path)
    return path


def run(tmp_path: Path, rows: list[tuple[int, str, float]], **params: object):  # type: ignore[no-untyped-def]
    p = ModelParams.model_validate({"predictions": predictions(tmp_path, rows), **params})
    strategy = ModelStrategy(p, StrategyEnv(symbols=("AAA", "BBB", "CCC")))
    return Backtest(
        strategy, BARS, calendar=CAL, portfolio=PortfolioConfig(),
        cost_model=DefaultCostModel(CostConfig(half_spread_bps=0)),
    ).run()  # fmt: skip


def test_entry_next_open_exit_after_horizon(tmp_path: Path) -> None:
    result = run(tmp_path, [(29, "AAA", 0.01)], horizon_minutes=60)
    fills = result.fills
    assert list(fills["side"]) == ["buy", "sell"]
    assert fills.index[0] == STAMPS[30]  # decided on bar 29's close, filled at bar 30's open
    assert fills.index[1] == STAMPS[90]  # exit sent on bar 89 (decision + 60 min), filled at 90
    assert fills["quantity"].iloc[0] == pytest.approx(int(10_000 / 50.29))


def test_threshold_ranking_and_slots(tmp_path: Path) -> None:
    rows = [(29, "AAA", 0.003), (29, "BBB", 0.009), (29, "CCC", 0.0001)]
    result = run(tmp_path, rows, horizon_minutes=15, max_positions=1, threshold=0.0008)
    buys = result.fills[result.fills["side"] == "buy"]
    assert list(buys["symbol"]) == ["BBB"]  # best prediction, one slot; CCC below threshold


def test_close_horizon_is_flattened_by_the_engine(tmp_path: Path) -> None:
    result = run(tmp_path, [(29, "AAA", 0.01)], horizon_minutes=None)
    sells = result.fills[result.fills["side"] == "sell"]
    assert list(sells["reason"]) == ["forced_intraday_close"]
    assert pd.Timestamp(sells.index[0]).tz_convert("America/New_York").date() == D[0]


def test_no_reentry_while_held_and_causal(tmp_path: Path) -> None:
    rows = [(29, "AAA", 0.01), (30, "AAA", 0.02), (31, "AAA", 0.02)]
    result = run(tmp_path, rows, horizon_minutes=60)
    assert (result.fills["side"] == "buy").sum() == 1
    path = predictions(tmp_path, rows)
    assert_causal(lambda: ModelStrategy(ModelParams(predictions=path)), BARS, [40, 400])
