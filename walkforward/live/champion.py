"""The champion desk: builds each contender's forward record and backtest reference, and reviews them
against the §8.3 gates (`promotion.py` holds the statistics): the champion every evening, a challenger once,
when its clock in the registry reaches its fixed session. Paper only.

Forward records:
- the champion: its sleeve's end-of-session paper equity (`<sleeve>/equity.jsonl`), trades = sell fills, both
  only since it became champion: it doesn't answer for its predecessor's losses, or live off its gains.
  Challengers are compared with the whole account, so a change of champion doesn't shorten the comparison;
- strategy shadows: the nightly replay's equity and fills (`shadows/<name>/`);
- model shadows: the forward simulation's daily returns and trade count (`models/<name>/`).
Backtest references: the newest research backtest of the same config name in the registry (its
`daily_equity.parquet`), for a challenger with a research pass the run that passed, or for a model version
its walk-forward `daily_returns.csv` at 1x costs.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date
from functools import partial
from pathlib import Path

import pandas as pd

from walkforward.config import (
    ModelShadowConfig,
    RunConfig,
    ShadowConfig,
    SystemConfig,
    config_hash,
    load_run_config,
)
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
    progress,
    returns_from_equity,
    window,
)
from walkforward.models.registry import ModelConfig, resolve_version
from walkforward.research.registry import Registry, clock_config

log = logging.getLogger(__name__)


def is_intraday_label(label: str) -> bool:
    return all(part in INTRADAY_HORIZONS for part in BLENDED_LABELS.get(label, (label,)))


def horizon_of(run: RunConfig) -> str:
    return SWING if run.timeframe is Timeframe.DAY1 else INTRADAY


@dataclass
class Review:
    champion: Verdict
    challengers: list[Verdict] = field(default_factory=list)
    looks: list[tuple[Track, Verdict]] = field(default_factory=list)  # judged tonight; to be recorded
    winner: Track | None = None  # the best strategy challenger that passed its look tonight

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
        """Newest research backtest of the config `name`: run ID and daily returns (empty if none). The
        research agent's runs don't count: this is what the champion's demotion is judged against."""
        runs = self.registry.runs()
        if runs.empty:
            return "", pd.Series(dtype=float)
        mine = runs[(runs["name"] == name) & (runs["kind"] == "backtest") & ~runs["holdout"].astype(bool)]
        mine = mine[mine["author"] != "agent"]
        if mine.empty:
            return "", pd.Series(dtype=float)
        run_id = str(mine.sort_values("created_at")["run_id"].iloc[-1])
        return run_id, self._run_returns(run_id)

    def _run_returns(self, run_id: str) -> pd.Series:
        path = self.system.research.runs_dir / run_id / "daily_equity.parquet"
        if not path.exists():
            return pd.Series(dtype=float)
        return returns_from_equity(pd.read_parquet(path)["strategy"])

    # ---------------------------------------------------------------- tracks
    def champion_track(self, name: str, config: Path, equity: pd.Series, sold: Iterable[date]) -> Track:
        """`equity` by session (ISO dates), `sold` the New York date of every sell fill."""
        run = load_run_config(config)
        state, sold, account = self.state(), list(sold), returns_from_equity(equity)
        if state is not None:  # it took over after that session's close: its equity is the starting point
            equity = equity[[str(s) >= state.since.isoformat() for s in equity.index]]
            sold = [d for d in sold if d > state.since]
        run_id, backtest = self.research_run(run.name)
        return Track(
            name, horizon_of(run), returns_from_equity(equity), len(sold), backtest, config, None, run_id,
            account=account,
        )  # fmt: skip

    def shadow_track(self, shadow: ShadowConfig) -> Track:
        run = load_run_config(shadow.strategy_config)
        folder = self.paper.state_dir / "shadows" / shadow.name
        forward, sold = pd.Series(dtype=float), tuple[str, ...]()
        if (folder / "equity.csv").exists():
            eq = pd.read_csv(folder / "equity.csv", index_col="session")["equity"]
            forward = returns_from_equity(eq)
        if (folder / "fills.csv").exists():
            fills = pd.read_csv(folder / "fills.csv")
            if len(fills):
                sells = fills[fills["side"].astype(str).str.lower() == "sell"]
                at = pd.to_datetime(sells["timestamp"], utc=True, format="ISO8601")
                sold = tuple(at.dt.tz_convert("America/New_York").dt.strftime("%Y-%m-%d"))
        key, digest = "", config_hash(run)
        passed = self.registry.research_pass(digest)
        if passed is None:
            run_id, backtest = self.research_run(run.name)
        else:
            run_id, backtest = passed, self._run_returns(passed)
            key = "|".join((digest, shadow.feed.value, shadow.start.isoformat(), passed))
        return Track(
            shadow.name, horizon_of(run), forward, len(sold), backtest, shadow.strategy_config, None, run_id,
            clock_key=key, sold=sold,
        )  # fmt: skip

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
    def start_clocks(self, today: date) -> None:
        """Start the forward year of every challenger with a new research pass, config or shadow setting.
        Only sessions after today count, so a start date in the past or a config chosen after the fact gains
        nothing. For the evening job only; pages and digests just read."""
        for shadow in self.paper.shadows:
            try:
                track = self.shadow_track(shadow)
            except Exception:  # its own broken files; `review` names it, the others' clocks must run
                log.exception("challenger %s", shadow.name)
                continue
            if track.clock_key:
                self.registry.start_clock(track.name, track.clock_key, track.run_id, today)

    def review(self, champion: Track, *, judge: bool = False) -> Review:
        """The champion's verdict and each challenger's progress. With `judge` (the evening job), a challenger
        whose fixed session has come is judged, and the caller must record the look."""
        out = Review(judge_champion(champion, self.cfg))
        judge = judge and not out.demote  # the look waits for the next review, on the same fixed sessions
        tracks: list[tuple[str, Callable[[], Track]]] = [
            *((s.name, partial(self.shadow_track, s)) for s in self.paper.shadows),
            *((m.name, partial(self.model_track, m)) for m in self.paper.model_shadows),
        ]
        for name, load in tracks:
            try:
                track = load()
                verdict = self.progress(track)
                clock = self.registry.clock(name)
                twin = clock_config(track.clock_key) in {clock_config(t.clock_key) for t, _ in out.looks}
                if judge and clock is not None and verdict.status == "due" and not twin:
                    seen = window(track, clock, self.cfg.look_sessions)
                    verdict = judge_challenger(seen, champion, self.cfg)
                    out.looks.append((seen, verdict))
            except Exception as exc:  # one challenger's broken files must not stop the champion's demotion
                log.exception("challenger %s", name)
                verdict = Verdict(name, False, [f"can't be read: {type(exc).__name__}"], {}, status="not yet")
            out.challengers.append(verdict)
        winner = best([v for _, v in out.looks])
        out.winner = next((t for t, v in out.looks if v is winner), None)
        return out

    def progress(self, track: Track) -> Verdict:
        """How far a challenger is, compared with nothing. Models have no studies, so no clock."""
        clock = self.registry.clock(track.name) if track.clock_key else None
        look = self.registry.judged(track.clock_key) if track.clock_key else None
        verdict = progress(track, clock, self.cfg)
        if look is None or (clock is not None and clock.key == track.clock_key and clock.judged_at):
            return verdict
        reason = f"its strategy config was judged as {look.name} on {look.look_session}: no second look"
        return Verdict(
            track.name, False, [reason], verdict.metrics, status="passed" if look.passed else "failed"
        )
