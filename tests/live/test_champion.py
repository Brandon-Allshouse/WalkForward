"""The champion desk: forward records, backtest references, the evening review."""

from __future__ import annotations

import json
import shutil
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

from tests.research.test_registry import passing
from tests.research.test_registry import run as record
from walkforward.config import (
    ModelShadowConfig,
    ShadowConfig,
    SystemConfig,
    config_hash,
    load_run_config,
    load_system_config,
)
from walkforward.data.bars import Feed
from walkforward.live.champion import ChampionDesk, is_intraday_label
from walkforward.live.promotion import INTRADAY, SWING, ChampionState, Track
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
    fills = [{"timestamp": f"{d}T{t}-05:00", "side": side} for d in SESSIONS[1:9]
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
