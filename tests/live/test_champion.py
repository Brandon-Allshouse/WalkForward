"""The champion desk: forward records, backtest references, the evening review."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

from tests.research.test_registry import run as record
from walkforward.config import ModelShadowConfig, ShadowConfig, SystemConfig, load_system_config
from walkforward.data.bars import Feed
from walkforward.live.champion import ChampionDesk, is_intraday_label
from walkforward.live.promotion import INTRADAY, SWING, ChampionState
from walkforward.research.registry import Registry

REPO = Path(__file__).resolve().parents[2]
SESSIONS = [d.isoformat() for d in pd.bdate_range("2027-01-04", periods=40).date]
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
                    "min_weeks_intraday": 4,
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
    pd.DataFrame({"side": ["buy", "sell"] * 8}).to_csv(shadow / "fills.csv", index=False)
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


def test_tracks(desk: ChampionDesk, tmp_path: Path) -> None:
    shadow = desk.shadow_track(desk.paper.shadows[0])
    assert (shadow.horizon, shadow.trades, shadow.sessions, shadow.run_id) == (INTRADAY, 8, 39, "r-vwap")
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
    assert review.winner is not None
    assert review.winner.name == "vwap_shadow"
    assert review.eligible_models == []
    assert not review.demote
    assert review.lines()[0].startswith("champion sleeve: ok")
    assert review.lines()[1] == "  challenger vwap_shadow: PASS"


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
