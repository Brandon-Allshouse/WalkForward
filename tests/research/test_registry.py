"""Experiment registry: runs, trials, trial counts, leaderboard, promotions."""

from __future__ import annotations

import multiprocessing
import sqlite3
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from walkforward.config import StudyBudgetConfig
from walkforward.data.calendar import MarketCalendar
from walkforward.research import registry as registry_module
from walkforward.research.deflated_sharpe import gain_test
from walkforward.research.registry import (
    LEAD,
    RESEARCH_PASS,
    UNDECIDED,
    MainTest,
    Registry,
    RunRecord,
    StudyResult,
    TrialRecord,
    at_1x,
    new_run_id,
)


def run(
    run_id: str, name: str = "a", kind: str = "backtest", sharpe: float | None = 1.0, **kw: object
) -> RunRecord:
    fields: dict[str, object] = {
        "run_id": run_id,
        "kind": kind,
        "name": name,
        "strategy": "rsi2",
        "author": "human",
        "config": {"run": {"name": name}},
        "config_hash": "c" * 64,
        "git_commit": "abc",
        "data_hash": "d" * 64,
        "feature_hash": "none",
        "seed": 1,
        "start": "2020-01-02",
        "end": "2020-12-31",
        "metrics": {"sharpe": sharpe, "total_return": 0.1, "benchmark_sharpe": 0.8},
        "checks": [
            {"name": "x", "passed": True},
            {"name": "y", "passed": False},
            {"name": "z", "passed": None},
        ],
        "created_at": f"2026-12-15T00:00:{run_id[-2:]}+00:00",
    }
    fields.update(kw)
    return RunRecord(**fields)  # type: ignore[arg-type]


def trial(
    run_id: str, daily_sharpe: float | None, counted: bool = True, kind: str = "backtest"
) -> TrialRecord:
    return TrialRecord(
        run_id=run_id,
        kind=kind,
        name="a",
        strategy="rsi2",
        author="agent",
        params={"x": 1},
        start="2020-01-02",
        end="2020-12-31",
        sharpe=None if daily_sharpe is None else daily_sharpe * 15.87,
        daily_sharpe=daily_sharpe,
        total_return=0.1,
        sessions=250,
        counted=counted,
    )


def test_a_worker_that_imports_the_script_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    reg = Registry(tmp_path / "registry.db")
    monkeypatch.setattr(multiprocessing.current_process(), "_inheriting", True, raising=False)
    with pytest.raises(RuntimeError, match="never writes to the registry"):
        reg.record_trial(trial("r", 0.1))
    with pytest.raises(RuntimeError, match="never writes to the registry"):
        reg.record_run(run("20261215-000000-aaaa0001"))
    assert (len(reg.trials()), len(reg.runs())) == (0, 0)


def test_run_round_trip_and_prefix_lookup(tmp_path: Path) -> None:
    reg = Registry(tmp_path / "x" / "registry.db")
    rec = run("20261215-000000-aaaa0001", holdout=True, report_path="r.html")
    reg.record_run(rec)
    reg.record_run(run("20261215-000000-bbbb0002"))
    back = reg.get_run("20261215-000000-aaaa")
    assert back == rec
    with pytest.raises(KeyError, match="ambiguous"):
        reg.get_run("20261215")
    with pytest.raises(KeyError, match="no run"):
        reg.get_run("nope")
    with pytest.raises(ValueError, match="run kind"):
        reg.record_run(run("x", kind="sweep"))
    assert Registry(tmp_path / "x" / "registry.db").get_run(rec.run_id).holdout  # reopen: schema kept


def test_exact_id_wins_over_prefix(tmp_path: Path) -> None:
    reg = Registry(tmp_path / "r.db")
    reg.record_run(run("ab01"))
    reg.record_run(run("ab0101"))
    assert reg.get_run("ab01").run_id == "ab01"


def test_trials_count_and_variance(tmp_path: Path) -> None:
    reg = Registry(tmp_path / "r.db")
    assert reg.trial_count() == 0
    assert reg.trial_sharpe_variance() == 0.0
    reg.record_trial(trial("r1", 0.1))
    assert reg.trial_sharpe_variance() == 0.0  # one trial: no variance yet
    reg.record_trial(trial("r1", 0.3))
    reg.record_trial(trial("r1", 5.0, counted=False, kind="diagnostic"))
    reg.record_trial(trial("r2", None, kind="sweep"))
    assert reg.trial_count() == 3
    assert reg.trial_sharpe_variance() == pytest.approx(0.02)  # var(0.1, 0.3), ddof 1
    assert len(reg.trials("r1")) == 3
    assert len(reg.trials()) == 4
    assert reg.trials("r1")["params_json"].iloc[0] == '{"x": 1}'
    with pytest.raises(ValueError, match="trial kind"):
        reg.record_trial(trial("r1", 0.1, kind="other"))


def test_leaderboard_and_csv(tmp_path: Path) -> None:
    reg = Registry(tmp_path / "r.db")
    assert reg.leaderboard().empty
    reg.record_run(run("20261215-000000-old00001", name="a", sharpe=3.0))
    reg.record_run(run("20261215-000000-new00002", name="a", sharpe=0.5))  # newer run of "a" replaces it
    reg.record_run(run("20261215-000000-bbb00003", name="b", sharpe=1.5))
    reg.record_run(run("20261215-000000-wfa00004", name="b", kind="walk_forward", sharpe=None))
    reg.record_run(run("20261215-000000-hol00005", name="c", sharpe=9.0, holdout=True))
    reg.record_run(run("20261215-000000-rep00006", name="d", kind="reproduce", sharpe=9.0))
    board = reg.leaderboard()
    assert list(board["run_id"]) == [
        "20261215-000000-bbb00003",
        "20261215-000000-new00002",
        "20261215-000000-wfa00004",
    ]
    assert (board["checks_passed"].iloc[0], board["checks_failed"].iloc[0]) == (1, 1)
    path = reg.export_csv(tmp_path / "out" / "runs.csv")
    assert len(pd.read_csv(path)) == 6


def test_runs_on_holdout(tmp_path: Path) -> None:
    reg = Registry(tmp_path / "r.db")
    assert reg.runs_on_holdout() == []
    reg.record_run(run("r-01"))
    reg.record_run(run("r-02", holdout=True, kind="reproduce"))
    [(run_id, created_at)] = reg.runs_on_holdout()
    assert run_id == "r-02"
    assert created_at == reg.get_run("r-02").created_at


def test_a_look_is_entered_only_if_no_other_came_first(tmp_path: Path) -> None:
    reg = Registry(tmp_path / "r.db")
    reg.record_run(run("r-01", holdout=True))
    assert reg.look_count() == 1
    assert reg.record_holdout_query("a", "r-02", True, {}, looks_before=1)
    assert not reg.record_holdout_query("b", "r-03", True, {}, looks_before=1)
    assert list(reg.holdout_queries()["candidate"]) == ["a"]
    assert reg.record_holdout_query("c", "r-04", True, {})  # without a count: always
    assert reg.look_count() == 3


def test_runs_show_the_holding_limit(tmp_path: Path) -> None:
    reg = Registry(tmp_path / "r.db")
    configs: list[dict[str, object]] = [
        {"run": {}, "portfolio": {"max_holding_days": 5}},
        {"run": {"long_hold": {"max_holding_days": 60}}, "portfolio": {"max_holding_days": 5}},
        {"model": "ridge"},
        {"run": "a study script"},
    ]
    for i, config in enumerate(configs):
        reg.record_run(run(f"20261215-000000-run0000{i}", name=str(i), config=config))
    assert dict(zip(reg.runs()["name"], reg.runs()["max_hold"], strict=True)) == {
        "0": 5, "1": 60, "2": 0, "3": 0,
    }  # fmt: skip


def test_champion_from_promotions(tmp_path: Path) -> None:
    reg = Registry(tmp_path / "r.db")
    assert reg.champion() is None
    reg.record_promotion("promote", "r1")
    assert reg.champion() == "r1"
    reg.record_promotion("promote", "r2", previous_run_id="r1")
    reg.record_promotion("demote", "r2", previous_run_id="r1", reason="drawdown")
    assert reg.champion() == "r1"
    reg.record_promotion("demote", "r1")  # to cash
    assert reg.champion() is None
    with pytest.raises(ValueError, match="promotion action"):
        reg.record_promotion("crown", "r1")


def test_new_run_id() -> None:
    when = datetime(2026, 12, 15, 17, 4, 5, tzinfo=UTC)
    assert new_run_id("0123456789abcdef", when) == "20261215-170405-01234567"
    assert len(new_run_id("f" * 64)) == len("20261215-170405-ffffffff")


def test_runs_that_paid_too_little_are_ranked_last_and_marked(tmp_path: Path) -> None:
    reg = Registry(tmp_path / "registry.db")
    free = {"run": {"name": "free", "costs": {"multiplier": 0.0}}, "costs": {"multiplier": 0.0}}
    reg.record_run(run("r-01", name="free", sharpe=9.0, config=free))
    reg.record_run(run("r-02", name="honest", sharpe=0.5))
    reg.record_run(run("r-03", name="worse", sharpe=None))
    board = reg.leaderboard()
    assert list(board["name"]) == ["honest", "worse", "free"]
    assert list(board["low_costs"]) == ["", "", "NOT ALLOWED: multiplier 0 below 1"]
    assert reg.get_run("r-01").config == free  # stays as it was


def test_a_main_test_that_paid_too_little_never_passes(tmp_path: Path) -> None:
    reg = Registry(tmp_path / "r.db")
    registered(reg)
    config = {"run": {"name": "gap_rule", "costs": {"half_spread_bps": 1.0}}}
    got = finished(reg, returns(9.0), config=config)
    assert got.verdict == UNDECIDED
    assert got.reasons == ("costs below the rules: half_spread_bps 1 below 4",)


def test_model_runs_with_per_cost_metrics_sort_on_the_leaderboard(tmp_path: Path) -> None:
    reg = Registry(tmp_path / "r.db")
    reg.record_run(run("s1", name="strategy", sharpe=0.5))
    model = run("m1", name="model", kind="walk_forward")
    model.metrics.update({"sharpe": {"1.0": 0.9, "1.5": 0.4, "2.0": -0.1}, "total_return": {"1.0": 0.2}})
    reg.record_run(model)
    board = reg.leaderboard()
    assert board["name"].tolist() == ["model", "strategy"]
    assert board["sharpe"].tolist() == [0.9, 0.5]
    assert board.loc[0, "total_return"] == 0.2
    assert at_1x({1.0: 3.0}) == 3.0
    assert at_1x(None) is None


# ---------------------------------------------------------------- studies and their main tests (§7.2)
RULES = StudyBudgetConfig()
JANUARY = datetime(2027, 1, 5, 12, tzinfo=UTC)
DAYS = pd.DatetimeIndex(MarketCalendar().sessions(date(2020, 1, 2), date(2021, 12, 31))[:300])
BARS = [{"name": "cost_stress", "passed": True}, {"name": "delay", "passed": True}]


def main_test(name: str = "gap_rule", **kw: object) -> MainTest:
    fields: dict[str, object] = {
        "name": name, "rule": "buy the gap", "test": "mean daily net return minus SPY's above zero",
        "benchmark": "SPY", "points": 3, "start": DAYS[0].date(), "end": DAYS[-1].date(),
        "bars": ["cost_stress"], "data_seen": "none", "capped_gain": False, **kw,
    }  # fmt: skip
    return MainTest.model_validate(fields)


def registered(reg: Registry, study: str = "2027-01-05-gap", name: str = "gap_rule", *,
               config_hash: str = "", at: datetime = JANUARY, **kw: object) -> int:  # fmt: skip
    return reg.register_study(
        study, main_test(name, **kw), RULES, commit="abc", config_hash=config_hash, at=at
    )


def returns(t: float, n: int = 300) -> pd.Series:
    """Daily returns of +-1% in a mixed order around a mean which gives about this t with the plain error."""
    noise = np.random.default_rng(0).permutation(np.where(np.arange(n) % 2 == 0, 0.01, -0.01))
    return pd.Series(noise + t * 0.01 / np.sqrt(n - 1), index=DAYS[:n])


def spy(index: pd.Index) -> pd.Series:
    """Made-up SPY returns without drift: two days up 0.1%, two days down, unrelated to `returns`."""
    return pd.Series(np.where(np.arange(len(index)) % 4 < 2, 0.001, -0.001), index=index)


def tlt(index: pd.Index) -> pd.Series:
    """Made-up bond returns without drift: four days up 0.1%, four days down, unrelated to the others."""
    return pd.Series(np.where(np.arange(len(index)) % 8 < 4, 0.001, -0.001), index=index)


def finished(reg: Registry, r: pd.Series, *, study: str = "2027-01-05-gap", name: str = "gap_rule",
             events: int = 300, run_id: str = "20270106-000000-aaaa0001", config_hash: str = "",
             **kw: object) -> StudyResult:  # fmt: skip
    record = run(run_id, name=name, **{"checks": BARS, "created_at": "2027-01-06T00:00:00+00:00", **kw})  # type: ignore[arg-type]
    return reg.record_main_run(
        record, study, r, spy(r.index), events, config_hash=config_hash, bonds=tlt(r.index), held=spy(r.index)
    )


def passing(reg: Registry, name: str, config_hash: str, run_id: str) -> None:
    """A made-up research pass of a strategy config."""
    registered(reg, f"2027-01-05-{name}", name, config_hash=config_hash)
    got = finished(
        reg, returns(9.0), study=f"2027-01-05-{name}", name=name, run_id=run_id, config_hash=config_hash
    )
    assert got.verdict == RESEARCH_PASS


def test_the_years_budget_is_200_points(tmp_path: Path) -> None:
    """19 x 10 + 3 x 3 = 199 points: one more fits, a second one doesn't, and January starts afresh."""
    reg = Registry(tmp_path / "r.db")
    for i in range(19):
        assert registered(reg, f"s{i}", f"m{i}", points=10) == 200 - 10 * (i + 1)
    for i in range(19, 22):
        registered(reg, f"s{i}", f"m{i}", points=3)
    assert reg.points_spent(2027) == 199
    with pytest.raises(ValueError, match="3 points needed, 1 left in 2027"):
        registered(reg, "s22", "m22", points=3)
    assert registered(reg, "s22", "m22", points=1) == 0
    with pytest.raises(ValueError, match="1 points needed, 0 left"):  # the 201st
        registered(reg, "s23", "m23", points=1)
    last = datetime(2027, 12, 31, 23, 59, tzinfo=UTC)
    with pytest.raises(ValueError, match="0 left in 2027"):
        registered(reg, "s23", "m23", points=1, at=last)
    assert registered(reg, "s23", "m23", points=1, at=datetime(2028, 1, 1, tzinfo=UTC)) == 199
    assert (reg.points_spent(2027), reg.points_spent(2028), reg.points_spent(2026)) == (200, 1, 0)


def test_registrations_that_are_refused(tmp_path: Path) -> None:
    reg = Registry(tmp_path / "r.db")
    with pytest.raises(ValueError, match="main tests start on 2027-01-01"):
        registered(reg, at=datetime(2026, 12, 31, 23, 59, tzinfo=UTC))
    with pytest.raises(ValueError, match="one of \\[1, 3, 10\\] points, not 5"):
        registered(reg, points=5)
    with pytest.raises(ValueError, match="bars must include \\['cost_stress'\\]"):
        registered(reg, bars=["t"])
    with pytest.raises(ValueError, match="can't start before 2002-07-31: TLT has no returns"):
        registered(reg, start=date(2002, 7, 30))
    with pytest.raises(ValueError, match="outside the calendar range"):
        registered(reg, end=date(2041, 1, 3))
    with pytest.raises(ValueError, match="needs the commit"):
        reg.register_study("s", main_test(), RULES, commit="", at=JANUARY)
    registered(reg)
    with pytest.raises(ValueError, match="has its main test already"):
        registered(reg, name="another_rule")
    with pytest.raises(ValueError, match="another study's main test"):
        registered(reg, study="2027-01-06-second-try")
    assert reg.points_spent(2027) == 3  # refused ones cost nothing


def test_a_study_that_has_run_cannot_be_registered(tmp_path: Path) -> None:
    reg = Registry(tmp_path / "r.db")
    reg.record_run(run("r-01", name="ran"))
    reg.record_run(run("r-02", name="side_rule", config={"journal": "2027-01-05-gap"}))
    reg.record_trial(trial("r-03", 0.1))  # its name is "a"; the run itself was never logged
    for study, name in (("s1", "ran"), ("2027-01-05-gap", "gap_rule"), ("s2", "a")):
        with pytest.raises(ValueError, match="already run"):
            registered(reg, study, name)
    assert registered(reg, "s3", "new_rule") == 197


def test_the_rules_stay_fixed_during_a_year(tmp_path: Path) -> None:
    reg = Registry(tmp_path / "r.db")
    registered(reg)
    softer = StudyBudgetConfig(min_events=5)
    with pytest.raises(ValueError, match=r"'min_events'.* changed during 2027"):
        reg.register_study("s2", main_test("m2"), softer, commit="abc", at=JANUARY)
    reg.register_study("s2", main_test("m2"), softer, commit="abc", at=datetime(2028, 1, 2, tzinfo=UTC))


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"end": "2020-01-01"}, "must end after"),
        ({"bars": []}, "at least 1 item"),
        ({"bars": ["cost_stress", "deflated_sharpe"]}, "without deflated_sharpe"),
        ({"bars": ["cost_stress", "cost_stress"]}, "different checks"),
        ({"benchmark": ""}, "at least 1 character"),
        ({"second_test": "x"}, "Extra inputs"),
        ({"benchmark": "cash"}, "risk_premium: needed"),
        ({"benchmark": "cash", "risk_premium": ""}, "at least 1 character"),
        ({"benchmark": "Cash", "risk_premium": "bonds"}, "write the benchmark as `cash`"),
        ({"risk_premium": "bonds"}, "only then"),
        ({"capped_gain": None}, "valid boolean"),
        ({"capped_gain": True}, "largest_loss: needed"),
        ({"largest_loss": 0.1}, "only then"),
        ({"capped_gain": True, "largest_loss": 0}, "greater than 0"),
        ({"capped_gain": True, "largest_loss": 5}, "less than or equal to 1"),
    ],
)
def test_incomplete_declarations(change: dict[str, object], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        MainTest.model_validate(main_test().model_dump() | change)


def test_verdicts(tmp_path: Path) -> None:
    """3 points buy p <= 0.0015: t of about 2.99 with 300 sessions, times 1.10 for the error, is 3.29."""
    reg = Registry(tmp_path / "r.db")
    failed = [{"name": "cost_stress", "passed": True}, {"name": "random_entry", "passed": False}]
    unknown = [{"name": "cost_stress", "passed": None}]
    old = [*BARS, {"name": "deflated_sharpe", "passed": False}]
    cases: list[tuple[float, dict[str, object], str, str]] = [
        (3.5, {}, RESEARCH_PASS, ""),
        (3.5, {"checks": old}, RESEARCH_PASS, ""),  # the deflated Sharpe decides nothing
        (3.1, {}, LEAD, "above 0.0015"),
        (-3.5, {}, UNDECIDED, "above 0.0015"),  # one-sided; its Sharpe isn't above SPY's either
        (9.0, {"events": np.int64(29)}, LEAD, "29 of 30 events"),
        (9.0, {"checks": failed}, UNDECIDED, "random_entry failed"),
        (9.0, {"checks": unknown}, UNDECIDED, "cost_stress not met"),
        (9.0, {"checks": []}, UNDECIDED, "cost_stress not met"),
    ]
    for i, (t, kw, verdict, reason) in enumerate(cases):
        registered(reg, f"s{i}", f"m{i}")
        got = finished(reg, returns(t), study=f"s{i}", name=f"m{i}", run_id=f"r-{i:02d}", **kw)  # type: ignore[arg-type]
        assert got.verdict == verdict, (i, got)
        assert reason in "; ".join(got.reasons)
        assert got.line().startswith(f"main test s{i}: {verdict.upper()} (t ")
    registered(reg, "short", "short", end=DAYS[250].date())
    short = finished(reg, returns(9.0, 251), study="short", name="short", run_id="r-20")
    assert (short.verdict, short.reasons) == (LEAD, ("251 of 252 sessions",))
    table = reg.studies().set_index("study")
    assert table.loc["s0", "verdict"] == RESEARCH_PASS
    assert table.loc["s4", "reasons"] == "29 of 30 events"
    assert table.loc["s4", "events"] == 29  # numpy's integers are stored as numbers
    assert reg.get_run("r-00").name == "m0"  # the run is in the registry like any other


def test_nobody_can_forget_to_say_whether_gains_are_capped() -> None:
    fields = main_test().model_dump(exclude={"capped_gain"})
    with pytest.raises(ValueError, match=r"capped_gain\s+Field required"):
        MainTest.model_validate(fields)


def judged(
    reg: Registry, r: pd.Series, base: pd.Series, market: pd.Series | None = None,
    bonds: pd.Series | None = None, held: pd.Series | None = None, **kw: object,
) -> StudyResult:  # fmt: skip
    """Register and record one made-up study; `kw` goes into its declaration."""
    i = len(reg.studies())
    registered(reg, f"s{i}", f"m{i}", **kw)  # type: ignore[arg-type]
    record = run(f"r-{i:02d}", name=f"m{i}", checks=BARS, created_at="2027-01-06T00:00:00+00:00")
    return reg.record_main_run(
        record, f"s{i}", r, base, 300, market=market, bonds=tlt(r.index) if bonds is None else bonds,
        held=base if held is None else held,
        flat_overnight=held is None and kw.get("benchmark") == "cash",
    )  # fmt: skip


def test_a_rare_loss_is_added_and_must_cover_the_sample(tmp_path: Path) -> None:
    """300 days of +-1% around a mean of 0.7%, and two days that lose 5%."""
    reg = Registry(tmp_path / "r.db")
    r = returns(0.7 * np.sqrt(299))
    zero = spy(r.index)
    free = judged(reg, r, zero)
    assert free.verdict == RESEARCH_PASS
    small = judged(reg, r, zero, capped_gain=True, largest_loss=0.05)
    assert small.verdict == RESEARCH_PASS
    gain = (r - zero).to_numpy()
    x = np.array([-0.05, *gain, -0.05])  # by hand: one before the first day, one after the last
    assert small.t == pytest.approx(gain_test(x, 302, lags=5, full_events=100, error_factor=1.1).t, rel=1e-9)
    assert (small.sessions, small.events) == (300, 300)  # the added days aren't counted
    assert judged(reg, r, zero, capped_gain=True, largest_loss=0.5).verdict == LEAD
    r.iloc[7] = -0.06  # worse than declared: recorded, never a pass
    worse = judged(reg, r, zero, capped_gain=True, largest_loss=0.05)
    assert (worse.verdict, worse.reasons) == (UNDECIDED, ("lost 6.00% in a day, declared 5.00%",))


def test_returns_booked_over_several_days_cannot_pass(tmp_path: Path) -> None:
    """Independent days pass; the same trades booked with their two-day return on both days don't."""
    reg = Registry(tmp_path / "r.db")
    days = pd.Series(np.random.default_rng(3).normal(0.005, 0.01, 301))
    zero = spy(DAYS)
    assert judged(reg, days.iloc[1:].set_axis(DAYS), zero).verdict == RESEARCH_PASS
    booked = judged(reg, days.rolling(2).sum().iloc[1:].set_axis(DAYS), zero)
    assert booked.verdict == UNDECIDED
    assert "not marked to market daily (autocorrelation 0.4" in booked.reasons[0]


def test_market_exposure_is_no_gain(tmp_path: Path) -> None:
    """SPY in a strong year against cash, twice SPY against SPY, and a gain that isn't SPY's."""
    reg = Registry(tmp_path / "r.db")
    rng = np.random.default_rng(4)
    market = pd.Series(rng.normal(0.003, 0.01, 300), index=DAYS)
    cash = pd.Series(0.0001, index=DAYS)
    own = pd.Series(rng.normal(0.004, 0.01, 300), index=DAYS)
    gain = (market - cash).to_numpy()
    assert gain_test(gain, 300, lags=5, full_events=100, error_factor=1.1).p_value < 0.0015  # it would pass
    plain = judged(reg, market, cash, market, benchmark="cash", risk_premium="none")
    assert plain.verdict == LEAD
    assert plain.p_value > 0.5
    assert judged(reg, 2 * market, market).verdict == UNDECIDED  # same Sharpe ratio as SPY
    assert judged(reg, own, cash, market, benchmark="cash", risk_premium="none").verdict == RESEARCH_PASS
    bills = judged(reg, own, cash, market, benchmark="T-bills")  # only `cash` skips the Sharpe comparison
    assert (bills.verdict, bills.reasons) == (UNDECIDED, ("Sharpe not above T-bills's",))
    with pytest.raises(ValueError, match="needs SPY's daily returns"):
        judged(reg, own, cash, benchmark="cash", risk_premium="none")
    with pytest.raises(ValueError, match="needs SPY's daily returns"):
        judged(reg, own, cash, market.iloc[1:], benchmark="cash", risk_premium="none")
    with pytest.raises(ValueError, match="never change"):
        judged(reg, own, cash)  # cash handed in as SPY
    with pytest.raises(ValueError, match="missing values"):
        judged(reg, own, cash, market.where(market > 0), benchmark="cash", risk_premium="none")


def test_against_cash_the_market_counts_less_cash(tmp_path: Path) -> None:
    """Half SPY, half bills at 2 basis points a day: the gain is half of SPY less bills, so nothing is left."""
    reg = Registry(tmp_path / "r.db")
    rng = np.random.default_rng(8)
    market = pd.Series(rng.normal(-0.0003, 0.01, 300), index=DAYS)
    bills = pd.Series(0.0002 + 0.0001 * np.sin(np.arange(300)), index=DAYS)
    half = judged(reg, (market + bills) / 2, bills, market, benchmark="cash", risk_premium="none")
    assert (half.t, half.p_value) == (0.0, 1.0)


def test_steady_interest_is_not_taken_for_booked_returns(tmp_path: Path) -> None:
    """A rule that trades little: its own returns are mostly the bill rate, which changes slowly."""
    reg = Registry(tmp_path / "r.db")
    rng = np.random.default_rng(9)
    bills = pd.Series(np.linspace(0.0, 0.0002, 300), index=DAYS)
    gain = pd.Series(rng.normal(0.0, 0.00002, 300), index=DAYS)
    market = pd.Series(rng.normal(0.0003, 0.01, 300), index=DAYS)
    got = judged(reg, bills + gain, bills, market, benchmark="cash", risk_premium="none")
    assert got.verdict == LEAD
    assert not any("marked to market" in r for r in got.reasons)


def test_bond_exposure_is_no_gain(tmp_path: Path) -> None:
    """Long Treasury bonds in a strong year: held against cash, or on top of SPY and judged against it."""
    reg = Registry(tmp_path / "r.db")
    rng = np.random.default_rng(10)
    market = pd.Series(rng.normal(0.0005, 0.01, 300), index=DAYS)
    bonds = pd.Series(rng.normal(0.003, 0.009, 300), index=DAYS)
    cash = pd.Series(0.0001, index=DAYS)
    for own, base, kw in (
        (bonds, cash, {"benchmark": "cash", "risk_premium": "bonds"}),
        (market + 0.5 * bonds, market, {}),
    ):
        assert judged(reg, own, base, market, **kw).verdict == RESEARCH_PASS  # type: ignore[arg-type]
        got = judged(reg, own, base, market, bonds, **kw)  # type: ignore[arg-type]
        assert (got.verdict, got.p_value) == (LEAD, 1.0)


def test_always_holding_the_same_is_no_gain(tmp_path: Path) -> None:
    """A credit fund in a strong year, against cash or on top of SPY: neither SPY nor TLT explains it, but it
    is what holding it earns. A rule must beat that at the p-value it paid for; its t is stored."""
    reg = Registry(tmp_path / "r.db")
    rng = np.random.default_rng(14)
    market = pd.Series(rng.normal(0.0005, 0.01, 300), index=DAYS)
    fund = pd.Series(rng.normal(0.001, 0.003, 300), index=DAYS)
    cash = pd.Series(0.0001, index=DAYS)
    against_cash = {"benchmark": "cash", "risk_premium": "credit"}
    for own, base, kw in ((fund, cash, against_cash), (market + fund, market, {})):
        assert judged(reg, own, base, market, **kw).verdict == RESEARCH_PASS  # type: ignore[arg-type]
        got = judged(reg, own, base, market, held=own, **kw)  # type: ignore[arg-type]
        assert (got.verdict, got.p_value) == (LEAD, 1.0)
        nearly = own + 0.04 * (own - own.mean()) + 0.0001  # differs by 4%: still just holding
        assert judged(reg, nearly, base, market, held=own, **kw).p_value == 1.0  # type: ignore[arg-type]
    timed = fund + pd.Series(rng.normal(0.0003, 0.003, 300), index=DAYS)
    got = judged(reg, timed, cash, market, held=fund, **against_cash)  # type: ignore[arg-type]
    by_hand = gain_test((timed - fund).to_numpy(), 300, lags=5, full_events=100, error_factor=1.1)
    assert (got.verdict, got.t, got.p_value) == (LEAD, by_hand.t, by_hand.p_value)
    assert reg.studies().set_index("study").loc[got.study, "p_value"] == by_hand.p_value


@pytest.mark.parametrize("cash", [False, True])
def test_nothing_held_overnight_must_be_said(tmp_path: Path, cash: bool) -> None:
    """A study script that hands in zeros (against cash: the bills) may have forgotten to compute it."""
    reg, r = Registry(tmp_path / "r.db"), returns(9.0)
    bills = r * 0 + 0.0001
    if cash:
        registered(reg, benchmark="cash", risk_premium="none")
    else:
        registered(reg)
    base, idle = (bills, bills) if cash else (spy(r.index), r * 0)
    rest = (r, base, spy(r.index), tlt(r.index))
    with pytest.raises(ValueError, match="earned nothing: say `flat_overnight`"):
        reg.check_main_returns("2027-01-05-gap", *rest, idle)
    reg.check_main_returns("2027-01-05-gap", *rest, idle, True)
    with pytest.raises(ValueError, match="isn't what idle cash earned"):
        reg.check_main_returns("2027-01-05-gap", *rest, r, True)
    if cash:
        with pytest.raises(ValueError, match="at least the bills"):
            reg.check_main_returns("2027-01-05-gap", *rest, r * 0)


def test_the_run_keeps_which_test_decided(tmp_path: Path) -> None:
    reg = Registry(tmp_path / "r.db")
    r = returns(9.0)
    got = judged(reg, r, spy(r.index), held=r)
    assert got.decided_by == "gain_over_holding"
    assert "from gain_over_holding" in got.line()
    metrics = reg.get_run(got.run_id).metrics
    assert metrics["main_test_decided_by"] == "gain_over_holding"
    assert metrics["main_test_p_gain_over_holding"] == got.p_value == 1.0
    assert max(metrics["main_test_p_gain"], metrics["main_test_p_gain_without_exposure"]) < 0.001


def test_returns_are_checked_before_anything_is_logged(tmp_path: Path) -> None:
    reg, r = Registry(tmp_path / "r.db"), returns(9.0)
    with pytest.raises(ValueError, match="no registered main test"):
        reg.check_main_returns("2027-01-05-gap", r, r)
    assert reg.registration("2027-01-05-gap") is None
    registered(reg, benchmark="cash", risk_premium="none")
    assert reg.registration("2027-01-05-gap") == (main_test(benchmark="cash", risk_premium="none"), RULES)
    zero = r * 0
    bills = zero + 0.0001
    reg.check_main_returns("2027-01-05-gap", r, bills, r, r, bills, True)
    reg.check_main_returns("2027-01-05-gap", r, bills, r, r, r)
    for same, message in (
        (None, "always holding"),
        (r.iloc[1:], "always holding"),
        (r.where(r > 0), "missing"),
    ):
        with pytest.raises(ValueError, match=message):
            reg.check_main_returns("2027-01-05-gap", r, bills, r, r, same)
    for bad, message in ((None, "needs TLT's"), (r.iloc[1:], "needs TLT's"), (zero, "TLT's returns never")):
        with pytest.raises(ValueError, match=message):
            reg.check_main_returns("2027-01-05-gap", r, bills, r, bad, r)
    for own, base, market, message in (
        (r, zero, None, "needs SPY's"),
        (r, zero, r.iloc[1:], "needs SPY's"),
        (r, zero.iloc[1:], r, "share their sessions"),
        (r, zero, r.where(r > 0), "missing values"),
        (r, bills, zero, "never change"),
        (r, zero, r, "cash that never earns anything"),
        (r.drop(DAYS[9]), zero.drop(DAYS[9]), r.drop(DAYS[9]), "1 sessions missing .* 2020-01-15"),
        (r.iloc[20:], zero.iloc[20:], r.iloc[20:], "isn't the declared"),
        (r.iloc[::-1], zero.iloc[::-1], r.iloc[::-1], "one return a session"),
        (r.iloc[:0], zero.iloc[:0], r.iloc[:0], "no sessions"),
    ):
        with pytest.raises(ValueError, match=message):
            reg.check_main_returns("2027-01-05-gap", own, base, market, own, own)


def test_a_sample_without_its_worst_days_is_refused(tmp_path: Path) -> None:
    """Dropping days from both series, or adding a holiday, before or at the recording."""
    reg = Registry(tmp_path / "r.db")
    registered(reg)
    r = returns(1.0)
    keep = r > r.quantile(0.1)
    with pytest.raises(ValueError, match="sessions missing or not in the exchange calendar"):
        finished(reg, r[keep])
    holiday = pd.concat([r, pd.Series({pd.Timestamp("2020-07-03"): 0.01})]).sort_index()
    with pytest.raises(ValueError, match=r"1 sessions missing .* 2020-07-03"):
        finished(reg, holiday)
    assert reg.runs().empty
    assert finished(reg, r).verdict == LEAD


def test_closures_and_half_days() -> None:
    """Hurricane Sandy and two days of mourning are no sessions; half days are."""
    days = set(registry_module.CALENDAR.sessions(date(2012, 1, 1), date(2025, 12, 31)))
    assert not days & {date(2012, 10, 29), date(2012, 10, 30), date(2018, 12, 5), date(2025, 1, 9)}
    assert {date(2012, 10, 31), date(2018, 11, 23), date(2024, 7, 3), date(2025, 1, 10)} <= days


def test_two_checks_of_the_same_name_are_refused(tmp_path: Path) -> None:
    reg = Registry(tmp_path / "r.db")
    registered(reg)
    twice = [{"name": "cost_stress", "passed": False}, {"name": "cost_stress", "passed": True}]
    with pytest.raises(ValueError, match="two checks have the same name"):
        finished(reg, returns(9.0), checks=twice)
    assert reg.runs().empty


def test_results_that_are_refused(tmp_path: Path) -> None:
    reg, r = Registry(tmp_path / "r.db"), returns(9.0)
    with pytest.raises(ValueError, match="no registered main test"):
        finished(reg, r)
    registered(reg)
    with pytest.raises(ValueError, match="is gap_rule, not side_rule"):
        finished(reg, r, name="side_rule")
    with pytest.raises(ValueError, match="started before"):
        finished(reg, r, created_at="2027-01-05T11:59:59+00:00")
    with pytest.raises(ValueError, match="isn't the declared"):
        finished(reg, r.iloc[20:])  # a month cut off at the start
    with pytest.raises(ValueError, match="isn't the declared"):
        finished(reg, r.iloc[:-20])
    with pytest.raises(ValueError, match="research data"):
        finished(reg, r, holdout=True)
    with pytest.raises(ValueError, match="research data"):
        finished(reg, r, kind="walk_forward")
    with pytest.raises(ValueError, match="no sessions"):
        finished(reg, r.iloc[:0])
    with pytest.raises(ValueError, match="one return a session"):
        finished(reg, r.iloc[::-1])
    with pytest.raises(ValueError, match="missing values"):
        finished(reg, r.where(r > 0))
    record = run("r-01", name="gap_rule", created_at="2027-01-06T00:00:00+00:00")
    with pytest.raises(ValueError, match="share their sessions"):
        reg.record_main_run(record, "2027-01-05-gap", r, r.iloc[1:], 300)
    with pytest.raises(ValueError, match="needs its study"):
        reg.record_main_run(run("r-01", name="free"), "", r, r, 300)
    with pytest.raises(ValueError, match="against SPY, not QQQ"):
        reg.check_run("gap_rule", "2027-01-05-gap", benchmark_name="QQQ")
    assert reg.runs().empty  # a refusal logs nothing
    finished(reg, r)
    with pytest.raises(ValueError, match="has its result already"):
        finished(reg, r, run_id="r-02")
    assert len(reg.runs()) == 1


def test_a_registered_test_cannot_be_looked_at_outside_its_study(tmp_path: Path) -> None:
    reg = Registry(tmp_path / "r.db")
    registered(reg)
    with pytest.raises(ValueError, match="main test of 2027-01-05-gap: run it as that study"):
        reg.check_run("gap_rule")
    reg.check_run("anything_else")
    reg.record_run(run("r-01", name="gap_rule"))  # logged all the same, by some other script
    with pytest.raises(ValueError, match="already run without its study"):
        reg.check_run("gap_rule", "2027-01-05-gap")


def test_strategy_configs_and_research_passes(tmp_path: Path) -> None:
    reg = Registry(tmp_path / "r.db")
    registered(reg, "s1", "m1", config_hash="h1")
    with pytest.raises(ValueError, match="isn't the registered one"):
        reg.check_run("m1", "s1", config_hash="h2")
    with pytest.raises(ValueError, match="run it with `wf backtest --study`"):
        reg.check_run("m1", "s1")
    assert reg.research_pass("h1") is None
    finished(reg, returns(9.0), study="s1", name="m1", run_id="r-01", config_hash="h1")
    assert reg.research_pass("h1") == "r-01"
    assert reg.research_pass("h2") is None
    registered(reg, "s2", "m2")  # a script's pass belongs to no strategy config
    finished(reg, returns(9.0), study="s2", name="m2", run_id="r-02")
    assert reg.research_pass("") is None


def test_records_cannot_be_changed_or_deleted(tmp_path: Path) -> None:
    reg = Registry(tmp_path / "r.db")
    passing(reg, "m", "h", "r-01")
    reg.start_clock("shadow", "k", "r-01", date(2027, 2, 1))
    reg.record_look("shadow", "k", "2028-02-01", False, "too weak")
    con = sqlite3.connect(reg.path)
    for sql in (
        "UPDATE studies SET points = 1", "DELETE FROM studies", "UPDATE study_results SET verdict = 'x'",
        "DELETE FROM study_results", "UPDATE challenger_clocks SET passed = 1", "DELETE FROM challenger_clocks",
        "INSERT OR REPLACE INTO studies SELECT * FROM studies",
        "INSERT OR REPLACE INTO study_results SELECT * FROM study_results",
    ):  # fmt: skip
        with pytest.raises(sqlite3.IntegrityError, match="can't be changed or deleted"):
            con.execute(sql)
    con.close()


def test_a_challenger_has_one_look_per_clock(tmp_path: Path) -> None:
    reg = Registry(tmp_path / "r.db")
    assert reg.clock("shadow") is None
    with pytest.raises(ValueError, match="no open look"):
        reg.record_look("shadow", "k1", "2028-02-01", True, "")
    assert reg.start_clock("shadow", "k1", "r-01", date(2027, 2, 1))
    assert not reg.start_clock("shadow", "k1", "r-01", date(2027, 3, 1))  # the same: keeps running
    with pytest.raises(ValueError, match="no open look"):
        reg.record_look("shadow", "other", "2028-02-01", True, "")
    reg.record_look("shadow", "k1", "2028-02-01", False, "too weak")
    clock = reg.clock("shadow")
    assert clock is not None
    assert (clock.since, clock.look_session, clock.passed, clock.reason) == (
        "2027-02-01", "2028-02-01", False, "too weak",
    )  # fmt: skip
    with pytest.raises(ValueError, match="judged once"):
        reg.record_look("shadow", "k1", "2028-02-02", True, "")
    assert not reg.start_clock("shadow", "k1", "r-01", date(2028, 3, 1))  # no second look for the same config
    # a changed config counts new sessions; the old one stays judged, under any name or start date
    assert reg.start_clock("shadow", "k2|sip|2027-01-04", "r-02", date(2028, 3, 1))
    assert not reg.start_clock("shadow", "k1", "r-01", date(2028, 4, 1))
    assert not reg.start_clock("renamed", "k1|sip|2028-04-01", "r-01", date(2028, 4, 1))
    again = reg.clock("shadow")
    assert again is not None
    assert (again.key, again.since, again.judged_at) == ("k2|sip|2027-01-04", "2028-03-01", "")


def old_database(path: Path) -> None:
    """A registry as the code before 2026-12-22 left it: none of the new tables."""
    schema = registry_module.SCHEMA.split("CREATE TABLE IF NOT EXISTS studies")[0]
    con = sqlite3.connect(path)
    con.executescript(schema)
    con.execute(
        "INSERT INTO runs (run_id, created_at, kind, name, strategy, author, config_json, config_hash, "
        "git_commit, data_hash, feature_hash, seed, start, end, checks_json) VALUES ('old-run', "
        "'2026-01-01T00:00:00+00:00', 'backtest', 'old', 's', 'human', '{}', 'c', 'g', 'd', 'f', 1, "
        '\'2020-01-01\', \'2021-01-01\', \'[{"name": "x", "passed": true}, '
        '{"name": "deflated_sharpe", "passed": false}]\')'
    )
    con.executemany(
        "INSERT INTO trials (run_id, created_at, kind, name, strategy, author, params_json, start, end, "
        "daily_sharpe, sessions, counted) VALUES ('old-run', '2026-01-01T00:00:00+00:00', 'backtest', 'old', "
        "'s', 'human', '{}', '2020-01-01', '2021-01-01', ?, 250, ?)",
        [(0.1, 1), (0.3, 1), (9.0, 0)],
    )
    con.commit()
    con.close()


def test_an_old_registry_gains_the_tables_and_loses_nothing(tmp_path: Path) -> None:
    path = tmp_path / "registry.db"
    old_database(path)

    def dump() -> list[str]:
        con = sqlite3.connect(path)
        rows = [str(r) for t in ("runs", "trials") for r in con.execute(f"SELECT * FROM {t}")]
        con.close()
        return rows

    before = dump()
    reg = Registry(path)
    Registry(path)  # again: nothing left to do
    assert dump() == before
    assert reg.trial_count() == 2
    assert reg.trial_sharpe_variance() == pytest.approx(0.02)
    row = reg.runs().iloc[0]
    assert (row["checks_passed"], row["checks_failed"]) == (1, 0)  # the deflated Sharpe isn't tallied ...
    assert len(reg.get_run("old-run").checks) == 2  # ... but the record keeps it
    assert reg.studies().empty
    assert reg.points_spent(2026) == 0
    with pytest.raises(ValueError, match="already run"):  # an old run can never become a pass
        registered(reg, "s", "old")


def test_readers_accept_a_file_without_the_new_tables(tmp_path: Path) -> None:
    reg = Registry(tmp_path / "new.db")
    reg.path = tmp_path / "old.db"  # as the read-only dashboard: opened without setting up the schema
    old_database(reg.path)
    assert (reg.studies().empty, reg.points_spent(2027), reg.research_pass("h"), reg.clock("x")) == (
        True, 0, None, None,
    )  # fmt: skip
    with pytest.raises(sqlite3.OperationalError, match="syntax"):
        reg._rows("SELEC")
