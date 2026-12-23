"""The dashboard's data layer: number formats (hand-checked) and every reader against a fixture tree."""

from __future__ import annotations

import json
import shutil
import sqlite3
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from tests.monitoring.conftest import NOW, SESSIONS
from walkforward.config import load_system_config
from walkforward.engine.orders import Side
from walkforward.live.brokers.base import LiveOrderKind, LiveTif
from walkforward.live.brokers.sim import SimLiveBroker
from walkforward.live.oms import Correction, OrderIntent, OrderManager
from walkforward.monitoring import dashboard_data as dd
from walkforward.research.registry import Registry, TrialRecord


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
    assert dd.et("2026-12-17T14:35:15.47+00:00", seconds=True) == "2026-12-17 09:35:15 ET"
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
    gap = dd.spy_curve(p, [*SESSIONS, date(2027, 2, 3)], 100.0)  # no snapshot yet: ends before it
    assert len(gap) == 3
    assert dd.spy_curve(p, [], 100.0).empty
    (p.snapshots_dir / "2027-02-01.parquet").write_bytes(
        pd.DataFrame({"ret_SPY": pd.Series([], dtype=float)}).to_parquet()
    )
    assert dd.spy_curve(p, SESSIONS, 100.0).tolist() == [100.0]  # empty snapshot: the line ends there
    assert dd.spy_return(p, SESSIONS[1]) is None
    assert dd.spy_return(p, SESSIONS[2]) == pytest.approx(-0.02)
    assert dd.spy_return(p, date(2027, 2, 3)) is None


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
    assert list(docs) == [
        "Trading journal",
        "Research roadmap",
        "Research journal index",
        "Ideas backlog",
        "Research: 2027-01-31-next-one",
        "Research: 2027-01-31-idea",
        "Research: 2027-01-30-odd-funds",
        "Research: 2027-01-29-spreads",
    ]
    assert next(iter(dd.documents(p, p.state_dir / "nope.md"))) == "Research roadmap"
    (p.docs_dir / "roadmap.md").unlink()
    assert list(dd.documents(p, p.state_dir / "journal.md"))[:2] == [
        "Trading journal",
        "Research journal index",
    ]


def test_research(wf_root: Path) -> None:
    p = paths(wf_root)
    board = dd.leaderboard(p)
    assert board["name"].tolist() == ["good", "odd_funds", "model"]
    assert board["sharpe"].tolist() == [1.2, 0.4, -0.3]  # model runs read at 1x costs
    assert len(dd.runs(p)) == 3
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
        root / "snaps", root / "docs", root / "costs", root / "minute", root / "research", root / "events",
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
    assert not p.registry.exists()  # reading a missing registry never creates it
    board = dd.pipelines(p, NOW)
    assert board["pipeline"].tolist() == [
        "Collector: evening minute bars", "Collector: market snapshot", "Alerts", "Daily review", "Research snapshot",
        "Research runs", "Model training", "Opening-event dataset", "Research agent", "Research journal",
    ]  # fmt: skip
    assert board["detail"].tolist() == [
        "no minute bars", "breadth and SPY return", "no alerts logged", "none yet", "none yet",
        "0 counted trials", "no saved models", "not built", "no runs yet", "no entries",
    ]  # fmt: skip
    assert set(board["last"]) == {dd.NA}


def test_standings(wf_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(wf_root)  # config paths resolve against the working directory, as in the runner
    system = load_system_config(Path("configs/system.yaml"))
    s = dd.standings(system, dd.Paths.from_system(system))
    assert s is not None
    assert s.champion.name == "xs_reversal_long"
    assert s.champion.ok  # too few sessions to be judged
    assert [v.name for v in s.challengers] == [
        "overnight_shadow",
        "reversal_volrank80_shadow",
        "month_end_switch_shadow",
        "weakest_funds_shadow",
        "ridge_15m_lean_shadow",
        "ridge_30m_lean_shadow",
    ]
    assert s.kinds == {
        "xs_reversal_long": "champion", "overnight_shadow": "strategy shadow",
        "reversal_volrank80_shadow": "strategy shadow", "month_end_switch_shadow": "strategy shadow",
        "weakest_funds_shadow": "strategy shadow",
        "ridge_15m_lean_shadow": "model shadow", "ridge_30m_lean_shadow": "model shadow",
    }  # fmt: skip
    assert not any(v.ok for v in s.challengers)
    overnight = s.challengers[0]
    assert overnight.metrics["trades"] == 1.0
    assert overnight.reasons == ["no research pass: it only collects data and can't be promoted"]
    assert not {"p_pnl", "p_sharpe", "band_low"} & set(overnight.metrics)  # nothing is compared early
    assert all(c.metrics["sessions"] == 0.0 for c in s.challengers[1:4])  # not started
    model = s.challengers[4]
    assert model.metrics["trades"] == 7.0
    assert s.challengers[5].metrics["sessions"] == 0.0  # no forward record yet
    assert set(s.forward["name"]) == {"xs_reversal_long", "overnight_shadow", "ridge_15m_lean_shadow"}
    returns = s.forward[s.forward["name"] == "ridge_15m_lean_shadow"]["ret"].tolist()
    assert returns == pytest.approx([0.001, -0.002])
    none = system.model_copy(
        update={"paper": system.paper.model_copy(update={"promotion": system.paper.promotion.model_copy(
            update={"champion_sleeve": "nope"})})}
    )  # fmt: skip
    assert dd.standings(none, dd.Paths.from_system(none)) is None


def test_promotions(wf_root: Path) -> None:
    p = paths(wf_root)
    assert dd.promotions(p).empty
    Registry(p.registry).record_promotion("promote", "run-a", reason="passed every gate")
    history = dd.promotions(p)
    assert history[["action", "run_id", "reason"]].values.tolist() == [
        ["promote", "run-a", "passed every gate"]
    ]


def _fills() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "sleeve": ["a", "a", "a", "b", "b"],
            "minute_of_session": [5, 25, 35, 0, 389],
            "notional": [500.0, 2_000.0, 7_500.0, 12_000.0, 30_000.0],
            "slippage_bps": [2.0, 4.0, -1.0, 3.0, 1.0],
            "marketable": [True, True, True, True, False],
        }
    )


def test_slippage_buckets() -> None:
    by_time = dd.slippage_by(_fills(), "time", 30)
    assert by_time[["sleeve", "bucket", "fills", "mean_bps"]].values.tolist() == [
        ["a", "09:30", 2, 3.0], ["b", "09:30", 1, 3.0], ["a", "10:00", 1, -1.0],
    ]  # fmt: skip
    by_size = dd.slippage_by(_fills(), "size")
    assert by_size[["sleeve", "bucket", "fills"]].values.tolist() == [
        ["a", "< $1k", 1], ["a", "$1k-5k", 1], ["a", "$5k-10k", 1], ["b", "$10k-25k", 1],
    ]  # fmt: skip
    assert dd.slippage_by(_fills().iloc[:0], "time").empty
    assert dd.slippage_by(_fills()[_fills()["sleeve"] == "z"], "size").empty
    with pytest.raises(ValueError, match="unknown bucket"):
        dd.slippage_by(_fills(), "weekday")


def test_tracking_gaps_and_cost_reports(wf_root: Path) -> None:
    p = paths(wf_root)
    gaps = dd.tracking_gaps(p, SLEEVES)
    assert gaps["sleeve"].tolist() == ["xs_reversal_long"] * 2
    assert gaps["gap_pct"].tolist() == pytest.approx([100 / 100_400, -50 / 100_300])
    assert dd.tracking_gaps(p, ["orb_probe"]).empty
    assert dd.cost_reports(p) == []
    p.cost_reports_dir.mkdir(parents=True)
    for day in ("2027-02-01", "2027-02-02"):
        (p.cost_reports_dir / f"{day}.md").write_text(f"# Costs {day}\n", encoding="utf-8")
    assert [r.stem for r in dd.cost_reports(p)] == ["2027-02-02", "2027-02-01"]


def test_read_only_registry(wf_root: Path) -> None:
    p = paths(wf_root)
    before = p.registry.read_bytes()
    reg = dd.registry(p)
    assert len(reg.runs()) == 3
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        reg.record_promotion("promote", "run-a")
    assert p.registry.read_bytes() == before


def test_model_shadows(wf_root: Path) -> None:
    p = paths(wf_root)
    system = load_system_config(wf_root / "configs" / "system.yaml")
    df = dd.model_shadows(system, p)
    assert df["shadow"].tolist() == ["ridge_15m_lean_shadow", "ridge_30m_lean_shadow"]
    first, second = df.iloc[0], df.iloc[1]
    assert first["version"] == "ridge_15m_lean-20261221-010552-15cc7844"
    assert (first["sessions"], first["trades"], first["forward_ic"]) == (2, 7, 0.01)
    assert first["forward_return"] == pytest.approx(1.001 * 0.998 - 1)
    assert first["last_session"] == "2027-02-02"
    assert (second["sessions"], second["trades"], second["last_session"]) == (0, 0, dd.NA)
    assert pd.isna(second["forward_ic"])
    assert pd.isna(second["forward_return"])
    assert df["forward_ic"].dtype == float  # empty cells, not "None"
    assert df["forward_return"].dtype == float
    (p.state_dir / "models" / "ridge_15m_lean_shadow" / "summary.json").write_text("{bad", encoding="utf-8")
    shutil.rmtree(p.models_dir)
    gone = dd.model_shadows(system, p).iloc[0]
    assert gone["version"] == "ridge_15m_lean-20261221-010552-15cc7844 (not found)"
    assert gone["sessions"] == 2  # from daily.csv when the summary can't be read
    none = system.model_copy(update={"paper": system.paper.model_copy(update={"model_shadows": []})})
    assert dd.model_shadows(none, p).empty


def _jobs(p: dd.Paths) -> dict[str, list[str]]:
    return {
        r["pipeline"]: [r["last"], r["age"], r["detail"]] for r in dd.pipelines(p, NOW).to_dict("records")
    }


def test_pipelines(wf_root: Path) -> None:
    p = paths(wf_root)
    for month, sym in [("2027-01", "SPY"), ("2027-02", "SPY"), ("2027-02", "QQQ"), ("2027-01", "OLD")]:
        folder = p.minute_bars_dir / f"symbol={sym}"
        folder.mkdir(parents=True, exist_ok=True)
        stamps = pd.DatetimeIndex([f"{month}-01 15:00", f"{month}-02 20:59"], tz="UTC", name="timestamp")
        index = pd.MultiIndex.from_product([stamps, [sym]], names=["timestamp", "symbol"])
        pd.DataFrame({"close": 1.0}, index=index).to_parquet(folder / f"{month}.parquet")
    (p.snapshots_dir / "notes.txt").write_text("", encoding="utf-8")
    p.research_dir.mkdir(parents=True)
    (p.research_dir / "SNAPSHOT.json").write_text('{"cutoff": "2026-08-02"}', encoding="utf-8")
    p.events_dir.mkdir(parents=True)
    manifest = {
        "version": 2,
        "rows": 1234,
        "symbols": 5,
        "end": "2026-08-02",
        "built_at": "2027-02-02T18:00:00+00:00",
    }
    (p.events_dir / "opening_15m.json").write_text(json.dumps(manifest), encoding="utf-8")
    Registry(p.registry).record_trial(
        TrialRecord(run_id="run-a", kind="backtest", name="good", strategy="s", author="human", params={},
                    start="2016-01-04", end="2026-06-15", sharpe=1.0, daily_sharpe=0.06, total_return=0.5,
                    sessions=100)
    )  # fmt: skip
    board = _jobs(p)
    assert board["Collector: evening minute bars"] == [
        "2027-02-02",
        "today",
        "IEX, 2 symbols this month",
    ]
    assert board["Collector: market snapshot"] == [
        "2027-02-02",
        "today",
        "breadth and SPY return",
    ]
    assert board["Alerts"] == ["2027-02-02 11:30 ET", "4.5 h", "info: Daily summary"]
    assert board["Daily review"][0] == "2027-02-02"
    assert board["Daily review"][2] == "status warn"
    assert board["Research snapshot"][2] == "data cut at 2026-08-02"
    assert board["Research snapshot"][0] != dd.NA
    assert board["Research runs"][2].endswith("· 1 counted trials")
    assert board["Model training"][2] == "lgbm_5d-20270115-090000-bbbbbbbb"
    assert board["Opening-event dataset"] == [
        "2027-02-02 13:00 ET", "3.0 h", "version 2 · 1,234 rows · 5 symbols · to 2026-08-02",
    ]  # fmt: skip
    assert board["Research agent"][2] == "triage · ok · $0.05"
    assert board["Research journal"][0] != dd.NA  # when the newest entry was last changed
    assert board["Research journal"][2].startswith("2027-01-31-")  # newest by date, not by name
    assert board["Research journal"][2].endswith("4 entries")
    (p.research_dir / "SNAPSHOT.json").write_text("[1]", encoding="utf-8")
    (p.events_dir / "opening_15m.json").write_text("{bad", encoding="utf-8")
    again = _jobs(p)
    assert again["Research snapshot"][2] == "none yet"
    assert again["Opening-event dataset"][2] == "not built"
    assert dd.latest_day(p.snapshots_dir / "nope") is None
    spy = p.minute_bars_dir / "symbol=SPY" / "2027-02.parquet"
    pd.read_parquet(spy).iloc[:0].to_parquet(spy)
    assert dd.last_minute_bars(p.minute_bars_dir) == (None, 0)
    spy.write_bytes(b"half a file")
    assert dd.last_minute_bars(p.minute_bars_dir) == (None, 0)


def test_sleeve_label(wf_root: Path) -> None:
    cfg = load_system_config(wf_root / "configs" / "system.yaml").paper.sleeves[0]
    new = dd.SleeveStatus(cfg.name, "no state yet", None, None, None, None, None, {}, 0)
    assert dd.sleeve_label(new, cfg, NOW) == "no state yet"  # due, but nothing written: worth a look
    later = cfg.model_copy(update={"start": date(2027, 2, 3)})
    assert dd.sleeve_label(new, later, NOW) == "not started"
    assert dd.sleeve_label(new, cfg.model_copy(update={"enabled": False}), NOW) == "off"


def test_positions_count_corrections_of_the_order_book(tmp_path: Path) -> None:
    broker = SimLiveBroker()
    (tmp_path / "s").mkdir()
    oms = OrderManager(tmp_path / "s" / "oms.sqlite", broker, sleeve="s", strategy_version="v")
    at = datetime.now(UTC)
    order = oms.submit(
        OrderIntent(at.date(), at, "A", Side.BUY, 10, LiveOrderKind.LIMIT, LiveTif.DAY, 100.0, 100.0)
    )
    broker.fill(order.client_order_id, 10, 100.0)
    oms.sync()
    paths = SimpleNamespace(state_dir=tmp_path)
    assert dd.positions(paths, "s") == {"A": 10}  # type: ignore[arg-type]
    later = datetime.now(UTC) + timedelta(seconds=1)
    oms.add_correction(Correction("split", "A", later, "x", ratio=2.0), lambda: None)
    assert dd.positions(paths, "s") == {"A": 20}  # type: ignore[arg-type]
    oms._db.execute("DROP TABLE corrections")  # a database that no newer runner has opened yet
    assert dd.positions(paths, "s") == {"A": 10}  # type: ignore[arg-type]
    oms.close()
