"""Archived symbol directories and Form 25 counts, over a mocked network."""

from __future__ import annotations

import gzip
from datetime import date
from pathlib import Path

import httpx
import pytest

from walkforward.data.ratelimit import IntervalLimiter
from walkforward.data.sources.base import SourceError
from walkforward.data.sources.listings import (
    PoliteWeb,
    archived_copies,
    download_directories,
    form25_counts,
    listing_spells,
    parse_directory,
    read_directories,
)

OLD = "Symbol|Security Name|Market Category|Test Issue|Financial Status|Round Lot Size\n"
OLD += "ZAZZT|Tick Pilot Test|G|Y|N|100\nSHLD|Sears Holdings - Common Stock|Q|N|N|100\nFile Creation Time: 1|||||\n"
NEW = "Symbol|Security Name|Market Category|Test Issue|Financial Status|Round Lot Size|ETF|NextShares\n"
SEARS = NEW + "SHLD|Sears Holdings - Common Stock|Q|N|N|100|N|N\n"
DEFENSE = NEW + "SHLD|Global X Defense ETF|G|N|N|100|Y|N\n"
COPIES = {
    "20160101000000": OLD,
    "20170601000000": SEARS,
    "20230901000000": DEFENSE,
    "20240101000000": "<html>",
}


class Archive:
    def __init__(self) -> None:
        self.paths: list[str] = []
        self.failures = 0

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.paths.append(req.url.path)
        if self.failures:
            self.failures -= 1
            return httpx.Response(503)
        if req.url.path == "/cdx/search/cdx":
            nasdaq = req.url.params["url"].endswith("nasdaqlisted.txt")
            return httpx.Response(200, text="\n".join(COPIES) + "\n" if nasdaq else "\n")
        if req.url.path.startswith("/web/"):
            return httpx.Response(200, text=COPIES[req.url.path.split("/")[2].removesuffix("id_")])
        if req.url.path == "/LATEST/search-index":
            n = 10 if req.url.params.get("q") else 100
            return httpx.Response(
                200, json={"hits": {"total": {"value": n + int(req.url.params["startdt"][:4])}}}
            )
        return httpx.Response(404)


def web(archive: Archive, **kw: int) -> PoliteWeb:
    limiter = IntervalLimiter(1, sleep=lambda _s: None)
    return PoliteWeb(httpx.Client(transport=httpx.MockTransport(archive)), 1, limiter=limiter, **kw)


def test_download_read_and_resume(tmp_path: Path) -> None:
    archive = Archive()
    said: list[str] = []
    span = (date(2015, 1, 1), date(2026, 1, 1))
    assert download_directories(web(archive), tmp_path, *span, progress=said.append) == 4
    assert any("not a symbol directory" in s for s in said)
    assert download_directories(web(archive), tmp_path, *span) == 0  # nothing asked for twice
    assert sum(p.startswith("/web/") for p in archive.paths) == 4
    (tmp_path / "notes.txt.gz").write_bytes(gzip.compress(b"x"))
    copies = read_directories(tmp_path)
    assert [d for d, _ in copies] == [date(2016, 1, 1), date(2017, 6, 1), date(2023, 9, 1)]
    spells = listing_spells(copies)
    shld = spells[spells["symbol"] == "SHLD"].reset_index(drop=True)
    assert list(shld["name"]) == ["Sears Holdings - Common Stock", "Global X Defense ETF"]
    assert list(shld["etf"]) == [False, True]
    assert list(shld["first_seen"]) == [date(2016, 1, 1), date(2023, 9, 1)]
    assert shld["last_seen"][0] == date(2017, 6, 1)


def test_directories_without_an_etf_column() -> None:
    table = parse_directory(OLD, "Symbol")
    assert list(table["symbol"]) == ["ZAZZT", "SHLD"]
    assert list(table["test_issue"]) == [True, False]
    assert not table["etf"].any()
    with pytest.raises(SourceError):
        parse_directory("", "Symbol")


def test_form25_counts() -> None:
    assert form25_counts(web(Archive()), [2016, 2017]) == {2016: 2116, 2017: 2117}
    assert form25_counts(web(Archive()), [2016], '"common stock"') == {2016: 2026}


def test_errors_and_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("walkforward.data.ratelimit.time.sleep", lambda _s: None)
    archive = Archive()
    client = web(archive, retries=0)
    with pytest.raises(SourceError, match="HTTP 404"):
        client.get("https://example.org/none")
    archive.failures = 1
    with pytest.raises(Exception, match="HTTP 503"):
        client.get("https://example.org/none")

    def down(_req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route")

    offline = PoliteWeb(httpx.Client(transport=httpx.MockTransport(down)), 1000, retries=0)
    with pytest.raises(Exception, match="network error: ConnectError"):
        archived_copies(offline, "nasdaqlisted.txt", date(2016, 1, 1), date(2016, 2, 1))
