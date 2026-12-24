"""Alerts: sinks, dedupe, failures never raise, secrets never logged (no network)."""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from walkforward.monitoring import alerts
from walkforward.monitoring.alerts import (
    CUT_OFF_MAX,
    DISCORD_LIMIT,
    RESEND_HOURS,
    RESEND_MAX,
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


class Network:
    """The webhook's side: `answer` is a status, or the error the client sees."""

    def __init__(self, answer: int | type[httpx.TransportError]) -> None:
        self.answer = answer
        self.got: list[str] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        if not isinstance(self.answer, int):
            raise self.answer("no network", request=req)
        if self.answer < 400:
            self.got.append(json.loads(req.content)["content"])
        return httpx.Response(self.answer)


def stopped(alert: Alert) -> None:
    raise KeyboardInterrupt


@pytest.fixture
def resending(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    """Alerters that store unsent alerts in one file, as before and after a restart; no thread."""
    monkeypatch.setattr(Alerter, "_start_resending", lambda self: None)
    clock = {"now": T0}
    net = Network(httpx.ConnectError)

    def make() -> Alerter:
        secrets = Secrets.model_validate({"discord_webhook_url": HOOK})
        alerter = build_alerter(
            secrets, tmp_path, transport=httpx.MockTransport(net), now=lambda: clock["now"]
        )
        alerter.keep_unsent(tmp_path / "unsent.json")
        return alerter

    return make, net, clock, tmp_path / "unsent.json"


def test_an_unsent_critical_alert_is_sent_once_the_network_is_back(resending) -> None:  # type: ignore[no-untyped-def]
    make, net, clock, path = resending
    alerter = make()
    alerter.critical("missed session: 2026-12-24", "No decision: muni.")
    alerter.warn("only a warning")
    assert "SECRETTOKEN" not in path.read_text(encoding="utf-8")
    assert alerter.resend() == 1  # still down
    net.answer = 204
    clock["now"] = T0 + timedelta(minutes=5)
    after = make()  # and it survives a restart
    assert after.resend() == 0
    [text] = net.got
    assert "missed session: 2026-12-24" in text
    assert "No decision: muni." in text
    assert "2027-01-04 15:00 UTC" in text  # it says that it is late
    assert after.resend() == 0
    assert make().resend() == 0
    assert len(net.got) == 1
    assert "SECRETTOKEN" not in (path.parent / "alerts.log").read_text(encoding="utf-8")


@pytest.mark.parametrize("answer", [httpx.ConnectTimeout, httpx.PoolTimeout, 429, 503])
def test_what_surely_did_not_arrive_is_kept(resending, answer) -> None:  # type: ignore[no-untyped-def]
    make, net, _, _ = resending
    net.answer = answer
    alerter = make()
    alerter.critical("x")
    assert alerter.resend() == 1


@pytest.mark.parametrize("answer", [httpx.ReadTimeout, httpx.RemoteProtocolError, 500, 404])
def test_what_may_have_arrived_is_never_sent_twice(resending, answer) -> None:  # type: ignore[no-untyped-def]
    """No answer, or an unclear one: it may be in the channel already. 404: the address is wrong."""
    make, net, _, _ = resending
    net.answer = answer
    alerter = make()
    alerter.critical("x")
    assert alerter.resend() == 0
    net.answer = httpx.ConnectError
    alerter.critical("y")
    net.answer = answer  # also when it is unclear at a later try
    assert alerter.resend() == 0


def test_an_alert_whose_later_try_was_cut_off_is_sent_again(resending) -> None:  # type: ignore[no-untyped-def]
    """The runner stops while sending: nobody knows if it arrived, and a second copy beats none."""
    make, net, _, path = resending
    alerter = make()
    alerter.critical("cut off")
    alerter.critical("waiting")
    alerter.remote[0].send = stopped
    with pytest.raises(KeyboardInterrupt):
        alerter.resend()
    net.answer = 204
    assert make().resend() == 0
    first, second = net.got
    assert "cut off" in first
    assert "perhaps a second copy" in first
    assert "waiting" in second
    assert "second copy" not in second
    assert "possibly not delivered" not in (path.parent / "alerts.log").read_text(encoding="utf-8")
    assert make().resend() == 0
    assert len(net.got) == 2


def test_a_crash_loop_repeats_an_alert_a_few_times_at_most(resending) -> None:  # type: ignore[no-untyped-def]
    """Each time the service dies while sending: the copies are bounded, then the log file names it."""
    make, _, _, path = resending
    make().critical("x")
    tries = 0
    for _ in range(10):
        alerter = make()
        make()  # a start that ends before its first try doesn't count
        alerter.remote[0].send = stopped
        try:
            assert alerter.resend() == 0
        except KeyboardInterrupt:
            tries += 1
    assert tries == CUT_OFF_MAX + 1
    log = [
        r["body"] for r in lines(path.parent / "alerts.log") if r["title"] == "alerts possibly not delivered"
    ]
    assert log == ["x"]
    assert json.loads(path.read_text(encoding="utf-8")) == []


def test_a_later_try_that_fails_does_not_forget_the_copies(resending) -> None:  # type: ignore[no-untyped-def]
    make, _, _, path = resending
    make().critical("x")
    alerter = make()
    alerter.remote[0].send = stopped
    with pytest.raises(KeyboardInterrupt):
        alerter.resend()
    assert make().resend() == 1  # still down
    [row] = json.loads(path.read_text(encoding="utf-8"))
    assert (row["cut_off"], row["sending"]) == (1, False)


def test_the_same_alert_failing_during_a_later_try_waits_once(resending) -> None:  # type: ignore[no-untyped-def]
    make, net, _, _ = resending
    alerter = make()
    alerter.critical("x", "same")

    def fails_beside(alert: Alert) -> None:
        alerter._keep("discord", Alert(Level.CRITICAL, "x", "same", T0 + timedelta(minutes=31)))
        raise httpx.ConnectError("no network")

    send, alerter.remote[0].send = alerter.remote[0].send, fails_beside
    assert alerter.resend() == 1
    alerter.remote[0].send = send
    net.answer = 204
    assert alerter.resend() == 0
    assert len(net.got) == 1


def test_a_full_list_stays_bounded_when_a_try_fails(resending) -> None:  # type: ignore[no-untyped-def]
    make, _, _, path = resending
    alerter = make()
    for i in range(RESEND_MAX):
        alerter.critical(f"alert {i}")

    def fails_beside(alert: Alert) -> None:
        alerter._keep("discord", Alert(Level.CRITICAL, "new", "", T0))
        raise httpx.ConnectError("no network")

    alerter.remote[0].send = fails_beside
    assert alerter.resend() == RESEND_MAX
    assert "alerts never delivered" in (path.parent / "alerts.log").read_text(encoding="utf-8")


def test_a_thread_that_cannot_start_does_not_stop_the_caller(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    net = Network(httpx.ConnectError)
    secrets = Secrets.model_validate({"discord_webhook_url": HOOK})
    alerter = build_alerter(secrets, tmp_path, transport=httpx.MockTransport(net), now=lambda: T0)
    alerter.keep_unsent(tmp_path / "unsent.json")
    monkeypatch.setattr(alerts, "RESEND_SECONDS", 0.01)
    with monkeypatch.context() as m:
        m.setattr(threading.Thread, "start", lambda self: (_ for _ in ()).throw(RuntimeError("no thread")))
        assert alerter.critical("x")
    assert alerter._resender is None
    dead = threading.Thread(target=lambda: None)
    dead.start()
    dead.join()
    alerter._resender = dead  # one that died is replaced
    net.answer = 204
    alerter._start_resending()
    _wait(lambda: len(net.got) == 1)


def test_an_unwritable_log_file_does_not_stop_the_alert(tmp_path: Path) -> None:
    (tmp_path / "alerts.log").mkdir()
    net = Network(204)
    secrets = Secrets.model_validate({"discord_webhook_url": HOOK})
    alerter = build_alerter(secrets, tmp_path, transport=httpx.MockTransport(net), now=lambda: T0)
    assert alerter.critical("x")
    assert len(net.got) == 1


def test_unsent_alerts_are_bounded_in_number_and_age(resending) -> None:  # type: ignore[no-untyped-def]
    make, net, clock, path = resending
    alerter = make()
    for i in range(RESEND_MAX + 5):
        alerter.critical(f"alert {i}")
    alerter.send(Level.CRITICAL, f"alert {RESEND_MAX}", dedupe=False)  # already waiting
    kept = [row["title"] for row in json.loads(path.read_text(encoding="utf-8"))]
    assert kept == [f"alert {i}" for i in range(5, RESEND_MAX + 5)]
    net.answer = 204
    clock["now"] = T0 + timedelta(hours=RESEND_HOURS, minutes=1)
    assert alerter.resend() == 0
    assert net.got == []
    log = [r["title"] for r in lines(path.parent / "alerts.log")]
    assert log.count("alerts never delivered") == 6  # five for want of room, then the old ones


@pytest.mark.parametrize(
    "row",
    [
        1,
        {"sink": "discord"},
        {"sink": "discord", "title": "bad", "body": "", "at": "2027-01-04T15:00:00"},  # no time zone
        {"sink": "discord", "title": "bad", "body": "", "at": "yesterday"},
        {"sink": "discord", "title": "bad", "body": None, "at": T0.isoformat()},
    ],
)
def test_one_unusable_stored_alert_does_not_block_the_others(resending, row: object) -> None:  # type: ignore[no-untyped-def]
    make, net, _, path = resending
    good = {"sink": "discord", "title": "good", "body": "", "at": T0.isoformat()}
    path.write_text(json.dumps([row, good]), encoding="utf-8")
    net.answer = 204
    assert make().resend() == 0
    assert ["good" in text for text in net.got] == [True]


@pytest.mark.parametrize("content", ["", "{}", "3", "null"])
def test_a_damaged_file_of_unsent_alerts_is_ignored(resending, content: str) -> None:  # type: ignore[no-untyped-def]
    make, _, _, path = resending
    path.write_text(content, encoding="utf-8")
    assert make().resend() == 0


def test_a_file_that_cannot_be_written_does_not_stop_the_caller(resending, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    make, _, _, path = resending
    path.mkdir()
    alerter = make()
    assert alerter.critical("x")
    assert alerter.resend() == 1  # kept in memory


def _wait(done: Callable[[], bool]) -> None:
    pause = threading.Event()
    for _ in range(500):
        if done():
            return
        pause.wait(0.01)
    raise AssertionError("timed out")


def test_later_tries_run_beside_the_jobs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(alerts, "RESEND_SECONDS", 0.01)
    net = Network(httpx.ConnectError)
    threads: list[int] = []

    def handler(req: httpx.Request) -> httpx.Response:
        threads.append(threading.get_ident())
        return net(req)

    secrets = Secrets.model_validate({"discord_webhook_url": HOOK})
    alerter = build_alerter(secrets, tmp_path, transport=httpx.MockTransport(handler), now=lambda: T0)
    alerter.keep_unsent(tmp_path / "unsent.json")
    alerter.critical("x")
    _wait(lambda: len(threads) > 3)
    net.answer = 204
    _wait(lambda: len(net.got) == 1)
    assert threads[0] == threading.get_ident()
    assert threading.get_ident() not in threads[1:]
    _wait(lambda: alerter._resender is None)  # done: no idle thread
    net.answer = httpx.ConnectError
    alerter.critical("y")  # and it starts again
    net.answer = 204
    _wait(lambda: len(net.got) == 2)
