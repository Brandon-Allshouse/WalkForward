"""The reserve: a fixed half of the mid and small caps, stable for good (SPEC §9.4)."""

from __future__ import annotations

import hashlib
import json
from datetime import date
from pathlib import Path

import pandas as pd
import pytest
import yaml

from tests.data.mock_api import REPO_ROOT
from walkforward.config import ReserveConfig, load_system_config
from walkforward.data import reserve
from walkforward.data.reserve import (
    ALWAYS,
    CIK,
    LISTS,
    NEVER,
    TICKER,
    Assignment,
    OpenHalf,
    ReserveError,
    Window,
    companies,
    company_key,
    draw,
    extend,
    extended,
    freeze,
    is_drawn,
    load_assignment,
    open_window,
    shown,
)

CONFIG = ReserveConfig(text="t", keep_open_months=2)
DAY = date(2026, 12, 22)
MONTHS = [date(2020, m, 1) for m in range(1, 13)]


def company_in(reserved: bool, skip: int = 0) -> str:
    """The nth CIK that the rule puts in a half, by the rule written out by hand."""
    found = (
        cik
        for cik in (f"{i:010d}" for i in range(1, 1000))
        if (hashlib.sha256(f"t|{cik}".encode()).hexdigest() < "8" + "0" * 63) == reserved
    )
    return [next(found) for _ in range(skip + 1)][-1]


CLOSED, FREE = company_in(True), company_in(False)
BOTH_CLOSED = company_in(True, 1)


def members(rows: list[tuple[str, date]]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["symbol", "effective_date"])


def write(root: Path, tables: dict[str, pd.DataFrame]) -> None:
    for rel, table in tables.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        table.to_parquet(root / rel)


@pytest.fixture
def root(tmp_path: Path) -> Path:
    """SHUT and its later ticker SHUX are reserved, OPEN isn't; NOCIK has no number."""
    band = members([("SHUT", MONTHS[0]), ("OPEN", MONTHS[0]), ("NOCIK", MONTHS[0])])
    write(
        tmp_path,
        {
            **dict.fromkeys(LISTS[2:], band),
            **dict.fromkeys(LISTS[:2], members([("OPEN", MONTHS[1]), ("SHUT", MONTHS[3])])),
            "earnings/tickers.parquet": pd.DataFrame({"ticker": ["SHUT", "OPEN"], "cik": [CLOSED, FREE]}),
            "universe/us_broad/renames.parquet": pd.DataFrame({"dropped": ["SHUX"], "kept": ["SHUT"]}),
        },
    )
    return tmp_path


def test_the_draw_by_hand() -> None:
    # printf 'walkforward reserve 2026-12-22|0000320193' | sha256sum: 62ca..., c1c4... and 0735...
    config = ReserveConfig()
    assert is_drawn("0000320193", config)
    assert not is_drawn("0000789019", config)
    assert is_drawn("ticker:SBNY", config)
    drawn = [is_drawn(f"{i:010d}", config) for i in range(4000)]
    assert 0.47 < sum(drawn) / len(drawn) < 0.53
    fewer = [is_drawn(f"{i:010d}", ReserveConfig(share=0.1)) for i in range(4000)]
    assert all(d for d, f in zip(drawn, fewer, strict=True) if f)
    assert 0.08 < sum(fewer) / len(fewer) < 0.12


def test_companies_join_what_belongs_together(root: Path) -> None:
    write(
        root,
        {
            "actions/actions.parquet": pd.DataFrame(
                {
                    "id": ["1", "1", "2", "3", "3"],
                    "symbol": ["OPEN", "OPNX", "OPEN", "OPEN", "NOCIK"],
                    "detail": ["name_changes"] * 3 + ["cash_dividends"] * 2,
                }
            ),
            "universe/us_broad/classes.parquet": pd.DataFrame({"dropped": ["NOCIB"], "kept": ["NOCIK"]}),
            # a second number of SHUT's company, and one of a company that was never on a list
            "earnings_broad/mapping.parquet": pd.DataFrame(
                {"ticker": ["SHUX", "ELSE"], "cik": ["0000009999", "0000008888"]}
            ),
        },
    )
    found = {company_key(g): {v for _, v in g} for g in companies(root)}
    assert found == {
        CLOSED: {"SHUT", "SHUX", CLOSED, "0000009999"},
        FREE: {"OPEN", "OPNX", FREE},
        "ticker:NOCIB": {"NOCIB", "NOCIK"},
    }


def test_no_lists_no_draw(tmp_path: Path) -> None:
    with pytest.raises(ReserveError, match="no membership tables"):
        companies(tmp_path)


def test_frozen_once_and_read_back(root: Path) -> None:
    with pytest.raises(ReserveError, match="a person draws it once"):
        load_assignment(root, CONFIG)
    made = freeze(root, CONFIG, DAY)
    names = load_assignment(root, CONFIG).names()
    assert names[TICKER, "SHUT"] == names[TICKER, "SHUX"] == names[CIK, CLOSED] == (CLOSED, True)
    assert names[TICKER, "OPEN"] == (FREE, False)
    with pytest.raises(ReserveError, match="drawn once"):
        freeze(root, CONFIG, DAY)
    # the date of the draw isn't part of the hash; the rule is
    assert draw(companies(root), date(2027, 1, 1), CONFIG).sha256 == made.sha256
    pinned = CONFIG.model_copy(update={"founding_sha256": made.founding_sha256})
    assert load_assignment(root, pinned).sha256 == made.sha256
    with pytest.raises(ReserveError, match="another rule"):
        load_assignment(root, CONFIG.model_copy(update={"text": "again"}))
    with pytest.raises(ReserveError, match=r"not the one that configs/system\.yaml names"):
        load_assignment(root, CONFIG.model_copy(update={"founding_sha256": "0"}))
    # a draw that isn't the configured one is not even stored
    (root / CONFIG.table).unlink()
    with pytest.raises(ReserveError, match="names"):
        freeze(root, CONFIG.model_copy(update={"founding_sha256": "0"}), DAY)
    assert not (root / CONFIG.table).exists()


def test_a_changed_table_is_refused(root: Path) -> None:
    made = freeze(root, CONFIG, DAY)
    flipped = made.table.assign(reserved=~made.table["reserved"])
    with pytest.raises(ReserveError, match="doesn't match its hash"):
        Assignment(flipped, made.batches, CONFIG).verify()
    with pytest.raises(ReserveError, match="recorded sizes"):
        Assignment(made.table.iloc[1:], made.batches, CONFIG).verify()


def test_new_links_never_move_a_company(root: Path) -> None:
    before = freeze(root, CONFIG, DAY)
    assert extend(root, CONFIG, DAY).sha256 == before.sha256  # nothing new, nothing written
    # a smaller number and a new ticker appear for OPEN, a number for NOCIK, and a new company
    write(
        root,
        {
            "earnings_broad/tickers.parquet": pd.DataFrame(
                {
                    "ticker": ["OPEN", "OPNX", "NOCIK", "NEWCO"],
                    "cik": ["0000000000", "0000000000", "0000007777", BOTH_CLOSED],
                }
            ),
            LISTS[3]: members([("NEWCO", MONTHS[5])]),
        },
    )
    after = extend(root, CONFIG, date(2027, 1, 4))
    old, new = before.names(), load_assignment(root, CONFIG).names()
    assert {k: new[k] for k in old} == old
    assert new[CIK, "0000000000"] == new[TICKER, "OPNX"] == (FREE, False)
    assert new[CIK, "0000007777"] == old[TICKER, "NOCIK"]
    assert new[TICKER, "NEWCO"] == (BOTH_CLOSED, True)
    assert after.founding_sha256 == before.founding_sha256
    assert [b["added"] for b in after.batches] == ["2026-12-22", "2027-01-04"]


def test_a_link_between_two_halves_is_closed_and_changes_neither() -> None:
    shut, free = {(TICKER, "SHUT"), (CIK, CLOSED)}, {(TICKER, "OPEN"), (CIK, FREE)}
    old = draw([shut, free], DAY, CONFIG)
    new = extended(old, [shut | free | {(TICKER, "MERGED")}], DAY).names()
    assert new[TICKER, "MERGED"] == (CLOSED, True)
    assert (new[TICKER, "SHUT"], new[TICKER, "OPEN"]) == ((CLOSED, True), (FREE, False))


@pytest.mark.parametrize(
    ("large", "window"),
    [
        ([], NEVER),
        ([4], Window(date(2020, 4, 1), date(2020, 6, 30))),  # April, and two months more
        ([4, 6], Window(date(2020, 4, 1), date(2020, 8, 31))),  # one month out: no gap
        ([4, 7], Window(date(2020, 4, 1), date(2020, 6, 30))),  # July comes after the end: closed for good
        ([1, 2], Window(date.min, date(2020, 4, 30))),  # on the first list: open from the start
        ([10, 11], Window(date(2020, 10, 1), date.max)),  # the end isn't known yet
    ],
)
def test_the_window_of_a_company_that_becomes_large(large: list[int], window: Window) -> None:
    assert open_window([MONTHS[m - 1] for m in large], MONTHS, 2) == window


def test_the_window_never_tells_the_future() -> None:
    """What is open on a day is the same with the lists of that day and with all later ones."""
    large = [MONTHS[i] for i in (2, 3, 5, 9, 10)]
    whole = open_window(large, MONTHS, 2)
    for n in range(1, len(MONTHS) + 1):
        then = open_window([d for d in large if d <= MONTHS[n - 1]], MONTHS[:n], 2)
        assert [then.holds(d) for d in MONTHS[:n]] == [whole.holds(d) for d in MONTHS[:n]]


def test_what_a_host_script_gets(root: Path) -> None:
    with pytest.raises(ReserveError, match="freeze"):
        OpenHalf.load(root, CONFIG)
    # twelve list months, so that the end of SHUT's window is known
    write(root, {LISTS[2]: members([("SHUT", m) for m in MONTHS] + [("OPEN", MONTHS[0])])})
    freeze(root, CONFIG, DAY)
    half = OpenHalf.load(root, CONFIG)
    assert half.window("OPEN") == ALWAYS
    assert half.window("SHUT") == half.window("SHUX") == Window(date(2020, 4, 1), date(2020, 6, 30))
    assert half.window_of_cik(CLOSED) == half.window("SHUT")
    assert half.window("NOBODY") == NEVER  # not assigned yet
    # numbers that no table has: by the rule
    assert half.window_of_cik(BOTH_CLOSED) == NEVER
    assert half.window_of_cik(company_in(False, 1)) == ALWAYS
    band = pd.read_parquet(root / LISTS[2])
    assert half.members(LISTS[2], band)["symbol"].tolist() == ["OPEN"]
    large = members([("SHUT", MONTHS[3]), ("SHUT", MONTHS[8]), ("OPEN", MONTHS[8])])
    assert half.members(LISTS[1], large).index.tolist() == [0, 2]
    events = pd.DataFrame(
        {
            "symbol": ["OPEN", "SHUT", "SHUT", "SHUT", "SHUT"],
            "cik": [FREE] + [CLOSED] * 4,
            "day": [date(2020, 1, 5), date(2020, 3, 31), date(2020, 4, 1), date(2020, 6, 30), None],
            "known": pd.to_datetime(
                ["2020-01-05", "2020-04-02", "2020-04-02", "2020-07-01", "NaT"], utc=True
            ),
        }
    )
    assert half.rows(events, "day").index.tolist() == [0, 2, 3]
    assert half.rows(events, "day", "known", symbol="cik").index.tolist() == [0, 2]
    assert half.counts()["companies"] == 3


def test_a_number_newer_than_the_table_goes_by_its_ticker(root: Path) -> None:
    made = freeze(root, CONFIG, DAY)
    links = [("SHUT", FREE), ("OPEN", "0000000000"), ("SHUT", "0000000000"), ("NOBODY", "0000005555")]
    half = OpenHalf(made, {}, links)
    assert half.window_of_cik(FREE) == ALWAYS  # stored: a later link changes nothing
    assert half.window_of_cik("0000000000") == NEVER  # of both halves: closed
    assert half.assigned == {"SHUT", "SHUX", "OPEN", "NOCIK"}


def test_how_many_tickers_a_public_list_gives_away(root: Path) -> None:
    drawn = freeze(root, CONFIG, DAY)
    assert shown(drawn, ["OPEN", "SPY"], funds=["SPY"]) == 0
    assert shown(drawn, ["SHUT", "SHUX", "OPEN", "SPY"], funds=["SPY"]) == 2  # also under a later ticker
    assert shown(drawn, ["NEW", "NEW"], funds=["SPY"]) == 1  # without a half: closed
    assert shown(drawn, ["SHUT"], funds=["SHUT"]) == 1  # the list decides, if it has the ticker


def test_command(root: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    system = load_system_config()
    data = system.data.model_copy(update={"root": root})
    system = system.model_copy(update={"reserve": CONFIG, "data": data})
    monkeypatch.setattr(reserve, "load_system_config", lambda: system)
    monkeypatch.chdir(root)
    (root / "configs").mkdir()
    public = root / "configs" / "added_actions.yaml"
    public.write_text("actions: []\n", encoding="utf-8")
    fixed = public.with_name("dividend_corrections.yaml")
    fixed.write_text("corrections: []\n", encoding="utf-8")
    losses = '{"known_losses": {}}'
    (root / "configs" / "universe").mkdir()
    text = (REPO_ROOT / "configs/universe/us_broad.yaml").read_text(encoding="utf-8")
    broad = json.dumps(yaml.safe_load(text) | {"endings": json.loads(losses)}, default=str)
    (root / "configs" / "universe" / "us_broad.yaml").write_text(broad, encoding="utf-8")
    assert reserve.main(["check"]) == 2
    assert "no reserve table" in capsys.readouterr().out
    assert reserve.main(["freeze", "--root", str(root)]) == 0
    assert "of 3 companies reserved" in capsys.readouterr().out
    assert reserve.main(["extend"]) == 0
    assert OpenHalf.load().assignment.batches[0]["rows"] == 6
    capsys.readouterr()
    row = "  - {symbol: %s, ex_date: 2020-03-02, kind: spinoff, evidence: proven, source: 'https://e.com', note: n}\n"
    public.write_text("actions:\n" + row % "OPEN" + row % "SPY", encoding="utf-8")
    assert reserve.main(["check"]) == 2  # research would stop: the second file isn't in place
    assert "added_actions.yaml is missing" in capsys.readouterr().out
    second = (root / CONFIG.table).with_name("added_actions.yaml")
    second.write_text("actions:\n" + row.replace("spinoff", "wrong") % "SHUX", encoding="utf-8")
    assert reserve.main(["check"]) == 2
    assert "SHUX" not in capsys.readouterr().out
    second.write_text("actions:\n" + row % "SHUX", encoding="utf-8")
    second.with_name("known_losses.yaml").write_text(losses, encoding="utf-8")
    assert reserve.main(["check"]) == 2
    assert "dividend_corrections.yaml is missing" in capsys.readouterr().out
    second.with_name(fixed.name).write_text("corrections: []\n", encoding="utf-8")
    assert reserve.main(["check"]) == 0
    paid = "  - {symbol: SHUX, ex_date: 2020-03-02, paid: [], evidence: proven, source: 'https://e.com', note: n}\n"
    fixed.write_text("corrections:\n" + paid, encoding="utf-8")
    capsys.readouterr()
    assert reserve.main(["check"]) == 2
    out = capsys.readouterr().out
    assert "1 tickers in configs/dividend_corrections.yaml belong to the reserve" in out
    assert "SHUX" not in out
    fixed.write_text("corrections: []\n", encoding="utf-8")
    public.write_text("actions:\n" + row % "OPEN" + row % "SHUX" + row % "NEW", encoding="utf-8")
    capsys.readouterr()
    assert reserve.main(["check"]) == 2
    out = capsys.readouterr().out
    assert "2 tickers in configs/added_actions.yaml belong to the reserve" in out
    assert "SHUX" not in out  # a number, never a name


def test_the_known_losses_of_a_company_belong_to_its_half(
    root: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A row is public if its company was open on the last session (SHUT: from 2020-04, large then)."""
    system = load_system_config()
    data = system.data.model_copy(update={"root": root})
    system = system.model_copy(update={"reserve": CONFIG, "data": data})
    monkeypatch.setattr(reserve, "load_system_config", lambda: system)
    monkeypatch.chdir(root)
    folder = (root / CONFIG.table).parent
    broad = root / "configs" / "universe" / "us_broad.yaml"
    broad.parent.mkdir(parents=True)
    (root / "configs" / "added_actions.yaml").write_text("actions: []\n", encoding="utf-8")
    (root / "configs" / "dividend_corrections.yaml").write_text("corrections: []\n", encoding="utf-8")
    row = "%s: {last_session: %s, loss: 0, note: n}"

    def check(public: list[tuple[str, str]], second: list[tuple[str, str]]) -> tuple[int, str]:
        known = {"known_losses": yaml.safe_load("\n".join(row % r for r in public)) or {}}
        text = (REPO_ROOT / "configs/universe/us_broad.yaml").read_text(encoding="utf-8")
        config = yaml.safe_load(text) | {"endings": known}
        broad.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
        own = yaml.safe_load("\n".join(row % r for r in second)) or {}
        text = yaml.safe_dump({"known_losses": own}, sort_keys=False)
        (folder / "known_losses.yaml").write_text(text, encoding="utf-8")
        capsys.readouterr()
        return reserve.main(["check"]), capsys.readouterr().out

    broad.write_text("", encoding="utf-8")
    assert reserve.main(["freeze"]) == 0
    (folder / "added_actions.yaml").write_text("actions: []\n", encoding="utf-8")
    (folder / "dividend_corrections.yaml").write_text("corrections: []\n", encoding="utf-8")
    closed, opened = ("SHUT", "2020-03-31"), ("SHUT", "2020-04-01")
    assert check([("OPEN", "2020-03-02"), opened], [("SHUX", "2020-03-31")])[0] == 0
    code, out = check([("OPEN", "2020-03-02"), closed, ("NEW", "2020-03-02")], [])
    assert code == 2
    assert "2 known_losses in configs/universe/us_broad.yaml belong to the reserve (rows 2, 3)" in out
    assert "SHUT" not in out
    code, out = check([], [closed, ("OPEN", "2020-03-02"), ("SHUX", "2020-04-01")])
    assert code == 2
    assert "2 known_losses beside the reserve list are of open companies (rows 2, 3)" in out
    assert "OPEN" not in out
    (folder / "known_losses.yaml").unlink()
    assert reserve.main(["check"]) == 2
    assert "known_losses.yaml is missing" in capsys.readouterr().out
