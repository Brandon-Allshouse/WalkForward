"""`wf train`: walk-forward training, out-of-sample evaluation, registry and artifacts (SPEC §6, §7, §10).

One training run:
1. loads the feature set's panel (research period only: it ends at the research cutoff);
2. walk-forward retraining (`research.walk_forward`), predictions stitched out of sample;
3. evaluation: information coefficient (per timestamp, averaged per day, with its t-statistic),
   the trade simulation at 1x, 1.5x and 2x costs, SPY over the same sessions, the deflated Sharpe
   against every trial in the registry, feature importance (clustered) and its stability;
4. artifacts in `experiments/models/<version>/` (final window's fitted model, OOS predictions, trades,
   daily returns, importances, summary) and `reports/models/<version>.md`;
5. registry: a `walk_forward` run, one counted trial per test window, and the model version.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from walkforward.config import SystemConfig
from walkforward.data.bars import Feed, Timeframe
from walkforward.data.service import DataContext
from walkforward.features import check
from walkforward.features.base import Family
from walkforward.features.registry import FeatureSet, load_feature_set
from walkforward.features.selection import clustered_importance
from walkforward.features.store import FeatureStore
from walkforward.labels.forward_returns import BLENDED_LABELS, blend_labels, round_trip_cost
from walkforward.models.registry import ModelConfig, save_model
from walkforward.research.deflated_sharpe import deflated_sharpe
from walkforward.research.metrics import max_drawdown, moments, sharpe_ratio
from walkforward.research.registry import ModelVersionRecord, Registry, RunRecord, TrialRecord, new_run_id
from walkforward.research.runner import git_commit
from walkforward.research.splits import research_cutoff
from walkforward.research.walk_forward import (
    Simulation,
    WalkForwardResult,
    clusters_for,
    information_coefficient,
    simulate,
    walk_forward,
)

COST_LEVELS = (1.0, 1.5, 2.0)


def compound(daily: pd.Series) -> float:
    """Total return of a series of daily returns."""
    return float(np.prod(1 + daily.to_numpy(dtype=float)) - 1)


@dataclass
class Evaluation:
    sharpe: dict[float, float]  # cost multiple -> annualized Sharpe
    total_return: dict[float, float]
    max_drawdown: float
    trades: int
    hit_rate: float
    avg_trade_bps: float
    ic_mean: float
    ic_tstat: float
    days: int
    spy_sharpe: float
    deflated: float
    stability: float
    unstable: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        d = dict(self.__dict__)
        d["sharpe"] = {str(k): v for k, v in self.sharpe.items()}
        d["total_return"] = {str(k): v for k, v in self.total_return.items()}
        return {k: (None if isinstance(v, float) and not math.isfinite(v) else v) for k, v in d.items()}

    def lines(self) -> list[str]:
        s = self.sharpe
        return [
            f"out of sample: {self.days} sessions, {self.trades:,} trades, hit rate {self.hit_rate:.1%}, "
            f"avg {self.avg_trade_bps:+.1f} bps/trade net",
            f"Sharpe {s[1.0]:.2f} (1x costs), {s[1.5]:.2f} (1.5x), {s[2.0]:.2f} (2x); "
            f"SPY {self.spy_sharpe:.2f}",
            f"total return {self.total_return[1.0]:+.1%} (1x), max drawdown {self.max_drawdown:.1%}",
            f"IC {self.ic_mean:+.4f} (t {self.ic_tstat:+.1f}); deflated Sharpe {self.deflated:.2f}; "
            f"importance stability {self.stability:.2f}",
        ]


def daily_ic(result: WalkForwardResult) -> pd.Series:
    p = result.predictions
    ic = information_coefficient(p["pred"], p["label"])
    if ic.empty:
        return ic
    days = pd.DatetimeIndex(ic.index).tz_convert("America/New_York").date
    return ic.groupby(days).mean()


@dataclass
class TrainingRun:
    config: ModelConfig
    fset: FeatureSet
    run_id: str
    version: str
    evaluation: Evaluation
    result: WalkForwardResult
    simulations: dict[float, Simulation]
    folder: Path
    report: Path

    def summary(self) -> str:
        c = self.config
        head = f"{c.name} [{self.version}] {c.model} on {self.fset.name}, label {c.label}"
        return "\n".join(
            [head, *self.evaluation.lines(), f"artifacts: {self.folder}", f"report: {self.report}"]
        )


def trade_cost(label_cost: float, system: SystemConfig) -> float:
    """The round-trip cost of a simulated trade: a feature set may give its labels a lower cost, but its
    trades pay at least the system's (SPEC 3.3)."""
    return max(label_cost, round_trip_cost(system.costs.half_spread_bps, system.costs.multiplier))


class Trainer:
    def __init__(
        self,
        system: SystemConfig,
        ctx: DataContext,
        registry: Registry,
        *,
        today: date,
        models_dir: Path = Path("experiments/models"),
        reports_dir: Path = Path("reports/models"),
        commit: str | None = None,
        author: str = "human",
        log: Callable[[str], None] = lambda _: None,
    ) -> None:
        self.system, self.ctx, self.registry, self.today = system, ctx, registry, today
        self.models_dir, self.reports_dir = models_dir, reports_dir
        self.commit = commit if commit is not None else git_commit()
        self.author, self.log = author, log
        self.store = FeatureStore(system.data.root / "features")

    def features_for(self, config: ModelConfig, fset: FeatureSet) -> list[str]:
        names = list(config.features or fset.names)
        unknown = [n for n in names if n not in fset.names]
        if unknown:
            raise ValueError(f"features not in {fset.name}: {unknown}")
        drop = {Family(f) for f in config.drop_families}
        return [n for n in names if next(f for f in fset.features if f.name == n).spec.family not in drop]

    def _spy_sharpe(self, sessions: list[date]) -> float:
        if not sessions:
            return float("nan")
        bars = self.ctx.cache.get_bars(
            ["SPY"], sessions[0], sessions[-1], Timeframe.DAY1, feed=Feed.SIP, offline=True,
            adjusted=True, actions=self.ctx.actions,
        )  # fmt: skip
        closes = bars["close"].droplevel("symbol")
        rets = closes.pct_change().dropna()
        return sharpe_ratio(rets, self.system.research.periods_per_year)

    def train(self, config: ModelConfig) -> TrainingRun:
        fset = load_feature_set(config.feature_set)
        manifest = self.store.manifest(fset)
        cutoff = research_cutoff(self.today, self.system.evaluator.research_cutoff_months)
        start = config.start or fset.config.start
        end = min(config.end or cutoff, cutoff, date.fromisoformat(str(manifest["end"])))
        features = self.features_for(config, fset)
        parts = BLENDED_LABELS.get(config.label, (config.label,))
        label_cols = [c for p in parts for c in (f"label_{p}", f"label_end_{p}")]
        panel = self.store.load(fset, start=start, end=end, columns=features + label_cols)
        if config.label in BLENDED_LABELS:
            panel = panel.drop(columns=label_cols).join(blend_labels(panel, config.label))
        self.log(f"{len(panel):,} rows, {len(features)} features, {start}..{end}")
        result = walk_forward(panel, features, config, start, end, log=self.log)
        cost = float(str(manifest["label_cost"]))
        paid = trade_cost(cost, self.system)
        first_test = min(w.window.test_start for w in result.windows)
        last_test = max(w.window.test_end for w in result.windows)
        sessions = self.ctx.calendar.sessions(first_test, last_test)
        sims = {
            k: simulate(result.predictions, config.trades, cost, sessions, extra_cost=k * paid - cost)
            for k in COST_LEVELS
        }
        evaluation = self._evaluate(result, sims, sessions)
        content = config.content_hash() + fset.hash + str(manifest["data_hash"])
        run_id = new_run_id(content)
        version = f"{config.name}-{run_id}"
        folder = self.models_dir / version
        self._save(folder, config, fset, result, sims, evaluation, features, cost, paid)
        report = self._report(version, config, fset, result, evaluation, panel, features, cost, paid)
        self._record(
            run_id, version, config, fset, manifest, result, sims, evaluation, start, end, folder, report
        )
        return TrainingRun(config, fset, run_id, version, evaluation, result, sims, folder, report)

    def _evaluate(
        self, result: WalkForwardResult, sims: dict[float, Simulation], sessions: list[date]
    ) -> Evaluation:
        periods = self.system.research.periods_per_year
        base = sims[1.0]
        daily = base.daily
        ic = daily_ic(result)
        equity = (1 + daily).cumprod()
        skew, kurt = moments(daily)
        dsr = deflated_sharpe(
            sharpe_ratio(daily, 1), len(daily), skew, kurt,
            self.registry.trial_count() + len(result.windows), self.registry.trial_sharpe_variance(),
        )  # fmt: skip
        trades = base.trades
        return Evaluation(
            sharpe={k: sharpe_ratio(s.daily, periods) for k, s in sims.items()},
            total_return={k: compound(s.daily) for k, s in sims.items()},
            max_drawdown=max_drawdown(equity) if len(equity) else 0.0,
            trades=len(trades),
            hit_rate=float((trades["ret"] > 0).mean()) if len(trades) else float("nan"),
            avg_trade_bps=float(trades["ret"].mean() * 1e4) if len(trades) else float("nan"),
            ic_mean=float(ic.mean()) if len(ic) else float("nan"),
            ic_tstat=float(ic.mean() / ic.std(ddof=1) * math.sqrt(len(ic)))
            if len(ic) > 1 and ic.std() > 0
            else float("nan"),
            days=len(daily),
            spy_sharpe=self._spy_sharpe(sessions),
            deflated=dsr.probability,
            stability=result.stability,
            unstable=result.unstable(),
        )

    def _save(
        self, folder: Path, config: ModelConfig, fset: FeatureSet, result: WalkForwardResult,
        sims: dict[float, Simulation], ev: Evaluation, features: list[str], label_cost: float,
        paid: float,
    ) -> None:  # fmt: skip
        folder.mkdir(parents=True, exist_ok=True)
        save_model(result.windows[-1].model, folder)
        result.predictions.to_parquet(folder / "predictions.parquet")
        sims[1.0].trades.to_parquet(folder / "trades.parquet")
        pd.DataFrame({str(k): s.daily for k, s in sims.items()}).to_csv(folder / "daily_returns.csv")
        result.importances.to_csv(folder / "importances.csv")
        (folder / "config.json").write_text(config.model_dump_json(indent=2), encoding="utf-8")
        summary = {"evaluation": ev.as_dict(), "feature_set": fset.name, "feature_set_hash": fset.hash,
                   "features": features, "windows": [w.window.__dict__ for w in result.windows],
                   "label_cost": label_cost, "trade_cost": paid}  # fmt: skip
        (folder / "summary.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
        check.save(fset, folder / check.FILE)

    def _report(
        self, version: str, config: ModelConfig, fset: FeatureSet, result: WalkForwardResult,
        ev: Evaluation, panel: pd.DataFrame, features: list[str], label_cost: float, paid: float,
    ) -> Path:  # fmt: skip
        imp = result.importances.mean().sort_values(ascending=False)
        clusters = clusters_for(
            panel.sample(min(len(panel), 50_000), random_state=0), [f for f in features if f in imp.index]
        )
        table = clustered_importance(imp, clusters).head(10)
        lines = [
            f"# {version}", "", config.description or "", "",
            f"- model: {config.model} {json.dumps(result.windows[-1].params, default=str)}",
            f"- feature set: {fset.name} ({fset.hash[:12]}), {len(features)} features; label {config.label}",
            f"- walk-forward: {len(result.windows)} windows "
            f"({config.walk_forward.train_months} months train / {config.walk_forward.test_months} test)",
            f"- costs: labels net of {label_cost * 1e4:.1f} bps round trip; "
            f"each simulated trade pays {paid * 1e4:.1f} bps",
            "", "## Out of sample", "", *[f"- {line}" for line in ev.lines()], "",
            "## Clustered importance (mean over windows)", "", "| share | features |", "|---|---|",
            *[f"| {row.share:.1%} | {row.members} |" for row in table.itertuples()], "",
            "Unstable features (top 5 in one window, bottom half in another): "
            + (", ".join(ev.unstable) or "none"),
        ]  # fmt: skip
        self.reports_dir.mkdir(parents=True, exist_ok=True)
        path = self.reports_dir / f"{version}.md"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path

    def _record(
        self, run_id: str, version: str, config: ModelConfig, fset: FeatureSet, manifest: dict[str, object],
        result: WalkForwardResult, sims: dict[float, Simulation], ev: Evaluation, start: date, end: date,
        folder: Path, report: Path,
    ) -> None:  # fmt: skip
        strategy = f"model:{config.model}:{config.label}"
        self.registry.record_run(
            RunRecord(
                run_id=run_id, kind="walk_forward", name=config.name, strategy=strategy, author=self.author,
                config=config.model_dump(mode="json"), config_hash=config.content_hash(),
                git_commit=self.commit,
                data_hash=str(manifest["data_hash"]), feature_hash=fset.hash, seed=config.seed,
                start=start.isoformat(), end=end.isoformat(), metrics=ev.as_dict(),
                report_path=str(report), artifacts_path=str(folder),
            )
        )  # fmt: skip
        periods = self.system.research.periods_per_year
        daily = sims[1.0].daily
        for w in result.windows:
            days = pd.Index(daily.index)
            part = daily[(days >= w.window.test_start) & (days <= w.window.test_end)]
            self.registry.record_trial(
                TrialRecord(
                    run_id=run_id, kind="walk_forward_test", name=config.name, strategy=strategy,
                    author=self.author, params=dict(w.params), start=w.window.test_start.isoformat(),
                    end=w.window.test_end.isoformat(), sharpe=sharpe_ratio(part, periods),
                    daily_sharpe=sharpe_ratio(part, 1), total_return=compound(part),
                    sessions=len(part),
                )
            )  # fmt: skip
        last = result.windows[-1]
        self.registry.record_model_version(
            ModelVersionRecord(
                version=version, model=config.model, feature_set_hash=fset.hash,
                train_start=last.window.train_start.isoformat(), train_end=last.window.train_end.isoformat(),
                data_hash=str(manifest["data_hash"]), git_commit=self.commit, params=dict(last.params),
                metrics=ev.as_dict(), path=str(folder),
            )
        )  # fmt: skip
