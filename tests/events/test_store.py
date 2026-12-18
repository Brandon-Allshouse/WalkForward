"""Where the opening scan's tables live, and reading them back."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from walkforward.events.store import events_path, load_events, load_manifest, table_name


def test_paths_and_round_trip(tmp_path: Path) -> None:
    assert table_name(15) == "opening_15m"
    assert events_path(tmp_path, 15) == tmp_path / "opening_15m.parquet"
    idx = pd.MultiIndex.from_tuples([("A", pd.Timestamp("2027-01-04").date())], names=["symbol", "session"])
    pd.DataFrame({"gap_k": [0.05]}, index=idx).to_parquet(events_path(tmp_path, 15))
    assert load_events(tmp_path, 15)["gap_k"].tolist() == [0.05]
    (tmp_path / "opening_15m.json").write_text(json.dumps({"rows": 1}), encoding="utf-8")
    assert load_manifest(tmp_path, 15) == {"rows": 1}


def test_missing(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="wf events scan --minutes 5"):
        load_events(tmp_path, 5)
    assert load_manifest(tmp_path, 5) == {}
