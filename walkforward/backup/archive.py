"""One backup = one file: tar, gzip, encrypted (`crypt.py`), its last entry a manifest of SHA-256 sums.

Everything is streamed. Reading checks each file against the manifest, and that nothing is missing, extra,
twice or outside the folder it belongs in.
"""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import os
import re
import tarfile
import tempfile
import zlib
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath
from typing import IO, BinaryIO, Literal, cast

from walkforward.backup.crypt import BackupError, DecryptingReader, EncryptingWriter
from walkforward.backup.databases import Counts

MANIFEST = "MANIFEST.json"
FORMAT = 1
BLOCK = 1024 * 1024
IN_MEMORY = 32 * BLOCK  # larger files are staged on disk
MAX_MANIFEST_BYTES = 200 * BLOCK

Kind = Literal["daily", "full"]
_NAME = re.compile(r"walkforward-(\d{8}T\d{6}Z)-(daily|full)\.wfbackup")
_STAMP = "%Y%m%dT%H%M%SZ"
PARTIAL = ".tmp"  # OneDrive leaves files with this ending alone
STALE = timedelta(hours=12)  # no backup runs this long: what is left of an older one is rubbish


@dataclass(frozen=True)
class Archive:
    """A backup file, known by its name alone."""

    path: Path
    at: datetime
    kind: Kind


def archive_name(at: datetime, kind: Kind) -> str:
    return f"walkforward-{at.astimezone(UTC).strftime(_STAMP)}-{kind}.wfbackup"


def parse_name(path: Path, ending: str = "") -> Archive | None:
    """The archive that `path` names, or None: only names that this program writes count."""
    m = _NAME.fullmatch(path.name.removesuffix(ending)) if path.name.endswith(ending) else None
    if m is None:
        return None
    try:
        at = datetime.strptime(m.group(1), _STAMP).replace(tzinfo=UTC)
    except ValueError:
        return None
    return Archive(path, at, cast(Kind, m.group(2)))


def list_archives(folder: Path, ending: str = "") -> list[Archive]:
    """The backups in `folder`, newest first; everything else in it is ignored."""
    found = (parse_name(p, ending) for p in folder.iterdir() if p.is_file() and not p.is_symlink())
    return sorted((a for a in found if a is not None), key=lambda a: a.at, reverse=True)


@dataclass
class Manifest:
    created_at: str
    kind: str
    files: dict[str, dict[str, int | str]] = field(default_factory=dict)  # path -> size, sha256
    databases: dict[str, Counts] = field(default_factory=dict)
    not_included: list[str] = field(default_factory=list)  # wanted, but not there
    format: int = FORMAT

    @property
    def total_bytes(self) -> int:
        return sum(int(f["size"]) for f in self.files.values())


def safe_name(name: str) -> bool:
    """A plain relative path that stays inside its folder on Windows and Linux alike."""
    parts = name.split("/")
    return not any(p in ("", ".", "..") for p in parts) and not any(c in name for c in "\\:\0")


# ---------------------------------------------------------------- write
def _add(tar: tarfile.TarFile, name: str, source: IO[bytes], mtime: float) -> dict[str, int | str]:
    """Stage the file first: a log may grow while it is read, and tar needs the size in front."""
    digest, size = hashlib.sha256(), 0
    with tempfile.SpooledTemporaryFile(max_size=IN_MEMORY) as stage:
        while block := source.read(BLOCK):
            digest.update(block)
            size += len(block)
            stage.write(block)
        stage.seek(0)
        info = tarfile.TarInfo(name)
        info.size, info.mtime = size, int(mtime)
        tar.addfile(info, cast(IO[bytes], stage))
    return {"size": size, "sha256": digest.hexdigest()}


def write_archive(
    path: Path,
    password: str,
    files: Iterable[tuple[str, Path]],
    manifest: Manifest,
) -> None:
    """Write `files` (name in the archive, source) to the new file `path` and complete `manifest`."""
    with (
        path.open("xb") as out,
        EncryptingWriter(out, password) as sealed,
        gzip.GzipFile(fileobj=cast(IO[bytes], sealed), mode="wb", compresslevel=6, mtime=0) as packed,
        tarfile.open(fileobj=packed, mode="w|", format=tarfile.PAX_FORMAT) as tar,
    ):
        for name, source in files:
            if not safe_name(name) or name == MANIFEST or name in manifest.files:
                raise BackupError(f"can't store a file under the name {name!r}")
            try:
                fh = source.open("rb")
            except FileNotFoundError:  # replaced or tidied up since the folder was listed
                manifest.not_included.append(name)
                continue
            with fh:
                manifest.files[name] = _add(tar, name, fh, os.fstat(fh.fileno()).st_mtime)
        text = json.dumps(asdict(manifest), sort_keys=True).encode()
        _add(tar, MANIFEST, io.BytesIO(text), datetime.fromisoformat(manifest.created_at).timestamp())
    with path.open("rb+") as done:
        os.fsync(done.fileno())


# ---------------------------------------------------------------- read
Sink = Callable[[str, float], BinaryIO]  # (name, mtime) -> an open file for the content


def _read_member(source: IO[bytes], out: BinaryIO | None) -> dict[str, int | str]:
    digest, size = hashlib.sha256(), 0
    while block := source.read(BLOCK):
        digest.update(block)
        size += len(block)
        if out is not None:
            out.write(block)
    return {"size": size, "sha256": digest.hexdigest()}


def _read_all(tar: tarfile.TarFile, sink: Sink | None) -> Manifest:
    seen: dict[str, dict[str, int | str]] = {}
    manifest: Manifest | None = None
    for member in tar:
        name = member.name
        source = tar.extractfile(member) if member.isreg() else None
        if source is None or manifest is not None or name in seen or not safe_name(name):
            raise BackupError(f"the archive holds an entry that doesn't belong there: {name!r}")
        if name == MANIFEST:
            manifest = Manifest(**json.loads(source.read(MAX_MANIFEST_BYTES)))
            continue
        if sink is None:
            seen[name] = _read_member(source, None)
        else:
            with sink(name, member.mtime) as out:
                seen[name] = _read_member(source, out)
    if manifest is None or manifest.format != FORMAT:
        raise BackupError("the archive has no manifest that this version can read")
    if seen != manifest.files:
        wrong = sorted(n for n in seen.keys() | manifest.files.keys() if seen.get(n) != manifest.files.get(n))
        raise BackupError(f"{len(wrong)} files differ from the manifest, first {wrong[0]!r}")
    return manifest


def read_archive(path: Path, password: str, sink: Sink | None = None) -> Manifest:
    """Read the whole archive and check every seal and sum; with `sink`, also write the files."""
    try:
        with (
            path.open("rb") as raw,
            DecryptingReader(raw, password) as sealed,
            gzip.GzipFile(fileobj=cast(IO[bytes], io.BufferedReader(sealed, BLOCK)), mode="rb") as packed,
        ):
            with tarfile.open(fileobj=packed, mode="r|") as tar:
                manifest = _read_all(tar, sink)
            while packed.read(BLOCK):  # to the very end: only the last seal proves that nothing is cut off
                pass
            return manifest
    except (tarfile.TarError, EOFError, zlib.error, gzip.BadGzipFile, TypeError, ValueError) as exc:
        raise BackupError(f"the archive can't be read: {type(exc).__name__}") from exc


def folder_sink(target: Path) -> Sink:
    """Writes the files below `target`; refuses to replace anything."""

    def sink(name: str, mtime: float) -> BinaryIO:
        path = target.joinpath(*PurePosixPath(name).parts)
        path.parent.mkdir(parents=True, exist_ok=True)
        return _Dated(path, mtime)

    return sink


class _Dated(io.FileIO):
    """A new file that gets its old change time when it is closed (some caches look at it)."""

    def __init__(self, path: Path, mtime: float) -> None:
        super().__init__(path, "xb")
        self._path, self._mtime = path, mtime

    def close(self) -> None:
        if not self.closed:
            super().close()
            os.utime(self._path, (self._mtime, self._mtime))
