"""The daily review (SPEC §9.1): deterministic, no LLM, after the close.

It reads what the services already write: the alert log, every sleeve's fills (order databases) and
end-of-session equity, paper-vs-simulation tracking, the live model sleeve's decision signals, the model
shadows' forward predictions, the collector's market snapshot. Fixed rules (`review:` in system.yaml)
turn them into anomalies:

- **operations** (critical): halts, critical alerts, broker errors; as a warning, a retrainer without a
  heartbeat (only in the review of the current day);
- **data**: stale-data and parity alerts, collector gaps, a missing market snapshot;
- **execution**: a sleeve's mean marketable slippage, or any single fill, beyond its threshold;
  rejected and vetoed orders;
- **P&L**: a sleeve's day outside its research backtest's [low, high] percentile band of daily returns;
- **tracking**: paper and simulated equity apart by more than `tracking_gap`;
- **model drift**: predictions whose mean moved more than `drift_mean_shift` training standard
  deviations, or whose spread left `[drift_std_ratio_low, drift_std_ratio_high]` of the training spread
  (the training reference is the version's own walk-forward predictions); forward IC over the last
  `ic_window` sessions significantly negative.

The result is a markdown report, a one-line-per-item summary for the alert channel, and a templated
journal line. Every rule is a plain function, so each can be tested on its own.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import cast
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from walkforward.config import (
    ModelShadowConfig,
    ReviewConfig,
    RunConfig,
    SleeveConfig,
    SystemConfig,
    load_run_config,
)
from walkforward.costs.fills import load_fills
from walkforward.live.champion import ChampionDesk
from walkforward.models.registry import resolve_version
from walkforward.models.train import daily_ic
from walkforward.monitoring.heartbeat import heartbeat_age_seconds
from walkforward.research.registry import Registry
from walkforward.research.walk_forward import WalkForwardResult
from walkforward.strategies.live_model import BPS, LiveModelParams

NY = "America/New_York"
CRITICAL, WARN = "critical", "warn"
DATA_ALERTS = ("stale data", "parity", "collector gaps")
EXECUTION_ALERTS = ("order rejected", "order vetoed")


@dataclass(frozen=True)
class Anomaly:
    severity: str  # CRITICAL or WARN
    area: str  # operations, data, execution, pnl, tracking, drift
    message: str

    def line(self) -> str:
        return f"[{self.severity}] {self.area}: {self.message}"


@dataclass
class SleeveDay:
    name: str
    equity: float | None
    day_return: float | None
    fills: int
    slippage_bps: float | None  # mean over marketable fills

    def line(self) -> str:
        eq = "n/a" if self.equity is None else f"{self.equity:,.0f}"
        ret = "n/a" if self.day_return is None else f"{self.day_return:+.2%}"
        slip = "" if self.slippage_bps is None else f", slippage {self.slippage_bps:+.1f} bps"
        return f"{self.name}: equity {eq}, day {ret}, {self.fills} fills{slip}"


@dataclass
class Review:
    session: date
    sleeves: list[SleeveDay] = field(default_factory=list)
    anomalies: list[Anomaly] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def level(self) -> str:
        if any(a.severity == CRITICAL for a in self.anomalies):
            return "critical"
        return "warn" if self.anomalies else "info"

    def summary(self) -> str:
        head = f"{len(self.anomalies)} anomal{'y' if len(self.anomalies) == 1 else 'ies'}"
        lines = [head, *[a.line() for a in self.anomalies], *[s.line() for s in self.sleeves]]
        return "\n".join(lines)

    def journal_line(self) -> str:
        areas = sorted({a.area for a in self.anomalies})
        what = ", ".join(areas) if areas else "none"
        sleeves = "; ".join(s.line() for s in self.sleeves)
        return f"daily review {self.session}: {len(self.anomalies)} anomalies ({what}). {sleeves}"

    def markdown(self) -> str:
        out = [f"# Daily review {self.session}", "", f"Status: **{self.level}**", "", "## Anomalies", ""]
        out += [f"- {a.line()}" for a in self.anomalies] or ["None."]
        out += ["", "## Sleeves", ""] + [f"- {s.line()}" for s in self.sleeves]
        if self.notes:
            out += ["", "## Notes", ""] + [f"- {n}" for n in self.notes]
        return "\n".join(out) + "\n"


# ---------------------------------------------------------------- inputs
def session_of(stamps: pd.Series) -> pd.Series:
    return pd.to_datetime(stamps, utc=True, format="ISO8601").dt.tz_convert(NY).dt.date


def alerts_for(path: Path, session: date) -> list[dict[str, str]]:
    """The alert log's records from `session` (ET)."""
    if not path.exists():
        return []
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not rows:
        return []
    days = session_of(pd.Series([r["at"] for r in rows]))
    return [r for r, d in zip(rows, days, strict=True) if d == session]


def equity_series(path: Path) -> pd.Series:
    """End-of-session equity by session from a sleeve's `equity.jsonl` (last record per session)."""
    if not path.exists():
        return pd.Series(dtype=float)
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    s = pd.Series({date.fromisoformat(r["session"]): float(r["equity"]) for r in rows}, dtype=float)
    return s.sort_index()


# ---------------------------------------------------------------- rules
def collapse(anomalies: list[Anomaly]) -> list[Anomaly]:
    """Identical anomalies once each, with a count ("... (x4)"), in first-seen order."""
    counts: dict[Anomaly, int] = {}
    for a in anomalies:
        counts[a] = counts.get(a, 0) + 1
    return [a if n == 1 else Anomaly(a.severity, a.area, f"{a.message} (x{n})") for a, n in counts.items()]


def alert_anomalies(alerts: list[dict[str, str]]) -> list[Anomaly]:
    out = []
    for a in alerts:
        title, level = a.get("title", ""), a.get("level", "")
        low = title.lower()
        if low.startswith("daily review"):  # this review's own alert, when it is run again
            continue
        if level == "critical" or "halted" in low or "broker error" in low:
            out.append(Anomaly(CRITICAL, "operations", title))
        elif any(k in low for k in DATA_ALERTS):
            out.append(Anomaly(WARN, "data", title))
        elif any(k in low for k in EXECUTION_ALERTS):
            out.append(Anomaly(WARN, "execution", title))
    return out


def slippage_anomalies(name: str, fills: pd.DataFrame, cfg: ReviewConfig) -> list[Anomaly]:
    out = []
    m = fills[fills["marketable"].astype(bool)]
    if len(m) and m["slippage_bps"].mean() > cfg.slippage_mean_bps:
        out.append(
            Anomaly(
                WARN,
                "execution",
                f"{name} mean slippage {m['slippage_bps'].mean():+.1f} bps over {len(m)} fills",
            )
        )
    # An overnight fill is far from its decision price because the market moved, which is no anomaly.
    far = fills[(fills["slippage_bps"].abs() > cfg.slippage_fill_bps) & ~fills["overnight"].astype(bool)]
    for row in far.itertuples():
        out.append(
            Anomaly(
                WARN,
                "execution",
                f"{name} {row.side} {row.symbol} filled {row.slippage_bps:+.1f} bps from decision",
            )
        )
    return out


def pnl_anomaly(name: str, day_return: float, backtest: pd.Series, cfg: ReviewConfig) -> Anomaly | None:
    """A day outside the backtest's percentile band of daily returns."""
    r = backtest.dropna()
    if len(r) < 20:
        return None
    lo, hi = float(r.quantile(cfg.pnl_low_percentile)), float(r.quantile(cfg.pnl_high_percentile))
    if lo <= day_return <= hi:
        return None
    return Anomaly(
        WARN, "pnl", f"{name} day {day_return:+.2%} outside its backtest band [{lo:+.2%}, {hi:+.2%}]"
    )


def tracking_anomaly(name: str, path: Path, session: date, cfg: ReviewConfig) -> Anomaly | None:
    if not path.exists():
        return None
    df = pd.read_csv(path)
    if df.empty or "session" not in df or "gap" not in df:
        return None
    row = df[df["session"].astype(str) == session.isoformat()]
    if row.empty:
        return None
    gap = float(row["gap"].iloc[-1])
    if "sim_equity" in df:  # the tracker's gap is in dollars: compare it as a fraction of simulated equity
        gap /= float(row["sim_equity"].iloc[-1])
    return (
        Anomaly(WARN, "tracking", f"{name} paper vs simulated {gap:+.2%}")
        if abs(gap) > cfg.tracking_gap
        else None
    )


def on_label_basis(pred: pd.Series, params: Mapping[str, object], summary: Mapping[str, object]) -> pd.Series:
    """The live model sleeve's `pred` is net of its `round_trip_cost_bps`; training predictions are net of
    the model's label cost. Shift the live ones onto the training basis before comparing them."""
    p = LiveModelParams.model_validate(dict(params))
    if p.label_cost_bps is not None:
        label_cost = p.label_cost_bps * BPS
    else:
        label_cost = float(cast(float, summary.get("label_cost", p.round_trip_cost_bps * BPS)))
    return pred + p.round_trip_cost_bps * BPS - label_cost


def drift_anomalies(name: str, today: pd.Series, reference: pd.Series, cfg: ReviewConfig) -> list[Anomaly]:
    """Today's predictions against the model's training-time (walk-forward) predictions."""
    t, ref = today.dropna().astype(float), reference.dropna().astype(float)
    if len(t) < 10 or len(ref) < 10 or float(ref.std()) <= 0:
        return []
    out = []
    shift = abs(float(t.mean()) - float(ref.mean())) / float(ref.std())
    if shift > cfg.drift_mean_shift:
        out.append(
            Anomaly(WARN, "drift", f"{name} predictions moved {shift:.2f} training standard deviations")
        )
    ratio = float(t.std()) / float(ref.std())
    if not cfg.drift_std_ratio_low <= ratio <= cfg.drift_std_ratio_high:
        out.append(Anomaly(WARN, "drift", f"{name} prediction spread {ratio:.2f}x the training spread"))
    return out


def ic_anomaly(name: str, predictions: pd.DataFrame, cfg: ReviewConfig) -> Anomaly | None:
    """Forward IC over the last `ic_window` sessions, flagged when significantly negative."""
    p = predictions.dropna(subset=["pred", "label"])
    if p.empty:
        return None
    ic = daily_ic(WalkForwardResult(predictions=p)).tail(cfg.ic_window)
    if len(ic) < cfg.ic_min_sessions:
        return None
    sd = float(ic.std(ddof=1))
    t = float(ic.mean()) / (sd / math.sqrt(len(ic))) if sd > 0 else 0.0
    if t >= cfg.ic_tstat:
        return None
    return Anomaly(WARN, "drift", f"{name} forward IC {ic.mean():+.4f} (t {t:+.1f}) over {len(ic)} sessions")


def collector_missed(folder: Path, session: date) -> bool:
    """No snapshot for `session` although the collector was already running (it wrote an earlier one)."""
    if (folder / f"{session.isoformat()}.parquet").exists():
        return False
    return any(date.fromisoformat(p.stem) < session for p in folder.glob("*.parquet"))


def retrainer_silent(logs_dir: Path, now: datetime, max_minutes: float) -> Anomaly | None:
    """The retrainer ran before but has not beaten for a while: a job hangs, or the service is down."""
    path = logs_dir / "heartbeat" / "retrainer.json"
    if not path.exists():
        return None
    try:
        age = heartbeat_age_seconds(path, now)
    except (TypeError, ValueError):
        age = None
    if age is None:
        return Anomaly(WARN, "operations", "the retrainer's heartbeat can't be read")
    if age <= max_minutes * 60:
        return None
    text = f"the retrainer has shown no progress for {age / 3600:.1f} hours: it hangs or is down"
    return Anomaly(WARN, "operations", text)


# ---------------------------------------------------------------- the review
class DailyReview:
    def __init__(
        self,
        system: SystemConfig,
        *,
        models_dir: Path = Path("experiments/models"),
        registry: Registry | None = None,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.now = now
        self.system = system
        self.paper = system.paper
        self.cfg = system.review
        self.models_dir = models_dir
        self.registry = registry  # for backtest references (`ChampionDesk`); None skips P&L bands

    def _backtest(self, run: RunConfig) -> pd.Series:
        if self.registry is None:
            return pd.Series(dtype=float)
        desk = ChampionDesk(self.system, self.registry, models_dir=self.models_dir)
        return desk.demotion_reference(run)[1]

    def _summary(self, version_spec: str) -> dict[str, object]:
        path = self.models_dir / resolve_version(self.models_dir, version_spec) / "summary.json"
        return dict(json.loads(path.read_text(encoding="utf-8"))) if path.exists() else {}

    def _training_predictions(self, version_spec: str) -> pd.Series:
        version = resolve_version(self.models_dir, version_spec)
        path = self.models_dir / version / "predictions.parquet"
        return pd.read_parquet(path, columns=["pred"])["pred"] if path.exists() else pd.Series(dtype=float)

    def run(self, session: date) -> Review:
        out = Review(session)
        out.anomalies += alert_anomalies(alerts_for(self.paper.logs_dir / "alerts.log", session))
        fills = load_fills(self.paper.state_dir)
        today = fills[session_of(fills["at"].astype(str)) == session] if len(fills) else fills
        for cfg in self.paper.sleeves:
            if (self.paper.state_dir / cfg.name).exists():
                self._sleeve(cfg, today, session, out)
        for m in self.paper.model_shadows:
            self._model_shadow(m, session, out)
        if collector_missed(self.system.data.root / "collected" / "snapshots", session):
            out.anomalies.append(Anomaly(WARN, "data", f"no collector market snapshot for {session}"))
        now = self.now()
        if now.astimezone(ZoneInfo(NY)).date() == session:
            silent = retrainer_silent(self.paper.logs_dir, now, self.cfg.retrainer_silent_minutes)
            out.anomalies += [silent] if silent is not None else []
        out.anomalies = collapse(out.anomalies)
        return out

    def _sleeve(self, cfg: SleeveConfig, today: pd.DataFrame, session: date, out: Review) -> None:
        folder = self.paper.state_dir / cfg.name
        mine = today[today["sleeve"] == cfg.name] if len(today) else today
        eq = equity_series(folder / "equity.jsonl")
        equity = float(eq.loc[session]) if session in eq.index else None
        prev = eq[eq.index < session]
        day = equity / float(prev.iloc[-1]) - 1 if equity is not None and len(prev) else None
        marketable = mine[mine["marketable"].astype(bool)] if len(mine) else mine
        slip = float(marketable["slippage_bps"].mean()) if len(marketable) else None
        out.sleeves.append(SleeveDay(cfg.name, equity, day, len(mine), slip))
        if len(mine):
            out.anomalies += slippage_anomalies(cfg.name, mine, self.cfg)
        run = load_run_config(cfg.strategy_config)
        band = pnl_anomaly(cfg.name, day, self._backtest(run), self.cfg) if day is not None else None
        gap = tracking_anomaly(cfg.name, folder / "tracking" / "sessions.csv", session, self.cfg)
        out.anomalies += [a for a in (band, gap) if a is not None]
        signals = folder / "signals" / f"{session.isoformat()}.parquet"
        if run.strategy == "live_model" and signals.exists():
            live = pd.read_parquet(signals)
            if "pred" in live:
                spec = str(run.params["model_version"])
                ref = self._training_predictions(spec)
                pred = on_label_basis(live["pred"], run.params, self._summary(spec))
                out.anomalies += drift_anomalies(cfg.name, pred, ref, self.cfg)

    def _model_shadow(self, m: ModelShadowConfig, session: date, out: Review) -> None:
        path = self.paper.state_dir / "models" / m.name / "predictions.parquet"
        if not path.exists():
            out.notes.append(f"{m.name}: no forward predictions yet")
            return
        preds = pd.read_parquet(path)
        days = np.asarray(pd.DatetimeIndex(preds.index.get_level_values("timestamp")).tz_convert(NY).date)
        ref = self._training_predictions(m.model_version)
        out.anomalies += drift_anomalies(m.name, preds.loc[days == session, "pred"], ref, self.cfg)
        ic = ic_anomaly(m.name, preds, self.cfg)
        if ic is not None:
            out.anomalies.append(ic)

    def write(self, review: Review) -> Path:
        path = self.cfg.reports_dir / f"{review.session.isoformat()}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(review.markdown(), encoding="utf-8")
        return path
