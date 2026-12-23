"""Read-only data and number formats for the dashboard (SPEC §11.1).

Everything the UI shows comes from files the pipelines already write: each sleeve's order database and
equity log, the tracking CSVs, the alert log, heartbeats, the collector's market snapshots, the
experiment registry, the model folders and the review and journal markdown. Nothing here writes, and the
SQLite files are opened read-only, so the dashboard can run against a read-only mount of the live state.
The functions are plain and return DataFrames or small dataclasses, so each one can be tested without
Streamlit.
"""

from __future__ import annotations

import json
import math
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from walkforward.config import SleeveConfig, SystemConfig
from walkforward.costs.fills import load_fills
from walkforward.live.brokers.base import OrderState
from walkforward.live.champion import ChampionDesk
from walkforward.live.oms import corrected, positions_of, read_corrections, read_fills
from walkforward.live.promotion import Verdict, judge_champion
from walkforward.models.registry import resolve_version
from walkforward.monitoring.heartbeat import read_heartbeat
from walkforward.monitoring.review import equity_series, session_of
from walkforward.research.registry import SCHEMA, Registry, at_1x

NY = "America/New_York"
NA = "—"
HALT_KEY = "halted"  # walkforward.live.runner.HALT_KEY, read here without importing the live runner
OPEN_STATES = tuple(s.value for s in OrderState if s.is_open)


# ---------------------------------------------------------------- number formats
def _missing(x: float | None) -> bool:
    return x is None or (isinstance(x, float) and math.isnan(x))


def money(x: float | None, decimals: int = 0) -> str:
    """$100,173 (or -$508)."""
    if _missing(x):
        return NA
    assert x is not None
    sign = "-" if x < 0 else ""
    return f"{sign}${abs(x):,.{decimals}f}"


def signed_money(x: float | None, decimals: int = 0) -> str:
    """▲ +$173 / ▼ -$508 / ● $0: sign and arrow, so gain and loss never rely on color alone."""
    if _missing(x):
        return NA
    assert x is not None
    if round(x, decimals) == 0:
        return f"● {money(0.0, decimals)}"
    return f"{'▲ +' if x > 0 else '▼ -'}{money(abs(x), decimals)}"


def pct(x: float | None, decimals: int = 2, signed: bool = True) -> str:
    """+0.17% (a fraction in, a percentage out)."""
    if _missing(x):
        return NA
    assert x is not None
    return f"{x:+.{decimals}%}" if signed else f"{x:.{decimals}%}"


def bps(x: float | None, decimals: int = 1) -> str:
    """+3.4 bps (basis points in)."""
    if _missing(x):
        return NA
    assert x is not None
    return f"{x:+.{decimals}f} bps"


def number(x: float | None, decimals: int = 2) -> str:
    if _missing(x):
        return NA
    assert x is not None
    return f"{x:,.{decimals}f}"


def et(ts: datetime | pd.Timestamp | str | None, with_date: bool = True, seconds: bool = False) -> str:
    """2026-12-17 15:42 ET (always Eastern, always labelled; naive times are UTC)."""
    if ts is None or pd.isna(ts):
        return NA
    t = pd.Timestamp(ts)
    t = (t.tz_localize(UTC) if t.tzinfo is None else t).tz_convert(NY)
    clock = "%H:%M:%S" if seconds else "%H:%M"
    return t.strftime(f"%Y-%m-%d {clock} ET" if with_date else f"{clock} ET")


def age(seconds: float | None) -> str:
    """45 s / 12 min / 3.5 h / 2.0 days."""
    if _missing(seconds):
        return NA
    assert seconds is not None
    if seconds < 90:
        return f"{seconds:.0f} s"
    if seconds < 90 * 60:
        return f"{seconds / 60:.0f} min"
    if seconds < 48 * 3600:
        return f"{seconds / 3600:.1f} h"
    return f"{seconds / 86400:.1f} days"


# ---------------------------------------------------------------- where things are
@dataclass(frozen=True)
class Paths:
    state_dir: Path  # data/live: one folder per sleeve
    logs_dir: Path
    registry: Path
    models_dir: Path
    reviews_dir: Path
    snapshots_dir: Path  # the collector's end-of-day market snapshots
    docs_dir: Path
    cost_reports_dir: Path  # `wf costs report` output
    minute_bars_dir: Path  # the cached IEX minute bars, which the collector downloads every evening
    research_dir: Path  # the agent's research snapshot (refreshed nightly, SNAPSHOT.json)
    events_dir: Path  # the opening-event dataset (`wf events scan`)

    @classmethod
    def from_system(cls, system: SystemConfig, root: Path = Path()) -> Paths:
        return cls(
            state_dir=root / system.paper.state_dir,
            logs_dir=root / system.paper.logs_dir,
            registry=root / system.research.registry,
            models_dir=root / "experiments" / "models",
            reviews_dir=root / system.review.reports_dir,
            snapshots_dir=root / system.data.root / "collected" / "snapshots",
            docs_dir=root / "docs",
            cost_reports_dir=root / system.cost_calibration.reports_dir,
            minute_bars_dir=root / system.data.root / "bars" / "iex" / "1Min",
            research_dir=root / system.agent.research_dir,
            events_dir=root / system.events.store_dir,
        )


def _read_only(db: Path) -> sqlite3.Connection:
    con = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    return con


class ReadOnlyRegistry(Registry):
    """The registry's readers over a read-only connection: no schema set-up and no writes, so the
    dashboard can never change `experiments/registry.db` (anything that tries to write fails). A missing
    registry reads as an empty one."""

    def __init__(self, path: Path) -> None:  # the parent would create the file and its schema
        self.path = path

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        if self.path.exists():
            con = _read_only(self.path)
        else:
            con = sqlite3.connect(":memory:")
            con.row_factory = sqlite3.Row
            con.executescript(SCHEMA)
        try:
            with con:
                yield con
        finally:
            con.close()


def registry(paths: Paths) -> Registry:
    return ReadOnlyRegistry(paths.registry)


def _query(db: Path, sql: str, params: tuple[Any, ...] = ()) -> pd.DataFrame:
    if not db.exists():
        return pd.DataFrame()
    con = _read_only(db)
    try:
        return pd.read_sql_query(sql, con, params=params)
    finally:
        con.close()


# ---------------------------------------------------------------- freshness
@dataclass(frozen=True)
class Freshness:
    name: str
    at: pd.Timestamp | None
    age_seconds: float | None
    max_age_seconds: float

    @property
    def ok(self) -> bool:
        return self.age_seconds is not None and self.age_seconds <= self.max_age_seconds

    def line(self) -> str:
        if self.at is None:
            return f"{self.name}: no heartbeat"
        return f"{self.name}: {'ok' if self.ok else 'STALE'}, last beat {age(self.age_seconds)} ago"


def heartbeat(paths: Paths, service: str, now: datetime, max_age_seconds: float) -> Freshness:
    beat = read_heartbeat(paths.logs_dir / "heartbeat" / f"{service}.json")
    if not beat or "at" not in beat:
        return Freshness(service, None, None, max_age_seconds)
    at = pd.Timestamp(beat["at"])
    return Freshness(service, at, (pd.Timestamp(now) - at).total_seconds(), max_age_seconds)


def kill_switch(paths: Paths) -> bool:
    return (paths.state_dir / "STOP").exists()


# ---------------------------------------------------------------- sleeves
def equity_curves(paths: Paths, sleeves: list[str]) -> pd.DataFrame:
    """Columns: sleeve, session (date), equity, cash; one row per sleeve and session."""
    frames = []
    for name in sleeves:
        path = paths.state_dir / name / "equity.jsonl"
        if not path.exists():
            continue
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        if rows:
            df = pd.DataFrame(rows)[["session", "equity", "cash"]]
            df.insert(0, "sleeve", name)
            frames.append(df)
    if not frames:
        return pd.DataFrame(columns=["sleeve", "session", "equity", "cash"])
    out = pd.concat(frames, ignore_index=True)
    out["session"] = pd.to_datetime(out["session"]).dt.date
    return out.drop_duplicates(["sleeve", "session"], keep="last").sort_values(["sleeve", "session"])


def positions(paths: Paths, sleeve: str) -> dict[str, float]:
    """Signed positions implied by the sleeve's fills and corrections (as the order manager computes them)."""
    db = paths.state_dir / sleeve / "oms.sqlite"
    if not db.exists():
        return {}
    con = _read_only(db)
    try:
        return positions_of(corrected(read_fills(con), read_corrections(con)))
    finally:
        con.close()


def orders(paths: Paths, sleeve: str, open_only: bool = False) -> pd.DataFrame:
    sql = "SELECT * FROM orders"
    if open_only:
        sql += f" WHERE state IN ({','.join('?' * len(OPEN_STATES))})"
    df = _query(
        paths.state_dir / sleeve / "oms.sqlite",
        sql + " ORDER BY created_at DESC",
        OPEN_STATES if open_only else (),
    )
    return df


def transitions(paths: Paths, sleeve: str, client_order_id: str) -> pd.DataFrame:
    return _query(
        paths.state_dir / sleeve / "oms.sqlite",
        "SELECT at, from_state, to_state, detail FROM transitions WHERE client_order_id = ? ORDER BY id",
        (client_order_id,),
    )


def halted(paths: Paths, sleeve: str) -> str | None:
    df = _query(paths.state_dir / sleeve / "oms.sqlite", "SELECT value FROM kv WHERE key = ?", (HALT_KEY,))
    return None if df.empty else str(df["value"].iloc[0]) or None


@dataclass(frozen=True)
class SleeveStatus:
    name: str
    state: str  # running, halted (reason), stopped, no state yet
    equity: float | None
    day_pnl: float | None
    day_return: float | None
    month_return: float | None
    session: date | None
    positions: dict[str, float]
    open_orders: int
    previous_session: date | None = None  # what `day_pnl` and `day_return` are measured from


def sleeve_status(paths: Paths, sleeve: str, curves: pd.DataFrame) -> SleeveStatus:
    folder = paths.state_dir / sleeve
    if not (folder / "oms.sqlite").exists():
        return SleeveStatus(sleeve, "no state yet", None, None, None, None, None, {}, 0)
    reason = halted(paths, sleeve)
    state = f"halted ({reason})" if reason else "stopped" if (folder / "STOP").exists() else "running"
    mine = curves[curves["sleeve"] == sleeve]
    equity = day_pnl = day_ret = month_ret = None
    session = previous = None
    if len(mine):
        last = mine.iloc[-1]
        session, equity = last["session"], float(last["equity"])
        if len(mine) > 1:
            prev, previous = float(mine["equity"].iloc[-2]), mine["session"].iloc[-2]
            day_pnl, day_ret = equity - prev, equity / prev - 1
        before = mine[pd.to_datetime(mine["session"]) < pd.Timestamp(session).replace(day=1)]
        base = float(before["equity"].iloc[-1]) if len(before) else float(mine["equity"].iloc[0])
        month_ret = equity / base - 1
    return SleeveStatus(
        sleeve, state, equity, day_pnl, day_ret, month_ret, session, positions(paths, sleeve),
        len(orders(paths, sleeve, open_only=True)), previous,
    )  # fmt: skip


def sleeve_label(status: SleeveStatus, cfg: SleeveConfig, now: datetime) -> str:
    """The sleeve's state for its label: a sleeve that is off or not due yet says so."""
    if not cfg.enabled:
        return "off"
    if status.state == "no state yet" and cfg.start > pd.Timestamp(now).tz_convert(NY).date():
        return "not started"
    return status.state


def spy_return(paths: Paths, session: date) -> float | None:
    """SPY's return on exactly this session, or None while the collector has no snapshot of it (written
    after the sleeves' equity, so for some minutes each evening the last session has none)."""
    path = paths.snapshots_dir / f"{session.isoformat()}.parquet"
    if not path.exists():
        return None
    snap = pd.read_parquet(path, columns=["ret_SPY"])
    value = float(snap["ret_SPY"].iloc[-1]) if len(snap) else math.nan
    return None if math.isnan(value) else value


def spy_curve(paths: Paths, sessions: list[date], start_value: float) -> pd.Series:
    """SPY compounded over the given sessions from the collector's daily snapshots (`ret_SPY`),
    scaled to start at `start_value` on the first session. It ends before the first session without a
    snapshot: going on would leave that day's return out of every later point."""
    if not sessions:
        return pd.Series(dtype=float)
    curve = {sessions[0]: start_value}
    value = start_value
    for d in sessions[1:]:
        ret = spy_return(paths, d)
        if ret is None:
            break
        value *= 1 + ret
        curve[d] = value
    return pd.Series(curve, name="SPY")


def tracking(paths: Paths, sleeve: str) -> pd.DataFrame:
    path = paths.state_dir / sleeve / "tracking" / "sessions.csv"
    return pd.read_csv(path) if path.exists() else pd.DataFrame()


def fills(paths: Paths) -> pd.DataFrame:
    return load_fills(paths.state_dir)


# ---------------------------------------------------------------- alerts and reviews
def alerts(paths: Paths, since: datetime | None = None) -> pd.DataFrame:
    """Columns: at (UTC), level, title, body; newest first."""
    path = paths.logs_dir / "alerts.log"
    cols = ["at", "level", "title", "body"]
    if not path.exists():
        return pd.DataFrame(columns=cols)
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    df = pd.DataFrame(rows).reindex(columns=cols)
    if df.empty:
        return df
    df["at"] = pd.to_datetime(df["at"], utc=True, format="ISO8601")
    df = df.fillna({"level": "", "title": "", "body": ""})
    if since is not None:
        df = df[df["at"] >= pd.Timestamp(since)]
    return df.sort_values("at", ascending=False, kind="stable").reset_index(drop=True)


def reviews(paths: Paths) -> list[tuple[date, Path]]:
    """Daily review reports, newest first."""
    out = []
    for p in paths.reviews_dir.glob("*.md") if paths.reviews_dir.exists() else []:
        try:
            out.append((date.fromisoformat(p.stem), p))
        except ValueError:
            continue
    return sorted(out, reverse=True)


def review_status(path: Path) -> str:
    """The review's status line ('info', 'warn' or 'critical')."""
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("Status:"):
            return line.split("**")[1] if "**" in line else line.removeprefix("Status:").strip()
    return "unknown"


# ---------------------------------------------------------------- research
def leaderboard(paths: Paths) -> pd.DataFrame:
    return registry(paths).leaderboard()


def main_tests(paths: Paths) -> pd.DataFrame:
    """Every registered main test with its verdict (SPEC §7.2), newest first."""
    return registry(paths).studies()


def points_spent(paths: Paths, year: int) -> int:
    return registry(paths).points_spent(year)


def runs(paths: Paths) -> pd.DataFrame:
    return registry(paths).runs()


def trial_count(paths: Paths) -> int:
    return registry(paths).trial_count()


def agent_runs(paths: Paths) -> pd.DataFrame:
    return registry(paths).agent_runs()


def agent_month_spend(paths: Paths, year: int, month: int) -> float:
    return registry(paths).agent_spend(year, month)


def model_summaries(paths: Paths) -> pd.DataFrame:
    """One row per saved model version (newest first): label and walk-forward evaluation at 1x costs."""
    rows = []
    for summary in sorted(paths.models_dir.glob("*/summary.json")) if paths.models_dir.exists() else []:
        folder = summary.parent
        try:
            s = json.loads(summary.read_text(encoding="utf-8"))
            cfg = json.loads((folder / "config.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        ev = s.get("evaluation", {})
        windows = s.get("windows") or [{}]
        rows.append(
            {
                "version": folder.name,
                "name": cfg.get("name", folder.name.rsplit("-", 3)[0]),
                "label": cfg.get("label"),
                "feature_set": s.get("feature_set"),
                "test_start": windows[0].get("test_start"),
                "test_end": windows[-1].get("test_end"),
                "ic": ev.get("ic_mean"),
                "ic_t": ev.get("ic_tstat"),
                "sharpe": at_1x(ev.get("sharpe")),
                "total_return": at_1x(ev.get("total_return")),
                "trades": ev.get("trades"),
                "avg_trade_bps": ev.get("avg_trade_bps"),
                "deflated_sharpe": ev.get("deflated"),
                "spy_sharpe": ev.get("spy_sharpe"),
            }
        )
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    stamp = df["version"].str.split("-").str[-3:-1].str.join("")  # <name>-YYYYMMDD-HHMMSS-<hash>
    return df.assign(_t=stamp).sort_values("_t", ascending=False).drop(columns="_t").reset_index(drop=True)


def documents(paths: Paths, journal: Path) -> dict[str, Path]:
    """Readable notes: the live journal, the roadmap, the research journal's index (studies and ablations),
    the ideas backlog and the research journal entries (newest first)."""
    out: dict[str, Path] = {}
    if journal.exists():
        out["Trading journal"] = journal
    roadmap = paths.docs_dir / "roadmap.md"
    if roadmap.exists():
        out["Research roadmap"] = roadmap
    index = paths.docs_dir / "journal.md"
    if index.exists():
        out["Research journal index"] = index
    backlog = paths.docs_dir / "ideas_backlog.md"
    if backlog.exists():
        out["Ideas backlog"] = backlog
    for p in sorted((paths.docs_dir / "research_journal").glob("*.md"), reverse=True):
        out[f"Research: {p.stem}"] = p
    return out


# ---------------------------------------------------------------- champion and challengers
@dataclass(frozen=True)
class Standings:
    """The §8.3 promotion picture: the champion judged as the end-of-day job does, and each challenger's
    progress towards its one look (only that job takes it)."""

    champion: Verdict
    challengers: list[Verdict]
    kinds: dict[str, str]  # name -> champion, strategy shadow, model shadow
    forward: pd.DataFrame  # name, session (date), ret: each track's forward daily returns


def standings(system: SystemConfig, paths: Paths) -> Standings | None:
    """Champion and challenger verdicts, or None if the champion sleeve isn't configured.

    Relative paths in `system.yaml` (strategy configs, run artifacts, shadow results) resolve against the
    working directory, as they do in the runner: run the dashboard from the repository root."""
    name = system.paper.promotion.champion_sleeve
    sleeve = next((s for s in system.paper.sleeves if s.name == name), None)
    if sleeve is None:
        return None
    desk = ChampionDesk(system, registry(paths), models_dir=paths.models_dir)
    eq = equity_series(paths.state_dir / name / "equity.jsonl")
    fl = load_fills(paths.state_dir)
    sold = fl[(fl["sleeve"] == name) & (fl["side"] == "sell")]["at"]
    champ = desk.champion_track(
        name,
        desk.champion_config(sleeve.strategy_config),
        pd.Series(eq.to_numpy(), index=[str(d) for d in eq.index]),
        session_of(sold),
    )
    tracks = [desk.shadow_track(s) for s in system.paper.shadows]
    kinds = {name: "champion", **{t.name: "strategy shadow" for t in tracks}}
    models = [desk.model_track(m) for m in system.paper.model_shadows]
    kinds |= {t.name: "model shadow" for t in models}
    tracks += models
    rows = [
        {"name": t.name, "session": pd.Timestamp(str(s)).date(), "ret": float(r)}
        for t in [champ, *tracks]
        for s, r in t.forward.items()
    ]
    return Standings(
        judge_champion(champ, desk.cfg),
        [desk.progress(t) for t in tracks],
        kinds,
        pd.DataFrame(rows, columns=["name", "session", "ret"]),
    )


def promotions(paths: Paths) -> pd.DataFrame:
    """Every promotion and demotion, newest first."""
    df = _query(paths.registry, "SELECT * FROM promotions ORDER BY id DESC")
    return (
        df
        if len(df)
        else pd.DataFrame(columns=["created_at", "action", "run_id", "previous_run_id", "reason"])
    )


# ---------------------------------------------------------------- costs
SIZE_BUCKETS = [0.0, 1_000.0, 5_000.0, 10_000.0, 25_000.0, math.inf]
SIZE_LABELS = ["< $1k", "$1k-5k", "$5k-10k", "$10k-25k", "$25k+"]


def slippage_by(fills: pd.DataFrame, by: str, bucket_minutes: int = 30) -> pd.DataFrame:
    """Marketable fills' mean slippage (bps per side, + = cost) per sleeve and bucket.

    `by`: "time" (minutes since the open, in `bucket_minutes` buckets, labelled HH:MM ET) or "size"
    (fill notional). Columns: sleeve, bucket, order (for sorting), fills, mean_bps."""
    cols = ["sleeve", "bucket", "order", "fills", "mean_bps"]
    m = fills[fills["marketable"].astype(bool)] if len(fills) else fills
    if m.empty:
        return pd.DataFrame(columns=cols)
    if by == "time":
        start = (m["minute_of_session"] // bucket_minutes) * bucket_minutes
        order = start.astype(int)
        minutes = 9 * 60 + 30 + order
        bucket = (minutes // 60).astype(str).str.zfill(2) + ":" + (minutes % 60).astype(str).str.zfill(2)
    elif by == "size":
        codes = pd.cut(m["notional"], SIZE_BUCKETS, labels=False, right=False)
        order = codes.astype(int)
        bucket = order.map(dict(enumerate(SIZE_LABELS)))
    else:
        raise ValueError(f"unknown bucket {by!r}")
    g = m.assign(bucket=bucket, order=order).groupby(["sleeve", "bucket", "order"])["slippage_bps"]
    out = g.agg(fills="count", mean_bps="mean").reset_index()
    return out.sort_values(["order", "sleeve"]).reset_index(drop=True)[cols]


def tracking_gaps(paths: Paths, sleeves: list[str]) -> pd.DataFrame:
    """Paper minus simulated equity as a fraction of simulated equity, per sleeve and session."""
    frames = []
    for name in sleeves:
        t = tracking(paths, name)
        if len(t) and {"session", "gap", "sim_equity"} <= set(t.columns):
            frames.append(
                pd.DataFrame({"sleeve": name, "session": t["session"], "gap_pct": t["gap"] / t["sim_equity"]})
            )
    return (
        pd.concat(frames, ignore_index=True)
        if frames
        else pd.DataFrame(columns=["sleeve", "session", "gap_pct"])
    )


def cost_reports(paths: Paths) -> list[Path]:
    """The cost reports (`wf costs report`), newest first."""
    folder = paths.cost_reports_dir
    return sorted(folder.glob("*.md"), reverse=True) if folder.exists() else []


# ---------------------------------------------------------------- forward model shadows
def model_shadows(system: SystemConfig, paths: Paths) -> pd.DataFrame:
    """Each forward model shadow (`paper.model_shadows`): the model version it scores and its forward
    record from `data/live/models/<name>` (IC, trades, compounded return), one row per shadow."""
    rows = []
    for m in system.paper.model_shadows:
        try:
            version = resolve_version(paths.models_dir, str(m.model_version))
            if not (paths.models_dir / version).is_dir():
                raise FileNotFoundError(version)
        except FileNotFoundError:
            version = f"{m.model_version} (not found)"
        folder = paths.state_dir / "models" / m.name
        summary: dict[str, Any] = {}
        if (folder / "summary.json").exists():
            try:
                summary = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                summary = {}
        daily = pd.read_csv(folder / "daily.csv") if (folder / "daily.csv").exists() else pd.DataFrame()
        has_daily = len(daily) > 0 and {"session", "return"} <= set(daily.columns)
        growth = float(np.prod(1 + daily["return"].to_numpy(float))) - 1 if has_daily else None
        rows.append(
            {
                "shadow": m.name,
                "version": version,
                "start": m.start.isoformat(),
                "sessions": int(summary.get("sessions", len(daily))),
                "trades": int(summary.get("trades", 0)),
                "forward_ic": summary.get("ic"),
                "forward_return": growth,
                "last_session": str(daily["session"].iloc[-1]) if has_daily else NA,
            }
        )
    frame = pd.DataFrame(
        rows,
        columns=["shadow", "version", "start", "sessions", "trades", "forward_ic", "forward_return",
                 "last_session"],
    )  # fmt: skip
    # Float columns, so a shadow with no record shows an empty cell rather than "None".
    return frame.astype({"forward_ic": float, "forward_return": float})


# ---------------------------------------------------------------- pipelines
Row = dict[str, str]


def changed_at(path: Path) -> pd.Timestamp | None:
    return pd.Timestamp(path.stat().st_mtime, unit="s", tz=UTC) if path.exists() else None


def _json(path: Path) -> dict[str, Any] | None:
    try:
        out = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return out if isinstance(out, dict) else None


def latest_day(folder: Path) -> date | None:
    """The newest `YYYY-MM-DD.parquet` file in a folder."""
    days = []
    for p in folder.iterdir() if folder.exists() else []:
        try:
            days.append(date.fromisoformat(p.name.removesuffix(".parquet")))
        except ValueError:
            continue
    return max(days) if days else None


def _stamped(name: str, at: pd.Timestamp | None, detail: str, now: datetime) -> Row:
    seconds = None if at is None else (pd.Timestamp(now) - at).total_seconds()
    return {"pipeline": name, "last": et(at), "age": age(seconds), "detail": detail}


def _dated(name: str, day: date | None, detail: str, now: datetime) -> Row:
    if day is None:
        return {"pipeline": name, "last": NA, "age": NA, "detail": detail}
    days = (pd.Timestamp(now).tz_convert(NY).date() - day).days
    when = "today" if days == 0 else f"{days} day{'s' if days != 1 else ''}"
    return {"pipeline": name, "last": day.isoformat(), "age": when, "detail": detail}


def last_minute_bars(folder: Path) -> tuple[date | None, int]:
    """The last session in SPY's cached minute bars (SPY trades every minute), and how many symbols have
    bars in that month."""
    months = sorted((folder / "symbol=SPY").glob("????-??.parquet"))
    if not months:
        return None, 0
    try:
        stamps = pd.read_parquet(months[-1], columns=["close"]).index.get_level_values("timestamp")
    except (OSError, ValueError):  # unreadable
        return None, 0
    if stamps.empty:
        return None, 0
    return stamps.max().tz_convert(NY).date(), sum(1 for _ in folder.glob(f"symbol=*/{months[-1].name}"))


def _collector_rows(paths: Paths, now: datetime) -> list[Row]:
    bars, symbols = last_minute_bars(paths.minute_bars_dir)
    detail = f"IEX, {symbols:,} symbols this month" if bars else "no minute bars"
    return [
        _dated("Collector: evening minute bars", bars, detail, now),
        _dated("Collector: market snapshot", latest_day(paths.snapshots_dir), "breadth and SPY return", now),
    ]


def _monitoring_rows(paths: Paths, now: datetime) -> list[Row]:
    logged = alerts(paths)
    top = logged.iloc[0] if len(logged) else None
    alert = (
        _stamped("Alerts", top["at"], f"{top['level']}: {top['title']}", now)
        if top is not None
        else _stamped("Alerts", None, "no alerts logged", now)
    )
    revs = reviews(paths)
    review = (
        _dated("Daily review", revs[0][0], f"status {review_status(revs[0][1])}", now)
        if revs
        else _dated("Daily review", None, "none yet", now)
    )
    return [alert, review]


def _research_rows(paths: Paths, now: datetime) -> list[Row]:
    snapshot = _json(paths.research_dir / "SNAPSHOT.json")
    rows = [
        _stamped(
            "Research snapshot",
            changed_at(paths.research_dir / "SNAPSHOT.json"),
            f"data cut at {snapshot.get('cutoff', NA)}" if snapshot else "none yet",
            now,
        )
    ]
    reg = registry(paths)
    trials = f"{reg.trial_count():,} counted trials"
    last = reg.runs().head(1)
    rows.append(
        _stamped(
            "Research runs",
            pd.Timestamp(last["created_at"].iloc[0]) if len(last) else None,
            f"{last['name'].iloc[0]} ({last['kind'].iloc[0]}) · {trials}" if len(last) else trials,
            now,
        )
    )
    models = model_summaries(paths)
    version = str(models["version"].iloc[0]) if len(models) else None
    rows.append(
        _stamped(
            "Model training",
            changed_at(paths.models_dir / version / "summary.json") if version else None,
            version or "no saved models",
            now,
        )
    )
    m = _json(paths.events_dir / "opening_15m.json")
    rows.append(
        _stamped(
            "Opening-event dataset",
            pd.Timestamp(m["built_at"]) if m and m.get("built_at") else None,
            f"version {m.get('version', NA)} · {int(m.get('rows', 0)):,} rows · "
            f"{int(m.get('symbols', 0)):,} symbols · to {m.get('end', NA)}"
            if m
            else "not built",
            now,
        )
    )
    agents = reg.agent_runs().tail(1)
    rows.append(
        _stamped(
            "Research agent",
            pd.Timestamp(agents["started_at"].iloc[0]) if len(agents) else None,
            f"{agents['mode'].iloc[0]} · {agents['outcome'].iloc[0]} · "
            f"{money(float(agents['cost_usd'].iloc[0]), 2)}"
            if len(agents)
            else "no runs yet",
            now,
        )
    )
    entries = list((paths.docs_dir / "research_journal").glob("*.md"))
    newest = max(entries, key=lambda p: (p.name[:10], p.stat().st_mtime), default=None)
    rows.append(
        _stamped(
            "Research journal",
            changed_at(newest) if newest else None,
            f"{newest.stem} · {len(entries)} entries" if newest else "no entries",
            now,
        )
    )
    return rows


def pipelines(paths: Paths, now: datetime) -> pd.DataFrame:
    """When each job that feeds the system last produced something. Columns: pipeline, last (ET time or
    session day), age, detail. Read only from files the read-only dashboard can see (no secrets)."""
    rows = _collector_rows(paths, now) + _monitoring_rows(paths, now) + _research_rows(paths, now)
    return pd.DataFrame(rows, columns=["pipeline", "last", "age", "detail"])
