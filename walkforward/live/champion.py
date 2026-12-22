"""The champion desk: builds each contender's forward record and backtest reference, and reviews them
against the §8.3 gates every evening (`promotion.py` holds the statistics). Paper only.

Forward records:
- the champion: its sleeve's end-of-session paper equity (`<sleeve>/equity.jsonl`), trades = sell fills, both
  only since it became champion: it doesn't answer for its predecessor's losses, or live off its gains;
- strategy shadows: the nightly replay's equity and fills (`shadows/<name>/`);
- model shadows: the forward simulation's daily returns and trade count (`models/<name>/`).
Backtest references: the newest research backtest of the same config name in the registry (its
`daily_equity.parquet`), or for a model version its walk-forward `daily_returns.csv` at 1x costs.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import pandas as pd

from walkforward.config import ModelShadowConfig, RunConfig, ShadowConfig, SystemConfig, load_run_config
from walkforward.data.bars import Timeframe
from walkforward.labels.forward_returns import BLENDED_LABELS, INTRADAY_HORIZONS
from walkforward.live.promotion import (
    INTRADAY,
    SWING,
    ChampionState,
    Track,
    Verdict,
    best,
    judge_challenger,
    judge_champion,
    returns_from_equity,
)
from walkforward.models.registry import ModelConfig, resolve_version
from walkforward.research.registry import Registry


def is_intraday_label(label: str) -> bool:
    return all(part in INTRADAY_HORIZONS for part in BLENDED_LABELS.get(label, (label,)))


def horizon_of(run: RunConfig) -> str:
    return SWING if run.timeframe is Timeframe.DAY1 else INTRADAY


@dataclass
class Review:
    champion: Verdict
    challengers: list[Verdict] = field(default_factory=list)
    winner: Track | None = None  # a strategy challenger that passed every gate
    eligible_models: list[str] = field(
        default_factory=list
    )  # passing model challengers (no model sleeve yet)

    @property
    def demote(self) -> bool:
        return not self.champion.ok

    def lines(self) -> list[str]:
        out = [f"champion {self.champion.line()}"]
        out += [f"  challenger {v.line()}" for v in self.challengers]
        return out


class ChampionDesk:
    def __init__(
        self, system: SystemConfig, registry: Registry, *, models_dir: Path = Path("experiments/models")
    ):
        self.system = system
        self.paper = system.paper
        self.cfg = system.paper.promotion
        self.registry = registry
        self.models_dir = models_dir

    # ---------------------------------------------------------------- state
    def state(self) -> ChampionState | None:
        return ChampionState.load(self.cfg.state_file)

    def champion_config(self, default: Path) -> Path:
        """The champion sleeve's strategy config: the state file's, else the sleeve's own."""
        state = self.state()
        return default if state is None else state.strategy_config

    # ---------------------------------------------------------------- references
    def research_run(self, name: str) -> tuple[str, pd.Series]:
        """Newest research backtest of the config `name`: run ID and daily returns (empty if none)."""
        runs = self.registry.runs()
        if runs.empty:
            return "", pd.Series(dtype=float)
        mine = runs[(runs["name"] == name) & (runs["kind"] == "backtest") & ~runs["holdout"].astype(bool)]
        if mine.empty:
            return "", pd.Series(dtype=float)
        run_id = str(mine.sort_values("created_at")["run_id"].iloc[-1])
        path = self.system.research.runs_dir / run_id / "daily_equity.parquet"
        if not path.exists():
            return run_id, pd.Series(dtype=float)
        return run_id, returns_from_equity(pd.read_parquet(path)["strategy"])

    # ---------------------------------------------------------------- tracks
    def champion_track(self, name: str, config: Path, equity: pd.Series, sold: Iterable[date]) -> Track:
        """`equity` by session (ISO dates), `sold` the New York date of every sell fill."""
        run = load_run_config(config)
        state, sold = self.state(), list(sold)
        if state is not None:  # it took over after that session's close: its equity is the starting point
            equity = equity[[str(s) >= state.since.isoformat() for s in equity.index]]
            sold = [d for d in sold if d > state.since]
        run_id, backtest = self.research_run(run.name)
        return Track(
            name, horizon_of(run), returns_from_equity(equity), len(sold), backtest, config, None, run_id
        )

    def shadow_track(self, shadow: ShadowConfig) -> Track:
        run = load_run_config(shadow.strategy_config)
        folder = self.paper.state_dir / "shadows" / shadow.name
        forward, trades = pd.Series(dtype=float), 0
        if (folder / "equity.csv").exists():
            eq = pd.read_csv(folder / "equity.csv", index_col="session")["equity"]
            forward = returns_from_equity(eq)
        if (folder / "fills.csv").exists():
            fills = pd.read_csv(folder / "fills.csv")
            trades = int((fills["side"].astype(str).str.lower() == "sell").sum()) if "side" in fills else 0
        run_id, backtest = self.research_run(run.name)
        return Track(
            shadow.name, horizon_of(run), forward, trades, backtest, shadow.strategy_config, None, run_id
        )

    def model_track(self, m: ModelShadowConfig) -> Track:
        folder = self.paper.state_dir / "models" / m.name
        forward, trades = pd.Series(dtype=float), 0
        if (folder / "daily.csv").exists():
            forward = pd.read_csv(folder / "daily.csv", index_col="session")["return"]
        if (folder / "summary.json").exists():
            trades = int(json.loads((folder / "summary.json").read_text(encoding="utf-8")).get("trades", 0))
        version = resolve_version(self.models_dir, m.model_version)
        model_dir = self.models_dir / version
        config = ModelConfig.model_validate_json((model_dir / "config.json").read_text(encoding="utf-8"))
        backtest = pd.read_csv(model_dir / "daily_returns.csv", index_col="session")["1.0"]
        horizon = INTRADAY if is_intraday_label(config.label) else SWING
        return Track(m.name, horizon, forward, trades, backtest, None, version, version)

    # ---------------------------------------------------------------- review
    def review(self, champion: Track) -> Review:
        out = Review(judge_champion(champion, self.cfg))
        tracks = [self.shadow_track(s) for s in self.paper.shadows]
        tracks += [self.model_track(m) for m in self.paper.model_shadows]
        by_name = {t.name: t for t in tracks}
        out.challengers = [judge_challenger(t, champion, self.cfg) for t in tracks]
        strategies = [v for v in out.challengers if by_name[v.name].strategy_config is not None]
        winner = best(strategies)
        out.winner = by_name[winner.name] if winner is not None else None
        out.eligible_models = [v.name for v in out.challengers if v.ok and by_name[v.name].model_version]
        return out
