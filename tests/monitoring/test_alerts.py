"""Alerts: sinks, dedupe, failures never raise, secrets never logged (no network)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx

from walkforward.monitoring.alerts import (
    DISCORD_LIMIT,
    Alert,
    Alerter,
    FileSink,
    Level,
    build_alerter,
)
from walkforward.secrets import Secrets

T0 = datetime(2027, 1, 4, 15, 0, tzinfo=UTC)
HOOK = "https://discord.com/api/webhooks/1/SECRETTOKEN"


def lines(path: Path) -> list[dict[str, str]]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]


def test_text_truncates() -> None:
    a = Alert(Level.WARN, "title", "x" * 5000, T0)
    assert len(a.text(DISCORD_LIMIT)) == DISCORD_LIMIT
    assert a.text(DISCORD_LIMIT).endswith("…")
    assert Alert(Level.INFO, "t", at=T0).text(100) == "\U0001f4ac **t**"


def test_discord_and_telegram_and_file(tmp_path: Path) -> None:
    sent: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        sent.append(req)
        return httpx.Response(204)

    secrets = Secrets.model_validate(
        {"discord_webhook_url": HOOK, "telegram_bot_token": "TGTOKEN", "telegram_chat_id": "42"}
    )
    alerter = build_alerter(secrets, tmp_path, transport=httpx.MockTransport(handler), now=lambda: T0)
    assert [s.name for s in alerter.remote] == ["discord", "telegram"]
    assert alerter.critical("Halted", "loss limit")
    assert json.loads(sent[0].content) == {"content": "🚨 **Halted**\nloss limit"}
    assert json.loads(sent[1].content) == {"chat_id": "42", "text": "🚨 Halted\nloss limit"}
    assert lines(tmp_path / "alerts.log") == [
        {"at": T0.isoformat(), "level": "critical", "title": "Halted", "body": "loss limit"}
    ]


def test_dedupe_window(tmp_path: Path) -> None:
    clock = {"now": T0}
    alerter = Alerter(FileSink(tmp_path / "a.log"), dedupe_minutes=30, now=lambda: clock["now"])
    assert alerter.warn("stale data")
    assert not alerter.warn("stale data")
    assert alerter.warn("stale data", "other body")
    assert alerter.send(Level.WARN, "stale data", dedupe=False)
    clock["now"] = T0 + timedelta(minutes=31)
    assert alerter.warn("stale data")
    assert alerter.info("summary")
    assert len(lines(tmp_path / "a.log")) == 5


def test_failing_webhook_never_raises_and_hides_url(tmp_path: Path) -> None:
    def broken(req: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    def down(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=req)

    for handler in (broken, down):
        secrets = Secrets.model_validate({"discord_webhook_url": HOOK})
        folder = tmp_path / handler.__name__
        alerter = build_alerter(secrets, folder, transport=httpx.MockTransport(handler), now=lambda: T0)
        assert alerter.critical("x")
        log = (folder / "alerts.log").read_text(encoding="utf-8")
        assert "alert via discord failed" in log
        assert "SECRETTOKEN" not in log


def test_telegram_error_and_no_remote(tmp_path: Path) -> None:
    secrets = Secrets.model_validate({"telegram_bot_token": "T", "telegram_chat_id": "1"})
    alerter = build_alerter(
        secrets, tmp_path, transport=httpx.MockTransport(lambda r: httpx.Response(400)), now=lambda: T0
    )
    alerter.warn("x")
    assert "alert via telegram failed" in (tmp_path / "alerts.log").read_text(encoding="utf-8")
    assert build_alerter(Secrets(), tmp_path).remote == []
