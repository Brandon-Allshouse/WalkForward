"""Check that the documents stay complete and connected.

Six things slip easily when studies are written quickly:

- every study in `docs/research_journal/` is linked from its index, `docs/journal.md`;
- its table by type and outcome names every study, in backticks and without the date;
- the index links each study only once (two lines about one study soon disagree);
- the README's tables under "Everything we have tested" have a row for every study, with the verdict that
  the index gives it (a study with several rows: its best one), and count the studies per verdict correctly;
- every relative link in `README.md` and `docs/*.md` leads somewhere, with the exact upper and lower case
  (Windows forgives a wrong case, Linux and GitHub don't);
- the registry trial count in `README.md` is the newest one in `docs/progress.md`.

`tests/test_docs_check.py` runs it on this repository, so CI fails when a document falls behind. By hand:

    python -m walkforward.docs_check
"""

from __future__ import annotations

import argparse
import posixpath
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Iterator, Sequence
from pathlib import Path
from urllib.parse import unquote

from walkforward.monitoring.dashboard_research import base_outcome, section, study_index

README = "README.md"
JOURNAL = "docs/journal.md"
PROGRESS = "docs/progress.md"
ENTRIES = "docs/research_journal"

_FENCE = re.compile(r"^\s*(```|~~~)")
_CODE_SPAN = re.compile(r"`[^`]*`")
_LINK_TARGET = re.compile(r"\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
_NOT_RELATIVE = re.compile(r"^([a-z][a-z0-9+.-]*:|//|#)", re.IGNORECASE)
_TABLE_NAME = re.compile(r"`([^`]+)`")
_DATE_PREFIX = re.compile(r"^\d{4}-\d{2}-\d{2}-")
_INDEX_HEADING = "### Index by type and outcome"
_OVERVIEW_HEADING = "Everything we have tested"
_VERDICTS = {  # the README's words, best first -> the journal's outcomes
    "Passed, not proven": "Passed its test",
    "Lead": "Lead",
    "Failed": "Failed",
    "Measured": "Measured",
    "Waiting": "Waiting",
    "Not run": "Shelved, not run",
}
_TRIAL_COUNT = re.compile(r"registry\s+trial\s+count:?\s+(\d[\d,]*)", re.IGNORECASE)


def _read(root: Path, name: str) -> str:
    return (root / name).read_text(encoding="utf-8")


def relative_links(text: str) -> Iterator[tuple[int, str]]:
    """Yield `(line number, target)` of every relative link, without its #anchor; code is skipped."""
    fenced = False
    for number, line in enumerate(text.splitlines(), start=1):
        if _FENCE.match(line):
            fenced = not fenced
            continue
        if fenced:
            continue
        for target in _LINK_TARGET.findall(_CODE_SPAN.sub("", line)):
            if not _NOT_RELATIVE.match(target):
                yield number, unquote(target.split("#", 1)[0])


def repo_path(document: str, target: str) -> str:
    """The repo-relative path a link in `document` points to (a leading slash means the repo's root)."""
    joined = target if target.startswith("/") else posixpath.join(posixpath.dirname(document), target)
    return posixpath.normpath(joined.lstrip("/"))


def exists_exactly(root: Path, path: str) -> bool:
    """True if `path` exists under `root` in exactly this case, on any operating system."""
    current = root
    for part in path.split("/"):
        if part == ".":
            continue
        if not current.is_dir() or part not in {child.name for child in current.iterdir()}:
            return False
        current /= part
    return True


def broken_links(root: Path) -> list[str]:
    """Relative links in the README and `docs/*.md` that lead nowhere."""
    documents = [README, *(f"docs/{p.name}" for p in sorted((root / "docs").glob("*.md")))]
    return [
        f"{document}:{line}: link to {target} leads nowhere (missing, or different upper/lower case)"
        for document in documents
        for line, target in relative_links(_read(root, document))
        if not exists_exactly(root, repo_path(document, target))
    ]


def journal_problems(root: Path) -> list[str]:
    """Studies the journal doesn't link, or links more than once."""
    lines: defaultdict[str, list[int]] = defaultdict(list)
    for line, target in relative_links(_read(root, JOURNAL)):
        lines[repo_path(JOURNAL, target)].append(line)
    problems: list[str] = []
    for entry in sorted((root / ENTRIES).glob("*.md")):
        name = f"{ENTRIES}/{entry.name}"
        found = lines.get(name, [])
        if not found:
            problems.append(f"{name}: not linked from {JOURNAL}; add a line with its outcome, or as waiting")
        elif len(found) > 1:
            where = ", ".join(map(str, found))
            problems.append(f"{JOURNAL}: links {entry.name} {len(found)} times (lines {where}); keep one")
    return problems


def index_table_problems(root: Path) -> list[str]:
    """Studies the journal's table by type and outcome doesn't name."""
    _, heading, rest = _read(root, JOURNAL).partition(_INDEX_HEADING)
    if not heading:
        return [f'{JOURNAL}: no section "{_INDEX_HEADING}"']
    names = set(_TABLE_NAME.findall(re.split(r"^#", rest, maxsplit=1, flags=re.MULTILINE)[0]))
    return [
        f"{JOURNAL}: the index by type and outcome does not name `{name}` ({ENTRIES}/{entry.name})"
        for entry in sorted((root / ENTRIES).glob("*.md"))
        if (name := _DATE_PREFIX.sub("", entry.stem)) not in names
    ]


def overview_rows(readme: str) -> Iterator[dict[str, str]]:
    """Every table row of the README's overview, as column title -> cell."""
    titles: list[str] = []
    for line in section(readme, _OVERVIEW_HEADING).splitlines():
        if not line.startswith("|"):
            titles = []
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if not titles:
            titles = cells
        elif set(line) - set("|-: "):
            yield dict(zip(titles, cells, strict=False))


def overview_problems(root: Path) -> list[str]:
    """Studies missing from the README's overview, and verdicts or counts the journal's index contradicts."""
    outcomes = {name: base_outcome(o) for name, (_, o) in study_index(_read(root, JOURNAL)).items()}
    found: defaultdict[str, list[str]] = defaultdict(list)  # a study's file -> the verdicts of its rows
    counts: dict[str, str] = {}
    problems: list[str] = []
    for row in overview_rows(_read(root, README)):
        verdict = base_outcome(row.get("Verdict", ""))
        if verdict not in _VERDICTS:
            problems.append(f'{README}: verdict "{verdict}" is none of: {"; ".join(_VERDICTS)}')
            continue
        if "Studies" in row:
            counts[verdict] = row["Studies"]
        for _, target in relative_links(row.get("Entry", "")):
            found[repo_path(README, target)].append(verdict)
    studies: Counter[str] = Counter()
    for entry in sorted((root / ENTRIES).glob("*.md")):
        name = f"{ENTRIES}/{entry.name}"
        outcome = outcomes.get(_DATE_PREFIX.sub("", entry.stem))  # None: index_table_problems reports it
        studies[outcome or ""] += 1
        if name not in found:
            problems.append(f'{README}: no row for {name} under "{_OVERVIEW_HEADING}"')
            continue
        best = min(found[name], key=list(_VERDICTS).index)
        if outcome and _VERDICTS[best] != outcome:
            problems.append(f'{README}: {entry.name} is "{best}", but "{outcome}" in the index of {JOURNAL}')
    return problems + [
        f'{README}: counts {counts.get(verdict, "no")} studies as "{verdict}", '
        f"the index of {JOURNAL} {studies[outcome]}"
        for verdict, outcome in _VERDICTS.items()
        if counts.get(verdict, "0") != str(studies[outcome])
    ]


def trial_counts(text: str) -> list[int]:
    """Every "registry trial count N" in `text`, in order."""
    return [int(number.replace(",", "")) for number in _TRIAL_COUNT.findall(text)]


def trial_count_problems(root: Path) -> list[str]:
    """The README's trial count against the newest in the progress log (the count only ever grows)."""
    readme, progress = (trial_counts(_read(root, name)) for name in (README, PROGRESS))
    missing = [
        f'{name}: no "Registry trial count N" found'
        for name, counts in ((README, readme), (PROGRESS, progress))
        if not counts
    ]
    if missing:
        return missing
    newest = max(progress)
    return [
        f"{README}: registry trial count {count:,}, but the newest in {PROGRESS} is {newest:,}"
        for count in readme
        if count != newest
    ]


def check(root: Path) -> list[str]:
    """Every problem found in the documents under `root`, one message each."""
    return [
        *journal_problems(root),
        *index_table_problems(root),
        *overview_problems(root),
        *broken_links(root),
        *trial_count_problems(root),
    ]


def main(argv: Sequence[str] | None = None) -> int:
    """Print the problems; exit code 1 if there are any."""
    parser = argparse.ArgumentParser(
        description="Check the documents' links, index, overview and trial count."
    )
    parser.add_argument("--root", type=Path, default=Path(), help="repository root (default: here)")
    problems = check(parser.parse_args(argv).root)
    for problem in problems:
        print(problem, file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
