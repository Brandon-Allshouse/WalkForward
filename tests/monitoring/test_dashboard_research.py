"""The research overview's readers: verdicts from the documents, runs from the registry, reserved accounts."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from walkforward.config import SystemConfig, load_system_config
from walkforward.monitoring import dashboard_research as dr
from walkforward.monitoring.dashboard_data import Paths

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture
def system(wf_root: Path) -> SystemConfig:
    return load_system_config(wf_root / "configs" / "system.yaml")


@pytest.fixture
def paths(wf_root: Path, system: SystemConfig) -> Paths:
    return Paths.from_system(system, wf_root)


def test_studies_take_their_verdict_from_the_journal(paths: Paths) -> None:
    df = dr.studies(paths).set_index("study")
    assert df["outcome"].to_dict() == {
        "idea": dr.UNSORTED,  # written, but not in the journal yet: listed, not lost
        "next-one": "Waiting",
        "odd-funds": "Lead (only lowers risk)",
        "spreads": dr.MEASURED,
    }
    assert df.loc["next-one", "summary"] == "needs $1,000 and data."
    assert df.loc["odd-funds", "summary"] == "a lead. Sharpe 0.40 vs SPY 0.50."
    assert df.loc["odd-funds", "file"] == "docs/research_journal/2027-01-30-odd-funds.md"
    counts = dr.outcome_counts(dr.studies(paths)).set_index("type")
    assert list(counts) == ["Lead", "Waiting", dr.MEASURED, dr.UNSORTED, "Total"]
    assert list(counts.loc["Funds"]) == [1, 1, 0, 0, 2]
    assert list(counts.loc["All"]) == [1, 1, 1, 1, 4]


def test_finished_leaves_out_studies_without_a_result() -> None:
    outcomes = ["Failed", "Lead (weak)", dr.MEASURED, dr.WAITING, dr.SHELVED, dr.UNSORTED]
    assert dr.finished(pd.Series(outcomes)) == 3


def test_missing_documents_read_as_empty(tmp_path: Path, system: SystemConfig) -> None:
    empty = Paths.from_system(system, tmp_path / "nowhere")
    known = dr.studies(empty)
    assert known.empty
    assert dr.outcome_counts(known).empty
    assert dr.runs(empty, known).empty
    assert dr.section("", "What works") == ""


@pytest.mark.skipif(not (REPO / "docs" / "journal.md").exists(), reason="the dev image has no docs/")
def test_the_repository_journal_can_be_read() -> None:
    """The real journal keeps the format this page reads."""
    journal = (REPO / "docs" / "journal.md").read_text(encoding="utf-8")
    index, lines = dr.study_index(journal), dr.study_lines(journal)
    assert len(index) >= 50
    assert index["forced-sellers"][1] == "Passed its test"
    assert {stem[11:] for stem in lines} >= set(index)
    assert all(row["summary"] for row in lines.values())


def test_runs_carry_the_study_and_its_own_numbers(paths: Paths) -> None:
    runs = dr.runs(paths, dr.studies(paths)).set_index("run_id")
    study = runs.loc["run-c"]
    assert (study["study"], study["outcome"]) == ("2027-01-30-odd-funds", "Lead (only lowers risk)")
    assert (study["family"], study["checks"], study["failed"]) == ("etf", "1 of 2", "t")
    # the row whose Sharpe is the headline, not the first one
    assert (study["sharpe"], study["spy_sharpe"], study["max_drawdown"]) == (0.4, 0.5, -0.2)
    assert (runs.loc["run-a", "study"], runs.loc["run-a", "outcome"]) == ("", "")
    assert len(dr.runs(paths, dr.studies(paths), limit=1)) == 1


def test_headline_row() -> None:
    assert dr.headline_row({"1x": {"spy_sharpe": 0.5}, "sharpe": 1.0}) == {"spy_sharpe": 0.5}
    assert dr.headline_row({"sharpe": 1.0}) == {}
    assert dr.headline_row({"sharpe": 1.0, "rows": {"a": {"sharpe": 2.0}, "b": 3}}) == {}


def test_for_page() -> None:
    text = "[a](research_journal/2027-01-30-odd-funds.md) [b](SPEC.md) [c](https://x.org) $5 or $6, `$7` `2027-01-30-odd-funds`"
    url = "journal?doc=Research%3A%202027-01-30-odd-funds"
    assert dr.for_page(text) == (
        f"[a]({url}) b [c](https://x.org) \\$5 or \\$6, `$7` [`2027-01-30-odd-funds`]({url})"
    )


def test_section_ends_at_the_next_heading_of_its_level() -> None:
    assert dr.section("## A (x)\none\n### sub\ntwo\n## B\nthree", "A") == "one\n### sub\ntwo"


def test_reserved_accounts(tmp_path: Path, system: SystemConfig) -> None:
    config = tmp_path / "dashboard.yaml"
    assert dr.reserved_accounts(config, system).empty
    used = system.paper.sleeves[0]
    config.write_text(
        f"reserved_accounts:\n  - {{keys: {used.keys}, role: Taken, size: 1000}}\n"
        "  - {keys: NOBODY, role: Free, size: 1000}\n",
        encoding="utf-8",
    )
    df = dr.reserved_accounts(config, system)
    assert df["used_by"].tolist() == [f"{used.name}, from {used.start}", "unused"]
    assert "NOBODY" not in df.to_csv()  # the settings' names stay off the page
    assert len(dr.reserved_accounts(REPO / "configs" / "dashboard.yaml", system)) == 3
