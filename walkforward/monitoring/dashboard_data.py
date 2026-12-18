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
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from walkforward.config import SystemConfig
from walkforward.costs.fills import load_fills
from walkforward.live.brokers.base import OrderState
from walkforward.live.champion import ChampionDesk
from walkforward.live.promotion import Verdict, judge_challenger, judge_champion
from walkforward.monitoring.heartbeat import read_heartbeat
from walkforward.monitoring.review import equity_series
from walkforward.research.registry import Registry, at_1x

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


def et(ts: datetime | pd.Timestamp | None, with_date: bool = True) -> str:
    """2026-12-17 15:42 ET (always Eastern, always labelled)."""
    if ts is None or pd.isna(ts):
        return NA
    t = pd.Timestamp(ts)
    t = (t.tz_localize(UTC) if t.tzinfo is None else t).tz_convert(NY)
    return t.strftime("%Y-%m-%d %H:%M ET" if with_date else "%H:%M ET")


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
        )


def _read_only(db: Path) -> sqlite3.Connection:
    con = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    return con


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
            df = pd.DataFrame(rows)
            df.insert(0, "sleeve", name)
            frames.append(df)
    if not frames:
        return pd.DataFrame(columns=["sleeve", "session", "equity", "cash"])
    out = pd.concat(frames, ignore_index=True)
    out["session"] = pd.to_datetime(out["session"]).dt.date
    return out.drop_duplicates(["sleeve", "session"], keep="last").sort_values(["sleeve", "session"])


def positions(paths: Paths, sleeve: str) -> dict[str, float]:
    """Signed positions implied by the sleeve's recorded fills (as the order manager computes them)."""
    df = _query(paths.state_dir / sleeve / "oms.sqlite", "SELECT symbol, side, quantity FROM fills")
    if df.empty:
        return {}
    signed = df["quantity"].where(df["side"] == "buy", -df["quantity"])
    net = signed.groupby(df["symbol"]).sum()
    return {str(s): float(q) for s, q in net.items() if abs(q) > 1e-9}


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


def sleeve_status(paths: Paths, sleeve: str, curves: pd.DataFrame) -> SleeveStatus:
    folder = paths.state_dir / sleeve
    if not (folder / "oms.sqlite").exists():
        return SleeveStatus(sleeve, "no state yet", None, None, None, None, None, {}, 0)
    reason = halted(paths, sleeve)
    state = f"halted ({reason})" if reason else "stopped" if (folder / "STOP").exists() else "running"
    mine = curves[curves["sleeve"] == sleeve]
    equity = day_pnl = day_ret = month_ret = None
    session = None
    if len(mine):
        last = mine.iloc[-1]
        session, equity = last["session"], float(last["equity"])
        if len(mine) > 1:
            prev = float(mine["equity"].iloc[-2])
            day_pnl, day_ret = equity - prev, equity / prev - 1
        before = mine[pd.to_datetime(mine["session"]) < pd.Timestamp(session).replace(day=1)]
        base = float(before["equity"].iloc[-1]) if len(before) else float(mine["equity"].iloc[0])
        month_ret = equity / base - 1
    return SleeveStatus(
        sleeve, state, equity, day_pnl, day_ret, month_ret, session, positions(paths, sleeve),
        len(orders(paths, sleeve, open_only=True)),
    )  # fmt: skip


def spy_curve(paths: Paths, sessions: list[date], start_value: float) -> pd.Series:
    """SPY compounded over the given sessions from the collector's daily snapshots (`ret_SPY`),
    scaled to start at `start_value` on the first session. Sessions without a snapshot are left out."""
    rets: dict[date, float] = {}
    for d in sessions[1:]:
        path = paths.snapshots_dir / f"{d.isoformat()}.parquet"
        if path.exists():
            snap = pd.read_parquet(path, columns=["ret_SPY"])
            if len(snap):
                rets[d] = float(snap["ret_SPY"].iloc[-1])
    if not sessions:
        return pd.Series(dtype=float)
    curve = {sessions[0]: start_value}
    value = start_value
    for d in sessions[1:]:
        if d in rets:
            value *= 1 + rets[d]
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
    return Registry(paths.registry).leaderboard() if paths.registry.exists() else pd.DataFrame()


def runs(paths: Paths) -> pd.DataFrame:
    return Registry(paths.registry).runs() if paths.registry.exists() else pd.DataFrame()


def trial_count(paths: Paths) -> int:
    return Registry(paths.registry).trial_count() if paths.registry.exists() else 0


def agent_runs(paths: Paths) -> pd.DataFrame:
    return Registry(paths.registry).agent_runs() if paths.registry.exists() else pd.DataFrame()


def agent_month_spend(paths: Paths, year: int, month: int) -> float:
    return Registry(paths.registry).agent_spend(year, month) if paths.registry.exists() else 0.0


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
    """Readable notes: the live journal, the ideas backlog and the research journal entries (newest first)."""
    out: dict[str, Path] = {}
    if journal.exists():
        out["Trading journal"] = journal
    backlog = paths.docs_dir / "ideas_backlog.md"
    if backlog.exists():
        out["Ideas backlog"] = backlog
    for p in sorted((paths.docs_dir / "research_journal").glob("*.md"), reverse=True):
        out[f"Research: {p.stem}"] = p
    return out


# ---------------------------------------------------------------- champion and challengers
@dataclass(frozen=True)
class Standings:
    """The §8.3 promotion picture, judged by the same functions the end-of-day job uses."""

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
    desk = ChampionDesk(system, Registry(paths.registry), models_dir=paths.models_dir)
    eq = equity_series(paths.state_dir / name / "equity.jsonl")
    fl = load_fills(paths.state_dir)
    sells = int(((fl["sleeve"] == name) & (fl["side"] == "sell")).sum()) if len(fl) else 0
    champ = desk.champion_track(
        name,
        desk.champion_config(sleeve.strategy_config),
        pd.Series(eq.to_numpy(), index=[str(d) for d in eq.index]),
        sells,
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
        [judge_challenger(t, champ, desk.cfg) for t in tracks],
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
