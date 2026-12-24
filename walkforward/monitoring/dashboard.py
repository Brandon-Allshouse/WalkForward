"""The dashboard (SPEC §11.1), lean first version: Streamlit, read-only.

Run it with `make dashboard` (the `dashboard` service, http://127.0.0.1:8501) or
`uv run streamlit run walkforward/monitoring/dashboard.py`. It reads only what the pipelines write
(`dashboard_data`), never places or changes anything, and states how fresh its data is on every page.

Pages: Overview, Trading, Costs, Research overview, Champion & challengers, Leaderboard, Models, Research
agent, Journal & reviews. Each page says whether its numbers are paper trading or backtests. Every view and
filter lives in the URL (page path plus query parameters such as `?sleeve=orb_probe`), so any screen can be
reopened exactly. Tables export to CSV; charts export to PNG from their toolbar.

`WF_ROOT` (default: the working directory) is the folder holding `configs/`, `data/`, `logs/`,
`experiments/`, `reports/` and `docs/`; tests point it at a fixture tree.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from walkforward.config import SleeveConfig, SystemConfig, load_system_config
from walkforward.costs.calibration import usable
from walkforward.monitoring import dashboard_charts as charts
from walkforward.monitoring import dashboard_data as dd
from walkforward.monitoring import dashboard_research as dr

HEARTBEAT_MAX_AGE_S = 300.0  # a service that hasn't written its heartbeat for 5 minutes is flagged
METRICS_PER_ROW = 4
# On a phone, a document's wide table scrolls by itself instead of moving the whole page.
WIDE_TABLES = "<style>[data-testid=stMarkdownContainer] table {display: block; overflow-x: auto}</style>"
LATEST_RUNS = 50
DEFLATED_NOTE = (
    "Each deflated Sharpe was computed when its run was, with the trials counted until then: "
    "older rows look too good. It is information only, not a check."
)
ROADMAP_SECTIONS = ("What works", "Waiting", "Running", "Next", "Needs a human decision")
# What a page's numbers are: (label, color, explanation)
PAPER = ("Paper trading", "green", "Real orders in practice accounts: no real money.")
FORWARD = ("Paper and forward data", "green", "Recorded live since the start, no real money.")
BACKTEST = ("Backtests", "violet", "Computed on past data after costs, not traded.")
CHALLENGER_STATUS = {
    "not yet": "⏳ not yet",
    "due": "⏳ judged tonight",
    "passed": "✅ passed",
    "failed": "❌ failed its look",
}
ALERT_LEVELS = {"critical": "🔴 critical", "warn": "🟠 warn", "info": "🔵 info"}


# ---------------------------------------------------------------- context
def root() -> Path:
    return Path(os.environ.get("WF_ROOT", "."))


def system() -> SystemConfig:
    return load_system_config(root() / "configs" / "system.yaml")


def paths() -> dd.Paths:
    return dd.Paths.from_system(system(), root())


def sleeve_names() -> list[str]:
    return [s.name for s in system().paper.sleeves]


def theme() -> charts.Theme:
    kind = getattr(getattr(st.context, "theme", None), "type", None)
    return charts.Theme(dark=kind == "dark")


def now() -> datetime:
    return datetime.now(UTC)


def table(df: pd.DataFrame, name: str, **kwargs: object) -> None:
    """A table with its CSV export."""
    st.dataframe(df, hide_index=True, width="stretch", placeholder=dd.NA, **kwargs)  # type: ignore[call-overload]
    if len(df):
        st.download_button(
            "Download CSV",
            df.to_csv(index=False).encode("utf-8"),
            f"{name}.csv",
            "text/csv",
            key=f"csv-{name}",
        )


def chart(fig: object, key: str) -> None:
    st.plotly_chart(fig, width="stretch", theme=None, key=key, config={"displaylogo": False})


def header(title: str, caption: str, *sources: tuple[str, str, str]) -> None:
    """Page title, whether it shows paper trading or backtests, and how fresh the data is (flagged when
    stale)."""
    st.title(title)
    for label, color, help_text in sources:
        st.badge(label, color=color, help=help_text)  # type: ignore[arg-type]
    p = paths()
    t = now()
    beats = [dd.heartbeat(p, s, t, HEARTBEAT_MAX_AGE_S) for s in ("runner", "collector", "retrainer")]
    st.caption(f"{caption}  \nAs of {dd.et(t)} · " + " · ".join(b.line() for b in beats))
    if dd.kill_switch(p):
        st.error("Kill switch is ON: every sleeve is stopped (`data/live/STOP`).", icon="🛑")
    stale = [b for b in beats if not b.ok]
    if stale:
        st.warning(
            "Stale data: " + "; ".join(b.line() for b in stale) + ". Numbers below may be out of date.",
            icon="⚠️",
        )


def query_choice(key: str, options: list[str], label: str) -> str | None:
    """A selectbox whose choice lives in the URL (`?key=value`), so the view can be shared."""
    if not options:
        return None
    wanted = st.query_params.get(key)
    index = options.index(wanted) if wanted in options else 0
    choice = st.selectbox(label, options, index=index, key=f"q-{key}")
    if st.query_params.get(key) != choice:
        st.query_params[key] = choice
    return choice


def day_change(s: dd.SleeveStatus) -> dict[str, Any]:
    """The change since the session before, as `st.metric` arguments: no arrow when nothing changed."""
    if s.day_pnl is None:
        return {}
    flat = round(s.day_pnl) == 0
    return {
        "delta": f"{dd.money(s.day_pnl)} ({dd.pct(s.day_return)})",
        "delta_color": "off" if flat else "normal",
        "delta_arrow": "off" if flat else "auto",
    }


def sleeve_card(s: dd.SleeveStatus, cfg: SleeveConfig, sessions: list[date], spy_day: float | None) -> None:
    """One sleeve's figures. One that hasn't run yet says since when it is due, not just a dash."""
    st.metric(
        f"{s.name} · {dd.sleeve_label(s, cfg, now())}",
        dd.money(s.equity),
        help=f"Equity from data/live/{s.name}/equity.jsonl (session {s.session}).",
        **day_change(s),
    )
    if s.equity is None:
        st.caption(f"Strategy `{cfg.strategy_config.stem}`, first session {cfg.start}. No results yet.")
        return
    # like with like: the sleeve's change must be over the one session SPY's return is for
    same_day = [s.previous_session, s.session] == sessions[-2:]
    vs = s.day_return - spy_day if same_day and s.day_return is not None and spy_day is not None else None
    held = f"{len(s.positions)} positions" if s.positions else "all in cash"
    st.caption(
        f"Month to date {dd.pct(s.month_return)} · session vs SPY {dd.pct(vs)}  \n"
        f"{held} · {s.open_orders} open orders"
    )


def spy_note(sessions: list[date], spy: pd.Series[float], spy_day: float | None) -> str:
    """What the SPY line is, and what is missing from it."""
    last = f"{dd.pct(spy_day)} on {sessions[-1]}" if spy_day is not None else f"{sessions[-1]} not there yet"
    note = f"SPY: close-to-close from the collector's daily snapshots ({last})."
    if len(spy) < len(sessions) - (spy_day is None):
        note += f" The line ends at {spy.index[-1]}: the next session's snapshot is missing."
    return note + " Every line starts at 100 on its own first session; SPY's on the earliest one."


def fill_charts(mine: pd.DataFrame, sleeve: str, names: list[str]) -> None:
    """A sleeve's fills against their reference prices, those decided the day before apart: their
    difference is mostly the market's overnight move, not a cost."""
    overnight = mine["overnight"].astype(bool)
    marketable = mine.loc[mine["marketable"].astype(bool), "slippage_bps"]
    mean = float(marketable.mean()) if len(marketable) else None
    st.caption(f"{len(mine)} fills · mean slippage of marketable fills {dd.bps(mean)} (+ = cost)")
    if (~overnight).any():
        chart(charts.slippage_chart(mine[~overnight], names, theme()), f"slip-{sleeve}")
    if overnight.any():
        average = dd.bps(float(mine.loc[overnight, "slippage_bps"].mean()))
        st.caption(
            f"{int(overnight.sum())} fills were decided the day before: {average} on average from the last "
            "close (+ = worse price). That includes the market's overnight move, so it is not a cost."
        )
        chart(charts.slippage_chart(mine[overnight], names, theme(), overnight=True), f"overnight-{sleeve}")


# ---------------------------------------------------------------- pages
def overview() -> None:
    header(
        "Overview",
        "Paper sleeves, the last session's P&L against SPY, positions, recent alerts and pipeline freshness.",
        PAPER,
    )
    p, names = paths(), sleeve_names()
    curves = dd.equity_curves(p, names)
    statuses = [dd.sleeve_status(p, n, curves) for n in names]
    sessions = sorted(set(curves["session"])) if len(curves) else []
    spy = dd.spy_curve(p, sessions, 100.0)
    spy_day = dd.spy_return(p, sessions[-1]) if sessions else None
    if len(sessions):
        st.subheader(f"Session {sessions[-1].isoformat()}")
    configured = {s.name: s for s in system().paper.sleeves}
    for first in range(0, len(statuses), METRICS_PER_ROW):
        cols = st.columns(METRICS_PER_ROW)
        for col, s in zip(cols, statuses[first : first + METRICS_PER_ROW], strict=False):
            with col:
                sleeve_card(s, configured[s.name], sessions, spy_day)
    if not len(curves):
        st.info("No paper sessions yet.")
    else:
        chart(charts.equity_chart(curves, spy, names, theme()), "equity")
        st.caption(spy_note(sessions, spy, spy_day))

    accounts = dr.reserved_accounts(root() / "configs" / "dashboard.yaml", system())
    if len(accounts):
        st.subheader("Reserved paper accounts")
        table(
            accounts,
            "accounts",
            column_config={
                "size": st.column_config.NumberColumn("Size", format="dollar"),
                "used_by": st.column_config.TextColumn("Used by"),
            },
        )

    st.subheader("Open positions")
    rows = [
        {"sleeve": s.name, "symbol": sym, "quantity": q}
        for s in statuses
        for sym, q in sorted(s.positions.items())
    ]
    if rows:
        table(pd.DataFrame(rows), "positions")
    else:
        st.info("All sleeves are flat.")

    st.subheader("Alerts in the last 24 hours")
    recent = dd.alerts(p, since=now() - pd.Timedelta(hours=24))
    recent = recent[recent["level"].isin(["warn", "critical"])]
    if recent.empty:
        st.success("No warnings or critical alerts in the last 24 hours.", icon="✅")
    else:
        shown = recent.assign(
            at=recent["at"].map(dd.et), level=recent["level"].map(lambda v: ALERT_LEVELS.get(v, v))
        )
        table(shown[["at", "level", "title", "body"]], "alerts")

    reviews = dd.reviews(p)
    if reviews:
        day, path = reviews[0]
        status = dd.review_status(path)
        st.caption(f"Latest daily review: {day.isoformat()}, status **{status}** (see Journal & reviews).")

    st.subheader("Pipelines")
    st.caption(
        "When each job last produced something: the collector, alerts and reviews, the nightly research "
        "snapshot, research runs, model training, the opening-event dataset and the research agent."
    )
    table(dd.pipelines(p, now()), "pipelines")


def sleeve_summary(p: dd.Paths, sleeve: str, names: list[str]) -> dd.SleeveStatus:
    """The top of the Trading page: state, equity and open orders of one sleeve."""
    curves = dd.equity_curves(p, names)
    s = dd.sleeve_status(p, sleeve, curves)
    c1, c3, c4 = st.columns(3)
    cfg = next(c for c in system().paper.sleeves if c.name == sleeve)
    c1.metric("State", dd.sleeve_label(s, cfg, now()))
    c3.metric(
        "Equity",
        dd.money(s.equity),
        help="Equity, and the change from the session before (Streamlit's arrow marks gain or loss).",
        **day_change(s),
    )
    c4.metric("Open orders", s.open_orders)
    if s.equity is None:
        st.caption(f"Strategy `{cfg.strategy_config.stem}`, first session {cfg.start}. No results yet.")
    return s


def trading() -> None:
    header(
        "Trading (paper)",
        "Per sleeve: positions, orders with their state history, fills and slippage, tracking.",
        PAPER,
    )
    p, names = paths(), sleeve_names()
    sleeve = query_choice("sleeve", names, "Sleeve")
    if sleeve is None:
        st.info("No sleeves are configured.")
        return
    s = sleeve_summary(p, sleeve, names)

    st.subheader("Positions")
    if s.positions:
        table(
            pd.DataFrame(sorted(s.positions.items()), columns=["symbol", "quantity"]), f"{sleeve}-positions"
        )
    else:
        st.info("Flat.")

    st.subheader("Orders")
    orders = dd.orders(p, sleeve)
    if orders.empty:
        st.info("No orders yet.")
    else:
        cols = [
            "created_at", "session", "symbol", "side", "quantity", "kind", "tif", "limit_price",
            "decision_price", "state", "filled_quantity", "filled_avg_price", "reason", "client_order_id",
        ]  # fmt: skip
        shown = orders.assign(
            created_at=pd.to_datetime(orders["created_at"], utc=True, format="ISO8601").map(dd.et),
            **{c: pd.to_numeric(orders[c], errors="coerce") for c in ("limit_price", "filled_avg_price")},
        )
        table(shown[[c for c in cols if c in shown]], f"{sleeve}-orders")
        ids = orders["client_order_id"].tolist()
        chosen = query_choice("order", ids, "Order state history")
        if chosen:
            history = dd.transitions(p, sleeve, chosen)
            history = history.assign(at=history["at"].map(lambda v: dd.et(v, seconds=True)))
            table(history, f"{sleeve}-{chosen}-transitions")

    st.subheader("Fills")
    fills = dd.fills(p)
    mine = fills[fills["sleeve"] == sleeve] if len(fills) else fills
    if mine.empty:
        st.info("No fills yet.")
    else:
        fill_charts(mine, sleeve, names)
        shown = mine.assign(at=mine["at"].map(dd.et))
        cols = ["at", "symbol", "side", "quantity", "price", "reference", "slippage_bps", "overnight"]
        table(
            shown[[*cols, "kind", "tif"]],
            f"{sleeve}-fills",
            column_config={
                "slippage_bps": st.column_config.NumberColumn("vs reference (bps)", format="%.1f"),
                "overnight": st.column_config.CheckboxColumn("Decided the day before"),
            },
        )

    st.subheader("Paper vs simulated")
    track = dd.tracking(p, sleeve)
    if track.empty:
        st.info("No tracking yet (written by the 16:30 end-of-day job).")
    else:
        chart(charts.gap_chart(track, sleeve, theme()), f"gap-{sleeve}")
        table(track, f"{sleeve}-tracking")


def leaderboard() -> None:
    header(
        "Leaderboard",
        "Latest research run per config (backtest and walk-forward), failures included, at 1x costs.",
        BACKTEST,
    )
    p = paths()
    board = dd.leaderboard(p)
    st.caption(
        f"Global trial count now: {dd.trial_count(p):,}. {DEFLATED_NOTE} Runs cover different years, so "
        "compare a Sharpe with SPY's in the same row, not with other rows. A high place is not a pass: the "
        "outcome column has the study's verdict; blank means the run isn't linked to a study."
    )
    main_tests(p)
    if board.empty:
        st.info("No research runs in the registry yet.")
        return
    st.subheader("Runs")
    extra = dr.runs(p, dr.studies(p)).set_index("run_id")
    board = board.assign(
        study=board["run_id"].map(extra["study"]),
        outcome=board["run_id"].map(extra["outcome"]),
        **{c: board["run_id"].map(extra[c]) for c in ("spy_sharpe", "max_drawdown")},
    )
    kinds = sorted(board["kind"].unique())
    kind = query_choice("kind", ["all", *kinds], "Run kind")
    shown = board if kind in (None, "all") else board[board["kind"] == kind]
    numeric = ["sharpe", "spy_sharpe", "deflated_sharpe", "total_return", "max_drawdown", "trades"]
    shown = shown.assign(**{c: pd.to_numeric(shown[c], errors="coerce") for c in numeric})
    shown = shown.assign(run_at=shown["created_at"].map(dd.et))
    cols = [
        "name", "outcome", "sharpe", "spy_sharpe", "deflated_sharpe", "total_return", "max_drawdown",
        "trades", "checks_passed", "checks_failed", "low_costs", "kind", "study", "run_at", "start",
        "end", "run_id",
    ]  # fmt: skip
    table(
        shown[cols],
        "leaderboard",
        column_config={
            "outcome": st.column_config.TextColumn("Study outcome", width=130),
            "sharpe": st.column_config.NumberColumn("Sharpe (1x)", format="%.2f"),
            "spy_sharpe": st.column_config.NumberColumn("SPY Sharpe", format="%.2f"),
            "deflated_sharpe": st.column_config.NumberColumn("Deflated Sharpe", format="%.2f"),
            "total_return": st.column_config.NumberColumn("Total return", format="percent"),
            "max_drawdown": st.column_config.NumberColumn("Max drawdown", format="percent"),
            "trades": st.column_config.NumberColumn("Trades", format="%d"),
            "checks_passed": st.column_config.NumberColumn("Checks passed", format="%d"),
            "checks_failed": st.column_config.NumberColumn("Checks failed", format="%d"),
            "low_costs": st.column_config.TextColumn("Costs below the rules"),
            "run_at": st.column_config.TextColumn("Run at"),
        },
    )
    run_id = query_choice("run", shown["run_id"].tolist(), "Run detail")
    if run_id:
        row = board[board["run_id"] == run_id].iloc[0]
        st.markdown(
            f"**{row['name']}** ({row['kind']}, {row['start']} to {row['end']})  \n" + run_source(row)
        )


def main_tests(p: dd.Paths) -> None:
    """The year's error budget and every study's registered main test."""
    budget, year = system().study_budget, now().astimezone(UTC).year
    spent = dd.points_spent(p, year)
    st.subheader("Main tests")
    st.caption(
        f"{spent} of {budget.points_per_year} points spent in {year}; main tests start on {budget.start}. "
        "Each study names and pays for one test before it runs. A point aims at a "
        f"{budget.point_probability:.2%} chance of a false pass. A research pass needs its p-value "
        "within what it paid and all its bars; "
        "runs without a registration never pass."
    )
    tests = dd.main_tests(p)
    if tests.empty:
        st.info("No main test registered yet.")
        return
    cols = ["study", "main_test", "verdict", "p_value", "alpha", "t", "benchmark", "points", "sessions",
            "events", "reasons", "run_id"]  # fmt: skip
    table(
        tests[cols],
        "main-tests",
        column_config={
            "p_value": st.column_config.NumberColumn("p-value", format="%.5f"),
            "alpha": st.column_config.NumberColumn("Paid for", format="%.4f"),
            "t": st.column_config.NumberColumn("t", format="%.2f"),
        },
    )


def run_source(row: pd.Series[Any]) -> str:
    """Where a run comes from and how to look at it. Study scripts write no report and `wf reproduce` can't
    rebuild them: their results are in the study's journal entry."""
    hashes = (
        f"Commit `{row['git_commit']}` · config `{str(row['config_hash'])[:12]}` · "
        f"data `{str(row['data_hash'])[:12]}`  \n"
    )
    if row["study"]:
        entry = f"docs/research_journal/{row['study']}.md"
        return f"{hashes}Study script; results in {dr.for_page(f'[{entry}]({entry})')} ({row['outcome']})"
    report = f"Report: `{row['report_path']}`" if row["report_path"] else "No report"
    return f"{hashes}{report} · reproduce with `wf reproduce {row['run_id']}`"


def models() -> None:
    header("Models", "Saved model versions with their walk-forward evaluation (1x costs).", BACKTEST)
    p = paths()
    df = dd.model_summaries(p)
    if df.empty:
        st.info("No saved models yet.")
        return
    st.caption(DEFLATED_NOTE)
    table(
        df,
        "models",
        column_config={
            "ic": st.column_config.NumberColumn("IC", format="%.4f"),
            "ic_t": st.column_config.NumberColumn("IC t", format="%.1f"),
            "sharpe": st.column_config.NumberColumn("Sharpe (1x)", format="%.2f"),
            "spy_sharpe": st.column_config.NumberColumn("SPY Sharpe", format="%.2f"),
            "total_return": st.column_config.NumberColumn("Total return", format="percent"),
            "avg_trade_bps": st.column_config.NumberColumn("Avg trade (bps)", format="%.1f"),
            "deflated_sharpe": st.column_config.NumberColumn("Deflated Sharpe", format="%.2f"),
        },
    )

    st.subheader("Forward shadows")
    st.badge(FORWARD[0], color="green", help=FORWARD[2])
    shadows = dd.model_shadows(system(), p)
    if shadows.empty:
        st.info("No model shadows configured (paper.model_shadows).")
        return
    st.caption(
        "Each shadow scores its model on live data every night, without orders (written by the 16:30 job); "
        "the promotion gates are on Champion & challengers."
    )
    table(
        shadows,
        "model-shadows",
        column_config={
            "forward_ic": st.column_config.NumberColumn("Forward IC", format="%.4f"),
            "forward_return": st.column_config.NumberColumn("Forward return", format="percent"),
        },
    )


def agent() -> None:
    header(
        "Research agent",
        "Every agent run with its cost, turns and outcome; spend against the monthly budget.",
    )
    p, cfg = paths(), system().agent
    t = now()
    spent = dd.agent_month_spend(p, t.year, t.month)
    c1, c2, c3 = st.columns(3)
    c1.metric("Spent this month", dd.money(spent, 2), help="From the registry's agent_runs table.")
    c2.metric("Monthly budget", dd.money(cfg.monthly_budget_usd, 2))
    c3.metric(
        "Used", dd.pct(spent / cfg.monthly_budget_usd if cfg.monthly_budget_usd else None, 1, signed=False)
    )
    runs = dd.agent_runs(p)
    if runs.empty:
        st.info("No agent runs yet.")
        return
    chart(charts.spend_chart(runs, theme()), "spend")
    shown = runs.sort_values("started_at", ascending=False).assign(
        started_at=lambda d: d["started_at"].map(dd.et)
    )
    table(
        shown[["started_at", "mode", "model", "outcome", "cost_usd", "turns", "duration_s", "note"]],
        "agent-runs",
        column_config={
            "cost_usd": st.column_config.NumberColumn("Cost (USD)", format="$%.2f"),
            "duration_s": st.column_config.NumberColumn("Duration (s)", format="%.0f"),
        },
    )


def journal() -> None:
    header(
        "Journal & reviews",
        "Daily reviews, the trading journal, the research roadmap, index and ideas backlog, and every study.",
    )
    p = paths()
    docs = {f"Review {d.isoformat()} ({dd.review_status(path)})": path for d, path in dd.reviews(p)}
    docs |= dd.documents(p, p.state_dir / "journal.md")
    choice = query_choice("doc", list(docs), "Document")
    if choice is None:
        st.info("No reviews or journal entries yet.")
        return
    path = docs[choice]
    st.caption(f"Source: `{path.as_posix()}`")
    st.markdown(dr.for_page(path.read_text(encoding="utf-8")))


def champions() -> None:
    header(
        "Champion & challengers",
        "Promotion rules (SPEC §8.3): the champion is judged every evening, a challenger once, after "
        "its fixed number of sessions.",
        FORWARD,
    )
    sys_, p = system(), paths()
    cfg = sys_.paper.promotion
    standing = dd.standings(sys_, p)
    if standing is None:
        st.info(f"The champion sleeve `{cfg.champion_sleeve}` is not configured.")
        return
    champ = standing.champion
    sessions = int(champ.metrics.get("sessions", 0))
    c1, c2, c3 = st.columns(3)
    c1.metric("Champion", champ.name)
    if sessions < cfg.min_sessions_demotion:
        c2.metric(
            "Status", "in place", help=f"Judged for demotion after {cfg.min_sessions_demotion} sessions."
        )
        c3.metric("Forward sessions", f"{sessions} of {cfg.min_sessions_demotion}")
    else:
        c2.metric("Status", "keeps its place" if champ.ok else "DEMOTE")
        c3.metric("Forward return", dd.pct(champ.metrics.get("forward_return")))
        st.caption(
            f"Drawdown {dd.pct(champ.metrics.get('drawdown'))} (limit -{cfg.max_drawdown:.0%}); "
            f"demotion floor {dd.pct(champ.metrics.get('floor'))}"
            + (f" · {'; '.join(champ.reasons)}" if champ.reasons else "")
        )

    st.subheader("Challengers")
    if not standing.challengers:
        st.info("No challengers configured (paper.shadows, paper.model_shadows).")
    else:
        rows = []
        for v in standing.challengers:
            m = v.metrics
            rows.append(
                {
                    "challenger": v.name,
                    "kind": standing.kinds[v.name],
                    "status": CHALLENGER_STATUS.get(v.label, v.label),
                    "clock": min(m.get("counted", 0.0) / cfg.look_sessions, 1.0),
                    "sessions": m.get("sessions", 0.0),
                    "trades": m.get("trades", 0.0),
                    "where_it_stands": "; ".join(v.reasons),
                }
            )
        table(
            pd.DataFrame(rows),
            "challengers",
            column_config={
                "clock": st.column_config.ProgressColumn(
                    f"Towards its look ({cfg.look_sessions} sessions)",
                    format="percent",
                    min_value=0,
                    max_value=1,
                ),
                "sessions": st.column_config.NumberColumn("Forward sessions", format="%d"),
                "trades": st.column_config.NumberColumn(f"Trades (needs {cfg.min_trades})", format="%d"),
            },
        )
        st.caption(
            f"Only a strategy with a research pass can be promoted. From then on {cfg.look_sessions} new "
            "sessions are counted, and the 16:30 job judges it once on exactly those: enough trades, better "
            f"than the champion's account with {cfg.confidence:.0%} confidence, and a Sharpe inside its own "
            "backtest's range. Until then nothing is compared here. A changed config starts again."
        )

    if len(standing.forward):
        chart(charts.forward_chart(standing.forward, list(standing.kinds), theme()), "forward")

    st.subheader("Promotion history")
    history = dd.promotions(p)
    if history.empty:
        st.info("No promotions or demotions yet.")
    else:
        table(history, "promotions")


def costs() -> None:
    header(
        "Costs",
        "What our paper fills cost, against the cost model. They are simulated and never lower a cost.",
        PAPER,
    )
    sys_, p, names = system(), paths(), sleeve_names()
    cc = sys_.cost_calibration
    fills = dd.fills(p)
    marketable = int(fills["marketable"].astype(bool).sum()) if len(fills) else 0
    recent = len(usable(fills, now(), cc.lookback_days)) if len(fills) else 0
    calibrated = len(sys_.costs.half_spread_by_symbol)
    c1, c2, c3 = st.columns(3)
    c1.metric(
        "Marketable fills",
        f"{recent:,} of {cc.min_fills:,}",
        help=f"In the last {cc.lookback_days} days. The monthly comparison needs this many.",
    )
    c2.metric("Symbols with their own cost", f"{calibrated:,}")
    c3.metric(
        "Default cost", f"{sys_.costs.half_spread_bps:g} bps per side", help="Used for all other symbols."
    )
    share = min(recent / cc.min_fills, 1.0)
    st.progress(share, text=f"{share:.0%} of the fills the comparison needs")

    if marketable == 0:
        st.info("No marketable fills yet.")
    else:
        by_time = dd.slippage_by(fills, "time", cc.bucket_minutes)
        x_title = f"Fill time ({cc.bucket_minutes}-minute buckets, ET)"
        chart(charts.bucket_chart(by_time, names, theme(), "Slippage by time of day", x_title), "by-time")
        by_size = dd.slippage_by(fills, "size")
        chart(
            charts.bucket_chart(by_size, names, theme(), "Slippage by order size", "Fill notional (USD)"),
            "by-size",
        )
        st.caption(
            "Marketable limit and market orders only. Left out: opening-auction orders, stops, and fills "
            "decided the day before, whose difference includes the market's overnight move."
        )

    st.subheader("Paper vs simulated")
    gaps = dd.tracking_gaps(p, names)
    if gaps.empty:
        st.info("No tracking yet (written by the 16:30 end-of-day job).")
    else:
        chart(charts.gap_pct_chart(gaps, names, theme()), "gaps")

    reports = dd.cost_reports(p)
    if reports:
        with st.expander(f"Latest cost report ({reports[0].stem})"):
            st.caption(f"Source: `{reports[0].as_posix()}`")
            st.markdown(dr.for_page(reports[0].read_text(encoding="utf-8")))


def research() -> None:
    header(
        "Research overview",
        "Every study by type and outcome, what comes closest, what waits, and the latest runs. Read from the "
        "journal, the roadmap and the experiment registry.",
        BACKTEST,
    )
    p = paths()
    known = dr.studies(p)
    runs = dr.runs(p, known, LATEST_RUNS)
    base = known["outcome"].map(dr.base_outcome)
    changed = dd.changed_at(p.docs_dir / "journal.md")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Finished studies", dr.finished(known["outcome"]))
    c2.metric("Passed their own test", int((base == "Passed its test").sum()), help="Not proof of an edge.")
    c3.metric("Waiting", int((base == dr.WAITING).sum()))
    c4.metric("Counted trials", f"{dd.trial_count(p):,}", help=f"From the registry. {DEFLATED_NOTE}")
    last = dd.et(runs["created_at"].iloc[0]) if len(runs) else dd.NA
    st.caption(f"Journal last changed {dd.et(changed)} · latest registered run {last}")

    if known.empty:
        st.info("No studies found: the `docs/` folder is missing or empty here.")
    else:
        research_studies(p, known)
    st.subheader("Latest runs")
    if runs.empty:
        st.info("No research runs in the registry yet.")
        return
    st.caption(
        f"The last {len(runs)} registered runs. The outcome is the whole study's; checks are the run's own. "
        "SPY's Sharpe is over the same years, where the run recorded it."
    )
    shown = runs.assign(run_at=runs["created_at"].map(dd.et), years=runs["start"] + " to " + runs["end"])
    cols = [
        "run_at",
        "name",
        "outcome",
        "sharpe",
        "spy_sharpe",
        "checks",
        "failed",
        "family",
        "study",
        "years",
    ]
    table(
        shown[cols],
        "latest-runs",
        column_config={
            "run_at": st.column_config.TextColumn("Run at"),
            "outcome": st.column_config.TextColumn("Study outcome"),
            "sharpe": st.column_config.NumberColumn("Sharpe (1x)", format="%.2f"),
            "spy_sharpe": st.column_config.NumberColumn("SPY Sharpe", format="%.2f"),
            "checks": st.column_config.TextColumn("Checks passed"),
            "failed": st.column_config.TextColumn("Failed checks", width="medium"),
        },
    )


def research_studies(p: dd.Paths, known: pd.DataFrame) -> None:
    """The documents' side of the research overview: counts, the roadmap's sections and the study list."""
    st.subheader("Studies by type and outcome")
    table(dr.outcome_counts(known), "study-counts", height="content")

    roadmap = dr.read_text(p.docs_dir / "roadmap.md")
    found = {title: dr.section(roadmap, title) for title in ROADMAP_SECTIONS}
    found = {title: body for title, body in found.items() if body}
    if found:
        st.subheader("Roadmap")
        st.caption("From `docs/roadmap.md`.")
        for title, body in found.items():
            with st.expander(title, expanded=title == ROADMAP_SECTIONS[0]):
                st.markdown(dr.for_page(body))

    st.subheader("All studies")
    outcomes = list(dict.fromkeys(known["outcome"].map(dr.base_outcome)))
    choice = query_choice("outcome", ["all", *sorted(outcomes)], "Outcome")
    shown = known if choice in (None, "all") else known[known["outcome"].map(dr.base_outcome) == choice]
    shown = shown.assign(
        open=shown["file"].map(lambda f: f"/{dr.entry_url(Path(f).stem)}"),
    )
    table(
        shown[["date", "title", "outcome", "type", "open", "summary", "file"]],
        "studies",
        column_config={
            "title": st.column_config.TextColumn("Study", width="medium"),
            "open": st.column_config.LinkColumn("Entry", display_text="open"),
            "summary": st.column_config.TextColumn("Result", width="large"),
        },
    )


PAGES: dict[str, tuple[str, Callable[[], None], str]] = {
    "overview": ("Overview", overview, "📊"),
    "trading": ("Trading", trading, "💱"),
    "costs": ("Costs", costs, "🧾"),
    "research": ("Research overview", research, "🔬"),
    "champions": ("Champion & challengers", champions, "🏆"),
    "leaderboard": ("Leaderboard", leaderboard, "🏁"),
    "models": ("Models", models, "🧠"),
    "agent": ("Research agent", agent, "🤖"),
    "journal": ("Journal & reviews", journal, "📓"),
}
SECTIONS = {
    "Trading": ["overview", "trading", "costs"],
    "Research": ["research", "champions", "leaderboard", "models", "agent"],
    "Notes": ["journal"],
}


def render(page: str) -> None:
    """Render one page on its own (used by the tests)."""
    PAGES[page][1]()


def main() -> None:
    st.set_page_config(page_title="WalkForward", page_icon="📈", layout="wide")
    nav = st.navigation(
        {
            section: [
                st.Page(
                    PAGES[k][1],
                    title=PAGES[k][0],
                    icon=PAGES[k][2],
                    url_path=None if k == "overview" else k,
                    default=k == "overview",
                )
                for k in keys
            ]
            for section, keys in SECTIONS.items()
        }
    )
    st.html(WIDE_TABLES)
    st.sidebar.caption("Read-only. Times are US/Eastern (ET).")
    nav.run()


if __name__ == "__main__":
    main()
