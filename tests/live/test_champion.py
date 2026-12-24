"""The champion desk: forward records, backtest references, the evening review."""

from __future__ import annotations

import json
import shutil
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
import yaml

from tests.research.test_registry import passing
from tests.research.test_registry import run as record
from walkforward.config import (
    BuyAfterSells,
    ModelShadowConfig,
    ShadowConfig,
    SleeveConfig,
    SystemConfig,
    config_hash,
    load_run_config,
    load_system_config,
)
from walkforward.data.bars import Feed
from walkforward.live.champion import ChampionDesk, _unlike, is_intraday_label
from walkforward.live.ex_dates import MissedSplit, confirm, write_split
from walkforward.live.promotion import INTRADAY, SWING, ChampionState, Track
from walkforward.monitoring.review import DailyReview
from walkforward.research.registry import Registry

REPO = Path(__file__).resolve().parents[2]
SESSIONS = [d.isoformat() for d in pd.bdate_range("2027-01-04", periods=40).date]
LOOK = 30  # sessions of the one look in these tests
BEFORE = date(2027, 1, 4)  # the clock counts from the 5th, the first day with a return
SOLD = [date(2027, 2, 1)] * 12  # a dozen sales


def strategy(tmp_path: Path, name: str, timeframe: str = "1Day") -> Path:
    path = tmp_path / f"{name}.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "name": name,
                "strategy": "buy_hold",
                "params": {"weight": 0.5},
                "symbols": "SPY",
                "timeframe": timeframe,
                "feed": "sip",
                "start": "2016-03-01",
            }
        )
    )
    return path


def equity(mean: float, seed: int, n: int = 40) -> pd.Series:
    r = np.random.default_rng(seed).normal(mean, 0.01, n)
    return pd.Series(100_000 * np.cumprod(1 + r), index=SESSIONS[:n])


@pytest.fixture
def desk(tmp_path: Path) -> ChampionDesk:
    base = load_system_config(REPO / "configs" / "system.yaml")
    research = base.research.model_copy(
        update={"registry": tmp_path / "registry.db", "runs_dir": tmp_path / "runs"}
    )
    strategy(tmp_path, "champ")
    vwap = strategy(tmp_path, "vwap", "1Min")
    paper = base.paper.model_copy(
        update={
            "state_dir": tmp_path / "live",
            "sleeves": [],
            "shadows": [
                ShadowConfig(name="vwap_shadow", strategy_config=vwap, feed=Feed.IEX, start=date(2027, 1, 4))
            ],
            "model_shadows": [ModelShadowConfig(name="ms", model_version="m-1", start=date(2027, 1, 4))],
            "promotion": base.paper.promotion.model_copy(
                update={
                    "state_file": tmp_path / "live" / "champion.yaml",
                    "bootstrap_samples": 300,
                    "min_trades": 5,
                    "look_sessions": LOOK,
                }
            ),
        }
    )
    system: SystemConfig = base.model_copy(update={"research": research, "paper": paper})
    registry = Registry(research.registry)
    for name, run_id, mean in (("champ", "r-champ", 0.0005), ("vwap", "r-vwap", 0.002)):
        registry.record_run(record(run_id=run_id, name=name, kind="backtest"))
        folder = research.runs_dir / run_id
        folder.mkdir(parents=True)
        eq = equity(mean, 11, 40).reset_index(drop=True)
        pd.DataFrame({"strategy": eq, "benchmark": eq}).to_parquet(folder / "daily_equity.parquet")
    # forward records: the vwap shadow beats the champion every day
    shadow = system.paper.state_dir / "shadows" / "vwap_shadow"
    shadow.mkdir(parents=True)
    better = equity(0.0005, 11).pct_change().fillna(0.0) + 0.003  # the champion's days, 30 bps better
    (100_000 * (1 + better).cumprod()).rename("equity").rename_axis("session").to_frame().to_csv(
        shadow / "equity.csv"
    )
    fills = [{"timestamp": f"{d}T{t}-05:00", "side": side, "reason": "strategy"} for d in SESSIONS[1:9]
             for t, side in (("09:31:00", "buy"), ("15:59:00", "sell"))]  # fmt: skip
    pd.DataFrame(fills).to_csv(shadow / "fills.csv", index=False)
    # the model shadow and its version
    models = tmp_path / "models" / "m-1"
    models.mkdir(parents=True)
    (models / "config.json").write_text(json.dumps({"name": "m", "feature_set": "x.yaml", "label": "1d"}))
    pd.DataFrame({"1.0": np.zeros(30)}, index=pd.Index(SESSIONS[:30], name="session")).to_csv(
        models / "daily_returns.csv"
    )
    return ChampionDesk(system, registry, models_dir=tmp_path / "models")


def test_research_run_references(desk: ChampionDesk) -> None:
    run_id, returns = desk.research_run("vwap")
    assert run_id == "r-vwap"
    assert len(returns) == 39
    nope_id, nope = desk.research_run("nope")
    assert (nope_id, nope.empty) == ("", True)
    desk.registry.record_run(record(run_id="r-bare", name="bare", kind="backtest"))
    rid, empty = desk.research_run("bare")
    assert (rid, empty.empty) == ("r-bare", True)
    # the research agent can't move the champion's demotion floor with a run of its own
    desk.registry.record_run(record(run_id="r-agent", name="vwap", kind="backtest", author="agent"))
    assert desk.research_run("vwap")[0] == "r-vwap"


def test_a_long_hold_is_never_a_yardstick(desk: ChampionDesk, tmp_path: Path) -> None:
    run = load_run_config(tmp_path / "champ.yaml")
    costs, limits = {"multiplier": 1.0}, {"max_holding_days": 5}
    plain = {"run": run.model_dump(mode="json"), "costs": costs, "portfolio": limits}
    long = {**plain, "run": {**plain["run"], "long_hold": {"max_holding_days": 60}}}
    desk.registry.record_run(
        record(
            run_id="r-long",
            name="champ",
            kind="backtest",
            config=long,
            created_at="2027-01-01T00:00:00+00:00",
        )
    )
    assert desk.research_run("champ")[0] == "r-champ"  # the newest one that may be traded
    assert _unlike(plain, run) is None
    assert _unlike(long, run) == "it has a long_hold, which is never traded"
    desk.cfg = desk.cfg.model_copy(update={"demotion_runs": {"champ": "r-long"}})
    used, _, note = desk.demotion_reference(run)
    assert used == "r-champ"
    assert "r-long can't be used" in note


def test_a_paid_fraction_of_a_share_is_no_trade(desk: ChampionDesk) -> None:
    before = desk.shadow_track(desk.paper.shadows[0])
    path = desk.paper.state_dir / "shadows" / "vwap_shadow" / "fills.csv"
    fills = pd.read_csv(path)
    more = [{"timestamp": f"{SESSIONS[12]}T09:31:00-05:00", "side": "sell", "reason": reason}
            for reason in ("cash_in_lieu", "forced_holding_limit")]  # fmt: skip
    pd.concat([fills, pd.DataFrame(more[:1])]).to_csv(path, index=False)
    assert desk.shadow_track(desk.paper.shadows[0]).sold == before.sold
    pd.concat([fills, pd.DataFrame(more)]).to_csv(path, index=False)
    after = desk.shadow_track(desk.paper.shadows[0])
    assert (after.trades, after.sold) == (before.trades + 1, (*before.sold, SESSIONS[12]))


def test_tracks(desk: ChampionDesk, tmp_path: Path) -> None:
    shadow = desk.shadow_track(desk.paper.shadows[0])
    assert (shadow.horizon, shadow.trades, shadow.sessions, shadow.run_id) == (INTRADAY, 8, 39, "r-vwap")
    assert shadow.sold == tuple(SESSIONS[1:9])
    assert shadow.clock_key == ""  # no research pass
    model = desk.model_track(desk.paper.model_shadows[0])
    assert (model.horizon, model.trades, model.sessions, model.model_version) == (SWING, 0, 0, "m-1")
    folder = desk.paper.state_dir / "models" / "ms"
    folder.mkdir(parents=True)
    pd.Series([0.01, 0.0], index=pd.Index(SESSIONS[:2], name="session"), name="return").to_csv(
        folder / "daily.csv"
    )
    (folder / "summary.json").write_text(json.dumps({"trades": 4}))
    model = desk.model_track(desk.paper.model_shadows[0])
    assert (model.trades, model.sessions) == (4, 2)
    champ = desk.champion_track("sleeve", tmp_path / "champ.yaml", equity(0.0, 5), SOLD)
    assert (champ.horizon, champ.trades, champ.run_id, champ.sessions) == (SWING, 12, "r-champ", 39)
    empty = ShadowConfig(
        name="empty", strategy_config=tmp_path / "vwap.yaml", feed=Feed.IEX, start=date(2027, 1, 4)
    )
    assert desk.shadow_track(empty).sessions == 0


def test_review_and_champion_config(desk: ChampionDesk, tmp_path: Path) -> None:
    default = tmp_path / "champ.yaml"
    assert desk.champion_config(default) == default
    ChampionState("other", tmp_path / "vwap.yaml", date(2027, 1, 4)).save(desk.cfg.state_file)
    assert desk.champion_config(default) == tmp_path / "vwap.yaml"
    champ = desk.champion_track("sleeve", default, equity(0.0005, 11), SOLD)  # just like its backtest
    review = desk.review(champ)
    assert [v.name for v in review.challengers] == ["vwap_shadow", "ms"]
    assert not review.demote
    assert review.lines()[0].startswith("champion sleeve: ok")


def give_pass(desk: ChampionDesk, tmp_path: Path) -> str:
    """A made-up research pass of the vwap shadow's config, with the files of its run."""
    passing(desk.registry, "vwap_pass", config_hash(load_run_config(tmp_path / "vwap.yaml")), "r-pass-01")
    folder = desk.system.research.runs_dir / "r-pass-01"
    folder.mkdir(parents=True)
    pd.DataFrame({"strategy": equity(0.003, 11).reset_index(drop=True)}).to_parquet(
        folder / "daily_equity.parquet"
    )
    return "r-pass-01"


def sleeve(desk: ChampionDesk, tmp_path: Path) -> Track:
    return desk.champion_track("sleeve", tmp_path / "champ.yaml", equity(0.0005, 11), SOLD)


def test_a_good_record_without_a_research_pass_is_never_judged(desk: ChampionDesk, tmp_path: Path) -> None:
    desk.start_clocks(BEFORE)
    assert desk.registry.clock("vwap_shadow") is None
    review = desk.review(sleeve(desk, tmp_path), judge=True)
    assert (review.looks, review.winner) == ([], None)
    assert ["no research pass" in v.reasons[0] for v in review.challengers] == [True, True]


def test_one_look_on_the_fixed_sessions(desk: ChampionDesk, tmp_path: Path) -> None:
    give_pass(desk, tmp_path)
    champ = sleeve(desk, tmp_path)
    assert "starts with the next" in desk.review(champ, judge=True).challengers[0].reasons[0]
    desk.start_clocks(BEFORE)
    shown = desk.review(champ)  # a page or the digest: 39 sessions are there, but only the evening job judges
    assert (shown.looks, shown.challengers[0].label) == ([], "due")
    review = desk.review(champ, judge=True)
    ((seen, verdict),) = review.looks
    assert verdict.ok, verdict.reasons
    assert review.winner is seen
    assert (seen.sessions, seen.run_id) == (LOOK, "r-pass-01")
    assert list(seen.forward.index) == SESSIONS[1 : LOOK + 1]
    assert review.lines()[1] == "  challenger vwap_shadow: PASS"
    desk.registry.record_look("vwap_shadow", seen.clock_key, SESSIONS[LOOK], False, "too weak")
    desk.start_clocks(date(2027, 3, 1))  # the config is the same: no new clock
    after = desk.review(champ, judge=True)
    assert (after.looks, after.challengers[0].label) == ([], "failed")


def test_a_late_look_does_not_see_later_sessions(desk: ChampionDesk, tmp_path: Path) -> None:
    """The runner was down on the day: whatever happened since changes nothing."""
    give_pass(desk, tmp_path)
    desk.start_clocks(BEFORE)
    champ = sleeve(desk, tmp_path)
    path = desk.paper.state_dir / "shadows" / "vwap_shadow" / "equity.csv"
    eq = pd.read_csv(path)
    eq.iloc[: LOOK + 1].to_csv(path, index=False)
    on_time = desk.review(champ, judge=True).looks[0][1]
    crash = eq.assign(equity=[e * (0.2 if i > LOOK else 1) for i, e in enumerate(eq["equity"])])
    crash.to_csv(path, index=False)
    late = desk.review(champ, judge=True).looks[0][1]
    assert late == on_time
    eq.iloc[:LOOK].to_csv(path, index=False)  # one session short
    assert desk.review(champ, judge=True).looks == []


def test_one_broken_shadow_does_not_stop_the_clocks_of_the_others(desk: ChampionDesk, tmp_path: Path) -> None:
    give_pass(desk, tmp_path)
    broken = desk.paper.shadows[0].model_copy(
        update={"name": "broken", "strategy_config": tmp_path / "missing.yaml"}
    )
    desk.paper = desk.paper.model_copy(update={"shadows": [broken, *desk.paper.shadows]})
    desk.start_clocks(BEFORE)
    assert desk.registry.clock("vwap_shadow") is not None
    assert desk.registry.clock("broken") is None


def test_two_shadows_of_one_config_get_one_look(desk: ChampionDesk, tmp_path: Path) -> None:
    """The same rules on another feed: both clocks run, but only one is ever judged."""
    give_pass(desk, tmp_path)
    first = desk.paper.shadows[0]
    twin = first.model_copy(update={"name": "twin", "feed": Feed.SIP})
    shutil.copytree(
        desk.paper.state_dir / "shadows" / "vwap_shadow", desk.paper.state_dir / "shadows" / "twin"
    )
    desk.paper = desk.paper.model_copy(update={"shadows": [first, twin]})
    desk.start_clocks(BEFORE)
    champ = sleeve(desk, tmp_path)
    assert [v.label for v in desk.review(champ).challengers[:2]] == ["due", "due"]
    looks = desk.review(champ, judge=True).looks
    assert [t.name for t, _ in looks] == ["vwap_shadow"]
    desk.registry.record_look("vwap_shadow", looks[0][0].clock_key, SESSIONS[LOOK], False, "too weak")
    after = desk.review(champ, judge=True)
    assert (after.looks, [v.label for v in after.challengers[:2]]) == ([], ["failed", "failed"])
    assert "judged as vwap_shadow" in after.challengers[1].reasons[0]
    key = "|".join((looks[0][0].clock_key.split("|")[0], "sip", first.start.isoformat(), "r-pass-01"))
    with pytest.raises(ValueError, match="judged once"):
        desk.registry.record_look("twin", key, SESSIONS[LOOK], True, "")


def test_a_changed_config_or_shadow_restarts_the_clock(desk: ChampionDesk, tmp_path: Path) -> None:
    give_pass(desk, tmp_path)
    desk.start_clocks(BEFORE)
    champ = sleeve(desk, tmp_path)
    assert desk.review(champ).challengers[0].label == "due"
    shadow = desk.paper.shadows[0]
    desk.paper = desk.paper.model_copy(
        update={"shadows": [shadow.model_copy(update={"start": date(2026, 1, 5)})]}
    )
    desk.start_clocks(date(2027, 2, 10))  # a start in the past gains nothing
    clock = desk.registry.clock("vwap_shadow")
    assert clock is not None
    assert clock.since == "2027-02-10"
    assert "of 30 sessions since 2027-02-10" in desk.review(champ, judge=True).challengers[0].reasons[0]
    strategy(tmp_path, "vwap", "1Day")  # other rules under the same name: the research pass isn't theirs
    assert "no research pass" in desk.review(champ, judge=True).challengers[0].reasons[0]


def champion_sleeve(tmp_path: Path) -> SleeveConfig:
    return SleeveConfig.model_validate(
        {"name": "xs_reversal_long", "strategy_config": tmp_path / "champ.yaml", "feed": "sip",
         "start": "2027-01-04", "order_type": "marketable_limit"}
    )  # fmt: skip


def test_a_changed_purchase_rule_restarts_the_clock(desk: ChampionDesk, tmp_path: Path) -> None:
    """The replay recounts its whole past by the new rule, the champion's account did not trade by it."""
    give_pass(desk, tmp_path)
    old = desk.shadow_track(desk.paper.shadows[0]).clock_key
    champion = champion_sleeve(tmp_path)
    desk.paper = desk.paper.model_copy(update={"sleeves": [champion]})
    assert desk.shadow_track(desk.paper.shadows[0]).clock_key == old  # off: the clocks run on
    desk.start_clocks(BEFORE)
    desk.cfg = desk.cfg.model_copy(update={"same_purchase_rule": True})
    assert desk.shadow_track(desk.paper.shadows[0]).clock_key == f"{old}|sales_still_count"
    waits = champion.model_copy(update={"buy_after_sells": BuyAfterSells()})
    desk.paper = desk.paper.model_copy(update={"sleeves": [waits]})
    track = desk.shadow_track(desk.paper.shadows[0])
    assert track.clock_key == f"{old}|buy_after_sells"
    assert "starts with the next" in desk.progress(track).reasons[0]
    assert "restarted" not in desk.progress(track).line()
    desk.start_clocks(date(2027, 2, 10))
    clock = desk.registry.clock("vwap_shadow")
    assert clock is not None
    assert clock.since == "2027-02-10"
    assert desk.progress(track).reasons[1] == "clock restarted 1x"  # each one gives it a fresh year


def backtest_run(
    desk: ChampionDesk, run_id: str, mean: float, second: int, *, days: int = 253,
    run: dict[str, object] | None = None, costs: float = 1.0, portfolio: dict[str, object] | None = None,
    **kw: object,
) -> None:  # fmt: skip
    """A backtest of the champion's config with `days` equities, unless told otherwise."""
    [champ] = desk.system.research.runs_dir.parent.glob("champ.yaml")
    stored = load_run_config(champ).model_dump(mode="json") | (run or {})
    config = {"run": stored, "costs": {"multiplier": costs}, "portfolio": portfolio or {}}
    fields = {"name": "champ", "created_at": f"2026-12-16T00:00:{second:02}+00:00", "config": config, **kw}
    desk.registry.record_run(record(run_id, **fields))  # type: ignore[arg-type]
    folder = desk.system.research.runs_dir / run_id
    folder.mkdir(parents=True)
    r = np.random.default_rng(second).normal(mean, 0.01, days)
    pd.DataFrame({"strategy": 100_000 * np.cumprod(1 + r)}).to_parquet(folder / "daily_equity.parquet")


def pin(desk: ChampionDesk, run_id: str, config: str = "champ") -> None:
    desk.cfg = desk.cfg.model_copy(update={"demotion_runs": {config: run_id}})


def test_a_reference_below_the_cost_rules_cannot_be_pinned(desk: ChampionDesk, tmp_path: Path) -> None:
    backtest_run(desk, "r-newest", 0.001, 2)
    backtest_run(desk, "r-cheap", 0.001, 1, run={"costs": {"half_spread_bps": 0.5}})
    pin(desk, "r-cheap")
    champ = sleeve(desk, tmp_path)
    assert champ.run_id == "r-newest"
    assert "can't be used (costs below the rules: half_spread_bps 0.5 below 4)" in champ.note


def test_the_newest_run_is_no_reference_if_it_paid_too_little(desk: ChampionDesk, tmp_path: Path) -> None:
    backtest_run(desk, "r-honest", 0.001, 2)
    backtest_run(desk, "r-cheap", 0.02, 3, run={"costs": {"half_spread_bps": 0.5}})  # newer, nothing pinned
    assert sleeve(desk, tmp_path).run_id == "r-honest"


def test_a_pinned_demotion_reference(desk: ChampionDesk, tmp_path: Path) -> None:
    backtest_run(desk, "r-pinned", 0.001, 1, name="champ_other_rule")  # an explicit choice: any name
    pin(desk, "r-pinned")
    review = desk.review(sleeve(desk, tmp_path))
    assert review.note == "demotion reference: pinned run r-pinned (champ_other_rule)"
    backtest_run(desk, "r-newer", 0.02, 2)  # without the pin this would be the new reference
    champ = sleeve(desk, tmp_path)
    assert champ.run_id == "r-pinned"
    assert len(champ.backtest) == 252  # just enough
    review = desk.review(champ)
    assert review.note.endswith("WARNING: newer run r-newer (champ) is not used")
    assert f"  {review.note}" in review.lines()
    paper = desk.system.paper.model_copy(update={"promotion": desk.cfg})
    daily = DailyReview(desk.system.model_copy(update={"paper": paper}), registry=desk.registry)
    run = load_run_config(tmp_path / "champ.yaml")
    assert daily._backtest(run).mean() == pytest.approx(champ.backtest.mean())  # the same reference


def test_a_pin_for_another_config_is_pointed_out(desk: ChampionDesk, tmp_path: Path) -> None:
    """A typo in the name would otherwise leave the newest run in use without a word."""
    assert sleeve(desk, tmp_path).note == ""  # no pins: nothing to say
    backtest_run(desk, "r-pinned", 0.001, 1, name="other")
    pin(desk, "r-pinned", "chmap")
    champ = sleeve(desk, tmp_path)
    assert champ.run_id == "r-champ"
    assert champ.note == (
        "WARNING: demotion_runs has no entry for champ (only chmap); judged by the newest run: r-champ"
    )


@pytest.mark.parametrize(
    ("change", "why"),
    [
        (None, "not a research backtest made by a person"),
        ({"author": "agent"}, "not a research backtest made by a person"),
        ({"holdout": True}, "not a research backtest made by a person"),
        ({"kind": "walk_forward"}, "not a research backtest made by a person"),
        ({"run": {"strategy": "rsi2"}}, "another strategy"),
        ({"run": {"params": {"weight": 0.4}}}, "another params"),
        ({"run": {"symbols": "QQQ"}}, "another symbols"),
        ({"run": {"timeframe": "1Min"}}, "another timeframe"),
        ({"costs": 2.0}, "2x costs"),
        ({"costs": 0.5}, "0.5x costs"),
        ({"config": {}}, "its config can't be read"),
        ({"days": 252}, "251 daily returns, at least 252 are needed"),
        ({"days": 0}, "0 daily returns"),
    ],
)
def test_an_unusable_pin_never_loosens_the_floor(
    desk: ChampionDesk, tmp_path: Path, change: dict[str, Any] | None, why: str
) -> None:
    """It falls back to the newest run, as without a pin, and says so: no reference would mean no floor."""
    if change is not None:
        backtest_run(desk, "r-pinned", -0.05, 1, **{"name": "other", **change})
    pin(desk, "r-pinned")
    champ = sleeve(desk, tmp_path)
    assert (champ.run_id, len(champ.backtest)) == ("r-champ", 39)
    assert "WARNING: the pinned demotion reference r-pinned can't be used" in champ.note
    assert why in champ.note
    assert "judged by the newest run: r-champ" in champ.note
    shutil.rmtree(desk.system.research.runs_dir / "r-champ")
    assert sleeve(desk, tmp_path).note.endswith("none with results, so no floor")


def test_a_pin_with_another_purchase_rule_warns(desk: ChampionDesk, tmp_path: Path) -> None:
    champion = champion_sleeve(tmp_path)
    desk.paper = desk.paper.model_copy(update={"sleeves": [champion]})
    backtest_run(desk, "r-default", 0.001, 1)
    backtest_run(desk, "r-net", 0.001, 2, portfolio={"net_pending_sells": True})
    warning = "WARNING: it was made with another purchase rule than the sleeve's (sales_still_count)"
    pin(desk, "r-default")
    assert warning in sleeve(desk, tmp_path).note
    pin(desk, "r-net")
    assert warning in sleeve(desk, tmp_path).note
    waits = champion.model_copy(update={"buy_after_sells": BuyAfterSells()})
    desk.paper = desk.paper.model_copy(update={"sleeves": [waits]})
    champ = sleeve(desk, tmp_path)
    assert (champ.run_id, champ.note) == ("r-net", "demotion reference: pinned run r-net (champ)")


def test_a_challenger_that_cannot_run_in_the_sleeve_keeps_its_look(
    desk: ChampionDesk, tmp_path: Path
) -> None:
    give_pass(desk, tmp_path)
    desk.start_clocks(BEFORE)
    champion = champion_sleeve(tmp_path)
    waits = champion.model_copy(update={"buy_after_sells": BuyAfterSells()})  # not for minute bars
    desk.paper = desk.paper.model_copy(update={"sleeves": [waits]})
    review = desk.review(sleeve(desk, tmp_path), judge=True)
    assert (review.looks, review.winner, review.challengers[0].label) == ([], None, "not yet")
    assert "can't run in the champion's sleeve" in review.challengers[0].line()
    assert "daily sleeves only" in review.challengers[0].line()
    desk.paper = desk.paper.model_copy(update={"sleeves": [champion]})  # it fits: the look was not used up
    assert len(desk.review(sleeve(desk, tmp_path), judge=True).looks) == 1


def test_nobody_is_judged_on_the_evening_of_a_demotion(desk: ChampionDesk, tmp_path: Path) -> None:
    give_pass(desk, tmp_path)
    desk.start_clocks(BEFORE)
    crash = pd.Series(np.linspace(100_000, 60_000, 40), index=SESSIONS)
    review = desk.review(desk.champion_track("sleeve", tmp_path / "champ.yaml", crash, SOLD), judge=True)
    assert review.demote
    assert (review.looks, review.challengers[0].label) == ([], "due")


def test_a_broken_challenger_does_not_stop_the_demotion(desk: ChampionDesk, tmp_path: Path) -> None:
    (desk.paper.state_dir / "shadows" / "vwap_shadow" / "fills.csv").write_text("side\nsell\n")
    crash = pd.Series(np.linspace(100_000, 60_000, 40), index=SESSIONS)
    review = desk.review(desk.champion_track("sleeve", tmp_path / "champ.yaml", crash, SOLD), judge=True)
    assert review.demote
    assert review.challengers[0].reasons == ["can't be read: KeyError"]


def test_challengers_meet_the_whole_account_after_a_change_of_champion(
    desk: ChampionDesk, tmp_path: Path
) -> None:
    ChampionState("other", tmp_path / "champ.yaml", date.fromisoformat(SESSIONS[35])).save(
        desk.cfg.state_file
    )
    champ = sleeve(desk, tmp_path)
    assert champ.sessions == 4  # its own record, for the demotion
    assert champ.account is not None
    assert len(champ.account) == 39


def test_a_new_champion_starts_with_a_clean_record(desk: ChampionDesk, tmp_path: Path) -> None:
    """Its predecessor lost 20% and sold twice; judged on that it would be demoted as well."""
    config = strategy(tmp_path, "fresh")
    record = pd.Series({"2027-01-04": 100.0, "2027-01-05": 80.0, "2027-01-06": 80.0, "2027-01-07": 84.0})
    sold = [date(2027, 1, 4), date(2027, 1, 5), date(2027, 1, 7)]
    before = desk.champion_track("xs", config, record, sold)
    assert (before.sessions, before.trades) == (3, 3)
    ChampionState("fresh", config, date(2027, 1, 5)).save(desk.cfg.state_file)
    after = desk.champion_track("xs", config, record, sold)
    assert after.forward.to_dict() == pytest.approx({"2027-01-06": 0.0, "2027-01-07": 0.05})
    assert after.trades == 1


@pytest.mark.parametrize(
    ("label", "intraday"), [("30m", True), ("15m30m", True), ("close", True), ("1d", False)]
)
def test_intraday_labels(label: str, intraday: bool) -> None:
    assert is_intraday_label(label) is intraday


def test_the_champion_answers_for_a_split_only_as_confirmed(desk: ChampionDesk, tmp_path: Path) -> None:
    """A false loss of 20% in session 20: on hold until confirmed, then left out; the look waits meanwhile."""
    give_pass(desk, tmp_path)
    desk.start_clocks(BEFORE)
    folder, config = desk.paper.state_dir / "sleeve", tmp_path / "champ.yaml"
    folder.mkdir(parents=True)
    real = equity(0.0005, 11)
    amount = 0.2 * real.iloc[20]
    shown = pd.Series([e * (0.8 if i >= 20 else 1) for i, e in enumerate(real)], index=real.index)
    assert not desk.review(desk.champion_track("sleeve", config, shown, SOLD)).champion.ok

    split = MissedSplit("AAA", SESSIONS[20], 10.0, 10.0, amount, amount)
    write_split(folder, split, datetime(2027, 2, 1, tzinfo=UTC))
    track = desk.champion_track("sleeve", config, shown, SOLD)
    review = desk.review(track, judge=True)
    assert review.champion.ok
    assert "unconfirmed" in review.champion.reasons[0]
    assert review.looks == []
    assert "HOLD, no challenger is judged" in review.lines()[1]

    write_split(folder, confirm(split, None, "seen"), datetime(2027, 2, 1, tzinfo=UTC))
    track = desk.champion_track("sleeve", config, shown, SOLD)
    review = desk.review(track, judge=True)
    assert (review.champion.ok, review.champion.reasons, len(review.looks)) == (True, [], 1)
    assert "confirmed: seen" in review.lines()[1]
    true = desk.champion_track("other", config, real, SOLD)
    assert track.account is not None
    assert true.account is not None
    pd.testing.assert_series_equal(track.account, true.account)
    ChampionState("sleeve", config, date.fromisoformat(SESSIONS[25])).save(desk.cfg.state_file)
    later = desk.champion_track("sleeve", config, shown, SOLD)  # it took over after the split
    pd.testing.assert_series_equal(
        later.forward, desk.champion_track("other", config, real, SOLD).forward, check_exact=False
    )
