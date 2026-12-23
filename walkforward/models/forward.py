"""A registered model on forward data: the model challenger in shadow (SPEC §8.1, §6.6).

Each evening, after the close:

1. **Features** for the universe members of the last `lookback_sessions` sessions are computed by the
   same `DatasetBuilder` code that built the training set (training/serving parity by construction),
   on the forward bars in the cache, in a scratch store that is discarded afterwards.
2. **Predictions** come from the model version's saved model (`experiments/models/<version>/`),
   loaded by version only. Rows of the last few sessions are recomputed each night (their labels
   become known as later sessions arrive: up to 5 sessions for daily models) and upserted into
   `<state_dir>/models/<name>/predictions.parquet` with their labels. Each update adds a line to
   `predictions.log.jsonl` beside it: which version and code wrote which sessions, and the file's
   checksum before and after. Sessions another version wrote are never written again.
3. **Scoring**: forward IC (per-session Spearman of prediction vs realized net label) and the same
   label-based trade simulation research uses (`research.walk_forward.simulate`, the model's trade
   rules, 1x/1.5x/2x costs). This is a deliberate deviation from replaying shadows through the event
   engine: the engine can't hold a 350-stock universe of minute bars (as in milestone 5), and the
   panel simulation is exactly how the model was judged in research, so forward and backtest numbers
   compare like for like.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from walkforward.config import ModelShadowConfig, SystemConfig
from walkforward.data.bars import Timeframe
from walkforward.data.service import DataContext
from walkforward.features.registry import FeatureSet, load_feature_set
from walkforward.features.store import DatasetBuilder, FeatureStore
from walkforward.models.base import Model
from walkforward.models.registry import ModelConfig, load_model, resolve_version
from walkforward.models.train import COST_LEVELS, compound, daily_ic
from walkforward.research.metrics import sharpe_ratio
from walkforward.research.runner import git_commit
from walkforward.research.walk_forward import WalkForwardResult, simulate

log = logging.getLogger(__name__)

NY = "America/New_York"
LABEL_SESSIONS = 6  # labels up to 5 sessions ahead (daily models) settle within this many sessions
COLUMNS = ["pred", "label", "label_end"]
PACKAGE = Path(__file__).resolve().parents[1]
CODE_FOLDERS = ("features", "labels", "models")  # what turns bars into predictions and labels


def code_hash(package: Path = PACKAGE) -> str:
    """SHA-256 of the Python files in `CODE_FOLDERS`: the image has no git, so this says which code ran.
    A feature set's hash covers the feature functions only, not their helpers or the labels. The same
    for Windows and Linux line ends, so a commit can be checked by hashing its files."""
    h = hashlib.sha256()
    for folder in CODE_FOLDERS:
        for path in sorted((package / folder).glob("*.py")):
            source = path.read_bytes().replace(b"\r\n", b"\n")
            h.update(f"{folder}/{path.name}\0{len(source)}\0".encode() + source)
    return h.hexdigest()


def file_hash(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def label_cost(folder: Path, system: SystemConfig) -> float:
    """The round-trip cost a model version's labels are net of (from its summary, else its dataset)."""
    summary = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
    if "label_cost" in summary:
        return float(summary["label_cost"])
    config = ModelConfig.model_validate_json((folder / "config.json").read_text(encoding="utf-8"))
    store = FeatureStore(system.data.root / "features")
    return float(str(store.manifest(load_feature_set(config.feature_set))["label_cost"]))


def sessions_of(index: pd.Index) -> np.ndarray:
    stamps = pd.DatetimeIndex(index.get_level_values("timestamp"))
    return np.asarray(stamps.tz_convert(NY).date)


@dataclass(frozen=True)
class ForwardSummary:
    name: str
    sessions: int
    decisions: int
    ic: float
    ic_tstat: float
    trades: int
    total_return: dict[float, float]  # cost multiple -> compounded return
    sharpe: dict[float, float]
    daily: pd.Series  # 1x-cost daily returns (for promotion)

    def line(self) -> str:
        if not self.sessions:
            return f"{self.name} (model shadow): no forward sessions yet"
        return (
            f"{self.name} (model shadow): {self.sessions} sessions, "
            f"IC {self.ic:+.4f} (t {self.ic_tstat:+.1f}), "
            f"{self.trades} trades, return {self.total_return[1.0]:+.2%} (2x costs "
            f"{self.total_return[2.0]:+.2%}), Sharpe {self.sharpe[1.0]:.2f}"
        )


class ForwardModel:
    def __init__(
        self,
        ctx: DataContext,
        system: SystemConfig,
        cfg: ModelShadowConfig,
        *,
        models_dir: Path = Path("experiments/models"),
        log: Callable[[str], None] = lambda _: None,
        warn: Callable[[str], object] = log.warning,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.version = resolve_version(models_dir, cfg.model_version)
        folder = models_dir / self.version
        if not folder.is_dir():
            raise FileNotFoundError(f"model version {cfg.model_version!r} not found in {models_dir}")
        self.ctx, self.system, self.cfg, self.log = ctx, system, cfg, log
        self.warn, self.now = warn, now
        self.config = ModelConfig.model_validate_json((folder / "config.json").read_text(encoding="utf-8"))
        self.model: Model = load_model(folder)
        self.label_cost = label_cost(folder, system)
        self.fset = load_feature_set(self.config.feature_set)
        self.dir = system.paper.state_dir / "models" / cfg.name
        self.path = self.dir / "predictions.parquet"
        self.log_path = self.dir / "predictions.log.jsonl"

    # ---------------------------------------------------------------- nightly update
    def _window_set(self, start: date) -> FeatureSet:
        return FeatureSet(self.fset.config.model_copy(update={"start": start}))

    def refresh(self, session: date) -> None:
        """Fetch the forward bars the night's features need (whatever the cache lacks)."""
        cal = self.ctx.calendar
        start = cal.offset_sessions(session, -self.cfg.lookback_sessions)
        fset = self._window_set(start)
        builder = DatasetBuilder(self.ctx, self.system, fset, FeatureStore(self.dir / "work"), end=session)
        symbols = builder.symbols()
        feed = fset.config.feed
        if builder.timeframe is not Timeframe.DAY1:
            self.ctx.cache.ensure(symbols, start, session, Timeframe.MIN1, feed)
        self.ctx.cache.ensure(symbols, start, session, Timeframe.DAY1, feed)
        self.ctx.actions.ensure(symbols, start, session)

    def features(self, session: date) -> pd.DataFrame:
        """Feature rows (and labels, NaN where the future isn't known yet) for the recent sessions."""
        cal = self.ctx.calendar
        start = cal.offset_sessions(session, -self.cfg.lookback_sessions)
        fset = self._window_set(start)
        work = self.dir / "work"
        try:
            builder = DatasetBuilder(self.ctx, self.system, fset, FeatureStore(work), end=session)
            builder.build(rebuild=True)
            panel = pd.read_parquet(FeatureStore(work).panel_path(fset))
        finally:
            shutil.rmtree(work, ignore_errors=True)
        first = cal.offset_sessions(session, -(LABEL_SESSIONS - 1))
        days = sessions_of(panel.index)
        return panel[(days >= first) & (days <= session)]

    def update(self, session: date) -> int:
        """Predict the recent sessions and upsert them; returns the rows written. Sessions the log assigns
        to another model version stay as they are (without a line, a session's writer is unknown and it
        is written again); stored sessions that got no new rows stay too."""
        if session < self.cfg.start:
            return 0
        panel = self.features(session)
        panel = panel[sessions_of(panel.index) >= self.cfg.start]
        label = f"label_{self.config.label}"
        rows = pd.DataFrame(
            {
                "pred": self.model.predict(panel[self.model.features]) if len(panel) else [],
                "label": panel[label].to_numpy(float),
                "label_end": panel[f"label_end_{self.config.label}"].to_numpy(),
            },
            index=panel.index,
        )
        before, old, lines = file_hash(self.path), self.predictions(), self._lines()
        stored = set(sessions_of(old.index))
        if lines is None:  # unreadable: any stored session may be another version's
            foreign = stored
        else:
            # a session's last line names its writer
            writer = {str(s): line["version"] for line in lines for s in line["sessions"]}
            foreign = {d for d in stored if writer.get(d.isoformat(), self.version) != self.version}
        days = sessions_of(rows.index)
        kept = sorted(set(days) & foreign)
        rows = rows[~np.isin(days, kept)]
        written = sorted(set(sessions_of(rows.index)))
        old = old[~np.isin(sessions_of(old.index), written)]
        out = pd.concat([old, rows]).sort_index() if len(old) else rows.sort_index()
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".parquet.tmp")
        out.to_parquet(tmp)
        after = file_hash(tmp)
        tmp.replace(self.path)
        if lines:
            last = lines[-1]
            if last["version"] != self.version:
                self.warn(
                    f"now written by {self.version}, before by {last['version']}; {len(kept)} recent "
                    "sessions of the earlier version were kept, not computed again"
                )
            if last["after"] != before:
                self.warn(
                    f"{self.path.name} changed since its last log line (or that night's line is missing)"
                )
        self._append(
            {
                "at": self.now().isoformat(),
                "session": session.isoformat(),
                "sessions": [d.isoformat() for d in written],
                "kept": [d.isoformat() for d in kept],
                "rows": len(rows),
                "version": self.version,
                "features": self.fset.hash,
                "code": code_hash(),
                "commit": git_commit(),  # "unknown" in the image: it has no git
                "before": before,
                "after": after,
            }
        )
        self.log(f"{self.cfg.name}: {len(rows):,} forward rows through {session}")
        return len(rows)

    def _lines(self) -> list[dict[str, Any]] | None:
        """The log's complete lines (one cut off by a crash is skipped); None if it can't be read."""
        try:
            text = self.log_path.read_text(encoding="utf-8", errors="replace")
        except FileNotFoundError:
            return []
        except OSError as exc:
            self.warn(
                f"{self.log_path.name} can't be read ({type(exc).__name__}): only new sessions are written"
            )
            return None
        out = []
        for raw in text.splitlines():
            try:
                line = json.loads(raw)
            except ValueError:
                continue
            if (
                isinstance(line, dict)
                and isinstance(line.get("sessions"), list)
                and {"version", "after"} <= set(line)
            ):
                out.append(line)
        return out

    def _append(self, line: dict[str, object]) -> None:
        """Add a line; a failure is reported, never raised: the predictions are already saved."""
        try:
            with self.log_path.open("a+b") as fh:
                if fh.tell():
                    fh.seek(-1, os.SEEK_END)
                    if fh.read(1) != b"\n":  # the last line was cut off
                        fh.write(b"\n")
                fh.write(json.dumps(line).encode() + b"\n")
        except OSError as exc:
            self.warn(f"{self.log_path.name}: tonight's line was not written ({type(exc).__name__})")

    def predictions(self) -> pd.DataFrame:
        if not self.path.exists():
            idx = pd.MultiIndex.from_arrays(
                [pd.DatetimeIndex([], tz="UTC"), []], names=["timestamp", "symbol"]
            )
            return pd.DataFrame(columns=COLUMNS, index=idx)
        return pd.read_parquet(self.path)

    # ---------------------------------------------------------------- scoring
    def summary(self) -> ForwardSummary:
        """Forward IC and the label-based simulation over every scored (labeled) decision so far."""
        p = self.predictions().dropna(subset=["pred", "label"])
        days = sorted(set(sessions_of(p.index))) if len(p) else []
        empty = dict.fromkeys(COST_LEVELS, 0.0)
        if not days:
            return ForwardSummary(self.cfg.name, 0, 0, 0.0, 0.0, 0, empty, empty, pd.Series(dtype=float))
        ic = daily_ic(WalkForwardResult(windows=[], predictions=p))  # per-session IC
        tstat = (
            float(ic.mean() / (ic.std(ddof=1) / np.sqrt(len(ic)))) if len(ic) > 1 and ic.std() > 0 else 0.0
        )
        periods = self.system.research.periods_per_year
        sims = {
            k: simulate(p, self.config.trades, self.label_cost, days, extra_cost=(k - 1) * self.label_cost)
            for k in COST_LEVELS
        }
        return ForwardSummary(
            self.cfg.name, len(days), len(p), float(ic.mean()) if len(ic) else 0.0, tstat,
            len(sims[1.0].trades), {k: compound(s.daily) for k, s in sims.items()},
            {k: sharpe_ratio(s.daily, periods) for k, s in sims.items()}, sims[1.0].daily,
        )  # fmt: skip
