"""Fit per-symbol costs to our own paper fills, and report on fills and quoted spreads (SPEC §3.3).

The fit uses marketable fills (see `fills.py`) from the last `lookback_days`. It runs only once there
are at least `min_fills` of them; below that the defaults stay in force and the report says how many
are still missing. Each symbol's cost per side is its mean slippage shrunk toward the pooled mean,
`(n * mean + k * pooled) / (n + k)` with `k = prior_fills`, floored at zero (a cost model never pays
us). Means are taken after winsorizing at the 1st/99th percentile so one bad print can't dominate.
Symbols without fills keep the configured default (`costs.half_spread_bps`): fills from liquid ETFs
say nothing about a small stock. A regression of slippage on quoted (SIP) spread, order size and time of day
is reported alongside, as the diagnostic §3.3 asks for; it's not used for pricing until it earns it.

The result is written to `costs.calibration_file` (YAML), which `load_system_config` merges into
`costs.half_spread_by_symbol`, so every run's resolved config records the costs it used.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yaml
from sklearn.linear_model import HuberRegressor

from walkforward.config import CostCalibrationConfig, CostConfig

WINSOR = (0.01, 0.99)


def winsorize(x: pd.Series) -> pd.Series:
    if len(x) < 3:
        return x
    lo, hi = float(x.quantile(WINSOR[0])), float(x.quantile(WINSOR[1]))
    out: pd.Series = x.clip(lo, hi)
    return out


@dataclass(frozen=True)
class CostFit:
    fitted_at: datetime
    fills: int
    pooled_bps: float
    half_spread_by_symbol: dict[str, float]
    fills_by_symbol: dict[str, int]
    regression: dict[str, float] = field(default_factory=dict)

    @property
    def version(self) -> str:
        payload = json.dumps(
            {"pooled": self.pooled_bps, "table": self.half_spread_by_symbol, "fills": self.fills},
            sort_keys=True,
        )
        return hashlib.sha256(payload.encode()).hexdigest()[:12]

    def as_yaml(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "fitted_at": self.fitted_at.isoformat(),
            "fills": self.fills,
            "pooled_bps": round(self.pooled_bps, 4),
            "half_spread_by_symbol": {k: round(v, 4) for k, v in sorted(self.half_spread_by_symbol.items())},
            "fills_by_symbol": dict(sorted(self.fills_by_symbol.items())),
            "regression": {k: round(v, 6) for k, v in self.regression.items()},
        }


def usable(fills: pd.DataFrame, now: datetime, lookback_days: int) -> pd.DataFrame:
    """Marketable fills inside the lookback, with a finite slippage."""
    f = fills[fills["marketable"].astype(bool)]
    f = f[f["at"] >= pd.Timestamp(now - timedelta(days=lookback_days))]
    return f[np.isfinite(f["slippage_bps"].astype(float))]


def regression(fills: pd.DataFrame, spreads: pd.Series) -> dict[str, float]:
    """Huber regression of slippage on quoted half-spread, log notional and early/late session flags."""
    df = fills.assign(spread=fills["symbol"].map(spreads)).dropna(subset=["spread"])
    if len(df) < 10:
        return {}
    design = np.column_stack(
        [
            df["spread"].to_numpy(float),
            np.log(df["notional"].to_numpy(float).clip(min=1.0)),
            (df["minute_of_session"] < 30).to_numpy(float),
            (df["minute_of_session"] >= 360).to_numpy(float),
        ]
    )
    model = HuberRegressor().fit(design, df["slippage_bps"].to_numpy(float))
    names = ["spread", "log_notional", "first_30m", "last_30m"]
    return {
        "intercept": float(model.intercept_),
        **{n: float(c) for n, c in zip(names, model.coef_, strict=True)},
    }


def fit(
    fills: pd.DataFrame, spreads: pd.Series, config: CostCalibrationConfig, now: datetime | None = None
) -> CostFit | None:
    """The calibrated table, or None when there are fewer than `min_fills` usable fills."""
    now = now or datetime.now(UTC)
    f = usable(fills, now, config.lookback_days)
    if len(f) < config.min_fills:
        return None
    slip = winsorize(f["slippage_bps"].astype(float))
    pooled = float(slip.mean())
    k = config.prior_fills
    table, counts = {}, {}
    for symbol, s in slip.groupby(f["symbol"]):
        n = len(s)
        table[str(symbol)] = max(0.0, (n * float(s.mean()) + k * pooled) / (n + k))
        counts[str(symbol)] = n
    return CostFit(now, len(f), pooled, table, counts, regression(f, spreads))


def save(result: CostFit, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(result.as_yaml(), sort_keys=False), encoding="utf-8")
    return path


def report(
    fills: pd.DataFrame,
    spreads: pd.Series,
    costs: CostConfig,
    config: CostCalibrationConfig,
    today: date,
    result: CostFit | None = None,
) -> list[str]:
    """Markdown lines: fills and slippage by sleeve/kind and symbol, quoted spreads, the fit's status."""
    lines = [f"# Costs report {today.isoformat()}", ""]
    now = datetime.combine(today, datetime.max.time(), tzinfo=UTC)
    marketable = usable(fills, now, config.lookback_days)
    lines += [
        f"- default cost: {costs.half_spread_bps:g} bps per side; "
        f"{len(costs.half_spread_by_symbol)} symbols calibrated",
        f"- marketable fills in the last {config.lookback_days} days: {len(marketable)} "
        f"(fit needs {config.min_fills})",
    ]
    if result is not None:
        lines.append(
            f"- fitted {result.version}: pooled {result.pooled_bps:+.2f} bps per side "
            f"over {result.fills} fills"
        )
    lines += ["", "## Slippage by sleeve and order type (bps, + = cost)", ""]
    if fills.empty:
        lines.append("No fills yet.")
    else:
        lines += ["| sleeve | kind | fills | mean | median | p90 |", "|---|---|---|---|---|---|"]
        for (sleeve, kind), g in fills.groupby(["sleeve", "kind"]):
            s = g["slippage_bps"].astype(float)
            lines.append(
                f"| {sleeve} | {kind} | {len(s)} | {s.mean():+.2f} | {s.median():+.2f} "
                f"| {s.quantile(0.9):+.2f} |"
            )
        lines += [
            "",
            "## Marketable fills by symbol",
            "",
            "| symbol | fills | mean bps | quoted half-spread (SIP) |",
        ]
        lines.append("|---|---|---|---|")
        for symbol, g in marketable.groupby("symbol"):
            q = spreads.get(symbol, np.nan)
            quoted = f"{q:.2f}" if np.isfinite(q) else "n/a"
            lines.append(f"| {symbol} | {len(g)} | {g['slippage_bps'].mean():+.2f} | {quoted} |")
    lines += ["", "## Quoted half-spread (SIP: the whole market; bps, median of the session's samples)", ""]
    if spreads.empty:
        lines.append("No SIP quote samples yet.")
    else:
        lines += [", ".join(f"{s} {v:.2f}" for s, v in spreads.sort_values().items())]
    if result is not None and result.regression:
        lines += ["", "## Slippage regression (diagnostic; `spread` is the SIP quoted half-spread)", ""]
        lines += [f"- {k}: {v:+.4f}" for k, v in result.regression.items()]
    return lines
