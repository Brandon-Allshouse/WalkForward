"""Feature store: build per symbol, decision grid, labels, membership, panel, manifest, reload."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pandas as pd
import pytest

from tests.features.conftest import CAL, SESSIONS, noisy_bars
from walkforward.config import load_system_config
from walkforward.data.corporate_actions import CacheMissError
from walkforward.features import store as store_mod
from walkforward.features.base import Kind
from walkforward.features.compute import Membership
from walkforward.features.registry import FeatureSet, FeatureSetConfig
from walkforward.features.store import DatasetBuilder, FeatureStore

REPO = Path(__file__).resolve().parents[2]
END = date(2027, 2, 26)


def fake_ctx(tmp_path: Path, symbols: dict[str, pd.DataFrame]) -> SimpleNamespace:
    def get_bars(
        syms: list[str], start: Any, end: Any, timeframe: Any, *, feed: Any, offline: bool
    ) -> pd.DataFrame:
        parts = []
        for s in syms:
            if s in symbols:
                df = symbols[s].drop(columns=["adj_factor"]).copy()
                df["symbol"] = s
                parts.append(df.set_index("symbol", append=True))
        return pd.concat(parts) if parts else pd.DataFrame()

    cache = SimpleNamespace(get_bars=get_bars, snapshot_hash=lambda *a: "d" * 64)
    actions = SimpleNamespace(read=lambda syms: pd.DataFrame())
    return SimpleNamespace(cache=cache, actions=actions, calendar=CAL, root=tmp_path)


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    monkeypatch.setattr(store_mod, "adjustment_factor", lambda ctx, bars, *a: np.ones(len(bars)))
    system = load_system_config(REPO / "configs" / "system.yaml")
    system = system.model_copy(
        update={"universe": system.universe.model_copy(update={"core": ["SPY", "AAA"]})}
    )
    data = {"SPY": noisy_bars(1, 30), "AAA": noisy_bars(2, 30)}
    cfg = FeatureSetConfig.model_validate(
        {"name": "t", "kind": "intraday", "symbols": "core", "start": SESSIONS[0],
         "features": ["ret_15m", "rv_30m", "rank_ret_60m", "ret_60m_vs_spy", "minute_of_session"]}
    )  # fmt: skip
    fset = FeatureSet(cfg)
    st = FeatureStore(tmp_path / "features")
    logs: list[str] = []
    builder = DatasetBuilder(fake_ctx(tmp_path, data), system, fset, st, end=END, log=logs.append)  # type: ignore[arg-type]
    return builder, fset, st, logs


def test_build_and_load(setup) -> None:  # type: ignore[no-untyped-def]
    builder, fset, st, logs = setup
    report = builder.build()
    assert report.symbols == 2
    assert report.built == 2
    assert len(logs) == 2
    panel = st.load(fset)
    assert list(panel.index.names) == ["timestamp", "symbol"]
    assert set(fset.names) <= set(panel.columns)
    assert "ret_60m" not in panel.columns  # helper only
    assert {"label_15m", "label_30m", "label_60m", "label_close", "label_tb_60m", "label_end_15m"} <= set(
        panel.columns
    )
    minutes = panel["minute_of_session"].to_numpy()
    assert set(((minutes + 1) % 15).tolist()) == {0}  # every 15 minutes
    assert minutes.min() == 14  # 09:45 decision (bar 09:44)
    assert minutes.max() <= 374  # the last decision leaves 15 minutes
    assert panel.loc[pd.IndexSlice[:, "SPY"], "ret_60m_vs_spy"].dropna().abs().max() == 0
    manifest = st.manifest(fset)
    assert manifest["rows"] == len(panel)
    assert manifest["features"] == fset.names
    assert manifest["label_cost"] == pytest.approx(0.0008)
    assert "rows" in report.line()
    again = builder.build()
    assert again.reused == 2  # resumable: symbol files are reused
    part = st.load(fset, start=SESSIONS[5], end=SESSIONS[6], columns=["ret_15m"])
    days = set(pd.DatetimeIndex(part.index.get_level_values("timestamp")).tz_convert("America/New_York").date)
    assert days == {SESSIONS[5], SESSIONS[6]}


def test_label_cost_override(setup, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    """A set's own round-trip cost replaces the system's: labels move by exactly the difference."""
    builder, fset, st, _ = setup
    assert store_mod.label_cost(fset, builder.system) == pytest.approx(0.0008)  # 2 x 4 bps x 1.0
    builder.build()
    base = st.load(fset)
    cfg = fset.config.model_copy(update={"name": "t4", "label_round_trip_bps": 4.0})
    cheap = FeatureSet(cfg)
    assert store_mod.label_cost(cheap, builder.system) == pytest.approx(0.0004)
    other = DatasetBuilder(builder.ctx, builder.system, cheap, st, end=END)
    other.build()
    assert st.manifest(cheap)["label_cost"] == pytest.approx(0.0004)
    four = st.load(cheap)
    for h in ("15m", "30m", "60m", "close"):
        diff = (four[f"label_{h}"] - base[f"label_{h}"]).dropna()
        assert len(diff) > 0
        assert np.allclose(diff, 0.0004)  # 8 bps -> 4 bps: net labels rise by 4 bps
    assert four["label_tb_60m"].equals(base["label_tb_60m"])  # the barrier label has no cost
    assert four["ret_15m"].equals(base["ret_15m"])  # features don't depend on the cost


def test_manifest_missing_and_empty(setup, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    builder, fset, st, _ = setup
    with pytest.raises(FileNotFoundError, match="not built"):
        st.load(fset)
    assert builder.symbol_rows("NOPE").empty
    builder.membership.always = {"NOPE"}
    with pytest.raises(ValueError, match="no rows"):
        builder.build()


def test_extra_labels_join_the_panel(setup) -> None:  # type: ignore[no-untyped-def]
    builder, fset, st, _ = setup
    builder.build()
    full = st.load(fset)
    # a store built before the 30-minute horizon existed: the panel has no label_30m
    old = full.drop(columns=["label_30m", "label_end_30m"])
    old.to_parquet(st.panel_path(fset))
    assert "label_30m" not in st.load(fset).columns
    assert st.extra_labels(fset) == {}
    path = builder.build_labels("30m", {"30m": 30})
    assert path == st.label_path(fset, "30m")
    assert set(st.extra_labels(fset)) == {"label_30m", "label_end_30m"}
    got = st.load(fset, columns=["ret_15m", "label_30m", "label_end_30m"])
    assert list(got.columns) == ["ret_15m", "label_30m", "label_end_30m"]
    assert len(got) == len(full)
    pd.testing.assert_series_equal(got["label_30m"], full["label_30m"])
    pd.testing.assert_series_equal(got["label_end_30m"], full["label_end_30m"])
    everything = st.load(fset)
    assert {"label_30m", "label_15m"} <= set(everything.columns)
    assert len(st.load(fset, columns=["ret_15m"]).columns) == 1  # sidecars only when asked for
    window = st.load(fset, start=SESSIONS[5], end=SESSIONS[5], columns=["label_30m"])
    assert 0 < len(window) < len(full)


def test_traded_labels_join_the_panel(setup) -> None:  # type: ignore[no-untyped-def]
    builder, fset, st, _ = setup
    builder.build()
    builder.build_labels("15m_traded", {}, ["15m_traded"])
    got = st.load(fset, columns=["label_15m", "label_15m_traded", "label_end_15m_traded"])
    assert got["label_15m_traded"].notna().any()
    assert (got["label_15m_traded"].notna() & got["label_15m"].isna()).sum() == 0


def test_labels_name_symbols_without_bars(setup, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    builder, fset, st, _ = setup
    builder.build()
    stored = builder._minute
    lines: list[str] = []
    builder.log = lines.append

    def minute(symbol: str, span: tuple[date, date] | None = None) -> object:
        if symbol == "SPY":
            raise CacheMissError("not stored")
        return stored(symbol, span)

    monkeypatch.setattr(builder, "_minute", minute)
    builder.build_labels("15m_traded", {}, ["15m_traded"])
    assert lines[-1] == "no labels for 1 symbols, bars not stored: SPY"
    got = st.load(fset, columns=["label_15m_traded"])["label_15m_traded"]
    assert got.xs("SPY", level="symbol").isna().all()
    assert got.notna().any()


def test_extra_labels_refuse_mismatches(setup) -> None:  # type: ignore[no-untyped-def]
    builder, *_ = setup
    with pytest.raises(FileNotFoundError, match="not built"):
        builder.build_labels("30m", {"30m": 30})
    builder.build()
    builder.cost = 0.002
    with pytest.raises(ValueError, match="label cost"):
        builder.build_labels("30m", {"30m": 30})
    builder.cost = 0.0008
    builder.membership.always = {"NOPE"}
    with pytest.raises(ValueError, match="no rows"):
        builder.build_labels("30m", {"30m": 30})
    builder.fset = SimpleNamespace(kind=Kind.DAILY)
    with pytest.raises(ValueError, match="intraday"):
        builder.build_labels("1d", {"1d": 1})


def test_membership_is_point_in_time() -> None:
    uni = pd.DataFrame(
        {
            "effective_date": [date(2027, 1, 4), date(2027, 1, 4), date(2027, 2, 1)],
            "symbol": ["AAA", "BBB", "CCC"],
        }
    )
    m = Membership(uni, {"SPY"})
    assert m.members(date(2027, 1, 3)) == {"SPY"}
    assert m.members(date(2027, 1, 20)) == {"SPY", "AAA", "BBB"}
    assert m.members(date(2027, 2, 2)) == {"SPY", "CCC"}
    assert m.symbols_between(date(2027, 1, 5), date(2027, 1, 30)) == ["AAA", "BBB", "SPY"]
    assert m.symbols_between(date(2027, 2, 5), date(2027, 3, 1)) == ["CCC", "SPY"]
    first, last = date(2027, 1, 10), date(2027, 3, 1)
    assert m.span("SPY", first, last) == (first, last)
    assert m.span("AAA", first, last) == (first, date(2027, 1, 31))
    assert m.span("CCC", first, last) == (date(2027, 2, 1), last)
    assert m.span("AAA", date(2027, 2, 5), last) is None
    assert m.span("ZZZ", first, last) is None


def test_rows_outside_membership_are_dropped(setup) -> None:  # type: ignore[no-untyped-def]
    builder, *_ = setup
    builder.membership = Membership(
        pd.DataFrame({"effective_date": [SESSIONS[10]], "symbol": ["AAA"]}), {"SPY"}
    )
    rows = builder.symbol_rows("AAA")
    first = pd.DatetimeIndex(rows.index).tz_convert("America/New_York").date.min()
    assert first == SESSIONS[10]


def test_daily_set_builds(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from tests.features.test_daily import bars as daily_bars

    monkeypatch.setattr(store_mod, "adjustment_factor", lambda ctx, bars, *a: np.ones(len(bars)))
    system = load_system_config(REPO / "configs" / "system.yaml")
    system = system.model_copy(
        update={"universe": system.universe.model_copy(update={"core": ["SPY", "AAA"]})}
    )
    rng = np.random.default_rng(0)
    data = {s: daily_bars(list(50 * np.cumprod(1 + rng.normal(0, 0.01, 260)))) for s in ("SPY", "AAA")}
    cfg = FeatureSetConfig.model_validate(
        {"name": "d", "kind": "daily", "feed": "sip", "symbols": "core", "start": date(2026, 1, 2),
         "features": ["d_ret_1d", "d_rank_ret_5d", "d_mkt_rv_20d"]}
    )  # fmt: skip
    fset = FeatureSet(cfg)
    st = FeatureStore(tmp_path / "features")
    builder = DatasetBuilder(fake_ctx(tmp_path, data), system, fset, st, end=date(2027, 6, 30))  # type: ignore[arg-type]
    assert builder.timeframe.value == "1Day"
    report = builder.build()
    panel = st.load(fset)
    assert report.rows == 2 * 260
    assert {"label_1d", "label_3d", "label_5d", "label_end_5d", "d_rank_ret_5d"} <= set(panel.columns)
    assert panel.loc[pd.IndexSlice[:, "AAA"], "label_1d"].notna().sum() == 258
