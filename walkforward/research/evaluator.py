"""The holdout evaluator (SPEC §2 rule 4, §9.4): the only code that looks at the holdout.

Input: a candidate, i.e. a recorded research run (its stored resolved config defines the strategy and
parameters exactly). Output: pass/fail plus a few summary metrics, nothing else: no equity curve, no
trades, no report, so nothing can be tuned against the holdout.

- **Holdout**: the sessions after the research cutoff (today minus `research_cutoff_months`) up to the
  newest cached session. The candidate is run over the holdout with its warm-up history before it,
  at 1x and 2x costs (costs as in the run's stored config).
- **Pass**: Sharpe after costs >= `min_sharpe`, and >= `min_research_sharpe_fraction` of the run's
  research-period Sharpe; still a positive return at 2x costs; at least `min_trades` round trips.
- **Budget**: one evaluation per candidate (keyed by the hash of its strategy, parameters and costs, so
  re-running the same idea under a new run ID doesn't buy another look), and at most
  `max_evaluations_per_month` per calendar month across all candidates. Every query is logged in the
  registry's `holdout_queries` table, which is also where the budget is counted.
- Walk-forward runs are evaluated with their configured parameters: the holdout is out of sample for
  any parameter choice made on research data.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from typing import Any

import pandas as pd
from pydantic import ValidationError

from walkforward.config import EvaluatorConfig, stored_low_costs
from walkforward.data.service import DataContext
from walkforward.research.metrics import metrics_for
from walkforward.research.registry import Registry, RunRecord
from walkforward.research.runner import ResolvedRun, load_inputs, run_backtest, run_benchmark
from walkforward.research.splits import research_cutoff


class EvaluatorError(RuntimeError):
    """The candidate can't be evaluated (unknown, wrong kind, budget spent, no holdout data)."""


@dataclass(frozen=True)
class HoldoutResult:
    candidate: str  # the candidate key (hash)
    run_id: str
    passed: bool
    sharpe: float
    sharpe_2x: float
    total_return: float
    total_return_2x: float
    max_drawdown: float
    trades: int
    spy_sharpe: float
    spy_return: float
    research_sharpe: float
    start: str
    end: str
    sessions: int
    reasons: list[str] = field(default_factory=list)

    def summary(self) -> dict[str, Any]:
        return asdict(self)

    def lines(self) -> list[str]:
        verdict = "PASS" if self.passed else "FAIL"
        out = [
            f"holdout {self.start}..{self.end} ({self.sessions} sessions): {verdict}",
            f"Sharpe {self.sharpe:.2f} (2x costs {self.sharpe_2x:.2f}); research {self.research_sharpe:.2f}; "
            f"SPY {self.spy_sharpe:.2f}",
            f"return {self.total_return:+.1%} (2x costs {self.total_return_2x:+.1%}); "
            f"SPY {self.spy_return:+.1%}; max drawdown {self.max_drawdown:.1%}; {self.trades} trades",
        ]
        return out + [f"failed: {r}" for r in self.reasons]


def candidate_key(record: RunRecord) -> str:
    """Hash of what defines the candidate: strategy, parameters, symbols, timeframe, feed and costs."""
    config = record.config
    run = config.get("run", {})
    keep = {
        k: run.get(k) for k in ("strategy", "params", "symbols", "timeframe", "feed", "portfolio", "costs")
    }
    keep["system_costs"] = config.get("costs")
    keep["system_portfolio"] = config.get("portfolio")
    payload = json.dumps(keep, sort_keys=True, default=str)
    return hashlib.sha256(payload.encode()).hexdigest()[:16]


def check_budget(registry: Registry, key: str, config: EvaluatorConfig, now: datetime) -> None:
    queries = registry.holdout_queries()
    if (queries["candidate"] == key).any():
        raise EvaluatorError(f"candidate {key} was already evaluated: one holdout look per candidate")
    created = pd.to_datetime(queries["created_at"], utc=True, format="ISO8601")
    this_month = ((created.dt.year == now.year) & (created.dt.month == now.month)).sum()
    if this_month >= config.max_evaluations_per_month:
        raise EvaluatorError(
            f"holdout budget spent: {this_month} of {config.max_evaluations_per_month} evaluations this month"
        )


def evaluate(
    run_id: str, ctx: DataContext, registry: Registry, config: EvaluatorConfig, today: date, now: datetime
) -> HoldoutResult:
    """Run the candidate once on the holdout and log the query; raises EvaluatorError if it can't."""
    try:
        record = registry.get_run(run_id)
    except KeyError as exc:
        raise EvaluatorError(str(exc.args[0]) if exc.args else f"no run {run_id!r}") from exc
    run_id = record.run_id
    if record.kind not in ("backtest", "walk_forward") or record.holdout:
        raise EvaluatorError(
            f"run {run_id} is a {record.kind} run{' on the holdout' if record.holdout else ''}"
        )
    if not (low := stored_low_costs(record.config)).allowed:
        raise EvaluatorError(f"run {run_id}: {low.refusal()}")
    key = candidate_key(record)
    check_budget(registry, key, config, now)

    cutoff = research_cutoff(today, config.research_cutoff_months)
    sessions = [s for s in ctx.calendar.sessions(cutoff, today) if s > cutoff]
    try:
        stored = ResolvedRun.model_validate(record.config)
    except ValidationError as exc:
        raise EvaluatorError(
            f"run {run_id} isn't a strategy run (model runs are evaluated as model strategies)"
        ) from exc
    if stored.run.long_hold is not None:
        raise EvaluatorError(f"run {run_id} has a long_hold: research only, the holdout shows no full round")
    probe = stored.model_copy(update={"end": today, "holdout": True})
    inputs = load_inputs(ctx, probe)
    idx = inputs.benchmark_bars.index
    stamps = idx.get_level_values("timestamp") if isinstance(idx, pd.MultiIndex) else idx
    cached = sorted(set(pd.DatetimeIndex(stamps).tz_convert("America/New_York").date))
    sessions = [s for s in sessions if cached and s <= cached[-1]]
    if not sessions:
        raise EvaluatorError(f"no cached sessions after the research cutoff {cutoff}")
    start, end = sessions[0], sessions[-1]
    resolved = probe.model_copy(update={"end": end})

    result = run_backtest(resolved, inputs, start=start, end=end)
    stressed = run_backtest(resolved, inputs, start=start, end=end, cost_multiplier=2.0)
    periods = resolved.research.periods_per_year
    m, _ = metrics_for(result, inputs.actions, inputs.calendar, periods)
    m2, _ = metrics_for(stressed, inputs.actions, inputs.calendar, periods)
    bench = run_benchmark(resolved, inputs, start, end)
    bm, _ = metrics_for(bench, inputs.benchmark_actions, inputs.calendar, periods)
    research_sharpe = float(record.metrics.get("sharpe") or 0.0)

    reasons = []
    if m.sharpe < config.min_sharpe:
        reasons.append(f"Sharpe {m.sharpe:.2f} < {config.min_sharpe}")
    floor = config.min_research_sharpe_fraction * research_sharpe
    if config.min_research_sharpe_fraction > 0 and research_sharpe > 0 and m.sharpe < floor:
        reasons.append(
            f"Sharpe {m.sharpe:.2f} < {floor:.2f} ({config.min_research_sharpe_fraction:g} x research)"
        )
    if m2.total_return <= 0:
        reasons.append(f"return at 2x costs {m2.total_return:+.1%} <= 0")
    if m.trades < config.min_trades:
        reasons.append(f"{m.trades} trades < {config.min_trades}")

    out = HoldoutResult(
        candidate=key, run_id=run_id, passed=not reasons, sharpe=m.sharpe, sharpe_2x=m2.sharpe,
        total_return=m.total_return, total_return_2x=m2.total_return, max_drawdown=m.max_drawdown,
        trades=m.trades, spy_sharpe=bm.sharpe, spy_return=bm.total_return, research_sharpe=research_sharpe,
        start=start.isoformat(), end=end.isoformat(), sessions=len(sessions), reasons=reasons,
    )  # fmt: skip
    registry.record_holdout_query(key, run_id, out.passed, out.summary(), at=now)
    return out
