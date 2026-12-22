"""Tests for ticker -> CIK decisions: names, profiles, evidence families, reorganisations, ticker reuse."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from walkforward.data.cik_map import (
    CikMapper,
    Decision,
    Listing,
    MapConfig,
    Profile,
    Rename,
    agreement,
    docs_with_ticker,
    load_listing,
    load_renames,
    make_profile,
    name_key,
    same_name,
    segments,
)
from walkforward.data.sources.sec import SearchEntity

TODAY = date(2026, 12, 21)
OLD, NEW, OTHER = "0000000001", "0000000002", "0000000003"


# ---------------------------------------------------------------- listing files
def test_load_listing_csv_and_parquet(tmp_path: Path) -> None:
    df = pd.DataFrame(
        {
            "ticker": ["zz", "AA", "AA"],
            "first": ["2016-01-04", "2020-05-01", "2016-01-04"],
            "last": ["2017-01-03", "2021-01-04", "2018-01-02"],
            "uncertain_days": ["", "365", "0"],
            "note": ["x", "y", "z"],
        }
    )
    df.to_csv(tmp_path / "l.csv", index=False)
    rows = load_listing(tmp_path / "l.csv")
    assert [(r.ticker, r.first, r.uncertain_days) for r in rows] == [
        ("AA", date(2016, 1, 4), 0),
        ("AA", date(2020, 5, 1), 365),
        ("ZZ", date(2016, 1, 4), 0),
    ]
    dates = df[["ticker"]].assign(
        first=[date.fromisoformat(d) for d in df["first"]], last=[date.fromisoformat(d) for d in df["last"]]
    )
    dates.to_parquet(tmp_path / "l.parquet")
    assert [(r.ticker, r.last) for r in load_listing(tmp_path / "l.parquet")] == [
        (r.ticker, r.last) for r in rows
    ]


@pytest.mark.parametrize(
    ("text", "match"),
    [
        ("ticker,first\nA,2016-01-04\n", "missing columns"),
        ("ticker,first,last\nA,2016-01-04,2015-01-01\n", "before first"),
        ("ticker,first,last\nA,2016-01-04,2017-01-03\nA,2016-06-01,2018-01-02\n", "overlapping"),
    ],
)
def test_load_listing_rejects(tmp_path: Path, text: str, match: str) -> None:
    (tmp_path / "l.csv").write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match=match):
        load_listing(tmp_path / "l.csv")


# ---------------------------------------------------------------- names
@pytest.mark.parametrize(
    ("a", "b", "same"),
    [
        ("Vitamin Shoppe, Inc Common Stock", "VITAMIN SHOPPE, INC.", True),
        ("Polycom, Inc. - Common Stock", "POLYCOM INC", True),
        ("InterXion Holding N.V. Ordinary Shares (0.01 nominal value)", "InterXion Holding N.V.", True),
        ("Aetna Inc. Common Stock", "AETNA INC /PA/", True),
        ("Drew Industries Incorporated Common Stock ($0.01 Par Value)", "DREW INDUSTRIES Inc", True),
        ("Canoo Inc.  - Class A Common Stock", "Canoo Inc.", True),
        ("Meridian Bancorp, Inc. Common Stock", "MERIDIAN INTERSTATE BANCORP INC", False),
        ("First Data Corporation Class A", "First Horizon Corp", False),
        ("Apple Inc.", "Apple Hospitality REIT, Inc.", False),  # one shared word is not enough
        ("Allergan plc Ordinary Shares", "Allergan plc", True),
        ("", "Allergan plc", False),
    ],
)
def test_same_name(a: str, b: str, same: bool) -> None:
    assert same_name(a, b) is same
    assert same_name(b, a) is same


def test_name_key() -> None:
    assert name_key("The Company Inc") == "the company inc"  # nothing distinctive left: keep it all
    assert name_key("U.S. Physical Therapy, Inc.") == "us physical therapy"
    assert name_key("DBA Sempra Common Stock") == name_key("D/B/A Sempra") == "sempra"
    assert name_key("Bed Bath & Beyond, Inc. Common Stock") == "bed bath beyond"


# ---------------------------------------------------------------- profile
def page(*rows: tuple[str, str, str]) -> dict[str, Any]:
    return {
        "form": [r[0] for r in rows],
        "filingDate": [r[1] for r in rows],
        "primaryDocument": [r[2] for r in rows],
        "accessionNumber": [str(i) for i in range(len(rows))],
    }


def test_make_profile() -> None:
    main = {
        "name": "New Holdings Inc",
        "formerNames": [{"name": "Shell Inc"}],
        "tickers": ["ABC-B"],
        "filings": {
            "recent": page(
                ("4", "2021-06-01", "x.xml"),  # an ownership form outlives the company: not a report
                ("25-NSE", "2021-03-01", ""),
                ("10-Q", "2021-02-01", "ABC-20201231.htm"),
                ("8-K12B", "2020-03-02", "d1.htm"),
            ),
            "files": [{"name": "p1", "filingFrom": "2019-01-01", "filingTo": "2020-01-01"}],
        },
    }
    p = make_profile(NEW, main)
    assert p.names == ("New Holdings Inc", "Shell Inc")
    assert p.tickers == ("ABC.B",)
    assert (p.first_operating, p.last_operating) == (date(2019, 1, 1), date(2021, 2, 1))  # start estimated
    assert not p.complete
    assert p.delistings == (date(2021, 3, 1),)
    assert p.successions == (date(2020, 3, 2),)
    assert not p.foreign
    full = make_profile(NEW, main, [page(("S-4", "2019-01-01", ""), ("6-K", "2019-09-01", ""))])
    assert full.complete
    assert full.first_operating == date(2019, 9, 1)  # the S-4 is not a report
    empty = make_profile(OLD, {"filings": None})
    assert (empty.first_operating, empty.last_operating, empty.name) == (None, None, "")
    assert make_profile(OLD, {"filings": {"recent": page(("20-F", "2019-01-01", ""))}}).foreign


def profile(cik: str, name: str, first: str, last: str, **kw: Any) -> Profile:
    base: dict[str, Any] = {
        "former_names": (),
        "tickers": (),
        "delistings": (),
        "successions": (),
        "docs": (),
        "foreign": False,
        "complete": True,
    }
    return Profile(
        cik=cik,
        name=name,
        first_operating=date.fromisoformat(first),
        last_operating=date.fromisoformat(last),
        **{**base, **kw},
    )


def test_docs_with_ticker_ignores_filing_agents() -> None:
    day = date(2019, 5, 1)
    names = ["d612181d8k.htm", "d-20190501.htm", "abc-20190501.htm", "abc8-k.htm", "abcd-20190501.htm"]
    p = profile(OLD, "X", "2016-01-01", "2020-01-01", docs=tuple((day, n) for n in names))
    span = (date(2019, 1, 1), date(2019, 12, 31))
    assert docs_with_ticker(p, "ABC", *span) == 2
    assert docs_with_ticker(p, "D", *span) == 1  # Donnelley's d612181d8k.htm is not Dominion's
    assert docs_with_ticker(p, "FORM", *span) == 0
    assert docs_with_ticker(p, "ABC", date(2020, 1, 1), date(2020, 12, 31)) == 0


# ---------------------------------------------------------------- decisions
class FakeEvidence:
    """Evidence from dictionaries. Full text is keyed by ticker, optionally by the window's last year."""

    def __init__(self) -> None:
        self.run_rows: dict[str, list[tuple[str, date, date]]] = {}
        self.names: dict[str, list[tuple[date, str]]] = {}
        self.text: dict[tuple[str, int], list[SearchEntity]] = {}
        self.search: dict[str, list[tuple[str, str]]] = {}
        self.profiles: dict[str, Profile] = {}
        self.completed: dict[str, Profile] = {}
        self.closes: dict[str, pd.DataFrame] = {}
        self.other_tickers: dict[str, list[str]] = {}

    def add(self, *profiles: Profile) -> None:
        self.profiles.update({p.cik: p for p in profiles})

    def runs(self, ticker: str) -> list[tuple[str, date, date]]:
        return self.run_rows.get(ticker, [])

    def security_name(self, ticker: str, on: date) -> str | None:
        rows = [n for d, n in self.names.get(ticker, []) if d <= on]
        return rows[-1] if rows else None

    def security_names(self, ticker: str) -> list[tuple[date, str]]:
        return self.names.get(ticker, [])

    def full_text(self, ticker: str, start: date, end: date) -> list[SearchEntity]:
        assert start <= end
        return self.text.get((ticker, end.year), [])

    def tickers_of(self, cik: str) -> list[str]:
        return ["ABC", *self.other_tickers.get(cik, [])]

    def bars(self, ticker: str) -> pd.DataFrame | None:
        return self.closes.get(ticker)

    def companies_named(self, name: str) -> list[tuple[str, str]]:
        return self.search.get(name, [])

    def profile(self, cik: str, *, complete: bool = False) -> Profile | None:
        if complete and cik in self.completed:
            return self.completed[cik]
        return self.profiles.get(cik)


def day(text: str) -> date:
    return date.fromisoformat(text)


def decide(ev: FakeEvidence, first: str, last: str, slack: int = 0) -> Decision:
    listing = Listing("ABC", day(first), day(last), slack)
    return CikMapper(ev, MapConfig(), today=TODAY).decide(listing)


def windows(d: Decision) -> list[tuple[str, date | None, date | None, str]]:
    return [(m.cik, m.valid_from, m.valid_to, m.kind) for m in d.mappings]


def test_delisted_company_from_snapshot_and_form25() -> None:
    ev = FakeEvidence()
    ev.run_rows["ABC"] = [(OLD, day("2017-08-28"), day("2019-04-12"))]
    ev.add(profile(OLD, "Abacus Inc", "2005-01-01", "2016-08-01", delistings=(day("2016-10-05"),)))
    d = decide(ev, "2016-01-04", "2016-10-04")
    assert d.status == "mapped"
    assert not d.alive
    assert windows(d) == [(OLD, None, day("2016-10-04"), "single")]
    assert d.mappings[0].families == "sec_list+form25"


def test_one_kind_of_evidence_is_not_enough() -> None:
    ev = FakeEvidence()
    ev.run_rows["ABC"] = [(OLD, day("2017-08-28"), day("2019-04-12"))]
    ev.add(profile(OLD, "Abacus Inc", "2005-01-01", "2016-08-01", delistings=(day("2016-02-01"),)))
    d = decide(ev, "2016-01-04", "2016-10-04")  # the Form 25 is eight months early
    assert (d.status, d.mappings) == ("unresolved", ())
    assert d.reason == f"unconfirmed: {OLD} Abacus Inc (sec_list)"


def test_uncertain_last_bar_widens_the_form25_window() -> None:
    ev = FakeEvidence()
    ev.run_rows["ABC"] = [(OLD, day("2017-08-28"), day("2019-04-12"))]
    ev.add(profile(OLD, "Abacus Inc", "2005-01-01", "2016-01-15", delistings=(day("2016-02-01"),)))
    assert decide(ev, "2015-01-01", "2016-12-31").status == "unresolved"
    assert decide(ev, "2015-01-01", "2016-12-31", slack=365).status == "mapped"


def test_a_company_that_stopped_filing_before_the_bars_end_is_refused() -> None:
    ev = FakeEvidence()
    ev.run_rows["ABC"] = [(OLD, day("2017-08-28"), day("2019-04-12"))]
    ev.names["ABC"] = [(day("2015-01-01"), "Abacus Inc Common Stock")]
    ev.add(profile(OLD, "Abacus Inc", "2005-01-01", "2015-04-14"))
    d = decide(ev, "2016-01-04", "2018-10-04")
    assert d.status == "unresolved"
    assert "filing life does not fit" in d.reason
    ev.add(profile(OLD, "Abacus Inc", "2019-01-01", "2020-01-01"))  # began after the last bar
    assert "bars end 2018-10-04" in decide(ev, "2016-01-04", "2018-10-04").reason
    ev.add(Profile(OLD, "Abacus Inc", (), (), None, None, (), (), (), foreign=False, complete=True))
    assert "no operating reports" in decide(ev, "2016-01-04", "2018-10-04").reason
    ev.profiles.clear()
    assert "not on EDGAR" in decide(ev, "2016-01-04", "2018-10-04").reason


def test_fulltext_and_name_find_a_company_missing_from_snapshots() -> None:
    ev = FakeEvidence()
    ev.names["ABC"] = [(day("2023-10-02"), "Abacus Foods Co Common Stock")]
    ev.text[("ABC", 2025)] = [SearchEntity(OLD, "Abacus Foods Co", 9), SearchEntity(OTHER, "Buyer", 3)]
    ev.add(profile(OLD, "Abacus Foods Co", "2023-08-01", "2025-08-01"))
    d = decide(ev, "2023-10-02", "2025-09-26")
    assert (d.status, d.mappings[0].families) == ("mapped", "fulltext+name")
    ev.text[("ABC", 2025)] = [SearchEntity(OLD, "Abacus Foods Co", 4), SearchEntity(OTHER, "Buyer", 5)]
    assert decide(ev, "2023-10-02", "2025-09-26").reason == "no candidate"  # 5 of 9 is Buyer: unknown CIK
    ev.text[("ABC", 2025)] = [SearchEntity(OLD, "Abacus Foods Co", 2)]
    ev.names.clear()
    assert decide(ev, "2023-10-02", "2025-09-26").reason == "no candidate, no security name"


def test_a_merger_partner_is_not_the_company() -> None:
    """Its releases name the ticker and it is delisted the same day, but nothing says it held the ticker."""
    ev = FakeEvidence()
    ev.text[("ABC", 2021)] = [SearchEntity(OTHER, "Partner Bancorp", 30)]
    ev.add(profile(OTHER, "Partner Bancorp", "2015-01-01", "2021-11-01", delistings=(day("2021-11-01"),)))
    d = decide(ev, "2016-01-04", "2021-10-29")
    assert (d.status, d.reason) == ("unresolved", f"unconfirmed: {OTHER} Partner Bancorp (fulltext+form25)")


def test_company_search_by_name_needs_a_second_family() -> None:
    ev = FakeEvidence()
    ev.names["ABC"] = [(day("2015-07-10"), "Abacus Foods Co Common Stock")]
    ev.search["abacus foods"] = [(OTHER, "Abacus Mining Corp"), (OLD, "ABACUS FOODS CO")]
    ev.add(profile(OLD, "ABACUS FOODS CO", "2010-01-01", "2016-08-01", delistings=(day("2016-10-05"),)))
    d = decide(ev, "2016-01-04", "2016-10-04")
    assert (d.mappings[0].routes, d.mappings[0].families) == ("name", "name+form25")
    assert OTHER not in {c.cik for c in d.candidates}


def test_two_equal_candidates_stay_unresolved() -> None:
    ev = FakeEvidence()
    ev.names["ABC"] = [(day("2015-07-10"), "Abacus Foods Co")]
    ev.search["abacus foods"] = [(OLD, "Abacus Foods Co"), (NEW, "Abacus Foods Co")]
    docs = ((day("2026-02-01"), "abc-20251231.htm"),) * 2
    ev.add(
        profile(OLD, "Abacus Foods Co", "2005-01-01", "2026-11-01", docs=docs),
        profile(NEW, "Abacus Foods Co", "2005-01-01", "2026-11-01", docs=docs),
    )
    d = decide(ev, "2018-03-01", "2026-12-18")
    assert (d.status, d.alive) == ("unresolved", True)
    assert "ambiguous" in d.reason


def reorg() -> FakeEvidence:
    """A holding company (8-K12B on 2019-03-20) replaces the old registrant under the same ticker."""
    ev = FakeEvidence()
    ev.run_rows["ABC"] = [(OLD, day("2017-08-28"), day("2019-04-12")), (NEW, day("2019-05-04"), TODAY)]
    ev.names["ABC"] = [(day("2015-07-10"), "Abacus Company")]
    old_docs = tuple((day("2018-01-01") + timedelta(days=i), "abc-20180101.htm") for i in range(3))
    ev.add(
        profile(OLD, "OldCo Sub Corp", "1995-01-01", "2026-11-01", docs=old_docs),  # still files, as a unit
        profile(
            NEW, "Abacus Co", "2019-03-20", "2026-11-10", tickers=("ABC",), successions=(day("2019-03-20"),)
        ),
    )
    return ev


def test_holding_company_reorganisation_joins_both_ciks() -> None:
    d = decide(reorg(), "2016-01-04", "2026-12-18")
    assert d.status == "mapped"
    assert windows(d) == [(OLD, None, day("2019-03-19"), "reorg"), (NEW, day("2019-03-20"), None, "reorg")]


def test_reorganisation_seen_only_as_a_late_start() -> None:
    """No archived run for the old company: the gap before the successor's first report reveals it."""
    ev = reorg()
    ev.run_rows["ABC"] = [(NEW, day("2019-05-04"), TODAY)]
    ev.text[("ABC", 2019)] = [SearchEntity(OLD, "OldCo Sub Corp", 20)]
    d = decide(ev, "2016-01-04", "2026-12-18")
    assert windows(d) == [(OLD, None, day("2019-03-19"), "reorg"), (NEW, day("2019-03-20"), None, "reorg")]
    # Without the full text, the 8-K12B and the shared name are enough: the predecessor is its namesake.
    ev.text.clear()
    ev.search["abacus"] = [
        (NEW, "Abacus Co"),
        (OLD, "Abacus Co (old)"),
        ("0000000009", "Abacus Trust Co"),
        (OTHER, "Abacus Mining Corp"),
    ]
    ev.add(profile(OLD, "ABACUS CO", "1995-01-01", "2019-02-20"))
    assert windows(decide(ev, "2016-01-04", "2026-12-18"))[0][:3] == (OLD, None, day("2019-03-19"))
    # The successor may have been renamed since: its former names count.
    ev.search["abacus old name"] = [(OLD, "Abacus Old Name Corp")]
    ev.add(
        profile(OLD, "Abacus Old Name Corp", "1995-01-01", "2019-02-20"),
        replace(ev.profiles[NEW], former_names=("Abacus Old Name",)),
    )
    ev.search["abacus"] = [(NEW, "Abacus Co")]
    assert windows(decide(ev, "2016-01-04", "2026-12-18"))[0][:3] == (OLD, None, day("2019-03-19"))
    ev.search.clear()
    d = decide(ev, "2016-01-04", "2026-12-18")
    assert d.status == "partial"
    assert d.reason.startswith("no company before 2019-03-20")
    assert windows(d) == [(NEW, day("2019-03-20"), None, "reorg")]


def test_late_start_estimated_from_unread_pages_is_checked() -> None:
    ev = FakeEvidence()
    ev.run_rows["ABC"] = [(OLD, day("2017-08-28"), TODAY)]
    ev.names["ABC"] = [(day("2015-07-10"), "Abacus Company")]
    ev.add(profile(OLD, "Abacus Co", "2018-01-01", "2026-11-01", complete=False))
    ev.completed[OLD] = profile(OLD, "Abacus Co", "2001-01-01", "2026-11-01")
    d = decide(ev, "2016-01-04", "2026-12-18")
    assert (d.status, windows(d)) == ("mapped", [(OLD, None, None, "single")])


def test_the_current_holder_beats_a_company_with_more_evidence() -> None:
    ev = reorg()
    recent = ((day("2026-02-01"), "abc-20251231.htm"),) * 2
    ev.add(profile(OLD, "Abacus Company", "1995-01-01", "2026-11-01", docs=recent))
    assert decide(ev, "2016-01-04", "2026-12-18").mappings[-1].cik == NEW


def test_the_live_holder_needs_confirmation_too() -> None:
    """EDGAR says the ticker is NEW's today; the old company's stronger evidence can't outvote that."""
    ev = reorg()
    ev.names["ABC"] = [(day("2015-07-10"), "Something Else Inc")]
    d = decide(ev, "2016-01-04", "2026-12-18")
    assert d.status == "partial"  # the old company up to its last archived sighting, nothing after
    assert f"unconfirmed: {NEW}" in d.reason
    assert [m.cik for m in d.mappings] == [OLD]
    recent = ((day("2026-02-01"), "abc-20251231.htm"),) * 2  # now OLD alone would pass
    ev.add(profile(OLD, "OldCo Sub Corp", "1995-01-01", "2026-11-01", docs=recent))
    assert f"unconfirmed: {NEW}" in decide(ev, "2016-01-04", "2026-12-18").reason


def test_reused_ticker_gets_two_unrelated_companies() -> None:
    ev = FakeEvidence()
    ev.run_rows["ABC"] = [(OLD, day("2017-08-28"), day("2021-07-01")), (NEW, day("2024-08-02"), TODAY)]
    ev.names["ABC"] = [(day("2015-07-10"), "Abacus Foods"), (day("2024-07-01"), "Abyss Land Corp Class A")]
    ev.text[("ABC", 2021)] = [SearchEntity(OLD, "Abacus Foods", 12)]
    ev.add(
        profile(OLD, "Abacus Foods", "1995-01-01", "2026-11-01"),
        profile(NEW, "Abyss Land Corp", "2024-07-03", "2026-11-10"),
    )
    d = decide(ev, "2016-01-04", "2026-12-18")
    assert windows(d) == [(OLD, None, day("2021-07-01"), "reuse"), (NEW, day("2024-07-03"), None, "reuse")]


def test_a_bond_delisting_does_not_end_the_earlier_holder() -> None:
    ev = reorg()
    docs = tuple((day(f"2018-0{m}-01"), "abc-2018.htm") for m in range(1, 6))
    gone = (day("2017-10-02"),)
    ev.add(profile(OLD, "Abacus Company", "1995-01-01", "2026-11-01", docs=docs, delistings=gone))
    ev.profiles[NEW] = profile(NEW, "Abyss Land", "2019-03-20", "2026-11-10", tickers=("ABC",), docs=docs)
    ev.names["ABC"].append((day("2019-04-01"), "Abyss Land Corp"))
    ev.closes["ABC"] = bars(("2016-01-04", "2019-03-29", 40.0), ("2019-04-01", "2026-12-18", 12.0))
    assert windows(decide(ev, "2016-01-04", "2026-12-18"))[0] == (OLD, None, day("2019-03-29"), "reuse")
    ev.add(profile(OLD, "Abacus Company", "1995-01-01", "2026-11-01", docs=docs[:1], delistings=gone))
    assert windows(decide(ev, "2016-01-04", "2026-12-18"))[0] == (OLD, None, day("2017-10-02"), "reuse")


def test_stale_snapshot_ticker_is_not_an_earlier_holder() -> None:
    ev = FakeEvidence()
    ev.run_rows["ABC"] = [(OTHER, day("2017-08-28"), day("2019-04-12")), (NEW, day("2019-05-04"), TODAY)]
    ev.names["ABC"] = [(day("2015-07-10"), "Abacus Company")]
    ev.add(
        profile(OTHER, "Somebody Else", "1995-01-01", "2026-11-01"),
        profile(NEW, "Abacus Co", "1999-01-01", "2026-11-10"),
    )
    assert windows(decide(ev, "2016-01-04", "2026-12-18")) == [(NEW, None, None, "single")]
    ev.profiles.pop(OTHER)
    assert decide(ev, "2016-01-04", "2026-12-18").status == "mapped"
    ev.run_rows["ABC"][0] = (OTHER, day("2016-01-10"), day("2016-02-01"))  # too short a stretch to matter
    ev.add(profile(OTHER, "Somebody Else", "1995-01-01", "2026-11-01"))
    assert len(decide(ev, "2016-01-04", "2026-12-18").mappings) == 1


def test_only_the_first_holder_is_known() -> None:
    ev = FakeEvidence()
    ev.run_rows["ABC"] = [(OLD, day("2017-08-28"), day("2021-07-01"))]
    ev.names["ABC"] = [(day("2015-07-10"), "Abacus Foods")]
    ev.text[("ABC", 2021)] = [SearchEntity(OLD, "Abacus Foods", 12)]
    ev.add(profile(OLD, "Abacus Foods", "1995-01-01", "2022-01-05"))
    d = decide(ev, "2016-01-04", "2026-12-18")
    assert d.status == "partial"
    assert d.reason.startswith("no company after 2021-07-01")
    assert windows(d) == [(OLD, None, day("2021-07-01"), "single")]


def test_earlier_holder_that_starts_late_leaves_a_gap() -> None:
    ev = reorg()
    ev.add(
        profile(
            OLD,
            "Abacus Company",
            "2017-06-01",
            "2026-11-01",
            docs=((day("2018-01-01"), "abc-20180101.htm"),) * 2,
        )
    )
    d = decide(ev, "2016-01-04", "2026-12-18")
    assert (d.status, d.reason) == ("partial", "no company before 2017-06-01: no candidate")
    assert windows(d) == [
        (OLD, day("2017-06-01"), day("2019-03-19"), "reorg"),
        (NEW, day("2019-03-20"), None, "reorg"),
    ]


def bars(*stretches: tuple[str, str, float], volume: int = 50_000) -> pd.DataFrame:
    """Weekday bars at a constant close per (first, last, close) stretch."""
    parts = [
        pd.DataFrame({"close": close, "volume": volume}, index=pd.bdate_range(a, b).date)
        for a, b, close in stretches
    ]
    return pd.concat(parts)


def both_file_throughout() -> FakeEvidence:
    """Two long-standing companies; the ticker passed from one to the other, with no filing about it."""
    ev = reorg()
    ev.run_rows["ABC"] = [(OLD, day("2017-08-28"), day("2022-09-04")), (NEW, day("2022-10-03"), TODAY)]
    ev.names["ABC"].append((day("2022-12-30"), "Abyss Land Corp Common Stock"))
    ev.add(profile(NEW, "Abyss Land Corp", "2001-12-05", "2026-11-10", tickers=("ABC",)))
    ev.text[("ABC", 2022)] = [SearchEntity(OLD, "OldCo Sub Corp", 9)]
    return ev


def test_reused_ticker_whose_bars_break_shows_both_companies() -> None:
    ev = both_file_throughout()
    old = ("2016-01-04", "2022-08-19", 40.0)
    ev.closes["ABC"] = bars(old, ("2022-08-22", "2026-12-18", 12.0))  # a price jump
    assert windows(decide(ev, "2016-01-04", "2026-12-18")) == [
        (OLD, None, day("2022-08-19"), "reuse"),
        (NEW, day("2022-08-22"), None, "reuse"),
    ]
    ev.closes["ABC"] = bars(old, ("2022-10-03", "2026-12-18", 39.0))  # a hole
    assert windows(decide(ev, "2016-01-04", "2026-12-18"))[1][1] == day("2022-10-03")
    stale = bars(("2022-08-22", "2022-10-07", 40.0), volume=0)  # carried-forward prices
    ev.closes["ABC"] = pd.concat([bars(old), stale, bars(("2022-10-10", "2026-12-18", 39.0))])
    assert windows(decide(ev, "2016-01-04", "2026-12-18"))[1][1] == day("2022-10-10")


def test_reused_ticker_with_the_new_companys_own_history() -> None:
    """The bars are the new company's under its older ticker: the earlier company never owns them."""
    ev = both_file_throughout()
    ev.closes["ABC"] = bars(("2016-01-04", "2026-12-18", 40.0))
    ev.other_tickers[NEW] = ["NONE", "ABY"]
    ev.closes["ABY"] = bars(("2016-01-04", "2022-08-19", 40.0))
    assert windows(decide(ev, "2016-01-04", "2026-12-18")) == [(NEW, None, None, "single")]
    # Without a matching older ticker, unbroken bars could be either company's: neither gets them.
    ev.closes["ABY"] = bars(("2016-01-04", "2022-08-19", 41.0))
    d = decide(ev, "2016-01-04", "2026-12-18")
    assert (d.status, windows(d)) == ("partial", [(NEW, day("2022-12-30"), None, "single")])
    assert "bars may be" in d.reason
    del ev.closes["ABC"]  # no bars cached: the same
    ev.names["ABC"].pop()  # and no directory name: from the archived file's last sighting on
    ev.text[("ABC", 2026)] = [SearchEntity(NEW, "Abyss Land Corp", 9)]
    assert windows(decide(ev, "2016-01-04", "2026-12-18")) == [(NEW, day("2022-09-05"), None, "single")]


def test_a_spin_off_that_reported_before_trading_cannot_own_older_bars() -> None:
    ev = both_file_throughout()
    ev.closes["ABC"] = bars(("2016-01-04", "2026-12-18", 40.0))
    ev.add(replace(ev.profiles[NEW], first_operating=day("2022-05-02")))
    # From its first report to the first directory with its name, neither company gets the filings.
    assert windows(decide(ev, "2016-01-04", "2026-12-18")) == [
        (OLD, None, day("2022-05-01"), "reuse"),
        (NEW, day("2022-12-30"), None, "reuse"),
    ]


def test_unknown_earlier_company_is_left_out_not_guessed() -> None:
    """A directory named another company and the bars break after it: the holder starts at the break."""
    ev = both_file_throughout()
    ev.run_rows["ABC"] = ev.run_rows["ABC"][1:]  # nothing else points to the earlier company
    ev.text = {("ABC", 2026): [SearchEntity(NEW, "Abyss Land Corp", 9)]}
    ev.names["ABC"] = [
        (day("2017-06-08"), "Other Maker, Inc. Common Stock"),
        (day("2022-12-30"), "Abyss Land Corp Common Stock"),
    ]
    ev.closes["ABC"] = bars(("2016-01-04", "2019-06-28", 245.0), ("2020-03-02", "2026-12-18", 2.0))
    d = decide(ev, "2016-01-04", "2026-12-18")
    assert (d.status, windows(d)) == ("partial", [(NEW, day("2020-03-02"), None, "single")])
    assert "Other Maker" in d.reason
    ev.closes["ABC"] = bars(("2016-01-04", "2026-12-18", 40.0))  # one history: a fund had the ticker
    assert windows(decide(ev, "2016-01-04", "2026-12-18")) == [(NEW, None, None, "single")]
    ev.closes["ABC"] = bars(("2016-01-04", "2023-06-30", 40.0), ("2023-07-03", "2026-12-18", 4.0))
    assert decide(ev, "2016-01-04", "2026-12-18").status == "mapped"  # a jump under its own name
    del ev.closes["ABC"]
    assert decide(ev, "2016-01-04", "2026-12-18").status == "mapped"


def test_archive_before_2019_dates_a_change_loosely() -> None:
    ev = both_file_throughout()
    ev.run_rows["ABC"][0] = (OLD, day("2017-08-28"), day("2019-04-12"))
    ev.text[("ABC", 2017)] = [SearchEntity(OLD, "OldCo Sub Corp", 9)]
    ev.closes["ABC"] = bars(("2016-01-04", "2017-12-04", 40.0), ("2017-12-05", "2026-12-18", 90.0))
    ev.text[("ABC", 2019)] = [SearchEntity(OLD, "OldCo Sub Corp", 9)]
    assert windows(decide(ev, "2016-01-04", "2026-12-18"))[0] == (OLD, None, day("2017-12-04"), "reuse")


def test_three_companies_and_a_stretch_without_bars() -> None:
    """The first company was bought early in 2016; two years later an IPO took the ticker, then reorganised."""
    ev = reorg()
    ev.run_rows["ABC"].insert(0, (OTHER, day("2015-07-10"), day("2017-08-28")))
    ev.names["ABC"] = [(day("2015-07-10"), "First Holder"), (day("2018-01-19"), "Abacus Company")]
    docs = ((day("2018-06-01"), "abc-20180601.htm"),) * 2
    ev.add(
        profile(OTHER, "First Holder Inc", "1999-01-01", "2016-06-14", delistings=(day("2016-05-02"),)),
        profile(OLD, "Abacus Company", "2018-01-19", "2026-11-01", docs=docs),
    )
    d = decide(ev, "2016-01-04", "2026-12-18")
    assert (d.status, d.reason) == ("mapped", "")
    assert windows(d) == [
        (OTHER, None, day("2016-05-02"), "reuse"),
        (OLD, day("2018-01-19"), day("2019-03-19"), "reuse"),
        (NEW, day("2019-03-20"), None, "reorg"),
    ]


def test_agreement_judges_a_route_without_its_own_evidence() -> None:
    ev = FakeEvidence()
    ev.run_rows["ABC"] = [(OLD, day("2017-08-28"), day("2019-04-12"))]
    ev.names["ABC"] = [(day("2015-07-10"), "Abacus Inc")]
    ev.add(profile(OLD, "Abacus Inc", "2005-01-01", "2016-08-01", delistings=(day("2016-10-05"),)))
    good = decide(ev, "2016-01-04", "2016-10-04")  # sec_list + name + form25
    none = decide(FakeEvidence(), "2016-01-04", "2016-10-04")
    rows = [good, good, none]
    assert agreement(rows, lambda d: OLD, "sec_list") == (3, 2, 2)
    assert agreement(rows, lambda d: OTHER, "sec_list") == (3, 2, 0)
    assert agreement(rows, lambda d: None, "sec_list") == (0, 0, 0)
    ev.names.clear()
    assert agreement([decide(ev, "2016-01-04", "2016-10-04")], lambda d: OLD, "sec_list") == (1, 0, 0)


# ---------------------------------------------------------------- renames
def renamed(*rows: tuple[str, str, str]) -> list[Rename]:
    return [Rename(t, "ABC", day(a), day(b)) for t, a, b in rows]


def test_segments_follow_the_ticker_of_the_time() -> None:
    whole = Listing("ABC", day("2016-01-04"), day("2026-12-18"))
    assert segments(whole, [Rename("X", "OTHER", day("2016-01-04"), day("2020-01-02"))], 10) == [whole]
    rows = renamed(("MID", "2020-01-06", "2021-01-08"), ("OLDER", "2016-01-04", "2018-03-02"))
    assert [(x.ticker, x.first, x.last) for x in segments(whole, rows, 10)] == [
        ("OLDER", day("2016-01-04"), day("2018-03-02")),
        ("ABC", day("2018-03-03"), day("2020-01-05")),
        ("MID", day("2020-01-06"), day("2021-01-08")),
        ("ABC", day("2021-01-09"), day("2026-12-18")),
    ]
    # A few uncovered days are holidays, not another stretch; a rename inside another adds nothing.
    rows = renamed(("MID", "2016-01-08", "2026-12-17"), ("IN", "2017-01-03", "2018-01-03"))
    assert [(x.ticker, x.first) for x in segments(whole, rows, 10)] == [("MID", day("2016-01-08"))]


def two_tickers() -> FakeEvidence:
    """ABC's bars until 2022-06-30 traded as OLDT, whose company was OLD; then NEW took over under ABC."""
    ev = FakeEvidence()
    ev.run_rows["OLDT"] = [(OLD, day("2017-08-28"), day("2022-06-30"))]
    ev.run_rows["ABC"] = [(NEW, day("2022-08-01"), TODAY)]
    ev.names["OLDT"] = [(day("2016-02-01"), "Oldco Media, Inc. Common Stock")]
    ev.names["ABC"] = [(day("2022-08-01"), "Newco Papers Inc. Common Stock")]
    ev.add(
        profile(OLD, "Oldco Media Inc", "2001-01-01", "2022-05-10", delistings=(day("2022-07-01"),)),
        profile(NEW, "Newco Papers Inc", "2001-01-01", "2026-11-10", tickers=("ABC",)),
    )
    return ev


def decide_renamed(ev: FakeEvidence, rows: list[Rename]) -> Decision:
    listing = Listing("ABC", day("2016-01-04"), day("2026-12-18"))
    return CikMapper(ev, MapConfig(), today=TODAY).decide_renamed(listing, rows)


def test_renamed_bars_belong_to_the_earlier_tickers_company() -> None:
    ev = two_tickers()
    rows = renamed(("OLDT", "2016-01-04", "2022-06-30"))
    d = decide_renamed(ev, rows)
    assert (d.status, d.alive) == ("mapped", True)
    assert windows(d) == [
        (OLD, None, day("2022-06-30"), "single"),
        (NEW, day("2022-07-01"), None, "single"),
    ]
    assert {m.ticker for m in d.mappings} == {"ABC"}
    assert decide_renamed(ev, []) == decide(ev, "2016-01-04", "2026-12-18")


def test_renamed_company_keeps_one_mapping() -> None:
    ev = two_tickers()
    ev.run_rows["OLDT"] = [(NEW, day("2017-08-28"), day("2022-06-30"))]
    ev.names["OLDT"] = [(day("2016-02-01"), "Newco Papers Inc. Common Stock")]
    rows = renamed(("OLDT", "2016-01-04", "2022-06-30"))
    assert windows(decide_renamed(ev, rows)) == [(NEW, None, None, "single")]


def test_unmapped_earlier_ticker_needs_a_tie_to_the_company_after_it() -> None:
    ev = two_tickers()
    ev.run_rows["OLDT"] = []
    rows = renamed(("OLDT", "2016-01-04", "2022-06-30"))
    d = decide_renamed(ev, rows)  # the directories named another company
    assert (d.status, windows(d)) == ("partial", [(NEW, day("2022-07-01"), None, "single")])
    assert d.reason.startswith("as OLDT: ")
    ev.other_tickers[NEW] = ["OLDT"]
    assert windows(decide_renamed(ev, rows)) == [(NEW, None, None, "single")]
    ev.other_tickers = {}
    ev.names["OLDT"] = [(day("2016-02-01"), "Newco Papers Common Stock")]
    assert windows(decide_renamed(ev, rows)) == [(NEW, None, None, "single")]
    ev.names["OLDT"] = []
    assert decide_renamed(ev, rows).status == "partial"
    ev.run_rows["ABC"] = []
    ev.names["ABC"] = []
    assert decide_renamed(ev, rows).status == "unresolved"


def test_load_renames(tmp_path: Path) -> None:
    path = tmp_path / "r.csv"
    path.write_text("dropped,kept,start,end\noldt,ABC,2016-01-04,2022-06-30\n", encoding="utf-8")
    assert load_renames(path) == renamed(("OLDT", "2016-01-04", "2022-06-30"))
    pd.read_csv(path).to_parquet(tmp_path / "r.parquet")
    assert load_renames(tmp_path / "r.parquet") == load_renames(path)
    path.write_text("dropped,kept\nA,B\n", encoding="utf-8")
    with pytest.raises(ValueError, match="missing columns"):
        load_renames(path)
