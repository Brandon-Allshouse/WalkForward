"""A small, complete WF_ROOT for the dashboard tests: configs, live state, logs, registry, models, docs."""

from __future__ import annotations

import json
import shutil
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from tests.costs.test_fills import intent, manager
from walkforward.engine.orders import Side
from walkforward.live.brokers.base import LiveOrderKind
from walkforward.live.brokers.sim import SimLiveBroker
from walkforward.models.registry import load_model_config
from walkforward.research.registry import Registry, RunRecord

REPO = Path(__file__).resolve().parents[2]
NOW = datetime(2027, 2, 2, 21, 0, tzinfo=UTC)  # 16:00 ET on Tuesday 2027-02-02
SESSIONS = [date(2027, 1, 29), date(2027, 2, 1), date(2027, 2, 2)]

JOURNAL = """# Research journal

## Studies

### Index by type and outcome

| Type | Passed its test | Lead | Failed | Waiting |
|---|---|---|---|---|
| Funds | | `odd-funds` (only lowers risk) | | `next-one` |

Measurements, not tests: `spreads`.

### Every study

**Waiting** (rules written, not run):
- 2027-01-31 [the next one](research_journal/2027-01-31-next-one.md): needs $1,000
  and data.

**Finished:**

- 2027-01-30 [odd funds](research_journal/2027-01-30-odd-funds.md): **a lead.** Sharpe 0.40 vs
  [SPY](roadmap.md) 0.50.
- 2027-01-29 [spreads](research_journal/2027-01-29-spreads.md): a measurement.

## Ablations
"""
ROADMAP = """# Research roadmap

## What works

Nothing yet; closest is `2027-01-30-odd-funds`.

## Waiting (pre-registered, not run)

The next one.
"""


SHADOWS = """  model_shadows:
    - name: ridge_15m_lean_shadow
      model_version: ridge_15m_lean-20261221-010552-15cc7844
      start: 2026-12-17
    - name: ridge_30m_lean_shadow
      model_version: ridge_30m_lean-20261221-012334-2b7b429c
      start: 2026-12-18
"""


def with_model_shadows(path: Path) -> None:
    """The two model shadows that ran until 2026-12, back in a copy of system.yaml (the real list is empty)."""
    text = path.read_text(encoding="utf-8")
    line = next(x for x in text.splitlines(keepends=True) if x.startswith("  model_shadows: []"))
    path.write_text(text.replace(line, SHADOWS), encoding="utf-8")


def _jsonl(path: Path, rows: Sequence[Mapping[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


@pytest.fixture
def wf_root(tmp_path: Path) -> Path:
    shutil.copytree(REPO / "configs", tmp_path / "configs")
    with_model_shadows(tmp_path / "configs" / "system.yaml")
    live = tmp_path / "data" / "live"

    # xs_reversal_long: three sessions across a month end, a filled buy, a partial sell, an open order
    broker = SimLiveBroker()
    m = manager(live, "xs_reversal_long", broker, at=datetime(2027, 2, 2, 14, 31, tzinfo=UTC))
    buy = m.submit(intent("SPY", Side.BUY, LiveOrderKind.LIMIT, 100.0, limit_price=101.0, decided=NOW))
    broker.fill(buy.client_order_id, 10, 100.2)  # +20 bps
    sell = m.submit(intent("QQQ", Side.SELL, LiveOrderKind.LIMIT, 200.0, limit_price=199.0, decided=NOW))
    broker.fill(sell.client_order_id, 4, 199.8)
    m.submit(intent("IWM", Side.BUY, LiveOrderKind.LIMIT, 50.0, limit_price=50.5, decided=NOW))
    m.sync()
    m.close()
    equity = [100_000.0, 100_500.0, 100_250.0]
    _jsonl(live / "xs_reversal_long" / "equity.jsonl",
           [{"session": d.isoformat(), "equity": e, "cash": e} for d, e in zip(SESSIONS, equity, strict=True)])  # fmt: skip
    track = live / "xs_reversal_long" / "tracking"
    track.mkdir(parents=True)
    pd.DataFrame(
        {"session": [d.isoformat() for d in SESSIONS[1:]], "paper_equity": equity[1:],
         "sim_equity": [100_400.0, 100_300.0], "gap": [100.0, -50.0]}
    ).to_csv(track / "sessions.csv", index=False)  # fmt: skip

    # orb_probe: halted, one session of equity, no fills
    h = manager(live, "orb_probe", SimLiveBroker(), at=NOW)
    h.set_value("halted", "daily loss limit")
    h.close()
    _jsonl(
        live / "orb_probe" / "equity.jsonl", [{"session": "2027-02-02", "equity": 99_000.0, "cash": 99_000.0}]
    )
    # model_sleeve: never ran (no folder)

    snaps = tmp_path / "data" / "collected" / "snapshots"
    snaps.mkdir(parents=True)
    for d, r in zip(SESSIONS[1:], [0.01, -0.02], strict=True):
        pd.DataFrame({"session": [d], "ret_SPY": [r]}).to_parquet(
            snaps / f"{d.isoformat()}.parquet", index=False
        )

    logs = tmp_path / "logs"
    _jsonl(logs / "heartbeat" / "runner.json", [{"at": "2027-02-02T20:59:30+00:00", "sleeves": {}}])
    alerts = [
        {
            "at": "2027-02-02T15:00:00+00:00",
            "level": "warn",
            "title": "orb_probe: parity mismatch",
            "body": "x",
        },
        {"at": "2027-02-02T16:00:00+00:00", "level": "critical", "title": "orb_probe halted", "body": "loss"},
        {"at": "2027-02-02T16:30:00+00:00", "level": "info", "title": "Daily summary", "body": "ok"},
        {"at": "2027-01-20T16:30:00+00:00", "level": "warn", "title": "old", "body": "old"},
    ]
    _jsonl(logs / "alerts.log", alerts)
    with (logs / "alerts.log").open("a", encoding="utf-8") as fh:
        fh.write("not json\n")

    reviews = tmp_path / "reports" / "review"
    reviews.mkdir(parents=True)
    (reviews / "2027-02-02.md").write_text(
        "# Daily review 2027-02-02\n\nStatus: **warn**\n", encoding="utf-8"
    )
    (reviews / "2027-02-01.md").write_text("# Daily review 2027-02-01\n\nNo status line\n", encoding="utf-8")
    (reviews / "notes.md").write_text("not a review\n", encoding="utf-8")
    (live / "journal.md").write_text("# Journal\n\n- a line\n", encoding="utf-8")

    docs = tmp_path / "docs"
    (docs / "research_journal").mkdir(parents=True)
    (docs / "journal.md").write_text(JOURNAL, encoding="utf-8")
    (docs / "roadmap.md").write_text(ROADMAP, encoding="utf-8")
    for name in ("2027-01-30-odd-funds", "2027-01-29-spreads", "2027-01-31-next-one"):
        (docs / "research_journal" / f"{name}.md").write_text(f"# {name}\n", encoding="utf-8")
    (docs / "ideas_backlog.md").write_text("# Ideas\n", encoding="utf-8")
    (docs / "research_journal" / "2027-01-31-idea.md").write_text("# An idea\n", encoding="utf-8")

    registry = Registry(tmp_path / "experiments" / "registry.db")
    fields: dict[str, Any] = {
        "kind": "backtest", "strategy": "s", "author": "human", "config": {}, "config_hash": "c" * 40,
        "git_commit": "abc", "data_hash": "d" * 40, "feature_hash": "", "seed": 1, "start": "2016-01-04",
        "end": "2026-06-15", "checks": [{"passed": True}, {"passed": False}], "report_path": "reports/runs/r.html",
    }  # fmt: skip
    registry.record_run(
        RunRecord(run_id="run-a", name="good", metrics={"sharpe": 1.2, "trades": 10}, **fields)
    )
    registry.record_run(
        RunRecord(run_id="run-b", name="model", metrics={"sharpe": {"1.0": -0.3, "2.0": -0.9}}, **{**fields, "kind": "walk_forward"})
    )  # fmt: skip
    # a study script's run: its numbers sit under `rows`, its config names the study, no report
    rows = {
        "late": {"sharpe": 0.1, "spy_sharpe": 0.9},
        "all": {"sharpe": 0.4, "spy_sharpe": 0.5, "drawdown": -0.2},
    }
    registry.record_run(
        RunRecord(
            run_id="run-c", name="odd_funds",
            metrics={"sharpe": {"1.0": 0.4, "2.0": 0.1}, "deflated_sharpe": 0.0, "rows": rows},
            **{**fields, "strategy": "etf:odd", "config": {"journal": "2027-01-30-odd-funds"}, "report_path": "",
               "checks": [{"name": "t", "passed": False}, {"name": "2x", "passed": True}]},
        )
    )  # fmt: skip
    registry.record_agent_run(
        "weekly", "sonnet", 0.15, 14, 68.0, "ok", note="tested one", at=datetime(2027, 1, 31, 13, tzinfo=UTC)
    )
    registry.record_agent_run("triage", "haiku", 0.05, 3, 10.0, "ok", at=datetime(2027, 2, 1, 13, tzinfo=UTC))

    models = tmp_path / "experiments" / "models"
    for version, sharpe in [("ridge_15m-20270101-090000-aaaaaaaa", {"1.0": 0.7, "2.0": 0.1}),
                            ("lgbm_5d-20270115-090000-bbbbbbbb", 0.4)]:  # fmt: skip
        folder = models / version
        folder.mkdir(parents=True)
        (folder / "config.json").write_text(
            json.dumps({"name": version.split("-")[0], "label": "15m"}), encoding="utf-8"
        )
        summary = {
            "feature_set": "intraday_v1",
            "windows": [{"test_start": "2021-07-27", "test_end": "2021-10-26"}, {"test_end": "2026-06-16"}],
            "evaluation": {
                "ic_mean": 0.019,
                "ic_tstat": 15.4,
                "sharpe": sharpe,
                "trades": 20,
                "deflated": 0.0,
            },
        }
        (folder / "summary.json").write_text(json.dumps(summary), encoding="utf-8")
    # each model shadow's version (`SHADOWS`), with its research daily returns
    for name, stamp in [
        ("ridge_15m_lean", "20261221-010552-15cc7844"),
        ("ridge_30m_lean", "20261221-012334-2b7b429c"),
    ]:
        shadow_model = models / f"{name}-{stamp}"
        shadow_model.mkdir()
        cfg = load_model_config(tmp_path / "configs" / "models" / f"{name}.yaml")
        (shadow_model / "config.json").write_text(cfg.model_dump_json(), encoding="utf-8")
        pd.DataFrame(
            {"session": pd.bdate_range("2025-01-01", periods=300).date, "1.0": [0.001, -0.0005, 0.0002] * 100}
        ).to_csv(shadow_model / "daily_returns.csv", index=False)
    shadows = live / "shadows" / "overnight_shadow"
    shadows.mkdir(parents=True)
    pd.DataFrame(
        {"session": [d.isoformat() for d in SESSIONS], "equity": [100_000.0, 100_200.0, 100_100.0]}
    ).to_csv(shadows / "equity.csv", index=False)
    fills = {
        "timestamp": ["2027-01-29T09:30:00-05:00", "2027-02-01T09:30:00-05:00"],
        "side": ["buy", "sell"],
        "reason": ["strategy", "strategy"],
    }
    pd.DataFrame(fills).to_csv(shadows / "fills.csv", index=False)
    model_live = live / "models" / "ridge_15m_lean_shadow"
    model_live.mkdir(parents=True)
    pd.DataFrame({"session": [d.isoformat() for d in SESSIONS[1:]], "return": [0.001, -0.002]}).to_csv(
        model_live / "daily.csv", index=False
    )
    (model_live / "summary.json").write_text(
        json.dumps({"sessions": 2, "trades": 7, "ic": 0.01}), encoding="utf-8"
    )
    broken = models / "broken-20270120-090000-cccccccc"
    broken.mkdir()
    (broken / "summary.json").write_text("{not json", encoding="utf-8")
    return tmp_path
