"""Research pipeline on the real local cache (milestone 3). Run: `pytest -m integration --no-cov`.

Skipped if the cache hasn't been fetched (`wf fetch`), e.g. in CI. Uses a temporary registry, so
it never adds trials to the real one.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest

from walkforward.config import load_run_config, load_system_config
from walkforward.data.corporate_actions import CacheMissError
from walkforward.data.service import DataContext, open_data
from walkforward.research.metrics import metrics_for
from walkforward.research.registry import Registry
from walkforward.research.runner import Experiment, load_inputs, reproduce, resolve, run_backtest

pytestmark = pytest.mark.integration
REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def monkeypatch_module() -> Iterator[pytest.MonkeyPatch]:
    mp = pytest.MonkeyPatch()
    yield mp
    mp.undo()


@pytest.fixture(scope="module")
def ctx(monkeypatch_module: pytest.MonkeyPatch) -> Iterator[DataContext]:
    monkeypatch_module.chdir(REPO_ROOT)
    if not (REPO_ROOT / "data" / "manifest.sqlite").exists():
        pytest.skip("no local data cache")
    c = open_data(load_system_config(), None, offline=True)
    yield c
    c.close()


def test_rsi2_core_evaluates_reconciles_and_reproduces(ctx: DataContext, tmp_path: Path) -> None:
    system = load_system_config()
    research = system.research.model_copy(
        update={
            "registry": tmp_path / "registry.db",
            "runs_dir": tmp_path / "runs",
            "reports_dir": tmp_path / "reports",
        }
    )
    system = system.model_copy(update={"research": research})
    resolved = resolve(
        load_run_config(REPO_ROOT / "configs/strategies/rsi2.yaml"), system, date(2026, 12, 15)
    )
    try:
        inputs = load_inputs(ctx, resolved)
    except CacheMissError:
        pytest.skip("core daily bars not cached")
    registry = Registry(research.registry)
    ev = Experiment(resolved, inputs, registry, commit="test").backtest()
    m = ev.metrics
    assert m.trades > 500
    assert ev.benchmark.total_return > 1.0  # SPY more than doubled 2016-2026
    assert {c.name for c in ev.checks} >= {
        "cost_stress",
        "deflated_sharpe",
        "random_entry",
        "parameter_plateau",
    }
    assert Path(ev.record.report_path).exists()
    # Every number traces to fills: closed trades + open positions + dividends = net P&L
    # (long only and zero commission: no borrow fees; RSI(2) exits whole positions, so an open
    # position is one lot and FIFO matches the portfolio's average cost).
    result = run_backtest(resolved, inputs)
    metrics, trades = metrics_for(result, inputs.actions)
    open_pnl = sum(
        p.quantity * (result.portfolio.last_price[s] - p.avg_price)
        for s, p in result.portfolio.positions.items()
    )
    total = float(trades["pnl"].sum()) + open_pnl + metrics.dividends
    assert total == pytest.approx(metrics.net_pnl, abs=0.01)
    assert metrics == m
    rep = reproduce(registry.get_run(ev.run_id), ctx, commit="test")
    assert rep.identical
    assert rep.same_data
