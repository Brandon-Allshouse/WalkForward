"""Tests for the document check, and the check itself on this repository."""

from __future__ import annotations

from pathlib import Path

import pytest

from walkforward.docs_check import check, exists_exactly, main, relative_links, repo_path, trial_counts

REPO_ROOT = Path(__file__).resolve().parents[1]

TABLE = """### Index by type and outcome

| Type | Passed its test | Lead | Failed | Waiting | Shelved, not run |
|---|---|---|---|---|---|
| Stocks | | `third` (weak) | `first` | `second` | |

### Every study
"""
OVERVIEW = """### Everything we have tested

| Verdict | Studies |
|---|---|
| Failed | 1 |
| Waiting | 1 |

#### Stocks

| What | Verdict | Entry |
|---|---|---|
| One | Failed (twice) | [first](docs/research_journal/first.md) |
| No entry | Failed | [baselines](docs/journal.md#x) |
| Two | Waiting | [second](docs/research_journal/second.md) |

### Next
"""
ROW = "| One | Failed (twice) | [first](docs/research_journal/first.md) |\n"

DOCUMENTS = {
    "README.md": OVERVIEW
    + "[journal](docs/journal.md#studies) [web](https://example.com/x)\nRegistry trial count: 1,200 now.\n",
    "docs/journal.md": TABLE
    + "- [first](research_journal/first.md): failed.\n- [second](research_journal/second.md): waiting.\n",
    "docs/progress.md": "Registry trial count 900.\nLater. Registry\n  trial count 1,200.\n",
    "docs/research_journal/first.md": "# First\n",
    "docs/research_journal/second.md": "# Second\n",
}


@pytest.fixture
def root(tmp_path: Path) -> Path:
    for name, text in DOCUMENTS.items():
        write(tmp_path, name, text)
    return tmp_path


def write(root: Path, name: str, text: str) -> None:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_consistent_documents_pass(root: Path) -> None:
    assert check(root) == []


def test_entry_missing_from_the_journal(root: Path) -> None:
    write(root, "docs/research_journal/third.md", "# Third\n")
    problem = check(root)[0]
    assert problem.startswith("docs/research_journal/third.md: not linked from docs/journal.md")


@pytest.mark.parametrize("separator", [" and ", "\n- "])
def test_entry_linked_twice(root: Path, separator: str) -> None:
    link = "[x](research_journal/first.md)"
    write(root, "docs/journal.md", f"- {link}{separator}{link}\n- [y](research_journal/second.md)\n{TABLE}")
    (problem,) = check(root)
    assert problem.startswith("docs/journal.md: links first.md 2 times (lines 1, ")


def test_entry_missing_from_the_table(root: Path) -> None:
    write(root, "docs/research_journal/2026-01-02-fourth.md", "# Fourth\n")
    text = (
        TABLE
        + "`fourth`"
        + "".join(f"\n- [x](research_journal/{name}.md)" for name in ("first", "second", "2026-01-02-fourth"))
    )
    write(root, "docs/journal.md", text)
    write(
        root,
        "README.md",
        DOCUMENTS["README.md"].replace(ROW, ROW + ROW.replace("first", "2026-01-02-fourth")),
    )
    (problem,) = check(root)
    assert "does not name `fourth` (docs/research_journal/2026-01-02-fourth.md)" in problem


def test_missing_table(root: Path) -> None:
    write(root, "docs/journal.md", DOCUMENTS["docs/journal.md"].removeprefix(TABLE))
    assert check(root)[0] == 'docs/journal.md: no section "### Index by type and outcome"'


def test_study_without_a_row_in_the_overview(root: Path) -> None:
    write(root, "README.md", DOCUMENTS["README.md"].replace(ROW, ""))
    assert check(root) == [
        'README.md: no row for docs/research_journal/first.md under "Everything we have tested"'
    ]


def test_a_link_outside_the_overview_is_not_a_row(root: Path) -> None:
    write(
        root,
        "README.md",
        DOCUMENTS["README.md"].replace(ROW, "") + "\n| What | Verdict | Entry |\n|---|---|---|\n" + ROW,
    )
    (problem,) = check(root)
    assert "no row for docs/research_journal/first.md" in problem


def test_missing_overview(root: Path) -> None:
    write(root, "README.md", DOCUMENTS["README.md"].removeprefix(OVERVIEW))
    problems = check(root)
    assert sum("no row for" in p for p in problems) == 2
    assert sum("counts no studies" in p for p in problems) == 2


@pytest.mark.parametrize(
    ("verdicts", "agrees"),
    [
        (["Failed"], True),
        (["Lead"], False),
        (["Not run"], False),
        (["Failed", "Failed"], True),
        (["Failed", "Lead (weak)"], False),  # the best row counts
        (["Not run", "Failed"], True),
    ],
)
def test_verdict_against_the_journal(root: Path, verdicts: list[str], agrees: bool) -> None:
    rows = "".join(ROW.replace("Failed (twice)", verdict) for verdict in verdicts)
    write(root, "README.md", DOCUMENTS["README.md"].replace(ROW, rows))
    problems = check(root)
    assert bool(problems) is not agrees
    assert all('but "Failed" in the index of docs/journal.md' in p for p in problems)


def test_unknown_verdict(root: Path) -> None:
    write(root, "README.md", DOCUMENTS["README.md"].replace("Failed (twice)", "Winner"))
    assert check(root)[0].startswith('README.md: verdict "Winner" is none of: Passed, not proven; Lead;')


@pytest.mark.parametrize(("line", "said"), [("| Failed | 2 |\n", "2"), ("", "no")])
def test_wrong_count_of_studies(root: Path, line: str, said: str) -> None:
    write(root, "README.md", DOCUMENTS["README.md"].replace("| Failed | 1 |\n", line))
    assert check(root) == [f'README.md: counts {said} studies as "Failed", the index of docs/journal.md 1']


@pytest.mark.parametrize("target", ["gone.md", "Journal.md", "../../outside.md", "journal.md/x"])
def test_broken_link_names_file_and_line(root: Path, target: str) -> None:
    write(root, "docs/roadmap.md", f"# Roadmap\n\n[x]({target})\n")
    (problem,) = check(root)
    assert problem.startswith(f"docs/roadmap.md:3: link to {target} leads nowhere")


def test_links_skip_code_anchors_and_urls() -> None:
    text = (
        "[a](#here) [b](https://x.y/z) [c](mailto:a@b.c) `[d](no.md)` [`e`](e.md)\n"
        "```\n[f](no.md)\n```\n"
        '![g](<g.png>) [h](h%20i.md#top "Title")\n'
    )
    assert list(relative_links(text)) == [(1, "e.md"), (5, "g.png"), (5, "h i.md")]


def test_repo_path() -> None:
    assert repo_path("docs/a.md", "../README.md") == "README.md"
    assert repo_path("docs/a.md", "research_journal/") == "docs/research_journal"
    assert repo_path("docs/a.md", "/configs/x.yaml") == "configs/x.yaml"


def test_exists_exactly_minds_the_case(root: Path) -> None:
    assert exists_exactly(root, "docs/journal.md")
    assert exists_exactly(root, ".")
    assert not exists_exactly(root, "Docs/journal.md")


def test_trial_counts_across_a_line_break() -> None:
    assert trial_counts(DOCUMENTS["docs/progress.md"]) == [900, 1200]


def test_outdated_trial_count(root: Path) -> None:
    write(root, "docs/progress.md", "Registry trial count 1,300.\n")
    assert check(root) == [
        "README.md: registry trial count 1,200, but the newest in docs/progress.md is 1,300"
    ]


def test_missing_trial_count(root: Path) -> None:
    write(root, "docs/progress.md", "Nothing yet.\n")
    assert check(root) == ['docs/progress.md: no "Registry trial count N" found']


def test_main(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--root", str(root)]) == 0
    write(root, "docs/research_journal/third.md", "# Third\n")
    assert main(["--root", str(root)]) == 1
    assert "third.md" in capsys.readouterr().err


def test_this_repository() -> None:
    """The real documents (skipped where docs/ is absent, e.g. the Docker test image)."""
    if not (REPO_ROOT / "docs").is_dir():
        pytest.skip("no docs/ in this checkout")
    problems = check(REPO_ROOT)
    assert not problems, "\n" + "\n".join(problems)
