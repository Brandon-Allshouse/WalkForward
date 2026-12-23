"""The budget gate: monthly spend, per-run cap, triage limit, autonomy off."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from walkforward.agent.guardrails import budget_gate, limits_for, month_spend, triage_runs
from walkforward.config import AgentAutonomy, AgentConfig, AgentRunLimits
from walkforward.research.registry import Registry

NOW = datetime(2027, 3, 15, 12, tzinfo=UTC)
CFG = AgentConfig(
    weekly=AgentRunLimits(model="sonnet", max_turns=60, max_budget_usd=3.0),
    triage=AgentRunLimits(model="haiku", max_turns=15, max_budget_usd=0.5),
    monthly_budget_usd=10.0,
    max_event_runs_per_month=2,
)


def test_gate_allows_within_budget_and_refuses_beyond(tmp_path: Path) -> None:
    reg = Registry(tmp_path / "r.db")
    gate = budget_gate(reg, CFG, "weekly", NOW)
    assert gate.ok
    assert "allowed" in gate.line()
    reg.record_agent_run("weekly", "sonnet", 4.0, 50, 900, "ok", at=NOW)
    reg.record_agent_run("weekly", "sonnet", 2.5, 40, 800, "ok", at=NOW)
    reg.record_agent_run("weekly", "sonnet", 9.0, 40, 800, "ok", at=datetime(2027, 2, 20, tzinfo=UTC))
    assert reg.agent_spend(2027, 3) == 6.5  # last month's run doesn't count
    assert budget_gate(reg, CFG, "weekly", NOW).ok  # 6.5 + 3 <= 10
    reg.record_agent_run("weekly", "sonnet", 1.0, 10, 100, "ok", at=NOW)
    refused = budget_gate(reg, CFG, "weekly", NOW)  # 7.5 + 3 > 10
    assert not refused.ok
    assert "exceed the monthly budget" in refused.line()
    assert budget_gate(reg, CFG, "triage", NOW).ok  # 7.5 + 0.5 fits
    assert limits_for(CFG, "triage").model == "haiku"


def test_triage_limit_and_autonomy_off(tmp_path: Path) -> None:
    reg = Registry(tmp_path / "r.db")
    reg.record_agent_run("triage", "haiku", 0.2, 5, 60, "ok", at=NOW)
    reg.record_agent_run("triage", "haiku", 0.0, 0, 0, "skipped", at=NOW)  # refused runs don't count
    assert triage_runs(reg, NOW) == 1
    reg.record_agent_run("triage", "haiku", 0.2, 5, 60, "ok", at=NOW)
    gate = budget_gate(reg, CFG, "triage", NOW)
    assert not gate.ok
    assert "event-triggered" in gate.reason
    off = CFG.model_copy(update={"autonomy": AgentAutonomy.OFF})
    assert budget_gate(reg, off, "weekly", NOW).reason == "autonomy is off"
    assert triage_runs(Registry(tmp_path / "empty.db"), NOW) == 0
    assert Registry(tmp_path / "empty.db").agent_spend(2027, 3) == 0.0


def test_the_agent_cannot_lower_its_spend(tmp_path: Path) -> None:
    reg = Registry(tmp_path / "r.db")
    assert month_spend(reg, CFG, NOW) == 0
    reg.record_agent_run("weekly", "sonnet", 4.0, 50, 900, "ok", at=NOW)
    reg.record_agent_run("weekly", "sonnet", -100.0, 50, 900, "ok", at=NOW)
    reg.record_agent_run("triage", "haiku", 1.0, 50, 900, "ok", at=datetime(2099, 1, 1, tzinfo=UTC))
    assert month_spend(reg, CFG, NOW) == 5.0
    with closing(sqlite3.connect(reg.path)) as con, con:
        con.execute("UPDATE agent_runs SET started_at = 'x', cost_usd = 'y' WHERE id = 1")
    assert month_spend(reg, CFG, NOW) == 11.0  # an unreadable cost uses up the budget
    assert triage_runs(reg, NOW) == 1
    assert not budget_gate(reg, CFG, "weekly", NOW).ok
