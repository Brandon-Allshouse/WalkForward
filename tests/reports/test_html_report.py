"""HTML report: sections render from the data given, numbers are formatted, file is self-contained."""

from __future__ import annotations

import math
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from walkforward.reports import html_report


def daily_frame(champion: bool = False) -> pd.DataFrame:
    days = [date(2024, 1, 2) + timedelta(days=i) for i in range(70)]
    rng = np.random.default_rng(0)
    frame = pd.DataFrame(
        {
            "strategy": 100_000 * np.cumprod(1 + rng.normal(0.001, 0.01, 70)),
            "benchmark": 100_000 * np.cumprod(1 + rng.normal(0.0005, 0.01, 70)),
        },
        index=days,
    )
    if champion:
        frame["champion"] = frame["benchmark"] * 1.01
    return frame


def trades() -> pd.DataFrame:
    t0 = pd.Timestamp("2024-01-02 15:00", tz="UTC")
    return pd.DataFrame(
        {
            "symbol": ["A", "B"],
            "side": ["long", "short"],
            "quantity": [10.0, 5.0],
            "entry_time": [t0, t0 + pd.Timedelta(hours=1)],
            "exit_time": [t0 + pd.Timedelta(days=1), t0 + pd.Timedelta(hours=2)],
            "entry_price": [10.0, 20.0],
            "exit_price": [11.0, 21.0],
            "pnl": [10.0, -5.0],
            "costs": [0.1, 0.1],
            "horizon": ["overnight", "intraday"],
            "exit_reason": ["strategy", "forced_intraday_close"],
        }
    )


def data(**kw: object) -> html_report.ReportData:
    metrics = {
        "start": "2024-01-02",
        "end": "2024-03-11",
        "total_return": 0.1,
        "sharpe": 1.2,
        "starting_equity": 100_000.0,
    }
    fields: dict[str, object] = {
        "run_id": "20261215-000000-abcd1234",
        "kind": "backtest",
        "name": "demo",
        "strategy": "rsi2",
        "description": "A <b>demo</b> run",
        "benchmark": "SPY",
        "provenance": {"git_commit": "abc", "seed": "1"},
        "params": {"entry_below": 10},
        "metrics": metrics,
        "benchmark_metrics": {"total_return": 0.05, "sharpe": 0.8, "max_drawdown": -0.1},
        "champion_metrics": None,
        "checks": [
            {
                "name": "cost_stress",
                "passed": True,
                "value": 5.0,
                "threshold": 0.0,
                "detail": "net P&L at 2x",
            },
            {"name": "delay", "passed": False, "value": 0.1, "threshold": 0.25, "detail": "x"},
            {"name": "parameter_plateau", "passed": None, "value": None, "threshold": 0.5, "detail": "n/a"},
        ],
        "dsr": {
            "sharpe": 0.05,
            "threshold": 0.02,
            "probability": 0.7,
            "trials": 12,
            "trial_variance": 0.001,
            "observations": 70,
        },
        "daily": daily_frame(),
        "trades": trades(),
        **kw,
    }
    return html_report.ReportData(**fields)  # type: ignore[arg-type]


def test_fmt() -> None:
    assert html_report.fmt(0.1234, "pct") == "12.3%"
    assert html_report.fmt(0.1234, "spct") == "+12.3%"
    assert html_report.fmt(-1234.5, "money") == "-$1,234"
    assert html_report.fmt(1234.5, "money") == "$1,234"
    assert html_report.fmt(1234, "int") == "1,234"
    assert html_report.fmt(1.234, "ratio") == "1.23"
    assert html_report.fmt(0.12345, "prob") == "0.123"
    assert html_report.fmt(12345.678) == "1.235e+04"
    assert html_report.fmt(None) == html_report.DASH
    assert html_report.fmt(math.nan) == html_report.DASH
    assert html_report.fmt(math.inf) == "∞"
    assert html_report.fmt("<x>") == "&lt;x&gt;"
    assert html_report.fmt(object()) == html_report.DASH


def test_full_report(tmp_path: Path) -> None:
    sweep2 = pd.DataFrame(
        {
            "a": [1, 1, 2, 2],
            "b": [5, 6, 5, 6],
            "sharpe": [0.1, 0.2, 0.3, math.nan],
            "total_return": 0.1,
            "max_drawdown": -0.1,
            "trades": 3,
        }
    )
    windows = pd.DataFrame(
        {
            "train": ["x"],
            "test": ["y"],
            "chosen": ["a=1"],
            "train_sharpe": [1.0],
            "test_sharpe": [0.5],
            "test_return": [0.02],
            "test_trades": [4],
        }
    )
    over_idx = pd.DatetimeIndex(["2024-01-02", "2024-01-03"], tz="UTC")
    overnight = pd.DataFrame(
        {"overnight": [1.0, 1.01], "intraday": [1.0, 0.99], "total": [1.0, 1.0]}, index=over_idx
    )
    d = data(
        champion_metrics={"total_return": 0.07, "sharpe": 1.0},
        daily=daily_frame(champion=True),
        bootstrap={
            "samples": 100,
            "block": 5,
            "sharpe_low": 0.1,
            "sharpe_median": 1.0,
            "sharpe_high": 2.0,
            "prob_sharpe_positive": 0.97,
            "drawdown_low": -0.2,
            "drawdown_median": -0.1,
            "drawdown_high": -0.05,
        },
        random_entry={
            "trades": 2,
            "samples": 50,
            "actual": 5.0,
            "median": 0.0,
            "threshold": 3.0,
            "percentile_rank": 0.98,
            "skipped": 0,
        },
        stress={"total_return": 0.05, "sharpe": 0.6, "max_drawdown": -0.12, "net_pnl": 5000.0},
        delayed={"total_return": 0.01, "sharpe": 0.1, "max_drawdown": -0.15, "net_pnl": 1000.0},
        sweep=sweep2,
        sweep_keys=["a", "b"],
        plateau={"ratio": 0.6},
        windows=windows,
        overnight=overnight,
        kind="walk_forward",
        notes=["a note"],
    )
    path = html_report.write_report(tmp_path / "out" / "r.html", d)
    html = path.read_text(encoding="utf-8")
    assert html.startswith("<!DOCTYPE html>")
    assert "Plotly" in html  # plotly.js inlined: no network needed
    for section in (
        "verdict",
        "metrics",
        "equity",
        "monthly",
        "breakdown",
        "robustness",
        "sweep",
        "windows",
        "overnight",
        "trades",
        "provenance",
    ):
        assert f'id="{section}"' in html
        assert f'href="#{section}"' in html
    assert "Walk-forward analysis" in html
    assert "1 passed, 1 failed, 1 not applicable" in html
    assert "Champion" in html
    assert "A &lt;b&gt;demo&lt;/b&gt; run" in html  # user text is escaped
    assert "wf reproduce 20261215-000000-abcd1234" in html
    assert "keep 60.0% of its Sharpe" in html
    assert "a note" in html


def test_minimal_report_sections() -> None:
    html = html_report.build_html(
        data(
            trades=trades().iloc[:0],
            sweep=pd.DataFrame(
                {"a": [1, 2], "sharpe": [0.1, 0.2], "total_return": 0.0, "max_drawdown": 0.0, "trades": 0}
            ),
            sweep_keys=["a"],
        )
    )
    assert html.count("No closed trades.") == 2
    assert 'id="windows"' not in html
    assert 'id="overnight"' not in html
    assert "Backtest" in html
    three = data(
        sweep=pd.DataFrame({"a": [1], "b": [2], "c": [3], "sharpe": [0.1]}), sweep_keys=["a", "b", "c"]
    )
    assert 'id="sweep"' in html_report.build_html(three)  # table only for 3+ swept parameters


def test_monthly_section_empty() -> None:
    assert html_report._monthly(data(daily=daily_frame().iloc[:0])) == ""


def test_many_trades_truncated() -> None:
    many = pd.concat([trades()] * 300, ignore_index=True)
    html = html_report.build_html(data(trades=many))
    assert "600 closed trades; newest 500 shown" in html


@pytest.mark.parametrize(("value", "text"), [(math.inf, "∞"), (-math.inf, "-∞")])
def test_infinite_values_render(value: float, text: str) -> None:
    assert html_report.fmt(value, "ratio") == text
