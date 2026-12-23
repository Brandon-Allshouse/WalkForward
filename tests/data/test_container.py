"""Databases shared with the containers: the private manifest copy and the refusals outside a container."""

from __future__ import annotations

import gc
import sqlite3
import tempfile
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from tests.data.mock_api import SECRETS, MockApi, config_for, make_context
from walkforward.data import container
from walkforward.data.bars import Feed, Timeframe
from walkforward.data.container import SharedFolderError, in_container, private_manifest, refuse_shared_folder
from walkforward.data.manifest import Manifest
from walkforward.data.service import open_data
from walkforward.monitoring.heartbeat import write_heartbeat

D1, D2 = date(2024, 1, 2), date(2024, 1, 5)


@pytest.fixture
def source(tmp_path: Path) -> Path:
    path = tmp_path / "data" / "manifest.sqlite"
    Manifest(path).add_coverage("sip/1Day", ["SPY"], D1, D2)
    return path


@pytest.fixture
def on_host(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(container.CONTAINER_VARIABLE, raising=False)  # the dev image sets it


def test_only_the_variable_counts(monkeypatch: pytest.MonkeyPatch) -> None:
    assert in_container({"WF_IN_CONTAINER": "1"})
    assert not in_container({"WF_IN_CONTAINER": "0"})
    assert not in_container({})
    monkeypatch.setenv("WF_IN_CONTAINER", "1")
    assert in_container()


def test_the_copy_is_separate_and_deleted(source: Path) -> None:
    before = source.read_bytes()
    manifest, drop = private_manifest(source)
    folder = manifest.path.parent
    assert manifest.path != source
    assert manifest.coverage("sip/1Day", "SPY") == [(D1, D2)]
    manifest.add_coverage("sip/1Day", ["QQQ"], D1, D2)
    assert source.read_bytes() == before
    drop()
    assert not folder.exists()
    drop()  # a second close is fine


def test_the_copy_goes_with_its_manifest(source: Path) -> None:
    manifest, _ = private_manifest(source)  # a script that never closes its context
    folder = manifest.path.parent
    del manifest
    gc.collect()
    assert not folder.exists()


def test_a_copy_during_a_write_is_tried_again(source: Path, tmp_path: Path) -> None:
    writer = sqlite3.connect(source, isolation_level=None)
    writer.execute("BEGIN IMMEDIATE")
    writer.execute("INSERT INTO coverage VALUES ('sip/1Day','QQQ','2024-01-02','2024-01-05')")
    waits: list[float] = []

    def sleep(seconds: float) -> None:
        waits.append(seconds)
        if len(waits) == 2:
            writer.execute("COMMIT")

    target = tmp_path / "copy.sqlite"
    container.copy_manifest(source, target, sleep=sleep)
    writer.close()
    assert waits == [container.COPY_WAIT_SECONDS] * 2
    assert Manifest(target).coverage("sip/1Day", "QQQ") == [(D1, D2)]


class RacingPath(type(Path())):  # type: ignore[misc]
    """The database's path; `during` runs right after its content was read."""

    during = staticmethod(lambda: None)

    def read_bytes(self) -> bytes:
        content: bytes = super().read_bytes()
        self.during()
        return content


@pytest.mark.parametrize("finished", [True, False])
def test_a_write_during_the_read_is_noticed(
    source: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, finished: bool
) -> None:
    journal = source.with_name(source.name + "-journal")

    def write() -> None:
        if finished:  # began and ended while we were reading: only the header tells
            Manifest(source).add_coverage("sip/1Day", ["QQQ"], D1, D2)
        else:
            journal.touch()

    monkeypatch.setattr(RacingPath, "during", staticmethod(write))
    assert not container._copy_once(RacingPath(source), tmp_path / "copy.sqlite")


@pytest.mark.parametrize("damage", ["page", "not a database"])
def test_a_damaged_copy_is_never_used(source: Path, tmp_path: Path, damage: str) -> None:
    content = bytearray(source.read_bytes())
    if damage == "page":
        content[4096:8192] = b"\xff" * 4096
    else:
        content[:16] = b"x" * 16
    source.write_bytes(content)
    waits: list[float] = []
    with pytest.raises(SharedFolderError, match="no consistent copy"):
        container.copy_manifest(source, tmp_path / "copy.sqlite", sleep=waits.append)
    assert len(waits) == container.COPY_ATTEMPTS - 1


def test_a_failed_copy_leaves_nothing(source: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(container, "COPY_WAIT_SECONDS", 0.0)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    source.with_name("manifest.sqlite-journal").touch()
    with pytest.raises(SharedFolderError, match=r"manifest\.sqlite-journal is left over"):
        private_manifest(source)
    assert list(tmp_path.glob("walkforward-manifest-*")) == []


def test_offline_contexts_never_open_the_shared_manifest(
    tmp_path: Path, on_host: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "data"
    online = make_context(root, MockApi())
    online.cache.ensure(["SPY"], date(2016, 1, 4), date(2016, 1, 29), Timeframe.DAY1, Feed.SIP)
    online.close()
    opened: list[str] = []
    connect = sqlite3.connect

    def spy(path: Path, *args: object, **kwargs: object) -> sqlite3.Connection:
        opened.append(str(path))
        return connect(path, *args, **kwargs)  # type: ignore[call-overload, no-any-return]

    monkeypatch.setattr(sqlite3, "connect", spy)
    ctx = make_context(root, MockApi(), offline=True)
    bars = ctx.cache.get_bars(["SPY"], date(2016, 1, 4), date(2016, 1, 29), offline=True)
    copy = ctx.manifest.path
    ctx.close()
    assert len(bars) == 19
    assert opened
    assert str(root / "manifest.sqlite") not in opened
    assert not copy.parent.exists()
    monkeypatch.setenv("WF_IN_CONTAINER", "1")  # there the locks work: the file itself
    inside = make_context(root, MockApi(), offline=True)
    assert inside.manifest.path == root / "manifest.sqlite"
    inside.close()


def test_an_offline_context_without_a_manifest_creates_none(tmp_path: Path, on_host: None) -> None:
    ctx = make_context(tmp_path / "data", MockApi(), offline=True)
    assert ctx.manifest.summary() == []
    ctx.close()
    assert not (tmp_path / "data").exists()


def test_online_is_refused_only_while_the_services_run(
    tmp_path: Path, on_host: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "data"
    now = datetime.now(UTC)
    refuse_shared_folder(root)  # one's own folder: no heartbeat beside it
    beat = tmp_path / "logs" / "heartbeat" / "collector.json"
    write_heartbeat(beat, now - timedelta(seconds=container.SERVICE_ALIVE_SECONDS + 60))
    refuse_shared_folder(root, now)  # stopped
    write_heartbeat(beat, now - timedelta(seconds=30))
    with pytest.raises(SharedFolderError, match=r"collector service is using .*heartbeat 30 s ago"):
        refuse_shared_folder(root, now)
    with pytest.raises(SharedFolderError, match="docker compose run --rm cli"):
        open_data(config_for(root), SECRETS)
    make_context(root, MockApi(), offline=True).close()  # reading a copy is always possible
    monkeypatch.setenv("WF_IN_CONTAINER", "1")
    make_context(root, MockApi()).close()
