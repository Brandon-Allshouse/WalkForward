"""`wf costs spreads|report|calibrate|breakeven` on temp data (no network)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from typer.testing import CliRunner

from tests.costs.test_breakeven import frame
from tests.costs.test_fills import intent, manager
from tests.costs.test_quotes import DAY, write_quotes
from walkforward.cli import app
from walkforward.config import CostCalibrationConfig, SystemConfig, load_system_config
from walkforward.costs import cli
from walkforward.engine.orders import Side
from walkforward.live.brokers.base import LiveOrderKind
from walkforward.live.brokers.sim import SimLiveBroker
from walkforward.models.registry import ModelConfig

runner = CliRunner()
REPO = Path(__file__).resolve().parents[2]
TODAY = datetime(2027, 1, 5, 15, 0, tzinfo=UTC)  # when the orders are decided and filled
NOW = datetime(2027, 1, 6, 15, 0, tzinfo=UTC)  # the next morning: 2027-01-05 is closed, 01-06 is not


def system_for(tmp_path: Path, min_fills: int) -> SystemConfig:
    s = load_system_config(REPO / "configs" / "system.yaml")
    data = s.data.model_copy(update={"root": tmp_path / "data"})
    paper = s.paper.model_copy(update={"state_dir": tmp_path / "live"})
    costs = s.costs.model_copy(update={"calibration_file": tmp_path / "costs" / "calibrated.yaml"})
    cc = CostCalibrationConfig(
        min_fills=min_fills, prior_fills=1, spreads_dir=tmp_path / "spreads",
        sip_spreads_dir=tmp_path / "spreads_sip", reports_dir=tmp_path / "reports",
    )  # fmt: skip
    return s.model_copy(update={"data": data, "paper": paper, "costs": costs, "cost_calibration": cc})


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    def setup(min_fills: int = 2) -> SystemConfig:
        system = system_for(tmp_path, min_fills)
        monkeypatch.setattr(cli, "_system", lambda: system)
        monkeypatch.setattr(cli, "_now", lambda: NOW)
        return system

    write_quotes(tmp_path / "data" / "collected" / "quotes", "SPY", [("2027-01-05 14:30:00", 99.99, 100.01)])
    broker = SimLiveBroker()
    m = manager(tmp_path / "live", "probe", broker, at=TODAY)
    for symbol, side in (("SPY", Side.BUY), ("SPY", Side.SELL), ("QQQ", Side.BUY)):
        o = m.submit(intent(symbol, side, LiveOrderKind.LIMIT, 100.0, limit_price=100.0, decided=TODAY))
        broker.fill(o.client_order_id, 10, 100.02)
        m.sync()
    return setup, tmp_path


def test_spreads_summarizes_closed_sessions_only(env) -> None:  # type: ignore[no-untyped-def]
    setup, _ = env
    system = setup()
    result = runner.invoke(app, ["costs", "spreads", "--days", "3"])
    assert result.exit_code == 0, result.output
    assert "1 session(s) summarized" in result.output
    assert [p.name for p in system.cost_calibration.spreads_dir.iterdir()] == [f"{DAY.isoformat()}.parquet"]


def test_report_and_calibrate(env) -> None:  # type: ignore[no-untyped-def]
    setup, tmp_path = env
    system = setup(min_fills=10)
    result = runner.invoke(app, ["costs", "report"])
    assert result.exit_code == 0, result.output
    assert "| probe | limit | 3 |" in result.output
    assert (tmp_path / "reports" / "2027-01-06.md").exists()
    result = runner.invoke(app, ["costs", "calibrate"])
    assert "not enough marketable fills yet (need 10)" in result.output
    assert system.costs.calibration_file is not None
    assert not system.costs.calibration_file.exists()

    system = setup(min_fills=2)
    result = runner.invoke(app, ["costs", "calibrate"])
    assert result.exit_code == 0, result.output
    assert "calibrated" in result.output
    assert "2 symbols from 3 fills" in result.output
    assert system.costs.calibration_file is not None
    assert system.costs.calibration_file.exists()


def test_breakeven(env, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    setup, tmp_path = env
    setup()
    models = tmp_path / "models"
    folder = models / "m-1"
    folder.mkdir(parents=True)
    frame().to_parquet(folder / "predictions.parquet")
    cfg = ModelConfig.model_validate({"name": "m", "feature_set": "x.yaml", "label": "15m"})
    (folder / "config.json").write_text(cfg.model_dump_json(), encoding="utf-8")
    (folder / "summary.json").write_text(json.dumps({"label_cost": 0.0008}), encoding="utf-8")
    monkeypatch.setattr(cli, "MODELS_DIR", models)
    result = runner.invoke(app, ["costs", "breakeven", "--model", "m-1", "--bps", "2,8"])
    assert result.exit_code == 0, result.output
    assert "2 sessions" in result.output
    assert "2 bps:       2 trades" in result.output
    assert runner.invoke(app, ["costs", "breakeven", "--model", "nope"]).exit_code == 1
