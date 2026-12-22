"""Tests for the broad earnings store: evidence cache, mapping files, sharded fetch, coverage (mocked HTTP)."""

from __future__ import annotations

import gzip
import json
import os
from datetime import UTC, date, datetime, timedelta
from itertools import pairwise
from pathlib import Path
from typing import Any

import httpx
import pandas as pd
import pytest

from tests.data.mock_api import REPO_ROOT, MockSecApi, filing
from tests.data.sources.test_sec import make_source
from walkforward.config import load_config
from walkforward.data.cik_map import Listing, MapConfig
from walkforward.data.earnings import (
    CikOverride,
    EarningsConfig,
    EarningsStore,
    fetch_earnings,
    load_earnings_config,
)
from walkforward.data.earnings_broad import (
    BroadConfig,
    CachedSource,
    CikFixes,
    EvidenceCache,
    NotCachedError,
    consolidate,
    coverage_by_end,
    coverage_by_year,
    decisions_frame,
    fetch_broad,
    load_broad_config,
    load_names,
    manual_overrides,
    map_listings,
    mapping_frame,
    open_archive,
    to_overrides,
)
from walkforward.data.sources import sec_archive
from walkforward.data.sources.base import SourceError
from walkforward.data.sources.sec_archive import TickerArchive

NOW = datetime(2024, 3, 15, 12, tzinfo=UTC)
TODAY = NOW.date()
OLD, NEW, DEAD = "0000000001", "0000000002", "0000000003"
FAR = pd.Timestamp("2100-01-01", tz="UTC")


def quarterlies(prefix: str, days: list[str], **kw: Any) -> list[dict[str, str]]:
    return [filing(f"{prefix}-{d}", "8-K", d, f"{d}T21:30:00.000Z", **kw) for d in days]


def api() -> MockSecApi:
    """ABC reorganised from OLD into NEW on 2020-03-02; XYZ (DEAD) was delisted in June 2018."""
    a = MockSecApi(
        {
            OLD: (
                "Abacus Co",
                [],
                quarterlies("o", ["2019-08-01", "2020-01-30", "2023-05-01"]),  # still files, as a subsidiary
                [quarterlies("p", ["2016-02-01", "2017-02-01"])],
            ),
            NEW: (
                "Abacus Holdings Inc",
                ["ABC"],
                [
                    filing("n-0", "8-K12B", "2020-03-02", "2020-03-02T13:00:00.000Z", "8.01"),
                    *quarterlies("n", ["2020-05-01", "2024-01-31"]),
                ],
                [],
            ),
            DEAD: (
                "Xylo Inc",
                [],
                [
                    *quarterlies("x", ["2016-05-02", "2018-05-01"], doc="xyz-8k.htm"),
                    filing("x-25", "25-NSE", "2018-06-05", "2018-06-05T13:00:00.000Z", ""),
                ],
                [],
            ),
        }
    )
    a.full_text = {"XYZ": [(DEAD, "XYLO INC", 6), (DEAD, "Xylo Inc", 2)], "ABC": [(NEW, "Abacus (ABC)", 9)]}
    return a


LISTINGS = [
    Listing("ABC", date(2016, 1, 4), date(2024, 3, 14)),
    Listing("GONE", date(2016, 1, 4), date(2017, 3, 14)),
    Listing("XYZ", date(2016, 1, 4), date(2018, 6, 1)),
]
NAMES = pd.DataFrame(
    [("ABC", "2015-07-10", "Abacus Co Common Stock"), ("ABC", "2020-04-01", "Abacus Holdings Inc")],
    columns=["ticker", "date", "name"],
)


def snapshot_file(root: Path, stamp: str, rows: list[tuple[str, str]]) -> None:
    path = root / "snapshots" / f"{stamp}.json.gz"
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {str(i): {"ticker": t, "cik_str": c, "title": t} for i, (t, c) in enumerate(rows)}
    path.write_bytes(gzip.compress(json.dumps(data).encode()))


def evidence(root: Path, mock: MockSecApi | None, **kw: Any) -> EvidenceCache:
    snapshot_file(root, "20170828000000", [("ABC", OLD), ("XYZ", DEAD)])
    snapshot_file(root, "20240105000000", [("ABC", NEW)])
    return EvidenceCache(root, make_source(mock) if mock else None, names=NAMES, now=lambda: NOW, **kw)


# ---------------------------------------------------------------- config
def test_repo_configs_load() -> None:
    cfg = load_broad_config(REPO_ROOT / "configs" / "earnings_broad.yaml")
    base = load_earnings_config(REPO_ROOT / "configs" / "earnings.yaml")
    assert cfg == BroadConfig()
    assert cfg.store_dir != base.store_dir  # the nightly job's store is never touched


def test_cik_fixes_replace_whole_tickers(tmp_path: Path) -> None:
    fixes = tmp_path / "fixes.yaml"
    base = EarningsConfig(cik_overrides=[CikOverride(ticker="A", cik=1), CikOverride(ticker="B", cik=2)])
    cfg = BroadConfig(cik_fixes=fixes)
    assert manual_overrides(cfg, base) == base.cik_overrides
    fixes.write_text(
        "cik_overrides:\n  - {ticker: B, cik: 3, valid_to: 2020-01-01}\n  - {ticker: B, cik: 4, "
        "valid_from: 2020-01-02}\n",
        encoding="utf-8",
    )
    assert [(o.ticker, int(o.cik)) for o in manual_overrides(cfg, base)] == [("A", 1), ("B", 3), ("B", 4)]


def test_repo_cik_fixes_give_each_day_one_company() -> None:
    cfg = load_broad_config(REPO_ROOT / "configs" / "earnings_broad.yaml")
    base = load_earnings_config(REPO_ROOT / "configs" / "earnings.yaml")
    cfg = cfg.model_copy(update={"cik_fixes": REPO_ROOT / cfg.cik_fixes})
    fixes = load_config(cfg.cik_fixes, CikFixes).cik_overrides
    everything = [*base.cik_overrides, *fixes]
    assert not {o.ticker for o in base.cik_overrides} & {o.ticker for o in fixes}  # one place per ticker
    for ticker in {o.ticker for o in everything}:
        rows = sorted(
            (o.valid_from or date.min, o.valid_to or date.max) for o in everything if o.ticker == ticker
        )
        assert all(a[1] < b[0] for a, b in pairwise(rows)), ticker
    xom = [(int(o.cik), o.valid_from, o.valid_to) for o in manual_overrides(cfg, base) if o.ticker == "XOM"]
    assert xom == [(34088, None, date(2026, 6, 30)), (2115436, date(2026, 7, 1), None)]
    # The nightly refresh reads only configs/earnings.yaml, so a fix for a large-cap ticker belongs there.
    assert [o for o in base.cik_overrides if o.ticker == "XOM"]


def test_bars_and_tickers_of(tmp_path: Path) -> None:
    folder = tmp_path / "bars" / "symbol=ABC"
    folder.mkdir(parents=True)
    ts = pd.DatetimeIndex(["2020-01-03 05:00", "2020-01-02 05:00"], tz="UTC", name="timestamp")
    df = pd.DataFrame({"open": 1.0, "close": [2.0, 1.0], "volume": [20, 10]}, index=ts)
    df.to_parquet(folder / "indexed.parquet")
    ev = EvidenceCache(tmp_path / "evidence", None, bars_dir=tmp_path / "bars")
    got = ev.bars("ABC")
    assert got is not None
    assert list(got.index) == [date(2020, 1, 2), date(2020, 1, 3)]
    assert list(got["close"]) == [1.0, 2.0]
    assert ev.bars("NONE") is None
    assert EvidenceCache(tmp_path / "evidence", None).bars("ABC") is None
    online = EvidenceCache(tmp_path / "evidence", make_source(api()))
    assert online.tickers_of(NEW) == ["ABC"]
    assert online.tickers_of("0000099999") == []


def test_open_archive_never_sends_the_contact_email() -> None:
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(200, json=[])

    client = open_archive(
        BroadConfig(), EarningsConfig(contact_email="me@example.org"), transport=httpx.MockTransport(handler)
    )
    assert client.stamps() == []
    assert "@" not in seen[0].headers["User-Agent"]


def test_load_names(tmp_path: Path) -> None:
    pd.DataFrame({"ticker": ["A", "B"], "date": ["2020-01-01"] * 2, "name": ["Alpha", " "]}).to_csv(
        tmp_path / "n.csv", index=False
    )
    assert list(load_names(tmp_path / "n.csv")["ticker"]) == ["A"]
    NAMES.to_parquet(tmp_path / "n.parquet")
    assert len(load_names(tmp_path / "n.parquet")) == 2
    (tmp_path / "bad.csv").write_text("ticker\nA\n", encoding="utf-8")
    with pytest.raises(ValueError, match="missing columns"):
        load_names(tmp_path / "bad.csv")


# ---------------------------------------------------------------- evidence cache
def test_update_snapshots_resumes_and_skips_bad_copies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sec_archive, "MIN_ROWS", 1)
    good = {"0": {"cik_str": 1, "ticker": "ABC", "title": "Abacus"}}

    class Archive(TickerArchive):
        def __init__(self) -> None:
            self.asked: list[str] = []

        def stamps(self) -> list[str]:
            return ["20170828000000", "20171001000000"]

        def snapshot(self, stamp: str) -> pd.DataFrame:
            self.asked.append(stamp)
            if stamp.startswith("201710"):
                raise SourceError("not a ticker file")
            return sec_archive.parse_snapshot(good)

    cache = EvidenceCache(tmp_path, None)
    assert cache.runs("ABC") == []
    archive = Archive()
    lines: list[str] = []
    assert cache.update_snapshots(archive, lines.append) == 1
    assert cache.runs("ABC") == [(OLD, date(2017, 8, 28), date(2017, 8, 28))]
    assert any("not a ticker file" in line for line in lines)
    assert cache.update_snapshots(archive, lines.append) == 0
    assert archive.asked == ["20170828000000", "20171001000000", "20171001000000"]


def test_answers_are_cached_on_disk_and_offline_refuses_to_guess(tmp_path: Path) -> None:
    mock = api()
    span = (date(2016, 1, 4), date(2018, 6, 1))
    first = evidence(tmp_path, mock)
    found = first.full_text("XYZ", *span)
    assert [(e.cik, e.name, e.count) for e in found] == [(DEAD, "XYLO INC", 8)]  # two spellings, one company
    first.companies_named("Xylo")
    first.full_text("XYZ", span[0], date(2018, 6, 20))  # the same month: no new request
    assert len(mock.requests) == 2
    with (tmp_path / "fulltext.jsonl").open("a", encoding="utf-8") as f:
        f.write('{"key": "cut sho')  # a crash mid-write
    offline = evidence(tmp_path, None)
    assert offline.full_text("XYZ", *span) == found
    assert offline.companies_named("Xylo") == [(DEAD, "Xylo Inc")]
    with pytest.raises(NotCachedError):
        offline.companies_named("Other")
    with pytest.raises(NotCachedError):
        offline.profile(DEAD)


def test_submissions_cache_expires(tmp_path: Path) -> None:
    mock = api()
    cache = evidence(tmp_path, mock, max_age=timedelta(days=7))
    assert cache.submissions("99") is None  # not on EDGAR: remembered too
    assert cache.submissions("99") is None
    assert cache.profile("99") is None
    assert len(mock.requests) == 1
    path = tmp_path / "submissions" / f"CIK{OLD}.json.gz"
    cache.submissions(OLD)
    for age_days, requests in ((1, 2), (8, 3)):
        stamp = (NOW - timedelta(days=age_days)).timestamp()
        os.utime(path, (stamp, stamp))
        cache.submissions(OLD)
        assert len(mock.requests) == requests
    p = cache.profile(OLD, complete=True)
    assert p is not None
    assert p.first_operating == date(2016, 2, 1)
    assert cache.submissions_page(f"CIK{OLD}-submissions-009.json") is None  # listed pages can be missing


def test_security_name_is_the_latest_known_on_the_day(tmp_path: Path) -> None:
    cache = evidence(tmp_path, None)
    assert cache.security_name("ABC", date(2019, 1, 1)) == "Abacus Co Common Stock"
    assert cache.security_name("ABC", date(2021, 1, 1)) == "Abacus Holdings Inc"
    assert cache.security_name("ABC", date(2010, 1, 1)) == "Abacus Co Common Stock"  # none earlier: the first
    assert cache.security_name("NOPE", date(2019, 1, 1)) is None


# ---------------------------------------------------------------- mapping and fetch
def test_map_then_fetch_end_to_end(tmp_path: Path) -> None:
    mock, root = api(), tmp_path / "broad"
    lines: list[str] = []
    cache = evidence(root / "evidence", mock)
    decisions, report = map_listings(
        root, LISTINGS, cache, MapConfig(), today=TODAY, progress=lines.append, progress_every=2
    )
    assert (report.mapped, report.partial, report.unresolved, report.failed) == (2, 0, 1, [])
    assert "mapped 2 of 3 listings" in lines
    mapping = pd.read_parquet(root / "mapping.parquet")
    assert mapping[["ticker", "cik", "kind"]].values.tolist() == [
        ["ABC", OLD, "reorg"],
        ["ABC", NEW, "reorg"],
        ["XYZ", DEAD, "single"],
    ]
    # Offline, from the cache alone, the decisions are the same.
    again, _ = map_listings(root, LISTINGS, evidence(root / "evidence", None), MapConfig(), today=TODAY)
    assert decisions_frame(again).equals(decisions_frame(decisions))

    asked = len(mock.requests)
    source = CachedSource(make_source(mock), cache)
    overrides = to_overrides(mapping, [], ["ABC", "XYZ", "GONE"])
    kw: dict[str, Any] = {"shards": 2, "refresh_after": timedelta(hours=20), "now": lambda: NOW}
    done = fetch_broad(root, source, overrides, progress=lines.append, **kw)
    assert (done.tickers, done.ciks, done.new_filings) == (2, 3, 9)
    # The mapping already read every index: only OLD's older page is new.
    assert mock.paths()[asked:] == [f"/submissions/CIK{OLD}-submissions-001.json"]
    store = EarningsStore(root)
    rows = store.read(FAR)
    abc = rows[rows["ticker"] == "ABC"]
    # OLD's 2023 filing (as a subsidiary) is stored but not ABC's; each side of the change has its CIK.
    assert list(abc["accession"]) == [
        "p-2016-02-01", "p-2017-02-01", "o-2019-08-01", "o-2020-01-30", "n-2020-05-01", "n-2024-01-31",
    ]  # fmt: skip
    assert set(store.manifest()["ciks"]) == {OLD, NEW, DEAD}
    assert fetch_broad(root, source, overrides, **kw).skipped_ciks == 3
    pd.testing.assert_frame_equal(store.read(FAR), rows)

    # The same companies through the large-cap fetch give identical point-in-time rows.
    plain = EarningsStore(tmp_path / "plain")
    fetch_earnings(plain, make_source(api()), ["ABC", "XYZ"], overrides=overrides, now=lambda: NOW)
    pd.testing.assert_frame_equal(plain.read(FAR), rows)
    early = pd.Timestamp("2020-02-01T00:00:00Z")
    assert store.read(early)["available_at"].max() <= early

    # A company no longer mapped disappears from the store when it is rebuilt.
    fetch_broad(root, source, [o for o in overrides if o.ticker == "XYZ"], **kw)
    assert set(store.read(FAR)["ticker"]) == {"XYZ"}


def test_map_listings_reports_failures_and_goes_on(tmp_path: Path) -> None:
    mock = api()
    cache = evidence(tmp_path, mock)
    mock.fail_with = [500, 500, 500]  # the first search fails for good
    decisions, report = map_listings(tmp_path, LISTINGS, cache, MapConfig(), today=TODAY)
    assert report.failed == ["ABC"]
    assert [d.listing.ticker for d in decisions] == ["GONE", "XYZ"]


def test_later_life_of_a_ticker_starts_after_the_earlier_one(tmp_path: Path) -> None:
    lives = [
        Listing("ABC", date(2016, 1, 4), date(2020, 2, 28)),
        Listing("ABC", date(2020, 6, 1), date(2024, 3, 14)),
    ]
    map_listings(tmp_path, lives, evidence(tmp_path / "evidence", api()), MapConfig(), today=TODAY)
    m = pd.read_parquet(tmp_path / "mapping.parquet")
    assert m[["cik", "valid_from", "valid_to"]].values.tolist() == [
        [OLD, None, date(2020, 2, 28)],
        [NEW, date(2020, 2, 29), None],
    ]


def test_manual_overrides_win_per_ticker() -> None:
    mapping = pd.DataFrame(
        [("A", "1", "a", None, None, "", "", ""), ("B", "2", "b", None, date(2020, 1, 1), "", "", "")],
        columns=list(mapping_frame([]).columns),
    )
    manual = [CikOverride(ticker="A", cik=9), CikOverride(ticker="Z", cik=8)]
    out = to_overrides(mapping, manual, ["A", "B"])
    assert [(o.ticker, int(o.cik), o.valid_to) for o in out] == [("A", 9, None), ("B", 2, date(2020, 1, 1))]


def test_consolidate_of_nothing(tmp_path: Path) -> None:
    consolidate(tmp_path, [])
    assert EarningsStore(tmp_path).filings().empty
    assert EarningsStore(tmp_path).tickers().empty


# ---------------------------------------------------------------- coverage
def test_coverage_splits_delisted_from_live() -> None:
    decisions = pd.DataFrame(
        [
            ("ABC", date(2016, 1, 4), date(2024, 3, 14), 0, True, "mapped"),
            ("LIVE", date(2022, 6, 1), date(2024, 3, 14), 0, True, "partial"),
            ("XYZ", date(2016, 1, 4), date(2018, 6, 1), 0, False, "mapped"),
            ("GONE", date(2016, 1, 1), date(2018, 12, 31), 365, False, "unresolved"),
        ],
        columns=["ticker", "first", "last", "uncertain_days", "alive", "status"],
    )
    ends = coverage_by_end(decisions, {"ABC", "XYZ"}).set_index("ended")
    assert list(ends.loc["2018"]) == [2, 1, 0, 1, 1]  # listings, mapped, partial, unresolved, with filings
    assert list(ends.loc["alive"]) == [2, 1, 1, 0, 1]
    filings = pd.DataFrame(
        {
            "ticker": ["ABC", "XYZ", "XYZ"],
            # 2017-01-01 03:00 UTC is still 2016 in New York.
            "acceptance_at": pd.to_datetime(
                ["2016-05-01T20:00Z", "2017-01-01T03:00Z", "2018-05-01T20:00Z"], utc=True
            ),
        }
    )
    years = coverage_by_year(decisions, filings, TODAY).set_index("year")
    assert list(years.loc[2016]) == [1, 1, 1, 1]  # GONE's start is uncertain by a year: not counted
    assert list(years.loc[2017]) == [1, 0, 2, 0]
    assert list(years.loc[2018]) == [1, 0, 1, 0]  # XYZ stopped in June
    assert list(years.loc[2023]) == [2, 0, 0, 0]
    assert 2024 not in years.index  # unfinished
    assert coverage_by_end(decisions.iloc[:0], set()).empty
