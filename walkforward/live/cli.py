"""Paper trading commands: `wf paper ...` and `wf alerts test` (SPEC §8, §11, §15).

wf paper                  run the paper service (sleeves + shadows) on the market-hours schedule
wf paper check            read-only connectivity check of every sleeve's paper account
wf paper status           halts, kill switch, heartbeat, open orders and positions per sleeve
wf paper halt [--sleeve]  kill switch: create the STOP file (all sleeves, or one)
wf paper resume SLEEVE    remove this sleeve's STOP file and clear its halt (human decision)
wf paper resume --all     remove the STOP file for all sleeves; each sleeve's own halt stays
wf paper flatten SLEEVE   cancel working orders and close every position with marketable limits
wf paper decide           today's missed decision by hand (16:30 to 20:00; never a second one)
wf paper eod [--date]     run the end-of-day job now (reconcile, shadows, tracking, parity, summary)
wf paper health           exit 1 if the heartbeat is missing, stale or in the future
wf alerts test            send a test alert to every configured channel

Everything that opens a sleeve's order database runs only in a container (`docker compose run --rm cli paper
status`): opened from Windows, the container's latest orders and fills can be lost (`data/container.py`).
`halt`, the kill switch, and `health` only touch plain files and work everywhere.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, time
from pathlib import Path
from typing import Annotated, cast

import typer
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from walkforward.config import SystemConfig, load_system_config, system_or_defaults
from walkforward.data import service
from walkforward.data.bars import Feed
from walkforward.data.collector import AlpacaStream, Collector, CollectorService
from walkforward.data.container import in_container
from walkforward.data.live_bars import LiveBars
from walkforward.data.sources.alpaca import AlpacaBarSource
from walkforward.live.brokers.base import Broker, BrokerError
from walkforward.live.guards import ModeGuardError
from walkforward.live.jobs import ServiceScheduler, grace_until
from walkforward.live.oms import OrderManager
from walkforward.live.runner import HALT_KEY, LOSS_KEY
from walkforward.live.scheduler import PaperService, build_scheduler
from walkforward.monitoring.alerts import Alerter, build_alerter
from walkforward.monitoring.health import MAX_AGE_SECONDS
from walkforward.monitoring.health import check as check_health
from walkforward.monitoring.heartbeat import JobBeat, heartbeat_age_seconds, write_heartbeat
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


def _system_anyway() -> tuple[SystemConfig, str | None]:
    """For commands that must work with a broken cost table too: they don't need it, and say so. With what is
    wrong."""
    system, problem = system_or_defaults(_system)
    if problem is not None:
        typer.echo(f"WARNING: the cost table is broken, this command goes on without it: {problem}", err=True)
    return system, problem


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


def _containers_only(command: str) -> None:
    """Refuse a command that opens order databases outside a container."""
    if in_container():
        return
    instead = (
        f"docker compose run --rm cli paper {command}"
        if command
        else "docker compose --profile services up -d runner"
    )
    typer.echo(
        f"error: `{f'wf paper {command}'.strip()}` opens the order databases, which from outside the "
        f"containers can lose orders and fills. Run it in one:\n  {instead}",
        err=True,
    )
    raise typer.Exit(1)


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
    _containers_only("")
    system, problem = system_or_defaults(_system)
    with _file_logging(system.paper.logs_dir / "paper.log"):
        with _errors():
            svc = _service(system, _secrets())
        svc.alerter.keep_unsent(system.paper.logs_dir / "unsent_runner.json")
        if problem is not None:
            svc.refuse_entries(problem)
        sched = build_scheduler(svc)
        try:
            svc.startup()
            typer.echo(f"paper service running: {len(svc.sleeves)} sleeves, Ctrl+C to stop")
            svc.check_missed_today()
            sched.start()
        except (KeyboardInterrupt, SystemExit):
            typer.echo("stopped")
        finally:
            if sched.idle:  # never close an order database under a job that still writes to it
                svc.close()


@paper_app.command("check")
def check() -> None:
    """Read-only check of each sleeve's paper account: keys, clock, equity, positions, open orders."""
    _containers_only("check")
    system, _ = _system_anyway()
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
    _containers_only("status")
    system, _ = _system_anyway()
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
    """Kill switch: nothing new is sent, entries are cancelled. Positions, stops and working exits stay."""
    system, _ = _system_anyway()
    if sleeve is not None and sleeve not in _sleeve_names(system):
        typer.echo(f"error: unknown sleeve {sleeve!r}", err=True)
        raise typer.Exit(1)
    path = system.paper.state_dir / (sleeve or "") / "STOP"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"halted by hand at {_now().isoformat()}\n", encoding="utf-8")
    typer.echo(f"kill switch on: {path}")
    typer.echo(
        "entries are cancelled at the runner's next check. Stops and exits already at Alpaca keep working; "
        "nothing new is sent. To cancel those too, use Alpaca's website"
    )


@paper_app.command("resume")
def resume(
    sleeve: Annotated[str | None, typer.Argument(help="Sleeve to resume.")] = None,
    everything: Annotated[bool, typer.Option("--all", help="Switch off the kill switch for all.")] = False,
) -> None:
    """Remove the sleeve's STOP file and clear its halt; it trades again after its startup check.

    The STOP file for all sleeves stays: only `--all` removes that one, and nothing else.
    """
    if (sleeve is None) is not everything:
        typer.echo("error: name one sleeve, or --all", err=True)
        raise typer.Exit(1)
    _containers_only(f"resume {sleeve or '--all'}")
    system, _ = _system_anyway()
    if sleeve is None:
        _resume_all(system)
        return
    if sleeve not in _sleeve_names(system):
        typer.echo(f"error: unknown sleeve {sleeve!r}", err=True)
        raise typer.Exit(1)
    p = system.paper
    (p.state_dir / sleeve / "STOP").unlink(missing_ok=True)
    db = p.state_dir / sleeve / "oms.sqlite"
    if db.exists():
        oms = OrderManager(db, cast(Broker, None), sleeve=sleeve, strategy_version="-")
        oms.set_value(HALT_KEY, "")
        oms.set_value(LOSS_KEY, "")
        oms.log_event("resume", by="human")
        oms.close()
    typer.echo(f"{sleeve}: its halt and its STOP file are gone")
    if (p.state_dir / "STOP").exists():
        typer.echo(
            f"everything is still stopped: {p.state_dir / 'STOP'} exists. When all sleeves may trade: "
            "`docker compose run --rm cli paper resume --all`, "
            "and then this sleeve again if it has halted meanwhile"
        )


def _resume_all(system: SystemConfig) -> None:
    """Remove the global STOP file, and say which sleeves stay stopped on their own account."""
    state_dir = system.paper.state_dir
    stop = state_dir / "STOP"
    there = stop.exists()
    stop.unlink(missing_ok=True)
    typer.echo("kill switch for all sleeves off" if there else "there was no STOP file for all sleeves")
    for name in _sleeve_names(system):
        db, reasons = state_dir / name / "oms.sqlite", []
        if db.exists():
            oms = OrderManager(db, cast(Broker, None), sleeve=name, strategy_version="-")
            if halted := oms.get_value(HALT_KEY):
                reasons.append(f"HALTED ({halted})")
            oms.close()
        if (state_dir / name / "STOP").exists():
            reasons.append("STOP")
        if reasons:
            typer.echo(f"{name}: still {', '.join(reasons)}; `paper resume {name}` when you know why")


@paper_app.command("flatten")
def flatten(sleeve: Annotated[str, typer.Argument(help="Sleeve to flatten.")]) -> None:
    """Cancel the sleeve's working orders and close every position now (marketable limits).

    Exit code 1 if an order's fate is unclear or a position has no working exit for its full size: each is
    named, check it on Alpaca's website."""
    _containers_only(f"flatten {sleeve}")
    system, problem = _system_anyway()
    with _errors():
        svc = _service(system, _secrets())
        if problem is not None:  # `sync` must not send an unanswered entry again
            svc.refuse_entries(problem, alert=False)
        runner = next((s for s in svc.sleeves if s.cfg.name == sleeve), None)
        if runner is None:
            raise ValueError(f"no active sleeve {sleeve!r} (unknown, or no keys)")
        runner.oms.sync()
        sent = runner.flatten("flattened by hand", by_hand=True)
        svc.close()
        typer.echo(f"{sleeve}: {sent} closing orders sent")
        if runner.splits_unchecked():
            text = "splits could not be checked, compare the shares on Alpaca's website"
            typer.echo(f"{sleeve}: {text}: after a reverse split the exits can sell too many", err=True)
        for text in runner.not_closed:
            typer.echo(f"{sleeve}: {text}", err=True)
        if runner.not_closed:
            raise typer.Exit(1)


@paper_app.command("decide")
def decide() -> None:
    """Make today's decision for the daily sleeves that missed it; the orders go out at the next open."""
    _containers_only("decide")
    with _errors():
        system = _system()
        svc = _service(system, _secrets())
        try:
            missed = svc.decide_late()
        finally:
            svc.close()
    if not missed:
        typer.echo("nothing to do: every daily sleeve has decided today, is halted or has not started")
    for name, decided in missed.items():
        typer.echo(f"{name}: {'decided' if decided else 'NO decision, see the alerts'}")
    if not all(missed.values()):
        raise typer.Exit(1)


@paper_app.command("eod")
def eod(on: Annotated[str | None, typer.Option("--date", help="Session (default: today).")] = None) -> None:
    """Run the end-of-day job now and print the summary (also sent as an alert)."""
    _containers_only(f"eod --date {on}" if on else "eod")
    with _errors():
        system = _system()
        svc = _service(system, _secrets())
        summary = svc.end_of_day(date.fromisoformat(on) if on else None)
        typer.echo(summary or "not a trading session")
        svc.close()


@paper_app.command("health")
def health(
    max_age: Annotated[
        float, typer.Option(help="Seconds before the heartbeat counts as stale.")
    ] = MAX_AGE_SECONDS,
    name: Annotated[str, typer.Option(help="Whose heartbeat: runner, collector or retrainer.")] = "runner",
) -> None:
    """Exit 0 if the runner's (collector's, retrainer's) heartbeat is fresh, 1 otherwise.

    Docker's healthcheck asks the same, faster: `python -m walkforward.monitoring.health`."""
    healthy, line = check_health(_system_anyway()[0].paper.logs_dir, name, _now(), max_age)
    typer.echo(line, err=not healthy)
    if not healthy:
        raise typer.Exit(1)


@alerts_app.command("test")
def alerts_test() -> None:
    """Send a test alert to the log file and every configured channel."""
    system, _ = _system_anyway()
    alerter = _alerter(system, _secrets())
    alerter.info("walkforward test alert", "If you can read this, alerts work.")
    channels = ", ".join(s.name for s in alerter.remote) or "none (log file only)"
    typer.echo(f"sent to: {channels}; log: {system.paper.logs_dir / 'alerts.log'}")


# ---------------------------------------------------------------- collector
COLLECTOR_EOD = (16, 40)  # after the paper end-of-day job, once IEX history for the day is complete
COLLECTOR_LAST_START = time(20, 0)  # a delayed end of day collects "today": done well before midnight
MINUTE_GRACE_SECONDS = 60  # the next minute makes a later one pointless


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


def build_collector_scheduler(svc: CollectorService, system: SystemConfig) -> ServiceScheduler:
    tz = system.paper.timezone

    def matters(job: str, due: datetime) -> bool:
        if job == "minute":
            return svc.in_session()
        return svc.collector.calendar.is_session(due.date())

    sched = ServiceScheduler("collector", tz, svc.alert, matters=matters)
    path = system.paper.logs_dir / "heartbeat" / "collector.json"

    def beat() -> None:
        write_heartbeat(path, _now(), streaming=svc.thread is not None)

    progress = JobBeat(beat)  # during the end of day, when no `minute` can run
    svc.collector.ctx.on_progress(progress)

    def minute() -> None:
        try:
            svc.minute()
        except Exception as exc:  # keep collecting at the next minute
            svc.alert("collector error", f"{type(exc).__name__}: {exc}")
        beat()

    def eod() -> None:
        try:
            with progress.job(system.paper.default_stall_seconds):
                svc.end_of_day()
        except Exception as exc:  # reported, retried tomorrow
            svc.alert("collector end of day failed", f"{type(exc).__name__}: {exc}")

    every = IntervalTrigger(seconds=60, timezone=tz)
    sched.add("minute", minute, every, grace=MINUTE_GRACE_SECONDS, frequent=True)
    hour, minute_of_hour = COLLECTOR_EOD
    daily = CronTrigger(day_of_week="mon-fri", hour=hour, minute=minute_of_hour, timezone=tz)
    sched.add("eod", eod, daily, grace=grace_until("eod", time(*COLLECTOR_EOD), COLLECTOR_LAST_START))
    return sched


def collect() -> None:
    """Run the collector: the day's IEX minute bars and market snapshot every evening; live bars and quotes
    if `live_data.record_bars` or `record_quotes` is on."""
    system, _ = _system_anyway()
    with _file_logging(system.paper.logs_dir / "collector.log"):
        with _errors():
            svc = _collector_service(system, _secrets())
        ld = system.live_data
        kinds = [k for k, on in (("bars", ld.record_bars), ("quotes", ld.record_quotes)) if on]
        what = (
            f"recording {' and '.join(kinds)}, websocket cap {ld.websocket_symbol_cap}"
            if kinds
            else "no live recording; evening minute bars and market snapshot"
        )
        typer.echo(f"collector running ({what}), Ctrl+C to stop")
        try:
            build_collector_scheduler(svc, system).start()
        except (KeyboardInterrupt, SystemExit):
            typer.echo("stopped")
        finally:
            svc.stop_stream()
