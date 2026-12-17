"""The agent's settings: one deny rule per protected path, absolute, plus denied commands."""

from __future__ import annotations

import json
from pathlib import Path, PurePosixPath

import pytest
from typer.testing import CliRunner

from walkforward.agent.settings import DENIED_COMMANDS, build_settings, deny_rules
from walkforward.cli import app
from walkforward.tooling.protected_paths import PROTECTED

WORK = PurePosixPath("/work/WalkForward")


def test_every_protected_path_is_denied() -> None:
    rules = deny_rules(WORK)
    assert "Edit(//work/WalkForward/walkforward/engine/**)" in rules
    assert "Edit(//work/WalkForward/configs/system.yaml)" in rules
    assert "Edit(//work/WalkForward/agent/**)" in rules
    assert len([r for r in rules if r.startswith("Edit(")]) == len(PROTECTED)
    assert "Read(//work/WalkForward/.env)" in rules
    assert "Read(//proc/**)" in rules
    assert "Bash(wf evaluate *)" in rules  # the holdout is never the agent's to look at
    assert set(DENIED_COMMANDS) <= set(rules)
    with pytest.raises(ValueError, match="absolute"):
        deny_rules(PurePosixPath("work"))


def test_settings_command_writes_json(tmp_path: Path) -> None:
    out = tmp_path / "agent" / "settings.json"
    result = CliRunner().invoke(app, ["agent", "settings", "--path", str(out)])
    assert result.exit_code == 0, result.output
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data == build_settings(WORK)
    assert data["env"]["DISABLE_AUTOUPDATER"] == "1"
