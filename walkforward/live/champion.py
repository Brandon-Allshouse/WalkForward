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
its walk-forward `daily_returns.csv` at 1x costs. The champion's can be pinned to one run (`demotion_runs`).
"""

from __future__ import annotations

import json
import logging
import math
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date
from functools import partial
from pathlib import Path
from typing import Any

import pandas as pd

from walkforward.config import (
    RESEARCH_MAX_HOLDING_DAYS,
    ModelShadowConfig,
    RunConfig,
    ShadowConfig,
    SleeveConfig,
    SystemConfig,
    config_hash,
    load_run_config,
    stored_low_costs,
)
from walkforward.data.bars import Timeframe
from walkforward.engine.orders import ExitReason
from walkforward.labels.forward_returns import BLENDED_LABELS, INTRADAY_HORIZONS
from walkforward.live.ex_dates import inside, read_splits, returns_without
from walkforward.live.fits import misfit
from walkforward.live.promotion import (
    INTRADAY,
    MIN_REFERENCE_RETURNS,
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
from walkforward.research.registry import NOT_ALLOWED, Registry, clock_config

log = logging.getLogger(__name__)


def is_intraday_label(label: str) -> bool:
    return all(part in INTRADAY_HORIZONS for part in BLENDED_LABELS.get(label, (label,)))


def horizon_of(run: RunConfig) -> str:
    return SWING if run.timeframe is Timeframe.DAY1 else INTRADAY


def unfit_champion(sleeve: SleeveConfig, system: SystemConfig) -> tuple[str, bool] | None:
    """Why `sleeve` can't run the saved champion, and whether `cash_config` can stand in for it. None if it
    can, if none is saved, or if this isn't the champion's sleeve."""
    cfg = system.paper.promotion
    if sleeve.name != cfg.champion_sleeve or (state := ChampionState.load(cfg.state_file)) is None:
        return None
    why = misfit(sleeve, state.strategy_config, system)
    if why is None:
        return None
    return f"{state.strategy_config.as_posix()}: {why}", misfit(sleeve, cfg.cash_config, system) is None


def _unlike(stored: dict[str, Any], run: RunConfig) -> str | None:
    """Why a stored run's config can't stand for `run`: another strategy, or not at 1x costs."""
    theirs, costs = stored.get("run"), stored.get("costs")
    if not isinstance(theirs, dict) or not isinstance(costs, dict) or "multiplier" not in costs:
        return "its config can't be read"
    if theirs.get("long_hold") is not None:
        return "it has a long_hold, which is never traded"
    ours = run.model_dump(mode="json")
    for key in ("strategy", "params", "symbols", "timeframe", "feed"):
        if theirs.get(key) != ours[key]:
            return f"another {key} than {run.name}'s"
    multiplier = float(costs["multiplier"])
    if not math.isclose(multiplier, 1.0):
        return f"made at {multiplier:g}x costs"
    low = stored_low_costs(stored)
    return None if low.allowed else low.refusal()


@dataclass
class Review:
    champion: Verdict
    challengers: list[Verdict] = field(default_factory=list)
    looks: list[tuple[Track, Verdict]] = field(default_factory=list)  # judged tonight; to be recorded
    winner: Track | None = None  # the best strategy challenger that passed its look tonight
    note: str = ""  # about the champion's pinned backtest reference

    @property
    def demote(self) -> bool:
        return not self.champion.ok

    def lines(self) -> list[str]:
        out = [f"champion {self.champion.line()}", *([f"  {self.note}"] if self.note else [])]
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

    def champion_sleeve(self) -> SleeveConfig | None:
        return next((s for s in self.paper.sleeves if s.name == self.cfg.champion_sleeve), None)

    def rule_sleeve(self) -> SleeveConfig | None:
        """The champion's sleeve if challengers are to buy by its rule (`same_purchase_rule`)."""
        return self.champion_sleeve() if self.cfg.same_purchase_rule else None

    # ---------------------------------------------------------------- references
    def _backtests(self) -> pd.DataFrame:
        """The research backtests made by people, oldest first. Without those with a `long_hold`: they are
        never traded, so no champion may be judged by one."""
        runs = self.registry.runs()
        if runs.empty:
            return pd.DataFrame(columns=["run_id", "name", "created_at"])
        mine = runs[(runs["kind"] == "backtest") & ~runs["holdout"].astype(bool)]
        mine = mine[mine["max_hold"] <= RESEARCH_MAX_HOLDING_DAYS]  # more only with a `long_hold`
        return mine[mine["author"] != "agent"].sort_values("created_at", kind="stable")

    def research_run(self, name: str) -> tuple[str, pd.Series]:
        """Newest research backtest of the config `name`: run ID and daily returns (empty if none). The
        research agent's runs don't count: this is what the champion's demotion is judged against."""
        runs = self._backtests()
        mine = runs[runs["name"] == name]
        if len(mine):  # one that paid less than the cost rules allow is no yardstick
            mine = mine[~mine["low_costs"].str.startswith(NOT_ALLOWED)]
        if mine.empty:
            return "", pd.Series(dtype=float)
        run_id = str(mine["run_id"].iloc[-1])
        return run_id, self._run_returns(run_id)

    def demotion_reference(self, run: RunConfig) -> tuple[str, pd.Series, str]:
        """What a champion that trades `run` is judged against: its pinned run (`demotion_runs`), else the
        newest one. Run ID, daily returns and, with pins, a note. A pin that can't be used falls back to the
        newest run: another strategy's losses, or no reference at all, would loosen the floor."""
        newest, returns = self.research_run(run.name)
        pins = self.cfg.demotion_runs
        if not pins:
            return newest, returns, ""
        used = f"judged by the newest run: {newest if len(returns) > 1 else 'none with results, so no floor'}"
        pin = pins.get(run.name)
        if pin is None:
            missing = f"demotion_runs has no entry for {run.name} (only {', '.join(sorted(pins))})"
            return newest, returns, f"WARNING: {missing}; {used}"
        runs, pinned = self._backtests(), self._run_returns(pin)
        row = runs[runs["run_id"] == pin]
        stored = self.registry.get_run(pin).config if len(row) else {}
        why = "not a research backtest made by a person" if row.empty else _unlike(stored, run)
        if why is None and len(pinned) < MIN_REFERENCE_RETURNS:
            why = f"{len(pinned)} daily returns, at least {MIN_REFERENCE_RETURNS} are needed"
        if why is not None:
            note = f"WARNING: the pinned demotion reference {pin} can't be used ({why}); {used}"
            return newest, returns, note
        its_name, made = str(row["name"].iloc[0]), row["created_at"].iloc[0]
        note = f"demotion reference: pinned run {pin} ({its_name})"
        sleeve, portfolio = self.champion_sleeve(), stored.get("portfolio")
        if sleeve is not None and isinstance(portfolio, dict):
            options = sleeve.purchase_options(run.timeframe)
            if any(bool(portfolio.get(k)) != on for k, on in options.items()):
                note += "; WARNING: it was made with another purchase rule than the sleeve's "
                note += f"({sleeve.purchase_rule})"
        newer = runs[runs["name"].isin([run.name, its_name]) & (runs["created_at"] > made)]
        if len(newer):
            last = newer.iloc[-1]
            note += f"; WARNING: newer run {last['run_id']} ({last['name']}) is not used"
        return pin, pinned, note

    def _run_returns(self, run_id: str) -> pd.Series:
        path = self.system.research.runs_dir / run_id / "daily_equity.parquet"
        if not path.exists():
            return pd.Series(dtype=float)
        return returns_from_equity(pd.read_parquet(path)["strategy"])

    # ---------------------------------------------------------------- tracks
    def champion_track(self, name: str, config: Path, equity: pd.Series, sold: Iterable[date]) -> Track:
        """`equity` by session (ISO dates), `sold` the New York date of every sell fill."""
        run = load_run_config(config)
        state, sold = self.state(), list(sold)
        splits = inside(equity, read_splits(self.paper.state_dir / name).values())
        booked = [s for s in splits if s.confirmed]
        account = returns_without(equity, splits)
        if state is not None:  # it took over after that session's close: its equity is the starting point
            equity = equity[[str(s) >= state.since.isoformat() for s in equity.index]]
            sold = [d for d in sold if d > state.since]
        run_id, backtest, note = self.demotion_reference(run)
        hold = "; ".join(s.text() for s in splits if not s.confirmed)
        said = [f"left out: {s.text()} (confirmed: {s.reason})" for s in booked]
        if hold:
            said.append(f"HOLD, no challenger is judged until this is confirmed: {hold}")
        return Track(
            name, horizon_of(run), returns_without(equity, splits), len(sold), backtest, config, None, run_id,
            account=account, note="; ".join(filter(None, [note, *said])), hold=hold,
            doubt=returns_without(equity, booked) if hold else None,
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
                sells = sells[sells["reason"] != ExitReason.CASH_IN_LIEU.value]  # paid out, not a trade
                at = pd.to_datetime(sells["timestamp"], utc=True, format="ISO8601")
                sold = tuple(at.dt.tz_convert("America/New_York").dt.strftime("%Y-%m-%d"))
        key, digest = "", config_hash(run)
        passed = self.registry.research_pass(digest)
        if passed is None:
            run_id, backtest = self.research_run(run.name)
        else:
            run_id, backtest = passed, self._run_returns(passed)
            key = "|".join((digest, shadow.feed.value, shadow.start.isoformat(), passed))
            # The replay recounts its whole past by a new rule, but the champion's account traded by the old.
            champion = self.rule_sleeve()
            key += f"|{champion.purchase_rule}" if champion is not None else ""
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
        out = Review(judge_champion(champion, self.cfg), note=champion.note)
        # a look that has to wait is taken at a later review, on the same fixed sessions
        judge = judge and not out.demote and not champion.hold
        tracks: list[tuple[str, Callable[[], Track]]] = [
            *((s.name, partial(self.shadow_track, s)) for s in self.paper.shadows),
            *((m.name, partial(self.model_track, m)) for m in self.paper.model_shadows),
        ]
        for name, load in tracks:
            try:
                track = load()
                verdict = self._if_it_fits(track, self.progress(track))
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

    def _if_it_fits(self, track: Track, verdict: Verdict) -> Verdict:
        """A challenger that the champion's sleeve can't run isn't judged; its look stays unused."""
        sleeve = self.champion_sleeve()
        if sleeve is None or track.strategy_config is None or verdict.status not in ("due", "not yet"):
            return verdict
        why = misfit(sleeve, track.strategy_config, self.system)
        if why is None:
            return verdict
        reasons = [f"can't run in the champion's sleeve ({why})", *verdict.reasons]
        return Verdict(track.name, False, reasons, verdict.metrics, status="not yet")

    def progress(self, track: Track) -> Verdict:
        """How far a challenger is, compared with nothing. Models have no studies, so no clock."""
        clock = self.registry.clock(track.name) if track.clock_key else None
        look = self.registry.judged(track.clock_key) if track.clock_key else None
        verdict = progress(track, clock, self.cfg)
        if clock is not None and not clock.judged_at and (n := self.registry.clock_restarts(track.name)):
            verdict.reasons.append(f"clock restarted {n}x")
        if look is None or (clock is not None and clock.key == track.clock_key and clock.judged_at):
            return verdict
        reason = f"its strategy config was judged as {look.name} on {look.look_session}: no second look"
        return Verdict(
            track.name, False, [reason], verdict.metrics, status="passed" if look.passed else "failed"
        )
