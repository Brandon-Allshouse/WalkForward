"""The scheduled backup's own process and its time limit."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import pytest

from walkforward.backup import limit
from walkforward.backup.crypt import BackupError
from walkforward.backup.limit import run_limited


def script(monkeypatch: pytest.MonkeyPatch, code: str) -> None:
    monkeypatch.setattr(limit, "COMMAND", (sys.executable, "-c", code))


def test_the_output_or_the_error_comes_back(monkeypatch: pytest.MonkeyPatch) -> None:
    script(monkeypatch, "print('backup ok')")
    assert run_limited(1) == "backup ok"
    script(monkeypatch, "import sys; print('backup x'); print('problem: y', file=sys.stderr); sys.exit(1)")
    with pytest.raises(BackupError, match=r"^problem: y\nbackup x$"):
        run_limited(1)
    script(monkeypatch, "raise SystemExit(3)")
    with pytest.raises(BackupError, match="ended with code 3"):
        run_limited(1)


def test_a_hanging_backup_is_stopped_and_its_copies_go(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    note = tmp_path / "where"
    script(
        monkeypatch,
        "import pathlib, sys, tempfile, time\n"
        "d = tempfile.mkdtemp()\n"
        "pathlib.Path(d, 'copy.db').write_text('unencrypted')\n"
        f"pathlib.Path({str(note)!r}).write_text(d)\n"
        "time.sleep(60)\n",
    )
    started = time.monotonic()
    with pytest.raises(BackupError, match=r"took longer than 0\.2 minutes and was stopped"):
        run_limited(0.2)  # 12 s: a busy computer needs time to start the process
    assert time.monotonic() - started < 50  # stopped, not waited for
    assert note.exists()
    assert not Path(note.read_text()).exists()


def test_one_that_cannot_be_killed_does_not_block(monkeypatch: pytest.MonkeyPatch) -> None:
    """A process stuck in the kernel on a dead network folder ignores even a kill."""
    script(monkeypatch, "import time; time.sleep(3)")
    monkeypatch.setattr(limit, "KILL_WAIT_SECONDS", 0.1)
    monkeypatch.setattr(subprocess.Popen, "kill", lambda self: None)
    started: list[subprocess.Popen[str]] = []
    popen = subprocess.Popen

    def remember(*args: Any, **kw: Any) -> subprocess.Popen[str]:
        started.append(popen(*args, **kw))
        return started[0]

    monkeypatch.setattr(subprocess, "Popen", remember)
    with pytest.raises(BackupError, match="still hangs"):
        run_limited(0.001)
    started[0].communicate()  # it ends by itself after three seconds


def test_the_real_command_starts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BACKUP_DIR", "")
    monkeypatch.setenv("BACKUP_PASSWORD", "")
    with pytest.raises(BackupError, match="backups are off"):
        run_limited(2)


def test_old_staging_folders_are_removed_first(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A killed retrainer leaves its unencrypted copies; a run by hand going on now is left alone."""
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    old, fresh, other = (tmp_path / n for n in ("walkforward-backup-a", "walkforward-backup-b", "other"))
    for folder in (old, fresh, other):
        folder.mkdir()
        (folder / "0.db").write_text("x")
    yesterday = time.time() - 2 * 86_400
    for folder in (old, other):
        os.utime(folder, (yesterday, yesterday))
    (tmp_path / "walkforward-backup-file").write_text("x")
    script(monkeypatch, "print('ok')")
    assert run_limited(1) == "ok"
    assert {p.name for p in tmp_path.iterdir()} == {
        "walkforward-backup-b",
        "walkforward-backup-file",
        "other",
    }


def test_a_running_backup_beats_until_its_time_is_up(monkeypatch: pytest.MonkeyPatch) -> None:
    """What the process does can't be seen from here; the time limit ends a hanging one, and it is alerted."""
    monkeypatch.setattr(limit, "BEAT_SECONDS", 0.05)
    beats: list[float] = []
    script(monkeypatch, "import time; print('x' * 200_000); time.sleep(0.5); print('end')")
    out = run_limited(1, lambda: beats.append(time.monotonic()))
    assert out.endswith("end")
    assert len(out) > 200_000  # nothing printed is lost while waiting
    assert beats
    beats.clear()
    script(monkeypatch, "import time; time.sleep(60)")
    with pytest.raises(BackupError, match="was stopped"):
        run_limited(0.01, lambda: beats.append(time.monotonic()))
    # 0.6 s allowed, a beat after every 0.05: at most 11, however slow the computer is (twice that, because timers
    # may fire early). Without the limit there would be about 1,200.
    assert 1 <= len(beats) <= 22
