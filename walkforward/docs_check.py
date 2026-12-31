"""Check that the documents stay complete and connected.

Seven things slip easily when studies are written quickly:

- every study in `docs/research_journal/` is linked from its index, `docs/journal.md`;
- its table by type and outcome gives every study one outcome, in backticks and without the date;
- the index links each study only once (two lines about one study soon disagree);
- the README's tables under "Everything tested" have a row for every study, with the verdict that
  the index gives it (a study with several rows: its best one), and count the studies per verdict correctly;
- every relative link in `README.md` and `docs/*.md` leads somewhere, with the exact upper and lower case
  (Windows forgives a wrong case, Linux and GitHub don't);
- every such link to a place in a Markdown page (`#...`) matches a heading by GitHub's rules, or an `<a id>`
  (headings are the lines that start with `#`; underlined, indented or quoted ones aren't read,
  and HTML comments aren't skipped);
- the registry trial count in `README.md` is the newest one in `docs/progress.md`.

Not checked: links inside the journal's entries, and reference links (`[text][name]`). Not read as on GitHub:
link syntax inside code in a heading, and brackets or parentheses nested in a heading's link.

`tests/test_docs_check.py` runs it on this repository, so CI fails when a document falls behind. By hand:

    python -m walkforward.docs_check

The dashboard reads the journal's table with the functions here, so there is one reader for its format.
"""

from __future__ import annotations

import argparse
import posixpath
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Iterator, Sequence
from functools import cache
from html import unescape
from pathlib import Path
from urllib.parse import unquote

README = "README.md"
JOURNAL = "docs/journal.md"
PROGRESS = "docs/progress.md"
ENTRIES = "docs/research_journal"

INDEX_HEADING = "Index by type and outcome"
OVERVIEW_HEADING = "Everything tested"
WAITING = "Waiting"
SHELVED = "Shelved, not run"  # ruled out by its costs or power before any result was looked at
MEASURED = "Measured"

_FENCE = re.compile(r"^\s*(`{3,}|~{3,})([^`]*)$")
_CODE_SPAN = re.compile(r"`[^`]*`")
_LINK_TARGET = re.compile(r"\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
_NOT_RELATIVE = re.compile(r"^([a-z][a-z0-9+.-]*:|//)", re.IGNORECASE)
_NAME = re.compile(r"`([^`]+)`(?:\s*\(([^)]*)\))?")
_HEADING = re.compile(r"^(#+)\s+(.*)$")
_CLOSING_HASHES = re.compile(r"(\s+#+)?\s*$")
_INLINE_LINK = re.compile(r"(!?)\[([^\]]*)\]\([^)]*\)")
_TAG = re.compile(r"</?[a-z][^>]*>", re.IGNORECASE)
_UNDERSCORES = re.compile(r"(?<![\w\\])(__?)(\S|\S.*?\S)\1(?!\w)")  # _italic_ and __bold__, not snake_case
_EXPLICIT_ANCHOR = re.compile(r"<a\s[^>]*?\b(?:id|name)=[\"']([^\"']+)", re.IGNORECASE)
_DATE_PREFIX = re.compile(r"^\d{4}-\d{2}-\d{2}-")
_VERDICTS = {  # the README's words, best first -> the journal's outcomes
    "Passed, not proven": "Passed its test",
    "Lead": "Lead",
    "Failed": "Failed",
    "Measured": MEASURED,
    "Waiting": WAITING,
    "Not run": SHELVED,
}
_TRIAL_COUNT = re.compile(r"registry\s+trial\s+count:?\s+(\d[\d,]*)", re.IGNORECASE)


def _read(root: Path, name: str) -> str:
    return (root / name).read_text(encoding="utf-8")


def section(text: str, heading: str) -> str:
    """The body under the first heading that starts with `heading`, up to the next of its level or above."""
    level, body = 0, []
    for line in text.splitlines():
        found = _HEADING.match(line)
        if level and found and len(found[1]) <= level:
            break
        if level:
            body.append(line)
        elif found and found[2].startswith(heading):
            level = len(found[1])
    return "\n".join(body).strip()


def _cells(row: str) -> list[str]:
    return [c.strip() for c in row.strip().strip("|").split("|")]


def index_entries(journal: str) -> Iterator[tuple[str, str, str]]:
    """Every (study name without its date, type, outcome) in the journal's table and its line of
    measurements. The outcomes are the table's own column titles, with the study's note in brackets."""
    body = section(journal, INDEX_HEADING)
    rows = [_cells(line) for line in body.splitlines() if line.startswith("|")]
    for cells in rows[2:]:
        for outcome, cell in zip(rows[0][1:], cells[1:], strict=False):
            for name, note in _NAME.findall(cell):
                yield name, cells[0], f"{outcome} ({note})" if note else outcome
    for line in body.splitlines():
        if line.startswith("Measurements"):
            yield from ((name, "Measurement", MEASURED) for name, _ in _NAME.findall(line))


def study_index(journal: str) -> dict[str, tuple[str, str]]:
    """Study name (without its date) -> (type, outcome); a name listed twice keeps its last place."""
    return {name: (kind, outcome) for name, kind, outcome in index_entries(journal)}


def base_outcome(outcome: str) -> str:
    """The outcome without its note: "Lead (only lowers risk)" -> "Lead"."""
    return outcome.split(" (", maxsplit=1)[0]


def _unfenced(text: str) -> Iterator[tuple[int, str]]:
    """Every `(line number, line)` outside fenced code blocks. A block ends at a bare fence of the same
    character, at least as long as its first."""
    fence = ""
    for number, line in enumerate(text.splitlines(), start=1):
        found = _FENCE.match(line)
        if fence:
            if found and found[1].startswith(fence) and not found[2].strip():
                fence = ""
        elif found:
            fence = found[1]
        else:
            yield number, line


def links(text: str) -> Iterator[tuple[int, str, str]]:
    """Yield `(line number, target, anchor)` of every link inside the repository; code is skipped.
    The target of a link within the page is empty."""
    for number, line in _unfenced(text):
        for link in _LINK_TARGET.findall(_CODE_SPAN.sub("", line)):
            if not _NOT_RELATIVE.match(link):
                target, _, anchor = link.partition("#")
                yield number, unquote(target), unquote(anchor)


def relative_links(text: str) -> Iterator[tuple[int, str]]:
    """Yield `(line number, target)` of every link to another file, without its #anchor."""
    return ((number, target) for number, target, _ in links(text) if target)


def heading_anchor(heading: str) -> str:
    """The anchor GitHub gives a heading: its visible text in lower case, only letters, digits, `_`, `-`
    and spaces, each space as a hyphen."""
    text = _INLINE_LINK.sub(lambda link: "" if link[1] else link[2], _CLOSING_HASHES.sub("", heading))
    parts = text.split("`")  # every second part is code, where tags and underscores are plain text
    parts[::2] = [unescape(_UNDERSCORES.sub(r"\2", _TAG.sub("", part))) for part in parts[::2]]
    kept = (c for c in "".join(parts).lower() if c in " -" or _in_anchor(c))
    return "".join(kept).replace(" ", "-")


def _in_anchor(character: str) -> bool:
    """Letters, marks, digits and connectors such as `_`; `\\w` would also keep a raised 2 or a half."""
    category = unicodedata.category(character)
    return category[0] in "LM" or category in ("Nd", "Pc")


def anchors(text: str) -> set[str]:
    """Every anchor of a Markdown page: its `#` headings (a repeated one gets -1, -2, ...) and `<a id>`."""
    headings: set[str] = set()
    explicit: set[str] = set()
    for _, line in _unfenced(text):
        if heading := _HEADING.match(line):
            anchor = unique = heading_anchor(heading[2])
            repeats = 0
            while unique in headings:
                repeats += 1
                unique = f"{anchor}-{repeats}"
            headings.add(unique)
        explicit.update(_EXPLICIT_ANCHOR.findall(_CODE_SPAN.sub("", line)))
    return headings | explicit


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
    """Links in the README and `docs/*.md` to a file or a heading that doesn't exist."""

    @cache
    def read(name: str) -> str:
        return _read(root, name)

    @cache
    def exists(path: str) -> bool:
        return exists_exactly(root, path)

    @cache
    def anchors_of(name: str) -> set[str]:
        return anchors(read(name))

    problems: list[str] = []
    for document in [README, *(f"docs/{p.name}" for p in sorted((root / "docs").glob("*.md")))]:
        for line, target, anchor in links(read(document)):
            path = repo_path(document, target) if target else document
            if not exists(path):
                reason = "leads nowhere (missing, or different upper/lower case)"
                problems.append(f"{document}:{line}: link to {target} {reason}")
            elif anchor and path.endswith(".md") and anchor not in anchors_of(path):
                problems.append(f"{document}:{line}: link to #{anchor}: no such heading in {path}")
    return problems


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
    """Studies without exactly one outcome in the journal's table by type and outcome."""
    journal = _read(root, JOURNAL)
    if not section(journal, INDEX_HEADING):
        return [f'{JOURNAL}: no section "{INDEX_HEADING}"']
    outcomes: defaultdict[str, set[str]] = defaultdict(set)
    for name, _, outcome in index_entries(journal):
        outcomes[name].add(base_outcome(outcome))
    problems: list[str] = []
    for entry in sorted((root / ENTRIES).glob("*.md")):
        name = _DATE_PREFIX.sub("", entry.stem)
        if not outcomes[name]:
            problems.append(f"{JOURNAL}: `{name}` has no outcome in the index table ({ENTRIES}/{entry.name})")
        elif len(outcomes[name]) > 1:
            several = "; ".join(sorted(outcomes[name]))
            problems.append(f"{JOURNAL}: `{name}` has several outcomes in the index table: {several}")
    return problems


def overview_rows(overview: str) -> Iterator[dict[str, str]]:
    """Every table row of the README's overview, as column title -> cell; "" is its first cell."""
    titles: list[str] = []
    for line in overview.splitlines():
        if not line.startswith("|"):
            titles = []
        elif not titles:
            titles = _cells(line)
        elif set(line) - set("|-: "):
            cells = _cells(line)
            yield {"": cells[0], **dict(zip(titles, cells, strict=False))}


def overview_problems(root: Path) -> list[str]:
    """Studies missing from the README's overview, and verdicts or counts the journal's index contradicts."""
    overview = section(_read(root, README), OVERVIEW_HEADING)
    if not overview:
        return [f'{README}: no section "{OVERVIEW_HEADING}"']
    outcomes = {name: base_outcome(o) for name, (_, o) in study_index(_read(root, JOURNAL)).items()}
    found: defaultdict[str, list[str]] = defaultdict(list)  # a study's file -> the verdicts of its rows
    unclear: set[str] = set()  # studies with a row whose verdict can't be read: that row is reported
    counts: dict[str, str] = {}
    problems: list[str] = []
    for row in overview_rows(overview):
        verdict = base_outcome(row.get("Verdict", ""))
        files = [repo_path(README, target) for _, target in relative_links(row.get("Entry", ""))]
        if verdict not in _VERDICTS:
            known = "; ".join(_VERDICTS)
            problems.append(f'{README}: row "{row[""]}": verdict "{verdict}" is none of: {known}')
            unclear.update(files)
            continue
        if "Studies" in row:
            if verdict in counts:
                problems.append(f'{README}: the table of counts has "{verdict}" twice')
            counts[verdict] = row["Studies"]
        for file in files:
            found[file].append(verdict)
    studies: Counter[str] = Counter()
    for entry in sorted((root / ENTRIES).glob("*.md")):
        name = f"{ENTRIES}/{entry.name}"
        outcome = outcomes.get(_DATE_PREFIX.sub("", entry.stem))  # None: index_table_problems reports it
        studies[outcome or ""] += 1
        if name in unclear:
            continue
        if name not in found:
            problems.append(f'{README}: no row for {name} under "{OVERVIEW_HEADING}"')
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
