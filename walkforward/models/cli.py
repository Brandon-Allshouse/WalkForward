"""Model commands: `wf features build|labels|list|ablate`, `wf train`, `wf market` (SPEC §6, §15).

Everything here reads the local cache and feature store (offline) and stays inside the research
period: datasets are built up to the research cutoff (today - 6 months), never into the holdout.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Annotated
from zoneinfo import ZoneInfo

import typer
from apscheduler.triggers.combining import OrTrigger
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from apscheduler.triggers.interval import IntervalTrigger

from walkforward.agent.merge import merge_now
from walkforward.agent.snapshot import snapshot_now
from walkforward.backup.crypt import BackupError
from walkforward.backup.limit import run_limited
from walkforward.backup.state import password_of, switched_on
from walkforward.config import CostTableError, SystemConfig, load_system_config, system_or_defaults
from walkforward.data import service
from walkforward.data.added_actions import ADDED_BROKEN, load_what_is_there
from walkforward.data.calendar import MarketCalendar
from walkforward.data.corporate_actions import CacheMissError
from walkforward.data.refresh import DataRefreshConfig, load_refresh_config, refresh_data
from walkforward.features.ablation import ablate, journal
from walkforward.features.base import Family
from walkforward.features.market import market_state
from walkforward.features.registry import describe, load_feature_set
from walkforward.features.store import DatasetBuilder, FeatureStore
from walkforward.labels.forward_returns import INTRADAY_HORIZONS, TRADED_HORIZONS
from walkforward.live import jobs
from walkforward.models.registry import load_model_config
from walkforward.models.retrain import retrain
from walkforward.models.train import Trainer
from walkforward.monitoring.alerts import Alerter, build_alerter
from walkforward.monitoring.heartbeat import JobBeat, write_heartbeat
from walkforward.research.registry import Registry
from walkforward.research.splits import research_cutoff
from walkforward.secrets import load_secrets

features_app = typer.Typer(help="Feature store and ablation.", no_args_is_help=True)

BEAT_SECONDS = 60
JOB_GRACE_SECONDS = 3600  # the retrain and the snapshot may start this much late
MERGE_MINUTE = 50  # of every hour: ten minutes before the agent's sessions, which start on the hour
MERGE_GRACE_SECONDS = 86_400  # behind a long retrain it waits; only the last of the waiting ones runs

_USER_ERRORS = (CacheMissError, FileNotFoundError, KeyError, ValueError)

SetOpt = Annotated[str, typer.Option("--set", help="Feature set: a name in configs/features/ or a path.")]
ConfigOpt = Annotated[Path, typer.Option("--config", "-c", help="Model config (configs/models/*.yaml).")]


def _now() -> datetime:
    return datetime.now(UTC)


def _today() -> date:
    return _now().date()


def _local_today(system: SystemConfig) -> date:
    """Today in the services' time zone (paper.timezone): 21:30 ET is already tomorrow in UTC."""
    return datetime.now(ZoneInfo(system.paper.timezone)).date()


def _system() -> SystemConfig:
    return load_system_config()


def _alerter(system: SystemConfig) -> Alerter:
    return build_alerter(load_secrets(), system.paper.logs_dir)


def _context(system: SystemConfig, *, symbols_only: bool = False) -> service.DataContext:
    return service.open_data(
        system, None, offline=True, whatever_added=symbols_only, whatever_lost=symbols_only
    )


def _resolve_symbols(spec: str) -> list[str]:
    """`universe`, `universe+core`, ... (`service.resolve_symbols`) from the offline cache."""
    system = system_or_defaults(_system)[0]  # symbols cost nothing
    ctx = _context(system, symbols_only=True)  # and need no bar or corporate action
    try:
        return service.resolve_symbols(ctx, spec)
    finally:
        ctx.close()


def _set_path(name: str) -> Path:
    path = Path(name)
    return path if path.suffix in (".yaml", ".yml") else Path("configs/features") / f"{name}.yaml"


@contextmanager
def _session() -> Iterator[tuple[SystemConfig, service.DataContext]]:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    system = _system()
    try:
        with closing(_context(system)) as ctx:
            yield system, ctx
    except _USER_ERRORS as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(1) from exc


def _trainer(
    system: SystemConfig, ctx: service.DataContext, log: Callable[[str], None] = typer.echo
) -> Trainer:
    return Trainer(system, ctx, Registry(system.research.registry), today=_today(), log=log)


@features_app.command("build")
def build(
    feature_set: SetOpt,
    rebuild: Annotated[bool, typer.Option(help="Recompute symbols already in the store.")] = False,
) -> None:
    """Build a feature set's dataset up to the research cutoff (resumable)."""
    with _session() as (system, ctx):
        fset = load_feature_set(_set_path(feature_set))
        end = research_cutoff(_today(), system.evaluator.research_cutoff_months)
        builder = DatasetBuilder(
            ctx, system, fset, FeatureStore(system.data.root / "features"), end=end, log=typer.echo
        )
        typer.echo(builder.build(rebuild=rebuild).line())


@features_app.command("labels")
def add_labels(
    feature_set: SetOpt,
    horizon: Annotated[list[str], typer.Option("--horizon", help="Intraday label, e.g. 30m; repeatable.")],
) -> None:
    """Add intraday labels to a built store without rebuilding it (same rows as its panel)."""
    with _session() as (system, ctx):
        fset = load_feature_set(_set_path(feature_set))
        known = [*INTRADAY_HORIZONS, *TRADED_HORIZONS]
        unknown = [h for h in horizon if h not in known]
        if unknown:
            raise ValueError(f"unknown intraday horizons {unknown}; known: {sorted(known)}")
        store = FeatureStore(system.data.root / "features")
        end = date.fromisoformat(str(store.manifest(fset)["end"]))  # the panel's rows, not today's cutoff
        builder = DatasetBuilder(ctx, system, fset, store, end=end, log=typer.echo)
        plain = {h: INTRADAY_HORIZONS[h] for h in horizon if h in INTRADAY_HORIZONS}
        traded = [h for h in horizon if h in TRADED_HORIZONS]
        path = builder.build_labels("-".join(horizon), plain, traded)
        typer.echo(f"labels {', '.join(horizon)} -> {path}")


@features_app.command("list")
def list_features(feature_set: SetOpt) -> None:
    """The set's features with their registry metadata."""
    with _session():
        fset = load_feature_set(_set_path(feature_set))
        for row in describe(fset.features):
            typer.echo(f"{row['name']:<20} {row['family']:<18} {row['lookback']:<8} {row['doc']}")
        typer.echo(f"{len(fset.features)} features, hash {fset.hash[:12]}")


@features_app.command("ablate")
def ablate_family(
    family: Annotated[
        list[str],
        typer.Option("--family", help="Family letter (A-N) or name, e.g. trend; repeat for several."),
    ],
    config: ConfigOpt,
) -> None:
    """Does a family help out of sample? Trains with and without it; verdict journaled (SPEC §6.2).

    Several `--family` options share one base run (trained once, counted once in the registry).
    """
    with _session() as (system, ctx):
        families = [_family(f) for f in family]
        cfg = load_model_config(config)
        trainer = _trainer(system, ctx)
        base = trainer.train(cfg)
        for fam in families:
            result = ablate(trainer, cfg, fam, base)
            typer.echo(result.line())
            journal(f"ablation ({config.name}): {result.line()}")


def _family(value: str) -> Family:
    key = value.strip()
    for f in Family:
        if key.upper() == f.value or key.lower() == f.name.lower():
            return f
    raise ValueError(f"unknown family {value!r}: use a letter A-N or a name like trend")


def train(
    config: ConfigOpt,
    model: Annotated[
        str | None, typer.Option(help="Expected model name (checked against the config).")
    ] = None,
) -> None:
    """Walk-forward train a model, evaluate it out of sample, record it in the registry."""
    with _session() as (system, ctx):
        cfg = load_model_config(config)
        if model is not None and model not in (cfg.name, cfg.model):
            raise ValueError(f"--model {model!r} doesn't match the config ({cfg.name}, {cfg.model})")
        run = _trainer(system, ctx).train(cfg)
        typer.echo(run.summary())


def market(
    on: Annotated[str | None, typer.Option("--date", help="Session (default: latest cached).")] = None,
) -> None:
    """Current market state: trend, volatility, breadth, dispersion, correlation, sectors."""
    with _session() as (system, ctx):
        day = date.fromisoformat(on) if on else ctx.calendar.previous_session(_today())
        for line in market_state(ctx, day, list(system.universe.core)).lines():
            typer.echo(line)


def _online(system: SystemConfig) -> service.DataContext:
    return service.open_data(system, load_secrets())


def retrain_once(
    system: SystemConfig, configs: list[Path], today: date, progress: Callable[[], object] | None = None
) -> list[str]:
    """Retrain each config on data up to the current research cutoff (fetching what's missing). `progress` is
    called after each request, file, symbol and training window."""

    def log(line: str) -> None:
        typer.echo(line)
        if progress is not None:
            progress()

    ctx = _online(system)
    try:
        if progress is not None:
            ctx.on_progress(progress)
        trainer = _trainer(system, ctx, log)
        return [retrain(ctx, system, trainer, path, today, log=log).line() for path in configs]
    finally:
        ctx.close()


def retrain_cmd(
    config: Annotated[
        list[Path] | None, typer.Option("--config", "-c", help="Model config(s); default: retrain.configs.")
    ] = None,
    scheduled: Annotated[
        bool, typer.Option("--scheduled", help="Run as a service: retrain monthly (retrain.weekday/hour).")
    ] = False,
) -> None:
    """Deterministic retrain: same config and seed on newer data -> a new model version (a challenger)."""
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    system, problem = system_or_defaults(_system) if scheduled else (_system(), None)
    configs = list(config or system.retrain.configs)
    if not configs and not scheduled:  # the service has other jobs: snapshot, refresh, merge, backup
        typer.echo("nothing to retrain: no --config and retrain.configs is empty", err=True)
        raise typer.Exit(1)
    if not scheduled:
        for line in retrain_once(system, configs, _today()):
            typer.echo(line)
        return
    if problem is not None:
        _say_cost_problem(_alerter(system), problem)
    _say_added_problem(system, _alerter(system))
    _serve(system, configs, problem)


def _say_cost_problem(alerter: Alerter, problem: str) -> None:
    alerter.critical(
        "cost table broken: no retraining",
        f"{problem}\nThe other jobs go on. Correct or remove the file, then restart the retrainer.",
    )


def _say_added_problem(system: SystemConfig, alerter: Alerter) -> None:
    _, wrong = load_what_is_there(MarketCalendar(), system.data.root / system.reserve.table)
    if wrong:
        alerter.warn(
            ADDED_BROKEN, f"{wrong}. The data refresh goes on; nothing is retrained until it is repaired"
        )


def _retrain_at_known_costs(
    system: SystemConfig, configs: list[Path], progress: Callable[[], object], cost_problem: str | None
) -> list[str]:
    if cost_problem is not None:
        raise CostTableError(cost_problem)  # the scheduler alerts it
    return retrain_once(system, configs, _today(), progress)


def _serve(system: SystemConfig, configs: list[Path], cost_problem: str | None) -> None:
    """The retrainer service: every job on its schedule, and the heartbeat. With a broken cost table
    (`cost_problem`) it trains nothing."""
    path = system.paper.logs_dir / "heartbeat" / "retrainer.json"

    def beat() -> None:
        try:
            write_heartbeat(path, _now())
        except OSError:  # the jobs matter more: a missing beat shows by itself
            logging.getLogger(__name__).exception("heartbeat failed")

    progress = JobBeat(beat)  # while a job keeps the one worker busy
    minutes = system.retrain.job_minutes

    def job() -> None:
        with progress.job(minutes.retrain * 60):
            lines = _retrain_at_known_costs(system, configs, progress, cost_problem)
        for line in lines:
            typer.echo(line)

    def snapshot_job() -> None:
        with progress.job(minutes.snapshot * 60):
            typer.echo(snapshot_now(system, _today(), progress=progress).line())

    def merge_job() -> None:
        report = merge_now(system, _local_today(system))  # seconds: no steps to report
        typer.echo(report.line())
        if report.problems:  # raised here, the scheduler alerts them
            raise RuntimeError("; ".join(report.problems))

    refresh = load_refresh_config()

    def refresh_job() -> None:
        with progress.job(minutes.data_refresh * 60):
            lines = refresh_data(refresh, _resolve_symbols, today=_local_today(system), progress=progress)
        for line in lines:
            typer.echo(line)
        failed = [line for line in lines if " refresh failed: " in line]
        if failed:  # `refresh_data` reports a failure as a line; raised here, the scheduler alerts it
            raise RuntimeError("; ".join(failed))

    def backup_job() -> None:
        limit = system.backup.time_limit_minutes
        with progress.job(limit * 60):
            typer.echo(run_limited(limit, progress=progress))  # raises on any problem: alerted

    logging.getLogger(jobs.__name__).setLevel(logging.INFO)  # one line per job with its duration
    alerter = _alerter(system)
    alert = alerter.warn
    sched = build_retrain_scheduler(
        system, job if configs else None, snapshot_job, refresh_job if refresh.enabled else None, refresh,
        alert, merge_job, beat,
    )  # fmt: skip
    secrets, b = load_secrets(), system.backup
    if switched_on(secrets):
        add_backup_job(sched, system, backup_job)
        try:
            password_of(secrets, b)
        except BackupError as exc:  # said now, not only at the first backup
            alerter.critical("backups are set up wrongly", str(exc))
    typer.echo(
        "retrainer running: "
        + (
            f"{len(configs)} config(s), first {system.retrain.weekday} of each month; "
            if configs
            else "no model to retrain; "
        )
        + f"research snapshot nightly at {system.agent.snapshot_hour:02d}:00; "
        "agent registry merged hourly"
        + (f"; data refresh {refresh.day_of_week} {refresh.time}" if refresh.enabled else "")
        + (
            f"; backup mon-fri and {b.weekend_day} {b.run_at:%H:%M}"
            if switched_on(secrets)
            else "; backups off"
        )
    )
    beat()  # the first job starts at once
    try:
        sched.start()
    except (KeyboardInterrupt, SystemExit):
        typer.echo("stopped")


def add_backup_job(sched: jobs.ServiceScheduler, system: SystemConfig, job: Callable[[], object]) -> None:
    """The backup (`walkforward/backup/`), here because this service sees every folder and database. One
    worker: it never runs together with the merge, the refresh or a retrain."""
    b = system.backup
    when = CronTrigger(
        day_of_week=f"mon-fri,{b.weekend_day}", hour=b.run_at.hour, minute=b.run_at.minute,
        timezone=system.paper.timezone,
    )  # fmt: skip
    sched.add("backup", job, when, grace=b.start_within_minutes * 60)


def build_retrain_scheduler(
    system: SystemConfig,
    job: Callable[[], object] | None,
    snapshot_job: Callable[[], object] | None = None,
    refresh_job: Callable[[], object] | None = None,
    refresh: DataRefreshConfig | None = None,
    alert: jobs.Alert | None = None,
    merge_job: Callable[[], object] | None = None,
    beat: Callable[[], object] | None = None,
) -> jobs.ServiceScheduler:
    """Monthly retraining (`job` None: there is no model to retrain); with `snapshot_job`, also the
    agent's nightly research snapshot (§9.4); with `refresh_job`, the nightly data refresh on `refresh`'s
    schedule (`configs/data_refresh.yaml`);
    with `merge_job`, the merge at the start and every hour of the agent's registry (`agent/merge.py`).
    One worker: a retrain, a snapshot, a refresh and a merge never run at once. `alert` hears of failed
    and missed jobs. `beat`: the heartbeat between them, every minute."""
    r, tz = system.retrain, system.paper.timezone
    sched = jobs.ServiceScheduler("retrainer", tz, alert, matters=lambda name, _due: name != "heartbeat")
    trigger = CronTrigger(day="1-7", day_of_week=r.weekday, hour=r.hour, minute=0, timezone=tz)
    if job is not None:
        sched.add("retrain", job, trigger, grace=JOB_GRACE_SECONDS)
    if snapshot_job is not None:
        nightly = CronTrigger(hour=system.agent.snapshot_hour, minute=0, timezone=tz)
        sched.add("snapshot", snapshot_job, nightly, grace=JOB_GRACE_SECONDS)
    if refresh_job is not None:
        rc = refresh or DataRefreshConfig()
        when = CronTrigger(day_of_week=rc.day_of_week, hour=rc.hour, minute=rc.minute, timezone=tz)
        sched.add("data_refresh", refresh_job, when, grace=rc.misfire_grace_minutes * 60)
    if merge_job is not None:
        start = DateTrigger(datetime.now(ZoneInfo(tz)))  # and once now: the agent waits for a recent merge
        hourly = CronTrigger(minute=MERGE_MINUTE, timezone=tz)
        sched.add("agent_merge", merge_job, OrTrigger([start, hourly]), grace=MERGE_GRACE_SECONDS)
    if beat is not None:
        sched.add("heartbeat", beat, IntervalTrigger(seconds=BEAT_SECONDS, timezone=tz), frequent=True)
    return sched
