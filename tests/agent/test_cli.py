"""`wf agent budget` on a temp registry."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from typer.testing import CliRunner

from walkforward.agent import cli
from walkforward.cli import app
from walkforward.config import load_system_config
from walkforward.research.registry import Registry

runner = CliRunner()
REPO = Path(__file__).resolve().parents[2]


def test_budget(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    base = load_system_config(REPO / "configs" / "system.yaml")
    research = base.research.model_copy(update={"registry": tmp_path / "r.db"})
    system = base.model_copy(update={"research": research})
    now = datetime(2027, 3, 15, 12, tzinfo=UTC)
    monkeypatch.setattr(cli, "_system", lambda: system)
    monkeypatch.setattr(cli, "_now", lambda: now)
    result = runner.invoke(app, ["agent", "budget"])
    assert result.exit_code == 0, result.output
    assert "weekly: agent run allowed" in result.output
    assert "no agent runs yet" in result.output
    Registry(tmp_path / "r.db").record_agent_run(
        "weekly", "sonnet", 2.25, 41, 600, "ok", "2 hypotheses", at=now
    )
    result = runner.invoke(app, ["agent", "budget"])
    assert "spent $2.25 of $15.00" in result.output
    assert "2027-03-15 12:00 weekly  sonnet   $ 2.25  41 turns  10.0 min  ok  2 hypotheses" in result.output
