"""The holdout evaluator on synthetic data: verdicts, limited output, budget, refusals."""

from __future__ import annotations

import dataclasses
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from tests.engine.conftest import CAL, daily
from tests.research.test_runner import D, experiment, run_config, system
from walkforward.config import EvaluatorConfig
from walkforward.data.sources.base import ACTION_COLUMNS
from walkforward.research import evaluator, runner
from walkforward.research.evaluator import EvaluatorError, HoldoutResult, candidate_key, evaluate
from walkforward.research.registry import Registry, RunRecord
from walkforward.strategies.base import ADJ_FACTOR

TODAY = D[-1]  # the holdout: the last ~6 months of the synthetic sessions
NOW = datetime(2024, 3, 15, 12, tzinfo=UTC)
LOOSE = EvaluatorConfig(min_sharpe=-100.0, min_research_sharpe_fraction=0.0, min_trades=0)
STRICT = EvaluatorConfig(min_sharpe=100.0, min_research_sharpe_fraction=0.5, min_trades=10_000)


def rising_inputs() -> runner.RunInputs:
    """A rises steadily (with a little noise) through research and holdout; SPY is the benchmark."""
    rng = np.random.default_rng(4)
    a = list(50 * np.cumprod(1 + 0.002 + rng.normal(0, 0.004, len(D))))
    spy = daily("SPY", D, list(400 * np.cumprod(1 + rng.normal(0.0005, 0.01, len(D)))))
    bars = daily("A", D, a)
    bars[ADJ_FACTOR] = 1.0
    empty = pd.DataFrame(columns=list(ACTION_COLUMNS))
    return runner.RunInputs(
        bars=bars, actions=empty, benchmark_bars=spy, benchmark_actions=empty, benchmark_adjusted=spy,
        calendar=CAL, data_hash="h" * 64, symbols=("A",),
    )  # fmt: skip


def buy_hold(**kw: object) -> dict[str, object]:
    return {"strategy": "buy_hold", "symbols": "A", "params": {"symbol": "A", "weight": 0.5}, **kw}


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    monkeypatch.setattr(evaluator, "load_inputs", lambda ctx, resolved: rising_inputs())
    ctx = SimpleNamespace(calendar=CAL)
    registry = Registry(system(tmp_path).research.registry)

    def research_run(**kw: object) -> str:
        cfg = run_config(**buy_hold(end=D[120], **kw))  # research period only
        return experiment(tmp_path, cfg, rising_inputs()).backtest(robustness=False, report=False).run_id

    return ctx, registry, research_run


def test_pass_returns_only_a_verdict_and_a_few_metrics(setup) -> None:  # type: ignore[no-untyped-def]
    ctx, registry, research_run = setup
    run_id = research_run()
    result = evaluate(run_id, ctx, registry, LOOSE, TODAY, NOW)
    assert isinstance(result, HoldoutResult)
    assert result.passed
    assert result.reasons == []
    assert date.fromisoformat(result.start) > date(2023, 9, 1)  # after the research cutoff
    assert result.end == TODAY.isoformat()
    assert result.sessions > 100
    assert result.sharpe_2x <= result.sharpe  # more costs never help
    assert "PASS" in result.lines()[0]
    assert set(result.summary()) == set(HoldoutResult.__dataclass_fields__)  # nothing else leaks
    [query] = registry.holdout_queries().to_dict("records")
    assert query["run_id"] == run_id
    assert query["candidate"] == candidate_key(registry.get_run(run_id))
    assert query["passed"]


def test_fail_lists_every_reason(setup) -> None:  # type: ignore[no-untyped-def]
    ctx, registry, research_run = setup
    result = evaluate(research_run(), ctx, registry, STRICT, TODAY, NOW)
    assert not result.passed
    assert any(r.startswith("Sharpe") and "< 100" in r for r in result.reasons)
    assert any("trades < 10000" in r for r in result.reasons)
    assert not any("x research" in r for r in result.reasons) or result.research_sharpe > 0
    assert any(line.startswith("failed: ") for line in result.lines())
    assert not registry.holdout_queries()["passed"].any()


def test_a_run_below_the_cost_rules_gets_no_look(setup) -> None:  # type: ignore[no-untyped-def]
    ctx, registry, research_run = setup
    good = registry.get_run(research_run())
    config = {**good.config, "run": {**good.config["run"], "costs": {"multiplier": 0.5}}}
    registry.record_run(dataclasses.replace(good, run_id="cheap", config=config))
    with pytest.raises(EvaluatorError, match=r"below the rules: multiplier 0\.5 below 1"):
        evaluate("cheap", ctx, registry, LOOSE, TODAY, NOW)
    assert registry.holdout_queries().empty  # no look used


def test_one_look_per_candidate_and_a_monthly_budget(setup) -> None:  # type: ignore[no-untyped-def]
    ctx, registry, research_run = setup
    first = research_run()
    evaluate(first, ctx, registry, LOOSE, TODAY, NOW)
    again = research_run(name="same_idea_renamed")  # the same idea under a new run ID
    assert again != first
    with pytest.raises(EvaluatorError, match="already evaluated"):
        evaluate(again, ctx, registry, LOOSE, TODAY, NOW)
    other = research_run(params={"symbol": "A", "weight": 0.25})
    capped = LOOSE.model_copy(update={"max_evaluations_per_month": 1})
    with pytest.raises(EvaluatorError, match="budget spent: 1 of 1"):
        evaluate(other, ctx, registry, capped, TODAY, NOW)
    next_month = datetime(2024, 4, 2, tzinfo=UTC)
    assert evaluate(other, ctx, registry, capped, TODAY, next_month).run_id == other
    assert len(registry.holdout_queries()) == 2


def test_refusals(setup, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    ctx, registry, research_run = setup
    with pytest.raises(EvaluatorError, match="no run"):
        evaluate("nope", ctx, registry, LOOSE, TODAY, NOW)
    run_id = research_run()
    base = registry.get_run(run_id)
    fields = {k: getattr(base, k) for k in RunRecord.__dataclass_fields__}
    registry.record_run(RunRecord(**{**fields, "run_id": "holdout-run", "holdout": True}))
    with pytest.raises(EvaluatorError, match="on the holdout"):
        evaluate("holdout-run", ctx, registry, LOOSE, TODAY, NOW)
    registry.record_run(
        RunRecord(**{**fields, "run_id": "model-run", "kind": "walk_forward", "config": {"x": 1}})
    )
    with pytest.raises(EvaluatorError, match="isn't a strategy run"):
        evaluate("model-run", ctx, registry, LOOSE, TODAY, NOW)
    held = {**base.config, "run": {**base.config["run"], "long_hold": {"max_holding_days": 20}}}
    registry.record_run(RunRecord(**{**fields, "run_id": "long-run", "config": held}))
    with pytest.raises(EvaluatorError, match="has a long_hold"):
        evaluate("long-run", ctx, registry, LOOSE, TODAY, NOW)
    registry.record_run(RunRecord(**{**fields, "run_id": "repro-run", "kind": "reproduce"}))
    with pytest.raises(EvaluatorError, match="is a reproduce run"):
        evaluate("repro-run", ctx, registry, LOOSE, TODAY, NOW)
    with pytest.raises(EvaluatorError, match="no cached sessions"):
        evaluate(run_id, ctx, registry, LOOSE, date(2030, 1, 1), NOW)  # the holdout is beyond the data
    assert registry.holdout_queries().empty  # refusals cost nothing
