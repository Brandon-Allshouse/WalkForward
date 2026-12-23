"""The agent launcher with a fake `claude` process: gate, command, auth, parsing, logging."""

from __future__ import annotations

import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from walkforward.agent.runner import (
    API_KEY_ENV,
    OAUTH_ENV,
    AgentFiles,
    AgentRunner,
    AgentSetupError,
    command,
    environment,
    outcome_of,
    parse,
)
from walkforward.config import AgentAuth, AgentAutonomy, AgentConfig, load_system_config
from walkforward.research.registry import Registry

REPO = Path(__file__).resolve().parents[2]
NOW = datetime(2027, 3, 15, 12, tzinfo=UTC)
ENV = {
    OAUTH_ENV: "oauth-token", API_KEY_ENV: "api-key", "PATH": "/usr/bin", "GH_TOKEN": "gh",
    "ALPACA_API_KEY": "broker-key", "DISCORD_WEBHOOK_URL": "https://hook", "HTTPS_PROXY": "http://proxy:3128",
}  # fmt: skip


@pytest.fixture
def cfg(tmp_path: Path) -> AgentConfig:
    base = load_system_config(REPO / "configs" / "system.yaml").agent
    return base.model_copy(update={"runs_log_dir": tmp_path / "logs" / "agent"})


@pytest.fixture
def root(tmp_path: Path) -> Path:
    folder = tmp_path / "agent"
    (folder / "prompts").mkdir(parents=True)
    (folder / "AGENT.md").write_text("rules", encoding="utf-8")
    (folder / "settings.json").write_text("{}", encoding="utf-8")
    (folder / "prompts" / "weekly.md").write_text("do research", encoding="utf-8")
    return folder


class FakeClaude:
    def __init__(
        self, stdout: str = "", returncode: int = 0, stderr: str = "", timeout: bool = False
    ) -> None:
        self.stdout, self.returncode, self.stderr, self.timeout = stdout, returncode, stderr, timeout
        self.calls: list[dict[str, Any]] = []

    def __call__(self, argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        self.calls.append({"argv": argv, **kwargs})
        if self.timeout:
            raise subprocess.TimeoutExpired(argv, kwargs["timeout"], output=b"partial")
        return subprocess.CompletedProcess(argv, self.returncode, self.stdout, self.stderr)


def result(**over: Any) -> str:
    data = {
        "type": "result", "subtype": "success", "is_error": False, "result": "Tested 2 hypotheses;\\n none passed.",
        "total_cost_usd": 1.75, "num_turns": 33, "duration_ms": 540_000, "session_id": "s",
    }  # fmt: skip
    data.update(over)
    return json.dumps(data)


def make(
    cfg: AgentConfig, root: Path, tmp_path: Path, fake: FakeClaude, env: dict[str, str] = ENV
) -> AgentRunner:
    return AgentRunner(cfg, Registry(tmp_path / "r.db"), root=root, environ=env, run=fake, now=lambda: NOW)


def test_duration_is_the_wall_clock_when_the_run_resumed(
    cfg: AgentConfig, root: Path, tmp_path: Path
) -> None:
    ticks = iter([0.0, 4_800.0])  # 80 minutes, though duration_ms covers only the last 9
    runner = AgentRunner(
        cfg, Registry(tmp_path / "r.db"), root=root, environ=ENV, run=FakeClaude(result()), now=lambda: NOW,
        clock=lambda: next(ticks),
    )  # fmt: skip
    assert runner.run("weekly", cwd=tmp_path).duration_s == 4_800.0


def test_a_successful_run_is_launched_parsed_and_logged(cfg: AgentConfig, root: Path, tmp_path: Path) -> None:
    fake = FakeClaude(result())
    runner = make(cfg, root, tmp_path, fake)
    r = runner.run("weekly", cwd=tmp_path)
    assert (r.outcome, r.cost_usd, r.turns, r.duration_s, r.model) == ("ok", 1.75, 33, 540.0, "opus")
    assert r.note == "Tested 2 hypotheses;\\n none passed."
    [call] = fake.calls
    argv = call["argv"]
    assert argv[:3] == ["claude", "-p", "do research"]
    flags = dict(zip(argv[3::2], argv[4::2], strict=False))
    assert flags["--model"] == "opus"
    assert flags["--permission-mode"] == "dontAsk"
    assert flags["--max-turns"] == "100"
    assert flags["--max-budget-usd"] == "8"
    assert flags["--append-system-prompt-file"] == str(root / "AGENT.md")
    assert flags["--settings"] == str(root / "settings.json")
    assert "Bash(wf *)" in flags["--allowedTools"].split(",")
    assert argv[-1] == "--no-session-persistence"
    assert "--bare" not in argv  # bare mode ignores the OAuth token
    env = call["env"]
    assert env[OAUTH_ENV] == "oauth-token"
    assert API_KEY_ENV not in env  # it would take precedence over the subscription token
    assert env["DISABLE_AUTOUPDATER"] == "1"
    assert env["GH_TOKEN"] == "gh"
    assert env["WF_AUTHOR"] == "agent"  # so it can't register a main test as a person
    assert env["HTTPS_PROXY"] == "http://proxy:3128"
    assert env["PYTHONPATH"] == str(tmp_path.resolve())  # the agent's clone, not the image's code
    assert "ALPACA_API_KEY" not in env  # secrets of the launcher never reach the agent
    assert "DISCORD_WEBHOOK_URL" not in env
    assert call["timeout"] == cfg.timeout_minutes * 60
    runs = Registry(tmp_path / "r.db").agent_runs()
    assert runs[["mode", "outcome", "cost_usd", "turns"]].values.tolist() == [["weekly", "ok", 1.75, 33]]
    [saved] = (tmp_path / "logs" / "agent").glob("*-weekly.json")
    assert json.loads(saved.read_text(encoding="utf-8"))["num_turns"] == 33
    assert "agent weekly run: ok, $1.75, 33 turns, 9.0 min" in r.line()


def test_the_budget_gate_refuses_before_launching(cfg: AgentConfig, root: Path, tmp_path: Path) -> None:
    fake = FakeClaude(result())
    off = cfg.model_copy(update={"autonomy": AgentAutonomy.OFF})
    r = make(off, root, tmp_path, fake).run("weekly")
    assert (r.outcome, r.cost_usd, r.note) == ("skipped", 0.0, "autonomy is off")
    assert fake.calls == []
    assert Registry(tmp_path / "r.db").agent_runs()["outcome"].tolist() == ["skipped"]


def test_caps_and_errors(cfg: AgentConfig, root: Path, tmp_path: Path) -> None:
    capped = make(cfg, root, tmp_path, FakeClaude(result(subtype="error_max_turns", is_error=True))).run(
        "weekly"
    )
    assert (capped.outcome, capped.cost_usd) == ("error_max_turns", 1.75)  # the spend still counts
    # an API failure: is_error with subtype success
    failed = make(cfg, root, tmp_path, FakeClaude(result(is_error=True, result="rate limited"))).run("weekly")
    assert (failed.outcome, failed.note) == ("error", "rate limited")
    errors = result(subtype="error_during_execution", is_error=True, result=None, errors=["boom", "bang"])
    assert make(cfg, root, tmp_path, FakeClaude(errors)).run("weekly").note == "boom; bang"
    crashed = make(cfg, root, tmp_path, FakeClaude("not json", returncode=1, stderr="Invalid flag")).run(
        "weekly"
    )
    assert (crashed.outcome, crashed.note, crashed.cost_usd) == ("error", "Invalid flag", 0.0)
    silent = make(cfg, root, tmp_path, FakeClaude("", returncode=2)).run("weekly")
    assert silent.note == "exit code 2"
    stderr = next((tmp_path / "logs" / "agent").glob("*.stderr.txt"))
    assert stderr.read_text(encoding="utf-8") == "Invalid flag"


def test_a_timeout_counts_at_the_cap(cfg: AgentConfig, root: Path, tmp_path: Path) -> None:
    r = make(cfg, root, tmp_path, FakeClaude(timeout=True)).run("weekly")
    assert (r.outcome, r.cost_usd) == ("timeout", 8.0)
    assert "killed after 120 min" in r.note
    assert Registry(tmp_path / "r.db").agent_spend(2027, 3) == 8.0


def test_setup_errors(cfg: AgentConfig, root: Path, tmp_path: Path) -> None:
    (root / "prompts" / "weekly.md").unlink()
    with pytest.raises(AgentSetupError, match=r"weekly\.md"):
        make(cfg, root, tmp_path, FakeClaude(result())).run("weekly")
    with pytest.raises(AgentSetupError, match="CLAUDE_CODE_OAUTH_TOKEN is not set"):
        environment(cfg, {"PATH": "/usr/bin"}, tmp_path)
    api = cfg.model_copy(update={"auth": AgentAuth.API})
    env = environment(api, ENV, tmp_path)
    assert env[API_KEY_ENV] == "api-key"
    assert OAUTH_ENV not in env
    with pytest.raises(AgentSetupError, match="ANTHROPIC_API_KEY is not set"):
        environment(api, {OAUTH_ENV: "x"}, tmp_path)


def test_triage_uses_its_own_caps(cfg: AgentConfig, root: Path) -> None:
    (root / "prompts" / "triage.md").write_text("look at the alert", encoding="utf-8")
    argv = command(cfg, "triage", AgentFiles.for_mode(root, "triage"))
    flags = dict(zip(argv[3::2], argv[4::2], strict=False))
    assert (flags["--model"], flags["--max-turns"], flags["--max-budget-usd"]) == ("haiku", "15", "0.5")


def test_parse_whole_output_or_the_result_line() -> None:
    assert parse(result())["num_turns"] == 33
    stream = "\n".join([json.dumps({"type": "system"}), "garbage", result(num_turns=7)])
    assert parse(stream)["num_turns"] == 7
    assert parse("[1, 2]") == {}
    assert parse("") == {}
    assert outcome_of({}) == "error"
    assert outcome_of({"subtype": "error_max_budget_usd", "is_error": True}) == "error_max_budget_usd"


def test_prepare_runs_after_the_gate_and_its_failure_stops_the_run(
    cfg: AgentConfig, root: Path, tmp_path: Path
) -> None:
    from walkforward.agent.clone import CloneError

    seen: list[Path] = []
    fake = FakeClaude(result())
    ok = AgentRunner(cfg, Registry(tmp_path / "r.db"), root=root, environ=ENV, run=fake, now=lambda: NOW,
                     prepare=seen.append)  # fmt: skip
    ok.run("weekly", cwd=tmp_path)
    assert seen == [tmp_path]

    def broken(path: Path) -> None:
        raise CloneError("git fetch failed: denied")

    bad = AgentRunner(cfg, Registry(tmp_path / "r2.db"), root=root, environ=ENV, run=fake, now=lambda: NOW,
                      prepare=broken)  # fmt: skip
    with pytest.raises(AgentSetupError, match="could not prepare the agent's clone"):
        bad.run("weekly", cwd=tmp_path)
    assert len(fake.calls) == 1  # never launched
