"""Alerts to Discord or Telegram, always also to `logs/alerts.log` (SPEC §11).

Immediate alerts: errors, data gaps, risk vetoes, halts, reconciliation mismatches, promotions.
Daily summary: P&L of each sleeve and shadow, trades, slippage, anything unusual.

Sending an alert never raises: a failing webhook is written to the log file, so a chat outage
can't stop the runner. Identical alerts within `dedupe_minutes` are sent once (a stuck condition
checked every minute shouldn't post every minute). Webhook URLs and tokens come from `.env` and are
never logged.

The paper runner also stores a critical alert that surely didn't arrive (no connection, or the service turned
it away) and tries again every minute until it arrives, in a thread of its own, for up to a day
(`Alerter.keep_unsent`).
One that may have arrived, e.g. without an answer, isn't sent again: it is only in the log file. But if the
service stops during a later try, the alert is sent again after the restart, `CUT_OFF_MAX` times at most.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import Any, Protocol

import httpx

from walkforward.secrets import Secrets

log = logging.getLogger(__name__)

DISCORD_LIMIT = 2000
TELEGRAM_LIMIT = 4096
RESEND_SECONDS = 60.0
RESEND_HOURS = 24  # older ones are dropped, and so are the oldest of more than RESEND_MAX
RESEND_MAX = 20
CUT_OFF_MAX = 3  # a try cut off by a stop is repeated this often: a second copy is better than none
TURNED_AWAY = frozenset({429, 503})  # too many messages, service unavailable: not taken


class NotDeliveredError(RuntimeError):
    """The message surely did not arrive, so it may be sent again."""


NOT_DELIVERED = (NotDeliveredError, httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout)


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
    cut_off: int = 0  # tries during which the service stopped: it may have arrived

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


def _check(service: str, status: int) -> None:
    if status >= 400:
        raise (NotDeliveredError if status in TURNED_AWAY else RuntimeError)(f"{service} HTTP {status}")


class DiscordSink:
    name = "discord"

    def __init__(self, url: str, client: httpx.Client) -> None:
        self._url = url
        self._client = client

    def send(self, alert: Alert) -> None:
        resp = self._client.post(self._url, json={"content": alert.text(DISCORD_LIMIT)})
        _check("Discord webhook", resp.status_code)


class TelegramSink:
    name = "telegram"

    def __init__(self, token: str, chat_id: str, client: httpx.Client) -> None:
        self._url = f"https://api.telegram.org/bot{token}/sendMessage"
        self._chat_id = chat_id
        self._client = client

    def send(self, alert: Alert) -> None:
        text = alert.text(TELEGRAM_LIMIT).replace("**", "")
        resp = self._client.post(self._url, json={"chat_id": self._chat_id, "text": text})
        _check("Telegram", resp.status_code)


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
        self._unsent_file: Path | None = None  # None: a failed alert is not sent again
        self._unsent: list[tuple[str, Alert]] = []  # sink's name, alert; oldest first
        self._sending: list[tuple[str, Alert]] = []  # the one being tried right now
        self._lock = threading.Lock()  # for `_unsent`, its file and `_resender`; never held while sending
        self._resender: threading.Thread | None = None

    def send(self, level: Level, title: str, body: str = "", *, dedupe: bool = True) -> bool:
        """Send an alert; returns False if it was suppressed as a duplicate."""
        at = self.now()
        key = (level.value, title, body)
        last = self._last_sent.get(key)
        if dedupe and last is not None and at - last < self.dedupe:
            return False
        self._last_sent[key] = at
        alert = Alert(level, title, body, at)
        self._write(alert)
        for sink in self.remote:
            try:
                sink.send(alert)
            except Exception as exc:
                log.warning("alert via %s failed: %s", sink.name, type(exc).__name__)
                self._write(Alert(Level.WARN, f"alert via {sink.name} failed", type(exc).__name__, at))
                if level is Level.CRITICAL and isinstance(exc, NOT_DELIVERED):
                    self._keep(sink.name, alert)
        return True

    def _write(self, alert: Alert) -> None:
        """To the log file. If that fails (a full disk), the alert still goes to the other sinks."""
        try:
            self.file_sink.send(alert)
        except OSError as exc:
            log.error("alert %r not written to the file: %s", alert.title, type(exc).__name__)

    # ---------------------------------------------------------------- critical alerts that didn't arrive
    def keep_unsent(self, path: Path) -> None:
        """From now on send critical alerts again that didn't arrive, first those left in `path` by an earlier
        run. One that was being sent when that run stopped may have arrived: it is sent again and says so, but
        after `CUT_OFF_MAX` such stops only named in the log file. For one process per file: two would send
        the same alerts."""
        given_up, changed = [], False
        with self._lock:
            self._unsent_file = path
            for row in self._load():
                try:
                    alert = Alert(
                        Level.CRITICAL, row["title"], row["body"], datetime.fromisoformat(row["at"]),
                        int(row.get("cut_off", 0)) + bool(row.get("sending")),
                    )  # fmt: skip
                    texts = (row["sink"], alert.title, alert.body)
                    if alert.at.tzinfo is None or not all(isinstance(t, str) for t in texts):
                        raise ValueError
                except (ValueError, KeyError, TypeError):
                    log.warning("an unusable row in %s was dropped", path.name)
                    continue
                changed = changed or bool(row.get("sending"))
                if alert.cut_off > CUT_OFF_MAX:
                    given_up.append(alert)
                else:
                    self._unsent.append((row["sink"], alert))
            if changed:
                self._store()
        self._name("alerts possibly not delivered", given_up)
        self._start_resending()

    def _load(self) -> list[Any]:
        assert self._unsent_file is not None
        try:
            rows = json.loads(self._unsent_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):  # none, or damaged by a crash: the alerts are in the log file too
            return []
        return rows if isinstance(rows, list) else []

    def _keep(self, sink: str, alert: Alert) -> None:
        with self._lock:
            if self._unsent_file is None:
                return
            dropped = self._add((sink, alert), len(self._unsent))
        self._name("alerts never delivered", dropped)
        self._start_resending()

    def _add(self, entry: tuple[str, Alert], place: int) -> list[Alert]:
        """Under the lock: let an alert wait, unless the same one does already. Returns those dropped."""
        name, alert = entry
        if not any((s, a.title, a.body) == (name, alert.title, alert.body) for s, a in self._unsent):
            self._unsent.insert(place, entry)
        dropped = [a for _, a in self._unsent[:-RESEND_MAX]]
        self._unsent = self._unsent[-RESEND_MAX:]
        self._store()
        return dropped

    def _store(self) -> None:
        """Without the sinks' addresses. A full disk must not stop the caller."""
        assert self._unsent_file is not None
        rows = [
            {"sink": s, "at": a.at.isoformat(), "title": a.title, "body": a.body, "sending": sending,
             "cut_off": a.cut_off}
            for entries, sending in ((self._sending, True), (self._unsent, False))
            for s, a in entries
        ]  # fmt: skip
        tmp = self._unsent_file.with_suffix(".tmp")
        try:
            tmp.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self._unsent_file)
        except OSError as exc:
            log.warning("unsent alerts not stored: %s", type(exc).__name__)

    def _name(self, what: str, found: list[Alert]) -> None:
        if found:
            self._write(Alert(Level.WARN, what, ", ".join(a.title for a in found), self.now()))

    def resend(self) -> int:
        """Try each unsent alert once; returns how many still wait. During a try the file marks the alert as
        being sent, so that copies after stops can be counted (`keep_unsent`)."""
        oldest = self.now() - timedelta(hours=RESEND_HOURS)
        with self._lock:
            old = [a for _, a in self._unsent if a.at < oldest]
            if old:
                self._unsent = [(s, a) for s, a in self._unsent if a.at >= oldest]
                self._store()
            waiting = list(self._unsent)
        self._name("alerts never delivered", old)
        sinks = {s.name: s for s in self.remote}
        down: set[str] = set()
        for entry in waiting:
            name, alert = entry
            if name in down:
                continue
            with self._lock:
                if entry not in self._unsent:  # dropped for a newer one
                    continue
                self._unsent.remove(entry)
                self._sending = [entry]
                self._store()
            arrived = self._send_late(sinks.get(name), alert)
            dropped = []
            with self._lock:
                self._sending = []
                if arrived:
                    self._store()
                else:
                    down.add(name)
                    dropped = self._add(entry, 0)
            self._name("alerts never delivered", dropped)
        with self._lock:
            return len(self._unsent)

    def _send_late(self, sink: AlertSink | None, alert: Alert) -> bool:
        """False: it surely didn't arrive and may be tried again."""
        if sink is None:  # no longer set up
            self._name("alerts never delivered", [alert])
            return True
        first = f"{alert.at.astimezone(UTC):%Y-%m-%d %H:%M} UTC"
        if alert.cut_off:
            first += "; perhaps a second copy"
        try:
            sink.send(replace(alert, body=f"(late, first tried at {first})\n{alert.body}"))
        except NOT_DELIVERED:
            return False
        except Exception as exc:
            log.warning("late alert via %s failed: %s", sink.name, type(exc).__name__)
            self._name("alerts possibly not delivered", [alert])
        else:
            log.info("late alert via %s delivered: %s", sink.name, alert.title)
        return True

    def _start_resending(self) -> None:
        with self._lock:
            running = self._resender is not None and self._resender.is_alive()
            if running or not self._unsent:
                return
            thread = threading.Thread(target=self._resend_loop, name="unsent alerts", daemon=True)
            self._resender = thread
            try:
                thread.start()
            except RuntimeError as exc:  # no more threads: the next failed alert or start tries again
                self._resender = None
                log.error("unsent alerts are not sent again for now: %s", exc)

    def _resend_loop(self) -> None:
        while True:
            time.sleep(RESEND_SECONDS)
            try:
                self.resend()
            except Exception:
                log.exception("sending unsent alerts failed")
            with self._lock:
                if not self._unsent:
                    self._resender = None
                    return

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
