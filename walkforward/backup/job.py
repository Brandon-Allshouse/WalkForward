"""The backup itself: collect, copy the databases, write, read back, tidy up (SPEC §12.6).

Runs in the retrainer's container (`wf retrain --scheduled`): it mounts every folder with a database, and
SQLite's locks work between containers. A backup counts as good only after it was read back from the folder
and every seal and checksum was right; only then it gets its name, and only then old backups are deleted.
"""

from __future__ import annotations

import os
import shutil
import tempfile
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from walkforward.backup.archive import (
    PARTIAL,
    STALE,
    Archive,
    Kind,
    Manifest,
    archive_name,
    list_archives,
    read_archive,
    write_archive,
)
from walkforward.backup.crypt import BackupError
from walkforward.backup.databases import (
    Counts,
    copy_database,
    copy_untrusted,
    falls,
    is_database,
    is_sidecar,
)
from walkforward.backup.state import CLOCK_SLACK, LastBackup, load_last, password_of, save_last
from walkforward.config import BackupConfig, SystemConfig, load_run_config, load_yaml
from walkforward.data.container import in_container
from walkforward.models.registry import resolve_version
from walkforward.secrets import Secrets

GB = 1024**3
MODELS = "experiments/models"
AGENT_REGISTRY = "experiments/agent/registry.db"  # the agent can write it: read with its guards
NOTES = "notes"  # the notes folder's name in the archive
FULL_EVERY = timedelta(days=8)  # a missed weekly set is made up by the next backup
RENAME_TRIES = 6
RENAME_WAIT_SECONDS = 5.0  # a sync program may hold the new file for a moment

_SECRET_NAMES = ("live_approval.yaml", ".credentials.json")
_SECRET_SUFFIXES = (".pem", ".key")


def is_secret(name: str) -> bool:
    lower = name.lower()
    return lower.startswith(".env") or lower in _SECRET_NAMES or lower.endswith(_SECRET_SUFFIXES)


@dataclass
class Report:
    archive: Archive
    size: int
    manifest: Manifest
    deleted: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)

    def line(self) -> str:
        text = (
            f"backup {self.archive.path.name}: {len(self.manifest.files):,} files, "
            f"{self.manifest.total_bytes / 1e6:,.0f} MB, {self.size / 1e6:,.0f} MB encrypted, read back ok"
        )
        if self.deleted:
            text += f"; {len(self.deleted)} old deleted"
        if self.manifest.not_included:
            text += f"; not included: {', '.join(sorted(self.manifest.not_included)[:10])}"
        return text


# ---------------------------------------------------------------- what goes in
def _walk(base: Path) -> list[Path]:
    """Every regular file below `base`; links are not followed or stored."""

    def failed(exc: OSError) -> None:
        if not isinstance(
            exc, FileNotFoundError
        ):  # a folder removed meanwhile is fine, an unreadable one not
            raise exc

    found = []
    for folder, _, names in os.walk(base, onerror=failed):
        found += [Path(folder) / n for n in names]
    return [p for p in sorted(found) if p.is_file() and not p.is_symlink()]


def files_of(root: Path, entry: str, name: str | None = None) -> list[tuple[str, Path]]:
    """`(name in the archive, path)` of a file or a folder's files, without secrets and SQLite's helpers."""
    base = root / entry
    top = name or entry
    if base.is_symlink():
        return []
    paths = [base] if base.is_file() else _walk(base)
    return [
        (top if p == base else f"{top}/{p.relative_to(base).as_posix()}", p)
        for p in paths
        if not is_secret(p.name) and not is_sidecar(p)
    ]


def models_in_use(system: SystemConfig, root: Path) -> tuple[list[str], list[str]]:
    """Folders of the model versions that the paper sleeves and shadows name, and what went wrong."""
    paper = system.paper
    specs = [m.model_version for m in paper.model_shadows]
    problems = []
    configs = [s.strategy_config for s in paper.sleeves] + [s.strategy_config for s in paper.shadows]
    champion = root / paper.promotion.state_file
    try:
        if champion.exists() and (path := load_yaml(champion).get("strategy_config")):
            configs.append(Path(str(path)))
        for config in configs:
            version = load_run_config(root / config).params.get("model_version")
            specs += [str(version)] if version else []
        versions = {resolve_version(root / MODELS, spec) for spec in specs}
    except (OSError, ValueError) as exc:
        problems.append(f"the models in use can't be told: {type(exc).__name__}: {exc}")
        versions = set()
    return [f"{MODELS}/{v}" for v in sorted(versions)], problems


def collect(system: SystemConfig, root: Path, kind: Kind) -> tuple[dict[str, Path], list[str], list[str]]:
    """Name in the archive -> file, then what is not there, then problems."""
    cfg = system.backup
    entries = list(cfg.daily)
    problems: list[str] = []
    if kind == "full":
        models, problems = models_in_use(system, root)
        entries += [*cfg.weekly, *models]
    files: dict[str, Path] = {}
    absent: list[str] = []
    for entry in entries:
        found = files_of(root, entry)
        if not found:
            absent.append(entry)
        files.update(found)
    notes = files_of(Path(cfg.notes_mount), "", NOTES)
    if not notes:
        absent.append(NOTES)
    files.update(notes)
    if gone := sorted(set(cfg.required) & set(absent)):
        raise BackupError(f"nothing to back up at {', '.join(gone)}: no backup without it")
    return files, absent, problems


# ---------------------------------------------------------------- which ones stay
def kept(archives: Iterable[Archive], cfg: BackupConfig) -> set[Path]:
    """The newest backup of each of the last `keep_daily` days that have one, and the newest full one of the
    last weeks and months."""
    newest = sorted(archives, key=lambda a: a.at, reverse=True)
    full = [a for a in newest if a.kind == "full"]
    keep: set[Path] = set()
    for group, period, count in (
        (newest, "%Y-%m-%d", cfg.keep_daily),
        (full, "%G-%V", cfg.keep_weekly),
        (full, "%Y-%m", cfg.keep_monthly),
    ):
        first: dict[str, Path] = {}
        for a in group:
            first.setdefault(a.at.strftime(period), a.path)
        keep |= set(list(first.values())[:count])
    return keep


def tidy(folder: Path, cfg: BackupConfig, new: Path | None = None) -> tuple[list[str], list[str]]:
    """Delete this program's own old backups, never the `new` one. Returns the deleted names and problems."""
    archives = list_archives(folder)
    keep = kept(archives, cfg) | {new}
    deleted, problems = [], []
    for a in archives:
        if a.path in keep:
            continue
        try:
            a.path.unlink()
            deleted.append(a.path.name)
        except OSError as exc:
            problems.append(f"{a.path.name} can't be deleted: {type(exc).__name__}")
    return deleted, problems


# ---------------------------------------------------------------- one backup
def _measure(
    cfg: BackupConfig, archives: list[Archive], password: str, accept: bool
) -> tuple[LastBackup | None, list[str]]:
    """The last good backup, for its row counts: from the state file or, if that is lost, from the newest
    archive that can be read. Without either there would be no protection: stop, unless a person accepts."""
    try:
        last = load_last(cfg)
        why = "is missing"
    except BackupError:
        last, why = None, "is damaged"
    if last is not None or (not archives and why == "is missing"):
        return last, []
    problems = []
    for a in archives:
        try:
            m = read_archive(a.path, password)
            size = a.path.stat().st_size
        except (BackupError, OSError) as exc:
            problems.append(f"{a.path.name} can't be used: {exc}")
            continue
        problems.append(f"{cfg.state_file} {why}: the row counts were compared with {a.path.name}")
        return LastBackup(a.path.name, a.at, a.kind, size, m.databases), problems
    if not accept:
        raise BackupError(
            f"{cfg.state_file} {why}, and none of the {len(archives)} backups in the folder can be read, so "
            "nobody can tell if rows were lost. No backup was made and the old ones stay. Was the password "
            "changed, or are the files not on this computer? Checked and in order: "
            "`docker compose run --rm cli backup run --accept-lower-counts`"
        )
    return None, [*problems, f"{cfg.state_file} {why}: the row counts were compared with nothing"]


def _in_the_future(last: LastBackup | None, archives: list[Archive], now: datetime) -> list[str]:
    """A wrong clock would hide a missing backup from the age check and mix up which ones are old."""
    late, problems = now + CLOCK_SLACK, []
    if last is not None and last.at > late:
        problems.append(f"the last good backup is dated in the future ({last.name}): is the clock right?")
    if wrong := [a.path.name for a in archives if a.at > late]:
        problems.append(
            f"{len(wrong)} backups in the folder are dated in the future, first {wrong[-1]}: nothing old is "
            "deleted until these are gone. If the clock is right now, move them to another folder"
        )
    return problems


def _copy_databases(
    files: dict[str, Path], stage: Path, timeout: float
) -> tuple[dict[str, Counts], list[str]]:
    """Replace every database in `files` by a checked copy. The agent's may be missing: a problem to report,
    not a reason to have no backup."""
    counts: dict[str, Counts] = {}
    problems = []
    for number, (name, path) in enumerate(list(files.items())):
        try:
            if not is_database(path):
                continue
        except FileNotFoundError:
            continue  # gone since the folder was listed: `write_archive` notes it
        copy = stage / f"{number}.db"
        if name == AGENT_REGISTRY:
            try:
                copy_untrusted(path, copy, name, timeout)
            except (BackupError, OSError) as exc:
                problems.append(f"left out: {exc}")
                del files[name]
                continue
        else:
            counts[name] = copy_database(path, copy, name, timeout)
        files[name] = copy
    return counts, problems


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except FileNotFoundError:
        return 0


def _put_in_place(partial: Path, final: Path, sleep: Callable[[float], None]) -> None:
    if final.exists():
        raise BackupError(f"{final.name} exists already")
    for attempt in range(1, RENAME_TRIES + 1):
        try:
            partial.rename(final)
            return
        except PermissionError:
            if attempt == RENAME_TRIES:
                raise
            sleep(RENAME_WAIT_SECONDS)


def _choose_kind(archives: list[Archive], cfg: BackupConfig, timezone: str, now: datetime) -> Kind:
    today = now.astimezone(ZoneInfo(timezone)).strftime("%a").lower()
    recent = any(a.kind == "full" and timedelta(0) <= now - a.at < FULL_EVERY for a in archives)
    return "full" if today == cfg.weekend_day or not recent else "daily"


def _sweep(folder: Path, now: datetime) -> list[str]:
    """Delete the unfinished files that killed runs left behind; returns what went wrong."""
    stuck = []
    for a in list_archives(folder, PARTIAL):
        if now - a.at > STALE:
            try:
                a.path.unlink(missing_ok=True)
            except OSError as exc:
                stuck.append(f"{a.path.name} can't be deleted: {type(exc).__name__}")
    return stuck


def run_backup(
    system: SystemConfig,
    secrets: Secrets,
    *,
    root: Path = Path(),
    full: bool = False,
    accept_lower_counts: bool = False,
    environ: Mapping[str, str] | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    sleep: Callable[[float], None] = time.sleep,
    free_bytes: Callable[[Path], int] = lambda folder: shutil.disk_usage(folder).free,
) -> Report:
    """Make one backup and delete the old ones. Raises, and leaves the old ones alone, if it isn't good."""
    cfg, started = system.backup, now()
    if not in_container(environ):
        raise BackupError(
            "a backup reads the services' databases, so it runs in a container: "
            "`docker compose run --rm cli backup run`"
        )
    password, folder = password_of(secrets, cfg), Path(cfg.mount)
    if not folder.is_dir():
        raise BackupError(f"the backup folder {folder} is not there: is BACKUP_DIR right and the drive on?")
    stuck = _sweep(folder, started)  # first: they could take the space this backup needs
    before = list_archives(folder)
    last, doubts = _measure(cfg, before, password, accept_lower_counts)
    kind: Kind = "full" if full else _choose_kind(before, cfg, system.paper.timezone, started)
    files, absent, problems = collect(system, root, kind)
    problems += doubts + _in_the_future(last, before, started)
    if last is not None and not before:
        problems.append(f"the backup folder held none of the earlier backups (last: {last.name})")
    need = sum(map(_size, files.values())) + cfg.min_free_gb * GB
    if (free := free_bytes(folder)) < need:
        raise BackupError(f"too little space for a backup: {free / GB:.1f} GB free, {need / GB:.1f} needed")

    final = folder / archive_name(started, kind)
    partial = final.with_name(final.name + PARTIAL)
    manifest = Manifest(started.isoformat(), kind, not_included=absent)
    with tempfile.TemporaryDirectory(prefix="walkforward-backup-") as stage:
        manifest.databases, trouble = _copy_databases(files, Path(stage), cfg.database_timeout_seconds)
        problems += trouble
        lost = falls(last.databases if last else {}, manifest.databases)
        if lost and not accept_lower_counts:
            raise BackupError(
                "rows are missing since the last good backup, so none was made and the old ones stay: "
                f"{'; '.join(lost)}. If that is right (an older file was put back on purpose): "
                "`docker compose run --rm cli backup run --accept-lower-counts`"
            )
        try:
            write_archive(partial, password, files.items(), manifest)
            if read_archive(partial, password) != manifest:
                raise BackupError("the backup reads back differently than it was written")
            _put_in_place(partial, final, sleep)
        except BaseException:
            partial.unlink(missing_ok=True)
            raise
    report = Report(Archive(final, started, kind), final.stat().st_size, manifest, problems=problems)
    save_last(cfg, LastBackup(final.name, started, kind, report.size, manifest.databases))
    if not problems:  # with a problem open, no old backup goes
        report.deleted, report.problems = tidy(folder, cfg, final)
    report.problems = [*report.problems, *stuck]
    return report
