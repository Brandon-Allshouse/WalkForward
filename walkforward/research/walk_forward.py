"""Walk-forward retraining of models and their out-of-sample evaluation (SPEC §6.4, §6.5).

For each window (train `train_months`, then predict the next `test_months`, rolling forward):
1. training rows: decisions inside the training window whose label ends before the test window
   starts (purged at the boundary, so no training label overlaps the test period);
2. in-fold feature filter (missing values) and, if the config has a `tune` grid, parameters chosen
   by purged, embargoed k-fold CV inside the training window (mean information coefficient);
3. fit, predict the test window, record the model's feature importances.
The stitched test-window predictions are the out-of-sample result.

**Trade simulation.** Predictions become trades with the §6.5 rule: enter only when the predicted
gross edge exceeds `edge_cost_multiple` x the estimated round-trip cost (labels are already net of
one cost), best predictions first, at most `max_positions` open, `weight` each, held for the label's
horizon. Each trade's return is its label: entry at the next bar's open, exit at the horizon's
close, net of costs: exactly the backtest engine's conventions, evaluated on the stored panel
(the engine can't hold minute bars of a 350-stock universe in memory). Cost stress subtracts extra
cost per trade. Daily returns are the sum of the day's trade returns times their weights.
"""

from __future__ import annotations

import itertools
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date

import numpy as np
import pandas as pd

from walkforward.features.selection import (
    feature_clusters,
    importance_stability,
    unstable_features,
    usable_features,
)
from walkforward.models.base import Model
from walkforward.models.registry import ModelConfig, TradeRules, build_model
from walkforward.research.purged_cv import purged_kfold
from walkforward.research.splits import Window, walk_forward_windows

NY = "America/New_York"


def session_dates(index: pd.Index) -> np.ndarray:
    ts = pd.DatetimeIndex(index.get_level_values("timestamp"))
    return np.asarray(ts.tz_convert(NY).date)


def information_coefficient(pred: pd.Series, label: pd.Series) -> pd.Series:
    """Spearman correlation of predictions with labels across symbols, per timestamp."""
    df = pd.DataFrame({"p": pred, "y": label}).dropna()
    if df.empty:
        return pd.Series(dtype=float)
    ranks = df.groupby(level="timestamp").rank()
    counts = df.groupby(level="timestamp")["p"].transform("size")
    r = ranks[counts >= 3]
    if r.empty:
        return pd.Series(dtype=float)
    g = r.groupby(level="timestamp")
    dp = r["p"] - g["p"].transform("mean")
    dy = r["y"] - g["y"].transform("mean")
    by = r.index.get_level_values("timestamp")
    cov = (dp * dy).groupby(by).sum()
    var = (dp**2).groupby(by).sum() * (dy**2).groupby(by).sum()
    ic: pd.Series = cov / np.sqrt(var.where(var > 0))
    return ic


@dataclass
class Simulation:
    trades: pd.DataFrame  # timestamp, symbol, pred, ret, weight
    daily: pd.Series  # daily portfolio return, every session of the period (0 without trades)


def simulate(
    frame: pd.DataFrame,
    rules: TradeRules,
    cost: float,
    sessions: Sequence[date],
    *,
    extra_cost: float = 0.0,
    max_entries_per_session: int | None = None,
) -> Simulation:
    """Trades from `frame` (index [timestamp, symbol]; columns pred, label, label_end).

    With `rules.long_only` off, a symbol is also shorted when its predicted gross return is below
    -k x cost, i.e. `pred < -(k + 1) x cost` (labels are long returns net of one cost); the short's
    return is `-label - 2 x cost` (the gross move reversed, one cost). Longs and shorts share the
    slots, the largest predicted edge first.

    `max_entries_per_session` is a cash account's limit: a sale's proceeds settle the next day, so a
    session's buys can't exceed the cash it started with (first come, first served)."""
    k = rules.edge_cost_multiple
    df = frame.dropna(subset=["pred", "label"])
    edge = df["pred"] - (k - 1) * cost  # a long's predicted edge above its bar
    short_edge = -df["pred"] - (k + 1) * cost
    side = pd.Series(1, index=df.index)
    if not rules.long_only:
        side = side.where(edge >= short_edge, -1)
        edge = edge.where(side > 0, short_edge)
    df = df.assign(edge=edge, side=side)
    df = df[df["edge"] > 0].sort_index()
    trades = []
    open_until: dict[str, pd.Timestamp] = {}
    session: date | None = None
    entries = 0  # this session's
    for ts, group in df.groupby(level="timestamp", sort=True):
        stamp = pd.Timestamp(str(ts))
        open_until = {s: e for s, e in open_until.items() if e > stamp}
        slots = rules.max_positions - len(open_until)
        if max_entries_per_session is not None:
            today = stamp.tz_convert(NY).date()
            if today != session:
                session, entries = today, 0
            slots = min(slots, max_entries_per_session - entries)
        if slots <= 0:
            continue
        g = group.droplevel("timestamp").sort_values("edge", ascending=False)
        g = g[~g.index.isin(list(open_until))].head(slots)
        entries += len(g)
        for symbol, row in g.iterrows():
            open_until[str(symbol)] = pd.Timestamp(row["label_end"])
            label = float(row["label"])
            ret = label if row["side"] > 0 else -label - 2 * cost
            trades.append((stamp, symbol, float(row["pred"]), ret - extra_cost, int(row["side"])))
    t = pd.DataFrame(trades, columns=["timestamp", "symbol", "pred", "ret", "side"])
    t["weight"] = rules.weight
    days = pd.Index(sorted(sessions), name="session")
    if t.empty:
        return Simulation(t, pd.Series(0.0, index=days))
    t["session"] = pd.DatetimeIndex(t["timestamp"]).tz_convert(NY).date
    daily = (t["ret"] * t["weight"]).groupby(t["session"]).sum().reindex(days, fill_value=0.0)
    return Simulation(t, daily)


@dataclass
class WindowResult:
    window: Window
    params: dict[str, object]
    features: list[str]
    train_rows: int
    test_rows: int
    importance: pd.Series
    model: Model


@dataclass
class WalkForwardResult:
    predictions: pd.DataFrame  # index [timestamp, symbol]: pred, label, label_end
    windows: list[WindowResult] = field(default_factory=list)

    @property
    def importances(self) -> pd.DataFrame:
        """Rows: windows; columns: features (normalized to sum 1 per window)."""
        rows = []
        for w in self.windows:
            total = w.importance.sum()
            rows.append(w.importance / total if total > 0 else w.importance)
        return pd.DataFrame(rows).fillna(0.0)

    @property
    def stability(self) -> float:
        return importance_stability(self.importances)

    def unstable(self) -> list[str]:
        return unstable_features(self.importances) if len(self.windows) > 1 else []


def _ic_score(model: Model, X: pd.DataFrame, y: pd.Series) -> float:
    ic = information_coefficient(pd.Series(model.predict(X), index=X.index), y)
    return float(ic.mean()) if len(ic) else float("-inf")


def choose_params(config: ModelConfig, X: pd.DataFrame, y: pd.Series, ends: pd.Series) -> dict[str, object]:
    """Best `tune` grid point by purged, embargoed k-fold CV on the training window (mean IC)."""
    if not config.tune:
        return dict(config.params)
    keys = sorted(config.tune)
    times = pd.DatetimeIndex(X.index.get_level_values("timestamp"))
    folds = purged_kfold(
        times, pd.DatetimeIndex(ends), config.cv_folds, pd.Timedelta(minutes=config.embargo_minutes)
    )
    best, best_score = dict(config.params), float("-inf")
    for combo in itertools.product(*(config.tune[k] for k in keys)):
        params = {**config.params, **dict(zip(keys, combo, strict=True))}
        scores = []
        for fold in folds:
            if len(fold.train) == 0 or len(fold.test) == 0:
                continue
            m = build_model(config.model, params, config.seed)
            m.fit(X.iloc[fold.train], y.iloc[fold.train])
            scores.append(_ic_score(m, X.iloc[fold.test], y.iloc[fold.test]))
        score = float(np.mean(scores)) if scores else float("-inf")
        if score > best_score:
            best, best_score = params, score
    return best


def walk_forward(
    panel: pd.DataFrame,
    features: Sequence[str],
    config: ModelConfig,
    start: date,
    end: date,
    *,
    log: Callable[[str], None] = lambda _: None,
) -> WalkForwardResult:
    """Train/predict over rolling windows; `panel` has the features and `label_<h>` / `label_end_<h>`."""
    label, label_end = f"label_{config.label}", f"label_end_{config.label}"
    wf = config.walk_forward
    windows = walk_forward_windows(start, end, wf.train_months, wf.test_months)
    if not windows:
        raise ValueError(f"no walk-forward window fits {start}..{end} with {wf.train_months} training months")
    days = session_dates(panel.index)
    ends = pd.DatetimeIndex(panel[label_end])
    has_label = panel[label].notna().to_numpy()
    preds = []
    results = []
    for w in windows:
        test_start = pd.Timestamp(w.test_start, tz=NY).tz_convert("UTC")
        train = (days >= w.train_start) & (days <= w.train_end) & has_label & (ends < test_start)
        test = (days >= w.test_start) & (days <= w.test_end)
        if not train.any() or not test.any():
            continue
        X = panel.loc[train, list(features)]
        cols = usable_features(X, config.max_missing)
        X, y = X[cols], panel.loc[train, label]
        params = choose_params(config, X, y, panel.loc[train, label_end])
        model = build_model(config.model, params, config.seed).fit(X, y)
        Xt = panel.loc[test, cols]
        preds.append(pd.DataFrame({"pred": model.predict(Xt), "label": panel.loc[test, label],
                                   "label_end": panel.loc[test, label_end]}, index=Xt.index))  # fmt: skip
        results.append(
            WindowResult(w, params, cols, int(train.sum()), int(test.sum()), model.importance(), model)
        )
        log(f"{w.test_start}..{w.test_end}: trained on {int(train.sum()):,} rows, {len(cols)} features")
    if not preds:
        raise ValueError("no window had both training and test rows")
    return WalkForwardResult(pd.concat(preds).sort_index(), results)


def clusters_for(panel: pd.DataFrame, features: Sequence[str]) -> dict[str, int]:
    return feature_clusters(panel[list(features)].astype(float))
