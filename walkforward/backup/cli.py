"""`wf backup run | list | verify | restore` (SPEC §12.6; step by step in docs/runbook.md)."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

import typer

from walkforward.backup.archive import Archive, list_archives, parse_name, read_archive
from walkforward.backup.crypt import BackupError
from walkforward.backup.job import kept, run_backup
from walkforward.backup.restore import NEXT_STEPS, restore
from walkforward.backup.state import switched_on, too_old
from walkforward.config import SystemConfig, load_system_config
from walkforward.secrets import load_secrets

backup_app = typer.Typer(help="Encrypted backups to a folder of your choice.", no_args_is_help=True)

LATEST = "latest"
FolderOpt = Annotated[
    Path | None, typer.Option(help="Where the backups are (default: the folder set in .env).")
]
AskOpt = Annotated[bool, typer.Option("--ask", help="Type the password instead of using the one in .env.")]
NameArg = Annotated[str, typer.Argument(help="A backup's file name, or `latest`.")]


def _now() -> datetime:
    return datetime.now(UTC)


@contextmanager
def _errors() -> Iterator[None]:
    try:
        yield
    except (BackupError, OSError) as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(1) from exc


def _folder(system: SystemConfig, folder: Path | None) -> Path:
    path = folder or Path(system.backup.mount)
    if not path.is_dir():
        raise BackupError(f"the backup folder {path} is not there")
    return path


def _find(folder: Path, name: str) -> Archive:
    archives = list_archives(folder)
    if name != LATEST:
        archives = [a for a in archives if a.path.name == name]
    if not archives:
        raise BackupError(f"no backup {name!r} in {folder}")
    return archives[0]


def _password(ask: bool) -> str:
    """The one in `.env`, or typed in. An existing archive decides if it is right, so no strength check."""
    known = None if ask else load_secrets().get("backup_password")
    return known or str(typer.prompt("Backup password", hide_input=True))


@backup_app.command("run")
def run(
    full: Annotated[bool, typer.Option("--full", help="Include the weekly set.")] = False,
    accept_lower_counts: Annotated[
        bool,
        typer.Option("--accept-lower-counts", help="Rows are missing on purpose (an older file is back)."),
    ] = False,
) -> None:
    """Make a backup now and read it back. Only in a container."""
    system, secrets = load_system_config(cost_table=False), load_secrets()
    if not switched_on(secrets):
        typer.echo("backups are off: set BACKUP_DIR and BACKUP_PASSWORD in .env (docs/runbook.md)")
        raise typer.Exit(1)
    with _errors():
        report = run_backup(system, secrets, full=full, accept_lower_counts=accept_lower_counts, now=_now)
    typer.echo(report.line())
    for problem in report.problems:
        typer.echo(f"problem: {problem}", err=True)
    if report.problems:
        raise typer.Exit(1)


@backup_app.command("list")
def list_cmd(folder: FolderOpt = None) -> None:
    """The backups in the folder, newest first, and if the newest good one is recent enough."""
    system = load_system_config(cost_table=False)
    if folder is None and not switched_on(load_secrets()):
        typer.echo("backups are off: set BACKUP_DIR and BACKUP_PASSWORD in .env (docs/runbook.md)")
        return
    with _errors():
        where = _folder(system, folder)
        archives = list_archives(where)
        keep = kept(archives, system.backup)
        for a in archives:
            size = a.path.stat().st_size / 1e6
            note = "" if a.path in keep else "  (goes with the next backup)"
            typer.echo(f"{a.path.name}  {a.at.astimezone():%a %Y-%m-%d %H:%M}  {size:,.0f} MB{note}")
        typer.echo(f"{len(archives)} backups")
        if folder is None:
            typer.echo(too_old(system, _now()) or "the newest good backup is recent enough")


@backup_app.command("verify")
def verify(name: NameArg = LATEST, folder: FolderOpt = None, ask: AskOpt = False) -> None:
    """Decrypt a backup completely and compare every file with its checksum; writes nothing."""
    with _errors():
        archive = _find(_folder(load_system_config(cost_table=False), folder), name)
        manifest = read_archive(archive.path, _password(ask))
    typer.echo(
        f"{archive.path.name}: ok, {len(manifest.files):,} files, {manifest.total_bytes / 1e6:,.0f} MB, "
        f"{len(manifest.databases)} databases"
    )
    if manifest.not_included:
        typer.echo(f"not included: {', '.join(sorted(manifest.not_included))}")


@backup_app.command("restore")
def restore_cmd(
    name: NameArg,
    to: Annotated[Path, typer.Option("--to", help="An empty folder outside the project.")],
    folder: FolderOpt = None,
    ask: AskOpt = False,
) -> None:
    """Unpack a backup into an empty folder and print what to do next. Never touches live data."""
    with _errors():
        system = load_system_config(cost_table=False)
        # the file itself, or its name in the backup folder
        archive = parse_name(Path(name)) if Path(name).is_file() else None
        archive = archive or _find(_folder(system, folder), name)
        manifest, lines = restore(archive, _password(ask), to, now=_now)
    typer.echo(f"{archive.path.name}: {len(manifest.files):,} files written to {to}, all checked")
    for line in lines:
        typer.echo(line)
    typer.echo(NEXT_STEPS)
