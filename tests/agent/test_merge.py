"""The agent's own registry and its merge into the main one: made-up runs in temp folders."""

from __future__ import annotations

import shutil
import sqlite3
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from pathlib import Path, PurePosixPath
from typing import Any

import pytest
import yaml

from walkforward.agent import merge
from walkforward.agent.merge import history_problem, merge_now
from walkforward.agent.untrusted import MergeError
from walkforward.config import SystemConfig, load_system_config
from walkforward.research.registry import ModelVersionRecord, Registry, RunRecord, TrialRecord

REPO = Path(__file__).resolve().parents[2]
TODAY = date(2026, 12, 22)  # research cutoff 2026-06-22
NOW = datetime(2026, 12, 22, 19, 50, tzinfo=UTC)
BEFORE = "2026-12-22T19:00:00+00:00"


def trial(
    name: str = "a", end: str = "2026-06-18", daily: float | None = 0.01, counted: bool = True
) -> TrialRecord:
    return TrialRecord(
        run_id="r", kind="backtest", name=name, strategy="s", author="agent", params={"p": name}, start="2020-01-02",
        end=end, sharpe=1.0, daily_sharpe=daily, total_return=0.1, sessions=100, counted=counted, created_at=BEFORE,
    )  # fmt: skip


def run(run_id: str, end: str = "2026-06-18", **over: Any) -> RunRecord:
    fields: dict[str, Any] = {
        "run_id": run_id, "kind": "backtest", "name": "n", "strategy": "s", "author": "agent", "config": {"k": 1},
        "config_hash": "c", "git_commit": "g", "data_hash": "d", "feature_hash": "f", "seed": 1,
        "start": "2020-01-02", "end": end, "metrics": {"sharpe": 1.0}, "report_path": "reports/x.html",
        "artifacts_path": f"experiments/runs/{run_id}", "created_at": BEFORE,
    }  # fmt: skip
    return RunRecord(**(fields | over))


@pytest.fixture
def system(tmp_path: Path) -> SystemConfig:
    base = load_system_config(REPO / "configs" / "system.yaml")
    folder = tmp_path / "experiments"
    research = base.research.model_copy(
        update={"registry": folder / "registry.db", "runs_dir": folder / "runs"}
    )
    main = Registry(folder / "registry.db")
    for i in range(5):
        main.record_trial(trial(f"old{i}", daily=0.01 * i))
    main.record_agent_run("weekly", "opus", 7.5, 50, 600, "ok", at=NOW - timedelta(days=2))
    return base.model_copy(update={"research": research})


@pytest.fixture
def main(system: SystemConfig) -> Registry:
    return Registry(system.research.registry)


@pytest.fixture
def agent(system: SystemConfig) -> Registry:
    """The agent's registry after the first pass."""
    merge_now(system, TODAY, NOW)
    return Registry(system.research.registry.parent / "agent" / "registry.db")


def sql(path: Path, *statements: str) -> None:
    with closing(sqlite3.connect(path)) as con, con:
        for s in statements:
            con.execute(s)


def same_statistics(a: Registry, b: Registry) -> bool:
    return a.trial_count() == b.trial_count() and a.trial_sharpe_variance() == pytest.approx(
        b.trial_sharpe_variance()
    )


# ---------------------------------------------------------------- what the container can reach
def test_the_agent_container_mounts_nothing_sensitive() -> None:
    path = REPO / "docker-compose.yml"
    if not path.exists():
        pytest.skip("not in the image")
    services = yaml.safe_load(path.read_text(encoding="utf-8"))["services"]
    agent = services["agent"]
    mounts = {}
    for m in agent["volumes"]:
        source, target = m.split(":")[:2]
        mounts[target] = PurePosixPath(source)
    assert set(map(str, mounts.values())) == {
        "agent-clone", "data/research", "experiments/agent", "experiments/agent/logs", "agent",
    }  # fmt: skip
    # launcher and agent share one registry: the budget gate, the trials and the history
    assert (
        mounts["/app/experiments"]
        == mounts["/work/WalkForward/experiments"]
        == PurePosixPath("experiments/agent")
    )
    for secret in ("experiments/registry.db", "experiments/runs", "experiments/models", "logs/paper.log",
                   "data/live", "data/bars", "data/manifest.sqlite", ".env", "docs"):  # fmt: skip
        assert not any(PurePosixPath(secret).is_relative_to(m) for m in mounts.values()), secret
    assert not {"env_file", "extends", "volumes_from", "configs", "secrets", "privileged"} & set(agent)
    assert agent["networks"] == ["agent-internal"]
    # the merging service sees both folders
    assert "./experiments:/app/experiments" in services["retrainer"]["volumes"]
    assert merge.FOLDER == "agent"


# ---------------------------------------------------------------- history
def test_the_agent_sees_the_count_and_past_results_but_nothing_after_the_cutoff(
    system: SystemConfig, main: Registry
) -> None:
    main.record_trial(trial("secret trial", end="2026-11-30", daily=0.9))
    main.record_run(run("20260701-000000-aaaaaaaa"))
    main.record_run(run("20260702-000000-bbbbbbbb", end="2026-11-30", name="secret late"))
    main.record_run(run("20260703-000000-cccccccc", holdout=True, name="secret holdout"))
    main.record_holdout_query("secret look", "r", True, {"sharpe": 2})
    main.record_promotion("promote", "20260701-000000-aaaaaaaa", reason="secret forward result")
    merge_now(system, TODAY, NOW)
    db = system.research.registry.parent / "agent" / "registry.db"
    mine = Registry(db)
    assert mine.trial_count() == main.trial_count() == 6  # the late one still counts
    assert mine.trials()["name"].tolist() == [f"old{i}" for i in range(5)] + ["(after the research cutoff)"]
    assert mine.trials()["daily_sharpe"].isna().tolist() == [False] * 5 + [True]
    assert mine.runs()["run_id"].tolist() == ["20260701-000000-aaaaaaaa"]
    known = mine.get_run("20260701-000000-aaaaaaaa")
    assert (known.config, known.artifacts_path, known.report_path) == ({"k": 1}, "", "")
    assert mine.holdout_queries().empty
    assert mine.champion() is None
    assert mine.agent_spend(2026, 12) == 7.5  # the budget gate counts what was spent before
    assert b"secret" not in db.read_bytes()
    # once the cutoff has passed them, trial and run appear
    merge_now(system, date(2027, 6, 30), NOW)
    assert mine.trials()["name"].iloc[-1] == "secret trial"
    assert len(mine.runs()) == 2


def test_a_runs_added_actions_stay_out_of_the_agents_registry(system: SystemConfig, main: Registry) -> None:
    """They can name reserved companies; the main registry keeps them for `wf reproduce`."""
    added = [["SHUT", "2020-03-02", "split", 2.0, 0.0]]
    run_id = "20260701-000000-aaaaaaaa"
    main.record_run(run(run_id, metrics={"sharpe": 1.0, "added_actions": added}))
    merge_now(system, TODAY, NOW)
    db = system.research.registry.parent / "agent" / "registry.db"
    assert Registry(db).get_run(run_id).metrics == {"sharpe": 1.0}
    assert b"SHUT" not in db.read_bytes()
    assert b"added_actions" not in db.read_bytes()
    merge_now(system, TODAY, NOW)  # nor with a later pass
    assert main.get_run(run_id).metrics["added_actions"] == added
    assert Registry(db).get_run(run_id).metrics == {"sharpe": 1.0}


def test_added_actions_that_an_old_merge_left_are_removed(
    system: SystemConfig, main: Registry, agent: Registry
) -> None:
    added = [["SHUT", "2020-03-02", "split", 2.0, 0.0]]
    ours, own = "20260701-000000-aaaaaaaa", "20260702-000000-bbbbbbbb"
    main.record_run(run(ours, metrics={"sharpe": 1.0, "added_actions": added}))
    copied = {"artifacts_path": "", "report_path": ""}  # as a merge writes ours
    agent.record_run(run(ours, metrics={"sharpe": 1.0, "added_actions": added}, **copied))
    public = [["OPEN", "2020-03-02", "split", 2.0, 0.0]]
    agent.record_run(run(own, metrics={"sharpe": 2.0, "added_actions": public}))
    assert b"SHUT" in agent.path.read_bytes()
    for _ in range(2):
        merge_now(system, TODAY, NOW)
        assert agent.get_run(ours).metrics == {"sharpe": 1.0}
        assert b"SHUT" not in agent.path.read_bytes()  # nor in the file's free space
        assert agent.get_run(own).metrics["added_actions"] == public  # its own, from the public table
    assert main.get_run(ours).metrics["added_actions"] == added


# ---------------------------------------------------------------- merging
def test_every_trial_is_counted_once(system: SystemConfig, main: Registry, agent: Registry) -> None:
    assert same_statistics(main, agent)
    assert agent.record_trial(trial("new1", daily=0.05)) == 1  # its own ids start at 1
    agent.record_trial(trial("new1", daily=0.05))  # an identical second trial is a trial too
    diagnostic = trial("diagnostic", counted=False)
    diagnostic.kind = "diagnostic"
    agent.record_trial(diagnostic)
    main.record_trial(trial("elsewhere", daily=0.03))
    agent.record_agent_run("weekly", "opus", 2.0, 9, 60, "ok", at=NOW)
    report = merge_now(system, TODAY, NOW)
    assert (report.added["trials"], report.added["agent_runs"], report.problems) == (3, 1, [])
    assert main.trial_count() == 8  # 5 old, 2 counted new, 1 elsewhere
    assert main.trials()["name"].tolist()[-3:] == ["new1", "new1", "diagnostic"]
    assert same_statistics(main, agent)  # its own rows are not in the history a second time
    assert main.agent_spend(2026, 12) == agent.agent_spend(2026, 12) == 9.5
    assert merge_now(system, TODAY, NOW).added.get("trials", 0) == 0
    assert (main.trial_count(), len(main.trials())) == (8, 9)
    assert "nothing new" in merge_now(system, TODAY, NOW).line()


def test_a_run_that_crashed_keeps_its_trials(system: SystemConfig, main: Registry, agent: Registry) -> None:
    agent.record_trial(trial("crashed"))  # no run row follows
    merge_now(system, TODAY, NOW)
    assert main.trial_count() == 6


def test_a_crash_inside_the_merge_loses_and_doubles_nothing(
    system: SystemConfig, main: Registry, agent: Registry, monkeypatch: pytest.MonkeyPatch
) -> None:
    for i in range(3):
        agent.record_trial(trial(f"new{i}"))
    real = merge._note

    def note(con: Any, table: str, source_id: str, at: str, main_id: int) -> None:
        if source_id == "2":
            raise KeyboardInterrupt
        real(con, table, source_id, at, main_id)

    monkeypatch.setattr(merge, "_note", note)
    with pytest.raises(KeyboardInterrupt):
        merge_now(system, TODAY, NOW)
    assert main.trial_count() == 5  # all of the transaction or nothing
    monkeypatch.setattr(merge, "_note", real)
    refresh = merge._refresh
    monkeypatch.setattr(
        merge, "_refresh", lambda *a: (_ for _ in ()).throw(sqlite3.OperationalError("disk I/O"))
    )
    with pytest.raises(sqlite3.OperationalError):  # merged, but the agent's copy is not refreshed
        merge_now(system, TODAY, NOW)
    assert main.trial_count() == 8
    monkeypatch.setattr(merge, "_refresh", refresh)
    merge_now(system, TODAY, NOW)
    assert main.trial_count() == agent.trial_count() == 8


def test_runs_files_and_models(
    system: SystemConfig, main: Registry, agent: Registry, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder, run_id = agent.path.parent, "20261222-200000-dddddddd"
    (folder / "runs" / run_id / "sub").mkdir(parents=True)
    (folder / "runs" / run_id / "daily_equity.parquet").write_bytes(b"equity")
    agent.record_run(run(run_id, author="human"))
    agent.record_run(run("20261222-200001-eeeeeeee", artifacts_path="experiments/models/ridge-1"))
    agent.record_run(run("other"))  # not the usual id: its row counts, no path is made of it
    agent.record_model_version(
        ModelVersionRecord(
            "ridge-1", "ridge", "f", "2020-01-02", "2021-01-02", "d", "g", {}, {"sharpe": {"1.0": 0.5}},
            "../elsewhere", BEFORE,
        )
    )  # fmt: skip
    agent.record_trial(trial("with files"))

    def full(*_: object) -> None:
        raise OSError("no space")

    with monkeypatch.context() as m:
        m.setattr(shutil, "copyfile", full)
        assert (
            f"rows of runs not merged: 1 (first: '{run_id}', no space)"
            in merge_now(system, TODAY, NOW).line()
        )
    assert main.trial_count() == 6  # trials don't wait for files
    assert len(main.runs()) == 2  # no run without its files, but the others; next pass
    report = merge_now(system, TODAY, NOW)
    assert (report.copied, report.added["runs"], report.problems) == (1, 1, [])
    dest, models = system.research.runs_dir / run_id, folder / "models" / "ridge-1"
    assert [p.name for p in dest.iterdir()] == ["daily_equity.parquet"]
    merged = main.get_run(run_id)
    assert (merged.artifacts_path, merged.author, merged.report_path) == (dest.as_posix(), "agent", "")
    assert main.get_run("20261222-200001-eeeeeeee").artifacts_path == models.as_posix()  # not copied
    assert main.model_version("ridge-1").path == models.as_posix()
    assert main.get_run("other").artifacts_path == ""
    assert set(main.trials()["author"]) == {"agent"}
    assert merge_now(system, TODAY, NOW).copied == 0
    assert [p.name for p in system.research.runs_dir.iterdir()] == [run_id]


def test_an_idle_pass_does_not_write_to_the_main_registry(system: SystemConfig, agent: Registry) -> None:
    agent.record_trial(trial())
    merge_now(system, TODAY, NOW)

    def change_counter() -> bytes:
        return system.research.registry.read_bytes()[24:28]

    before = change_counter()
    merge_now(system, TODAY, NOW + timedelta(hours=1))
    assert change_counter() == before
    assert history_problem(agent.path, NOW + timedelta(hours=24)) is None  # but the agent's was refreshed


def test_a_long_backlog_comes_in_parts(
    system: SystemConfig, main: Registry, agent: Registry, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(merge, "MAX_NEW_ROWS", 2)
    for _ in range(3):
        agent.record_trial(trial())
    assert "wait for the next pass" in merge_now(system, TODAY, NOW).line()
    assert main.trial_count() == 7
    assert merge_now(system, TODAY, NOW).problems == []
    assert main.trial_count() == agent.trial_count() == 8


def test_versions_that_know_different_columns(system: SystemConfig, main: Registry, agent: Registry) -> None:
    agent.record_trial(trial())
    sql(agent.path, "ALTER TABLE trials ADD COLUMN newer TEXT DEFAULT ''")
    assert merge_now(system, TODAY, NOW).problems == []
    assert main.trial_count() == agent.trial_count() == 6


# ---------------------------------------------------------------- the agent tampers
@pytest.mark.parametrize(
    "change",
    ["daily_sharpe = 'abc'", "params_json = '{'", "created_at = '2099-01-01T00:00:00+00:00'", "kind = 'x'"],
)
def test_an_unusable_trial_counts_without_its_result(
    change: str, system: SystemConfig, main: Registry, agent: Registry
) -> None:
    spread = main.trial_sharpe_variance()
    agent.record_trial(trial("broken", daily=0.5))
    sql(agent.path, f"UPDATE trials SET {change} WHERE id > 0")
    agent.record_trial(trial("good", daily=0.02))
    report = merge_now(system, TODAY, NOW)
    assert (
        f"unusable rows of trials, counted without their results: 1 (first: id 1, column {change.split(maxsplit=1)[0]})"
        in (report.line())
    )
    assert main.trial_count() == 7
    assert main.trials()["name"].tolist()[-2:] == ["(unusable row)", "good"]
    assert main.trial_sharpe_variance() != spread  # readable, and it holds the good one
    assert merge_now(system, TODAY, NOW).problems == []


def test_unusable_runs_stay_out(system: SystemConfig, main: Registry, agent: Registry) -> None:
    agent.record_run(run("20261222-010101-aaaaaaaa"))
    sql(agent.path, "UPDATE runs SET metrics_json = '{', config_json = '{'")
    agent.record_run(run("20261222-010102-bbbbbbbb"))
    agent.record_agent_run("weekly", "opus", 1.0, 1, 1, "ok", at=NOW)
    agent.record_agent_run("weekly", "opus", -1000.0, 1, 1, "ok", at=NOW)
    sql(agent.path, "UPDATE agent_runs SET cost_usd = 'x' WHERE id = 1")
    report = merge_now(system, TODAY, NOW)
    assert (
        "rows of runs not merged: 1 (first: '20261222-010101-aaaaaaaa', column config_json" in report.line()
    )
    assert "unusable rows of agent_runs, not merged: 1 (first: id 1, column cost_usd)" in report.line()
    assert "negative cost, taken as 0: 1 (first: id 2)" in report.line()
    assert main.leaderboard()["run_id"].tolist() == ["20261222-010102-bbbbbbbb"]
    assert main.agent_spend(2026, 12) == 7.5
    assert merge_now(system, TODAY, NOW).problems == []


@pytest.mark.parametrize("key", ["NULL", "CAST(x'ff41' AS TEXT)"])
def test_a_run_without_a_usable_id_stops_nothing(
    key: str, system: SystemConfig, main: Registry, agent: Registry
) -> None:
    agent.record_run(run("20261222-010101-aaaaaaaa"))
    sql(agent.path, f"UPDATE runs SET run_id = {key}")
    agent.record_run(run("20261222-010102-bbbbbbbb"))
    agent.record_trial(trial())
    assert "column run_id is unusable" in merge_now(system, TODAY, NOW).line()
    assert main.runs()["run_id"].tolist() == ["20261222-010102-bbbbbbbb"]
    assert main.trial_count() == agent.trial_count() == 6
    assert merge_now(system, TODAY, NOW).problems == []


def test_a_huge_value_costs_only_its_row(
    system: SystemConfig, main: Registry, agent: Registry, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("walkforward.agent.untrusted.MAX_VALUE_BYTES", 100_000)
    agent.record_trial(trial("x" * 200_000))
    agent.record_trial(trial("good"))
    assert "counted without their results: 1 (first: id 1," in merge_now(system, TODAY, NOW).line()
    assert main.trial_count() == agent.trial_count() == 7


def test_a_huge_run_folder_costs_only_its_run(
    system: SystemConfig, main: Registry, agent: Registry, monkeypatch: pytest.MonkeyPatch
) -> None:
    big = agent.path.parent / "runs" / "20261222-010101-aaaaaaaa"
    big.mkdir(parents=True)
    (big / "big.parquet").write_bytes(b"0" * 50)
    monkeypatch.setattr(merge, "MAX_FILE_BYTES", 49)
    agent.record_run(run(big.name))
    agent.record_run(run("20261222-010102-bbbbbbbb"))
    later = NOW + timedelta(hours=1)
    line = merge_now(system, TODAY, later).line()
    assert f"'{big.name}', the files in {big} are larger than 49 bytes" in line
    assert main.runs()["run_id"].tolist() == ["20261222-010102-bbbbbbbb"]
    assert history_problem(agent.path, later + timedelta(hours=24)) is None  # refreshed all the same


def test_an_uncounted_trial_is_reported(system: SystemConfig, main: Registry, agent: Registry) -> None:
    agent.record_trial(trial("hidden", counted=False))
    assert "stored as not counted" in merge_now(system, TODAY, NOW).line()
    assert merge_now(system, TODAY, NOW).problems == []


def test_files_for_a_run_of_the_main_registry_are_not_copied(
    system: SystemConfig, main: Registry, agent: Registry
) -> None:
    run_id = "20261201-010101-bbbbbbbb"
    main.record_run(run(run_id, author="human"))
    merge_now(system, TODAY, NOW)
    forged = agent.path.parent / "runs" / run_id
    forged.mkdir(parents=True)
    (forged / "daily_equity.parquet").write_text("forged", encoding="utf-8")
    sql(agent.path, "UPDATE runs SET created_at = '2026-12-22T19:30:00+00:00'")
    report = merge_now(system, TODAY, NOW)
    assert "the main registry holds another one" in report.line()
    assert not (system.research.runs_dir / run_id).exists()


def test_deleted_rows(system: SystemConfig, main: Registry, agent: Registry) -> None:
    agent.record_trial(trial("kept"))
    merge_now(system, TODAY, NOW)
    agent.record_trial(trial("hidden"))
    sql(agent.path, "DELETE FROM trials", "DELETE FROM agent_runs")
    report = merge_now(system, TODAY, NOW)
    assert "2 rows of trials were deleted" in report.line()
    assert main.trial_count() == agent.trial_count() == 6  # what was merged comes back
    assert agent.agent_spend(2026, 12) == 7.5  # and so does the spend
    assert merge_now(system, TODAY, NOW).problems == []  # reported once


def test_a_registry_made_anew(system: SystemConfig, main: Registry, agent: Registry) -> None:
    agent.record_trial(trial("first"))
    merge_now(system, TODAY, NOW)
    agent.path.unlink()
    again = Registry(agent.path)
    assert "no history" in str(history_problem(agent.path, NOW))
    later = trial("second")
    later.created_at = "2026-12-22T19:40:00+00:00"
    assert again.record_trial(later) == 1  # the same id as the first one's
    report = merge_now(system, TODAY, NOW)
    assert "made anew" in report.line()
    assert main.trial_count() == again.trial_count() == 7
    again.path.unlink()
    assert "deleted" in merge_now(system, TODAY, NOW).line()
    assert main.trial_count() == again.trial_count() == 7


def test_promotions_and_unknown_tables_are_skipped(
    system: SystemConfig, main: Registry, agent: Registry
) -> None:
    agent.record_promotion("promote", "mine")
    agent.record_trial(trial())
    sql(
        agent.path,
        'CREATE TABLE "my ""notes" (a TEXT)',
        """INSERT INTO "my ""notes" VALUES ('x')""",
        "CREATE TABLE empty (a TEXT)",
    )
    report = merge_now(system, TODAY, NOW)
    assert "1 rows into promotions: not merged" in report.line()
    assert "skipped: 1 (first: 'my \"notes')" in report.line()
    assert main.champion() is None
    assert main.trial_count() == 6
    assert merge_now(system, TODAY, NOW).problems == []


def study(name: str) -> tuple[str, str]:
    """A registered main test and its verdict, as SQL."""
    at = "'2027-01-05T10:00:00+00:00'"
    return (
        f"INSERT INTO studies VALUES ('{name}', {at}, 'human', 'g', 'test-{name}', 'SPY', 10, 0.005, 'c', '{{}}', "
        "'{}')",
        f"INSERT INTO study_results VALUES ('{name}', {at}, 'r', 4.0, 0.001, 900, 90, 'research pass', '[]')",
    )


def test_main_tests_go_out_but_never_in(system: SystemConfig, main: Registry, agent: Registry) -> None:
    declared, passed = study("owners")
    sql(main.path, declared)
    # a run with the name of the paid test would make it "already run"
    agent.record_run(run("20261222-010101-aaaaaaaa", name="test-owners"))
    assert "a registered main test that has not run" in merge_now(system, TODAY, NOW).line()
    assert main.runs().empty
    with pytest.raises(ValueError, match="main test of owners"):  # and the agent is told
        agent.check_run("test-owners")
    sql(main.path, passed)
    report = merge_now(system, TODAY, NOW)
    assert (report.problems, len(main.runs())) == ([], 1)  # nothing in its way any more
    assert agent.studies()["verdict"].tolist() == ["research pass"]
    # one it makes up, also in the way of the owner's next one, buys no points and no promotion
    sql(agent.path, *study("forged"), study("next")[0].replace("('next'", "('squat'"))
    sql(main.path, study("next")[0])
    report = merge_now(system, TODAY, NOW)
    assert "2 rows into studies: not merged" in report.line()
    assert "1 rows into study_results: not merged" in report.line()
    assert sorted(main.studies()["study"]) == ["next", "owners"]
    assert main.points_spent(2027) == 20
    assert merge_now(system, TODAY, NOW).problems == []


def test_a_foreign_view_stops_the_pass_and_the_launcher(
    system: SystemConfig, main: Registry, agent: Registry
) -> None:
    sql(agent.path, "DROP TABLE trials", "CREATE VIEW trials AS SELECT 1 AS id, '2026' AS created_at")
    with pytest.raises(MergeError, match="foreign view: 'trials'"):
        merge_now(system, TODAY, NOW)
    assert "foreign view" in str(history_problem(agent.path, NOW))


def test_linked_and_huge_run_files_are_not_copied(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "run").mkdir()
    (tmp_path / "run" / "link").write_text("elsewhere", encoding="utf-8")
    with monkeypatch.context() as m:
        m.setattr(Path, "is_symlink", lambda self: self.name == "link")
        assert merge._copy_run(tmp_path / "run", tmp_path / "dest")
        assert list((tmp_path / "dest").iterdir()) == []
        m.setattr(Path, "is_symlink", lambda self: self.name == "run")
        assert not merge._copy_run(tmp_path / "run", tmp_path / "dest2")
    monkeypatch.setattr(merge, "MAX_FILE_BYTES", 3)
    with pytest.raises(MergeError, match="larger than"):
        merge._copy_run(tmp_path / "run", tmp_path / "dest3")


# ---------------------------------------------------------------- guards
def test_no_main_registry(system: SystemConfig) -> None:
    system.research.registry.unlink()
    with pytest.raises(MergeError, match="no main registry"):  # and none is made: it would look empty
        merge_now(system, TODAY)
    assert not system.research.registry.exists()


def test_a_run_needs_a_recent_history(system: SystemConfig, tmp_path: Path) -> None:
    db = system.research.registry.parent / "agent" / "registry.db"
    assert "does not exist" in str(history_problem(db, NOW))
    assert not db.exists()
    merge_now(system, TODAY)
    assert history_problem(db, datetime.now(UTC)) is None
    merge_now(system, TODAY, NOW)
    assert history_problem(db, NOW + timedelta(hours=23)) is None
    assert "last merge" in str(history_problem(db, NOW + timedelta(hours=25)))
    sql(db, "UPDATE agent_history SET refreshed_at = '9999-01-01T00:00:00+00:00'")
    assert "last merge" in str(history_problem(db, NOW))
    with pytest.MonkeyPatch.context() as m:

        def denied(*_: object) -> None:
            raise PermissionError("denied")

        m.setattr(merge, "open_untrusted", denied)
        assert "denied" in str(history_problem(db, NOW))
    for unreadable in ("'x'", "'2026-12-22'", "x'ff'"):
        sql(db, f"UPDATE agent_history SET refreshed_at = {unreadable}")
        assert "can't be read" in str(history_problem(db, NOW)), unreadable
