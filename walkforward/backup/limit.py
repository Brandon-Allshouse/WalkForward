"""The scheduled backup runs in its own process with a time limit.

The retrainer has one worker for all its jobs. A read or write on a dead cloud folder can hang in the kernel,
where no timeout inside Python reaches it; a separate process can be left behind, so the merge, the refresh
and the snapshot still run. Its temporary folder, with unencrypted database copies, is removed here, and so
are those of earlier runs that were killed together with the retrainer.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from walkforward.backup.archive import STALE
from walkforward.backup.crypt import BackupError

COMMAND = (sys.executable, "-c", "from walkforward.cli import main; main()", "backup", "run")
KILL_WAIT_SECONDS = 15.0
STAGE_PREFIX = "walkforward-backup-"
MESSAGE_CHARS = 1500  # what fits into an alert


def _remove_old_stages() -> None:
    for p in Path(tempfile.gettempdir()).glob(f"{STAGE_PREFIX}*"):
        try:
            old = time.time() - p.lstat().st_mtime > STALE.total_seconds()
        except OSError:  # gone in the meantime
            continue
        if old and p.is_dir() and not p.is_symlink():
            shutil.rmtree(p, ignore_errors=True)


def run_limited(minutes: float) -> str:
    """`wf backup run`; its output, or a `BackupError` with what went wrong. The password is only in the
    environment that the process inherits, never in its arguments."""
    _remove_old_stages()
    with tempfile.TemporaryDirectory(prefix=STAGE_PREFIX, ignore_cleanup_errors=True) as stage:
        temp = {"TMPDIR": stage, "TEMP": stage, "TMP": stage}
        process = subprocess.Popen(
            COMMAND, env={**os.environ, **temp}, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
        )  # fmt: skip
        try:
            out, err = process.communicate(timeout=minutes * 60)
        except subprocess.TimeoutExpired:
            process.kill()
            try:
                process.communicate(timeout=KILL_WAIT_SECONDS)
                end = "was stopped"
            except subprocess.TimeoutExpired:
                end = "still hangs (restart the retrainer once the backup folder answers again)"
            raise BackupError(
                f"the backup took longer than {minutes:g} minutes and {end}. Does the backup folder answer?"
            ) from None
    if process.returncode != 0:
        text = "\n".join(t.strip() for t in (err, out) if t.strip())
        raise BackupError(text[-MESSAGE_CHARS:] or f"the backup ended with code {process.returncode}")
    return out.strip()
