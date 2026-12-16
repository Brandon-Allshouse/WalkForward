"""Family ablation on walk-forward out-of-sample results (SPEC §6.2).

A family stays only if it earns its place: the model is trained walk-forward with all of its
features and again without the family. When both runs trade at least `ablation_min_trades` times
out of sample, the family is kept if the version **with** it has the higher Sharpe at 1.5x costs.
Otherwise a Sharpe is mostly noise (a run with 3 trades can show any Sharpe), so the verdict comes
from the paired daily information coefficient: the family is kept if the per-session IC of the run
with it beats the run without it on average (the t-statistic of that difference is reported).
Both runs are ordinary training runs (counted trials in the registry); the verdict goes to
`docs/journal.md`.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from walkforward.features.base import Family
from walkforward.models.registry import ModelConfig
from walkforward.models.train import Trainer, TrainingRun, daily_ic
from walkforward.research.walk_forward import WalkForwardResult

STRESS = 1.5


def paired_ic_gain(with_family: WalkForwardResult, without_family: WalkForwardResult) -> tuple[float, float]:
    """Mean per-session IC difference (with - without) and its t-statistic."""
    diff = (daily_ic(with_family) - daily_ic(without_family)).dropna()
    if diff.empty:
        return 0.0, 0.0
    mean = float(diff.mean())
    sd = float(diff.std(ddof=1)) if len(diff) > 1 else 0.0
    return mean, (mean / (sd / math.sqrt(len(diff))) if sd > 0 else 0.0)


@dataclass(frozen=True)
class Ablation:
    family: Family
    with_family: TrainingRun
    without_family: TrainingRun
    min_trades: int
    ic_gain: float  # mean per-session IC, with minus without
    ic_gain_t: float

    @property
    def by_sharpe(self) -> bool:
        a, b = self.with_family.evaluation, self.without_family.evaluation
        return min(a.trades, b.trades) >= self.min_trades and a.sharpe[STRESS] != b.sharpe[STRESS]

    @property
    def keep(self) -> bool:
        if self.by_sharpe:
            return self.with_family.evaluation.sharpe[STRESS] > self.without_family.evaluation.sharpe[STRESS]
        return self.ic_gain > 0

    def line(self) -> str:
        a, b = self.with_family.evaluation, self.without_family.evaluation
        verdict = "KEEP" if self.keep else "DROP"
        basis = (
            f"by Sharpe at {STRESS}x costs"
            if self.by_sharpe
            else f"by paired IC (trades {a.trades}/{b.trades}, Sharpe needs {self.min_trades})"
        )
        return (
            f"family {self.family.value} ({self.family.name.lower()}): {verdict} {basis}; "
            f"IC gain {self.ic_gain:+.4f} (t {self.ic_gain_t:+.1f}); Sharpe at {STRESS}x "
            f"{a.sharpe[STRESS]:.2f} with vs {b.sharpe[STRESS]:.2f} without; "
            f"IC {a.ic_mean:+.4f} vs {b.ic_mean:+.4f} "
            f"[{self.with_family.version} / {self.without_family.version}]"
        )


def judge(family: Family, with_family: TrainingRun, without_family: TrainingRun, min_trades: int) -> Ablation:
    gain, t = paired_ic_gain(with_family.result, without_family.result)
    return Ablation(family, with_family, without_family, min_trades, gain, t)


def ablate(
    trainer: Trainer, config: ModelConfig, family: Family, base: TrainingRun | None = None
) -> Ablation:
    """Train without `family` and judge against `base` (trained here if not given: pass the base run
    when ablating several families, so the identical base model isn't refit and counted again)."""
    with_family = base if base is not None else trainer.train(config)
    without = config.model_copy(
        update={
            "name": f"{config.name}-no{family.value.lower()}",
            "drop_families": [*config.drop_families, family.value],
        }
    )
    return judge(family, with_family, trainer.train(without), config.ablation_min_trades)


def journal(entry: str, path: Path = Path("docs/journal.md"), now: datetime | None = None) -> None:
    """Append a dated entry to the research journal."""
    when = (now or datetime.now(UTC)).strftime("%Y-%m-%d %H:%M UTC")
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    with path.open("a", encoding="utf-8") as fh:
        if new:
            fh.write("# Research journal\n\nDated entries: ablations, experiments, decisions.\n")
        fh.write(f"\n- {when}: {entry}\n")
