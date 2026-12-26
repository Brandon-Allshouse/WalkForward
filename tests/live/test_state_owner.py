"""A state file says whose variables it holds, and versions that don't know the mark still read it."""

from __future__ import annotations

import io
import logging
import pickle
from dataclasses import replace
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from tests.live.conftest import CAL
from tests.live.test_driver import Recorder
from walkforward.config import PortfolioConfig, RunConfig
from walkforward.live.driver import DECIDED, StrategyDriver, strategy_version
from walkforward.live.state_owner import MARK, Owner, aside, marked, owner_of, read_mark, set_aside

BAR = pd.Timestamp("2027-01-05 05:00", tz="UTC")
RUN = RunConfig.model_validate({"name": "x", "strategy": "buy_hold", "start": date(2020, 1, 1)})


def owner(**changes: object) -> Owner:
    run = RUN.model_copy(update=changes)
    return owner_of(run, strategy_version(run))


def saved(path: Path, by: Owner | None, count: int = 3) -> bytes:
    path.unlink(missing_ok=True)
    rec = Recorder()
    driver = StrategyDriver(rec, CAL, PortfolioConfig(), path, owner=by)
    rec.count = count
    driver.save_state(BAR)
    return path.read_bytes()


def loaded(path: Path, by: Owner | None) -> tuple[Recorder, StrategyDriver]:
    rec = Recorder()
    return rec, StrategyDriver(rec, CAL, PortfolioConfig(), path, owner=by)


def old_load(path: Path) -> dict[str, object]:
    """As in d64d2cb and c2de7bd."""
    with path.open("rb") as fh:
        out: dict[str, object] = pickle.load(fh)
    return out


def test_the_owner_goes_on_with_its_state(tmp_path: Path) -> None:
    path = tmp_path / "strategy_state.pkl"
    mark = read_mark(saved(path, owner()))
    assert mark == replace(owner(), decided=BAR.isoformat())
    rec, driver = loaded(path, owner())
    assert (rec.count, driver.decided, driver.not_loaded) == (3, BAR, "")


def test_another_strategy_starts_afresh_and_the_file_is_kept(tmp_path: Path) -> None:
    path = tmp_path / "strategy_state.pkl"
    content = saved(path, owner())
    new = owner(name="y", strategy="cash")
    rec, driver = loaded(path, new)
    assert rec.count == 0
    assert driver.decided == BAR  # that bar's orders are stored: it isn't decided again
    assert driver.not_loaded == ""
    assert path.read_bytes() == content  # a crash before the save: the next start finds the same again
    rec, driver = loaded(path, new)
    assert (rec.count, driver.decided) == (0, BAR)
    driver.save_state(BAR)
    kept = tmp_path / f"strategy_state.{owner().version.replace('@', '-')}.pkl"
    assert kept.name in driver.not_loaded
    assert kept.read_bytes() == content
    after = loaded(path, new)[1]
    after.save_state(BAR)
    assert after.not_loaded == ""
    assert len(list(tmp_path.iterdir())) == 2


@pytest.mark.parametrize(
    ("changes", "same"),
    [
        ({"params": {"weight": 0.5}}, True),  # another version of the same strategy
        ({"name": "renamed"}, True),
        ({"strategy": "cash"}, False),  # the same name, other code
        ({"name": "variant", "params": {"weight": 0.5}}, False),
    ],
)
def test_what_counts_as_the_same_strategy(tmp_path: Path, changes: dict[str, object], same: bool) -> None:
    path = tmp_path / "strategy_state.pkl"
    saved(path, owner())
    rec, driver = loaded(path, owner(**changes))
    assert rec.count == (3 if same else 0)
    driver.save_state(BAR)
    assert (driver.not_loaded == "") is same
    assert len(list(tmp_path.iterdir())) == (1 if same else 2)


def test_a_file_without_a_mark_loads_as_before(tmp_path: Path) -> None:
    path = tmp_path / "strategy_state.pkl"
    content = saved(path, None)
    assert MARK not in content
    rec, driver = loaded(path, owner(name="y", strategy="cash"))
    assert (rec.count, driver.decided, driver.not_loaded) == (3, BAR, "")
    assert path.read_bytes() == content


def test_an_older_version_reads_the_file_and_drops_the_mark(tmp_path: Path) -> None:
    path = tmp_path / "strategy_state.pkl"
    saved(path, owner())
    state = old_load(path)
    assert state == {"seen": [], "count": 3, DECIDED: BAR.isoformat()}
    # it goes on, perhaps with another strategy, and saves its own way; then the new version comes back
    with path.open("wb") as fh:
        pickle.dump({**state, "count": 9}, fh)
    rec, driver = loaded(path, owner(name="y", strategy="cash"))
    assert (rec.count, driver.not_loaded) == (9, "")


@pytest.mark.parametrize(
    "tail", [b"{", b"[1]", b'{"name": 1}', b"\xff", b"null",
             b'{"name": "x", "strategy": "s", "version": "v", "settings": "h", "decided": "never"}',
             b'{"name": 1, "strategy": "s", "version": "v", "settings": "h"}'],
)  # fmt: skip
def test_a_damaged_mark_counts_as_none(tmp_path: Path, tail: bytes, caplog) -> None:  # type: ignore[no-untyped-def]
    path = tmp_path / "strategy_state.pkl"
    path.write_bytes(saved(path, None) + MARK + tail)
    with caplog.at_level(logging.WARNING):
        rec, driver = loaded(path, owner(name="y"))
    assert (rec.count, driver.not_loaded) == (3, "")
    assert "can't be read" in caplog.text


def test_the_last_mark_counts() -> None:
    content = marked(pickle.dumps({"text": MARK + b"{}"}), owner())
    assert read_mark(content) == owner()
    assert pickle.load(io.BytesIO(content)) == {"text": MARK + b"{}"}


def test_nothing_set_aside_earlier_is_replaced(tmp_path: Path) -> None:
    path = tmp_path / "strategy_state.pkl"
    for i in range(3):
        path.write_bytes(bytes([i]))
        set_aside(path, replace(owner(), version="a/b@1"), owner(name="y"))
    names = ["strategy_state.a-b-1.pkl", "strategy_state.a-b-1.2.pkl", "strategy_state.a-b-1.3.pkl"]
    assert [(tmp_path / n).read_bytes() for n in names] == [b"\x00", b"\x01", b"\x02"]
    assert aside(path, "c").name == "strategy_state.c.pkl"


def test_a_failed_copy_is_told_and_stops_nothing(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    path = tmp_path / "strategy_state.pkl"
    saved(path, owner())
    new = owner(name="y", strategy="cash")
    rename = Path.replace

    def in_use(self: Path, target: Path) -> Path:
        if self.name.startswith("strategy_state.x-"):
            raise PermissionError("in use")
        return rename(self, target)

    monkeypatch.setattr(Path, "replace", in_use)
    rec, driver = loaded(path, new)
    assert (rec.count, driver.decided) == (0, BAR)
    driver.save_state(BAR)
    assert "can't be copied (PermissionError)" in driver.not_loaded
    mark = read_mark(path.read_bytes())
    assert mark is not None
    assert mark.version == new.version


def test_a_crash_while_the_file_is_set_aside_loses_neither_file_nor_message(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "strategy_state.pkl"
    content = saved(path, owner())
    new = owner(name="y", strategy="cash")
    rename = Path.replace

    def crash(self: Path, target: Path) -> Path:
        if target == path:
            raise KeyboardInterrupt
        return rename(self, target)

    for _ in range(2):
        driver = loaded(path, new)[1]
        with monkeypatch.context() as m:
            m.setattr(Path, "replace", crash)
            with pytest.raises(KeyboardInterrupt):
                driver.save_state(BAR)
        assert path.read_bytes() == content
    driver = loaded(path, new)[1]
    assert driver.decided == BAR
    driver.save_state(BAR)
    [kept] = tmp_path.glob("strategy_state.x-*.pkl")  # kept once, not three times
    assert kept.read_bytes() == content
    assert kept.name in driver.not_loaded
