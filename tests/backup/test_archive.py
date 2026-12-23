"""The archive file: names, manifest, and everything that must not pass for a good one."""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import tarfile
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from tests.backup.conftest import PASSWORD
from walkforward.backup import archive
from walkforward.backup.archive import (
    MANIFEST,
    Manifest,
    archive_name,
    folder_sink,
    list_archives,
    parse_name,
    read_archive,
    safe_name,
    write_archive,
)
from walkforward.backup.crypt import BackupError, EncryptingWriter

AT = datetime(2026, 12, 23, 23, 15, tzinfo=UTC)


def manifest() -> Manifest:
    return Manifest(AT.isoformat(), "daily")


def test_names(tmp_path: Path) -> None:
    name = archive_name(AT, "full")
    assert name == "walkforward-20261223T231500Z-full.wfbackup"
    found = parse_name(tmp_path / name)
    assert found is not None
    assert (found.at, found.kind) == (AT, "full")
    others = ("notes.txt", f"{name}.tmp", f"copy of {name}", "walkforward-20261399T231500Z-full.wfbackup")
    for other in (*others, name, archive_name(datetime(2026, 12, 24, tzinfo=UTC), "daily")):
        (tmp_path / other).write_text("x")
    (tmp_path / archive_name(datetime(2020, 1, 1, tzinfo=UTC), "full")).mkdir()
    assert [a.kind for a in list_archives(tmp_path)] == ["daily", "full"]
    assert [a.path.name for a in list_archives(tmp_path, ".tmp")] == [f"{name}.tmp"]


def test_safe_names() -> None:
    assert safe_name("data/live/x.db")
    for bad in ("", "/etc/x", "../x", "a/../b", "C:/x", "a\\b", "a//b", "./a", "a\0"):
        assert not safe_name(bad), bad


def test_round_trip_with_sizes_and_times(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(archive, "IN_MEMORY", 1000)  # the big one is staged on disk
    contents = {"a/empty": b"", "a/big.bin": bytes(range(256)) * 9000, "b.txt": b"hello"}
    files = {}
    for i, (name, data) in enumerate(contents.items()):
        files[name] = tmp_path / f"src{i}"
        files[name].write_bytes(data)
    files["gone"] = tmp_path / "gone"
    m = manifest()
    path = tmp_path / "x.wfbackup"
    write_archive(path, PASSWORD, files.items(), m)
    assert m.not_included == ["gone"]
    assert m.files["b.txt"] == {"size": 5, "sha256": hashlib.sha256(b"hello").hexdigest()}
    assert m.total_bytes == 256 * 9000 + 5
    assert b"hello" not in path.read_bytes()
    assert b"b.txt" not in path.read_bytes()
    assert read_archive(path, PASSWORD) == m
    out = tmp_path / "out"
    assert read_archive(path, PASSWORD, folder_sink(out)) == m
    assert {n: (out / n).read_bytes() for n in contents} == contents
    assert int((out / "b.txt").stat().st_mtime) == int(files["b.txt"].stat().st_mtime)
    with pytest.raises(FileExistsError):  # never over an existing file
        read_archive(path, PASSWORD, folder_sink(out))
    with pytest.raises(FileExistsError):
        write_archive(path, PASSWORD, [], manifest())


@pytest.mark.parametrize("name", ["../x", MANIFEST])
def test_bad_names_are_not_written(tmp_path: Path, name: str) -> None:
    (tmp_path / "f").write_text("x")
    with pytest.raises(BackupError, match="can't store"):
        write_archive(tmp_path / "x", PASSWORD, [(name, tmp_path / "f")], manifest())
    with pytest.raises(BackupError, match="can't store"):
        write_archive(tmp_path / "y", PASSWORD, [("a", tmp_path / "f")] * 2, manifest())


def forged(path: Path, build: Callable[[tarfile.TarFile], None]) -> Path:
    with path.open("wb") as out, EncryptingWriter(out, PASSWORD) as enc:
        data = io.BytesIO()
        with tarfile.open(fileobj=data, mode="w") as tar:
            build(tar)
        enc.write(gzip.compress(data.getvalue()))
    return path


def put(tar: tarfile.TarFile, name: str, data: bytes, **kw: Any) -> None:
    info = tarfile.TarInfo(name)
    info.size = len(data)
    for key, value in kw.items():
        setattr(info, key, value)
    tar.addfile(info, io.BytesIO(data))


def manifest_of(files: dict[str, bytes], **kw: Any) -> bytes:
    sums = {n: {"size": len(d), "sha256": hashlib.sha256(d).hexdigest()} for n, d in files.items()}
    return json.dumps({"created_at": "t", "kind": "daily", "files": sums, **kw}).encode()


def test_archives_that_lie_are_refused(tmp_path: Path) -> None:
    def case(*entries: tuple[str, bytes], **kw: Any) -> Path:
        def build(tar: tarfile.TarFile) -> None:
            for name, data in entries:
                put(tar, name, data, **kw)

        return forged(tmp_path / "f", build)

    good = (MANIFEST, manifest_of({"a": b"1"}))
    assert read_archive(case(("a", b"1"), good), PASSWORD).kind == "daily"
    bad = {
        "doesn't belong": [
            case(("../a", b"1"), good).read_bytes(),
            case(("a", b"1"), ("a", b"1"), good).read_bytes(),
            case(good, ("a", b"1")).read_bytes(),
            case(("a", b""), good, type=tarfile.SYMTYPE, linkname="/etc").read_bytes(),
        ],
        "1 files differ from the manifest, first 'a'": [case(("a", b"2"), good).read_bytes(), case(good).read_bytes()],
        "first 'b'": [case(("a", b"1"), ("b", b"1"), good).read_bytes()],
        "no manifest": [
            case(("a", b"1")).read_bytes(),
            case(("a", b"1"), (MANIFEST, manifest_of({"a": b"1"}, format=2))).read_bytes(),
        ],
        "can't be read": [
            case(("a", b"1"), (MANIFEST, b"no json")).read_bytes(),
            case(("a", b"1"), (MANIFEST, b'{"other": 1}')).read_bytes(),
        ],
    }  # fmt: skip
    for why, blobs in bad.items():
        for blob in blobs:
            path = tmp_path / "bad"
            path.write_bytes(blob)
            with pytest.raises(BackupError, match=why):
                read_archive(path, PASSWORD)


def test_sealed_rubbish_is_refused(tmp_path: Path) -> None:
    with (tmp_path / "f").open("wb") as out, EncryptingWriter(out, PASSWORD) as enc:
        enc.write(b"not gzip")
    with pytest.raises(BackupError, match="can't be read"):
        read_archive(tmp_path / "f", PASSWORD)
