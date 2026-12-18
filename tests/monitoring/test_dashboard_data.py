"""The dashboard's data layer: number formats (hand-checked) and every reader against a fixture tree."""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path

import pandas as pd
import pytest

from tests.monitoring.conftest import NOW, SESSIONS
from walkforward.config import load_system_config
from walkforward.monitoring import dashboard_data as dd


def paths(root: Path) -> dd.Paths:
    return dd.Paths.from_system(load_system_config(root / "configs" / "system.yaml"), root)


SLEEVES = ["xs_reversal_long", "orb_probe", "model_sleeve"]


def test_number_formats() -> None:
    assert dd.money(100_173.1) == "$100,173"
    assert dd.money(-508.4) == "-$508"
    assert dd.money(0.149, 2) == "$0.15"
    assert dd.money(None) == dd.money(float("nan")) == dd.NA
    assert dd.signed_money(173.1) == "▲ +$173"
    assert dd.signed_money(-508.0) == "▼ -$508"
    assert dd.signed_money(0.2) == "● $0"
    assert dd.signed_money(None) == dd.NA
    assert dd.pct(0.001731) == "+0.17%"
    assert dd.pct(-0.0313) == "-3.13%"
    assert dd.pct(0.25, 1, signed=False) == "25.0%"
    assert dd.pct(None) == dd.NA
    assert dd.bps(3.44) == "+3.4 bps"
    assert dd.bps(-1.0) == "-1.0 bps"
    assert dd.bps(None) == dd.NA
    assert dd.number(1234.567) == "1,234.57"
    assert dd.number(None) == dd.NA


def test_times_and_ages() -> None:
    assert dd.et(datetime(2026, 12, 17, 21, 5, tzinfo=UTC)) == "2026-12-17 16:05 ET"
    assert dd.et(pd.Timestamp("2026-07-01 13:30")) == "2026-07-01 09:30 ET"  # naive = UTC; summer is EDT
    assert dd.et(datetime(2026, 12, 17, 21, 5, tzinfo=UTC), with_date=False) == "16:05 ET"
    assert dd.et(None) == dd.et(pd.to_datetime(pd.Series([None])).iloc[0]) == dd.NA
    assert dd.age(45) == "45 s"
    assert dd.age(12 * 60) == "12 min"
    assert dd.age(3.5 * 3600) == "3.5 h"
    assert dd.age(3 * 86400) == "3.0 days"
    assert dd.age(None) == dd.NA


def test_freshness(wf_root: Path) -> None:
    p = paths(wf_root)
    runner = dd.heartbeat(p, "runner", NOW, 300)
    assert runner.ok
    assert runner.line() == "runner: ok, last beat 30 s ago"
    late = dd.heartbeat(p, "runner", NOW + pd.Timedelta(hours=1), 300)
    assert not late.ok
    assert "STALE" in late.line()
    missing = dd.heartbeat(p, "collector", NOW, 300)
    assert not missing.ok
    assert missing.line() == "collector: no heartbeat"
    assert not dd.kill_switch(p)
    (p.state_dir / "STOP").write_text("", encoding="utf-8")
    assert dd.kill_switch(p)


def test_sleeves(wf_root: Path) -> None:
    p = paths(wf_root)
    curves = dd.equity_curves(p, SLEEVES)
    assert curves["sleeve"].tolist() == ["orb_probe", *["xs_reversal_long"] * 3]
    assert curves["session"].iloc[-1] == SESSIONS[-1]
    xs = dd.sleeve_status(p, "xs_reversal_long", curves)
    assert xs.state == "running"
    assert xs.equity == 100_250.0
    assert xs.day_pnl == pytest.approx(-250.0)
    assert xs.day_return == pytest.approx(100_250 / 100_500 - 1)
    assert xs.month_return == pytest.approx(100_250 / 100_000 - 1)  # February against January's last session
    assert xs.positions == {"SPY": 10.0, "QQQ": -4.0}
    assert xs.open_orders == 2  # IWM, and QQQ still working after its partial fill
    orb = dd.sleeve_status(p, "orb_probe", curves)
    assert orb.state == "halted (daily loss limit)"
    assert (orb.day_pnl, orb.month_return) == (None, 0.0)  # one session: month measured from it
    assert orb.positions == {}
    (p.state_dir / "xs_reversal_long" / "STOP").write_text("", encoding="utf-8")
    assert dd.sleeve_status(p, "xs_reversal_long", curves).state == "stopped"
    never = dd.sleeve_status(p, "model_sleeve", curves)
    assert never.state == "no state yet"
    assert never.equity is None
    assert dd.equity_curves(p, ["model_sleeve"]).empty
    assert dd.halted(p, "xs_reversal_long") is None


def test_orders_fills_tracking(wf_root: Path) -> None:
    p = paths(wf_root)
    all_orders = dd.orders(p, "xs_reversal_long")
    assert len(all_orders) == 3
    open_orders = dd.orders(p, "xs_reversal_long", open_only=True)
    assert sorted(open_orders["symbol"]) == ["IWM", "QQQ"]
    first = str(all_orders.loc[all_orders["symbol"] == "SPY", "client_order_id"].iloc[0])
    history = dd.transitions(p, "xs_reversal_long", first)
    assert history["to_state"].iloc[-1] == "filled"
    assert dd.orders(p, "model_sleeve").empty
    fills = dd.fills(p)
    assert set(fills["symbol"]) == {"SPY", "QQQ"}
    spy = fills[fills["symbol"] == "SPY"].iloc[0]
    assert spy["slippage_bps"] == pytest.approx(20.0)
    track = dd.tracking(p, "xs_reversal_long")
    assert track["gap"].tolist() == [100.0, -50.0]
    assert dd.tracking(p, "orb_probe").empty


def test_spy_curve(wf_root: Path) -> None:
    p = paths(wf_root)
    spy = dd.spy_curve(p, SESSIONS, 100.0)
    assert spy.tolist() == pytest.approx([100.0, 101.0, 101.0 * 0.98])
    gap = dd.spy_curve(p, [*SESSIONS, date(2027, 2, 3)], 100.0)  # no snapshot yet: left out
    assert len(gap) == 3
    assert dd.spy_curve(p, [], 100.0).empty
    (p.snapshots_dir / "2027-02-01.parquet").write_bytes(
        pd.DataFrame({"ret_SPY": pd.Series([], dtype=float)}).to_parquet()
    )
    assert dd.spy_curve(p, SESSIONS, 100.0).tolist() == pytest.approx([100.0, 98.0])  # an empty snapshot


def test_alerts_and_reviews(wf_root: Path) -> None:
    p = paths(wf_root)
    alerts = dd.alerts(p)
    assert alerts["title"].tolist()[:3] == ["Daily summary", "orb_probe halted", "orb_probe: parity mismatch"]
    assert len(alerts) == 4  # the line that isn't JSON is skipped
    recent = dd.alerts(p, since=NOW - pd.Timedelta(hours=24))
    assert "old" not in recent["title"].tolist()
    (p.logs_dir / "alerts.log").unlink()
    assert dd.alerts(p).empty
    (p.logs_dir / "alerts.log").write_text("garbage\n", encoding="utf-8")
    assert dd.alerts(p).empty
    reviews = dd.reviews(p)
    assert [d for d, _ in reviews] == [date(2027, 2, 2), date(2027, 2, 1)]
    assert dd.review_status(reviews[0][1]) == "warn"
    assert dd.review_status(reviews[1][1]) == "unknown"
    plain = p.reviews_dir / "2027-01-29.md"
    plain.write_text("Status: info\n", encoding="utf-8")
    assert dd.review_status(plain) == "info"
    docs = dd.documents(p, p.state_dir / "journal.md")
    assert list(docs) == ["Trading journal", "Ideas backlog", "Research: 2027-01-31-idea"]
    assert next(iter(dd.documents(p, p.state_dir / "nope.md"))) == "Ideas backlog"


def test_research(wf_root: Path) -> None:
    p = paths(wf_root)
    board = dd.leaderboard(p)
    assert board["name"].tolist() == ["good", "model"]
    assert board["sharpe"].tolist() == [1.2, -0.3]  # model runs read at 1x costs
    assert len(dd.runs(p)) == 2
    assert dd.trial_count(p) == 0
    runs = dd.agent_runs(p)
    assert runs["mode"].tolist() == ["weekly", "triage"]
    assert dd.agent_month_spend(p, 2027, 1) == pytest.approx(0.15)
    models = dd.model_summaries(p)
    assert models["version"].tolist() == [
        "lgbm_5d-20270115-090000-bbbbbbbb",
        "ridge_15m-20270101-090000-aaaaaaaa",
    ]
    ridge = models.iloc[1]
    assert (ridge["name"], ridge["sharpe"], ridge["test_start"], ridge["test_end"]) == (
        "ridge_15m",
        0.7,
        "2021-07-27",
        "2026-06-16",
    )


def test_empty_tree(tmp_path: Path) -> None:
    root = tmp_path
    (root / "configs").mkdir()
    p = dd.Paths(
        root / "live", root / "logs", root / "registry.db", root / "models", root / "reviews",
        root / "snaps", root / "docs",
    )  # fmt: skip
    assert dd.leaderboard(p).empty
    assert dd.runs(p).empty
    assert dd.trial_count(p) == 0
    assert dd.agent_runs(p).empty
    assert dd.agent_month_spend(p, 2027, 1) == 0.0
    assert dd.model_summaries(p).empty
    assert dd.reviews(p) == []
    assert dd.documents(p, root / "journal.md") == {}
    assert dd.positions(p, "x") == {}
