"""Cost calibration: shrinkage fit, minimum fills, saving, merging into the system config, report."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

from walkforward.config import (
    CostCalibrationConfig,
    CostConfig,
    CostTableError,
    SystemConfig,
    ignored_cost_table,
    load_system_config,
    system_or_defaults,
)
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
    assert result.cost_by_symbol["A"] == pytest.approx((4 * 2.0 + 2 * pooled) / 6)
    assert result.cost_by_symbol["B"] == 0.0  # shrunk mean is negative: floored
    assert result.fills_by_symbol == {"A": 4, "B": 2}
    assert result.fills == 6
    assert result.regression == {}  # no quoted spreads to regress on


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


@pytest.fixture(autouse=True)
def a_person(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("WF_AUTHOR", raising=False)  # the agent runs these tests too


def system_with(tmp_path: Path, table: dict[str, object] | None) -> SystemConfig:
    """`configs/system.yaml` with its cost table at a path of our own."""
    path = tmp_path / "calibrated.yaml"
    path.unlink(missing_ok=True)
    if table is not None:
        path.write_text(yaml.safe_dump(table), encoding="utf-8")
    text = (REPO / "configs" / "system.yaml").read_text(encoding="utf-8")
    assert "calibration_file: data/costs/calibrated.yaml" in text
    system_path = tmp_path / "system.yaml"
    system_path.write_text(text.replace("data/costs/calibrated.yaml", path.as_posix()), encoding="utf-8")
    return load_system_config(system_path)


@pytest.mark.parametrize("source", ["sip_quotes", "live_fills"])
def test_a_table_from_real_prices_that_a_person_approved_is_used(tmp_path: Path, source: str) -> None:
    table: dict[str, object] = {
        "source": source,
        "approved_by": "owner, 2027-03-01",
        "half_spread_by_symbol": {"SPY": 1.0},
    }
    system = system_with(tmp_path, table)
    model = DefaultCostModel(system.costs)
    assert model.slippage_bps("SPY", 1, 100.0, 1e9) == pytest.approx(1.0)
    assert model.slippage_bps("XYZ", 1, 100.0, 1e9) == pytest.approx(system.costs.half_spread_bps)


@pytest.mark.parametrize(
    "head",
    [
        {"version": "abc", "fills": 200},  # as `wf costs calibrate` wrote it until 2026-12-23
        {"source": "paper_fills", "approved_by": "owner"},
        {"source": "sip_quotes"},
        {"source": "sip_quotes", "approved_by": " "},
    ],
)
def test_any_other_table_is_ignored(
    tmp_path: Path, head: dict[str, object], caplog: pytest.LogCaptureFixture
) -> None:
    system = system_with(tmp_path, {**head, "half_spread_by_symbol": {"SPY": 1.0}})
    assert system.costs.half_spread_by_symbol == {}
    assert system.costs.half_spread_for("SPY") == system.costs.half_spread_bps
    assert "ignored" in caplog.text


APPROVED: dict[str, object] = {"source": "sip_quotes", "approved_by": "owner, 2027-03-01"}


@pytest.mark.parametrize(
    "rest",
    [
        {},  # no table
        {"half_spread_by_symbol": {}},
        {"half_spread_by_symbol": None},
        {"half_spread_by_symbols": {"SPY": 1.0}},  # misspelt
        {"half_spread_by_symbol": {"SPY": 1.0}, "half_spread_bps": 1.0},  # a field that does nothing
        *(
            {"half_spread_by_symbol": {"SPY": v}}
            for v in (-3.0, 0.0, float("nan"), float("inf"), "1.0", True)
        ),
        {"half_spread_by_symbol": {True: 1.0}},  # YAML reads the ticker ON as true
    ],
)
def test_an_approved_table_with_a_mistake_stops(tmp_path: Path, rest: dict[str, object]) -> None:
    with pytest.raises(ValueError, match=r"calibrated\.yaml: .*half_spread_b"):
        system_with(tmp_path, {**APPROVED, **rest})


@pytest.mark.parametrize("text", ["a: [", "- 1", "source: sip_quotes\napproved_by: me\n"])
def test_a_broken_table_can_be_left_out(tmp_path: Path, text: str, monkeypatch: pytest.MonkeyPatch) -> None:
    system_with(tmp_path, None)
    (tmp_path / "configs").mkdir()
    (tmp_path / "system.yaml").rename(tmp_path / "configs" / "system.yaml")
    monkeypatch.chdir(tmp_path)  # the default path
    system, problem = system_or_defaults()
    assert problem is None
    (tmp_path / "calibrated.yaml").write_text(text, encoding="utf-8")
    with pytest.raises(CostTableError, match=r"calibrated\.yaml: "):
        load_system_config()
    without, problem = system_or_defaults()
    assert without == system  # the default costs
    assert "calibrated.yaml: " in (problem or "")


def test_a_table_without_approval_is_ignored_whatever_it_holds(tmp_path: Path) -> None:
    system = system_with(tmp_path, {"source": "sip_quotes", "half_spread_by_symbol": {"SPY": -3.0}})
    assert system.costs.half_spread_by_symbol == {}


@pytest.mark.parametrize("value", [1.0, -3.0])
def test_the_research_agent_never_uses_a_table(
    tmp_path: Path, value: float, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv("WF_AUTHOR", "agent")  # its own `data/` folder is writable for it
    system = system_with(tmp_path, {**APPROVED, "half_spread_by_symbol": {"SPY": value}})
    assert system.costs.half_spread_by_symbol == {}
    assert "ignored" in caplog.text


def test_the_agents_image_says_whose_it_is() -> None:
    dockerfile = REPO / "Dockerfile"
    if not dockerfile.exists():
        pytest.skip("the image holds no Dockerfile")
    stage = dockerfile.read_text(encoding="utf-8").split("FROM base AS agent\n")[1]
    assert "WF_AUTHOR=agent" in stage


def test_why_a_table_is_ignored(tmp_path: Path) -> None:
    file = tmp_path / "calibrated.yaml"
    costs = CostConfig(calibration_file=file)
    assert ignored_cost_table(CostConfig()) is None
    assert ignored_cost_table(costs) is None  # no file
    file.write_text("source: paper_fills\n", encoding="utf-8")
    assert "approved_by" in (ignored_cost_table(costs) or "")
    file.write_text(yaml.safe_dump({**APPROVED, "half_spread_by_symbol": {"SPY": 1.0}}), encoding="utf-8")
    assert ignored_cost_table(costs) is None


def test_without_a_table_the_default_stays(tmp_path: Path) -> None:
    assert system_with(tmp_path, None).costs.half_spread_by_symbol == {}


def test_worse_than_the_model() -> None:
    costs = CostConfig(half_spread_bps=4.0, half_spread_by_symbol={"B": 1.0}, multiplier=2.0)
    result = calibration.CostFit(NOW, 30, 5.0, {"A": 7.0, "B": 2.5}, {"A": 10, "B": 20})
    # the model charges A 8 and B 2: (10 * 8 + 20 * 2) / 30 = 4 on average
    assert calibration.worse_than_model(result, costs) == [
        "all fills: +5.00 bps per side, the model charges 4.00",
        "B: +2.50 bps per side over 20 fills, the model charges 2.00",
    ]
    cheap = calibration.CostFit(NOW, 30, 1.0, {"A": 1.0}, {"A": 30})
    assert calibration.worse_than_model(cheap, costs) == []


def test_report_lines() -> None:
    f = fills({"SPY": [1.0, 3.0]}).assign(sleeve="probe", kind="limit")
    lines = calibration.report(f, pd.Series({"SPY": 0.25}), CostConfig(), CFG, date(2027, 3, 1))
    text = "\n".join(lines)
    assert "marketable fills in the last 90 days: 2 (the comparison needs 6)" in text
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
    assert "all 6 fills: pooled +1.00 bps per side" in with_fit
    assert "| SPY | 2 | +2.00 | n/a |" in with_fit
