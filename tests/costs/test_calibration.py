"""Cost calibration: shrinkage fit, minimum fills, saving, merging into the system config, report."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

from walkforward.config import CostCalibrationConfig, CostConfig, load_system_config
from walkforward.costs import calibration
from walkforward.engine.costs import DefaultCostModel

NOW = datetime(2027, 3, 1, 21, 0, tzinfo=UTC)
REPO = Path(__file__).resolve().parents[2]


def fills(per_symbol: dict[str, list[float]], days_ago: int = 1, **extra: object) -> pd.DataFrame:
    rows = []
    for symbol, slips in per_symbol.items():
        for i, s in enumerate(slips):
            rows.append(
                {
                    "sleeve": "probe",
                    "symbol": symbol,
                    "kind": "limit",
                    "slippage_bps": s,
                    "notional": 10_000.0 * (1 + i % 3),
                    "minute_of_session": (i * 37) % 390,
                    "marketable": True,
                    "at": NOW - timedelta(days=days_ago),
                    **extra,
                }
            )
    return pd.DataFrame(rows)


CFG = CostCalibrationConfig(min_fills=6, prior_fills=2)


def test_winsorize() -> None:
    x = pd.Series([float(i) for i in range(101)])
    w = calibration.winsorize(x)
    assert w.max() == pytest.approx(99.0)
    assert w.min() == pytest.approx(1.0)
    short = pd.Series([1.0, 100.0])
    assert calibration.winsorize(short).equals(short)


def test_fit_shrinks_toward_pooled_and_floors_at_zero() -> None:
    f = fills({"A": [2.0, 2.0, 2.0, 2.0], "B": [-6.0, -6.0]})
    result = calibration.fit(f, pd.Series(dtype=float), CFG, NOW)
    assert result is not None
    pooled = (4 * 2.0 + 2 * -6.0) / 6  # -0.667
    assert result.pooled_bps == pytest.approx(pooled)
    assert result.half_spread_by_symbol["A"] == pytest.approx((4 * 2.0 + 2 * pooled) / 6)
    assert result.half_spread_by_symbol["B"] == 0.0  # shrunk mean is negative: floored
    assert result.fills_by_symbol == {"A": 4, "B": 2}
    assert result.fills == 6
    assert result.regression == {}  # no quoted spreads to regress on
    assert len(result.version) == 12


def test_fit_needs_enough_recent_marketable_fills() -> None:
    assert calibration.fit(fills({"A": [1.0] * 5}), pd.Series(dtype=float), CFG, NOW) is None
    old = fills({"A": [1.0] * 10}, days_ago=CFG.lookback_days + 1)
    assert calibration.fit(old, pd.Series(dtype=float), CFG, NOW) is None
    stops = fills({"A": [1.0] * 10}, marketable=False)
    assert calibration.fit(stops, pd.Series(dtype=float), CFG, NOW) is None


def test_regression_diagnostic() -> None:
    rng = np.random.default_rng(1)
    symbols = {f"S{i}": list(1.0 + 0.5 * i + rng.normal(0, 0.05, 6)) for i in range(5)}
    spreads = pd.Series({f"S{i}": float(i) for i in range(5)})
    result = calibration.fit(fills(symbols), spreads, CFG, NOW)
    assert result is not None
    assert result.regression["spread"] == pytest.approx(0.5, abs=0.05)
    assert set(result.regression) == {"intercept", "spread", "log_notional", "first_30m", "last_30m"}


def test_save_and_merge_into_system_config(tmp_path: Path) -> None:
    result = calibration.fit(fills({"SPY": [1.0] * 6}), pd.Series(dtype=float), CFG, NOW)
    assert result is not None
    path = calibration.save(result, tmp_path / "costs" / "calibrated.yaml")
    saved = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert saved["half_spread_by_symbol"] == {"SPY": 1.0}
    assert saved["version"] == result.version

    text = (REPO / "configs" / "system.yaml").read_text(encoding="utf-8")
    text = text.replace(
        "calibration_file: data/costs/calibrated.yaml", f"calibration_file: {path.as_posix()}"
    )
    system_path = tmp_path / "system.yaml"
    system_path.write_text(text, encoding="utf-8")
    system = load_system_config(system_path)
    assert system.costs.half_spread_by_symbol == {"SPY": 1.0}
    model = DefaultCostModel(system.costs)
    assert model.slippage_bps("SPY", 1, 100.0, 1e9) == pytest.approx(1.0)
    assert model.slippage_bps("XYZ", 1, 100.0, 1e9) == pytest.approx(system.costs.half_spread_bps)
    missing = text.replace(path.as_posix(), (tmp_path / "none.yaml").as_posix())
    system_path.write_text(missing, encoding="utf-8")
    assert load_system_config(system_path).costs.half_spread_by_symbol == {}


def test_report_lines() -> None:
    f = fills({"SPY": [1.0, 3.0]}).assign(sleeve="probe", kind="limit")
    lines = calibration.report(f, pd.Series({"SPY": 0.25}), CostConfig(), CFG, date(2027, 3, 1))
    text = "\n".join(lines)
    assert "marketable fills in the last 90 days: 2 (fit needs 6)" in text
    assert "| probe | limit | 2 | +2.00 | +2.00 |" in text
    assert "| SPY | 2 | +2.00 | 0.25 |" in text
    assert "SPY 0.25" in text
    assert "## Quoted half-spread (SIP: the whole market;" in text
    assert "IEX" not in text
    empty = "\n".join(
        calibration.report(f.iloc[:0], pd.Series(dtype=float), CostConfig(), CFG, date(2027, 3, 1))
    )
    assert "No fills yet." in empty
    assert "No SIP quote samples yet." in empty
    result = calibration.fit(fills({"S": [1.0] * 6}), pd.Series({"S": 1.0, "T": 2.0}), CFG, NOW)
    assert result is not None
    with_fit = "\n".join(
        calibration.report(f, pd.Series({"T": 2.0}), CostConfig(), CFG, date(2027, 3, 1), result)
    )
    assert f"fitted {result.version}" in with_fit
    assert "| SPY | 2 | +2.00 | n/a |" in with_fit
