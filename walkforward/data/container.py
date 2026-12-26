"""Windows and the containers don't share SQLite locks, so a database has one side that may open it.

The services run in containers and reach `data/` over a bind mount. File locks don't cross that mount:
SQLite on Windows and SQLite in a container each believe they are alone. Measured on 2026-12-22 on a copy of
the manifest: while Windows only read it, a third of a container's writes failed with "disk I/O error", also
with `mode=ro`. Between two containers the locks work.

So outside a container
- an offline data context reads a private copy of the manifest (`private_manifest`);
- an online one, which writes it, is refused while the services use the folder (`refuse_shared_folder`);
- the `wf paper` commands that open an order database are refused (`walkforward/live/cli.py`). `wf costs`,
  `wf review`, `wf agent snapshot` and the experiment registry (but for `wf evaluate`, refused like an online
  data context) are not guarded yet: use a container.

The images say that they are containers with `WF_IN_CONTAINER=1` (Dockerfile): nothing is guessed.
"""

from __future__ import annotations

import os
import shutil
import sqlite3
import tempfile
import time
import weakref
from collections.abc import Callable, Mapping
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from walkforward.data.manifest import Manifest
from walkforward.monitoring.heartbeat import heartbeat_age_seconds

CONTAINER_VARIABLE = "WF_IN_CONTAINER"

COPY_ATTEMPTS = 40
COPY_WAIT_SECONDS = 0.25  # a write takes milliseconds, so ten seconds of tries outlast a busy writer
# The services beat every minute, less often during the long evening jobs. Older than this: they are stopped.
SERVICE_ALIVE_SECONDS = 900.0
HEADER_BYTES = 100  # the SQLite header; bytes 24-27 count the committed transactions


class SharedFolderError(ValueError):
    """Opening this database from outside the containers could damage it (a user error for the commands)."""


def in_container(environ: Mapping[str, str] | None = None) -> bool:
    return (os.environ if environ is None else environ).get(CONTAINER_VARIABLE) == "1"


# ---------------------------------------------------------------- offline: a private copy
def _journal(db: Path) -> Path:
    return db.with_name(db.name + "-journal")


def _copy_once(source: Path, target: Path) -> bool:
    """Copy the file without any SQLite lock; False if a write may have been going on meanwhile.

    A write keeps its journal file until it is committed, and a commit changes the header: a write still
    running at either end shows in the journal, one that ran in between in the header.
    """
    if _journal(source).exists():
        return False
    content = source.read_bytes()
    if _journal(source).exists():
        return False
    with source.open("rb") as fh:
        if fh.read(HEADER_BYTES) != content[:HEADER_BYTES]:
            return False
    target.write_bytes(content)
    try:
        with closing(sqlite3.connect(target)) as con:
            return bool(con.execute("PRAGMA integrity_check").fetchall() == [("ok",)])
    except sqlite3.DatabaseError:
        return False


def copy_manifest(source: Path, target: Path, *, sleep: Callable[[float], None] = time.sleep) -> None:
    """A consistent copy of `source`, tried again while a container writes to it."""
    for attempt in range(COPY_ATTEMPTS):
        if attempt:
            sleep(COPY_WAIT_SECONDS)
        if _copy_once(source, target):
            return
    raise SharedFolderError(
        f"no consistent copy of {source} in {COPY_ATTEMPTS} tries: it is being written to all the time, or "
        f"{_journal(source).name} is left over from an interrupted write (the next command that reads the "
        "manifest in a container repairs that, e.g. `docker compose run --rm cli data status`)"
    )


def private_manifest(source: Path) -> tuple[Manifest, Callable[[], object]]:
    """A manifest over a private copy of `source` (empty if there is none), and what deletes the copy.

    The copy also goes when the manifest is no longer used and when Python exits, because scripts rarely
    close their data context. It shows the state at this moment: later fetches are not in it.
    """
    folder = Path(tempfile.mkdtemp(prefix="walkforward-manifest-"))
    try:
        target = folder / source.name
        if source.exists():
            copy_manifest(source, target)
        manifest = Manifest(target)
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return manifest, weakref.finalize(manifest, shutil.rmtree, folder, ignore_errors=True)


# ---------------------------------------------------------------- online: not while the services run
FETCHING = (
    "fetching from outside the containers would damage the manifest they share. Run it in "
    "a container: `docker compose run --rm cli <command>` for `wf <command>`"
)


def refuse_shared_folder(root: Path, now: datetime | None = None, *, danger: str = FETCHING) -> None:
    """Raise if the services are using the folder `root` (`data`, or the registry's): their heartbeats, in the
    `logs` folder that docker-compose.yml mounts from beside it, are fresh. A folder of one's own has none.
    `danger` tells what could happen and what to do instead."""
    now = now or datetime.now(UTC)
    beats = root.resolve().parent / "logs" / "heartbeat"
    for path in sorted(beats.glob("*.json")):
        age = heartbeat_age_seconds(path, now)
        if age is not None and age <= SERVICE_ALIVE_SECONDS:
            raise SharedFolderError(
                f"the {path.stem} service is using {root.resolve()} (heartbeat {age:.0f} s ago), and {danger}"
            )
