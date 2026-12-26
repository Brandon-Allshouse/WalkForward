"""The record of the champion that the runner's start compares with."""

from __future__ import annotations

import logging
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from tests.live.test_scheduler import write_config
from walkforward.live import champion_seen
from walkforward.live.champion_seen import FILE, TITLE, Seen, check, read, seen_now, write
from walkforward.live.promotion import ChampionState

AT = datetime(2016, 6, 28, 13, 0, tzinfo=UTC)
OLD = Seen("bh", "configs/bh.yaml", "bh@111111111111", "2016-06-01", "2016-06-27T13:00:00+00:00")


class Warnings(list[tuple[str, str]]):
    def __call__(self, title: str, body: str) -> None:
        self.append((title, body))


@pytest.mark.parametrize(
    ("change", "what"),
    [
        ({"name": "x"}, "name"),
        ({"config": "configs/x.yaml"}, "config"),
        ({"version": "bh@222222222222"}, "version"),
        ({"name": "x", "config": "configs/x.yaml", "version": "x@3"}, "name, config, version"),
    ],
)
def test_each_difference_is_said_once(tmp_path: Path, change: dict[str, str], what: str) -> None:
    path, said = tmp_path / FILE, Warnings()
    write(path, OLD)
    new = replace(OLD, since="2016-06-28", at="2016-06-28T13:00:00+00:00", **change)
    check(path, new, "champion.yaml", said)
    check(path, new, "champion.yaml", said)  # a restart
    ((title, body),) = said
    assert title == TITLE
    assert body.startswith(f"Different: {what}.\n")
    for part in (
        OLD.line(),
        new.line(),
        OLD.at,
        "set by champion.yaml",
        "stopped nothing",
        "after a deployment",
    ):
        assert part in body
    assert read(path) == new


def test_the_same_champion_and_the_first_time_are_silent(tmp_path: Path) -> None:
    path, said = tmp_path / "live" / FILE, Warnings()
    check(path, OLD, "x", said)  # neither the file nor its folder exists
    later = replace(OLD, since="2016-06-02", at="later")
    check(path, later, "x", said)
    assert said == []
    assert read(path) == later
    assert [p.name for p in path.parent.iterdir()] == [FILE]  # no temporary file is left


@pytest.mark.parametrize("broken", ["", "{", "[]", "3", '{"name": "bh"}', '{"nome": 1}', "\x00"])
def test_a_damaged_record_is_replaced_with_a_log_line(
    tmp_path: Path, broken: str, caplog: pytest.LogCaptureFixture
) -> None:
    path, said = tmp_path / FILE, Warnings()
    path.write_text(broken, encoding="utf-8")
    with caplog.at_level(logging.WARNING, logger=champion_seen.__name__):
        check(path, OLD, "x", said)
    assert "is damaged" in caplog.text
    assert said == []
    assert read(path) == OLD


def test_wrong_types_and_wrong_bytes_are_damage_too(tmp_path: Path) -> None:
    path = tmp_path / FILE
    path.write_text('{"name": "a", "config": "b", "version": 3, "since": "d"}', encoding="utf-8")
    assert read(path) is None
    path.write_bytes(b"\xff\xfe\x00")
    assert read(path) is None


def test_a_record_in_use_is_neither_replaced_nor_taken_for_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path, new, said = tmp_path / FILE, replace(OLD, name="x"), Warnings()
    write(path, OLD)

    def in_use(*args: object, **kw: object) -> str:
        raise PermissionError("in use")

    with monkeypatch.context() as m:
        m.setattr(Path, "read_text", in_use)
        with pytest.raises(PermissionError):
            check(path, new, "x", said)
    assert (read(path), said) == (OLD, [])
    with monkeypatch.context() as m:
        m.setattr(Path, "replace", in_use)  # the new record can't take its place: the old one stays whole
        with pytest.raises(PermissionError):
            check(path, new, "x", said)
    assert read(path) == OLD
    check(path, new, "x", said)  # the next start says it again
    assert len(said) == 2


def test_a_crash_before_the_record_reports_again(tmp_path: Path) -> None:
    path, new, said = tmp_path / FILE, replace(OLD, name="x"), Warnings()
    write(path, OLD)

    def crash(title: str, body: str) -> None:
        said(title, body)
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        check(path, new, "x", crash)
    assert read(path) == OLD
    check(path, new, "x", said)
    assert len(said) == 2


def test_the_version_follows_the_config_file(tmp_path: Path) -> None:
    config = write_config(tmp_path)
    state = ChampionState("bh_shadow", config, date(2016, 6, 1))
    one = seen_now(state, AT)
    assert (one.name, one.config, one.since) == ("bh_shadow", config.as_posix(), "2016-06-01")
    assert one.version.startswith("bh@")
    config.write_text(config.read_text().replace("0.1", "0.2"))
    assert one.differs(seen_now(state, AT)) == ["version"]
