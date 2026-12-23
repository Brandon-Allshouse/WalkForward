"""Docker's health check: same verdict as `wf paper health`, without loading the program."""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from walkforward.cli import app
from walkforward.config import load_system_config
from walkforward.live import cli
from walkforward.monitoring import health
from walkforward.monitoring.heartbeat import write_heartbeat

ROOT = Path(__file__).resolve().parents[2]
T0 = datetime(2027, 1, 4, 15, 0, tzinfo=UTC)


@pytest.mark.parametrize("name", ["runner", "collector", "retrainer"])
@pytest.mark.parametrize(
    ("beat", "max_age", "code", "line"),
    [
        (10, 180, 0, "healthy: heartbeat 10 s old"),
        (180, 180, 0, "healthy: heartbeat 180 s old"),  # exactly the limit still counts
        (181, 180, 1, "unhealthy: heartbeat 181 s old"),
        (181, 300, 0, "healthy: heartbeat 181 s old"),
        (-60, 180, 0, "healthy: heartbeat -60 s old"),  # clocks may differ a little
        (-61, 180, 1, "unhealthy: heartbeat 61 s in the future"),
        (None, 180, 1, "unhealthy: heartbeat missing"),
        ("not json", 180, 1, "unhealthy: heartbeat missing"),
        ("", 180, 1, "unhealthy: heartbeat missing"),
        ("{}", 180, 1, "unhealthy: heartbeat missing"),
        ("5", 180, 1, "unhealthy: heartbeat unreadable"),
        ('{"at": "yesterday"}', 180, 1, "unhealthy: heartbeat unreadable"),
        ('{"at": "2027-01-04T15:00:00"}', 180, 1, "unhealthy: heartbeat unreadable"),  # no time zone
    ],
)
def test_same_verdict_as_the_cli(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    name: str,
    beat: int | str | None,
    max_age: int,
    code: int,
    line: str,
) -> None:
    path = tmp_path / "heartbeat" / f"{name}.json"
    if isinstance(beat, int):
        write_heartbeat(path, T0 - timedelta(seconds=beat))
    elif beat is not None:
        path.parent.mkdir()
        path.write_text(beat)
    args = ["--name", name, "--max-age", str(max_age)]
    assert health.main([*args, "--logs-dir", str(tmp_path)], now=T0) == code
    out = capsys.readouterr()
    assert (out.out if code == 0 else out.err).strip() == line

    system = load_system_config(ROOT / "configs" / "system.yaml")
    system = system.model_copy(update={"paper": system.paper.model_copy(update={"logs_dir": tmp_path})})
    monkeypatch.setattr(cli, "_system", lambda: system)
    monkeypatch.setattr(cli, "_now", lambda: T0)
    result = CliRunner().invoke(app, ["paper", "health", *args])
    assert (result.exit_code, result.output.strip()) == (code, line)


def test_defaults(tmp_path: Path) -> None:
    write_heartbeat(tmp_path / "heartbeat" / "runner.json", T0 - timedelta(seconds=180))
    assert health.main(["--logs-dir", str(tmp_path)], now=T0) == 0
    assert health.main(["--logs-dir", str(tmp_path)], now=T0 + timedelta(seconds=1)) == 1
    assert load_system_config(ROOT / "configs" / "system.yaml").paper.logs_dir == health.LOGS_DIR


def test_runs_as_a_module_from_the_working_directory(tmp_path: Path) -> None:
    command = [sys.executable, "-m", "walkforward.monitoring.health", "--name", "collector"]
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    assert subprocess.run(command, cwd=tmp_path, env=env, check=False).returncode == 1
    write_heartbeat(tmp_path / "logs" / "heartbeat" / "collector.json", datetime.now(UTC))
    assert subprocess.run(command, cwd=tmp_path, env=env, check=False).returncode == 0


def test_imports_only_the_standard_library() -> None:
    code = (
        "import sys; before = set(sys.modules); import walkforward.monitoring.health; "
        "new = {m.partition('.')[0] for m in set(sys.modules) - before}; "
        "print(sorted(new - set(sys.stdlib_module_names)))"
    )
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, check=True, capture_output=True, text=True)
    assert out.stdout.strip() == "['walkforward']"


def test_compose_uses_it() -> None:
    """Skipped where the file is absent, e.g. in the Docker test image."""
    compose = ROOT / "docker-compose.yml"
    if not compose.exists():
        pytest.skip("no docker-compose.yml")
    services = yaml.safe_load(compose.read_text(encoding="utf-8"))["services"]
    start = ["CMD", "python", "-m", "walkforward.monitoring.health"]
    assert services["runner"]["healthcheck"]["test"] == [*start, "--max-age", "180"]
    for name in ("collector", "retrainer"):
        assert services[name]["healthcheck"]["test"] == [*start, "--name", name, "--max-age", "180"]
    # Shown only: nothing here may restart or stop a service because it is unhealthy
    for service in services.values():
        assert service.get("restart", "unless-stopped") == "unless-stopped"  # only after a crash
        assert "autoheal" not in str(service)
