"""In-fold feature selection, clustered importance and stability (SPEC §6.2).

- **In-fold selection**: features are filtered on the training fold only (here: too many missing
  values), never on the full dataset.
- **Clustered importance** (López de Prado): correlated features are grouped by hierarchical
  clustering on `1 - |Spearman correlation|` of the training data, and importance is reported per
  cluster, so near-duplicates neither hide nor inflate each other.
- **Stability**: a feature that's important in one window and useless in the next is noise; the
  stability score is the mean rank correlation of importances between consecutive windows.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.spatial.distance import squareform


def usable_features(X: pd.DataFrame, max_missing: float) -> list[str]:
    """Columns of the training fold with at most `max_missing` missing and some variation."""
    missing = X.isna().mean()
    varies = X.nunique(dropna=True) > 1
    return [c for c in X.columns if missing[c] <= max_missing and bool(varies[c])]


def feature_clusters(
    X: pd.DataFrame, threshold: float = 0.3, sample: int = 50_000, seed: int = 0
) -> dict[str, int]:
    """Cluster id per feature: features closer than `threshold` (1 - |rho|) end up together."""
    cols = list(X.columns)
    if len(cols) < 2:
        return dict.fromkeys(cols, 1)
    data = X.sample(min(sample, len(X)), random_state=seed) if len(X) > sample else X
    rho = data.rank().corr().fillna(0.0).to_numpy()
    dist = 1 - np.abs(rho)
    np.fill_diagonal(dist, 0.0)
    dist = np.clip((dist + dist.T) / 2, 0, None)
    tree = linkage(squareform(dist, checks=False), method="average")
    labels = fcluster(tree, t=threshold, criterion="distance")
    return {c: int(k) for c, k in zip(cols, labels, strict=True)}


def clustered_importance(importance: pd.Series, clusters: dict[str, int]) -> pd.DataFrame:
    """Importance summed per cluster (share of the total), with the cluster's members."""
    df = pd.DataFrame({"importance": importance, "cluster": pd.Series(clusters)}).dropna()
    total = df["importance"].sum()
    out = df.groupby("cluster").agg(
        importance=("importance", "sum"), members=("importance", lambda s: ", ".join(sorted(s.index)))
    )
    out["share"] = out["importance"] / total if total > 0 else 0.0
    return out.sort_values("importance", ascending=False)


def importance_stability(per_window: pd.DataFrame) -> float:
    """Mean Spearman correlation of feature importances between consecutive windows (rows)."""
    if len(per_window) < 2:
        return float("nan")
    corrs = [
        per_window.iloc[i].rank().corr(per_window.iloc[i + 1].rank()) for i in range(len(per_window) - 1)
    ]
    finite = [c for c in corrs if np.isfinite(c)]
    return float(np.mean(finite)) if finite else float("nan")


def unstable_features(per_window: pd.DataFrame, top: int = 5) -> list[str]:
    """Features in some window's top `top` but in the bottom half of another window."""
    ranks = per_window.rank(axis=1, ascending=False)
    n = per_window.shape[1]
    in_top = (ranks <= top).any(axis=0)
    in_bottom = (ranks > n / 2).any(axis=0)
    return sorted(per_window.columns[in_top & in_bottom])
