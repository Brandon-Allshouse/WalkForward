"""A small project with real SQLite files, a backup folder, and a cheap key derivation."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from walkforward.backup import crypt
from walkforward.config import BackupConfig, ModelShadowConfig, SystemConfig, load_config
from walkforward.live.oms import SCHEMA as ORDER_SCHEMA
from walkforward.research.registry import Registry
from walkforward.secrets import Secrets

REPO = Path(__file__).resolve().parents[2]
PASSWORD = "maple-Tiger-canoe-7-lantern"
SECRETS = Secrets.model_validate({"backup_dir": "C:/cloud/wf", "backup_password": PASSWORD})
CONTAINER = {"WF_IN_CONTAINER": "1"}
SUNDAY = datetime(2027, 1, 3, 23, 15, tzinfo=UTC)  # 18:15 in New York
MODEL = "ridge_15m_lean-20261221-010552-15cc7844"
SHADOW = ModelShadowConfig(name="ms", model_version=MODEL, start=date(2026, 12, 17))


@pytest.fixture(autouse=True)
def cheap_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(crypt, "SCRYPT", (4, 8, 1))


def add_trials(registry: Path, n: int) -> None:
    with closing(sqlite3.connect(registry)) as con, con:
        columns = [r[1] for r in con.execute("PRAGMA table_info(trials)") if r[1] != "id"]
        marks = ",".join("?" * len(columns))
        con.executemany(
            f"INSERT INTO trials ({','.join(columns)}) VALUES ({marks})", [[1] * len(columns)] * n
        )


def add_order(database: Path, cid: str, state: str) -> None:
    values = {
        "client_order_id": cid, "sleeve": "s", "strategy_version": "v", "session": "2026-12-31",
        "decision_time": "t", "symbol": "SPY", "side": "buy", "quantity": 5.0, "kind": "limit", "tif": "day",
        "decision_price": 1.0, "reason": "r", "state": state, "created_at": cid, "updated_at": "t",
    }  # fmt: skip
    with closing(sqlite3.connect(database)) as con, con:
        marks = ",".join("?" * len(values))
        con.execute(f"INSERT INTO orders ({','.join(values)}) VALUES ({marks})", list(values.values()))


def write(path: Path, content: str | bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content.encode() if isinstance(content, str) else content)


@pytest.fixture
def project(tmp_path: Path) -> Iterator[Path]:
    """The live project. Its order database stays open in WAL mode, its newest order only in the -wal file."""
    root = tmp_path / "project"
    for name in ("experiments/registry.db", "experiments/agent/registry.db"):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        Registry(root / name)
        add_trials(root / name, 3)
    with closing(sqlite3.connect(root / "experiments/registry.db")) as con:
        assert con.execute("SELECT COUNT(*) FROM trials").fetchone() == (3,)
    write(root / "data/manifest.sqlite", b"")
    with closing(sqlite3.connect(root / "data/manifest.sqlite")) as con, con:
        con.execute("CREATE TABLE partitions (x)")
    write(root / "data/live/xs/strategy_state.pkl", b"state")
    write(root / "data/live/xs/equity.jsonl", '{"equity": 1}\n')
    orders = sqlite3.connect(root / "data/live/xs/oms.sqlite")
    orders.execute("PRAGMA journal_mode=WAL")
    orders.execute("PRAGMA wal_autocheckpoint=0")
    orders.executescript(ORDER_SCHEMA)
    add_order(root / "data/live/xs/oms.sqlite", "a1", "filled")
    add_order(root / "data/live/xs/oms.sqlite", "a2", "submitted")
    write(root / "logs/alerts.log", "hello\n" * 1000)
    write(root / "logs/.env.old", "ALPACA_SECRET_KEY=never")
    write(root / "agent/AGENT.md", "rules")
    write(root / "agent/.credentials.json", "never")
    write(root / "agent/github.key", "never")
    write(root / "data/reserve/assignment.parquet", b"\x00\xff" * 50)
    write(root / "data/actions/changes.jsonl", "{}")
    write(root / "data/actions/actions.parquet", b"fetched again")
    write(root / "experiments/runs/r1/config.json", "{}")
    write(root / f"experiments/models/{MODEL}/model.pkl", b"model")
    write(root / "experiments/models/unused-20260101-000000-00000000/model.pkl", b"old")
    write(root / ".env", "ALPACA_SECRET_KEY=never")
    yield root
    orders.close()


@pytest.fixture
def cloud(tmp_path: Path) -> Path:
    folder = tmp_path / "cloud"
    folder.mkdir()
    return folder


@pytest.fixture
def system(tmp_path: Path, cloud: Path) -> SystemConfig:
    """The real config (its real file lists), pointed at the test folders; no sleeve but one model shadow."""
    real = load_config(REPO / "configs" / "system.yaml", SystemConfig)
    values = real.backup.model_dump() | {
        "mount": str(cloud), "notes_mount": str(tmp_path / "notes"), "min_free_gb": 0,
        "state_file": str(tmp_path / "state" / "state.json"), "database_timeout_seconds": 30,
    }  # fmt: skip
    paper = real.paper.model_copy(
        update={"sleeves": [], "shadows": [], "model_shadows": [SHADOW],
                "logs_dir": tmp_path / "service-logs"}
    )  # fmt: skip
    return real.model_copy(update={"backup": BackupConfig.model_validate(values), "paper": paper})
