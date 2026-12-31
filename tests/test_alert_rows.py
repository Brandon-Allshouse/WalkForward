"""Every critical alert and warning has a row in the runbook's table, found by the title the alert shows.

Read from the source, so without running it. Not seen: `halted` for each reason, the names of new jobs, and
a title that reaches the alerter in a way other than those in `title_nodes`.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Iterator
from fnmatch import fnmatchcase
from itertools import product
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
LEVELS = {"Level.CRITICAL", "Level.WARN"}
# Titles without a text of their own, or worded differently in the table: why no row is asked for.
BY_HAND = {
    "title": "passed on: the text is read where it is made",
    "str(title)": "passed on from another process",
    "row['title']": "an earlier alert, sent again",
    "what": "passed on by Alerter._name, whose two titles are in the table",
    "s.cfg.name": "SplitDate.alert makes a body, not an alert",
    "f\"{title}: {', '.join(map(str, missed))}\"": "in ALSO",
    "missing": "in ALSO",
    "f'alert via {sink.name} failed'": "in ALSO",
    "f'agent {r.mode} run: {r.outcome}'": "row `agent weekly run ...`",
    "f\"agent {mode} run {('could not start' if known else 'failed')}\"": "row `agent weekly run ...`",
}
# Put together at run time, from a job's name for example: these need a row too.
ALSO = [f"paper job {job} missed" for job in (
    "submit", "fill_check", "intraday", "warm_up", "review", "digest", "backup_check"
)] + [
    "missed session: *", "missed sessions: *", "demoted, but not in the registry: * -> *", "Daily review *",
    "alert via discord failed",
] + [f"{job} {end}" for end in ("failed", "missed") for job in (
    "retrainer job snapshot", "retrainer job data_refresh", "retrainer job agent_merge",
    "retrainer job retrain", "retrainer job backup", "collector job eod", "collector job minute",
)]  # fmt: skip


def forms(node: ast.expr, names: dict[str, str]) -> list[str]:
    """The texts an expression can give, `*` for what is only known at run time."""
    match node:
        case ast.Constant(value=str(text)):
            return [text]
        case ast.Name(id=name) if name in names:
            return [names[name]]
        case ast.FormattedValue(value=value):
            return forms(value, names)
        case ast.IfExp(body=a, orelse=b):
            return forms(a, names) + forms(b, names)
        case ast.JoinedStr(values=parts):
            return ["".join(p) for p in product(*(forms(v, names) for v in parts))]
        case ast.BinOp(left=a, op=ast.Add(), right=b):
            return [x + y for x, y in product(forms(a, names), forms(b, names))]
    return ["*"]


def title_nodes(tree: ast.AST) -> Iterator[tuple[ast.expr, str]]:
    """Each alert's title and what the callee adds to it."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Tuple) and len(node.elts) == 3 and ast.unparse(node.elts[0]) in LEVELS:
            yield node.elts[1], ""
        if not isinstance(node, ast.Call) or not node.args:
            continue
        args, called = node.args, getattr(node.func, "attr", "")
        if ast.unparse(node.func) == "warn":  # handed over as a function
            yield args[0], ""
        if called in {"alert", "_tell", "_say"} or (
            called in {"critical", "warn"} and "alerter" in ast.unparse(node.func)
        ):
            yield args[0], ""
        elif len(args) > 1 and called == "_safe":
            yield args[1], " failed"
        elif len(args) > 1 and ast.unparse(args[0]) in LEVELS | {
            "self.alerter.warn",
            "self.alerter.critical",
        }:
            yield args[1], ""


def bare(title: str) -> str:
    """Without the sleeve's name in front, which the table leaves out or writes as `<sleeve>`."""
    title = re.sub(r"^(\*:? )+", "", re.sub(r"<[^>]+>|\b\d+\b", "*", title))
    return title.replace("...", "*")


def table_titles(runbook: str) -> set[str]:
    table = runbook.split("\n| The alert says |")[1].split("\n\n", maxsplit=1)[0]
    return {bare(t) for row in table.splitlines()[2:] for t in re.findall(r"`([^`]+)`", row.split(" | ")[0])}


def has_row(title: str, rows: set[str]) -> bool:
    return any(fnmatchcase(title, row) for row in rows)


def without_row(sources: dict[str, str], runbook: str) -> list[str]:
    rows, trees = table_titles(runbook), {name: ast.parse(text) for name, text in sources.items()}
    own = {
        name: {t.id: n.value.value for n in tree.body if isinstance(n, ast.Assign) for t in n.targets
               if isinstance(t, ast.Name) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str)}
        for name, tree in trees.items()
    }  # fmt: skip
    shared = {k: v for names in own.values() for k, v in names.items()}
    return [
        f"{name}:{node.lineno}: `{title}`"
        for name, tree in trees.items()
        for node, end in title_nodes(tree)
        if ast.unparse(node) not in BY_HAND
        for title in (bare(form + end) for form in forms(node, shared | own[name]))
        if not has_row(title, rows)
    ]


def test_every_alert_has_a_row() -> None:
    files = sorted((REPO_ROOT / "walkforward").rglob("*.py"))
    sources = {f.relative_to(REPO_ROOT).as_posix(): f.read_text(encoding="utf-8") for f in files}
    if not (REPO_ROOT / "docs").is_dir():  # the Docker image has no docs/; the other test runs have it
        pytest.skip("no docs/ in this checkout")
    runbook = (REPO_ROOT / "docs/runbook.md").read_text(encoding="utf-8")
    rows = table_titles(runbook)
    missing = without_row(sources, runbook) + [f"ALSO: `{t}`" for t in ALSO if not has_row(t, rows)]
    assert not missing, (
        "alerts without a row in docs/runbook.md, 'What to do at a critical alert'. Add the title in backticks "
        "to a row's first cell (`<...>` for what varies), or to BY_HAND with the reason:\n"
        + "\n".join(missing)
    )


def test_what_is_noticed() -> None:
    code = """
LOST = "prices missing"
class A:
    def f(self):
        self.alerter.critical(f"{self.name}: no bars for {day}", "text")
        self.alerter.warn(LOST)
        self._safe(run, "costs")
        alarms = [(Level.WARN, "exit after" + (" a split" if x else " a merger"), "text")]
        self.alerter.info("not asked for")
"""
    head = "x\n| The alert says | What |\n|---|---|\n"
    rows = ["| `no bars for <date>` | a |\n", "| `prices missing` | b |\n", "| `costs failed` | c |\n",
            "| `exit after a split`, `exit after a merger` | d |\n"]  # fmt: skip
    table = head + "".join(rows) + "\n`elsewhere`\n"
    assert without_row({"a.py": code}, table) == []
    assert without_row({"a.py": code.replace("no bars", "no prices")}, table) == ["a.py:5: `no prices for *`"]
    assert without_row({"a.py": code}, table.replace(rows[1], "")) == ["a.py:6: `prices missing`"]
    new = code + '        self.alerter.critical("elsewhere")\n'
    assert without_row({"a.py": new}, table) == ["a.py:10: `elsewhere`"]
