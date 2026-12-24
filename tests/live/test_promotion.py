"""Promotion/demotion gates (§8.3): bootstrap confidence, backtest band, verdicts, champion state."""

from __future__ import annotations

import math
from dataclasses import replace
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from walkforward.config import PromotionConfig
from walkforward.live import promotion as pm
from walkforward.live.promotion import INTRADAY, SWING, ChampionState, Track, Verdict
from walkforward.research.registry import Clock

CFG = PromotionConfig(bootstrap_samples=500, min_trades=10, look_sessions=60)
DAYS = pd.Index([d.isoformat() for d in pd.bdate_range("2027-01-04", periods=60).date], name="session")


def series(mean: float, sd: float, seed: int, n: int = 60) -> pd.Series:
    rng = np.random.default_rng(seed)
    index = DAYS[:n] if n <= len(DAYS) else pd.RangeIndex(n)  # backtests: longer than the forward days
    return pd.Series(rng.normal(mean, sd, n), index=index)


def track(name: str, forward: pd.Series, *, trades: int = 50, backtest: pd.Series | None = None,
          horizon: str = INTRADAY) -> Track:  # fmt: skip
    bt = series(0.001, 0.01, 99, 500) if backtest is None else backtest
    bt.index = pd.RangeIndex(len(bt))
    return Track(
        name, horizon, forward, trades, bt, Path(f"configs/strategies/{name}.yaml"), None, f"run-{name}"
    )


def test_returns_sharpe_drawdown() -> None:
    eq = pd.Series({"2027-01-05": 110.0, "2027-01-04": 100.0, "2027-01-06": 99.0})
    r = pm.returns_from_equity(eq)
    assert r.tolist() == pytest.approx([0.10, -0.10])
    assert pm.max_drawdown(r) == pytest.approx(-0.10)
    assert pm.max_drawdown(r.iloc[:0]) == 0.0
    flat = np.zeros((2, 5))
    assert pm.sharpe(flat).tolist() == [0.0, 0.0]
    x = np.array([0.01, -0.01, 0.02])
    assert float(pm.sharpe(x)) == pytest.approx(x.mean() / x.std(ddof=1) * math.sqrt(252))


def test_beat_confidence_is_paired_and_seeded() -> None:
    champ = series(0.0, 0.01, 1)
    better = champ + 0.003
    p_pnl, p_sharpe, n = pm.beat_confidence(better, champ, CFG)
    assert (p_pnl, p_sharpe, n) == (1.0, 1.0, 60)
    worse = pm.beat_confidence(champ - 0.003, champ, CFG)
    assert worse[:2] == (0.0, 0.0)
    assert pm.beat_confidence(better, champ, CFG) == (p_pnl, p_sharpe, n)  # deterministic
    assert pm.beat_confidence(better.iloc[:1], champ, CFG) == (0.0, 0.0, 1)


def test_backtest_band() -> None:
    bt = series(0.001, 0.01, 3, 200)
    sharpes, totals = pm.backtest_band(bt, 20, CFG)
    assert len(sharpes) == len(totals) == CFG.bootstrap_samples
    longer, _ = pm.backtest_band(bt.iloc[:10], 25, CFG)  # forward longer than the backtest: tiled
    assert len(longer) == CFG.bootstrap_samples
    assert pm.backtest_band(bt.iloc[:1], 20, CFG)[0].size == 0


def test_challenger_passes_every_gate() -> None:
    champ = track("champ", series(0.0, 0.01, 1))
    good = track("good", champ.forward + 0.002, backtest=series(0.002, 0.01, 7, 500))
    v = pm.judge_challenger(good, champ, CFG)
    assert v.ok, v.reasons
    assert v.metrics["p_pnl"] == 1.0
    assert v.metrics["band_low"] <= v.metrics["forward_sharpe"] <= v.metrics["band_high"]
    assert v.line() == "good: PASS"


def test_challenger_reasons() -> None:
    champ = track("champ", series(0.0, 0.01, 1))
    idle = track("idle", champ.forward + 0.002, trades=3, horizon=SWING)
    v = pm.judge_challenger(idle, champ, CFG)
    assert not v.ok
    assert "3 of 10 trades" in v.reasons
    assert v.line().startswith("idle: FAIL (")
    lucky = track("lucky", champ.forward + 0.02, backtest=series(0.0, 0.01, 5, 500))  # far above its backtest
    assert any("outside its backtest range" in r for r in pm.judge_challenger(lucky, champ, CFG).reasons)
    weak = track("weak", champ.forward - 0.001)
    assert any("confidence" in r for r in pm.judge_challenger(weak, champ, CFG).reasons)
    none = Track("none", INTRADAY, champ.forward + 0.002, 50, pd.Series(dtype=float))
    assert "no backtest reference" in pm.judge_challenger(none, champ, CFG).reasons
    gone = replace(champ, forward=champ.forward.iloc[:56])  # 56 of 60 sessions: below 95%
    good = track("good", champ.forward + 0.002)
    assert any("only 56 of the 60" in r for r in pm.judge_challenger(good, gone, CFG).reasons)
    # with its account given, the sessions before this champion took over count as well
    whole = replace(gone, account=champ.forward)
    assert not any("of the 60" in r for r in pm.judge_challenger(good, whole, CFG).reasons)


@pytest.mark.parametrize("n", [59, 61])
def test_a_challenger_is_judged_on_the_fixed_number_of_sessions_only(n: int) -> None:
    champ = track("champ", series(0.0, 0.01, 1))
    forward = pd.Series(0.001, index=pd.bdate_range("2027-01-04", periods=n).strftime("%Y-%m-%d"))
    with pytest.raises(ValueError, match=f"judged on 60 sessions, not {n}"):
        pm.judge_challenger(track("x", forward), champ, CFG)


def test_window_counts_sessions_and_trades_after_the_clock_started() -> None:
    """Sessions 04 to 08 and 11 to 13 January; the clock starts on the 5th and takes four sessions."""
    days = ["2027-01-04", "2027-01-05", "2027-01-06", "2027-01-07", "2027-01-08", "2027-01-11", "2027-01-12"]
    sold = ("2027-01-05", "2027-01-06", "2027-01-11", "2027-01-11", "2027-01-12")
    t = replace(track("x", pd.Series(range(7), index=days, dtype=float)), sold=sold)
    seen = pm.window(t, Clock("x", "k", "2027-01-05"), 4)
    assert seen.forward.to_dict() == {
        "2027-01-06": 2.0, "2027-01-07": 3.0, "2027-01-08": 4.0, "2027-01-11": 5.0
    }  # fmt: skip
    assert seen.trades == 3  # not the one on the 5th, nor the one after the window
    none = pm.window(t, Clock("x", "k", "2027-01-12"), 4)
    assert (none.sessions, none.trades) == (0, 0)


def test_progress_shows_counts_and_never_a_comparison() -> None:
    t = track("x", series(0.001, 0.01, 4))
    no_pass = pm.progress(t, Clock("x", "k", "2027-01-04"), CFG)
    assert (no_pass.ok, no_pass.label) == (False, "not yet")
    assert "no research pass" in no_pass.reasons[0]
    t = replace(t, clock_key="k")
    assert "starts with the next" in pm.progress(t, None, CFG).reasons[0]
    assert "starts with the next" in pm.progress(t, Clock("x", "older", "2027-01-04"), CFG).reasons[0]
    running = pm.progress(t, Clock("x", "k", "2027-01-04"), CFG)
    assert running.reasons == ["59 of 60 sessions since 2027-01-04"]
    due = pm.progress(t, Clock("x", "k", "2027-01-01"), CFG)
    assert (due.ok, due.label) == (False, "due")
    assert due.reasons == ["to be judged on its 60 sessions to 2027-03-26"]
    for passed, word in ((False, "failed"), (True, "passed")):
        judged = Clock("x", "k", "2027-01-01", "2027-03-26T21:00:00+00:00", "2027-03-26", passed, "why")
        v = pm.progress(t, judged, CFG)
        assert (v.ok, v.label) == (False, word)
        assert v.reasons == ["judged once, on its 60 sessions to 2027-03-26: why"]
    for v in (no_pass, running, due):
        assert set(v.metrics) == {"sessions", "trades", "counted"}


def test_champion_demotion() -> None:
    young = track("c", series(-0.05, 0.01, 1, 5))
    assert pm.judge_champion(young, CFG).ok  # too early to judge
    fine = track("c", series(0.001, 0.01, 2))
    v = pm.judge_champion(fine, CFG)
    assert v.ok
    assert v.line() == "c: ok"
    crash = track("c", series(-0.01, 0.01, 3))
    v = pm.judge_champion(crash, CFG)
    assert not v.ok
    assert any("percentile" in r for r in v.reasons)
    assert any("drawdown" in r for r in v.reasons)
    assert v.line().startswith("c: DEMOTE (")
    no_ref = Track("c", SWING, series(-0.01, 0.01, 3), 10, pd.Series(dtype=float))
    assert [r for r in pm.judge_champion(no_ref, CFG).reasons if "drawdown" in r]


def test_best_picks_the_highest_forward_sharpe() -> None:
    a = Verdict("a", True, [], {"forward_sharpe": 1.0})
    b = Verdict("b", True, [], {"forward_sharpe": 2.0})
    c = Verdict("c", False, ["x"], {"forward_sharpe": 9.0})
    best = pm.best([a, b, c])
    assert best is not None
    assert best.name == "b"
    assert pm.best([c]) is None


def test_champion_state_round_trip_promote_demote(tmp_path: Path) -> None:
    path = tmp_path / "champion.yaml"
    assert ChampionState.load(path) is None
    cash = Path("configs/strategies/cash.yaml")
    s0 = ChampionState("xs", Path("configs/strategies/xs_reversal.yaml"), date(2027, 1, 4))
    s1 = s0.promoted("vwap", Path("configs/strategies/vwap_reversion.yaml"), date(2027, 3, 1))
    s1.save(path)
    loaded = ChampionState.load(path)
    assert loaded == s1
    assert loaded.previous == [{"name": "xs", "strategy_config": "configs/strategies/xs_reversal.yaml"}]
    back = s1.demoted(date(2027, 4, 1), cash)
    assert (back.name, back.strategy_config, back.previous) == (
        "xs",
        Path("configs/strategies/xs_reversal.yaml"),
        [],
    )
    gone = back.demoted(date(2027, 5, 1), cash)
    assert (gone.name, gone.strategy_config) == ("cash", cash)
    odd = ChampionState("x", Path("a.yaml"), date(2027, 1, 4), [{"name": "y", "strategy_config": ""}])
    assert odd.demoted(date(2027, 2, 1), cash).strategy_config == cash


def test_an_unconfirmed_split_stops_only_a_demotion_that_depends_on_it() -> None:
    def judge(total: float, doubt: float) -> Verdict:
        days = [f"2027-01-{d:02d}" for d in range(1, 21)]
        with_it, without = (pd.Series([x, *[0.0] * 19], index=days) for x in (total, doubt))
        flat = pd.Series(np.random.default_rng(1).normal(0, 0.001, 500))
        track = Track("c", SWING, with_it, 0, flat, hold="AAA", doubt=without)
        return pm.judge_champion(track, PromotionConfig())

    held = judge(0.0, -0.2)  # a false loss
    assert held.ok
    assert "not demoted while a split is unconfirmed: without its amount, forward return" in held.reasons[0]
    assert "with its amount" in judge(-0.2, 0.0).reasons[0]  # a false gain hides a loss
    assert not judge(-0.2, -0.3).ok  # it fails both ways: no shield
    assert judge(0.0, 0.0).reasons == []
