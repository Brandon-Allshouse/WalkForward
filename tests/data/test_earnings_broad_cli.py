"""Tests for `wf earnings broad map|fetch|status` (mocked HTTP, temporary store)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from typer.testing import CliRunner

from tests.data.sources.test_sec import make_source
from tests.data.test_earnings_broad import NAMES, api, evidence
from walkforward.data import earnings_broad_cli as cli
from walkforward.data.earnings import EarningsConfig
from walkforward.data.earnings_broad import BroadConfig
from walkforward.data.earnings_cli import earnings_app
from walkforward.data.sources.sec_archive import TickerArchive

RUNNER = CliRunner()


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A config, listing and names in `tmp_path`; EDGAR and the archive mocked."""
    monkeypatch.setattr(cli, "_source", lambda config: make_source(api()))
    monkeypatch.setattr(cli, "_today", lambda: datetime(2024, 3, 15, tzinfo=UTC).date())
    monkeypatch.setattr(TickerArchive, "stamps", lambda self: [])
    (tmp_path / "earnings.yaml").write_text(f"store_dir: {(tmp_path / 'large').as_posix()}\n")
    (tmp_path / "broad.yaml").write_text(
        f"earnings_config: {(tmp_path / 'earnings.yaml').as_posix()}\n"
        f"cik_fixes: {(tmp_path / 'none.yaml').as_posix()}\n"
        f"store_dir: {(tmp_path / 'broad').as_posix()}\nshards: 2\n"
    )
    (tmp_path / "listing.csv").write_text(
        "ticker,first,last\nABC,2016-01-04,2024-03-14\nGONE,2016-01-04,2017-03-14\nXYZ,2016-01-04,2018-06-01\n"
    )
    NAMES.to_csv(tmp_path / "names.csv", index=False)
    evidence(tmp_path / "broad" / "evidence", None)
    return tmp_path


def run(folder: Path, *args: str) -> tuple[int, str]:
    result = RUNNER.invoke(earnings_app, ["broad", *args, "--config", str(folder / "broad.yaml")])
    return result.exit_code, result.output


def test_map_fetch_status(setup: Path) -> None:
    listing = ("--listing", str(setup / "listing.csv"))
    code, out = run(setup, "map", *listing, "--names", str(setup / "names.csv"))
    assert code == 0, out
    assert "3 listings: 2 mapped, 0 partly, 1 unresolved, 0 failed" in out
    assert "SEC requests" in out
    code, out = run(setup, "fetch")
    assert code == 0, out
    assert "2 tickers, 3 companies fetched" in out
    code, out = run(setup, "status")
    assert code == 0, out
    assert "9 filings, 3 listings" in out
    assert "delisted_with_filings" in out
    assert not (setup / "large").exists()  # the large-cap store is untouched
    (setup / "renames.csv").write_text("dropped,kept,start,end\n", encoding="utf-8")
    code, out = run(
        setup,
        "map",
        *listing,
        "--names",
        str(setup / "names.csv"),
        "--offline",
        "--renames",
        str(setup / "renames.csv"),
    )
    assert code == 0, out
    assert "SEC requests" not in out


def test_errors_are_reported(setup: Path) -> None:
    assert run(setup, "map", "--listing", str(setup / "missing.csv"), "--no-archive")[0] == 1
    assert run(setup, "fetch")[0] == 1  # nothing mapped yet
    assert run(setup, "status")[0] == 1
    (setup / "earnings.yaml").write_text(f"store_dir: {(setup / 'broad').as_posix()}\n")
    code, out = run(setup, "status")
    assert (code, "is the large-cap store" in out) == (1, True)


def test_fetch_lists_companies_edgar_lost(setup: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert run(setup, "map", "--listing", str(setup / "listing.csv"), "--no-archive")[0] == 0
    (setup / "none.yaml").write_text("cik_overrides:\n  - {ticker: XYZ, cik: 77}\n")
    code, out = run(setup, "fetch")
    assert (code, "CIK not on EDGAR: 0000000077" in out) == (0, True)


def test_default_clients() -> None:
    base = EarningsConfig()
    source = cli._source(base)
    client = cli._archive(BroadConfig(), base)
    assert source.calls == client.http.calls == 0  # opened, nothing requested
    source.http.close()
    client.http.close()
    assert cli._today() == datetime.now(UTC).date()
