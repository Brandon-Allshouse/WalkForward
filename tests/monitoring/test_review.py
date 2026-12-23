"""The daily review: each fixed rule, then a whole day from files on disk."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from tests.costs.test_fills import intent, manager
from walkforward.config import (
    ModelShadowConfig,
    ReviewConfig,
    SleeveConfig,
    load_system_config,
)
from walkforward.data.bars import Feed
from walkforward.engine.orders import Side
from walkforward.live.brokers.base import LiveOrderKind
from walkforward.live.brokers.sim import SimLiveBroker
from walkforward.monitoring import review as rv
from walkforward.monitoring.heartbeat import write_heartbeat
from walkforward.monitoring.review import CRITICAL, WARN, Anomaly, DailyReview

REPO = Path(__file__).resolve().parents[2]
CFG = ReviewConfig()
DAY = date(2027, 1, 4)


def test_alert_rules_and_collapse() -> None:
    alerts = [
        {"level": "critical", "title": "paper job heartbeat failed"},
        {"level": "critical", "title": "paper job heartbeat failed"},
        {"level": "warn", "title": "orb_probe: stale data"},
        {"level": "warn", "title": "x: order vetoed (gross)"},
        {"level": "info", "title": "Daily summary"},
        {"level": "warn", "title": "model_sleeve halted"},
        {"level": "critical", "title": "Daily review 2027-01-04"},  # its own alert, on a rerun
    ]
    got = rv.collapse(rv.alert_anomalies(alerts))
    assert [a.line() for a in got] == [
        "[critical] operations: paper job heartbeat failed (x2)",
        "[warn] data: orb_probe: stale data",
        "[warn] execution: x: order vetoed (gross)",
        "[critical] operations: model_sleeve halted",
    ]


def test_alerts_for_a_session(tmp_path: Path) -> None:
    path = tmp_path / "alerts.log"
    assert rv.alerts_for(path, DAY) == []
    path.write_text("", encoding="utf-8")
    assert rv.alerts_for(path, DAY) == []
    rows = [
        {"at": "2027-01-04T14:00:00+00:00", "level": "warn", "title": "a"},
        {"at": "2027-01-05T03:00:00+00:00", "level": "warn", "title": "b"},  # 22:00 ET on the 4th
        {"at": "2027-01-05T15:00:00+00:00", "level": "warn", "title": "c"},
    ]
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    assert [r["title"] for r in rv.alerts_for(path, DAY)] == ["a", "b"]


def test_slippage_rules() -> None:
    fills = pd.DataFrame(
        {
            "side": ["buy", "sell", "buy"],
            "symbol": ["A", "B", "C"],
            "slippage_bps": [12.0, 14.0, -60.0],
            "marketable": [True, True, False],
            "overnight": [False, False, False],
        }
    )
    lines = [a.message for a in rv.slippage_anomalies("s", fills, CFG)]
    assert lines == ["s mean slippage +13.0 bps over 2 fills", "s buy C filled -60.0 bps from decision"]
    assert rv.slippage_anomalies("s", fills.iloc[:0], CFG) == []
    gap = fills.iloc[2:].assign(overnight=True)  # the market moved before the open: no anomaly
    assert rv.slippage_anomalies("s", gap, CFG) == []


def test_pnl_band() -> None:
    bt = pd.Series(np.random.default_rng(1).normal(0, 0.01, 500))
    assert rv.pnl_anomaly("s", 0.001, bt, CFG) is None
    hit = rv.pnl_anomaly("s", -0.08, bt, CFG)
    assert hit is not None
    assert "outside its backtest band" in hit.message
    assert rv.pnl_anomaly("s", -0.08, bt.iloc[:5], CFG) is None  # too little reference


def test_tracking(tmp_path: Path) -> None:
    path = tmp_path / "sessions.csv"
    assert rv.tracking_anomaly("s", path, DAY, CFG) is None
    pd.DataFrame({"session": ["2027-01-04"], "gap": [0.02]}).to_csv(path, index=False)
    hit = rv.tracking_anomaly("s", path, DAY, CFG)
    assert hit is not None
    assert hit.message == "s paper vs simulated +2.00%"
    assert rv.tracking_anomaly("s", path, date(2027, 1, 5), CFG) is None
    pd.DataFrame({"x": [1]}).to_csv(path, index=False)
    assert rv.tracking_anomaly("s", path, DAY, CFG) is None
    # the tracker writes the gap in dollars (2026-12-17: $567 on $100,218 was reported as +56668.76%)
    dollars = {
        "session": ["2027-01-04"],
        "paper_equity": [100_784.7],
        "sim_equity": [100_218.0],
        "gap": [566.7],
    }
    pd.DataFrame(dollars).to_csv(path, index=False)
    assert rv.tracking_anomaly("s", path, DAY, CFG) is None  # 0.57%: under the 1% bar
    dollars["gap"] = [2_004.36]
    pd.DataFrame(dollars).to_csv(path, index=False)
    far = rv.tracking_anomaly("s", path, DAY, CFG)
    assert far is not None
    assert far.message == "s paper vs simulated +2.00%"


def test_live_predictions_on_label_basis() -> None:
    pred = pd.Series([0.0, -0.0002])
    params = {"model_version": "latest:m", "round_trip_cost_bps": 2.0, "label_cost_bps": 8.0}
    assert rv.on_label_basis(pred, params, {}).tolist() == pytest.approx([-0.0006, -0.0008])
    no_label = {"model_version": "latest:m", "round_trip_cost_bps": 2.0}
    assert rv.on_label_basis(pred, no_label, {"label_cost": 0.0005}).tolist() == pytest.approx(
        [-0.0003, -0.0005]
    )
    assert rv.on_label_basis(pred, no_label, {}).tolist() == pytest.approx([0.0, -0.0002])


def test_drift_and_ic() -> None:
    rng = np.random.default_rng(2)
    ref = pd.Series(rng.normal(0, 1, 1000))
    assert rv.drift_anomalies("m", pd.Series(rng.normal(0, 1, 100)), ref, CFG) == []
    moved = rv.drift_anomalies("m", pd.Series(rng.normal(2, 5, 100)), ref, CFG)
    assert [a.area for a in moved] == ["drift", "drift"]
    assert rv.drift_anomalies("m", pd.Series([1.0] * 3), ref, CFG) == []
    # forward IC: predictions that are the opposite of the labels, 12 sessions
    stamps = [
        pd.Timestamp(f"2027-01-{d:02d} 15:00", tz="UTC")
        for d in range(4, 22)
        if date(2027, 1, d).weekday() < 5
    ]
    idx = pd.MultiIndex.from_product([stamps, [f"S{i}" for i in range(6)]], names=["timestamp", "symbol"])
    label = rng.normal(size=len(idx))
    bad = pd.DataFrame({"pred": -label + rng.normal(0, 0.5, len(idx)), "label": label}, index=idx)
    hit = rv.ic_anomaly("m", bad, CFG)
    assert hit is not None
    assert "forward IC" in hit.message
    good = bad.assign(pred=label)
    assert rv.ic_anomaly("m", good, CFG) is None
    assert rv.ic_anomaly("m", bad.iloc[:12], CFG) is None  # too few sessions
    assert rv.ic_anomaly("m", bad.iloc[:0], CFG) is None


def test_review_summary_levels() -> None:
    r = rv.Review(DAY)
    assert r.level == "info"
    assert r.summary().startswith("0 anomalies")
    r.anomalies = [Anomaly(WARN, "data", "x")]
    assert r.level == "warn"
    assert r.summary().startswith("1 anomaly")
    r.anomalies.append(Anomaly(CRITICAL, "operations", "y"))
    assert r.level == "critical"
    assert "anomalies (data, operations)" in r.journal_line()
    assert "## Anomalies" in r.markdown()


@pytest.fixture
def day_on_disk(tmp_path: Path):  # type: ignore[no-untyped-def]
    base = load_system_config(REPO / "configs" / "system.yaml")
    strategy = REPO / "configs" / "strategies" / "orb.yaml"
    sleeve = SleeveConfig(
        name="probe", strategy_config=strategy, feed=Feed.IEX, start=DAY, order_type="marketable_limit"
    )
    shadow = ModelShadowConfig(name="ms", model_version="m-20270101-000000-aaaaaaaa", start=DAY)
    paper = base.paper.model_copy(
        update={
            "state_dir": tmp_path / "live",
            "logs_dir": tmp_path / "logs",
            "sleeves": [sleeve],
            "shadows": [],
            "model_shadows": [shadow],
        }
    )
    data = base.data.model_copy(update={"root": tmp_path / "data"})
    review_cfg = base.review.model_copy(update={"reports_dir": tmp_path / "reports"})
    system = base.model_copy(update={"paper": paper, "data": data, "review": review_cfg})
    # a fill far from its decision price, two days of equity, an alert
    broker = SimLiveBroker()
    m = manager(paper.state_dir, "probe", broker, at=datetime(2027, 1, 4, 15, 0, tzinfo=UTC))
    o = m.submit(intent("SPY", Side.BUY, LiveOrderKind.LIMIT, 100.0, limit_price=101.0))
    broker.fill(o.client_order_id, 10, 100.8)  # +80 bps
    m.sync()
    folder = paper.state_dir / "probe"
    lines = [{"session": "2026-12-31", "equity": 100_000.0}, {"session": "2027-01-04", "equity": 101_000.0}]
    (folder / "equity.jsonl").write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")
    paper.logs_dir.mkdir(parents=True)
    alert = {"at": "2027-01-04T15:00:00+00:00", "level": "warn", "title": "probe parity failed"}
    (paper.logs_dir / "alerts.log").write_text(json.dumps(alert) + "\n", encoding="utf-8")
    models = tmp_path / "models" / "m-20270101-000000-aaaaaaaa"
    models.mkdir(parents=True)
    idx = pd.MultiIndex.from_product(
        [[pd.Timestamp("2026-06-01 15:00", tz="UTC")], range(50)], names=["timestamp", "symbol"]
    )
    pd.DataFrame({"pred": np.random.default_rng(3).normal(0, 1, 50)}, index=idx).to_parquet(
        models / "predictions.parquet"
    )
    return system, tmp_path


def test_a_whole_day(day_on_disk) -> None:  # type: ignore[no-untyped-def]
    system, tmp_path = day_on_disk
    daily = DailyReview(system, models_dir=tmp_path / "models")
    review = daily.run(DAY)
    [probe] = review.sleeves
    assert (probe.equity, probe.fills) == (101_000.0, 1)
    assert probe.day_return == pytest.approx(0.01)
    lines = [a.line() for a in review.anomalies]
    assert "[warn] data: probe parity failed" in lines
    assert any("filled +80.0 bps from decision" in line for line in lines)
    assert not any("no collector market snapshot" in line for line in lines)  # no collector yet
    snapshots = tmp_path / "data" / "collected" / "snapshots"
    snapshots.mkdir(parents=True)
    (snapshots / "2026-12-31.parquet").write_bytes(b"")  # it ran before: today's is missing
    assert any("no collector market snapshot" in a.message for a in daily.run(DAY).anomalies)
    assert review.notes == ["ms: no forward predictions yet"]
    path = daily.write(review)
    assert path == tmp_path / "reports" / "2027-01-04.md"
    assert "probe: equity 101,000, day +1.00%, 1 fills" in path.read_text(encoding="utf-8")

    # model shadow predictions that drifted far from training
    folder = system.paper.state_dir / "models" / "ms"
    folder.mkdir(parents=True)
    stamps = [pd.Timestamp("2027-01-04 15:00", tz="UTC")]
    idx = pd.MultiIndex.from_product([stamps, range(40)], names=["timestamp", "symbol"])
    pd.DataFrame({"pred": np.full(40, 9.0) + np.arange(40) * 0.01, "label": np.nan}, index=idx).to_parquet(
        folder / "predictions.parquet"
    )
    again = daily.run(DAY)
    assert any(a.area == "drift" and a.message.startswith("ms predictions moved") for a in again.anomalies)


def test_collector_missed(tmp_path: Path) -> None:
    assert not rv.collector_missed(tmp_path, DAY)  # never ran
    (tmp_path / "2026-12-31.parquet").write_bytes(b"")
    assert rv.collector_missed(tmp_path, DAY)
    (tmp_path / "2027-01-04.parquet").write_bytes(b"")
    assert not rv.collector_missed(tmp_path, DAY)


def test_live_model_sleeve_drift_on_label_basis(day_on_disk) -> None:  # type: ignore[no-untyped-def]
    # 2026-12-17: the sleeve's `pred` (net of a 2 bps bar) was compared with training predictions net
    # of the 8 bps label cost: a 6 bps offset read as a 3.3-standard-deviation drift.
    system, tmp_path = day_on_disk
    version = "m-20270101-000000-aaaaaaaa"
    rng = np.random.default_rng(5)
    models = tmp_path / "models" / version
    idx = pd.MultiIndex.from_product(
        [[pd.Timestamp("2026-06-01 15:00", tz="UTC")], range(500)], names=["timestamp", "symbol"]
    )
    pd.DataFrame({"pred": rng.normal(-0.0008, 0.00015, 500)}, index=idx).to_parquet(
        models / "predictions.parquet"
    )
    (models / "summary.json").write_text(json.dumps({"label_cost": 0.0008}), encoding="utf-8")
    run = {"name": "lm", "strategy": "live_model", "symbols": "SPY", "start": "2027-01-04", "timeframe": "1Min",
           "params": {"model_version": version, "round_trip_cost_bps": 2.0}}  # fmt: skip
    strategy = tmp_path / "lm.yaml"
    strategy.write_text(json.dumps(run), encoding="utf-8")
    sleeve = SleeveConfig(
        name="lm", strategy_config=strategy, feed=Feed.IEX, start=DAY, order_type="marketable_limit"
    )
    paper = system.paper.model_copy(update={"sleeves": [sleeve], "model_shadows": []})
    system = system.model_copy(update={"paper": paper})
    signals = paper.state_dir / "lm" / "signals"
    signals.mkdir(parents=True)
    live = pd.DataFrame({"pred": rng.normal(0.0, 0.00015, 300) - 0.0002})  # same gross edge, 2 bps bar
    live.to_parquet(signals / "2027-01-04.parquet")
    review = DailyReview(system, models_dir=tmp_path / "models").run(DAY)
    assert not any(a.area == "drift" for a in review.anomalies)
    (live + 0.001).to_parquet(signals / "2027-01-04.parquet")  # a real 10 bps shift still shows
    again = DailyReview(system, models_dir=tmp_path / "models").run(DAY)
    assert any(a.area == "drift" and a.message.startswith("lm predictions moved") for a in again.anomalies)


def test_a_silent_retrainer_is_reported(day_on_disk) -> None:  # type: ignore[no-untyped-def]
    """Its jobs change data, models and backups, and nobody notices when one hangs."""
    system, tmp_path = day_on_disk
    evening = datetime(2027, 1, 4, 22, 30, tzinfo=UTC)  # 17:30 New York

    def found(now: datetime, session: date = DAY) -> list[str]:
        review = DailyReview(system, models_dir=tmp_path / "models", now=lambda: now).run(session)
        return [a.line() for a in review.anomalies if "retrainer" in a.message]

    assert found(evening) == []  # it never ran
    beat = system.paper.logs_dir / "heartbeat" / "retrainer.json"
    write_heartbeat(beat, evening - timedelta(minutes=system.review.retrainer_silent_minutes))
    assert found(evening) == []
    write_heartbeat(beat, evening - timedelta(hours=5))
    [line] = found(evening)
    assert line == "[warn] operations: the retrainer has shown no progress for 5.0 hours: it hangs or is down"
    assert found(evening + timedelta(days=1)) == []  # an old session's review says nothing about today
    beat.write_text('{"at": "nonsense"}', encoding="utf-8")
    assert len(found(evening)) == 1
