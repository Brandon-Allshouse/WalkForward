"""Tests for the document check, and the check itself on this repository."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from walkforward.docs_check import (
    anchors,
    base_outcome,
    check,
    exists_exactly,
    heading_anchor,
    main,
    relative_links,
    repo_path,
    section,
    study_index,
    trial_counts,
)
from walkforward.monitoring import dashboard_research

REPO_ROOT = Path(__file__).resolve().parents[1]

TABLE = """### Index by type and outcome

| Type | Passed its test | Lead | Failed | Waiting | Shelved, not run |
|---|---|---|---|---|---|
| Stocks | | `third` (weak) | `first` | `second` | |

### Every study
"""
OVERVIEW = """### Everything tested

| Verdict | Studies |
|---|---|
| Failed | 1 |
| Waiting | 1 |

#### Stocks

| What | Verdict | Entry |
|---|---|---|
| One | Failed (twice) | [first](docs/research_journal/first.md) |
| No entry | Failed | [baselines](docs/journal.md#every-study) |
| Two | Waiting | [second](docs/research_journal/second.md) |

### Next
"""
ROW = "| One | Failed (twice) | [first](docs/research_journal/first.md) |\n"

DOCUMENTS = {
    "README.md": OVERVIEW
    + "[journal](docs/journal.md#index-by-type-and-outcome) [web](https://example.com/x)\nRegistry trial count: 1,200 now.\n",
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
    assert problem == (
        "docs/journal.md: `fourth` has no outcome in the index table (docs/research_journal/2026-01-02-fourth.md)"
    )


def test_a_name_in_a_note_is_no_outcome(root: Path) -> None:
    text = DOCUMENTS["docs/journal.md"].replace("| `first` |", "| `third` (closed by `first`) |")
    write(root, "docs/journal.md", text)
    assert (
        "docs/journal.md: `first` has no outcome in the index table (docs/research_journal/first.md)"
        in check(root)
    )


@pytest.mark.parametrize(
    ("old", "new", "several"),
    [
        ("| `third` (weak) |", "| `third`, `first` (weak) |", ["Failed; Lead"]),
        ("### Every", "Measurements: `first`.\n\n### Every", ["Failed; Measured"]),
        ("### Every", "| Funds | | | `first` | | |\n\n### Every", []),  # two types, one outcome
    ],
)
def test_study_with_two_outcomes(root: Path, old: str, new: str, several: list[str]) -> None:
    table = TABLE.replace("| |\n\n### Every", "| |\n### Every").replace(old, new)
    write(root, "docs/journal.md", DOCUMENTS["docs/journal.md"].replace(TABLE, table))
    problems = [p for p in check(root) if "several outcomes" in p]
    start = "docs/journal.md: `first` has several outcomes in the index table: "
    assert problems == [start + outcomes for outcomes in several]


def test_missing_table(root: Path) -> None:
    write(root, "docs/journal.md", DOCUMENTS["docs/journal.md"].removeprefix(TABLE))
    assert check(root)[0] == 'docs/journal.md: no section "Index by type and outcome"'


def test_study_without_a_row_in_the_overview(root: Path) -> None:
    write(root, "README.md", DOCUMENTS["README.md"].replace(ROW, ""))
    assert check(root) == ['README.md: no row for docs/research_journal/first.md under "Everything tested"']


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
    assert check(root) == ['README.md: no section "Everything tested"']  # not one line a study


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


@pytest.mark.parametrize("verdict", ["Winner", ""])
def test_unknown_verdict_names_the_row_once(root: Path, verdict: str) -> None:
    write(root, "README.md", DOCUMENTS["README.md"].replace("Failed (twice)", verdict))
    (problem,) = check(root)
    assert problem.startswith(
        f'README.md: row "One": verdict "{verdict}" is none of: Passed, not proven; Lead;'
    )


def test_verdict_counted_twice(root: Path) -> None:
    line = "| Failed | 1 |\n"
    write(root, "README.md", DOCUMENTS["README.md"].replace(line, line * 2))
    assert check(root) == ['README.md: the table of counts has "Failed" twice']


def test_needs_only_the_standard_library() -> None:
    """The check also runs where the project's libraries aren't installed."""
    code = (
        "import sys, walkforward.docs_check; "
        "print(*sorted({'pandas', 'yaml', 'pydantic', 'walkforward.monitoring'} & set(sys.modules)))"
    )
    done = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True, cwd=REPO_ROOT
    )
    assert done.stdout.strip() == ""


def test_the_dashboard_reads_the_journal_with_the_same_functions() -> None:
    assert dashboard_research.study_index is study_index
    assert dashboard_research.section is section
    assert dashboard_research.base_outcome is base_outcome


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


@pytest.mark.parametrize(
    ("heading", "anchor"),
    [  # every pair as GitHub's own rendering gives it
        ("Red & Blue: 5.5% (a/b)?", "red--blue-55-ab"),
        ("Red, `snake_case --flag` and **bold** _it_ *star*", "red-snake_case---flag-and-bold-it-star"),
        ("`__init__` and a_b_c __bold__", "__init__-and-a_b_c-bold"),
        ("See [the link](x.md#y) now", "see-the-link-now"),
        ("![pic alt](a.png) picture", "-picture"),
        ("Plan `<name>` and a|b ~~gone~~ 1 < 2", "plan-name-and-ab-gone-1--2"),
        ("A <em>tag</em> &amp; entity", "a-tag--entity"),
        (r"Escaped \*star\* and \_x\_", "escaped-star-and-_x_"),
        ("Élan café 中 x² ½ \u2013 dash — em", "élan-café-中-x---dash--em"),
        ("Trailing hashes ##  ", "trailing-hashes"),
    ],
)
def test_heading_anchor(heading: str, anchor: str) -> None:
    assert heading_anchor(heading) == anchor


def test_anchors_of_a_page() -> None:
    text = (
        '# Twin\n## Twin\n## Twin 1\n## Twin-1\n<a id="Old"></a> <a name="older"></a> `<a id="code">`\n'
        "```\n# Fenced\n~~~\n# Fenced too\n```\n#NoSpace\n"
    )
    assert anchors(text) == {"twin", "twin-1", "twin-1-1", "twin-1-2", "Old", "older"}


@pytest.mark.parametrize(
    "block",
    [
        "````md\n```\n# In\n```\n# In\n````",  # a shorter fence inside
        "```\n```python\n# In\n```",  # a fence with a language opens, never closes
        "~~~\n```\n# In\n~~~",
        "```\n# In\n`````",
        "```one line```",  # a code span, not a fence
    ],
)
def test_fenced_blocks_end_where_github_ends_them(block: str) -> None:
    text = f"# Before\n{block}\n# After\n[x](a.md)\n"
    assert anchors(text) == {"before", "after"}
    assert [target for _, target in relative_links(text)] == ["a.md"]


@pytest.mark.parametrize(
    ("link", "missing_in"),
    [
        ("#road-map", ""),
        ("journal.md#every-study", ""),
        ("../README.md#stocks", ""),
        ("../configs/x.yaml#L3", ""),  # not Markdown: no headings to compare
        ("#", ""),
        ("#roadmap", "docs/roadmap.md"),
        ("#Road-map", "docs/roadmap.md"),
        ("journal.md#every-studies", "docs/journal.md"),
        ("research_journal/first.md#second", "docs/research_journal/first.md"),
    ],
)
def test_link_to_a_heading(root: Path, link: str, missing_in: str) -> None:
    write(root, "configs/x.yaml", "a: 1\n")
    write(root, "docs/roadmap.md", f"# Road map\n\n[x]({link})\n")
    anchor = link.partition("#")[2]
    message = f"docs/roadmap.md:3: link to #{anchor}: no such heading in {missing_in}"
    assert check(root) == ([message] if missing_in else [])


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
