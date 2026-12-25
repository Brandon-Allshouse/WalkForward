"""Unpack a backup into an empty folder, never over live data, and say what comes next (docs/runbook.md)."""

from __future__ import annotations

import os
import shutil
from collections.abc import Callable, Mapping
from contextlib import closing
from datetime import datetime
from pathlib import Path

from walkforward.backup.archive import Archive, Manifest, folder_sink, read_archive
from walkforward.backup.crypt import BackupError
from walkforward.backup.databases import check, connect, count_rows
from walkforward.data.container import in_container
from walkforward.live.brokers.base import TERMINAL_STATES

LIVE = "data/live"
ORDER_DATABASE = "oms.sqlite"

NEXT_STEPS = """\
Nothing live was touched. Next, in this order (docs/runbook.md, "Restore after a lost disk"):
  1. All services off: `docker compose --profile services --profile agent down`.
  2. Move what is in this folder into the project folder. Don't mix it with files of another date. If a
     sleeve keeps an order database (oms.sqlite) older than its strategy_state.pkl, rename the .pkl file.
     If you keep an old data/bars or data/actions, rename data/manifest.sqlite: it would hide missing days.
  3. Leave data/live/STOP where it is: with it nothing is sent.
  4. Compare the open orders above with Alpaca's website, account by account.
     new        decided in the evening, waiting for the next open. Filled at Alpaca already? Then the sleeve
                halts with a mismatch: normal after a restore. Never sent? Then it goes out at the first 09:20
                after a resume, even days late.
     submitted  sent, answer unknown. If Alpaca doesn't know it: from an earlier day, the runner closes it in
                our book and alerts; from today, the sleeve halts, and after a resume it is sent again
                (until the close).
     Is an open order from an earlier session than the last one? Ask Claude BEFORE any resume.
  5. Download the prices BEFORE the runner starts (runbook, step 8): no backup holds them. First
     `docker compose run --rm cli data forget-lost --write`: the restored list still names them.
     (Leave it out if you renamed data/manifest.sqlite.)
  6. Start the runner, compare positions and cash with Alpaca's website.
  7. Only when everything matches: first `docker compose run --rm cli paper resume --all`, which removes the
     STOP file (sleeves that aren't halted trade again), then `docker compose run --rm cli paper resume
     <sleeve>` for each halted sleeve. The other way round a sleeve can halt again.
  8. Start the other services."""


def _survives(target: Path) -> bool:
    """In a container: is the folder on a mount, or would it vanish with the container?"""
    return any(os.path.ismount(p) for p in (target, *target.parents) if p != p.parent)


def check_target(
    target: Path,
    root: Path,
    environ: Mapping[str, str] | None = None,
    survives: Callable[[Path], bool] = _survives,
) -> None:
    where, project = target.resolve(), root.resolve()
    if where == project or project in where.parents or where in project.parents:
        raise BackupError(f"{target} is in or around the project folder: name an empty folder elsewhere")
    if in_container(environ) and not survives(where):
        raise BackupError(
            f"{target} is inside the container and would be lost with it: mount a folder of the computer, "
            '`docker compose run --rm -v "C:/WalkForwardRestore:/restore" cli backup restore latest --to '
            "/restore`"
        )
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        raise BackupError(f"{target} is not an empty folder: nothing was written")


def open_orders(database: Path) -> list[str]:
    """The restored order book's orders that weren't finished at the time of the backup."""
    with closing(connect(database, "ro")) as con:
        rows = con.execute(
            "SELECT state, side, quantity, symbol, session, client_order_id FROM orders ORDER BY created_at"
        ).fetchall()
    done = {s.value for s in TERMINAL_STATES}
    return [
        f"{state}: {side} {qty:g} {symbol} of {day} ({cid})"
        for state, side, qty, symbol, day, cid in rows
        if state not in done
    ]


def restore(
    archive: Archive,
    password: str,
    target: Path,
    *,
    root: Path = Path(),
    now: Callable[[], datetime],
    environ: Mapping[str, str] | None = None,
    survives: Callable[[Path], bool] = _survives,
    free_bytes: Callable[[Path], int] = lambda folder: shutil.disk_usage(folder).free,
) -> tuple[Manifest, list[str]]:
    """Check the whole archive, then write it to `target` and check every file and database again."""
    check_target(target, root, environ, survives)
    manifest = read_archive(archive.path, password)  # nothing is written from a damaged archive
    target.mkdir(parents=True, exist_ok=True)
    if free_bytes(target) < manifest.total_bytes:
        raise BackupError(f"too little space in {target}: {manifest.total_bytes / 1e9:.1f} GB needed")
    lines = []
    try:
        read_archive(archive.path, password, folder_sink(target))
        for name, counts in manifest.databases.items():
            with closing(connect(target / name, "ro")) as con:
                check(con, name)
                if count_rows(con) != counts:
                    raise BackupError(f"{name} holds other rows than when it was backed up")
            if name.startswith(f"{LIVE}/") and name.endswith(f"/{ORDER_DATABASE}"):
                orders = open_orders(target / name)
                lines.append(f"{name}: {len(orders)} open orders at the time of the backup")
                lines += [f"  {o}" for o in orders]
    except (BackupError, OSError) as exc:
        raise BackupError(f"the restore into {target} is NOT complete, delete that folder: {exc}") from exc
    if (target / LIVE).is_dir():
        stop = target / LIVE / "STOP"  # the kill switch, as `wf paper halt` writes it
        stop.write_text(f"restored from {archive.path.name} at {now().isoformat()}\n", encoding="utf-8")
    return manifest, lines
