"""Phase-averaged results of several runs (hand-computed on three sessions)."""

from __future__ import annotations

import json
import math
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from walkforward.research.phases import (
    group_differences,
    load_run,
    main,
    paired_difference,
    phase_average,
    returns_from_equity,
    series_stats,
)

DAYS = pd.Index([date(2024, 1, 2), date(2024, 1, 3), date(2024, 1, 4)], name="session")
BENCH = [0.01, 0.01, -0.01]


def _run(strategy: list[float], bench: list[float] = BENCH, days: pd.Index = DAYS) -> pd.DataFrame:
    return pd.DataFrame({"strategy": strategy, "benchmark": bench}, index=days)


def _sharpe(values: list[float]) -> float:
    m = sum(values) / len(values)
    sd = math.sqrt(sum((v - m) ** 2 for v in values) / (len(values) - 1))
    return m / sd * math.sqrt(252)


def test_phase_average_hand_computed() -> None:
    a, b = [0.01, -0.02, 0.03], [0.03, 0.00, -0.01]
    res = phase_average({"A": _run(a), "B": _run(b)})
    # The book is the mean of the two runs' returns on each session: 0.02, -0.01, 0.01.
    assert res.book_returns.tolist() == pytest.approx([0.02, -0.01, 0.01])
    assert res.book.sharpe == pytest.approx(_sharpe([0.02, -0.01, 0.01]))
    assert res.book.sharpe == pytest.approx((0.02 / 3) / math.sqrt(0.00046667 / 2) * math.sqrt(252), rel=1e-4)
    assert res.book.cagr == pytest.approx((1.02 * 0.99 * 1.01) ** (252 / 3) - 1)
    assert res.book.max_drawdown == pytest.approx(-0.01)  # 1.02 -> 1.0098
    # cov(book, bench) = -6.667e-5 / 2, var(bench) = 2.6667e-4 / 2: beta -0.25.
    assert res.book.beta == pytest.approx(-0.25)
    assert res.book.sessions == 3
    sa, sb = _sharpe(a), _sharpe(b)
    assert res.runs["A"].sharpe == pytest.approx(sa)
    assert res.runs["B"].sharpe == pytest.approx(sb)
    sp = res.spread["sharpe"]
    assert (sp.mean, sp.min, sp.max) == pytest.approx(((sa + sb) / 2, sa, sb))
    assert sp.spread == pytest.approx(sb - sa)
    dd = res.spread["max_drawdown"]
    assert dd.min == pytest.approx(-0.02)  # A: 1.01 -> 0.9898
    assert dd.max == pytest.approx(-0.01)  # B: 1.03 -> 1.03 -> 1.0197
    assert res.benchmark.beta == pytest.approx(1.0)
    assert res.benchmark.corr == pytest.approx(1.0)


def test_paired_difference_hand_computed() -> None:
    a = pd.Series([0.02, 0.00, 0.03, 0.01])
    d = paired_difference(a, pd.Series([0.01, 0.01, 0.01, 0.01]), lags=1)
    # d = 100, -100, 200, 0 bps: mean 50. Residuals 50, -150, 150, -50: squares sum to 50,000; neighbours'
    # products -7,500 - 22,500 - 7,500 = -37,500, weight 1/2, twice: 50,000 - 37,500 = 12,500 over 4 x 3.
    assert d.mean_bps == pytest.approx(50.0)
    assert d.tstat == pytest.approx(50.0 / math.sqrt(12_500 / 12))
    assert d.sessions == 4
    assert math.isnan(paired_difference(a, a).tstat)  # no variation, no t
    assert math.isnan(paired_difference(a[:1], a[:1]).mean_bps)
    with pytest.raises(ValueError, match="share their sessions"):
        paired_difference(a, a[:3])


def test_group_differences_first_half_minus_second() -> None:
    a, b = [0.01, -0.02, 0.03], [0.03, 0.00, -0.01]
    runs = {"A1": _run(a), "A2": _run(b), "B1": _run([0.0] * 3), "B2": _run([0.02, 0.0, 0.0])}
    got = group_differences(runs)
    # Books 0.02, -0.01, 0.01 and 0.01, 0, 0: differences 100, -100, 100 bps.
    assert got["all sessions"].mean_bps == pytest.approx(100 / 3)
    assert (got["earlier half"].sessions, got["later half"].sessions) == (1, 2)
    assert got["later half"].mean_bps == pytest.approx(0.0)
    assert group_differences({"A": _run(a), "B": _run(b), "C": _run(a)}) == {}


def test_phase_average_is_causal() -> None:
    """Truncation: the book up to session t uses only returns up to t."""
    a, b, c = [0.01, -0.02, 0.03], [0.03, 0.00, -0.01], [-0.01, 0.02, 0.00]
    full = phase_average({"A": _run(a), "B": _run(b), "C": _run(c)}).book_returns
    for k in (2, 3):
        cut = DAYS[:k]
        part = phase_average(
            {n: _run(r[:k], BENCH[:k], cut) for n, r in (("A", a), ("B", b), ("C", c))}
        ).book_returns
        pd.testing.assert_series_equal(part, full.iloc[:k])


def test_phase_average_refuses_mismatched_runs() -> None:
    with pytest.raises(ValueError, match="at least two"):
        phase_average({"A": _run([0.0, 0.0, 0.0])})
    other_days = pd.Index([date(2024, 1, 2), date(2024, 1, 3), date(2024, 1, 5)], name="session")
    with pytest.raises(ValueError, match="different sessions"):
        phase_average({"A": _run([0.0] * 3), "B": _run([0.0] * 3, days=other_days)})
    with pytest.raises(ValueError, match="different benchmark"):
        phase_average({"A": _run([0.0] * 3), "B": _run([0.0] * 3, bench=[0.0, 0.01, -0.01])})


def test_series_stats_edge_cases() -> None:
    with pytest.raises(ValueError, match="share their sessions"):
        series_stats(pd.Series([0.0], index=DAYS[:1]), pd.Series([0.0, 0.0], index=DAYS[:2]))
    flat = series_stats(pd.Series([0.0, 0.0], index=DAYS[:2]), pd.Series([0.0, 0.0], index=DAYS[:2]))
    assert flat.sharpe == 0.0
    assert math.isnan(flat.beta)
    assert math.isnan(flat.corr)
    assert flat.max_drawdown == 0.0


def test_returns_from_equity_measures_first_session_from_start() -> None:
    eq = pd.DataFrame({"strategy": [101.0, 99.99], "benchmark": [100.0, 102.0]}, index=DAYS[:2])
    r = returns_from_equity(eq, 100.0)
    assert r["strategy"].tolist() == pytest.approx([0.01, -0.01])
    assert r["benchmark"].tolist() == pytest.approx([0.0, 0.02])


def _store(root: Path, run_id: str, strategy: list[float], start: float | None = 100.0) -> None:
    folder = root / run_id
    folder.mkdir(parents=True)
    eq = pd.DataFrame({"strategy": strategy, "benchmark": [100.0, 101.0, 99.99]}, index=DAYS)
    eq.to_parquet(folder / "daily_equity.parquet")
    if start is not None:
        (folder / "resolved_config.json").write_text(json.dumps({"portfolio": {"starting_cash": start}}))


def test_load_run_and_main(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _store(tmp_path, "r1", [101.0, 99.99, 102.9897])
    _store(tmp_path, "r2", [100.0, 102.0, 102.0], start=None)  # no config: the first session is the start
    r1 = load_run("r1", tmp_path)
    assert r1["strategy"].tolist() == pytest.approx([0.01, -0.01, 0.03])
    assert r1["benchmark"].tolist() == pytest.approx([0.0, 0.01, -0.01])
    r2 = load_run("r2", tmp_path)
    assert r2["strategy"].tolist() == pytest.approx([0.0, 0.02, 0.0])
    assert main(["r1", "r2", "--runs-dir", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "phase-averaged book (2)" in out
    assert "benchmark (SPY)" in out
    assert "sharpe" in out
    assert "max_drawdown" in out
    assert "first half of runs - second" in out


def test_load_run_errors(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(FileNotFoundError, match="no stored daily equity"):
        load_run("missing", tmp_path)
    folder = tmp_path / "bad"
    folder.mkdir()
    pd.DataFrame({"strategy": [1.0]}, index=DAYS[:1]).to_parquet(folder / "daily_equity.parquet")
    with pytest.raises(ValueError, match="missing columns"):
        load_run("bad", tmp_path)
    assert main(["missing", "bad", "--runs-dir", str(tmp_path)]) == 1
    assert "error:" in capsys.readouterr().err
