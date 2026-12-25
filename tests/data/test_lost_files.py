"""Files that the manifest lists but that are gone: refused, never forgotten without a person."""

from __future__ import annotations

import shutil
import sqlite3
import time
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest
from typer.testing import CliRunner

from tests.data.mock_api import MockApi, config_for, make_context
from walkforward.cli import app
from walkforward.config import RunConfig, SystemConfig
from walkforward.data import cli as data_cli
from walkforward.data import service
from walkforward.data.bars import Feed, Timeframe
from walkforward.data.container import CONTAINER_VARIABLE
from walkforward.data.corporate_actions import ActionStore
from walkforward.data.lost_files import LostFilesError, forget_lost, refuse_lost
from walkforward.data.manifest import Manifest, no_bar_name
from walkforward.data.service import DataContext
from walkforward.live.inputs import CacheData

START, END = date(2016, 1, 1), date(2016, 1, 29)
NOW = datetime(2026, 12, 25, 18, 30, tzinfo=UTC)
WHAT = (["SPY", "QQQ"], START, END, Timeframe.DAY1, Feed.SIP)
SPLIT = {
    "id": "x", "symbol": "SPY", "ex_date": "2016-01-13", "process_date": "2016-01-13",
    "old_rate": 1, "new_rate": 2,
}  # fmt: skip


@pytest.fixture
def waits(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """The pauses between two looks, without waiting."""
    out: list[float] = []
    monkeypatch.setattr(time, "sleep", out.append)
    return out


@pytest.fixture
def api() -> MockApi:
    out = MockApi()
    out.actions = {"forward_splits": [SPLIT]}
    return out


@pytest.fixture
def root(tmp_path: Path, api: MockApi, monkeypatch: pytest.MonkeyPatch, waits: list[float]) -> Path:
    """A filled cache, seen from inside a container: every context uses the one shared manifest."""
    monkeypatch.setenv(CONTAINER_VARIABLE, "1")
    folder = tmp_path / "data"
    ctx = make_context(folder, api)
    service.fetch(ctx, *WHAT)
    ctx.manifest.add_coverage(no_bar_name("sip/1Day"), ["SPY"], END, END)
    ctx.manifest.add_coverage("iex/1Min", ["SPY"], START, END)  # asked, no bars: there never was a file
    ctx.close()
    return folder


def dump(path: Path) -> list[str]:
    con = sqlite3.connect(path)
    try:
        return list(con.iterdump())
    finally:
        con.close()


@pytest.mark.parametrize("offline", [True, False])
def test_an_open_refuses_and_leaves_the_shared_manifest_alone(
    root: Path, api: MockApi, waits: list[float], offline: bool
) -> None:
    make_context(root, api, offline=offline).close()  # nothing is lost: no wait
    assert waits == []
    before = dump(root / "manifest.sqlite")
    shutil.rmtree(root / "bars")
    (root / "bars" / "sip" / "1Day").mkdir(parents=True)  # an empty folder is a lost one too
    with pytest.raises(LostFilesError, match=r"^sip/1Day: .*forget-lost"):
        make_context(root, api, offline=offline)
    dc = config_for(root).data
    assert waits == [dc.lost_files_look_seconds] * dc.lost_files_looks == [2.0] * 5  # ten seconds
    assert dump(root / "manifest.sqlite") == before


def test_empty_symbol_folders_are_no_files(root: Path, api: MockApi) -> None:
    folders = sorted((root / "bars" / "sip" / "1Day").iterdir())
    for file in (root / "bars").rglob("*.parquet"):
        file.unlink()
    (folders[0] / "all.tmp").write_bytes(b"")  # a write that was cut off
    assert len(folders) == 2
    with pytest.raises(LostFilesError, match=r"^sip/1Day: "):
        make_context(root, api)


def test_files_that_come_back_in_time_change_nothing(
    root: Path, api: MockApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = dump(root / "manifest.sqlite")
    (root / "bars").rename(root / "away")
    looks: list[float] = []

    def back_at_the_third(seconds: float) -> None:
        looks.append(seconds)
        if len(looks) == 3:
            (root / "away").rename(root / "bars")

    monkeypatch.setattr(time, "sleep", back_at_the_third)
    ctx = make_context(root, api, offline=True)
    assert len(looks) == 3
    assert ctx.lost_problem is None
    assert len(ctx.cache.get_bars(*WHAT[:4], feed=Feed.SIP, offline=True)) == 2 * 19
    ctx.close()
    assert dump(root / "manifest.sqlite") == before


def test_a_service_opens_and_only_the_lost_dataset_raises(root: Path, api: MockApi) -> None:
    (root / "bars").rename(root / "away")
    ctx = make_context(root, api, whatever_lost=True)
    assert ctx.lost_problem is not None
    assert ctx.lost_problem.startswith("sip/1Day: ")
    for use in (
        lambda: ctx.cache.ensure(*WHAT),
        lambda: ctx.cache.get_bars(*WHAT[:4], feed=Feed.SIP, offline=True),
    ):
        with pytest.raises(LostFilesError):
            use()
    assert len(ctx.actions.listed()) == 1
    (root / "away").rename(root / "bars")  # put back: goes on without a restart
    assert ctx.cache.ensure(*WHAT).requests == 0
    ctx.close()


def test_it_goes_on_only_once_every_listed_file_is_back(root: Path, api: MockApi) -> None:
    """Copied back while the service runs: the first stock's file isn't enough."""
    (root / "bars").rename(root / "away")
    ctx = make_context(root, api, whatever_lost=True)
    folders = sorted((root / "away" / "sip" / "1Day").iterdir())
    assert len(folders) == 2
    for folder in folders:
        with pytest.raises(LostFilesError, match=r"^sip/1Day: "):
            ctx.cache.ensure(*WHAT)
        shutil.copytree(folder, root / "bars" / "sip" / "1Day" / folder.name)
    assert ctx.cache.ensure(*WHAT).requests == 0
    shutil.rmtree(root / "bars" / "sip" / "1Day" / folders[0].name)
    assert ctx.cache.ensure(*WHAT).requests == 0  # looked at once, when it was lifted
    ctx.close()


def test_a_forgotten_dataset_can_be_used_without_a_restart(root: Path, api: MockApi) -> None:
    shutil.rmtree(root / "bars")
    ctx = make_context(root, api, whatever_lost=True)
    forget_lost(root, Manifest(root / "manifest.sqlite"), NOW)
    assert ctx.cache.ensure(*WHAT).rows == 2 * 19
    ctx.close()


def test_files_that_go_while_a_service_runs_are_not_hidden_by_new_ones(
    root: Path, api: MockApi, tmp_path: Path
) -> None:
    ctx = make_context(root, api)
    shutil.copytree(root, tmp_path / "saved")
    saved = [
        *sorted((tmp_path / "saved" / "bars" / "sip" / "1Day").iterdir()),
        tmp_path / "saved" / "actions",
    ]
    assert len(saved) == 3
    shutil.rmtree(root / "bars")
    shutil.rmtree(root / "actions")
    before, calls = dump(root / "manifest.sqlite"), len(api.requests)
    later = date(2016, 2, 5)
    with pytest.raises(LostFilesError, match=r"^sip/1Day: "):
        ctx.cache.ensure(["SPY", "QQQ"], START, later, Timeframe.DAY1, Feed.SIP)
    # new days, and only the repeat of the newest ones: a failed repeat is no reason to go on
    for start, end in ((START, later), (START, END)):
        ctx.actions.settle_days = 36500
        with pytest.raises(LostFilesError, match=r"^actions: "):
            ctx.actions.ensure(["SPY"], start, end)
    assert (dump(root / "manifest.sqlite"), len(api.requests)) == (before, calls)
    assert not (root / "bars").exists()
    assert not (root / "actions").exists()
    with pytest.raises(LostFilesError):  # so the next start notices it too
        make_context(root, api)
    for path in saved:  # copied back one by one: again only all of them count
        name = "actions" if path.name == "actions" else "sip/1Day"
        with pytest.raises(LostFilesError, match=f"^{name}: "):
            ctx.manifest.coverage_many(name, ["SPY"])
        shutil.copytree(path, root / path.relative_to(tmp_path / "saved"))
    assert ctx.cache.ensure(*WHAT).requests == 0
    ctx.actions.settle_days = 0
    assert ctx.actions.ensure(["SPY"], START, END) == 0
    ctx.close()


def test_actions_that_go_while_no_request_is_due_are_not_read_as_none(root: Path, api: MockApi) -> None:
    ctx = make_context(root, api)
    saved, rows = ctx.actions.path.read_bytes(), ctx.actions.read(["SPY"])
    ctx.actions.path.unlink()
    for _ in range(3):
        with pytest.raises(LostFilesError, match=r"^actions: "):
            ctx.actions.read(["SPY"])
    ctx.actions.path.write_bytes(saved)  # put back: goes on without a restart
    pd.testing.assert_frame_equal(ctx.actions.read(["SPY"]), rows)
    ctx.close()


@pytest.mark.parametrize(
    "use",
    [
        lambda a: a.ensure(["SPY"], START, date(2016, 2, 5)),
        lambda a: a.recheck(START, write=True),
        lambda a: a.recheck(START, write=False),
    ],
    ids=["ensure", "recheck and write", "recheck"],
)
def test_actions_that_go_during_a_request_are_not_replaced_by_its_answer(
    root: Path, api: MockApi, monkeypatch: pytest.MonkeyPatch, use: Callable[[ActionStore], object]
) -> None:
    ctx = make_context(root, api)
    before, source = dump(root / "manifest.sqlite"), ctx.actions.source
    assert source is not None
    real = source.fetch_actions

    def fetch(symbols: Sequence[str], start: date, end: date) -> pd.DataFrame:
        ctx.actions.path.unlink()
        return real(symbols, start, end)

    monkeypatch.setattr(source, "fetch_actions", fetch)
    with pytest.raises(LostFilesError, match=r"^actions: "):
        use(ctx.actions)
    assert not ctx.actions.path.exists()  # so the next start notices it too
    assert dump(root / "manifest.sqlite") == before
    ctx.close()


def test_a_first_start_without_any_action_reads_none(tmp_path: Path) -> None:
    ctx = make_context(tmp_path / "data", MockApi())
    assert ctx.actions.listed().empty
    assert ctx.actions.ensure(["SPY"], START, END) == 1  # fetched, and there are none: no file
    assert not ctx.actions.path.exists()
    assert ctx.actions.listed(["SPY"]).empty
    assert ctx.actions.recheck(START, write=True).added.empty
    ctx.close()


def test_lost_actions_are_never_read_as_none(root: Path, api: MockApi) -> None:
    shutil.rmtree(root / "actions")
    ctx = make_context(root, api, whatever_lost=True)
    with pytest.raises(LostFilesError, match=r"^actions: "):
        ctx.actions.listed()
    with pytest.raises(LostFilesError, match=r"^actions: "):
        ctx.actions.ensure(["SPY"], START, END)
    ctx.close()


def test_a_sleeve_refuses_instead_of_deciding_on_the_one_new_stock(
    tmp_path: Path, waits: list[float]
) -> None:
    """The day after a restore: today's bar can be fetched, so nothing else would stop the decision."""
    api, day = MockApi(), date(2016, 6, 15)

    def window(symbols: str, on: date) -> pd.DataFrame:
        ctx: DataContext = make_context(
            tmp_path, api, now=lambda: datetime(on.year, on.month, on.day, 21, tzinfo=UTC), whatever_lost=True
        )
        run = RunConfig(name="t", strategy="buy_hold", symbols=symbols, start=date(2016, 3, 1))
        try:
            return CacheData(ctx, ctx.config).window(run, Feed.SIP, on, ctx.now()).bars
        finally:
            ctx.close()

    assert len(window("SPY,AAPL", day - timedelta(days=1))) == 2 * 11
    shutil.rmtree(tmp_path / "bars")
    shutil.rmtree(tmp_path / "actions", ignore_errors=True)
    with pytest.raises(LostFilesError):
        window("SPY,AAPL,MSFT", day)
    forget_lost(tmp_path, Manifest(tmp_path / "manifest.sqlite"), NOW)
    assert set(window("SPY,AAPL,MSFT", day).groupby(level="symbol").size()) == {11}


# ---------------------------------------------------------------- forgetting
def test_forget_saves_a_copy_then_everything_is_fetched_again(root: Path, api: MockApi) -> None:
    ctx = make_context(root, api)
    bars, actions = ctx.cache.read(*WHAT), ctx.actions.listed()
    ctx.close()
    before = dump(root / "manifest.sqlite")
    shutil.rmtree(root / "bars")
    shutil.rmtree(root / "actions")
    manifest = Manifest(root / "manifest.sqlite")
    gone, copy = forget_lost(root, manifest, NOW)
    assert gone == ["actions", "sip/1Day"]
    assert copy.name == "manifest.before-forget-20261225-183000.sqlite"
    assert dump(copy) == before
    assert manifest.datasets() == ["iex/1Min"]  # the notes are gone too

    again = make_context(root, api)
    got = service.fetch(again, *WHAT)
    assert (got.bars.rows, got.action_calls) == (2 * 19, 1)
    pd.testing.assert_frame_equal(again.cache.read(*WHAT), bars)
    pd.testing.assert_frame_equal(again.actions.listed(), actions)
    again.close()

    fetched = dump(root / "manifest.sqlite")
    assert (
        forget_lost(root, manifest, NOW + timedelta(seconds=1))[0] == []
    )  # a second caller drops nothing fresh
    assert dump(root / "manifest.sqlite") == fetched


def broken_copy(self: Manifest, target: Path) -> None:
    raise sqlite3.OperationalError("disk is full")


def test_without_a_copy_nothing_is_forgotten(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    shutil.rmtree(root / "bars")
    before = dump(root / "manifest.sqlite")
    manifest = Manifest(root / "manifest.sqlite")
    (root / "manifest.before-forget-20261225-183000.sqlite").write_bytes(b"an older copy")
    with pytest.raises(FileExistsError):
        forget_lost(root, manifest, NOW)
    monkeypatch.setattr(Manifest, "copy_to", broken_copy)
    with pytest.raises(sqlite3.OperationalError):
        forget_lost(root, manifest, NOW + timedelta(days=1))
    assert dump(root / "manifest.sqlite") == before


@pytest.fixture
def wf(root: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[..., tuple[int, str]]:
    config: SystemConfig = config_for(root)
    monkeypatch.setattr(data_cli, "load_system_config", lambda: config)

    def call(*args: str) -> tuple[int, str]:
        result = CliRunner().invoke(app, ["data", *args])
        return result.exit_code, result.output

    return call


def test_the_command_shows_first_and_writes_when_asked(
    root: Path, wf: Callable[..., tuple[int, str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    assert wf("forget-lost", "--write") == (0, "nothing to forget: every dataset in the manifest has files\n")
    shutil.rmtree(root / "bars")
    before = dump(root / "manifest.sqlite")
    code, text = wf("status")  # needs no bars: warns and goes on
    assert code == 0
    assert "WARNING: sip/1Day: " in text
    code, text = wf("forget-lost")
    assert code == 0
    assert "no file is there: sip/1Day" in text
    assert "Nothing changed" in text
    assert dump(root / "manifest.sqlite") == before
    with monkeypatch.context() as m:
        m.setattr(Manifest, "copy_to", broken_copy)
        code, text = wf("forget-lost", "--write")
    assert code == 1
    assert "disk is full. Nothing was forgotten" in text
    assert dump(root / "manifest.sqlite") == before
    code, text = wf("forget-lost", "--write")
    assert code == 0
    assert "forgotten: sip/1Day. The old manifest: " in text
    assert len(list(root.glob("manifest.before-forget-*.sqlite"))) == 1


def test_the_command_outside_a_container(
    root: Path, wf: Callable[..., tuple[int, str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(CONTAINER_VARIABLE)
    asked: list[Path] = []
    monkeypatch.setattr(data_cli, "refuse_shared_folder", asked.append)
    assert wf("forget-lost")[0] == 0
    assert asked == [root]
    (root / "manifest.sqlite").unlink()
    code, text = wf("forget-lost")
    assert code == 1
    assert "no " in text
    assert not (root / "manifest.sqlite").exists()


def test_another_process_storing_the_first_file_is_no_loss(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manifest = Manifest(tmp_path / "manifest.sqlite")

    def stored_just_now() -> list[str]:  # the other process: the file first, then the list
        folder = tmp_path / "bars" / "sip/1Day" / "symbol=SPY"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "2016.parquet").touch()
        return ["sip/1Day"]

    monkeypatch.setattr(manifest, "stored_datasets", stored_just_now)
    refuse_lost(tmp_path, manifest, "sip/1Day")  # must not raise
