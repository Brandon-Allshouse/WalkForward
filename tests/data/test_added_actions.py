"""Corporate actions the vendor doesn't list: the table, the join, the vendor's row wins, never in the cache."""

from __future__ import annotations

import logging
import traceback
from datetime import date
from pathlib import Path

import pandas as pd
import pytest
import yaml

from tests.data.conftest import CAL, empty_close_fixes, store_actions
from tests.data.mock_api import REPO_ROOT, MockApi, config_for, make_context
from tests.data.test_corporate_actions import FakeActions, row
from tests.engine.conftest import Scripted, daily, once
from tests.engine.test_backtest import FREE
from walkforward.agent import snapshot
from walkforward.config import load_system_config
from walkforward.data import added_actions
from walkforward.data.added_actions import (
    ADDED_ACTIONS,
    CORRECTIONS,
    AddedAction,
    AddedActions,
    AddedActionsError,
    from_records,
    load_added_actions,
    load_corrections,
    not_listed,
    read_corrections,
    read_rows,
    to_records,
    with_added,
)
from walkforward.data.adjustments import adjustment_factors
from walkforward.data.corporate_actions import ActionStore, CacheMissError, InheritedActionStore
from walkforward.data.manifest import Manifest
from walkforward.data.reserve import load_assignment, shown
from walkforward.data.service import open_data
from walkforward.data.sources.base import ACTION_COLUMNS, empty_actions
from walkforward.engine.backtest import Backtest
from walkforward.engine.orders import Order, Side

EX = date(2019, 11, 20)  # GCI: 0.5427 new shares and $6.25 for each old one


def entry(**change: object) -> dict[str, object]:
    good: dict[str, object] = {
        "symbol": "SLGN",
        "ex_date": date(2017, 5, 30),
        "kind": "split",
        "ratio": 2,
        "evidence": "proven",
        "source": "https://example.com/a",
        "note": "n",
    }
    return {k: v for k, v in (good | change).items() if v is not None}


def write(path: Path, *entries: dict[str, object]) -> Path:
    path.write_text(yaml.safe_dump({"actions": list(entries)}), encoding="utf-8")
    return path


def gci() -> pd.DataFrame:
    return from_records([("GCI", EX, "split", 0.5427, 0.0), ("GCI", EX, "dividend", 1.0, 6.25)])


def store(tmp_path: Path, added: pd.DataFrame, rows: list[dict[str, object]] | None = None) -> ActionStore:
    manifest = Manifest(tmp_path / "m.sqlite")
    return ActionStore(tmp_path, manifest, FakeActions(rows or []), added=added, calendar=CAL)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"ratio": None}, "needs a ratio"),
        ({"ratio": 1}, "needs a ratio"),
        ({"kind": "spinoff"}, "needs a ratio"),
        ({"cash": 1.0}, "needs its cash"),
        ({"kind": "dividend", "ratio": None}, "needs its cash"),
        ({"active": False}, "reason why not"),
        ({"reason": "unread"}, "reason why not"),
        ({"ratio": -2}, "greater than 0"),
        ({"source": "a friend"}, "pattern"),
        ({"evidence": "maybe"}, "proven"),
    ],
)
def test_an_incomplete_row_is_refused(change: dict[str, object], message: str) -> None:
    AddedAction.model_validate(entry())
    with pytest.raises(ValueError, match=message):
        AddedAction.model_validate(entry(**change))


def test_loading_takes_only_active_rows(tmp_path: Path) -> None:
    off = entry(symbol="ITUB", kind="spinoff", ratio=None, active=False, reason="not read")
    path = write(tmp_path / "a.yaml", entry(), off)
    got = load_added_actions(CAL, path)
    assert list(got.columns) == list(ACTION_COLUMNS)
    assert got.iloc[0].tolist() == [
        "added-SLGN-2017-05-30-split", "SLGN", date(2017, 5, 30), "split", 2.0, 0.0, "added",
    ]  # fmt: skip
    assert len(got) == 1
    with pytest.raises(ValueError, match="one row a symbol"):
        load_added_actions(CAL, write(path, entry(), entry(ratio=3)))
    with pytest.raises(ValueError, match="row 1 has no session on its ex-date"):
        load_added_actions(CAL, write(path, entry(ex_date=date(2017, 5, 28))))
    with pytest.raises(AddedActionsError, match=r"none.yaml is missing"):
        load_added_actions(CAL, tmp_path / "none.yaml")
    empty_close_fixes(tmp_path)
    assert load_added_actions(CAL, tmp_path / ADDED_ACTIONS).empty


def test_the_repository_table() -> None:
    got = load_added_actions(CAL, REPO_ROOT / ADDED_ACTIONS)
    rows = {(s, k): (r, a) for s, _, k, r, a in to_records(got)}
    assert rows["SLGN", "split"] == (2.0, 0.0)
    assert rows["GCI", "split"] == (0.5427, 0.0)
    assert rows["GCI", "dividend"] == (1.0, 6.25)
    assert rows["SPY", "dividend"] == (1.0, 1.245568)
    assert ("ITUB", "spinoff") not in rows  # inactive


def test_the_added_actions_keep_their_form_until_2028() -> None:
    """Code frozen on 2026-12-25 (c2de7bd) reads `data/reserve/added_actions.yaml` in January 2028 and stops at a
    field it doesn't know. So no field may be added, removed or allowed more before 2028-01-10, when that
    reading is over: new things go into files of their own, like the dividend corrections."""
    fields = ["symbol", "ex_date", "kind", "ratio", "cash", "evidence", "source", "note", "active", "reason"]
    assert list(AddedAction.model_fields) == fields
    assert list(AddedActions.model_fields) == ["actions"]
    for unknown in ({"instead": True}, {"paid": [1.0]}):
        with pytest.raises(ValueError, match="Extra inputs"):
            AddedAction.model_validate(entry() | unknown)
    with pytest.raises(ValueError, match="greater than 0"):
        AddedAction.model_validate(entry(kind="dividend", ratio=None, cash=0))


def fixed(*paid: float, **change: object) -> dict[str, object]:
    good = {"symbol": "SLGN", "ex_date": date(2017, 5, 30), "paid": list(paid), "evidence": "proven"}
    return good | {"source": "https://example.com/a", "note": "n"} | change


def write_fixed(path: Path, *entries: dict[str, object]) -> Path:
    path.write_text(yaml.safe_dump({"corrections": list(entries)}), encoding="utf-8")
    return path


def test_the_repositorys_corrections() -> None:
    got = load_corrections(CAL, REPO_ROOT / CORRECTIONS)
    rows = {(s, d): a for s, d, _, _, a, _ in to_records(got)}
    assert rows["XLF", "2016-09-19"] == 4.44356
    assert rows["FSK", "2020-06-16"] == 0.15  # for each old share, not the $0.60 for each new one
    assert rows["GLPI", "2020-05-12"] == 0.6  # not also $1.48
    unpaid = [("LYG", "2020-04-16"), ("AEG", "2020-05-19"), ("IHG", "2020-04-02"), ("OSW", "2020-04-08")]
    unpaid += [("MFGP", "2020-04-13"), ("METCB", "2025-09-05"), ("METCB", "2025-12-05")]
    unpaid += [("METCB", "2024-12-02"), ("TAL", "2016-03-08"), ("TAL", "2016-05-10"), ("TAL", "2016-06-15")]
    assert all(rows[day] == 0 for day in unpaid)
    assert ("TAL", "2017-05-09") not in rows  # TAL Education's own
    assert rows["CG", "2017-09-13"] == rows["QRTEA", "2021-02-26"] == 0


def test_a_dividend_paid_in_shares_counts_only_as_shares(tmp_path: Path) -> None:
    """METCB on 2025-12-05: $0.1780 was paid as 0.01439 shares at $12.37. With the cash the holder gets it twice."""
    day = date(2025, 12, 5)
    listed = from_records([("METCB", day, "split", 1.01439, 0.0), ("METCB", day, "dividend", 1.0, 0.178)])
    fixed_rows = load_corrections(CAL, REPO_ROOT / CORRECTIONS)
    got = with_added(listed, fixed_rows[(fixed_rows["symbol"] == "METCB") & (fixed_rows["ex_date"] == day)])
    assert got["kind"].tolist() == ["split"]
    worth = 100 * got["ratio"].iloc[0] * 12.37  # of 100 old shares after the payment
    assert worth == pytest.approx(1254.80, abs=0.01)  # 1,237.00 and 17.80 in shares, no other 17.80 in cash


def test_corrections_become_one_row_a_payment(tmp_path: Path) -> None:
    got = load_corrections(CAL, write_fixed(tmp_path / "a.yaml", fixed(0.04, 0.04), fixed(symbol="NONE")))
    assert got["amount"].tolist() == [0.04, 0.04, 0.0]
    got = got[got["symbol"] == "SLGN"]
    assert got["id"].tolist() == ["added-SLGN-2017-05-30-dividend", "added-SLGN-2017-05-30-dividend-2"]
    assert got["detail"].tolist() == ["instead"] * 2
    assert from_records(to_records(got)).equals(got)
    for wrong, message in (
        (fixed(1.0), "one row a symbol"),
        (fixed(0, symbol="ZERO"), "greater than 0"),
        (fixed(1.0, symbol="SUN", ex_date=date(2017, 5, 28)), "row 2 has no session"),
        (fixed(1.0, symbol="OLD", ex_date=date(1890, 1, 6)), "row 2 has no session"),
    ):
        with pytest.raises(AddedActionsError, match=message):
            load_corrections(CAL, write_fixed(tmp_path / "a.yaml", fixed(0.04), wrong))


def test_a_missing_second_file_of_corrections_is_said(both: tuple[Path, Path], tmp_path: Path) -> None:
    """Like the added actions: research stops, the services go on with the public rows and warn."""
    write_fixed(tmp_path / CORRECTIONS, fixed(0.5, symbol="OPEN"))
    second = write_fixed(both[1].with_name(CORRECTIONS.name), fixed(0.25, symbol="SHUT"))

    def amounts() -> list[float]:
        ctx = open_data(config_for(tmp_path), None, offline=True, whatever_added=True)
        said.append(ctx.added_problem)
        got = ctx.actions.read()
        assert (got["kind"] == "split").sum() == 2  # the added actions don't depend on this table
        return got[got["kind"] == "dividend"]["amount"].tolist()

    said: list[str | None] = []
    assert amounts() == [0.5, 0.25]
    second.unlink()
    with pytest.raises(AddedActionsError, match=r"dividend_corrections\.yaml is missing"):
        open_data(config_for(tmp_path), None, offline=True)
    assert amounts() == [0.5]
    write_fixed(second, fixed(0.25, symbol="OPEN"))  # in both files
    with pytest.raises(AddedActionsError, match="one row a symbol"):
        open_data(config_for(tmp_path), None, offline=True)
    (tmp_path / CORRECTIONS).unlink()
    assert amounts() == []
    write(tmp_path / ADDED_ACTIONS, entry(symbol="OPEN", kind="dividend", ratio=None, cash=0.5))
    write_fixed(tmp_path / CORRECTIONS, fixed(0.5, symbol="OPEN", ex_date=entry()["ex_date"]))
    write_fixed(second)
    with pytest.raises(AddedActionsError, match=r"1 added dividend\(s\) on a day"):  # it would be paid twice
        open_data(config_for(tmp_path), None, offline=True)
    ctx = open_data(config_for(tmp_path), None, offline=True, whatever_added=True)
    got = ctx.actions.read(["OPEN"])
    assert got["amount"].tolist() == [0.5]
    assert "Only the corrections are used" in str(ctx.added_problem)
    assert said[0] is None
    assert "Only the public rows are used" in str(said[1])
    assert "No dividend correction is used" in str(said[2])


def test_a_payment_instead_of_the_vendors_by_hand(tmp_path: Path) -> None:
    """XLF closed at 23.63 on 2016-09-16 and at 19.31 on 09-19, after 0.139146 shares worth $4.44356."""
    day = date(2016, 9, 19)
    listed = [
        row("XLF", day, i="shares") | {"amount": 0.139146},
        row("XLF", date(2016, 9, 16), i="usual"),
        row("CG", day, i="units") | {"amount": 25.0},
        row("CG", day, "split", i="split") | {"ratio": 2.0},
        row("PAIR", day, i="base") | {"amount": 0.04},
        row("PAIR", day, i="extra") | {"amount": 0.04},
    ]
    payments = [("XLF", 4.44356), ("CG", 0.0), ("PAIR", 0.04), ("PAIR", 0.04)]
    added = from_records([(s, day, "dividend", 1.0, cash, "instead") for s, cash in payments])
    s = store(tmp_path, added)
    store_actions(s, pd.DataFrame(listed, columns=list(ACTION_COLUMNS)))
    got = s.read()
    assert list(zip(got["symbol"], got["kind"], got["amount"], strict=True)) == [
        ("CG", "split", 0.5), ("PAIR", "dividend", 0.04), ("PAIR", "dividend", 0.04),
        ("XLF", "dividend", 0.5), ("XLF", "dividend", 4.44356),
    ]  # fmt: skip
    assert len(s.added_in(["CG"])) == 1  # recorded although nothing was paid
    closes = pd.Series([23.63, 19.31], index=[date(2016, 9, 16), day])
    before = adjustment_factors(
        got[(got["symbol"] == "XLF") & (got["ex_date"] == day)], closes, day
    ).price.iloc[0]
    assert before == pytest.approx(1 - 4.44356 / 23.63)
    assert 19.31 / (23.63 * before) - 1 == pytest.approx(0.0064, abs=1e-4)
    assert len(pd.read_parquet(s.path)) == 6
    assert s.read(["CG"])["kind"].tolist() == ["split"]


def test_rows_of_the_reserve_join_only_where_they_are(tmp_path: Path) -> None:
    """The agent has neither the reserve list nor its rows: the reader neither fails nor says so."""
    public = write(tmp_path / "added_actions.yaml", entry())
    folder = tmp_path / "data" / "reserve"
    reserve_table = folder / "assignment.parquet"
    assert load_added_actions(CAL, public, reserve_table=reserve_table)["symbol"].tolist() == ["SLGN"]
    folder.mkdir(parents=True)
    reserve_table.write_bytes(b"")
    with pytest.raises(AddedActionsError, match="is missing"):
        load_added_actions(CAL, public, reserve_table=reserve_table)
    write(folder / "added_actions.yaml", entry(symbol="SHUT"))
    assert load_added_actions(CAL, public, reserve_table=reserve_table)["symbol"].tolist() == ["SLGN", "SHUT"]
    write(folder / "added_actions.yaml", entry())
    with pytest.raises(ValueError, match="one row a symbol"):
        load_added_actions(CAL, public, reserve_table=reserve_table)


def test_the_agents_context_has_no_row_of_the_reserve(tmp_path: Path) -> None:
    """The same data context over the main folder and over the agent's (`data/research`)."""
    beside = tmp_path / "reserve" / "added_actions.yaml"
    agent = make_context(tmp_path / "research", MockApi())
    for root in (tmp_path, tmp_path / "research"):
        assert "SHUT" not in set(make_context(root, MockApi()).actions.read()["symbol"])
    beside.parent.mkdir()
    write(beside, entry(symbol="SHUT"))
    assert "SHUT" in set(make_context(tmp_path, MockApi()).actions.read()["symbol"])
    assert "SHUT" not in set(make_context(tmp_path / "research", MockApi()).actions.read()["symbol"])
    assert agent.actions.added_in(["SHUT"]).empty


def test_git_and_the_agents_container_never_get_the_reserve_folder() -> None:
    if not (REPO_ROOT / ".gitignore").exists():
        pytest.skip("not in the image")
    table = load_system_config(REPO_ROOT / "configs" / "system.yaml")
    assert (table.data.root / table.reserve.table).as_posix() == "data/reserve/assignment.parquet"
    assert "/data/" in (REPO_ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "data" in (REPO_ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
    services = yaml.safe_load((REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8"))["services"]
    mounts = [v.split(":")[0] for v in services["agent"]["volumes"]]
    assert [m for m in mounts if m.startswith("./data")] == ["./data/research"]
    assert "reserve" not in snapshot.MANAGED  # so neither its actions nor its known losses


def test_the_real_table_names_no_company_of_the_reserve() -> None:
    """Needs the reserve list, which only the main computer has. A failure shows a number, never a name."""
    system = load_system_config(REPO_ROOT / "configs" / "system.yaml")
    root = REPO_ROOT / system.data.root
    if not (root / system.reserve.table).exists():
        pytest.skip("no reserve list here")
    public = [row.symbol for row in read_rows(REPO_ROOT / ADDED_ACTIONS)]
    public += [row.symbol for row in read_corrections(REPO_ROOT / CORRECTIONS)]
    given_away = shown(load_assignment(root, system.reserve), public, system.universe.core)
    assert given_away == 0


@pytest.fixture
def both(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    """The public table (OPEN) and the one beside the reserve list (SHUT), in a working directory of their own."""
    monkeypatch.chdir(tmp_path)
    empty_close_fixes(tmp_path)
    folder = tmp_path / "reserve"
    folder.mkdir()
    (folder / "assignment.parquet").write_bytes(b"")
    beside = write(folder / "added_actions.yaml", entry(symbol="SHUT"))
    write_fixed(folder / CORRECTIONS.name)
    return write(tmp_path / ADDED_ACTIONS, entry(symbol="OPEN")), beside


FAULTS = {
    "missing": None,
    "empty": "",
    "no yaml": "actions: [SHUT: {",
    "not text": "\udcff",
    "wrong row": yaml.safe_dump({"actions": [entry(symbol="SHUT", ratio=None)]}),
    "wrong ticker": yaml.safe_dump({"actions": [entry(symbol="SHUT 2")]}),
    "unknown field": yaml.safe_dump({"actions": [entry(symbol="SHUT") | {"x": 1}]}),
    "no session": yaml.safe_dump({"actions": [entry(symbol="SHUT", ex_date=date(2017, 5, 28))]}),
    "outside the calendar": yaml.safe_dump({"actions": [entry(symbol="SHUT", ex_date=date(1890, 1, 6))]}),
}


def spoil(path: Path, fault: str) -> None:
    text = FAULTS[fault]
    if text is None:
        path.unlink()
    else:
        path.write_bytes(text.encode("utf-8", "surrogateescape"))


@pytest.mark.parametrize("fault", FAULTS)
def test_a_broken_second_table_stops_research_but_no_service(
    both: tuple[Path, Path], tmp_path: Path, fault: str
) -> None:
    whole = open_data(config_for(tmp_path), None, offline=True, whatever_added=True)
    assert whole.added_problem is None
    assert set(whole.actions.read()["symbol"]) == {"OPEN", "SHUT"}
    spoil(both[1], fault)
    with pytest.raises(AddedActionsError, match=r"added_actions\.yaml") as stopped:
        open_data(config_for(tmp_path), None, offline=True)
    ctx = open_data(config_for(tmp_path), None, offline=True, whatever_added=True)
    assert set(ctx.actions.read()["symbol"]) == {"OPEN"}
    assert ctx.added_problem is not None
    assert "Only the public rows are used" in ctx.added_problem
    assert "SHUT" not in ctx.added_problem
    assert "SHUT" not in "".join(traceback.format_exception(stopped.value))


def test_a_row_in_both_tables_shows_no_company_in_the_traceback(both: tuple[Path, Path]) -> None:
    write(both[0], entry(symbol="SHUT"))
    with pytest.raises(AddedActionsError, match="one row a symbol") as stopped:
        load_added_actions(CAL, both[0], reserve_table=both[1].with_name("assignment.parquet"))
    assert stopped.value.__cause__ is None  # else pydantic's text, which can quote rows, is printed too
    assert "SHUT" not in "".join(traceback.format_exception(stopped.value))


@pytest.mark.parametrize("fault", FAULTS)
def test_a_broken_public_table_leaves_the_services_without_added_rows(
    both: tuple[Path, Path], tmp_path: Path, fault: str
) -> None:
    spoil(both[0], fault)
    with pytest.raises(AddedActionsError):
        open_data(config_for(tmp_path), None, offline=True)
    ctx = open_data(config_for(tmp_path), None, offline=True, whatever_added=True)
    assert ctx.actions.read().empty
    assert ctx.added_problem is not None
    assert "No added row is used" in ctx.added_problem


def test_no_error_of_any_kind_stops_a_service(
    both: tuple[Path, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_a: object) -> None:
        raise RuntimeError("SHUT")

    monkeypatch.setattr(added_actions, "read_rows", broken)
    ctx = open_data(config_for(tmp_path), None, offline=True, whatever_added=True)
    assert ctx.added_problem == "RuntimeError. No added row is used"


def test_records_round_trip() -> None:
    pd.testing.assert_frame_equal(from_records(to_records(gci())), gci())
    assert to_records(gci())[0] == ["GCI", "2019-11-20", "split", 0.5427, 0.0]
    assert from_records([]).empty


@pytest.mark.parametrize(
    ("day", "kind", "size", "kept"),
    [
        (EX, "split", 0.5427, ["dividend"]),
        (date(2019, 11, 15), "split", 0.5427, ["dividend"]),  # three sessions before
        (date(2019, 11, 25), "split", 0.5427, ["dividend"]),  # and after
        (date(2019, 11, 14), "split", 0.5427, ["split", "dividend"]),
        (date(2019, 11, 26), "split", 0.5427, ["split", "dividend"]),
        (EX, "split", 0.5, ["dividend"]),
        (EX, "split", 0.48, ["dividend"]),  # 12% off, still the same split: never applied twice
        (EX, "dividend", 6.0, ["split"]),
        (date(2019, 11, 18), "dividend", 0.38, ["split", "dividend"]),  # the ordinary dividend before it
        (EX, "dividend", 0.38, ["split", "dividend"]),
        (EX, "other", 1.0, ["split", "dividend"]),
    ],
)
def test_the_vendors_own_row_wins(
    day: date, kind: str, size: float, kept: list[str], caplog: pytest.LogCaptureFixture
) -> None:
    theirs = row("GCI", day, kind) | {"amount" if kind == "dividend" else "ratio": size}
    listed = pd.DataFrame([theirs, row("X", EX, "dividend")], columns=list(ACTION_COLUMNS))
    added_actions._warn.cache_clear()
    with caplog.at_level(logging.WARNING):
        for _ in range(2):
            assert not_listed(gci(), listed, CAL)["kind"].tolist() == kept
    assert len(caplog.records) == 2 - len(kept)  # one warning, however often it is read
    if kind == "split" and len(kept) == 1:
        assert f"{size:g} there, 0.5427 here" in caplog.text


def test_a_spinoff_has_no_size_to_compare() -> None:
    ours = from_records([("GCI", EX, "spinoff", 1.0, 0.0)])
    listed = pd.DataFrame([row("GCI", EX, "spinoff") | {"ratio": 0.2}], columns=list(ACTION_COLUMNS))
    assert not_listed(ours, listed, CAL).empty


def test_joining_keeps_the_stores_order_and_both_frames() -> None:
    listed = pd.DataFrame([row("A", EX), row("Z", EX)], columns=list(ACTION_COLUMNS))
    got = with_added(listed, gci())
    assert list(zip(got["symbol"], got["kind"], strict=True)) == [
        ("A", "dividend"), ("GCI", "dividend"), ("GCI", "split"), ("Z", "dividend"),
    ]  # fmt: skip
    assert with_added(listed, empty_actions()) is listed
    assert with_added(empty_actions(), gci())["kind"].tolist() == ["dividend", "split"]


def test_added_rows_are_read_but_never_written_to_the_cache(tmp_path: Path) -> None:
    s = store(tmp_path, gci(), [row("GCI", date(2019, 3, 1)), row("X", date(2019, 3, 1), i="2")])
    s.ensure(["GCI", "X"], date(2019, 1, 1), date(2019, 12, 31))
    store_actions(s, pd.DataFrame([row("X", date(2019, 4, 1), i="3")], columns=list(ACTION_COLUMNS)))
    assert len(pd.read_parquet(s.path)) == 3
    assert len(s.read()) == 5
    assert len(s.listed()) == 3
    assert s.read(iter(["GCI"]))["kind"].tolist() == ["dividend", "dividend", "split"]
    assert len(s.added_in(["GCI", "X"])) == 2
    assert s.added_in(["X"]).empty
    band = InheritedActionStore(s, empty_actions())
    store_actions(band, pd.DataFrame([row("X", date(2019, 5, 1), i="4")], columns=list(ACTION_COLUMNS)))
    assert len(pd.read_parquet(s.path)) == 4
    assert len(band.read(["GCI"])) == 3
    with pytest.raises(ValueError, match="calendar"):
        ActionStore(tmp_path, s.manifest, None, added=gci())
    offline = ActionStore(tmp_path, s.manifest, None, added=gci(), calendar=CAL)
    with pytest.raises(CacheMissError):  # an added row doesn't make its symbol fetched
        offline.ensure(["NEW"], date(2019, 1, 1), date(2019, 12, 31))


def test_a_row_filed_under_the_old_ticker_counts_as_listed(tmp_path: Path) -> None:
    moved = pd.DataFrame([row("GCI", EX, "split", "9") | {"ratio": 0.5}], columns=list(ACTION_COLUMNS))
    band = InheritedActionStore(store(tmp_path, gci()), moved)
    assert band.read(["GCI"])["ratio"].tolist() == [1.0, 0.5]


def test_another_table_replaces_this_one_in_both_stores(tmp_path: Path) -> None:
    plain = store(tmp_path, gci())
    band = InheritedActionStore(plain, empty_actions())
    for s in (plain, band):
        assert s.replace_added(empty_actions(), CAL).read().empty
        assert len(s.read()) == 2
    assert band.replace_added(empty_actions(), CAL).base.read().empty


DAYS = [date(2019, 11, 18), date(2019, 11, 19), EX, date(2019, 11, 21)]
AFTER = 3.75 / 0.5427  # $10 before: $6.25 of it in cash, the rest in 0.5427 shares


def test_cash_and_shares_on_one_day_leave_the_adjusted_price_flat() -> None:
    actions = with_added(empty_actions(), gci())
    closes = pd.Series([10.0, 10.0, AFTER, AFTER], index=DAYS)
    factors = adjustment_factors(actions, closes, as_of=DAYS[3])
    assert list(closes * factors.price) == pytest.approx([AFTER] * 4)


def test_a_row_is_known_from_its_ex_date_on() -> None:
    """Point in time: the day before, prices are the same as without the row."""
    actions = with_added(empty_actions(), gci())
    closes = pd.Series([10.0, 10.0, AFTER, AFTER], index=DAYS)
    before = adjustment_factors(actions, closes.iloc[:2], as_of=DAYS[1])
    assert list(before.price) == [1.0, 1.0]
    assert list(adjustment_factors(actions, closes.iloc[:3], as_of=EX).price)[:2] != [1.0, 1.0]


def test_a_holder_gets_the_cash_for_the_old_shares_and_loses_nothing() -> None:
    """100 shares at $10: $625 and 54.27 shares at 6.9099 are worth the same $1,000."""
    bars = daily("GCI", DAYS, [10.0, 10.0, AFTER, AFTER])
    actions = with_added(empty_actions(), gci())
    script = Scripted(once(Order("GCI", Side.BUY, 100)))
    r = Backtest(script, bars, cost_model=FREE, actions=actions).run()
    assert r.portfolio.dividends == pytest.approx(625.0)
    assert r.equity["equity"].tolist() == pytest.approx([100_000.0] * 4)
