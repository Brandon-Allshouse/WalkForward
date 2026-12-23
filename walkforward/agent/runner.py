"""Budget-gated headless research agent launcher (SPEC §9.3, §9.5). Protected path.

One run: the budget gate (code, not prompt) -> `claude -p` with the mode's prompt, the standing
instructions appended, the settings file (deny rules), an explicit tool allowlist, `dontAsk`
permissions (anything not allowed is refused, never prompted), turn and dollar caps -> the JSON
result parsed -> the run logged in the registry (`agent_runs`) and its raw output kept under
`agent.runs_log_dir` -> one alert.

The agent's instructions are local files (git-ignored, mounted read-only in its container):

    agent/AGENT.md                standing instructions (appended to the system prompt)
    agent/settings.json           Claude Code settings: deny rules for protected paths and secrets
    agent/prompts/<mode>.md       the task for a weekly research run or an event-triggered triage run

Judge a run by the JSON's `is_error` and `subtype`, not the exit code: an API failure can report
`is_error` with subtype `success`, and the documented exit codes don't distinguish the caps.
Authentication: subscription runs pass `CLAUDE_CODE_OAUTH_TOKEN` and drop `ANTHROPIC_API_KEY`
(the key would take precedence); `--bare` is never used because it ignores the OAuth token.
"""

from __future__ import annotations

import json
import os
import subprocess
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from walkforward.agent.clone import CloneError
from walkforward.agent.guardrails import Gate, Mode, budget_gate, limits_for
from walkforward.config import AGENT_AUTHOR, AUTHOR_VARIABLE, AgentAuth, AgentConfig
from walkforward.research.registry import Registry

OAUTH_ENV = "CLAUDE_CODE_OAUTH_TOKEN"
API_KEY_ENV = "ANTHROPIC_API_KEY"
GITHUB_TOKEN_ENV = "GH_TOKEN"  # the agent's fine-grained token: push agent/* branches, open PRs
# The only variables the agent's process inherits: never the broker keys, webhooks or other secrets
# its launcher's environment may hold.
PASSED_ENV = (
    "PATH", "HOME", "USER", "LANG", "LC_ALL", "TZ", "TERM", "VIRTUAL_ENV",
    "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "https_proxy", "http_proxy", "no_proxy",
    "SSL_CERT_FILE", "NODE_EXTRA_CA_CERTS", GITHUB_TOKEN_ENV,
)  # fmt: skip
# On its runs: `wf study register` accepts only a person's, and the agent uses no cost table.
AUTHOR_ENV = {AUTHOR_VARIABLE: AGENT_AUTHOR}
# Claude Code in a container: no self-updates, telemetry, error reports or surveys.
QUIET_ENV = {"CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1", "DISABLE_AUTOUPDATER": "1"}
NOTE_CHARS = 300  # of the agent's final message, kept in the registry


class AgentSetupError(RuntimeError):
    """The run can't start: missing instructions, settings, prompt or credentials."""


@dataclass(frozen=True)
class AgentFiles:
    instructions: Path
    settings: Path
    prompt: Path

    @classmethod
    def for_mode(cls, root: Path, mode: Mode) -> AgentFiles:
        return cls(root / "AGENT.md", root / "settings.json", root / "prompts" / f"{mode}.md")

    def check(self) -> None:
        missing = [str(p) for p in (self.instructions, self.settings, self.prompt) if not p.exists()]
        if missing:
            raise AgentSetupError(f"agent files missing: {', '.join(missing)}")


@dataclass(frozen=True)
class AgentResult:
    mode: Mode
    model: str
    outcome: str  # ok | error_max_turns | error_max_budget_usd | error | timeout | skipped
    cost_usd: float
    turns: int
    duration_s: float
    note: str

    def line(self) -> str:
        return (
            f"agent {self.mode} run: {self.outcome}, ${self.cost_usd:.2f}, {self.turns} turns, "
            f"{self.duration_s / 60:.1f} min" + (f": {self.note}" if self.note else "")
        )


def command(cfg: AgentConfig, mode: Mode, files: AgentFiles) -> list[str]:
    """The `claude` invocation for one run (flags checked against the CLI reference, 2026-12)."""
    limits = limits_for(cfg, mode)
    return [
        "claude",
        "-p",
        files.prompt.read_text(encoding="utf-8"),
        "--model", limits.model,
        "--append-system-prompt-file", str(files.instructions),
        "--settings", str(files.settings),
        "--permission-mode", "dontAsk",
        "--allowedTools", ",".join(cfg.allowed_tools),
        "--max-turns", str(limits.max_turns),
        "--max-budget-usd", f"{limits.max_budget_usd:g}",
        "--output-format", "json",
        "--no-session-persistence",
    ]  # fmt: skip


def environment(cfg: AgentConfig, base: Mapping[str, str], workdir: Path) -> dict[str, str]:
    """The child's environment: an allowlist (PASSED_ENV), the one chosen credential, quiet-container
    settings, and PYTHONPATH on the agent's clone (its code, the image's installed dependencies)."""
    env = {k: base[k] for k in PASSED_ENV if base.get(k)}
    wanted = OAUTH_ENV if cfg.auth is AgentAuth.SUBSCRIPTION else API_KEY_ENV
    if not base.get(wanted):
        raise AgentSetupError(f"agent.auth is {cfg.auth.value} but {wanted} is not set")
    env[wanted] = base[wanted]
    env["PYTHONPATH"] = str(workdir.resolve())
    env.update(QUIET_ENV | AUTHOR_ENV)
    return env


def parse(stdout: str) -> dict[str, Any]:
    """The run's result object: the whole output, or the last JSON line carrying `type: result`."""
    text = stdout.strip()
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            return data
    except json.JSONDecodeError:
        pass
    for line in reversed(text.splitlines()):
        try:
            data = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict) and data.get("type") == "result":
            return data
    return {}


def outcome_of(result: Mapping[str, Any]) -> str:
    subtype = str(result.get("subtype", ""))
    if subtype.startswith("error_max_"):
        return subtype  # a cap stopped it: the run's spend still counts
    if not result or result.get("is_error") or subtype != "success":
        return "error"
    return "ok"


Run = Callable[..., subprocess.CompletedProcess[str]]


class AgentRunner:
    def __init__(
        self,
        cfg: AgentConfig,
        registry: Registry,
        *,
        root: Path = Path("agent"),
        environ: Mapping[str, str] | None = None,
        run: Run = subprocess.run,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        clock: Callable[[], float] = time.monotonic,
        prepare: Callable[[Path], object] | None = None,
    ) -> None:
        self.cfg = cfg
        self.registry = registry
        self.root = root
        self.environ = os.environ if environ is None else environ
        self._run = run
        self._now = now
        self._clock = clock
        self._prepare = prepare  # e.g. reset the agent's clone to origin/main

    def gate(self, mode: Mode) -> Gate:
        return budget_gate(self.registry, self.cfg, mode, self._now())

    def run(self, mode: Mode, *, cwd: Path = Path()) -> AgentResult:
        """Gate, launch, parse, log. A refused run is logged as `skipped` (cost 0)."""
        started = self._now()
        model = limits_for(self.cfg, mode).model
        gate = self.gate(mode)
        if not gate.ok:
            result = AgentResult(mode, model, "skipped", 0.0, 0, 0.0, gate.reason)
            self._record(result, started)
            return result
        files = AgentFiles.for_mode(self.root, mode)
        files.check()
        if self._prepare is not None:
            try:
                self._prepare(cwd)
            except CloneError as exc:
                raise AgentSetupError(f"could not prepare the agent's clone: {exc}") from exc
        argv = command(self.cfg, mode, files)
        env = environment(self.cfg, self.environ, cwd)
        t0 = self._clock()
        try:
            proc = self._run(
                argv, cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8",
                timeout=self.cfg.timeout_minutes * 60, check=False,
            )  # fmt: skip
        except subprocess.TimeoutExpired as exc:
            out = exc.stdout.decode() if isinstance(exc.stdout, bytes) else (exc.stdout or "")
            self._save(started, mode, out, "")
            result = AgentResult(
                mode, model, "timeout", limits_for(self.cfg, mode).max_budget_usd, 0, self._clock() - t0,
                f"killed after {self.cfg.timeout_minutes} min (cost counted at the run's cap)",
            )  # fmt: skip
            self._record(result, started)
            return result
        elapsed = self._clock() - t0
        self._save(started, mode, proc.stdout, proc.stderr)
        data = parse(proc.stdout)
        outcome = outcome_of(data)
        if outcome == "error" and not data:
            note = (proc.stderr or proc.stdout or f"exit code {proc.returncode}").strip()
        else:
            note = str(data.get("result") or "; ".join(map(str, data.get("errors") or [])))
        result = AgentResult(
            mode, model, outcome, float(data.get("total_cost_usd") or 0.0), int(data.get("num_turns") or 0),
            # wall clock: a run that waits on background jobs reports only its last stretch in duration_ms
            max(elapsed, float(data.get("duration_ms") or 0) / 1000), " ".join(note.split())[:NOTE_CHARS],
        )  # fmt: skip
        self._record(result, started)
        return result

    def _record(self, r: AgentResult, started: datetime) -> None:
        self.registry.record_agent_run(
            r.mode, r.model, r.cost_usd, r.turns, r.duration_s, r.outcome, r.note, at=started
        )

    def _save(self, started: datetime, mode: Mode, stdout: str, stderr: str) -> None:
        folder = self.cfg.runs_log_dir
        folder.mkdir(parents=True, exist_ok=True)
        stem = f"{started.astimezone(UTC):%Y%m%dT%H%M%SZ}-{mode}"
        (folder / f"{stem}.json").write_text(stdout, encoding="utf-8")
        if stderr:
            (folder / f"{stem}.stderr.txt").write_text(stderr, encoding="utf-8")
