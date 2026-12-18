"""Where the opening scan's tables live and how they're read (no research imports: the runner uses this)."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd


def table_name(minutes: int) -> str:
    return f"opening_{minutes}m"


def events_path(store_dir: Path, minutes: int) -> Path:
    return store_dir / f"{table_name(minutes)}.parquet"


def load_events(store_dir: Path, minutes: int) -> pd.DataFrame:
    """The scan's table, indexed [symbol, session] (raises if it hasn't been built)."""
    path = events_path(store_dir, minutes)
    if not path.exists():
        raise FileNotFoundError(f"no opening scan at {path}: run `wf events scan --minutes {minutes}`")
    return pd.read_parquet(path)


def load_manifest(store_dir: Path, minutes: int) -> dict[str, object]:
    path = store_dir / f"{table_name(minutes)}.json"
    return dict(json.loads(path.read_text(encoding="utf-8"))) if path.exists() else {}
