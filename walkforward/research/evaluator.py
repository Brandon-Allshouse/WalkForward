"""The holdout evaluator (SPEC §2 rule 4, §9.4): the only code that looks at the holdout.

Input: a candidate, i.e. a recorded research run (its stored resolved config defines the strategy and
parameters exactly). Output: pass/fail plus a few summary metrics, nothing else: no equity curve, no
trades, no report, so nothing can be tuned against the holdout.

- **Holdout**: the sessions after the research cutoff (today minus `research_cutoff_months`) up to the
  newest cached session. The candidate is run over the holdout with its warm-up history before it,
  at 1x and 2x costs (costs as in the run's stored config).
- **Pass**: Sharpe after costs >= `min_sharpe`, and >= `min_research_sharpe_fraction` of the run's
  research-period Sharpe; still a positive return at 2x costs; at least `min_trades` round trips.
- **Budget**: one evaluation per idea, and at most `max_evaluations_per_month` per calendar month across
  all candidates. Every query is logged in the registry's `holdout_queries` table, which is also where the
  budget is counted. Refused are the same key (`candidate_key`: strategy, parameters, costs and so on) and,
  whatever changed, any strategy of a family that has had a look (`check_family`). A run with
  `--include-holdout` counts as a look, and a look that can't be read, or whose strategy is no longer
  registered (perhaps renamed), counts against everybody. Only a line in
  `configs/holdout_second_looks.yaml` allows one run another look, and the look keeps that line. Only the
  owner may sign one; the code can't check who did, only that the file is committed. The containers have no
  git, so no line counts there.
- **Looks at other families** stop it with their list, before any price is loaded, until a person has read it
  and names exactly the listed runs as other ideas (`--not-the-same-idea`).
- **The same data as the judged run**: bound to the run's symbols like `wf backtest`, so with the same
  corrections. The run's own time is read again first; if that isn't what the run read, it is refused before
  any price of the holdout is loaded.
- The result is shown only once its entry is written, and not if another look was entered meanwhile.
- **What this can't see**: the same rule copied or registered under a new name; a strategy that lost its base
  class before its first look; strategies that share only a base without a name of its own (that is told,
  not refused); looks in another registry (an older restored copy or another folder forgets them).
- Walk-forward runs are evaluated with their configured parameters: the holdout is out of sample for
  any parameter choice made on research data.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Collection
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd
from pydantic import Field, ValidationError
from yaml import YAMLError

from walkforward.config import EvaluatorConfig, StrictModel, load_config, stored_low_costs
from walkforward.data.service import DataContext, bind_universe
from walkforward.engine.backtest import BacktestResult
from walkforward.research.metrics import metrics_for
from walkforward.research.registry import Registry, RunRecord
from walkforward.research.runner import (
    NotYetMemberError,
    ResolvedRun,
    RunInputs,
    committed,
    load_inputs,
    run_backtest,
    run_benchmark,
    with_run_members,
)
from walkforward.research.splits import research_cutoff
from walkforward.strategies.base import ParamStrategy, Strategy
from walkforward.strategies.regime_gate import inner_key
from walkforward.strategies.registry import STRATEGIES

SECOND_LOOKS = Path("configs/holdout_second_looks.yaml")  # protected: only the owner signs a line
# Today's relatives, so that a strategy rewritten or deleted later keeps them. Class ancestry adds new ones.
RELATIVES = {
    "live_model": "model",
    "big_move_momentum": "intraday_momentum",
    "earnings_drift_moc": "earnings_drift",
    "xs_reversal_blend": "xs_reversal",
    "xs_reversal_entry": "xs_reversal",
    "xs_reversal_moc": "xs_reversal",
    "xs_reversal_residual": "xs_reversal",
    "xs_reversal_results": "xs_reversal",
    "xs_reversal_staggered": "xs_reversal",
    "xs_reversal_volume": "xs_reversal",
}


class EvaluatorError(RuntimeError):
    """The candidate can't be evaluated (unknown, wrong kind, budget spent, no holdout data)."""


@dataclass(frozen=True)
class HoldoutResult:
    candidate: str  # the candidate key (hash)
    run_id: str
    passed: bool
    sharpe: float
    sharpe_2x: float
    total_return: float
    total_return_2x: float
    max_drawdown: float
    trades: int
    spy_sharpe: float
    spy_return: float
    research_sharpe: float
    start: str
    end: str
    sessions: int
    reasons: list[str] = field(default_factory=list)

    def summary(self) -> dict[str, Any]:
        return asdict(self)

    def lines(self) -> list[str]:
        verdict = "PASS" if self.passed else "FAIL"
        out = [
            f"holdout {self.start}..{self.end} ({self.sessions} sessions): {verdict}",
            f"Sharpe {self.sharpe:.2f} (2x costs {self.sharpe_2x:.2f}); research {self.research_sharpe:.2f}; "
            f"SPY {self.spy_sharpe:.2f}",
            f"return {self.total_return:+.1%} (2x costs {self.total_return_2x:+.1%}); "
            f"SPY {self.spy_return:+.1%}; max drawdown {self.max_drawdown:.1%}; {self.trades} trades",
        ]
        return out + [f"failed: {r}" for r in self.reasons]


def candidate_key(record: RunRecord) -> str:
    """Hash of what defines the candidate: strategy, parameters, symbols, timeframe, feed and costs."""
    config = record.config
    run = config.get("run", {})
    keep = {
        k: run.get(k) for k in ("strategy", "params", "symbols", "timeframe", "feed", "portfolio", "costs")
    }
    keep["system_costs"] = config.get("costs")
    keep["system_portfolio"] = config.get("portfolio")
    payload = json.dumps(keep, sort_keys=True, default=str)
    return hashlib.sha256(payload.encode()).hexdigest()[:16]


def check_budget(registry: Registry, key: str, config: EvaluatorConfig, now: datetime) -> None:
    queries = registry.holdout_queries()
    if (queries["candidate"] == key).any():
        raise EvaluatorError(f"candidate {key} was already evaluated: one holdout look per candidate")
    created = pd.to_datetime(queries["created_at"], utc=True, format="ISO8601")
    this_month = ((created.dt.year == now.year) & (created.dt.month == now.month)).sum()
    if this_month >= config.max_evaluations_per_month:
        raise EvaluatorError(
            f"holdout budget spent: {this_month} of {config.max_evaluations_per_month} evaluations this month"
        )


# ---------------------------------------------------------------- one look per family
class SecondLook(StrictModel):
    """The owner allows one run one look although its family had one."""

    run_id: str = Field(min_length=1)
    earlier: list[str] = Field(min_length=1)  # the full run ID of every look that counts against it
    differs: str = Field(min_length=1)
    signed: str = Field(min_length=1)


class SecondLooks(StrictModel):
    allowed: list[SecondLook]


@dataclass(frozen=True)
class Look:
    """An earlier look at the holdout, without its result."""

    run_id: str
    day: str
    how: str
    strategy: str | None
    family: frozenset[str] | None  # None: can't be told

    def __str__(self) -> str:
        return f"{self.run_id} ({self.day}, {self.how}, strategy {self.strategy or 'unknown'})"


def family_of(name: str | None) -> frozenset[str] | None:
    """The strategies whose looks count for `name`: itself (also behind a gate), its pinned relative and every
    registered strategy its class is built on. Two are related if these overlap. None: unknown strategy."""
    name = inner_key(name or "")
    cls = STRATEGIES.get(name)
    if cls is None and name not in RELATIVES:
        return None
    built_on = {k for k, c in STRATEGIES.items() if cls is not None and issubclass(cls, c)}
    return frozenset({name, RELATIVES.get(name, name)} | built_on)


def _shared_bases(name: str | None) -> set[str]:
    """Bases of a strategy that are no strategies of their own, such as `CloseBook`."""
    cls = STRATEGIES.get(inner_key(name or ""))
    general = {Strategy, ParamStrategy, *STRATEGIES.values()}
    return {c.__name__ for c in (cls.__mro__ if cls else ()) if issubclass(c, Strategy) and c not in general}


def _strategy_in(config: Any) -> str | None:
    run = config.get("run") if isinstance(config, dict) else None
    name = run.get("strategy") if isinstance(run, dict) else None
    return name if isinstance(name, str) else None


def _look(registry: Registry, run_id: str, day: str, how: str, summary: str = "{}") -> Look:
    """The family is the one stored with the look plus today's: code can change. Looks from before it was
    stored have only today's."""
    try:
        record = registry.get_run(run_id)
        kept = json.loads(summary)
    except (KeyError, ValueError):  # no such run, or damaged text
        return Look(run_id, day, how, None, None)
    # `get_run` also finds a run whose ID only begins like this one
    name = _strategy_in(record.config) if record.run_id == run_id else None
    family = family_of(name)
    if not isinstance(kept, dict) or name is None:
        family = None
    elif "family" in kept:
        stored = kept["family"]
        good = isinstance(stored, list) and stored and all(isinstance(k, str) and k for k in stored)
        family = frozenset(stored) | (family or frozenset()) if good else None
    return Look(run_id, day, how, name, family)


def earlier_looks(registry: Registry) -> list[Look]:
    """Every look this registry knows: evaluations, and runs made with `--include-holdout`."""
    looks = [
        _look(registry, q["run_id"], str(q["created_at"])[:10], "wf evaluate", q["summary_json"])
        for q in registry.holdout_queries().to_dict("records")
    ]
    reached = registry.runs_on_holdout()
    return looks + [_look(registry, run_id, at[:10], "--include-holdout") for run_id, at in reached]


def _signed(run_id: str, bars: set[str]) -> dict[str, Any] | None:
    """The committed line that allows this run a look and names every look in `bars`, with HEAD's commit."""
    path = SECOND_LOOKS.as_posix()
    try:
        lines = load_config(SECOND_LOOKS, SecondLooks).allowed
    except (OSError, ValueError, YAMLError) as exc:
        raise EvaluatorError(f"{path} can't be read, so it allows nothing: {exc}") from exc
    line = next((x for x in lines if x.run_id == run_id and bars <= set(x.earlier)), None)
    if line is None:
        return None
    try:
        text, commit = committed(SECOND_LOOKS)
        if text != SECOND_LOOKS.read_text(encoding="utf-8"):
            raise ValueError(f"{path} has changes that aren't committed")
    except ValueError as exc:
        raise EvaluatorError(f"the line for run {run_id} doesn't count: {exc}") from exc
    return {**line.model_dump(), "commit": commit}


def check_family(
    registry: Registry, record: RunRecord, say: Callable[[str], object], different: Collection[str]
) -> dict[str, Any]:
    """Refuse a candidate whose family has had a look, whatever changed since (SPEC §9.4). Looks at other
    families stop it too, with their list, until a person names exactly these runs, by full ID, as other ideas
    (`different`), so a look nobody has read is never accepted; `say` then gets the list. No result of a look
    is ever shown. Returns what the new look keeps: the signed line that allowed it and the looks judged to
    be `different`."""
    name = _strategy_in(record.config)
    mine, bases = family_of(name), _shared_bases(name)
    bars, rest, judged = [], [], []
    looks = earlier_looks(registry)
    for look in looks:
        if mine is None or look.family is None:
            what = "this run's" if mine is None else "its"
            bars.append((look, f"{what} strategy can't be read, so it counts against everybody"))
        elif shared := mine & look.family:
            bars.append((look, f"same family ({', '.join(sorted(shared))})"))
        elif inner_key(look.strategy or "") not in STRATEGIES:
            bars.append((look, "its strategy is gone, perhaps renamed, so it counts against everybody"))
        else:
            judged.append(look.run_id)
            also = ", ".join(sorted(bases & _shared_bases(look.strategy)))
            rest.append(f"{look}" + (f": not refused, but both are built on {also}" if also else ""))
    others = ["Earlier looks at other families; is one of them the same idea?", *rest] if rest else []
    if any(look.run_id == record.run_id and look.how == "wf evaluate" for look in looks):
        raise EvaluatorError(f"run {record.run_id} already had its look; no signed line can give it another")
    line = _signed(record.run_id, {look.run_id for look, _ in bars}) if bars else None
    if bars and line is None:
        lines = [f"no look for run {record.run_id} (strategy {name}): its idea already had one (SPEC 9.4)"]
        lines += [f"{look}: {why}" for look, why in bars]
        lines.append(
            "A changed cost, name, date or small change of a parameter is no new idea. Only the owner can "
            f"allow this run one, in {SECOND_LOOKS.as_posix()}, naming each of these runs."
        )
        raise EvaluatorError("\n".join(lines + others))
    signed = [f"{look}: {why}; another look is allowed by a signed line" for look, why in bars]
    if set(different) != set(judged):
        named = [f"{x}: named, but not in this list" for x in sorted(set(different) - set(judged))]
        missing = [f"{x}: in the list, but not named" for x in sorted(set(judged) - set(different))]
        stop = "No look used. " + (
            "Only if none of these is the same idea, call it again and name each by its full run ID: "
            "--not-the-same-idea <run ID>, once for each."
            if others
            else "There are no looks at other families: call it again without --not-the-same-idea."
        )
        raise EvaluatorError("\n".join([*signed, *others, *named, *(missing if different else []), stop]))
    for text in signed + others:
        say(text)
    return {"allowed_by": line, "judged_different": judged}


def _strategy_run(record: RunRecord) -> ResolvedRun:
    try:
        stored = ResolvedRun.model_validate(record.config)
    except ValidationError as exc:
        raise EvaluatorError(
            f"run {record.run_id} isn't a strategy run (model runs are evaluated as model strategies)"
        ) from exc
    if stored.run.long_hold is not None:
        raise EvaluatorError(
            f"run {record.run_id} has a long_hold: research only, the holdout shows no full round"
        )
    return stored


def _inputs_as_judged(
    ctx: DataContext, record: RunRecord, stored: ResolvedRun, probe: ResolvedRun
) -> RunInputs:
    """The data of `probe`, bound to the run's symbols, if that still gives what the run read. An older run
    read rows that are corrected by now: its Sharpe would be compared with a holdout on other data."""
    ctx = bind_universe(ctx, stored.run.symbols)
    # its own time and members only: nothing of the holdout
    if load_inputs(with_run_members(ctx, record), stored).data_hash != record.data_hash:
        raise EvaluatorError(
            f"run {record.run_id} read other data than this version gives for the same time (corrected or "
            "changed since). No look used. Repeat it with `wf backtest` or `wf run`, look at the new result "
            "again in research, and evaluate the new run"
        )
    return load_inputs(ctx, probe)


def _holdout_run(
    run_id: str, resolved: ResolvedRun, inputs: RunInputs, start: date, end: date, costs: float
) -> BacktestResult:
    try:
        return run_backtest(resolved, inputs, start=start, end=end, cost_multiplier=costs)
    except NotYetMemberError:  # not which stock and when: that is a trade in the holdout
        raise EvaluatorError(
            f"run {run_id} orders stocks before they join its list: lookahead. No result, no look used"
        ) from None


def evaluate(
    run_id: str, ctx: DataContext, registry: Registry, config: EvaluatorConfig, today: date, now: datetime,
    say: Callable[[str], object] = lambda line: None, different: Collection[str] = (),
) -> HoldoutResult:  # fmt: skip
    """Run the candidate once on the holdout and log the query; raises EvaluatorError if it can't, also if
    there are earlier looks at other families and `different` doesn't name exactly their runs."""
    try:
        record = registry.get_run(run_id)
    except KeyError as exc:
        raise EvaluatorError(str(exc.args[0]) if exc.args else f"no run {run_id!r}") from exc
    run_id = record.run_id
    if record.kind not in ("backtest", "walk_forward") or record.holdout:
        raise EvaluatorError(
            f"run {run_id} is a {record.kind} run{' on the holdout' if record.holdout else ''}"
        )
    if not (low := stored_low_costs(record.config)).allowed:
        raise EvaluatorError(f"run {run_id}: {low.refusal()}")
    key = candidate_key(record)
    looks_before = registry.look_count()  # before the checks, so that a look during them is noticed too
    check_budget(registry, key, config, now)

    cutoff = research_cutoff(today, config.research_cutoff_months)
    sessions = [s for s in ctx.calendar.sessions(cutoff, today) if s > cutoff]
    stored = _strategy_run(record)
    judged = check_family(registry, record, say, different)
    probe = stored.model_copy(update={"end": today, "holdout": True})
    inputs = _inputs_as_judged(ctx, record, stored, probe)
    idx = inputs.benchmark_bars.index
    stamps = idx.get_level_values("timestamp") if isinstance(idx, pd.MultiIndex) else idx
    cached = sorted(set(pd.DatetimeIndex(stamps).tz_convert("America/New_York").date))
    sessions = [s for s in sessions if cached and s <= cached[-1]]
    if not sessions:
        raise EvaluatorError(f"no cached sessions after the research cutoff {cutoff}")
    start, end = sessions[0], sessions[-1]
    resolved = probe.model_copy(update={"end": end})

    result, stressed = (_holdout_run(run_id, resolved, inputs, start, end, costs) for costs in (1.0, 2.0))
    periods = resolved.research.periods_per_year
    m, _ = metrics_for(result, inputs.actions, inputs.calendar, periods)
    m2, _ = metrics_for(stressed, inputs.actions, inputs.calendar, periods)
    bench = run_benchmark(resolved, inputs, start, end)
    bm, _ = metrics_for(bench, inputs.benchmark_actions, inputs.calendar, periods)
    research_sharpe = float(record.metrics.get("sharpe") or 0.0)

    reasons = []
    if m.sharpe < config.min_sharpe:
        reasons.append(f"Sharpe {m.sharpe:.2f} < {config.min_sharpe}")
    floor = config.min_research_sharpe_fraction * research_sharpe
    if config.min_research_sharpe_fraction > 0 and research_sharpe > 0 and m.sharpe < floor:
        reasons.append(
            f"Sharpe {m.sharpe:.2f} < {floor:.2f} ({config.min_research_sharpe_fraction:g} x research)"
        )
    if m2.total_return <= 0:
        reasons.append(f"return at 2x costs {m2.total_return:+.1%} <= 0")
    if m.trades < config.min_trades:
        reasons.append(f"{m.trades} trades < {config.min_trades}")

    out = HoldoutResult(
        candidate=key, run_id=run_id, passed=not reasons, sharpe=m.sharpe, sharpe_2x=m2.sharpe,
        total_return=m.total_return, total_return_2x=m2.total_return, max_drawdown=m.max_drawdown,
        trades=m.trades, spy_sharpe=bm.sharpe, spy_return=bm.total_return, research_sharpe=research_sharpe,
        start=start.isoformat(), end=end.isoformat(), sessions=len(sessions), reasons=reasons,
    )  # fmt: skip
    family = sorted(family_of(stored.run.strategy) or ())
    summary = {**out.summary(), "family": family, **judged}
    # no result leaves this function without its entry: two calls at once can't both pass the checks above
    if not registry.record_holdout_query(key, run_id, out.passed, summary, at=now, looks_before=looks_before):
        raise EvaluatorError(
            "another look was entered meanwhile: no result shown, no look used. Call it again: it says "
            "whether this run may still have its look, and lists the new one if a person has to judge it"
        )
    return out
