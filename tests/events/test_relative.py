"""Relative gaps: the sector map, hand-computed residuals and trailing beta, and no lookahead (truncation)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from tests.events.test_opening import CAL
from walkforward.config import load_system_config
from walkforward.events.relative import (
    GAP_COLUMN,
    REFERENCE,
    RELATIVE_COLUMNS,
    RelativeGapConfig,
    after_known,
    load_relative_config,
    reference_gap,
    relative_gaps,
    trailing_beta,
)

REPO = Path(__file__).resolve().parents[2]
DAYS = CAL.sessions(date(2027, 1, 4), date(2027, 1, 8))  # Mon..Fri
CFG = RelativeGapConfig(market="SPY", beta_lookback=2, sectors={"XLK": ["XLK", "A"]})


def scan_table(rows: dict[str, list[float]], flagged: dict[str, list[bool]] | None = None) -> pd.DataFrame:
    """A scan table indexed [symbol, session] with `gap_k` per symbol over DAYS (NaN: no row that day)."""
    parts = []
    for symbol, gaps in rows.items():
        flags = (flagged or {}).get(symbol, [False] * len(gaps))
        for d, g, f in zip(DAYS, gaps, flags, strict=True):
            if np.isfinite(g):
                parts.append({"symbol": symbol, "session": d, "gap_k": g, "flagged": f})
    return pd.DataFrame(parts).set_index(["symbol", "session"]).sort_index()


def value(df: pd.DataFrame, symbol: str, day: date, column: str) -> float:
    return float(df[column].to_dict()[(symbol, day)])


def test_config_and_sector_of() -> None:
    assert CFG.sector_of("A") == "XLK"
    assert CFG.sector_of("ZZZ") == "SPY"  # unmapped: the market
    with pytest.raises(ValueError, match="two sectors"):
        RelativeGapConfig(sectors={"XLK": ["A"], "XLF": ["A"]})


def test_repo_map() -> None:
    """The shipped map: each symbol in one sector, every sector a cached core ETF, the market the benchmark."""
    cfg = load_relative_config(REPO / "configs" / "events" / "relative_gaps.yaml")
    system = load_system_config(REPO / "configs" / "system.yaml")
    assert set(cfg.sectors) <= set(system.universe.core)
    assert cfg.market == system.research.benchmark == "SPY"
    assert cfg.sector_of("NVDA") == "XLK"
    assert cfg.sector_of("JPM") == "XLF"
    assert cfg.sector_of("GOOGL") == "SPY"  # communication services: no XLC cached
    for etf in cfg.sectors:
        assert cfg.sector_of(etf) == etf  # an ETF's own residual is 0


def test_trailing_beta_hand_computed() -> None:
    x = pd.Series([0.01, -0.02, 0.03, 0.01, np.nan, 0.02, -0.01])
    y = 2 * x + pd.Series([0.0, 0.0, 0.0, 0.003, 0.0, 0.0, 0.0])
    beta = trailing_beta(y, x, lookback=2)
    assert beta.iloc[:2].isna().all()  # two earlier rows are needed
    assert beta.iloc[2] == pytest.approx(2.0)  # rows 0-1 (exactly y = 2x)
    assert beta.iloc[3] == pytest.approx(2.0)  # rows 1-2
    # rows 2-3: y 0.06 -> 0.023, x 0.03 -> 0.01: slope (-0.037) / (-0.02) = 1.85
    assert beta.iloc[4] == pytest.approx(1.85)
    assert beta.iloc[5] == pytest.approx(1.85)  # row 4 has no x: still rows 2-3
    assert beta.iloc[6] == pytest.approx((0.04 - 0.023) / (0.02 - 0.01))  # rows 3 and 5: 1.7


def test_relative_gaps_hand_computed() -> None:
    table = scan_table(
        {
            "SPY": [0.01, -0.01, 0.0, 0.02, 0.01],
            "XLK": [0.02, -0.02, np.nan, 0.01, 0.03],  # no XLK row on Wednesday
            "A": [0.05, -0.03, 0.04, 0.03, 0.08],
            "Z": [0.02, 0.0, 0.01, 0.04, 0.00],  # unmapped: compared to SPY
        }
    )
    out = relative_gaps(table, CFG)
    assert list(out.columns[-len(RELATIVE_COLUMNS) :]) == RELATIVE_COLUMNS
    assert value(out, "A", DAYS[0], "resid_mkt") == pytest.approx(0.04)
    assert value(out, "A", DAYS[0], "resid_sec") == pytest.approx(0.03)
    assert np.isnan(value(out, "A", DAYS[2], "resid_sec"))  # no sector gap: no residual made up
    assert value(out, "A", DAYS[2], "resid_mkt") == pytest.approx(0.04)
    assert value(out, "Z", DAYS[3], "resid_sec") == pytest.approx(0.02)  # Z's reference is SPY
    assert out["sector"].to_dict()[("Z", DAYS[0])] == "SPY"
    assert out["sector"].to_dict()[("A", DAYS[0])] == "XLK"
    assert value(out, "XLK", DAYS[1], "resid_sec") == 0.0
    # A's beta on XLK, previous 2 sessions with both: Mon/Tue -> (0.05 - -0.03) / (0.02 - -0.02) = 2
    assert np.isnan(value(out, "A", DAYS[1], "beta_sec"))
    assert value(out, "A", DAYS[2], "beta_sec") == pytest.approx(2.0)
    assert value(out, "A", DAYS[3], "beta_sec") == pytest.approx(2.0)  # Wednesday had no XLK gap
    # Friday: Tue and Thu -> (0.03 - -0.03) / (0.01 - -0.02) = 2; residual 0.08 - 2 x 0.03
    assert value(out, "A", DAYS[4], "beta_sec") == pytest.approx(2.0)
    assert value(out, "A", DAYS[4], "resid_beta") == pytest.approx(0.02)


def test_flagged_sessions_stay_out_of_the_beta() -> None:
    table = scan_table(
        {"XLK": [0.01, 0.02, 0.03, 0.01, 0.02], "A": [0.02, 0.5, 0.06, 0.02, 0.0], "SPY": [0.0] * 5},
        flagged={"A": [False, True, False, False, False]},  # Tuesday: a spin-off's fake +50%
    )
    out = relative_gaps(table, CFG)
    assert np.isnan(value(out, "A", DAYS[2], "beta_sec"))  # only Monday is usable before Wednesday
    assert value(out, "A", DAYS[3], "beta_sec") == pytest.approx(2.0)  # Mon and Wed: (0.06-0.02)/(0.03-0.01)


def test_no_lookahead_truncation() -> None:
    """Every row equals the row computed from the table cut after its session (same-session reference
    gaps are known at the same `known_at`; the beta uses earlier sessions only)."""
    rng = np.random.default_rng(3)
    rows = {s: list(rng.normal(0, 0.02, len(DAYS))) for s in ("SPY", "XLK", "A", "Z")}
    table = scan_table(rows)
    full = relative_gaps(table, CFG)
    for d in DAYS:
        days = table.index.get_level_values("session")
        cut = relative_gaps(table[np.asarray(days <= d)], CFG)
        mine = cut[np.asarray(cut.index.get_level_values("session") == d)]
        pd.testing.assert_frame_equal(mine, full.loc[mine.index])


def test_missing_market_rows() -> None:
    out = relative_gaps(scan_table({"A": [0.05] * 5}), CFG)  # neither SPY nor XLK scanned
    assert out["gap_mkt"].isna().all()
    assert out["resid_sec"].isna().all()


def test_reference_gap() -> None:
    rows = pd.DataFrame({"gap_k": [0.05, 0.04], "resid_mkt": [0.04, 0.05], "resid_sec": [0.03, np.nan]})
    assert reference_gap(rows, "raw").tolist() == [0.0, 0.0]
    assert reference_gap(rows, "market").tolist() == pytest.approx([0.01, -0.01])
    sector = reference_gap(rows, "sector")
    assert sector.name == REFERENCE
    assert sector.iloc[0] == pytest.approx(0.02)
    assert np.isnan(sector.iloc[1])
    assert GAP_COLUMN["sector_beta"] == "resid_beta"


def test_after_known_only_from_known_at() -> None:
    open_ = CAL.open_close(DAYS[0])[0]
    stamps = [open_ + pd.Timedelta(minutes=m) for m in (0, 14, 15, 16)]
    stamps += [CAL.open_close(DAYS[1])[0] + pd.Timedelta(minutes=20)]
    bars = pd.DataFrame(
        {"close": 1.0},
        index=pd.MultiIndex.from_arrays([stamps, ["A"] * 5], names=["timestamp", "symbol"]),
    )
    rows = pd.DataFrame(
        {"known_at": [open_ + pd.Timedelta(minutes=15)], "v": [0.02]},
        index=pd.MultiIndex.from_tuples([("A", DAYS[0])], names=["symbol", "session"]),
    )
    got = after_known(bars, rows, rows["v"])
    assert np.isnan(got[:2]).all()  # bars that start before 15 minutes after the open
    assert got[2:4].tolist() == [0.02, 0.02]
    assert np.isnan(got[4])  # a session without a row
    # truncation: the value on a bar doesn't depend on later bars
    for k in range(1, len(bars) + 1):
        part = after_known(bars.iloc[:k], rows, rows["v"])
        np.testing.assert_array_equal(part, got[:k])
