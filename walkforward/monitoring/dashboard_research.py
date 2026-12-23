"""What the project is researching, for the dashboard: read from the documents and the registry.

The journal (`docs/journal.md`) sorts every study by type and outcome and describes it in a line; the
roadmap (`docs/roadmap.md`) says what works, waits, runs and comes next. Study scripts register their runs
with the study's file name in the run's config (`journal`), which ties a run to its verdict. Nothing about
a study is written down here, so the page follows the documents. A missing document or section reads as
empty: the dashboard says so instead of failing.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pandas as pd
import yaml
from pydantic import Field

from walkforward.config import StrictModel, SystemConfig
from walkforward.monitoring.dashboard_data import Paths, _query
from walkforward.research.registry import at_1x

INDEX_HEADING = "Index by type and outcome"
STUDIES_HEADING = "Every study"
WAITING = "Waiting"
SHELVED = "Shelved, not run"  # ruled out by its costs or power before any result was looked at
MEASURED = "Measured"
UNSORTED = "Not in the index"
STUDY_COLUMNS = ["date", "study", "outcome", "type", "title", "summary", "file"]

_DATED = re.compile(r"^(\d{4}-\d{2}-\d{2})-(.+)$")
_NAME = re.compile(r"`([^`]+)`(?:\s*\(([^)]*)\))?")
_LINK = re.compile(r"(?<!!)\[((?:[^\]\[]|\[[^\]]*\])*)\]\(([^)\s]+)\)")
_STUDY_LINE = re.compile(r"^- (\d{4}-\d{2}-\d{2}) \[(.+?)\]\(research_journal/([^)]+)\.md\):?\s*(.*)$")
_HEADING = re.compile(r"^(#+)\s+(.*)$")


# ---------------------------------------------------------------- reserved accounts
class ReservedAccount(StrictModel):
    keys: str  # which settings in .env it uses; matched with a sleeve's `keys`, never shown
    role: str
    size: float = Field(gt=0)


class DashboardConfig(StrictModel):
    reserved_accounts: list[ReservedAccount] = Field(default_factory=list)


def reserved_accounts(config: Path, system: SystemConfig) -> pd.DataFrame:
    """The reserved paper accounts and which enabled sleeve uses each. Columns: account, size, used_by."""
    raw = yaml.safe_load(config.read_text(encoding="utf-8")) if config.exists() else None
    users = {s.keys: f"{s.name}, from {s.start}" for s in system.paper.sleeves if s.enabled}
    rows = [
        {"account": a.role, "size": a.size, "used_by": users.get(a.keys, "unused")}
        for a in DashboardConfig.model_validate(raw or {}).reserved_accounts
    ]
    return pd.DataFrame(rows, columns=["account", "size", "used_by"])


# ---------------------------------------------------------------- markdown
def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.exists() else ""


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


def entry_url(stem: str) -> str:
    """The Journal page opened at a study's entry."""
    return f"journal?doc={quote(f'Research: {stem}')}"


def for_page(text: str) -> str:
    """A document's markdown made to work inside the dashboard: links to studies, and studies named in
    backticks, open the Journal page, other relative links become plain text (their files aren't served),
    and dollar amounts stay text (Streamlit reads `$...$` as a formula)."""

    def link(match: re.Match[str]) -> str:
        label, target = match[1], match[2]
        if re.match(r"[a-z][a-z0-9+.-]*:", target):
            return match[0]
        study = re.search(r"([^/#]+)\.md(?:#.*)?$", target)
        if study and _DATED.match(study[1]):
            return f"[{label}]({entry_url(study[1])})"
        return label

    def text_or_code(part: str) -> str:
        name = part.strip("`")
        if part.startswith("`"):
            return f"[{part}]({entry_url(name)})" if _DATED.match(name) else part
        return re.sub(r"(?<!\\)\$", r"\\$", part)

    parts = re.split(r"(```.*?```|`[^`\n]*`)", _LINK.sub(link, text), flags=re.DOTALL)
    return "".join(text_or_code(p) for p in parts)


def plain(text: str) -> str:
    """One line of markdown as plain text, for a table cell."""
    return " ".join(re.sub(r"\*\*|`", "", _LINK.sub(r"\1", text)).split())


# ---------------------------------------------------------------- studies
def _cells(row: str) -> list[str]:
    return [c.strip() for c in row.strip().strip("|").split("|")]


def study_index(journal: str) -> dict[str, tuple[str, str]]:
    """Study name (without its date) -> (type, outcome), from the journal's table and its line of
    measurements. The outcomes are the table's own column titles."""
    body = section(journal, INDEX_HEADING)
    rows = [_cells(line) for line in body.splitlines() if line.startswith("|")]
    out: dict[str, tuple[str, str]] = {}
    for cells in rows[2:]:
        for outcome, cell in zip(rows[0][1:], cells[1:], strict=False):
            for name, note in _NAME.findall(cell):
                out[name] = (cells[0], f"{outcome} ({note})" if note else outcome)
    for line in body.splitlines():
        if line.startswith("Measurements"):
            out |= {name: ("Measurement", MEASURED) for name, _ in _NAME.findall(line)}
    return out


def study_lines(journal: str) -> dict[str, dict[str, str]]:
    """Study file name -> its title and one-line summary in the journal's list."""
    out: dict[str, dict[str, str]] = {}
    current: list[str] | None = None
    texts: dict[str, list[str]] = {}
    for line in section(journal, STUDIES_HEADING).splitlines():
        found = _STUDY_LINE.match(line)
        if found:
            current = texts.setdefault(found[3], [])
            out[found[3]] = {"title": plain(found[2])}
            current.append(found[4])
        elif current is not None and line.startswith("  "):
            current.append(line)
        else:
            current = None
    return {stem: {**row, "summary": plain(" ".join(texts[stem]))} for stem, row in out.items()}


def studies(paths: Paths) -> pd.DataFrame:
    """Every study (one file in `docs/research_journal/`), newest first, with its type and outcome from the
    journal. A study the journal doesn't know yet is listed as "Not in the index", not left out."""
    journal = read_text(paths.docs_dir / "journal.md")
    index, lines = study_index(journal), study_lines(journal)
    rows = []
    for path in (paths.docs_dir / "research_journal").glob("*.md"):
        found = _DATED.match(path.stem)
        if found is None:
            continue
        kind, outcome = index.get(found[2], ("", UNSORTED))
        line = lines.get(path.stem, {"title": found[2].replace("-", " "), "summary": ""})
        rows.append(
            {"date": found[1], "study": found[2], "outcome": outcome, "type": kind, **line,
             "file": f"docs/research_journal/{path.name}"}
        )  # fmt: skip
    df = pd.DataFrame(rows, columns=STUDY_COLUMNS)
    return df.sort_values(["date", "study"], ascending=[False, True]).reset_index(drop=True)


def base_outcome(outcome: str) -> str:
    """The outcome without its note: "Lead (only lowers risk)" -> "Lead"."""
    return outcome.split(" (", maxsplit=1)[0]


def finished(outcomes: pd.Series) -> int:
    """Studies with a result: not waiting, shelved without a run, or missing from the index."""
    return int((~outcomes.map(base_outcome).isin([WAITING, SHELVED, UNSORTED])).sum())


def outcome_counts(df: pd.DataFrame) -> pd.DataFrame:
    """Studies per type (rows) and outcome (columns), with totals."""
    if df.empty:
        return pd.DataFrame()
    outcomes = df["outcome"].map(base_outcome)
    counts = pd.crosstab(df["type"].replace("", UNSORTED), outcomes)
    order = ["Passed its test", "Lead", "Failed", WAITING, MEASURED, SHELVED, UNSORTED]
    counts = counts[sorted(counts, key=lambda c: order.index(c) if c in order else len(order))]
    counts = counts.assign(Total=counts.sum(axis=1)).sort_values("Total", ascending=False, kind="stable")
    counts.loc["All"] = counts.sum()
    return counts.rename_axis("type").rename_axis(None, axis=1).reset_index()


# ---------------------------------------------------------------- runs
def headline_row(metrics: dict[str, Any]) -> dict[str, Any]:
    """The part of a study's metrics its headline Sharpe comes from: study scripts keep each rule's or
    period's numbers under `rows` (or `1x`) and repeat one of them as the run's Sharpe. Empty if unclear."""
    if isinstance(metrics.get("1x"), dict):
        return dict(metrics["1x"])
    sharpe = at_1x(metrics.get("sharpe"))
    rows = metrics.get("rows")
    if sharpe is None or not isinstance(rows, dict):
        return {}
    return next((dict(r) for r in rows.values() if isinstance(r, dict) and r.get("sharpe") == sharpe), {})


def runs(paths: Paths, known: pd.DataFrame, limit: int | None = None) -> pd.DataFrame:
    """Registered research runs, newest first, each with its study and that study's outcome.

    `family` is the first part of the strategy name of a study script (`etf`, `options`, `screen`, ...);
    `failed` names the checks a run missed. `spy_sharpe` and `max_drawdown` fall back to the study's own
    headline numbers, so study runs don't show empty cells for figures they do have."""
    sql = (
        "SELECT run_id, created_at, kind, name, strategy, start, end, metrics_json, checks_json, "
        "report_path, COALESCE(json_extract(config_json, '$.journal'), '') AS journal FROM runs "
        "WHERE holdout = 0 AND kind != 'reproduce' ORDER BY created_at DESC, run_id DESC"
    )
    raw = _query(paths.registry, sql + (" LIMIT ?" if limit else ""), (limit,) if limit else ())
    outcomes = dict(zip(known["file"].map(lambda f: Path(f).stem), known["outcome"], strict=True))
    out = []
    for r in raw.to_dict("records"):
        metrics, checks = json.loads(r["metrics_json"]), json.loads(r["checks_json"])
        head = headline_row(metrics)
        journal = Path(r["journal"]).stem if r["journal"] else ""
        spy = metrics.get("benchmark_sharpe", metrics.get("spy_sharpe", head.get("spy_sharpe")))
        judged = [c for c in checks if c.get("passed") is not None]
        out.append(
            {
                "run_id": r["run_id"],
                "created_at": r["created_at"],
                "name": r["name"],
                "kind": r["kind"],
                "family": r["strategy"].split(":")[0] if journal else "",
                "study": journal,
                "outcome": outcomes.get(journal, UNSORTED) if journal else "",
                "sharpe": at_1x(metrics.get("sharpe")),
                "spy_sharpe": spy,
                "max_drawdown": metrics.get("max_drawdown", head.get("max_drawdown", head.get("drawdown"))),
                "checks": f"{sum(bool(c['passed']) for c in judged)} of {len(judged)}" if judged else "",
                "failed": ", ".join(str(c.get("name", "?")) for c in judged if not c["passed"]),
                "start": r["start"],
                "end": r["end"],
                "report": r["report_path"],
            }
        )  # fmt: skip
    df = pd.DataFrame(
        out,
        columns=["run_id", "created_at", "name", "kind", "family", "study", "outcome", "sharpe", "spy_sharpe",
                 "max_drawdown", "checks", "failed", "start", "end", "report"],
    )  # fmt: skip
    numeric = ["sharpe", "spy_sharpe", "max_drawdown"]
    return df.assign(**{c: pd.to_numeric(df[c], errors="coerce") for c in numeric})
