"""Crafted registries and rows: made-up files in temp folders."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from walkforward.agent import untrusted
from walkforward.agent.untrusted import CHECKS, MergeError, fault, open_untrusted
from walkforward.research.registry import Registry

NOW = datetime(2026, 12, 22, 20, tzinfo=UTC)
ENDLESS = "WITH RECURSIVE c(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM c) SELECT n FROM c WHERE n < 0"
TRIAL = {
    "run_id": "r", "created_at": "2026-12-22T19:00:00+00:00", "kind": "sweep", "name": "n", "strategy": "s",
    "author": "a", "params_json": "{}", "start": "2020-01-02", "end": "2026-06-18", "sharpe": 1.0,
    "daily_sharpe": None, "total_return": 1, "sessions": 9, "counted": 1,
}  # fmt: skip
RUN = {
    "run_id": "20261222-010101-aaaaaaaa", "created_at": "2026-12-22T19:00:00+00:00", "kind": "backtest",
    "name": "n", "config_json": '{"run": {}}', "metrics_json": '{"sharpe": {"1.0": 0.5}, "note": "x"}',
    "checks_json": '[{"name": "a", "passed": null}]', "seed": 1, "start": "2020-01-02", "end": "2026-06-18",
    "holdout": 0,
}  # fmt: skip


@pytest.fixture
def db(tmp_path: Path) -> Path:
    return Registry(tmp_path / "registry.db").path


def sql(path: Path, *statements: str) -> None:
    with closing(sqlite3.connect(path)) as con, con:
        for s in statements:
            con.execute(s)


def test_the_registrys_own_file_is_accepted(db: Path) -> None:
    sql(db, "CREATE TABLE more (a TEXT PRIMARY KEY)")
    with open_untrusted(db) as con:
        assert con.execute("SELECT COUNT(*) FROM trials").fetchone()[0] == 0


@pytest.mark.parametrize(
    "statement",
    [
        f"CREATE VIEW v AS {ENDLESS}",
        f"CREATE TRIGGER t BEFORE DELETE ON trials BEGIN {ENDLESS}; END",
        "CREATE INDEX i ON trials (name)",
        "CREATE VIRTUAL TABLE f USING fts5(a)",
    ],
)
def test_foreign_objects_are_refused(statement: str, db: Path) -> None:
    sql(db, statement)
    with pytest.raises(MergeError, match=r"registry\.db stopped: it holds a foreign"), open_untrusted(db):
        pass


def test_a_changed_trigger_of_the_registry_is_refused(db: Path) -> None:
    sql(
        db,
        "DROP TRIGGER studies_no_delete",
        f"CREATE TRIGGER studies_no_delete BEFORE DELETE ON studies BEGIN {ENDLESS}; END",
    )
    with pytest.raises(MergeError, match="foreign trigger"), open_untrusted(db):
        pass


def test_an_endless_query_is_stopped(db: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(untrusted, "TIME_LIMIT_SECONDS", 0.2)
    with pytest.raises(MergeError, match=r"took over 0\.2 s"), open_untrusted(db) as con:
        con.execute(ENDLESS).fetchall()
    with pytest.raises(MergeError, match="no such table"), open_untrusted(db) as con:
        con.execute("SELECT * FROM missing")


def test_size_limits(db: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(MergeError, match="too big"), open_untrusted(db) as con:
        con.execute("SELECT zeroblob(1000000000)").fetchall()
    monkeypatch.setattr(untrusted, "MAX_FILE_BYTES", 100)
    with pytest.raises(MergeError, match="larger than 100 bytes"), open_untrusted(db):
        pass


def test_links_and_journals_that_name_another_file(db: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db.with_name("registry.db-journal").write_bytes(b"x" * 600 + untrusted.JOURNAL_MAGIC)
    with pytest.raises(MergeError, match="another file"), open_untrusted(db):
        pass
    monkeypatch.setattr(Path, "is_symlink", lambda self: self.name == "registry.db")
    with pytest.raises(MergeError, match=r"registry\.db is a link"), open_untrusted(db):
        pass


def test_a_journal_that_vanishes_during_the_check(db: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Path, "exists", lambda self: True)  # it was there a moment ago
    with open_untrusted(db) as con:
        assert con.execute("SELECT 1").fetchone()[0] == 1


@pytest.mark.parametrize("depth", [101, 1500, 5000])
def test_json_that_sqlite_may_not_read(depth: int) -> None:
    deep = '{"a":' + "[" * depth + "]" * depth + "}"
    assert fault("runs", RUN | {"config_json": deep}, list(RUN), NOW) == "config_json"
    fine = '{"a":' + "[" * 99 + "]" * 99 + "}"
    assert fault("runs", RUN | {"config_json": fine}, list(RUN), NOW) is None


def test_sound_rows() -> None:
    assert fault("trials", TRIAL, list(TRIAL), NOW) is None
    assert fault("runs", RUN, list(RUN), NOW) is None


@pytest.mark.parametrize(
    ("table", "column", "value"),
    [
        ("trials", "daily_sharpe", "abc"),
        ("trials", "daily_sharpe", float("inf")),
        ("trials", "sharpe", 1e9),
        ("trials", "sessions", -1),
        ("trials", "counted", 2),
        ("trials", "kind", "other"),
        ("trials", "name", "n" * 2000),
        ("trials", "name", b"n"),
        ("trials", "params_json", "[]"),
        ("trials", "end", "2026-12-23"),  # tomorrow
        ("trials", "end", "2019-01-01"),  # before the start
        ("trials", "start", "20200102"),
        ("trials", "created_at", "2026-12-22T21:00:00+00:00"),  # in an hour
        ("trials", "created_at", "2026-12-22T19:00:00"),  # no time zone
        ("trials", "created_at", "2026-12-22T14:00:00-05:00"),  # would sort wrongly
        ("trials", "created_at", None),
        ("runs", "run_id", "../../escape"),
        ("runs", "holdout", 1),
        ("runs", "config_json", '{"run": 1}'),
        ("runs", "config_json", "[" * 100_000),
        ("runs", "metrics_json", "[]"),
        ("runs", "metrics_json", '{"sharpe": "x"}'),
        ("runs", "metrics_json", '{"sharpe": {"1.0": "x"}}'),
        ("runs", "metrics_json", '{"sharpe": NaN}'),
        ("runs", "metrics_json", '{"sharpe": 1e999}'),
        ("runs", "checks_json", '[{"passed": true}]'),
        ("runs", "checks_json", '[{"name": "a", "passed": "yes"}]'),
    ],
)
def test_unusable_values(table: str, column: str, value: Any) -> None:
    good = {"trials": TRIAL, "runs": RUN}[table]
    assert fault(table, good | {column: value}, list(good), NOW) == column


def test_missing_columns_and_other_tables() -> None:
    assert fault("trials", {}, ["name"], NOW) == "name"
    launcher = {"started_at": "2026-12-22T19:00:00+00:00", "mode": "weekly", "cost_usd": 1.0}
    assert fault("agent_runs", launcher, list(launcher), NOW) is None
    plain = {"metrics_json": '{"sharpe": 1.0}'}  # the digest reads a model's per cost multiple
    assert fault("model_versions", plain, list(plain), NOW) == "metrics_json"
    assert set(CHECKS) == {"trials", "runs", "model_versions", "agent_runs"}
