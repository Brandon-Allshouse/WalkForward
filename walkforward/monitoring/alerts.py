"""Alerts to Discord or Telegram, always also to `logs/alerts.log` (SPEC §11).

Immediate alerts: errors, data gaps, risk vetoes, halts, reconciliation mismatches, promotions.
Daily summary: P&L of each sleeve and shadow, trades, slippage, anything unusual.

Sending an alert never raises: a failing webhook is written to the log file, so a chat outage
can't stop the runner. Identical alerts within `dedupe_minutes` are sent once (a stuck condition
checked every minute shouldn't post every minute). Webhook URLs and tokens come from `.env` and are
never logged.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import Protocol

import httpx

from walkforward.secrets import Secrets

log = logging.getLogger(__name__)

DISCORD_LIMIT = 2000
TELEGRAM_LIMIT = 4096


class Level(StrEnum):
    INFO = "info"
    WARN = "warn"
    CRITICAL = "critical"


# speech bubble, warning sign, siren
ICONS = {Level.INFO: "\U0001f4ac", Level.WARN: "\u26a0\ufe0f", Level.CRITICAL: "\U0001f6a8"}


@dataclass(frozen=True)
class Alert:
    level: Level
    title: str
    body: str = ""
    at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def text(self, limit: int) -> str:
        msg = f"{ICONS[self.level]} **{self.title}**"
        if self.body:
            msg += f"\n{self.body}"
        return msg if len(msg) <= limit else msg[: limit - 1] + "…"


class AlertSink(Protocol):
    name: str

    def send(self, alert: Alert) -> None: ...


class FileSink:
    name = "file"

    def __init__(self, path: Path) -> None:
        self.path = path

    def send(self, alert: Alert) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        record = {
            "at": alert.at.isoformat(),
            "level": alert.level.value,
            "title": alert.title,
            "body": alert.body,
        }
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")


class DiscordSink:
    name = "discord"

    def __init__(self, url: str, client: httpx.Client) -> None:
        self._url = url
        self._client = client

    def send(self, alert: Alert) -> None:
        resp = self._client.post(self._url, json={"content": alert.text(DISCORD_LIMIT)})
        if resp.status_code >= 400:
            raise RuntimeError(f"Discord webhook HTTP {resp.status_code}")


class TelegramSink:
    name = "telegram"

    def __init__(self, token: str, chat_id: str, client: httpx.Client) -> None:
        self._url = f"https://api.telegram.org/bot{token}/sendMessage"
        self._chat_id = chat_id
        self._client = client

    def send(self, alert: Alert) -> None:
        text = alert.text(TELEGRAM_LIMIT).replace("**", "")
        resp = self._client.post(self._url, json={"chat_id": self._chat_id, "text": text})
        if resp.status_code >= 400:
            raise RuntimeError(f"Telegram HTTP {resp.status_code}")


class Alerter:
    """Fans an alert out to every sink; the file sink always gets it."""

    def __init__(
        self,
        file_sink: FileSink,
        remote: Sequence[AlertSink] = (),
        *,
        dedupe_minutes: float = 30.0,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.file_sink = file_sink
        self.remote = list(remote)
        self.dedupe = timedelta(minutes=dedupe_minutes)
        self.now = now
        self._last_sent: dict[tuple[str, str, str], datetime] = {}

    def send(self, level: Level, title: str, body: str = "", *, dedupe: bool = True) -> bool:
        """Send an alert; returns False if it was suppressed as a duplicate."""
        at = self.now()
        key = (level.value, title, body)
        last = self._last_sent.get(key)
        if dedupe and last is not None and at - last < self.dedupe:
            return False
        self._last_sent[key] = at
        alert = Alert(level, title, body, at)
        self.file_sink.send(alert)
        for sink in self.remote:
            try:
                sink.send(alert)
            except Exception as exc:
                log.warning("alert via %s failed: %s", sink.name, type(exc).__name__)
                self.file_sink.send(
                    Alert(Level.WARN, f"alert via {sink.name} failed", type(exc).__name__, at)
                )
        return True

    def info(self, title: str, body: str = "") -> bool:
        return self.send(Level.INFO, title, body)

    def warn(self, title: str, body: str = "") -> bool:
        return self.send(Level.WARN, title, body)

    def critical(self, title: str, body: str = "") -> bool:
        return self.send(Level.CRITICAL, title, body)


def build_alerter(
    secrets: Secrets,
    logs_dir: Path,
    *,
    transport: httpx.BaseTransport | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> Alerter:
    """File sink always; Discord and/or Telegram when their settings are in `.env`."""
    client = httpx.Client(timeout=10.0, transport=transport)
    remote: list[AlertSink] = []
    url = secrets.get("discord_webhook_url")
    if url:
        remote.append(DiscordSink(url, client))
    token, chat = secrets.get("telegram_bot_token"), secrets.get("telegram_chat_id")
    if token and chat:
        remote.append(TelegramSink(token, chat, client))
    return Alerter(FileSink(logs_dir / "alerts.log"), remote, now=now)
