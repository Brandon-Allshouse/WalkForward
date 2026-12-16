"""Family ablation verdicts and the journal."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from walkforward.features.ablation import Ablation, ablate, journal, paired_ic_gain
from walkforward.features.base import Family
from walkforward.models.registry import ModelConfig


def predictions(signal: float, days: int = 6, seed: int = 0) -> pd.DataFrame:
    """Two decision times per session, 8 symbols; `signal` mixes the label into the prediction."""
    rng = np.random.default_rng(seed)
    stamps = [
        pd.Timestamp(f"2024-01-{d + 2:02d} {h}:00", tz="America/New_York").tz_convert("UTC")
        for d in range(days)
        for h in (10, 14)
    ]
    idx = pd.MultiIndex.from_product([stamps, [f"S{i}" for i in range(8)]], names=["timestamp", "symbol"])
    label = rng.normal(size=len(idx))
    pred = signal * label + rng.normal(size=len(idx))
    return pd.DataFrame({"pred": pred, "label": label}, index=idx)


def run(version: str, sharpe15: float, ic: float, trades: int = 500, signal: float = 0.0) -> SimpleNamespace:
    return SimpleNamespace(
        version=version,
        evaluation=SimpleNamespace(sharpe={1.5: sharpe15}, ic_mean=ic, trades=trades),
        result=SimpleNamespace(predictions=predictions(signal)),
    )


def verdict(a: SimpleNamespace, b: SimpleNamespace, gain: float = 0.0, min_trades: int = 100) -> Ablation:
    return Ablation(Family.TREND, a, b, min_trades, gain, 0.0)  # type: ignore[arg-type]


def test_sharpe_decides_when_both_runs_trade_enough() -> None:
    keep = verdict(run("a", 0.5, 0.01), run("b", 0.3, 0.02), gain=-0.01)
    assert keep.by_sharpe
    assert keep.keep
    assert "KEEP by Sharpe" in keep.line()
    assert "family B (trend)" in keep.line()
    assert not verdict(run("a", 0.2, 0.01), run("b", 0.3, 0.0), gain=0.01).keep


def test_paired_ic_decides_when_trades_are_few() -> None:
    # without the family: a Sharpe of 0.61 from 3 trades must not win
    few = verdict(run("a", -0.23, 0.015, trades=77), run("b", 0.61, 0.009, trades=3), gain=0.006)
    assert not few.by_sharpe
    assert few.keep
    assert "by paired IC (trades 77/3, Sharpe needs 100)" in few.line()
    assert not verdict(run("a", 0.5, 0.02, trades=5), run("b", 0.1, 0.01), gain=-0.001).keep
    tie = verdict(run("a", 0.3, 0.02), run("b", 0.3, 0.01), gain=0.002)
    assert not tie.by_sharpe
    assert tie.keep


def test_paired_ic_gain() -> None:
    strong = SimpleNamespace(predictions=predictions(3.0))
    weak = SimpleNamespace(predictions=predictions(0.0, seed=1))
    gain, t = paired_ic_gain(strong, weak)  # type: ignore[arg-type]
    assert gain > 0.3
    assert t > 2
    assert paired_ic_gain(strong, strong) == (0.0, 0.0)  # type: ignore[arg-type]
    one_day = SimpleNamespace(predictions=predictions(3.0, days=1))
    assert paired_ic_gain(one_day, weak)[1] == 0.0  # type: ignore[arg-type]
    empty = SimpleNamespace(predictions=predictions(1.0).iloc[:0])
    assert paired_ic_gain(empty, weak) == (0.0, 0.0)  # type: ignore[arg-type]
    assert paired_ic_gain(strong, weak)[0] == pytest.approx(gain)  # type: ignore[arg-type]


def test_ablate_trains_with_and_without() -> None:
    seen: list[ModelConfig] = []

    class Trainer:
        def train(self, config: ModelConfig) -> SimpleNamespace:
            seen.append(config)
            return run(config.name, 0.1, 0.0)

    cfg = ModelConfig.model_validate({"name": "m", "feature_set": "x.yaml"})
    result = ablate(Trainer(), cfg, Family.VOLATILITY)  # type: ignore[arg-type]
    assert [c.name for c in seen] == ["m", "m-noe"]
    assert seen[1].drop_families == ["E"]
    assert result.family is Family.VOLATILITY
    assert result.min_trades == cfg.ablation_min_trades
    assert result.ic_gain == 0.0  # identical predictions
    base = run("given", 0.2, 0.0)
    again = ablate(Trainer(), cfg, Family.TREND, base)  # type: ignore[arg-type]
    assert again.with_family.version == "given"
    assert [c.name for c in seen][2:] == ["m-nob"]  # no second base fit


def test_journal(tmp_path: Path) -> None:
    path = tmp_path / "journal.md"
    journal("first", path, datetime(2027, 1, 5, 12, tzinfo=UTC))
    journal("second", path, datetime(2027, 1, 6, 12, tzinfo=UTC))
    text = path.read_text(encoding="utf-8")
    assert text.startswith("# Research journal")
    assert "- 2027-01-05 12:00 UTC: first" in text
    assert text.count("# Research journal") == 1
