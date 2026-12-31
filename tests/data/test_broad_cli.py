"""`wf universe broad` commands, with the mocked market."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import httpx
import pandas as pd
import pytest
from typer.testing import CliRunner

from tests.data.broad_api import CONFIG, BroadApi, broad_context, directories, reference
from walkforward.cli import app
from walkforward.data import broad, broad_cli, service
from walkforward.data.bars import Feed, Timeframe
from walkforward.data.broad_universe import load_broad_config

runner = CliRunner()


@pytest.fixture
def config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    api = BroadApi()
    reference(tmp_path)
    monkeypatch.setattr(broad, "sweep_chunks", lambda _c: [["AAPL", "GONE", "MSFT", "XETF"]])
    monkeypatch.setattr(
        broad_cli, "_context", lambda _c, offline: broad_context(tmp_path, api, offline=offline)
    )
    span = (date(2016, 1, 1), date(2016, 6, 1))
    service.fetch(broad_context(tmp_path, api), ["AAPL", "MSFT"], *span, Timeframe.DAY1, Feed.SIP)
    path = tmp_path / "tb.yaml"
    path.write_text(CONFIG, encoding="utf-8")
    return str(path)


def invoke(command: str, config: str, *more: str) -> str:
    out = runner.invoke(app, ["universe", "broad", command, "-c", config, *more])
    assert out.exit_code == 0, out.output
    return out.output


def test_all_steps(config: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert "sweep complete: 1 chunks fetched, 4 tickers" in invoke("sweep", config)
    directories(tmp_path / "universe" / "tb" / "directories")
    assert "2 to fetch" in invoke("fetch", config, "--plan")
    assert "done:" in invoke("fetch", config)
    assert "distinct members, bands top, rest" in invoke("build", config)
    done = invoke("endings", config)
    assert "1 finished lives" in done
    assert "WARNING" not in done
    known = "    GONE: {last_session: 2016-04-15, loss: 1.0, note: right}\n    TYPO: {last_session: 2016-04-14, loss: 0, note: x}\n"
    listed = tmp_path / "known.yaml"
    listed.write_text(
        Path(config).read_text(encoding="utf-8") + "\nendings:\n  known_losses:\n" + known, encoding="utf-8"
    )
    done = invoke("endings", str(listed))
    assert (
        "WARNING: 1 known_losses entries match no finished life, so they have no effect: TYPO 2016-04-14"
        in done
    )
    assert "## Members" in invoke("report", config)
    assert "0 breaks without an action" in invoke("missing", config)
    beside = tmp_path / "reserve" / "known_losses.yaml"
    beside.parent.mkdir()
    rows = [f"  {s}: {{last_session: 2016-04-15, loss: 0.5, note: made up}}\n" for s in ("GONE", "SHUT")]
    beside.write_text("known_losses:\n" + rows[1], encoding="utf-8")
    done = invoke("endings", config)
    assert "WARNING: 1 known_losses entries of the reserve match no finished life" in done
    assert "SHUT" not in done
    beside.write_text("known_losses:\n" + rows[0], encoding="utf-8")
    assert "WARNING" not in invoke("endings", config)
    table = pd.read_parquet(tmp_path / "universe" / "tb" / "endings.parquet")
    assert table[["cause", "loss"]].to_numpy().tolist() == [["known_loss", 0.5]]
    (beside.parent / "assignment.parquet").write_bytes(b"")
    (beside.parent / "added_actions.yaml").write_text("actions: []\n", encoding="utf-8")
    (beside.parent / "dividend_corrections.yaml").write_text("corrections: []\n", encoding="utf-8")
    beside.unlink()
    stopped = runner.invoke(app, ["universe", "broad", "endings", "-c", config])
    assert stopped.exit_code == 1
    assert "known_losses.yaml is missing" in stopped.output
    (beside.parent / "assignment.parquet").unlink()
    halved = pd.DataFrame(
        [("GONE", date(2016, 4, 15), 0.5, 0.5, 1.0)], columns=["symbol", "day", "opened", "held", "shares"]
    )
    monkeypatch.setattr(broad, "missing_actions", lambda *_a: halved)
    out = invoke("missing", config)
    assert "GONE" in out
    assert "1 breaks without an action; real events belong in configs/added_actions.yaml" in out
    assert (tmp_path / "universe" / "tb" / "quality.md").exists()


def test_listings(config: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    empty = httpx.MockTransport(lambda _r: httpx.Response(200, text=""))
    monkeypatch.setattr(broad_cli, "_web", lambda: httpx.Client(transport=empty))
    monkeypatch.setattr("walkforward.data.ratelimit.IntervalLimiter.acquire", lambda _self: None)
    assert "0 directory copies saved (3 requests)" in invoke("listings", config)


def test_errors_are_messages(config: str) -> None:
    out = runner.invoke(app, ["universe", "broad", "build", "-c", config])
    assert out.exit_code == 1
    assert "error: the ticker sweep lacks 1 chunk(s)" in out.output
    assert runner.invoke(app, ["universe", "broad", "build", "-c", "none.yaml"]).exit_code == 1


def test_real_context_uses_the_jobs_own_rate_limit() -> None:
    ctx = broad_cli._context(load_broad_config(), offline=True)
    assert ctx.config.data.rate_limit_per_minute == 100
    assert isinstance(broad_cli._web(), httpx.Client)
