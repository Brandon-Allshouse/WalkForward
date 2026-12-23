"""The champion's volatility gate again, on the cleaned list (journal 2026-12-22-volatility-gate-clean-list).

    python <this script> check        # made-up data and a made-up registry in a temporary folder
    python <this script> plan         # resolves the runs; reads configs and the calendar, no prices
    python <this script> prove        # on the host: the study and the code are committed; writes their hashes
    python <this script> run [n]      # in a container: the next n missing runs, like `wf run --no-report`
    python <this script> report       # in a container: the verdict, from the stored runs; adds no trials

`run` and `report` open the experiment registry, which the services write from their containers. Windows and
the containers don't share SQLite locks (walkforward/data/container.py), so on the host both refuse. The entry
has the container's command line. The image has no git: `run` compares the files it sees, and the installed
package, with the hashes of `prove`.

Every run is a walk-forward run of `research/runner.py`, so each trial is logged in the registry.
"""

import hashlib
import json
import subprocess
import sys
import tempfile
from collections.abc import Callable, Mapping
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

import walkforward
from walkforward.config import RunConfig, load_run_config, load_system_config
from walkforward.data import service
from walkforward.data.bars import Feed
from walkforward.data.calendar import MarketCalendar
from walkforward.data.container import in_container
from walkforward.research.metrics import sharpe_ratio
from walkforward.research.phases import PhaseResult, format_report, load_run, phase_average
from walkforward.research.registry import Registry, RunRecord, TrialRecord
from walkforward.research.runner import Experiment, ResolvedRun, grid, load_inputs, resolve
from walkforward.research.splits import walk_forward_windows
from walkforward.strategies.regime_gate import RegimeGateParams, gate_values

ENTRY = Path("docs/research_journal/2026-12-22-volatility-gate-clean-list.md")
SCRIPT = Path("docs/research_journal/scripts/2026-12-22-volatility-gate-clean-list.py")
CONFIGS = {k: Path(f"configs/strategies/regime/clean_list_{k}.yaml") for k in ("gated", "ungated")}
PROOF = Path("experiments/volatility_gate_clean_list_proof.json")
STARTS = range(10, 25)  # the restatement's warm-ups
LONGER = 300  # added to each: the gate needs 272 closes; a multiple of 15 keeps the rebalance days
COSTS = {"1x": 1.0, "2x": 2.0}
UNIVERSE_FROM = date(2016, 4, 1)  # the list's first month: the rebalance clock can't start earlier
RESTATED = 0.43  # the 15-start book of the champion alone
# the verdict
MIN_GAIN, MIN_STARTS = 0.15, 12
BLOCK, DRAWS, SEED = 20, 5000, 20261222

Key = tuple[str, int, str]  # version, start, cost
Returns = dict[int, pd.DataFrame]  # by start: daily returns, columns `strategy` and `benchmark`


# ---------------------------------------------------------------- the runs
def variant(base: RunConfig, start: int, cost: str) -> RunConfig:
    data = base.model_dump(mode="json")
    data |= {
        "name": f"{base.name}_s{start}_{cost}",
        "warmup_sessions": start + LONGER,
        "costs": {**data["costs"], "multiplier": COSTS[cost]},
    }
    return RunConfig.model_validate(data)


def planned() -> dict[Key, ResolvedRun]:
    """The 60 runs: 30 at 1x, then 30 at 2x that are needed only if 1x holds; each pair together."""
    system, base = load_system_config(), {k: load_run_config(p) for k, p in CONFIGS.items()}
    return {
        (k, start, cost): resolve(variant(base[k], start, cost), system, date.today())
        for cost in COSTS
        for start in STARTS
        for k in CONFIGS
    }


def main_registry(environ: Mapping[str, str] | None = None) -> Registry:
    """The only place that opens the main registry. Even opening it writes (its schema)."""
    if not in_container(environ):
        raise SystemExit("the main registry is open in the containers: run this in one (see the entry)")
    return Registry(load_system_config().research.registry)


def stored(registry: Registry, runs: Mapping[Key, ResolvedRun]) -> dict[Key, dict]:
    """The finished runs among `runs`, newest first where one was repeated. One that was stopped halfway has
    trials but no run, so it is missing here."""
    table = registry.runs()
    if table.empty:
        return {}
    table = table[table["kind"] == "walk_forward"].drop_duplicates("config_hash")
    found = table.set_index("config_hash").to_dict("index")
    return {key: found[r.hash] for key, r in runs.items() if r.hash in found}


# ---------------------------------------------------------------- committed first
def hashes(package: Path) -> dict[str, str]:
    """SHA-256 of the entry, this script, all configs and the code in `package`; line ends don't count."""
    files = {p.as_posix(): p for p in (ENTRY, SCRIPT, *Path("configs").rglob("*.yaml"))}
    files |= {f"walkforward/{p.relative_to(package).as_posix()}": p for p in package.rglob("*.py")}
    return {
        name: hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        for name, p in sorted(files.items())
    }


def prove() -> None:
    def git(*args: str) -> str:
        return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout.rstrip()

    own = [p.as_posix() for p in (ENTRY, SCRIPT, *CONFIGS.values())]
    known = git("ls-files", "--", *own).splitlines()
    changed = [p for p in own if p not in known]
    changed += git("status", "--porcelain", "--", ENTRY.as_posix(), SCRIPT.as_posix(), "configs",
                   "walkforward").splitlines()  # fmt: skip
    if changed:
        raise SystemExit("commit these first:\n" + "\n".join(changed))
    proof = {"commit": git("rev-parse", "HEAD"), "files": hashes(Path("walkforward"))}
    PROOF.parent.mkdir(exist_ok=True)
    PROOF.write_text(json.dumps(proof, indent=1), encoding="utf-8")
    print(proof["commit"], len(proof["files"]), "files")


def differences(proven: Mapping[str, str], here: Mapping[str, str]) -> list[str]:
    return sorted(n for n in {*proven, *here} if proven.get(n) != here.get(n))


def proven_commit() -> str:
    """The commit that `prove` saw, if this container has exactly its files."""
    if not PROOF.exists():
        raise SystemExit("no proof that the study is committed: `prove` on the host first")
    proof = json.loads(PROOF.read_text(encoding="utf-8"))
    if other := differences(proof["files"], hashes(Path(walkforward.__file__).parent)):
        raise SystemExit(f"{len(other)} files differ from commit {proof['commit']} (first: {other[:3]}): "
                         "rebuild the image, or mount configs and docs, or `prove` again")  # fmt: skip
    return str(proof["commit"])


# ---------------------------------------------------------------- run
def next_runs(done: Mapping[Key, dict], first_holds: Callable[[], bool]) -> list[Key]:
    """What is missing: 1x until it is complete, then 2x if (a), (b) and (d) hold at 1x."""
    for cost in COSTS:
        if cost == "2x" and not first_holds():
            return []
        if left := [(k, s, cost) for s in STARTS for k in CONFIGS if (k, s, cost) not in done]:
            return left
    return []


def run(count: int) -> None:
    registry, commit = main_registry(), proven_commit()
    system, runs = load_system_config(), planned()
    done = stored(registry, runs)
    todo = next_runs(done, lambda: all(verdict_1x(stored_returns(done, "1x")).values()))
    if not todo:
        print("nothing to run: all is there, or 1x has decided. See `report`")
    for key in todo[:count]:
        resolved = runs[key]
        ctx = service.bind_universe(service.open_data(system, None, offline=True), resolved.run.symbols)
        try:
            inputs = load_inputs(ctx, resolved)
        finally:
            ctx.close()
        ev = Experiment(resolved, inputs, registry, commit=commit).walk_forward(report=False)
        print(*key, ev.run_id, flush=True)
    registry.export_csv(system.research.registry.parent / "runs.csv")
    print(max(len(todo) - count, 0), "runs left at this cost level")


def plan() -> None:
    runs, calendar = planned(), MarketCalendar()
    first = next(iter(runs.values()))
    cfg = first.run
    windows = walk_forward_windows(
        cfg.start, first.end, cfg.walk_forward.train_months, cfg.walk_forward.test_months
    )
    per_run = len(windows) * (len(grid(cfg.params, cfg.sweep)) + 1)
    history = load_system_config().data.history_start[Feed.SIP]
    gate = RegimeGateParams.model_validate(runs["gated", STARTS[0], "1x"].run.params["regime"])
    known = calendar.sessions(history, first.end)[gate.window + gate.rank_window]
    print(f"{len(runs)} runs, {len({r.hash for r in runs.values()})} different; {len(windows)} windows each")
    print(f"trials: {per_run} a run, {per_run * len(runs) // 2} at 1x, as many at 2x if 1x holds")
    print("gate known from", known)
    for w in windows:
        train = calendar.sessions(w.train_start, w.train_end)
        clock = len(calendar.sessions(UNIVERSE_FROM, w.train_start)) - 1  # sessions since the first list
        print(
            f"train {w.train_start} to {w.train_end}: {sum(d < known for d in train)} of {len(train)} "
            f"sessions unknown{'; all starts share one clock' if clock < STARTS[0] + LONGER else ''}; "
            f"test {w.test_start} to {w.test_end}: "
            f"{sum(d < known for d in calendar.sessions(w.test_start, w.test_end))} unknown"
        )


# ---------------------------------------------------------------- the verdict
def gains(gated: Returns, ungated: Returns, keep: np.ndarray | None = None) -> pd.Series:
    """Sharpe with the gate less without it, by start; on the sessions where `keep` is true."""
    at = slice(None) if keep is None else keep
    return pd.Series({
        s: sharpe_ratio(gated[s]["strategy"][at], 252) - sharpe_ratio(ungated[s]["strategy"][at], 252)
        for s in gated
    })  # fmt: skip


def years_of(r: pd.DataFrame) -> np.ndarray:
    return np.asarray(pd.DatetimeIndex(r.index).year)


def without_each_year(gated: Returns, ungated: Returns) -> pd.Series:
    """The mean gain over the starts with one calendar year left out."""
    years = years_of(next(iter(gated.values())))
    return pd.Series({int(y): gains(gated, ungated, years != y).mean() for y in np.unique(years)})


def judge(one: pd.Series, dropped: pd.Series) -> dict[str, bool]:
    return {
        "a_mean_gain": bool(one.mean() >= MIN_GAIN),
        "b_starts": bool((one > 0).sum() >= MIN_STARTS),
        "d_every_year_left_out": bool(dropped.min() > 0),
    }


def verdict_1x(returns: Mapping[str, Returns]) -> dict[str, bool]:
    """(a), (b) and (d), which need no run at 2x."""
    gated, ungated = returns["gated"], returns["ungated"]
    return judge(gains(gated, ungated), without_each_year(gated, ungated))


def decision(first: Mapping[str, bool], two: pd.Series | None) -> str:
    if not all(first.values()):
        return "GOES: the shadow is the first to go when its place is needed"
    if two is None:
        return "open: 1x holds, the 30 runs at 2x decide"
    if two.mean() > 0:
        return "STAYS: the shadow keeps its place"
    return "GOES: the shadow is the first to go when its place is needed (no gain at 2x)"


def book_gains(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Sharpe differences of two books over days drawn in blocks of `BLOCK` sessions, the same for both."""
    rng, n = np.random.default_rng(SEED), len(a)
    first = rng.integers(0, n, (DRAWS, -(-n // BLOCK)))
    days = ((first[:, :, None] + np.arange(BLOCK)) % n).reshape(DRAWS, -1)[:, :n]

    def sharpes(x: np.ndarray) -> np.ndarray:
        return np.asarray(x[days].mean(axis=1) / x[days].std(axis=1, ddof=1) * np.sqrt(252))

    return sharpes(a) - sharpes(b)


def stored_returns(done: Mapping[Key, dict], cost: str) -> dict[str, Returns]:
    folder = load_system_config().research.runs_dir
    return {k: {s: load_run(done[k, s, cost]["run_id"], folder) for s in STARTS} for k in CONFIGS}


def report() -> None:
    done = stored(main_registry(), planned())
    count = {c: sum(key[2] == c for key in done) for c in COSTS}
    full = 2 * len(STARTS)
    if count["1x"] < full:
        raise SystemExit(f"{full - count['1x']} runs at 1x are missing: no partial results")
    levels = [c for c in COSTS if count[c] == full]
    if "2x" in levels:
        for k in CONFIGS:
            for s in STARTS:  # another cost level reads the same data
                if done[k, s, "1x"]["data_hash"] != done[k, s, "2x"]["data_hash"]:
                    raise SystemExit(f"{k}, start {s}: the data changed between the runs")
    returns = {c: stored_returns(done, c) for c in levels}
    gain = {c: gains(x["gated"], x["ungated"]) for c, x in returns.items()}
    for c, x in returns.items():
        books: dict[str, PhaseResult] = {}
        for k in CONFIGS:
            books[k] = phase_average({f"{s} {done[k, s, c]['run_id']}": x[k][s] for s in STARTS})
            print(f"\n{c}, {k}\n{format_report(books[k])}")
        a, b = books["gated"], books["ungated"]
        drawn = book_gains(a.book_returns.to_numpy(), b.book_returns.to_numpy())
        low, high = np.percentile(drawn, [2.5, 97.5])
        print(f"\n{c}: gain in Sharpe by start\n{gain[c].round(2).to_frame().T.to_string(index=False)}")
        print(f"mean gain {gain[c].mean():+.2f}, better in {(gain[c] > 0).sum()} of {len(STARTS)}")
        print(f"books {a.book.sharpe:.2f} and {b.book.sharpe:.2f}, gain 95% [{low:+.2f}, {high:+.2f}], "
              f"zero or less in {np.mean(drawn <= 0):.0%} of draws")  # fmt: skip
        print(f"deepest fall {a.book.max_drawdown:.0%} and {b.book.max_drawdown:.0%}")
        if c == "1x" and abs(b.book.sharpe - RESTATED) > 0.10:
            print(f"LOOK FOR THE CAUSE FIRST: the champion alone was {RESTATED} in the restatement")
    one = returns["1x"]
    years = years_of(one["gated"][STARTS[0]])
    alone = {int(y): gains(one["gated"], one["ungated"], years == y).mean() for y in np.unique(years)}
    table = pd.DataFrame({"left out": without_each_year(one["gated"], one["ungated"]), "alone": alone})
    print("\nmean gain at 1x by calendar year\n", table.round(2).T.to_string())
    first = verdict_1x(one)
    if not all(first.values()) and count["2x"]:
        print("runs at 2x exist although 1x failed: they change nothing")
    print("\n", first, "\n", decision(first, gain.get("2x")))


# ---------------------------------------------------------------- made-up data
def check_runs() -> None:
    runs = planned()
    assert len(runs) == len({r.hash for r in runs.values()}) == len({r.run.name for r in runs.values()}) == 60
    old = {(s % 3, s % 5) for s in STARTS}
    assert len(old) == 15  # every phase of holds 3 and 5 once
    for (k, s, c), r in runs.items():
        w = r.run.warmup_sessions
        assert (w % 3, w % 5) == (s % 3, s % 5)
        assert (r.costs.multiplier, r.run.symbols, r.end) == (COSTS[c], "us_broad:large", date(2026, 6, 18))
        gate = r.run.params.get("regime")
        assert (gate is not None) == (k == "gated")
        # apart from the gate and the name a pair is the same
        twin = runs["ungated", s, c].run.model_dump(exclude={"name", "description", "strategy", "params"})
        assert r.run.model_dump(exclude={"name", "description", "strategy", "params"}) == twin
        assert {k: v for k, v in r.run.params.items() if k != "regime"} == runs["ungated", s, c].run.params
        assert r.run.sweep == {"lookback_sessions": [1, 3, 5], "hold_sessions": [1, 3, 5]}
    champion = resolve(load_run_config(Path("configs/strategies/clean_top100/reversal_large.yaml")),
                       load_system_config(), date.today())  # fmt: skip
    own = {"name", "description", "warmup_sessions"}
    assert champion.run.model_dump(exclude=own) == runs["ungated", 10, "1x"].run.model_dump(exclude=own)
    shadow = load_run_config(Path("configs/strategies/regime/xs_reversal_long_volrank80.yaml"))
    assert runs["gated", 10, "1x"].run.params == shadow.params


def check_gate() -> None:
    """The gate is unknown for 272 sessions of history and known on the next: every warm-up is enough."""
    gate = RegimeGateParams(signal="vol_rank", window=20, rank_window=252, threshold=0.8)
    days = pd.bdate_range("2016-01-04", periods=400).date
    close = 100 * np.exp(np.cumsum(np.random.default_rng(1).normal(0, 0.01, 400)))
    _, on = gate_values(pd.DataFrame({"SPY": close}, index=days), gate)
    assert on.isna().tolist() == [True] * 272 + [False] * 128
    assert STARTS[0] + LONGER >= 272


def check_registry() -> None:
    """Runs, a stopped run and another writer, in a made-up registry; and the refusals."""
    runs = planned()
    keys = list(runs)
    assert [c for _, _, c in keys] == ["1x"] * 30 + ["2x"] * 30
    try:
        main_registry({})
    except SystemExit:
        pass
    else:
        raise AssertionError("the host must not open the main registry")

    def trial(registry: Registry, run_id: str, name: str) -> None:
        registry.record_trial(TrialRecord(run_id=run_id, kind="walk_forward_train", name=name, strategy="x",
                                          author="human", params={}, start="2020-01-02", end="2020-12-31",
                                          sharpe=0.1, daily_sharpe=0.01, total_return=0.1,
                                          sessions=250))  # fmt: skip

    def finish(registry: Registry, key: Key, run_id: str) -> None:
        r = runs[key]
        trial(registry, run_id, r.run.name)
        registry.record_run(RunRecord(
            run_id=run_id, kind="walk_forward", name=r.run.name, strategy=r.run.strategy, author="human",
            config=r.model_dump(mode="json"), config_hash=r.hash, git_commit="c", data_hash="d",
            feature_hash="", seed=7, start="2020-01-02", end="2020-12-31", holdout=False, metrics={},
            checks=[], fingerprint="f", created_at="2026-12-23T00:00:00+00:00",
        ))  # fmt: skip

    def never() -> bool:
        raise AssertionError("1x is not complete: nothing to judge")

    with tempfile.TemporaryDirectory() as folder:
        registry, other = (Registry(Path(folder) / "registry.db") for _ in range(2))
        assert next_runs(stored(registry, runs), never) == keys[:30]
        finish(registry, keys[0], "run-0")
        trial(registry, "run-stopped", runs[keys[1]].run.name)  # stopped halfway: trials, but no run
        trial(other, "agent-1", "another writer")
        assert next_runs(stored(registry, runs), never) == keys[1:30]
        assert registry.trial_count() == 3
        for i, key in enumerate(keys[1:30], start=1):
            finish(registry, key, f"run-{i}")
        assert registry.trial_count() == 32  # the stopped run's trial stays, and the other writer's
        assert next_runs(stored(registry, runs), lambda: False) == []
        assert next_runs(stored(registry, runs), lambda: True) == keys[30:]
        for i, key in enumerate(keys[30:], start=30):
            finish(registry, key, f"run-{i}")
        assert next_runs(stored(registry, runs), lambda: True) == []
        assert len(stored(registry, runs)) == 60


def check_proof() -> None:
    here = hashes(Path(walkforward.__file__).parent)
    assert {SCRIPT.as_posix(), ENTRY.as_posix(), "configs/system.yaml", "walkforward/research/runner.py",
            *(p.as_posix() for p in CONFIGS.values())} <= set(here)  # fmt: skip
    assert differences(here, here) == []
    assert differences({"a": "1", "b": "2", "c": "3"}, {"a": "1", "b": "9", "d": "4"}) == ["b", "c", "d"]


def check_verdict() -> None:
    index = [str(d.date()) for d in pd.bdate_range("2018-05-02", "2026-06-18")]
    n = len(index)
    rng = np.random.default_rng(2)
    spy, noise = rng.normal(4e-4, 0.01, n), rng.normal(3e-4, 0.015, (15, n))

    def made(add: np.ndarray | float) -> Returns:
        return {s: pd.DataFrame({"strategy": noise[i] + add, "benchmark": spy}, index)
                for i, s in enumerate(STARTS)}  # fmt: skip

    base = made(0.0)
    better = made(3e-4)
    g = gains(better, base)
    assert np.allclose(g, [3e-4 / noise[i].std(ddof=1) * np.sqrt(252) for i in range(15)])
    left = without_each_year(better, base)
    assert left.index.tolist() == list(range(2018, 2027))
    assert all(judge(g, left).values())
    assert verdict_1x({"gated": better, "ungated": base}) == judge(g, left)
    assert not any(verdict_1x({"gated": base, "ungated": base}).values())
    # all of the gain in one year: the average passes, leaving that year out doesn't
    lucky = made(np.where(years_of(base[10]) == 2020, 4e-3, -5e-5))
    g, left = gains(lucky, base), without_each_year(lucky, base)
    assert left.idxmin() == 2020
    assert judge(g, left) == {"a_mean_gain": True, "b_starts": True, "d_every_year_left_out": False}
    assert not judge(pd.Series([1.0] * 11 + [-0.1] * 4), left)["b_starts"]
    good, bad = dict.fromkeys("abd", True), {"a": True, "b": False, "d": True}
    up, down = pd.Series([0.2, 0.1]), pd.Series([0.1, -0.2])
    assert [decision(*x).split(":")[0] for x in ((bad, None), (bad, up), (good, None), (good, up),
            (good, down))] == ["GOES", "GOES", "open", "STAYS", "GOES"]  # fmt: skip
    a, b = noise[0] + 3e-4, noise[0]
    assert (book_gains(a, b) > 0).all()
    assert np.all(book_gains(b, b) == 0)
    assert 0.3 < np.mean(book_gains(noise[1], noise[1][::-1]) <= 0) < 0.7


def main() -> None:
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "check":
        for part in (check_runs, check_gate, check_registry, check_proof, check_verdict):
            part()
        print("ok")
    elif command == "plan":
        plan()
    elif command == "prove":
        prove()
    elif command == "run":
        run(int(sys.argv[2]) if len(sys.argv) > 2 else 1)
    elif command == "report":
        report()
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
