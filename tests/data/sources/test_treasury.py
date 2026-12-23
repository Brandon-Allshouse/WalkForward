"""The US Treasury's 3-month bill rates: strict parsing, merging, failures that keep the old file."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import httpx
import pandas as pd
import pytest

from walkforward.data.ratelimit import IntervalLimiter, RetryableError
from walkforward.data.sources import treasury
from walkforward.data.sources.base import SourceError
from walkforward.data.sources.reference import USER_AGENT

TODAY = date(2026, 12, 22)
HEAD = 'Date,"4 WEEKS BANK DISCOUNT","13 WEEKS BANK DISCOUNT","13 WEEKS COUPON EQUIVALENT"\n'
Y2025 = HEAD + "12/31/2025,3.50,3.60,3.70\n12/30/2025,3.50,3.61,3.71\n"
Y2026 = HEAD + "12/22/2026,4.30,4.34,4.44\n12/21/2026,4.30,,\n12/18/2026,4.30,4.31,4.41\n"


class Site:
    def __init__(self, years: dict[int, str | int]) -> None:
        self.years = years
        self.requests: list[httpx.Request] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.requests.append(req)
        year = int(req.url.params["field_tdr_date_value"])
        assert req.url.path.endswith(f"daily-treasury-rates.csv/{year}/all")
        got = self.years.get(year, 404)
        return httpx.Response(got) if isinstance(got, int) else httpx.Response(200, text=got)


def update(path: Path, site: Site, today: date = TODAY, **kw: bool) -> str:
    with treasury.open_client(httpx.MockTransport(site)) as client:
        return treasury.update_bill_rates(
            path, client, today, 7, limiter=IntervalLimiter(1e9), sleep=lambda s: None, **kw
        )


def stored(path: Path) -> dict[str, float]:
    df = pd.read_parquet(path)
    assert (df.index.name, list(df.columns)) == ("session", ["bill_13w"])
    assert isinstance(df.index, pd.DatetimeIndex)
    assert df.index.is_monotonic_increasing
    return {f"{d:%Y-%m-%d}": v for d, v in df["bill_13w"].items()}


def test_parse_sorts_and_leaves_blanks_out() -> None:
    got = treasury.parse(Y2026, 2026, TODAY)
    assert got.tolist() == [4.31, 4.34]
    assert got.index.tolist() == [pd.Timestamp("2026-12-18"), pd.Timestamp("2026-12-22")]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "no columns"),
        ('Date,"4 WEEKS BANK DISCOUNT"\n12/22/2026,1\n', "no columns"),
        ("<html>sorry</html>", "no columns"),
        (HEAD, "no rates"),
        (HEAD + "12/22/2026,4.3,,\n", "no rates"),
        (HEAD + "12/22/2026,4,4,4\n12/22/2026,4,4,4\n", "repeated date"),
        (HEAD + "12/22/2025,4,4,4\n", "unexpected"),  # another year
        (HEAD + "12/23/2026,4,4,4\n", "unexpected"),  # tomorrow
        (HEAD + "12/19/2026,4,4,4\n", "unexpected"),  # a Saturday
        (HEAD + "2026-12-22,4,4,4\n", "unreadable"),
        (HEAD + "12/22/2026,4,n/a,4\n", "unreadable"),
        (HEAD + "12/22/2026,4\n", "unreadable"),
        (HEAD + "12/22/2026,4,43.4,4\n", "odd rate"),
        (HEAD + "12/22/2026,4,nan,4\n", "odd rate"),
    ],
)
def test_doubtful_answers_are_errors(text: str, message: str) -> None:
    with pytest.raises(SourceError, match=message):
        treasury.parse(text, 2026, TODAY)


def test_update_merges_the_current_and_the_previous_year(tmp_path: Path) -> None:
    path = tmp_path / "reference" / "bills.parquet"
    path.parent.mkdir()
    days = pd.DatetimeIndex(["2024-12-31", "2025-12-29", "2025-12-30", "2026-12-21"], name="session")
    pd.DataFrame({"bill_13w": [4.0, 3.9, 9.9, 4.2]}, index=days).to_parquet(path)
    site = Site({2025: Y2025, 2026: Y2026})
    assert update(path, site) == (
        "bills: 3 new days, 7 in all, newest 2026-12-22: 4.34%, 1 stored rates changed"
    )
    assert stored(path) == {
        "2024-12-31": 4.0, "2025-12-29": 3.9,  # not in the answer: kept
        "2025-12-30": 3.61, "2025-12-31": 3.6, "2026-12-18": 4.31,
        "2026-12-21": 4.2,  # blank in the answer: kept
        "2026-12-22": 4.34,
    }  # fmt: skip
    assert len(site.requests) == 2
    assert site.requests[0].headers["User-Agent"] == USER_AGENT
    assert update(path, site) == "bills: 0 new days, 7 in all, newest 2026-12-22: 4.34%"
    assert [p.name for p in path.parent.iterdir()] == ["bills.parquet"]


def test_the_first_and_a_full_fetch_take_every_year(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(treasury, "FIRST_YEAR", 2024)
    path = tmp_path / "bills.parquet"
    site = Site({2024: HEAD + "12/31/2024,4,4.2,4\n", 2025: Y2025, 2026: Y2026})
    assert update(path, site).startswith("bills: 5 new days, 5 in all")
    assert len(site.requests) == 3
    update(path, site, full=True)
    assert len(site.requests) == 6


@pytest.mark.parametrize("answer", [404, 403, 500, HEAD])
def test_a_failed_fetch_keeps_the_old_file(tmp_path: Path, answer: str | int) -> None:
    path = tmp_path / "bills.parquet"
    pd.DataFrame({"bill_13w": [4.0]}, index=pd.DatetimeIndex(["2026-12-17"], name="session")).to_parquet(path)
    before = path.read_bytes()
    site = Site({2025: Y2025, 2026: answer})
    with pytest.raises((SourceError, RetryableError)):
        update(path, site)
    assert path.read_bytes() == before
    assert len(site.requests) == (5 if answer == 500 else 2)  # only server errors are retried


def test_a_new_year_without_a_file_is_fine_for_a_week(tmp_path: Path) -> None:
    path = tmp_path / "bills.parquet"
    pd.DataFrame({"bill_13w": [4.3]}, index=pd.DatetimeIndex(["2026-12-31"], name="session")).to_parquet(path)
    site = Site({2026: HEAD + "12/31/2026,4,4.3,4\n"})
    assert update(path, site, date(2027, 1, 1)).startswith("bills: 0 new days")
    with pytest.raises(SourceError, match="2027: HTTP 404"):
        update(path, site, date(2027, 1, 8))


def test_rates_that_stopped_are_an_error(tmp_path: Path) -> None:
    path = tmp_path / "bills.parquet"
    pd.DataFrame({"bill_13w": [4.0]}, index=pd.DatetimeIndex(["2026-01-02"], name="session")).to_parquet(path)
    with pytest.raises(SourceError, match="newest Treasury bill rate is from 2026-12-22"):
        update(path, Site({2025: Y2025, 2026: Y2026}), date(2026, 12, 30))
    assert "2026-12-22" in stored(path)  # what came is kept


def test_network_errors_are_retried() -> None:
    calls: list[int] = []

    def down(req: httpx.Request) -> httpx.Response:
        calls.append(1)
        raise httpx.ConnectError("no route")

    with (
        treasury.open_client(httpx.MockTransport(down)) as client,
        pytest.raises(RetryableError, match="network error: ConnectError"),
    ):
        treasury.fetch_year(client, 2026, TODAY, lambda s: None)
    assert len(calls) == 1 + treasury.RETRIES
