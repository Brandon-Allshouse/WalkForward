"""Paper trading commands: `wf paper ...` and `wf alerts test` (SPEC §8, §11, §15).

wf paper                  run the paper service (sleeves + shadows) on the market-hours schedule
wf paper check            read-only connectivity check of every sleeve's paper account
wf paper status           halts, kill switch, heartbeat, open orders and positions per sleeve
wf paper halt [--sleeve]  kill switch: create the STOP file (all sleeves, or one)
wf paper resume SLEEVE    remove the STOP files and clear a halt (human decision)
wf paper flatten SLEEVE   cancel working orders and close every position with marketable limits
wf paper eod [--date]     run the end-of-day job now (reconcile, shadows, tracking, parity, summary)
wf paper health           exit 1 if the heartbeat is missing or stale (Docker healthcheck)
wf alerts test            send a test alert to every configured channel
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Annotated, cast

import typer
from apscheduler.executors.pool import ThreadPoolExecutor
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from walkforward.config import SystemConfig, load_system_config
from walkforward.data import service
from walkforward.data.bars import Feed
from walkforward.data.collector import AlpacaStream, Collector, CollectorService
from walkforward.data.live_bars import LiveBars
from walkforward.data.sources.alpaca import AlpacaBarSource
from walkforward.live.brokers.base import Broker, BrokerError
from walkforward.live.guards import ModeGuardError
from walkforward.live.oms import OrderManager
from walkforward.live.runner import HALT_KEY
from walkforward.live.scheduler import PaperService, build_scheduler
from walkforward.monitoring.alerts import Alerter, build_alerter
from walkforward.monitoring.heartbeat import heartbeat_age_seconds, write_heartbeat
from walkforward.secrets import MissingSecretError, Secrets, load_secrets

paper_app = typer.Typer(
    help="Paper trading: champion and intraday sleeves, shadows.", invoke_without_command=True
)
alerts_app = typer.Typer(help="Alert channels.", no_args_is_help=True)

_USER_ERRORS = (MissingSecretError, ModeGuardError, BrokerError, FileNotFoundError, ValueError)


def _now() -> datetime:
    return datetime.now(UTC)


def _system() -> SystemConfig:
    return load_system_config()


def _secrets() -> Secrets:
    return load_secrets()


def _alerter(system: SystemConfig, secrets: Secrets) -> Alerter:
    return build_alerter(secrets, system.paper.logs_dir)


def _service(system: SystemConfig, secrets: Secrets) -> PaperService:
    """The online paper service (replaced in tests)."""
    ctx = service.open_data(system, secrets)
    return PaperService(system, secrets, ctx, _alerter(system, secrets))


@contextmanager
def _errors() -> Iterator[None]:
    try:
        yield
    except _USER_ERRORS as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(1) from exc


def _sleeve_names(system: SystemConfig) -> list[str]:
    return [s.name for s in system.paper.sleeves]


# HTTP client loggers print full request URLs at INFO, and a webhook URL is a secret.
QUIET_LOGGERS = ("httpx", "httpcore", "websockets", "urllib3", "apscheduler")


@contextmanager
def _file_logging(path: Path) -> Iterator[None]:
    """INFO logging to `path` and the console for a long-running service; secrets never logged."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = logging.FileHandler(path, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    for name in QUIET_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)
    try:
        yield
    finally:
        root.removeHandler(handler)
        handler.close()


@paper_app.callback()
def paper(ctx: typer.Context) -> None:
    """Run the paper service (with no subcommand): blocks, trading on the market-hours schedule."""
    if ctx.invoked_subcommand is not None:
        return
    system = _system()
    with _file_logging(system.paper.logs_dir / "paper.log"):
        with _errors():
            svc = _service(system, _secrets())
        svc.startup()
        typer.echo(f"paper service running: {len(svc.sleeves)} sleeves, Ctrl+C to stop")
        try:
            build_scheduler(svc).start()
        except (KeyboardInterrupt, SystemExit):
            typer.echo("stopped")
        finally:
            svc.close()


@paper_app.command("check")
def check() -> None:
    """Read-only check of each sleeve's paper account: keys, clock, equity, positions, open orders."""
    system = _system()
    with _errors():
        svc = _service(system, _secrets())
        for s in svc.sleeves:
            acct = s.broker.account()
            clock = s.broker.clock()
            positions = s.broker.positions()
            orders = s.broker.open_orders()
            market = "open" if clock.is_open else "closed"
            typer.echo(
                f"{s.cfg.name}: equity {acct.equity:,.2f}, cash {acct.cash:,.2f}, "
                f"{len(positions)} positions, {len(orders)} open orders, market {market}"
                + (", TRADING BLOCKED" if acct.trading_blocked else "")
            )
        for cfg in svc.shadow_only:
            typer.echo(f"{cfg.name}: shadow only (no {cfg.keys} keys or disabled)")
        svc.close()


@paper_app.command("status")
def status() -> None:
    """Halts, kill switch, heartbeat, open orders and positions per sleeve (from local state)."""
    system = _system()
    p = system.paper
    age = heartbeat_age_seconds(p.logs_dir / "heartbeat" / "runner.json", _now())
    typer.echo(f"heartbeat: {'none' if age is None else f'{age:.0f} s ago'}")
    if (p.state_dir / "STOP").exists():
        typer.echo("KILL SWITCH ON (all sleeves)")
    for name in _sleeve_names(system):
        db = p.state_dir / name / "oms.sqlite"
        if not db.exists():
            typer.echo(f"{name}: no state yet")
            continue
        oms = OrderManager(db, cast(Broker, None), sleeve=name, strategy_version="-")
        halted = oms.get_value(HALT_KEY)
        stop = (p.state_dir / name / "STOP").exists()
        positions = oms.expected_positions()
        held = ", ".join(f"{s} {q:g}" for s, q in sorted(positions.items())) or "flat"
        typer.echo(
            f"{name}: {'HALTED (' + halted + ')' if halted else 'running'}{', STOP' if stop else ''}; "
            f"{len(oms.orders(open_only=True))} open orders; {held}"
        )
        oms.close()


SleeveOpt = Annotated[str | None, typer.Option("--sleeve", help="One sleeve (default: all).")]


@paper_app.command("halt")
def halt(sleeve: SleeveOpt = None) -> None:
    """Kill switch: no new orders, working orders cancelled at the next check. Positions are kept."""
    system = _system()
    if sleeve is not None and sleeve not in _sleeve_names(system):
        typer.echo(f"error: unknown sleeve {sleeve!r}", err=True)
        raise typer.Exit(1)
    path = system.paper.state_dir / (sleeve or "") / "STOP"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"halted by hand at {_now().isoformat()}\n", encoding="utf-8")
    typer.echo(f"kill switch on: {path}")


@paper_app.command("resume")
def resume(sleeve: Annotated[str, typer.Argument(help="Sleeve to resume.")]) -> None:
    """Remove the STOP files and clear the sleeve's halt; it trades again after its startup check."""
    system = _system()
    if sleeve not in _sleeve_names(system):
        typer.echo(f"error: unknown sleeve {sleeve!r}", err=True)
        raise typer.Exit(1)
    p = system.paper
    for path in (p.state_dir / "STOP", p.state_dir / sleeve / "STOP"):
        path.unlink(missing_ok=True)
    db = p.state_dir / sleeve / "oms.sqlite"
    if db.exists():
        oms = OrderManager(db, cast(Broker, None), sleeve=sleeve, strategy_version="-")
        oms.set_value(HALT_KEY, "")
        oms.log_event("resume", by="human")
        oms.close()
    typer.echo(f"{sleeve} resumed (restart `wf paper` if it isn't running)")


@paper_app.command("flatten")
def flatten(sleeve: Annotated[str, typer.Argument(help="Sleeve to flatten.")]) -> None:
    """Cancel the sleeve's working orders and close every position now (marketable limits)."""
    system = _system()
    with _errors():
        svc = _service(system, _secrets())
        runner = next((s for s in svc.sleeves if s.cfg.name == sleeve), None)
        if runner is None:
            raise ValueError(f"no active sleeve {sleeve!r} (unknown, or no keys)")
        runner.oms.sync()
        sent = runner.flatten("flattened by hand")
        typer.echo(f"{sleeve}: {sent} closing orders sent")
        svc.close()


@paper_app.command("eod")
def eod(on: Annotated[str | None, typer.Option("--date", help="Session (default: today).")] = None) -> None:
    """Run the end-of-day job now and print the summary (also sent as an alert)."""
    system = _system()
    with _errors():
        svc = _service(system, _secrets())
        summary = svc.end_of_day(date.fromisoformat(on) if on else None)
        typer.echo(summary or "not a trading session")
        svc.close()


@paper_app.command("health")
def health(
    max_age: Annotated[float, typer.Option(help="Seconds before the heartbeat counts as stale.")] = 180.0,
    name: Annotated[str, typer.Option(help="Whose heartbeat: runner or collector.")] = "runner",
) -> None:
    """Exit 0 if the runner's (or collector's) heartbeat is fresh, 1 otherwise (Docker healthcheck)."""
    path = _system().paper.logs_dir / "heartbeat" / f"{name}.json"
    age = heartbeat_age_seconds(path, _now())
    if age is None or age > max_age:
        typer.echo(f"unhealthy: heartbeat {'missing' if age is None else f'{age:.0f} s old'}", err=True)
        raise typer.Exit(1)
    typer.echo(f"healthy: heartbeat {age:.0f} s old")


@alerts_app.command("test")
def alerts_test() -> None:
    """Send a test alert to the log file and every configured channel."""
    system = _system()
    alerter = _alerter(system, _secrets())
    alerter.info("walkforward test alert", "If you can read this, alerts work.")
    channels = ", ".join(s.name for s in alerter.remote) or "none (log file only)"
    typer.echo(f"sent to: {channels}; log: {system.paper.logs_dir / 'alerts.log'}")


# ---------------------------------------------------------------- collector
COLLECTOR_EOD = (16, 40)  # after the paper end-of-day job, once IEX history for the day is complete


def _collector_service(system: SystemConfig, secrets: Secrets) -> CollectorService:
    """The online collector (replaced in tests)."""
    ctx = service.open_data(system, secrets)
    assert ctx.alpaca_http is not None
    live = LiveBars(AlpacaBarSource(ctx.alpaca_http, Feed.IEX), ctx.calendar)
    key, secret = secrets.require("alpaca_api_key"), secrets.require("alpaca_secret_key")
    alerter = _alerter(system, secrets)
    return CollectorService(
        Collector(system, ctx, live=live), lambda: AlpacaStream(key, secret), alerter.warn
    )


def build_collector_scheduler(svc: CollectorService, system: SystemConfig) -> BlockingScheduler:
    tz = system.paper.timezone
    sched = BlockingScheduler(timezone=tz, executors={"default": ThreadPoolExecutor(max_workers=1)})
    beat = system.paper.logs_dir / "heartbeat" / "collector.json"

    def minute() -> None:
        try:
            svc.minute()
        except Exception as exc:  # keep collecting at the next minute
            svc.alert("collector error", f"{type(exc).__name__}: {exc}")
        write_heartbeat(beat, _now(), streaming=svc.thread is not None)

    def eod() -> None:
        try:
            svc.end_of_day()
        except Exception as exc:  # reported, retried tomorrow
            svc.alert("collector end of day failed", f"{type(exc).__name__}: {exc}")

    sched.add_job(
        minute, IntervalTrigger(seconds=60, timezone=tz), id="minute", max_instances=1, coalesce=True
    )
    hour, minute_of_hour = COLLECTOR_EOD
    sched.add_job(
        eod, CronTrigger(day_of_week="mon-fri", hour=hour, minute=minute_of_hour, timezone=tz), id="eod"
    )
    return sched


def collect() -> None:
    """Run the live data collector: IEX bars and quotes (websocket, capped) plus polled bars."""
    system = _system()
    with _file_logging(system.paper.logs_dir / "collector.log"):
        with _errors():
            svc = _collector_service(system, _secrets())
        typer.echo(
            f"collector running (websocket cap {system.live_data.websocket_symbol_cap}), Ctrl+C to stop"
        )
        try:
            build_collector_scheduler(svc, system).start()
        except (KeyboardInterrupt, SystemExit):
            typer.echo("stopped")
        finally:
            svc.stop_stream()
