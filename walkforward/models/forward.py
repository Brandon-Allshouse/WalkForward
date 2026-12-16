"""A registered model on forward data: the model challenger in shadow (SPEC §8.1, §6.6).

Each evening, after the close:

1. **Features** for the universe members of the last `lookback_sessions` sessions are computed by the
   same `DatasetBuilder` code that built the training set (training/serving parity by construction),
   on the forward bars in the cache, in a scratch store that is discarded afterwards.
2. **Predictions** come from the model version's saved model (`experiments/models/<version>/`),
   loaded by version only. Rows of the last few sessions are recomputed each night (their labels
   become known as later sessions arrive: up to 5 sessions for daily models) and upserted into
   `<state_dir>/models/<name>/predictions.parquet` with their labels.
3. **Scoring**: forward IC (per-session Spearman of prediction vs realized net label) and the same
   label-based trade simulation research uses (`research.walk_forward.simulate`, the model's trade
   rules, 1x/1.5x/2x costs). This is a deliberate deviation from replaying shadows through the event
   engine: the engine can't hold a 350-stock universe of minute bars (as in milestone 5), and the
   panel simulation is exactly how the model was judged in research, so forward and backtest numbers
   compare like for like.
"""

from __future__ import annotations

import json
import re
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from walkforward.config import ModelShadowConfig, SystemConfig
from walkforward.data.bars import Timeframe
from walkforward.data.service import DataContext
from walkforward.features.registry import FeatureSet, load_feature_set
from walkforward.features.store import DatasetBuilder, FeatureStore
from walkforward.models.base import Model
from walkforward.models.registry import ModelConfig, load_model
from walkforward.models.train import COST_LEVELS, compound, daily_ic
from walkforward.research.metrics import sharpe_ratio
from walkforward.research.walk_forward import WalkForwardResult, simulate

NY = "America/New_York"
LABEL_SESSIONS = 6  # labels up to 5 sessions ahead (daily models) settle within this many sessions
COLUMNS = ["pred", "label", "label_end"]


LATEST = "latest:"


def resolve_version(models_dir: Path, spec: str) -> str:
    """A model version folder name; `latest:<config name>` is that config's newest version."""
    if not spec.startswith(LATEST):
        return spec
    name = spec.removeprefix(LATEST)
    pattern = re.compile(rf"^{re.escape(name)}-(\d{{8}}-\d{{6}})-[0-9a-f]{{8}}$")
    found = sorted(
        (m.group(1), d.name)
        for d in models_dir.glob(f"{name}-*")
        if d.is_dir() and (m := pattern.match(d.name))
    )
    if not found:
        raise FileNotFoundError(f"no version of model {name!r} in {models_dir}")
    return found[-1][1]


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
    ) -> None:
        self.version = resolve_version(models_dir, cfg.model_version)
        folder = models_dir / self.version
        if not folder.is_dir():
            raise FileNotFoundError(f"model version {cfg.model_version!r} not found in {models_dir}")
        self.ctx, self.system, self.cfg, self.log = ctx, system, cfg, log
        self.config = ModelConfig.model_validate_json((folder / "config.json").read_text(encoding="utf-8"))
        self.model: Model = load_model(folder)
        self.label_cost = label_cost(folder, system)
        self.fset = load_feature_set(self.config.feature_set)
        self.dir = system.paper.state_dir / "models" / cfg.name
        self.path = self.dir / "predictions.parquet"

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
            self.ctx.cache.get_bars(symbols, start, session, Timeframe.MIN1, feed=feed)
        self.ctx.cache.get_bars(symbols, start, session, Timeframe.DAY1, feed=feed)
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
        """Predict the recent sessions and upsert them; returns the rows written."""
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
        old = self.predictions()
        if len(rows):
            first = min(sessions_of(rows.index))
            old = old[sessions_of(old.index) < first] if len(old) else old
        out = pd.concat([old, rows]).sort_index() if len(old) else rows.sort_index()
        self.dir.mkdir(parents=True, exist_ok=True)
        out.to_parquet(self.path)
        self.log(f"{self.cfg.name}: {len(rows):,} forward rows through {session}")
        return len(rows)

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
