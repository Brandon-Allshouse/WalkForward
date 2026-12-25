"""Whole backups of a small project, and every way they must fail without harm."""

from __future__ import annotations

import errno
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from tests.backup.conftest import CONTAINER, MODEL, PASSWORD, SECRETS, SUNDAY, add_trials, write
from walkforward.backup import job
from walkforward.backup.archive import Archive, archive_name, list_archives, read_archive, write_archive
from walkforward.backup.crypt import BackupError
from walkforward.backup.job import Report, files_of, is_secret, kept, models_in_use, run_backup, tidy
from walkforward.backup.state import load_last
from walkforward.config import BackupConfig, SystemConfig

MONDAY = SUNDAY + timedelta(days=1)


def backup(system: SystemConfig, root: Path, at: datetime = SUNDAY, **kw: Any) -> Report:
    return run_backup(
        system, SECRETS, root=root, environ=CONTAINER, now=lambda: at, sleep=lambda s: None, **kw
    )


def test_a_full_backup(system: SystemConfig, project: Path, cloud: Path, tmp_path: Path) -> None:
    write(tmp_path / "notes" / "n1.md", "a note")
    report = backup(system, project)
    assert report.problems == []
    [path] = cloud.iterdir()
    assert path.name == "walkforward-20270103T231500Z-full.wfbackup"
    m = read_archive(path, PASSWORD)
    assert set(m.files) == {
        "experiments/registry.db", "experiments/agent/registry.db", "data/manifest.sqlite",
        "data/live/xs/oms.sqlite", "data/live/xs/strategy_state.pkl", "data/live/xs/equity.jsonl",
        "logs/alerts.log", "agent/AGENT.md", "data/reserve/assignment.parquet", "notes/n1.md",
        "data/actions/changes.jsonl",
        "experiments/runs/r1/config.json", f"experiments/models/{MODEL}/model.pkl",
    }  # fmt: skip
    assert m.databases["data/live/xs/oms.sqlite"]["orders"] == 2  # one of them only in the -wal file
    assert m.databases["experiments/registry.db"]["trials"] == 3
    assert "experiments/agent/registry.db" not in m.databases  # its rows may go: the merge has them
    assert "CLAUDE.md" in m.not_included
    assert "not included: CLAUDE.md, data/earnings" in report.line()
    assert "read back ok" in report.line()
    last = load_last(system.backup)
    assert last is not None
    assert (last.name, last.at, last.databases) == (path.name, SUNDAY, m.databases)


def test_weekdays_are_small_and_a_missed_week_is_made_up(
    system: SystemConfig, project: Path, cloud: Path
) -> None:
    assert backup(system, project, MONDAY).archive.kind == "full"  # the first one ever
    assert backup(system, project, MONDAY + timedelta(days=1)).archive.kind == "daily"
    assert "experiments/runs/r1/config.json" not in read_archive(list_archives(cloud)[0].path, PASSWORD).files
    assert backup(system, project, MONDAY + timedelta(days=2), full=True).archive.kind == "full"
    assert backup(system, project, MONDAY + timedelta(days=10)).archive.kind == "full"


def test_refusals_before_anything_is_written(system: SystemConfig, project: Path, cloud: Path) -> None:
    with pytest.raises(BackupError, match="runs in a container"):
        run_backup(system, SECRETS, root=project, environ={})
    with pytest.raises(BackupError, match="too little space"):
        backup(system, project, free_bytes=lambda folder: 10)
    (project / "data/manifest.sqlite").unlink()
    with pytest.raises(BackupError, match=r"nothing to back up at data/manifest\.sqlite"):
        backup(system, project)
    assert list(cloud.iterdir()) == []
    cloud.rmdir()
    with pytest.raises(BackupError, match="is not there: is BACKUP_DIR right"):
        backup(system, project)
    assert load_last(system.backup) is None


def test_missing_rows_stop_the_backup_until_a_person_accepts(
    system: SystemConfig, project: Path, cloud: Path
) -> None:
    backup(system, project)
    registry = project / "experiments/registry.db"
    add_trials(registry, 2)
    backup(system, project, MONDAY)
    with closing(sqlite3.connect(registry)) as con, con:
        con.execute("DELETE FROM trials WHERE id > 3")
    with pytest.raises(BackupError, match=r"registry\.db: trials fell from 5 to 3\. If that is right"):
        backup(system, project, MONDAY + timedelta(days=1))
    assert len(list(cloud.iterdir())) == 2
    backup(system, project, MONDAY + timedelta(days=1), accept_lower_counts=True)
    backup(system, project, MONDAY + timedelta(days=2))  # the accepted counts are the new measure


def test_a_full_disk_leaves_nothing_behind(
    system: SystemConfig, project: Path, cloud: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    backup(system, project)

    def full_disk(path: Path, *args: object) -> None:
        path.write_bytes(b"half")
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(job, "write_archive", full_disk)
    with pytest.raises(OSError, match="No space left"):
        backup(system, project, MONDAY)
    assert [a.at for a in list_archives(cloud)] == [SUNDAY]
    assert len(list(cloud.iterdir())) == 1
    last = load_last(system.backup)
    assert last is not None
    assert last.at == SUNDAY


def test_a_backup_that_reads_back_wrong_is_thrown_away(
    system: SystemConfig, project: Path, cloud: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    good = write_archive

    def flips_a_bit(path: Path, *args: Any) -> None:
        good(path, *args)
        data = bytearray(path.read_bytes())
        data[-1] ^= 1
        path.write_bytes(data)

    monkeypatch.setattr(job, "write_archive", flips_a_bit)
    with pytest.raises(BackupError, match="damaged"):
        backup(system, project)
    monkeypatch.setattr(job, "write_archive", good)
    monkeypatch.setattr(job, "read_archive", lambda *a: None)
    with pytest.raises(BackupError, match="reads back differently"):
        backup(system, project)
    assert list(cloud.iterdir()) == []


def test_a_held_file_is_renamed_later(
    system: SystemConfig, project: Path, cloud: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tries: list[Path] = []
    rename = Path.rename

    def held(self: Path, target: Path) -> Path:
        tries.append(self)
        if len(tries) < 3:
            raise PermissionError("in use")
        return rename(self, target)

    monkeypatch.setattr(Path, "rename", held)
    backup(system, project)
    assert len(tries) == 3
    with pytest.raises(BackupError, match="exists already"):
        backup(system, project)
    tries.clear()
    monkeypatch.setattr(job, "RENAME_TRIES", 1)
    with pytest.raises(PermissionError):
        backup(system, project, MONDAY)
    assert len(list(cloud.iterdir())) == 1


def test_the_agents_registry_cannot_stop_the_backup(system: SystemConfig, project: Path, cloud: Path) -> None:
    for day in range(9):
        backup(system, project, SUNDAY + timedelta(days=day))
    before = len(list(cloud.iterdir()))
    with closing(sqlite3.connect(project / "experiments/agent/registry.db")) as con, con:
        con.execute("CREATE VIEW trap AS SELECT 1")
    report = backup(system, project, SUNDAY + timedelta(days=9))
    [problem] = report.problems
    assert "left out: experiments/agent/registry.db can't be copied" in problem
    assert "experiments/agent/registry.db" not in report.manifest.files
    assert report.deleted == []  # nothing old goes while something is wrong
    assert len(list(cloud.iterdir())) == before + 1


def test_an_emptied_folder_and_missing_models_are_problems(
    system: SystemConfig, project: Path, cloud: Path, tmp_path: Path
) -> None:
    backup(system, project)
    for p in cloud.iterdir():
        p.unlink()
    [problem] = backup(system, project, MONDAY).problems
    assert "held none of the earlier backups" in problem
    champion = project / "champion.yaml"
    champion.write_text("strategy_config: nowhere.yaml\n")
    promotion = system.paper.promotion.model_copy(update={"state_file": champion})
    broken = system.model_copy(update={"paper": system.paper.model_copy(update={"promotion": promotion})})
    [problem] = backup(broken, project, MONDAY + timedelta(days=1), full=True).problems
    assert "the models in use can't be told: FileNotFoundError" in problem


def test_models_named_by_a_strategy(system: SystemConfig, project: Path) -> None:
    write(
        project / "live.yaml",
        f"name: m\nstrategy: live_model\nsymbols: core\ntimeframe: 15Min\nstart: 2026-01-01\nend: 2026-02-01\n"
        f"params: {{model_version: {MODEL}}}\n",
    )
    write(project / "champion.yaml", "strategy_config: live.yaml\n")
    promotion = system.paper.promotion.model_copy(update={"state_file": Path("champion.yaml")})
    paper = system.paper.model_copy(update={"promotion": promotion, "model_shadows": []})
    found = models_in_use(system.model_copy(update={"paper": paper}), project)
    assert found == ([f"experiments/models/{MODEL}"], [])


def test_the_models_of_the_reading_in_2028_are_backed_up(system: SystemConfig, project: Path) -> None:
    """No shadow names them any more, so the weekly list must (journal 2026-12-25-model-shadows-second-reading)."""
    models = [f"experiments/models/{v}/model.pkl" for v in (MODEL, "ridge_30m_lean-20261221-012334-2b7b429c")]
    for name in models:
        write(project / name, b"model")
    idle = system.model_copy(update={"paper": system.paper.model_copy(update={"model_shadows": []})})
    assert models_in_use(idle, project) == ([], [])
    files, absent, problems = job.collect(idle, project, "full")
    assert set(models) <= set(files)
    assert problems == []
    assert not [a for a in absent if "models" in a]
    assert not set(models) & set(job.collect(idle, project, "daily")[0])


def test_files_that_come_and_go(system: SystemConfig, project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    listed = job.collect

    def with_a_ghost(*args: Any) -> Any:
        files, absent, problems = listed(*args)
        return {**files, "logs/ghost.txt": project / "logs/ghost.txt"}, absent, problems

    monkeypatch.setattr(job, "collect", with_a_ghost)
    assert "logs/ghost.txt" in backup(system, project).manifest.not_included


def test_an_unreadable_folder_is_an_error(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def walk(base: Path, onerror: Any) -> list[Any]:
        onerror(FileNotFoundError("fine"))
        onerror(PermissionError("not fine"))
        return []

    monkeypatch.setattr("os.walk", walk)
    with pytest.raises(PermissionError, match="not fine"):
        files_of(project, "logs")


def test_links_and_secrets_stay_out(project: Path) -> None:
    for name in (".env", ".env.live", "live_approval.yaml", "x.PEM", "x.key", ".credentials.json"):
        assert is_secret(name)
    assert not is_secret("environment.md")
    try:
        (project / "link").symlink_to(project / "logs", target_is_directory=True)
    except OSError:
        pytest.skip("this Windows user may not make links")
    assert files_of(project, "link") == []


def made(day: datetime, kind: Any) -> Archive:
    return Archive(Path(archive_name(day, kind)), day, kind)


def test_which_backups_stay() -> None:
    cfg = BackupConfig()
    # 400 days, ending on Wednesday 2027-02-03: weekdays daily, Sundays full, nothing on Saturday
    end = datetime(2027, 2, 3, 23, 15, tzinfo=UTC)
    days = [end - timedelta(days=i) for i in range(400)]
    archives = [made(d, "full" if d.weekday() == 6 else "daily") for d in days if d.weekday() != 5]
    archives.append(made(end - timedelta(hours=2), "daily"))  # a second one that day
    names = {(p.name[12:20], "full" in p.name) for p in kept(archives, cfg)}
    seven_days = ["20270203", "20270202", "20270201", "20270131", "20270129", "20270128", "20270127"]
    weeks = ["20270131", "20270124", "20270117", "20270110"]
    months = [
        "20270131", "20261227", "20261129", "20261025", "20260927", "20260830",
        "20260726", "20260628", "20260531", "20260426", "20260329", "20260222",
    ]  # fmt: skip
    assert names == {(d, d in weeks + months) for d in seven_days + weeks + months}


def test_only_our_own_old_files_go(cloud: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = BackupConfig()
    start = datetime(2027, 1, 4, 23, 15, tzinfo=UTC)
    ours = [archive_name(start + timedelta(days=i), "daily") for i in range(9)]
    for name in [*ours, "holiday.jpg", "walkforward-old.wfbackup", f"{ours[0]} (1)"]:
        (cloud / name).write_text("x")
    deleted, problems = tidy(cloud, cfg)
    assert (sorted(deleted), problems) == (ours[:2], [])
    assert {p.name for p in cloud.iterdir()} == {
        *ours[2:], "holiday.jpg", "walkforward-old.wfbackup", f"{ours[0]} (1)",
    }  # fmt: skip
    (cloud / ours[0]).write_text("x")

    def held(self: Path, missing_ok: bool = False) -> None:
        raise PermissionError("in use")

    monkeypatch.setattr(Path, "unlink", held)
    assert tidy(cloud, cfg) == ([], [f"{ours[0]} can't be deleted: PermissionError"])


def test_a_crashed_runs_rest_is_removed_after_a_day(system: SystemConfig, project: Path, cloud: Path) -> None:
    old = cloud / f"{archive_name(SUNDAY - timedelta(days=2), 'daily')}.tmp"
    fresh = cloud / f"{archive_name(SUNDAY - timedelta(hours=1), 'daily')}.tmp"
    for p in (old, fresh):
        p.write_text("x")
    backup(system, project)
    assert not old.exists()
    assert fresh.exists()


def test_the_password_is_in_no_message_or_file(
    system: SystemConfig, project: Path, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    report = backup(system, project)
    assert PASSWORD not in report.line() + repr(report) + caplog.text
    for path in tmp_path.rglob("*"):
        if path.is_file():
            assert PASSWORD.encode() not in path.read_bytes()


def empty_trials(project: Path) -> None:
    with closing(sqlite3.connect(project / "experiments/registry.db")) as con, con:
        con.execute("DELETE FROM trials")


@pytest.mark.parametrize("state", ["gone", "damaged"])
def test_without_the_state_file_the_newest_archive_is_the_measure(
    system: SystemConfig, project: Path, cloud: Path, state: str
) -> None:
    """The review's case: good backups, the state lost, the trials emptied; the good ones must stay."""
    for day in range(10):
        backup(system, project, SUNDAY + timedelta(days=day))
    good = {p.name for p in cloud.iterdir()}
    path = Path(system.backup.state_file)
    empty_trials(project)
    for day in range(10, 24):
        path.unlink() if state == "gone" else path.write_text("{")
        with pytest.raises(BackupError, match="trials fell from 3 to 0"):
            backup(system, project, SUNDAY + timedelta(days=day))
        path.write_text("{")
    assert {p.name for p in cloud.iterdir()} == good


def test_a_lost_state_is_rebuilt_and_reported_once(system: SystemConfig, project: Path, cloud: Path) -> None:
    backup(system, project)
    backup(system, project, MONDAY)
    newest = list_archives(cloud)[0].path
    newest.write_bytes(newest.read_bytes()[:-20])  # that one is damaged: the one before it counts
    Path(system.backup.state_file).unlink()
    report = backup(system, project, MONDAY + timedelta(days=1))
    assert any(f"{newest.name} can't be used" in p for p in report.problems)
    assert any("20270103T231500Z-full" in p and "row counts" in p for p in report.problems)
    assert report.deleted == []
    assert backup(system, project, MONDAY + timedelta(days=2)).problems == []


def test_no_state_and_no_readable_archive_stops(system: SystemConfig, project: Path, cloud: Path) -> None:
    backup(system, project)
    [path] = cloud.iterdir()
    path.write_bytes(b"x" * 1000)
    Path(system.backup.state_file).unlink()
    with pytest.raises(BackupError, match="none of the 1 backups in the folder can be read"):
        backup(system, project, MONDAY)
    assert list(cloud.iterdir()) == [path]
    report = backup(system, project, MONDAY, accept_lower_counts=True)  # a person knows why
    assert report.archive.path.exists()
    assert path.exists()


def test_dates_in_the_future_are_reported_and_nothing_goes(
    system: SystemConfig, project: Path, cloud: Path
) -> None:
    for day in range(30, 40):  # the clock was a month ahead
        backup(system, project, SUNDAY + timedelta(days=day))
    before = {p.name for p in cloud.iterdir()}
    report = backup(system, project, MONDAY)
    assert any("the last good backup is dated in the future" in p for p in report.problems)
    assert any("backups in the folder are dated in the future" in p for p in report.problems)
    assert report.archive.path.exists()
    assert report.archive.kind == "full"  # a future one doesn't count as this week's
    assert before < {p.name for p in cloud.iterdir()}


def test_the_new_archive_is_never_deleted(cloud: Path) -> None:
    future = [archive_name(MONDAY + timedelta(days=i), "daily") for i in range(1, 9)]
    new = archive_name(SUNDAY, "daily")
    for name in [*future, new]:
        (cloud / name).write_text("x")
    deleted, _ = tidy(cloud, BackupConfig(), cloud / new)
    assert deleted == [future[0]]
    assert (cloud / new).exists()


def test_killed_runs_are_swept_before_the_space_is_measured(
    system: SystemConfig, project: Path, cloud: Path
) -> None:
    rest = cloud / f"{archive_name(SUNDAY - timedelta(days=2), 'full')}.tmp"
    others = [cloud / n for n in ("holiday.tmp", "walkforward-old.wfbackup.tmp", f"copy {rest.name}")]
    for p in (rest, *others):
        p.write_bytes(b"x")
    report = backup(system, project, free_bytes=lambda folder: 0 if rest.exists() else 10**12)
    assert report.problems == []
    assert all(p.exists() for p in others)


def test_a_rest_that_cannot_be_deleted_is_a_problem_only(
    system: SystemConfig, project: Path, cloud: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rest = cloud / f"{archive_name(SUNDAY - timedelta(days=2), 'full')}.tmp"
    rest.write_bytes(b"x")
    unlink = Path.unlink

    def held(self: Path, missing_ok: bool = False) -> None:
        if self == rest:
            raise PermissionError("in use")
        unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", held)
    [problem] = backup(system, project).problems
    assert problem == f"{rest.name} can't be deleted: PermissionError"
