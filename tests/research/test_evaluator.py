"""The holdout evaluator on synthetic data: verdicts, limited output, budget, one look per family, refusals."""

from __future__ import annotations

import dataclasses
import json
import random
import re
import sqlite3
import subprocess
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any, TypeVar

import numpy as np
import pandas as pd
import pytest

from tests.engine.conftest import CAL, daily
from tests.research.test_runner import REPO_ROOT, D, experiment, run_config, system
from walkforward.config import EvaluatorConfig, load_config
from walkforward.data.sources.base import ACTION_COLUMNS
from walkforward.research import evaluator, runner
from walkforward.research.evaluator import EvaluatorError, HoldoutResult, candidate_key, evaluate
from walkforward.research.registry import Registry, RunRecord
from walkforward.strategies.base import ADJ_FACTOR
from walkforward.strategies.cash import Cash
from walkforward.strategies.registry import STRATEGIES

TODAY = D[-1]  # the holdout: the last ~6 months of the synthetic sessions
NOW = datetime(2024, 3, 15, 12, tzinfo=UTC)
LOOSE = EvaluatorConfig(min_sharpe=-100.0, min_research_sharpe_fraction=0.0, min_trades=0)
STRICT = EvaluatorConfig(min_sharpe=100.0, min_research_sharpe_fraction=0.5, min_trades=10_000)


def rising_inputs() -> runner.RunInputs:
    """A rises steadily (with a little noise) through research and holdout; SPY is the benchmark."""
    rng = np.random.default_rng(4)
    a = list(50 * np.cumprod(1 + 0.002 + rng.normal(0, 0.004, len(D))))
    spy = daily("SPY", D, list(400 * np.cumprod(1 + rng.normal(0.0005, 0.01, len(D)))))
    bars = daily("A", D, a)
    bars[ADJ_FACTOR] = 1.0
    empty = pd.DataFrame(columns=list(ACTION_COLUMNS))
    return runner.RunInputs(
        bars=bars, actions=empty, benchmark_bars=spy, benchmark_actions=empty, benchmark_adjusted=spy,
        calendar=CAL, data_hash="h" * 64, symbols=("A",),
    )  # fmt: skip


def buy_hold(**kw: object) -> dict[str, object]:
    return {"strategy": "buy_hold", "symbols": "A", "params": {"symbol": "A", "weight": 0.5}, **kw}


X = TypeVar("X")


def judged(call: Callable[[Sequence[str]], X]) -> X:
    """Call it as a person who reads the list and finds no look in it to be the same idea."""
    try:
        return call(())
    except EvaluatorError as exc:
        listed = str(exc).partition("Earlier looks at other families")[2]
        if "No look used" not in listed:
            raise
        return call(re.findall(r"^(\S+) \(\d{4}-", listed, re.M))


def sign(*lines: dict[str, object]) -> None:
    """The owner's file of allowed second looks, here in the test's own folder."""
    text = json.dumps({"allowed": [{"differs": "d", "signed": "owner", **line} for line in lines]})
    evaluator.SECOND_LOOKS.write_text(text, encoding="utf-8")


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    monkeypatch.setattr(evaluator, "load_inputs", lambda ctx, resolved: rising_inputs())
    monkeypatch.setattr(evaluator, "SECOND_LOOKS", tmp_path / "second_looks.yaml", raising=False)
    # as if every line were committed; the tests of the commit itself use git
    monkeypatch.setattr(
        evaluator, "committed", lambda p: (p.read_text(encoding="utf-8"), "c0ffee"), raising=False
    )
    sign()
    ctx = SimpleNamespace(calendar=CAL)
    registry = Registry(system(tmp_path).research.registry)

    def research_run(**kw: object) -> str:
        cfg = run_config(**buy_hold(end=D[120], **kw))  # research period only
        return experiment(tmp_path, cfg, rising_inputs()).backtest(robustness=False, report=False).run_id

    return ctx, registry, research_run


def test_pass_returns_only_a_verdict_and_a_few_metrics(setup) -> None:  # type: ignore[no-untyped-def]
    ctx, registry, research_run = setup
    run_id = research_run()
    result = evaluate(run_id, ctx, registry, LOOSE, TODAY, NOW)
    assert isinstance(result, HoldoutResult)
    assert result.passed
    assert result.reasons == []
    assert date.fromisoformat(result.start) > date(2023, 9, 1)  # after the research cutoff
    assert result.end == TODAY.isoformat()
    assert result.sessions > 100
    assert result.sharpe_2x <= result.sharpe  # more costs never help
    assert "PASS" in result.lines()[0]
    assert set(result.summary()) == set(HoldoutResult.__dataclass_fields__)  # nothing else leaks
    [query] = registry.holdout_queries().to_dict("records")
    assert query["run_id"] == run_id
    assert query["candidate"] == candidate_key(registry.get_run(run_id))
    assert query["passed"]


def test_fail_lists_every_reason(setup) -> None:  # type: ignore[no-untyped-def]
    ctx, registry, research_run = setup
    result = evaluate(research_run(), ctx, registry, STRICT, TODAY, NOW)
    assert not result.passed
    assert any(r.startswith("Sharpe") and "< 100" in r for r in result.reasons)
    assert any("trades < 10000" in r for r in result.reasons)
    assert not any("x research" in r for r in result.reasons) or result.research_sharpe > 0
    assert any(line.startswith("failed: ") for line in result.lines())
    assert not registry.holdout_queries()["passed"].any()


def test_a_run_below_the_cost_rules_gets_no_look(setup) -> None:  # type: ignore[no-untyped-def]
    ctx, registry, research_run = setup
    good = registry.get_run(research_run())
    config = {**good.config, "run": {**good.config["run"], "costs": {"multiplier": 0.5}}}
    registry.record_run(dataclasses.replace(good, run_id="cheap", config=config))
    with pytest.raises(EvaluatorError, match=r"below the rules: multiplier 0\.5 below 1"):
        evaluate("cheap", ctx, registry, LOOSE, TODAY, NOW)
    assert registry.holdout_queries().empty  # no look used


def test_one_look_per_candidate_and_a_monthly_budget(setup) -> None:  # type: ignore[no-untyped-def]
    ctx, registry, research_run = setup
    first = research_run()
    evaluate(first, ctx, registry, LOOSE, TODAY, NOW)
    again = research_run(name="same_idea_renamed")  # the same idea under a new run ID
    assert again != first
    with pytest.raises(EvaluatorError, match="already evaluated"):
        evaluate(again, ctx, registry, LOOSE, TODAY, NOW)
    other = research_run(params={"symbol": "A", "weight": 0.25})
    capped = LOOSE.model_copy(update={"max_evaluations_per_month": 1})
    with pytest.raises(EvaluatorError, match="budget spent: 1 of 1"):
        evaluate(other, ctx, registry, capped, TODAY, NOW)
    next_month = datetime(2024, 4, 2, tzinfo=UTC)
    sign({"run_id": other, "earlier": [first]})  # the same family: the budget alone isn't enough
    assert evaluate(other, ctx, registry, capped, TODAY, next_month).run_id == other
    assert len(registry.holdout_queries()) == 2


def test_refusals(setup, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    ctx, registry, research_run = setup
    with pytest.raises(EvaluatorError, match="no run"):
        evaluate("nope", ctx, registry, LOOSE, TODAY, NOW)
    run_id = research_run()
    with pytest.raises(EvaluatorError, match="no cached sessions"):
        evaluate(run_id, ctx, registry, LOOSE, date(2030, 1, 1), NOW)  # the holdout is beyond the data
    base = registry.get_run(run_id)
    fields = {k: getattr(base, k) for k in RunRecord.__dataclass_fields__}
    registry.record_run(RunRecord(**{**fields, "run_id": "holdout-run", "holdout": True}))
    with pytest.raises(EvaluatorError, match="on the holdout"):
        evaluate("holdout-run", ctx, registry, LOOSE, TODAY, NOW)
    registry.record_run(
        RunRecord(**{**fields, "run_id": "model-run", "kind": "walk_forward", "config": {"x": 1}})
    )
    with pytest.raises(EvaluatorError, match="isn't a strategy run"):
        evaluate("model-run", ctx, registry, LOOSE, TODAY, NOW)
    held = {**base.config, "run": {**base.config["run"], "long_hold": {"max_holding_days": 20}}}
    registry.record_run(RunRecord(**{**fields, "run_id": "long-run", "config": held}))
    with pytest.raises(EvaluatorError, match="has a long_hold"):
        evaluate("long-run", ctx, registry, LOOSE, TODAY, NOW)
    registry.record_run(RunRecord(**{**fields, "run_id": "repro-run", "kind": "reproduce"}))
    with pytest.raises(EvaluatorError, match="is a reproduce run"):
        evaluate("repro-run", ctx, registry, LOOSE, TODAY, NOW)
    assert registry.holdout_queries().empty  # refusals cost nothing


# ---------------------------------------------------------------- one look per family
FIGURES = {"sharpe": 7.77, "passed": True}  # must never be shown again


class Net:
    """Made-up runs next to a real one, in the test's own registry. `ask` returns the refusal, "" if none."""

    def __init__(self, setup) -> None:  # type: ignore[no-untyped-def]
        self.ctx, self.registry, research_run = setup
        self.base: RunRecord = self.registry.get_run(research_run())
        self.said: list[str] = []

    def run(self, run_id: str, system_costs: dict[str, object] | None = None, **run: object) -> str:
        config = {**self.base.config, "run": {**self.base.config["run"], **run}}
        config["costs"] = {**config["costs"], **(system_costs or {})}
        self.record(run_id, config)
        return run_id

    def record(self, run_id: str, config: object, holdout: bool = False) -> None:
        changed: dict[str, Any] = {"run_id": run_id, "config": config, "holdout": holdout}
        self.registry.record_run(dataclasses.replace(self.base, **changed))

    def looked(self, run_id: str, key: str = "", **summary: object) -> str:
        """An earlier look, by default as one from before the family was stored with it."""
        key = key or f"key of {run_id}"
        self.registry.record_holdout_query(key, run_id, True, {**FIGURES, **summary}, at=NOW)
        return run_id

    def ask(self, run_id: str, different: Sequence[str] | None = None) -> str:
        """What `evaluate` refuses with; `different` None: every listed look is judged another idea."""
        self.said, before = [], len(self.registry.holdout_queries())
        args = (run_id, self.ctx, self.registry, LOOSE, TODAY, NOW, self.said.append)
        try:
            if different is None:
                judged(lambda ids: evaluate(*args, ids))
            else:
                evaluate(*args, different)
        except EvaluatorError as exc:
            assert len(self.registry.holdout_queries()) == before  # a refusal uses up no look
            return str(exc)
        assert len(self.registry.holdout_queries()) == before + 1
        return ""


def stored(net: Net) -> dict[str, Any]:
    """What the newest look keeps."""
    kept: dict[str, Any] = json.loads(net.registry.holdout_queries()["summary_json"].iloc[-1])
    return kept


@pytest.fixture
def net(setup) -> Net:  # type: ignore[no-untyped-def]
    return Net(setup)


@pytest.mark.parametrize(
    ("before", "change"),
    [
        ({}, {"costs": {"half_spread_bps": 4.01}}),
        ({}, {"system_costs": {"half_spread_bps": 5.0}}),
        ({}, {"params": {"symbol": "A", "weight": 0.5005}}),
        ({"params": {"symbol": "A"}}, {"params": {"symbol": "A", "weight": 1.0}}),
        ({}, {"symbols": "a"}),
    ],
    ids=["run cost", "system cost", "parameter by 0.1%", "default written out", "spelling"],
)
def test_a_small_change_buys_no_second_look(
    net: Net, before: dict[str, object], change: dict[str, object]
) -> None:
    first = net.run("first", **before)  # type: ignore[arg-type]
    assert net.ask(first) == ""
    changed = net.run("changed", **change)  # type: ignore[arg-type]
    keys = [candidate_key(net.registry.get_run(r)) for r in (first, changed)]
    assert keys[0] != keys[1]  # the key alone would allow it
    assert "same family (buy_hold)" in net.ask(changed)


@pytest.mark.parametrize(
    ("earlier", "later"),
    [
        ("xs_reversal", "xs_reversal_moc"),
        ("xs_reversal_moc", "xs_reversal"),
        ("xs_reversal_volume", "xs_reversal_blend"),
        ("earnings_drift", "gated_earnings_drift_moc"),
        ("gated_model", "live_model"),
    ],
)
def test_a_relative_gets_no_look_of_its_own(net: Net, earlier: str, later: str) -> None:
    net.looked(net.run("first", strategy=earlier))
    assert "same family" in net.ask(net.run("second", strategy=later))


def test_looks_at_other_families_stop_it_until_a_person_has_judged_them(
    net: Net, monkeypatch: pytest.MonkeyPatch
) -> None:
    net.looked(net.run("first", strategy="rsi2"))
    # it must stop before any price of the holdout is read
    monkeypatch.setattr(evaluator, "load_inputs", lambda *a: pytest.fail("prices loaded"))
    text = net.ask(net.base.run_id, different=[])
    [line] = [s for s in text.splitlines() if "first" in s]
    assert "2024-03-15" in line
    assert "rsi2" in line
    assert "--not-the-same-idea" in text
    assert "7.77" not in text
    monkeypatch.setattr(evaluator, "load_inputs", lambda *a: rising_inputs())
    assert net.ask(net.base.run_id) == ""
    assert "first" in " ".join(net.said)
    assert stored(net)["judged_different"] == ["first"]


@pytest.mark.parametrize(
    ("named", "why"),
    [
        (["first-run"], "second-run: in the list, but not named"),
        (["first-run", "second-ru"], "second-ru: named, but not in this list"),
        (["FIRST-run", "second-run"], "FIRST-run: named, but not in this list"),
        (["first-run", "second-run", "third"], "third: named, but not in this list"),
        (["first-run,second-run"], "first-run: in the list, but not named"),
        ([""], "second-run: in the list, but not named"),
    ],
)
def test_only_exactly_the_listed_looks_let_it_go_on(net: Net, named: list[str], why: str) -> None:
    net.looked(net.run("first-run", strategy="rsi2"))
    net.record("second-run", {**net.base.config, "run": {**net.base.config["run"], "strategy": "orb"}}, True)
    text = net.ask(net.base.run_id, different=named)
    assert why in text
    assert re.search("^first-run .*rsi2.*\n^second-run .*orb", text, re.M)  # the list is shown again
    assert "No look used" in text
    assert net.said == []
    # any order, and twice the same is no other look
    assert net.ask(net.base.run_id, different=["second-run", "first-run", "first-run"]) == ""
    assert sorted(stored(net)["judged_different"]) == ["first-run", "second-run"]


def test_a_name_without_any_list_stops_it(net: Net) -> None:
    text = net.ask(net.base.run_id, different=["guess"])
    assert "guess: named, but not in this list" in text
    assert "without --not-the-same-idea" in text


def test_without_other_looks_nothing_stops_it(net: Net) -> None:
    assert net.ask(net.base.run_id, different=[]) == ""
    assert net.said == []
    assert stored(net)["judged_different"] == []
    assert stored(net)["allowed_by"] is None


def test_the_option_lifts_no_refusal_and_a_signed_line_no_stop(net: Net) -> None:
    net.looked(net.run("related"))
    net.looked(net.run("other", strategy="rsi2"))
    assert "same family" in net.ask(net.base.run_id, different=["other"])
    assert "same family" in net.ask(net.base.run_id, different=["other", "related"])
    sign({"run_id": net.base.run_id, "earlier": ["related"]})
    assert "related: named, but not" in net.ask(net.base.run_id, different=["other", "related"])
    text = net.ask(net.base.run_id, different=[])
    assert "--not-the-same-idea" in text
    assert re.search("related .*allowed by a signed line", text)
    assert net.ask(net.base.run_id, different=["other"]) == ""


def test_the_look_keeps_the_line_that_allowed_it(net: Net) -> None:
    net.looked(net.run("first"))
    line: dict[str, object] = {"run_id": net.base.run_id, "earlier": ["first"]}
    line |= {"differs": "why", "signed": "owner, 01-02"}
    sign({**line, "run_id": "another"}, line)
    assert net.ask(net.base.run_id) == ""
    assert stored(net)["allowed_by"] == {**line, "commit": "c0ffee"}


def test_only_a_committed_line_counts(net: Net, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(evaluator, "committed", runner.committed)
    folder = evaluator.SECOND_LOOKS.parent

    def git(*args: str) -> str:
        who = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
        done = subprocess.run(["git", *who, *args], cwd=folder, check=True, capture_output=True, text=True)
        return done.stdout.strip()

    net.looked(net.run("first"))
    line: dict[str, object] = {"run_id": net.base.run_id, "earlier": ["first"]}
    sign(line)
    assert "no git checkout" in net.ask(net.base.run_id)  # as in the containers
    git("init", "-q")
    assert "isn't committed" in net.ask(net.base.run_id)
    sign()
    git("add", evaluator.SECOND_LOOKS.name)
    git("commit", "-q", "-m", "empty")
    sign(line)
    assert "changes that aren't committed" in net.ask(net.base.run_id)
    git("add", evaluator.SECOND_LOOKS.name)  # staged is not committed
    assert "changes that aren't committed" in net.ask(net.base.run_id)
    git("commit", "-q", "-m", "signed")
    sign()  # taken out again, not committed yet
    assert "same family" in net.ask(net.base.run_id)
    sign(line)
    assert net.ask(net.base.run_id) == ""
    assert stored(net)["allowed_by"]["commit"] == git("rev-parse", "HEAD")


UNREADABLE: dict[str, object] = {
    "missing": None,
    "empty": {},
    "a list": [],
    "no strategy": {"run": {"name": "x"}},
    "strategy a number": {"run": {"strategy": 5}},
    "unknown strategy": {"run": {"strategy": "deleted_long_ago"}},
    "run a text": {"run": "rsi2"},
}


@pytest.mark.parametrize("config", UNREADABLE.values(), ids=UNREADABLE.keys())
def test_a_look_that_cannot_be_read_counts_against_everybody(net: Net, config: object) -> None:
    if config is not None:
        net.record("lost", config)
    net.looked("lost")
    assert "lost" in net.ask(net.base.run_id)
    assert "can't be read" in net.ask(net.base.run_id)
    sign({"run_id": net.base.run_id, "earlier": ["lost"]})
    assert net.ask(net.base.run_id) == ""


def test_a_run_id_that_only_begins_like_another_is_not_that_run(net: Net) -> None:
    net.run("rsi-long", strategy="rsi2")  # the registry finds it for "rsi" too
    net.looked("rsi")
    assert "can't be read" in net.ask(net.base.run_id)


def test_a_signed_line_allows_one_run_one_look(net: Net) -> None:
    first, second = net.looked(net.run("first")), net.run("second", costs={"half_spread_bps": 5.0})
    third = net.run("third", costs={"half_spread_bps": 6.0})
    sign({"run_id": "second", "earlier": ["other"]})
    assert "same family" in net.ask(second)  # names another look
    sign({"run_id": "second", "earlier": [first]})
    assert "same family" in net.ask(third)  # another run
    assert net.ask(second) == ""
    assert "allowed by a signed line" in " ".join(net.said)
    assert "already evaluated" in net.ask(second)  # the line works once
    sign({"run_id": "third", "earlier": [first]})
    assert "second" in net.ask(third)  # forgets a look
    sign({"run_id": "third", "earlier": [first, second]})
    assert net.ask(third) == ""


def test_a_line_never_lifts_the_same_key_or_a_run_that_was_looked_at(
    net: Net, monkeypatch: pytest.MonkeyPatch
) -> None:
    twin = net.run("twin")
    net.looked("first", key=candidate_key(net.registry.get_run(twin)))
    sign({"run_id": "twin", "earlier": ["first"]})
    assert "already evaluated" in net.ask(twin)
    other = net.run("other", strategy="buy_hold", costs={"half_spread_bps": 5.0})
    sign({"run_id": "other", "earlier": ["first"]})
    assert net.ask(other) == ""
    monkeypatch.setattr(evaluator, "candidate_key", lambda record: "a new formula")
    sign({"run_id": "other", "earlier": ["first", "other"]})
    assert "already had its look" in net.ask(other)


def test_a_missing_or_damaged_file_allows_nothing(net: Net) -> None:
    net.looked(net.run("first"))
    evaluator.SECOND_LOOKS.unlink()
    assert "can't be read" in net.ask(net.base.run_id)
    good: dict[str, object] = {
        "run_id": net.base.run_id,
        "earlier": ["first"],
        "differs": "d",
        "signed": "owner",
    }
    spoilt: list[dict[str, object]] = [{"signed": ""}, {"differs": ""}, {"earlier": []}, {"note": "x"}]
    for bad in spoilt:
        sign({**good, **bad})
        assert "can't be read" in net.ask(net.base.run_id)
    sign(good)
    assert net.ask(net.base.run_id) == ""


def test_the_refusal_shows_no_result(net: Net) -> None:
    net.looked(net.run("first"))
    text = net.ask(net.base.run_id)
    assert "first" in text
    assert "2024-03-15" in text
    assert evaluator.SECOND_LOOKS.name in text  # where the owner could allow it
    assert not re.search(r"pass|fail|sharpe|return|7\.77|True", text, re.IGNORECASE)


def test_the_family_stored_with_a_look_outlives_the_code(net: Net, monkeypatch: pytest.MonkeyPatch) -> None:
    """A strategy rewritten under its old name must not lose the relatives it had when it was looked at."""
    child = type("Child", (STRATEGIES["buy_hold"],), {})
    monkeypatch.setitem(STRATEGIES, "child", child)
    sign()
    assert net.ask(net.run("first", strategy="child")) == ""
    [query] = net.registry.holdout_queries().to_dict("records")
    assert json.loads(query["summary_json"])["family"] == ["buy_hold", "child"]
    monkeypatch.setitem(STRATEGIES, "child", Cash)  # rewritten: no relative of buy_hold any more
    assert "same family (buy_hold)" in net.ask(net.base.run_id)
    monkeypatch.delitem(STRATEGIES, "child")  # deleted
    assert "same family (buy_hold)" in net.ask(net.base.run_id)


def test_a_renamed_strategy_gets_no_look_of_its_own(net: Net, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(STRATEGIES, "old_name", Cash)
    net.looked(net.run("first", strategy="old_name"), family=["old_name"])
    assert net.ask(net.base.run_id) == ""  # registered: another family
    monkeypatch.delitem(STRATEGIES, "old_name")
    monkeypatch.setitem(STRATEGIES, "new_name", Cash)
    text = net.ask(net.run("second", strategy="new_name"))
    assert re.search(r"first .*old_name\): its strategy is gone", text)


def test_a_look_entered_after_the_list_was_made_is_noticed(net: Net, monkeypatch: pytest.MonkeyPatch) -> None:
    real = evaluator.check_family
    late = net.run("late", strategy="rsi2")

    def list_then_look(*args: Any) -> dict[str, Any]:
        judged = real(*args)
        net.looked(late)
        return judged

    monkeypatch.setattr(evaluator, "check_family", list_then_look)
    with pytest.raises(EvaluatorError, match="entered meanwhile"):
        evaluate(net.base.run_id, net.ctx, net.registry, LOOSE, TODAY, NOW)
    assert list(net.registry.holdout_queries()["run_id"]) == ["late"]
    monkeypatch.setattr(evaluator, "check_family", real)
    # the same call again doesn't accept the look that nobody has read
    assert "late (2024-03-15" in net.ask(net.base.run_id, different=[])


@pytest.mark.parametrize("how", ["wf evaluate", "--include-holdout"])
def test_of_two_calls_at_once_only_one_shows_a_result(
    net: Net, monkeypatch: pytest.MonkeyPatch, how: str
) -> None:
    second = net.run("second", costs={"half_spread_bps": 5.0})
    real = runner.run_backtest

    def other_look_meanwhile(*args: Any, **kwargs: Any) -> Any:
        monkeypatch.setattr(evaluator, "run_backtest", real)
        if how == "wf evaluate":
            evaluate(second, net.ctx, net.registry, LOOSE, TODAY, NOW)
        else:
            net.record("peek", net.base.config, holdout=True)
        return real(*args, **kwargs)

    monkeypatch.setattr(evaluator, "run_backtest", other_look_meanwhile)
    with pytest.raises(EvaluatorError, match="entered meanwhile: no result shown"):
        evaluate(net.base.run_id, net.ctx, net.registry, LOOSE, TODAY, NOW)
    assert net.registry.look_count() == 1
    assert "same family" in net.ask(net.base.run_id)


def test_todays_family_counts_next_to_the_stored_one(net: Net) -> None:
    net.looked(net.run("first", strategy="xs_reversal_moc"), family=["something_older"])
    assert "same family (xs_reversal" in net.ask(net.run("second", strategy="xs_reversal"))


@pytest.mark.parametrize("family", [[], "rsi2", [5], [""], None], ids=str)
def test_a_damaged_stored_family_counts_against_everybody(net: Net, family: object) -> None:
    net.looked(net.run("first", strategy="rsi2"), family=family)
    assert "can't be read" in net.ask(net.base.run_id)


@pytest.mark.parametrize("text", ["{", "[]"])
def test_a_damaged_summary_counts_against_everybody(net: Net, text: str) -> None:
    net.looked(net.run("first", strategy="rsi2"))
    con = sqlite3.connect(net.registry.path)
    con.execute("UPDATE holdout_queries SET summary_json = ?", (text,))
    con.commit()
    con.close()
    assert "can't be read" in net.ask(net.base.run_id)


def test_a_run_that_reached_into_the_holdout_counts_as_a_look(net: Net) -> None:
    net.record("peek", net.base.config, holdout=True)
    text = net.ask(net.base.run_id)
    assert "peek" in text
    assert "--include-holdout" in text
    sign({"run_id": net.base.run_id, "earlier": ["peek"]})
    assert net.ask(net.base.run_id) == ""


def test_a_shared_base_without_a_name_is_told_but_refuses_nothing(net: Net) -> None:
    net.looked(net.run("first", strategy="range_breakout"))
    asked = net.registry.get_run(net.run("second", strategy="short_term_momentum"))
    evaluator.check_family(net.registry, asked, net.said.append, different=["first"])  # no refusal
    assert "CloseBook" in " ".join(net.said)
    net.looked(net.run("third", strategy="short_term_momentum"))
    with pytest.raises(EvaluatorError, match=r"first.*CloseBook"):  # also when another look refuses it
        evaluator.check_family(net.registry, asked, net.said.append, different=["first"])


RELATED = {
    "xs_reversal": {k for k in STRATEGIES if k.startswith("xs_reversal")},
    "earnings_drift": {"earnings_drift", "earnings_drift_moc"},
    "intraday_momentum": {"intraday_momentum", "big_move_momentum"},
    "model": {"model", "live_model"},
}


def test_todays_families_are_pinned() -> None:
    """Two strategies are related exactly if they are listed together here. A new strategy built on another
    one's class belongs to its family by itself: add it here and to `RELATIVES`, so that a later rewrite or
    deletion doesn't make it a stranger."""
    for a in STRATEGIES:
        for b in STRATEGIES:
            listed = a == b or any({a, b} <= family for family in RELATED.values())
            related = bool(evaluator.family_of(a) & evaluator.family_of(b))  # type: ignore[operator]
            assert related == listed, (a, b)
    pinned = {frozenset({name, root}) for name, root in evaluator.RELATIVES.items()}
    assert pinned == {frozenset({k, root}) for root, ks in RELATED.items() for k in ks if k != root}


def test_the_real_file_is_empty() -> None:
    """Only the owner adds a line. Change this test together with it."""
    path = REPO_ROOT / "configs/holdout_second_looks.yaml"
    assert load_config(path, evaluator.SecondLooks).allowed == []


class MadeUp:
    """A registry in memory, for many histories."""

    def __init__(self, runs: dict[str, RunRecord], looks: list[dict[str, str]]) -> None:
        self._runs, self._looks = runs, looks

    def get_run(self, run_id: str) -> RunRecord:
        return self._runs[run_id]

    def runs_on_holdout(self) -> list[tuple[str, str]]:
        return [(r.run_id, "2024-01-01") for r in self._runs.values() if r.holdout]

    def holdout_queries(self) -> pd.DataFrame:
        return pd.DataFrame(self._looks, columns=["candidate", "run_id", "created_at", "summary_json"])


def test_random_histories(net: Net) -> None:
    """Without a signed line: whatever the key refuses, the family refuses too, and the family refuses exactly
    what a plain list of today's relatives says."""
    rnd = random.Random(1)
    names = ["rsi2", "orb", "xs_reversal", "xs_reversal_moc", "model", "gated_live_model"]
    group = dict(zip(names, ["r", "o", "x", "x", "m", "m"], strict=True))
    made = {
        (name, cost): {"run": {"strategy": name, "costs": {"half_spread_bps": cost}}, "costs": {}}
        for name in names
        for cost in (4, 5, 6)
    }

    def record(run_id: str, holdout: bool = False) -> tuple[str, RunRecord]:
        name, cost = rnd.choice(list(made))
        return name, dataclasses.replace(net.base, run_id=run_id, config=made[name, cost], holdout=holdout)

    def refuses(check: Callable[[], None]) -> bool:
        try:
            check()
        except EvaluatorError:
            return True
        return False

    budget = LOOSE.model_copy(update={"max_evaluations_per_month": 99})
    by_key = by_family = 0
    for _ in range(3000):
        name, asked = record("asked")
        runs, looks, expected = {"asked": asked}, [], False
        for i in range(rnd.randint(0, 3)):
            how = rnd.random()
            earlier, run = record(f"r{i}", holdout=how > 0.8)
            if how >= 0.1:  # else the run is gone
                runs[run.run_id] = run
            if not run.holdout:
                key = candidate_key(run)
                looks.append(
                    {"candidate": key, "run_id": f"r{i}", "created_at": "2024-01-01", "summary_json": "{}"}
                )
            expected |= how < 0.1 or group[earlier] == group[name]
        registry = MadeUp(runs, looks)
        key_says = refuses(lambda: evaluator.check_budget(registry, candidate_key(asked), budget, NOW))  # type: ignore[arg-type]  # noqa: B023
        family_says = refuses(lambda: judged(lambda ids: evaluator.check_family(registry, asked, str, ids)))  # type: ignore[arg-type]  # noqa: B023
        assert family_says == expected
        assert family_says or not key_says
        by_key += key_says
        by_family += family_says
    assert 100 < by_key < by_family < 3000  # both kinds of history occurred
