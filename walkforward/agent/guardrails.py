"""Agent guardrails that are code, not prompt (SPEC §9.4, §9.5). Protected path: the agent can't edit it.

**Budget gate:** before any LLM run, this calendar month's logged spend (registry `agent_runs`) plus the
run's own cap (`--max-budget-usd`) must fit the hard monthly budget; event-triggered (triage) runs are
also capped per month; autonomy `off` refuses everything. A refused run is logged with outcome
`skipped` and cost 0, and the caller alerts. With subscription auth the dollar figures are Claude
Code's estimates, but the same caps still bound how much of the subscription the agent can use.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

import pandas as pd

from walkforward.config import AgentAutonomy, AgentConfig, AgentRunLimits
from walkforward.research.registry import Registry

Mode = Literal["weekly", "triage"]


@dataclass(frozen=True)
class Gate:
    ok: bool
    reason: str
    spend_usd: float  # this month so far
    budget_usd: float  # the hard monthly budget
    cap_usd: float  # this run's own cap

    def line(self) -> str:
        verdict = "allowed" if self.ok else "refused"
        return (
            f"agent run {verdict}: {self.reason} (spent ${self.spend_usd:.2f} of ${self.budget_usd:.2f} this "
            f"month; this run may use up to ${self.cap_usd:.2f})"
        )


def limits_for(cfg: AgentConfig, mode: Mode) -> AgentRunLimits:
    return cfg.weekly if mode == "weekly" else cfg.triage


def _this_month(registry: Registry, now: datetime) -> pd.DataFrame:
    """This month's runs. The agent's process can write this table: a date that is later or unreadable
    counts as this month's, so that it can't hide a run."""
    runs = registry.agent_runs()
    at = pd.to_datetime(runs["started_at"], utc=True, format="ISO8601", errors="coerce")
    first = pd.Timestamp(now).tz_convert("UTC").normalize().replace(day=1)
    return runs[~(at < first)]


def triage_runs(registry: Registry, now: datetime) -> int:
    """Event-triggered runs this month that actually ran."""
    runs = _this_month(registry, now)
    return int(((runs["mode"] == "triage") & (runs["outcome"] != "skipped")).sum())


def month_spend(registry: Registry, cfg: AgentConfig, now: datetime) -> float:
    """This month's cost: a negative one is 0, an unreadable one uses up the budget."""
    cost = pd.to_numeric(_this_month(registry, now)["cost_usd"], errors="coerce")
    return float(cost.fillna(cfg.monthly_budget_usd).clip(lower=0).sum())


def budget_gate(registry: Registry, cfg: AgentConfig, mode: Mode, now: datetime) -> Gate:
    cap = limits_for(cfg, mode).max_budget_usd
    spend = month_spend(registry, cfg, now)

    def gate(ok: bool, reason: str) -> Gate:
        return Gate(ok, reason, spend, cfg.monthly_budget_usd, cap)

    if cfg.autonomy is AgentAutonomy.OFF:
        return gate(False, "autonomy is off")
    if mode == "triage" and triage_runs(registry, now) >= cfg.max_event_runs_per_month:
        return gate(False, f"already {cfg.max_event_runs_per_month} event-triggered runs this month")
    if spend + cap > cfg.monthly_budget_usd:
        return gate(False, "the run's cap would exceed the monthly budget")
    return gate(True, "within budget")
