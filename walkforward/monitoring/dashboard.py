"""The dashboard (SPEC §11.1), lean first version: Streamlit, read-only.

Run it with `make dashboard` (the `dashboard` service, http://127.0.0.1:8501) or
`uv run streamlit run walkforward/monitoring/dashboard.py`. It reads only what the pipelines write
(`dashboard_data`), never places or changes anything, and states how fresh its data is on every page.

Pages: Overview, Trading, Costs, Champion & challengers, Leaderboard, Models, Research agent,
Journal & reviews. Every view and filter
lives in the URL (page path plus query parameters such as `?sleeve=orb_probe`), so any screen can be
reopened exactly. Tables export to CSV; charts export to PNG from their toolbar.

`WF_ROOT` (default: the working directory) is the folder holding `configs/`, `data/`, `logs/`,
`experiments/`, `reports/` and `docs/`; tests point it at a fixture tree.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import streamlit as st

from walkforward.config import SystemConfig, load_system_config
from walkforward.monitoring import dashboard_charts as charts
from walkforward.monitoring import dashboard_data as dd

HEARTBEAT_MAX_AGE_S = 300.0  # a service that hasn't written its heartbeat for 5 minutes is flagged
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
    st.dataframe(df, hide_index=True, width="stretch", **kwargs)  # type: ignore[call-overload]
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


def header(title: str, caption: str) -> None:
    """Page title, what it shows, and how fresh the data is (flagged when stale)."""
    st.title(title)
    p = paths()
    t = now()
    beats = [dd.heartbeat(p, s, t, HEARTBEAT_MAX_AGE_S) for s in ("runner", "collector")]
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


# ---------------------------------------------------------------- pages
def overview() -> None:
    header(
        "Overview", "Paper sleeves, today's P&L against SPY, positions, recent alerts and pipeline freshness."
    )
    p, names = paths(), sleeve_names()
    curves = dd.equity_curves(p, names)
    statuses = [dd.sleeve_status(p, n, curves) for n in names]
    sessions = sorted(set(curves["session"])) if len(curves) else []
    spy = dd.spy_curve(p, sessions, 100.0)
    spy_day = float(spy.iloc[-1] / spy.iloc[-2] - 1) if len(spy) > 1 else None
    if len(sessions):
        st.subheader(f"Session {sessions[-1].isoformat()}")
    cols = st.columns(max(len(statuses), 1))
    for col, s in zip(cols, statuses, strict=False):
        with col:
            st.metric(
                f"{s.name} · {s.state}",
                dd.money(s.equity),
                delta=None if s.day_pnl is None else f"{dd.money(s.day_pnl)} ({dd.pct(s.day_return)})",
                delta_color="normal",
                help=f"Equity from data/live/{s.name}/equity.jsonl (session {s.session}).",
            )
            vs = None if s.day_return is None or spy_day is None else s.day_return - spy_day
            st.caption(
                f"Month to date {dd.pct(s.month_return)} · vs SPY today {dd.pct(vs)}  \n"
                f"{len(s.positions)} positions · {s.open_orders} open orders"
            )
    if not len(curves):
        st.info("No paper sessions yet.")
    else:
        chart(charts.equity_chart(curves, spy, names, theme()), "equity")
        st.caption(
            "SPY: close-to-close from the collector's daily snapshots "
            f"({dd.pct(spy_day)} on the last session)."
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


def trading() -> None:
    header(
        "Trading (paper)",
        "Per sleeve: positions, orders with their state history, fills and slippage, tracking.",
    )
    p, names = paths(), sleeve_names()
    sleeve = query_choice("sleeve", names, "Sleeve")
    if sleeve is None:
        st.info("No sleeves are configured.")
        return
    curves = dd.equity_curves(p, names)
    s = dd.sleeve_status(p, sleeve, curves)
    c1, c3, c4 = st.columns(3)
    c1.metric("State", s.state)
    c3.metric(
        "Equity",
        dd.money(s.equity),
        delta=None if s.day_pnl is None else f"{dd.money(s.day_pnl)} ({dd.pct(s.day_return)})",
        help="Equity, and the change from the session before (Streamlit's arrow marks gain or loss).",
    )
    c4.metric("Open orders", s.open_orders)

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
        mean = (
            float(mine.loc[mine["marketable"].astype(bool), "slippage_bps"].mean())
            if mine["marketable"].any()
            else None
        )
        st.caption(f"{len(mine)} fills · mean slippage of marketable fills {dd.bps(mean)} (+ = cost)")
        chart(charts.slippage_chart(mine, names, theme()), f"slip-{sleeve}")
        shown = mine.assign(at=mine["at"].map(dd.et))
        table(
            shown[["at", "symbol", "side", "quantity", "price", "reference", "slippage_bps", "kind", "tif"]],
            f"{sleeve}-fills",
            column_config={"slippage_bps": st.column_config.NumberColumn("Slippage (bps)", format="%.1f")},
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
    )
    p = paths()
    board = dd.leaderboard(p)
    st.caption(f"Global trial count: {dd.trial_count(p):,} (deflated Sharpe accounts for all of them).")
    if board.empty:
        st.info("No research runs in the registry yet.")
        return
    kinds = sorted(board["kind"].unique())
    kind = query_choice("kind", ["all", *kinds], "Run kind")
    shown = board if kind in (None, "all") else board[board["kind"] == kind]
    numeric = ["sharpe", "spy_sharpe", "deflated_sharpe", "total_return", "max_drawdown", "trades"]
    shown = shown.assign(**{c: pd.to_numeric(shown[c], errors="coerce") for c in numeric})
    shown = shown.assign(run_at=shown["created_at"].map(dd.et))
    cols = [
        "name", "kind", "sharpe", "spy_sharpe", "deflated_sharpe", "total_return", "max_drawdown", "trades",
        "checks_passed", "checks_failed", "run_at", "start", "end", "run_id",
    ]  # fmt: skip
    table(
        shown[cols],
        "leaderboard",
        column_config={
            "sharpe": st.column_config.NumberColumn("Sharpe (1x)", format="%.2f"),
            "spy_sharpe": st.column_config.NumberColumn("SPY Sharpe", format="%.2f"),
            "deflated_sharpe": st.column_config.NumberColumn("Deflated Sharpe", format="%.2f"),
            "total_return": st.column_config.NumberColumn("Total return", format="percent"),
            "max_drawdown": st.column_config.NumberColumn("Max drawdown", format="percent"),
            "trades": st.column_config.NumberColumn("Trades", format="%d"),
            "checks_passed": st.column_config.NumberColumn("Checks passed", format="%d"),
            "checks_failed": st.column_config.NumberColumn("Checks failed", format="%d"),
            "run_at": st.column_config.TextColumn("Run at"),
        },
    )
    run_id = query_choice("run", shown["run_id"].tolist(), "Run detail")
    if run_id:
        row = board[board["run_id"] == run_id].iloc[0]
        st.markdown(
            f"**{row['name']}** ({row['kind']}, {row['start']} to {row['end']})  \n"
            f"Commit `{row['git_commit']}` · config `{str(row['config_hash'])[:12]}` · "
            f"data `{str(row['data_hash'])[:12]}`  \n"
            f"Report: `{row['report_path']}` · reproduce with `wf reproduce {run_id}`"
        )


def models() -> None:
    header("Models", "Saved model versions with their walk-forward evaluation (1x costs).")
    p = paths()
    df = dd.model_summaries(p)
    if df.empty:
        st.info("No saved models yet.")
        return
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
        "Daily reviews, the trading journal, the research journal index, the ideas backlog and entries.",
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
    st.markdown(path.read_text(encoding="utf-8"))


def champions() -> None:
    header(
        "Champion & challengers",
        "Promotion gates (SPEC §8.3), judged by the same code as the 16:30 job: "
        "what each challenger still needs.",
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
            intraday = standing.kinds[v.name] == "model shadow"
            weeks_needed = cfg.min_weeks_intraday if intraday else cfg.min_weeks_swing
            rows.append(
                {
                    "challenger": v.name,
                    "kind": standing.kinds[v.name],
                    "status": "✅ PASS" if v.ok else "⏳ not yet",
                    "weeks": min(m.get("sessions", 0.0) / 5 / weeks_needed, 1.0),
                    "trades": min(m.get("trades", 0.0) / cfg.min_trades, 1.0) if cfg.min_trades else 1.0,
                    "forward_sharpe": m.get("forward_sharpe") if m.get("sessions", 0.0) > 1 else None,
                    "beat_confidence": min(m.get("p_pnl", 0.0), m.get("p_sharpe", 0.0)),
                    "backtest_range": f"[{dd.number(m.get('band_low'))}, {dd.number(m.get('band_high'))}]",
                    "still_needs": "; ".join(v.reasons) or "nothing",
                }
            )
        table(
            pd.DataFrame(rows),
            "challengers",
            column_config={
                "weeks": st.column_config.ProgressColumn("Weeks", format="percent", min_value=0, max_value=1),
                "trades": st.column_config.ProgressColumn(
                    f"Trades (of {cfg.min_trades})", format="percent", min_value=0, max_value=1
                ),
                "forward_sharpe": st.column_config.NumberColumn("Forward Sharpe", format="%.2f"),
                "beat_confidence": st.column_config.NumberColumn(
                    f"Beats champion (needs {cfg.confidence:.0%})", format="percent"
                ),
            },
        )
        st.caption(
            "A challenger passes when it has the weeks and trades, beats the champion with the required "
            "bootstrap confidence, and its forward Sharpe sits inside its own backtest's range."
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
    header("Costs", "What trading costs us, from our own paper fills; the cost model's calibration status.")
    sys_, p, names = system(), paths(), sleeve_names()
    cc = sys_.cost_calibration
    fills = dd.fills(p)
    marketable = int(fills["marketable"].astype(bool).sum()) if len(fills) else 0
    calibrated = len(sys_.costs.half_spread_by_symbol)
    c1, c2, c3 = st.columns(3)
    c1.metric(
        "Marketable fills", f"{marketable:,} of {cc.min_fills:,}", help="A calibration fit needs this many."
    )
    c2.metric("Calibrated symbols", f"{calibrated:,}")
    c3.metric(
        "Default cost", f"{sys_.costs.half_spread_bps:g} bps per side", help="Used where not calibrated."
    )
    share = min(marketable / cc.min_fills, 1.0)
    st.progress(share, text=f"Calibration: {share:.0%} of the fills a fit needs")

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
        st.caption("Marketable limit and market orders only (opening-auction orders and stops are left out).")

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
            st.markdown(reports[0].read_text(encoding="utf-8"))


PAGES: dict[str, tuple[str, Callable[[], None], str]] = {
    "overview": ("Overview", overview, "📊"),
    "trading": ("Trading", trading, "💱"),
    "costs": ("Costs", costs, "🧾"),
    "champions": ("Champion & challengers", champions, "🏆"),
    "leaderboard": ("Leaderboard", leaderboard, "🏁"),
    "models": ("Models", models, "🧠"),
    "agent": ("Research agent", agent, "🤖"),
    "journal": ("Journal & reviews", journal, "📓"),
}
SECTIONS = {
    "Trading": ["overview", "trading", "costs"],
    "Research": ["champions", "leaderboard", "models", "agent"],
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
    st.sidebar.caption("Read-only. Times are US/Eastern (ET).")
    nav.run()


if __name__ == "__main__":
    main()
