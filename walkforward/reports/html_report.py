"""Self-contained HTML report per run (SPEC §15), built with Plotly.

One file, no network needed to open it (plotly.js is inlined). Sections: verdict (robustness
checks), headline metrics vs the benchmark and the champion, equity, drawdown, monthly returns
heatmap, daily P&L, P&L by horizon and by hour of entry, robustness details, parameter
sensitivity, walk-forward windows, the overnight/intraday split (overnight strategy), trades,
and provenance. Every number comes from the run's fills and equity curve.

Colors follow a validated categorical order: strategy = blue, benchmark = orange,
champion = aqua; P&L heatmaps use a blue/red diverging scale around a gray zero.
Check verdicts always carry a text label, never color alone.
"""

from __future__ import annotations

import html
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.offline import get_plotlyjs

from walkforward.research.metrics import monthly_returns, pnl_by_hour

STRATEGY, BENCHMARK, CHAMPION = "#257de0", "#f47230", "#00b894"
TEXT, MUTED, GRID, SURFACE = "#191919", "#666666", "#e6e6e6", "#ffffff"
DIVERGING = [[0.0, "#ec4647"], [0.5, "#efefef"], [1.0, "#257de0"]]
STATUS = {True: ("#0aac23", "✓", "Pass"), False: ("#dc3c3d", "✗", "Fail"), None: ("#9c9c9c", "\u2013", "n/a")}
MAX_TRADES_SHOWN = 500
DASH = "\u2013"  # shown for missing / not-applicable values
FORMATS = {"pct": ".1%", "spct": "+.1%", "int": ",.0f", "ratio": ".2f", "prob": ".3f"}

CSS = """
:root { color-scheme: light; }
* { box-sizing: border-box; }
body { margin: 0; background: #f6f7f9; color: #191919;
  font: 14px/1.5 -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; }
header { background: #fff; border-bottom: 1px solid #e3e5e8; padding: 20px 32px; }
header h1 { margin: 0 0 4px; font-size: 22px; font-weight: 600; }
header .sub { color: #666; }
nav { position: sticky; top: 0; z-index: 5; background: #fff; border-bottom: 1px solid #e3e5e8;
  padding: 8px 32px; display: flex; gap: 18px; flex-wrap: wrap; font-size: 13px; }
nav a { color: #1b64be; text-decoration: none; } nav a:hover { text-decoration: underline; }
main { max-width: 1240px; margin: 0 auto; padding: 24px 32px 64px; }
section { background: #fff; border: 1px solid #e3e5e8; border-radius: 8px; padding: 20px 24px; margin: 0 0 20px; }
section h2 { margin: 0 0 4px; font-size: 17px; font-weight: 600; }
section .hint { color: #666; margin: 0 0 12px; font-size: 13px; }
.grid2 { display: grid; grid-template-columns: 1fr 1fr; gap: 20px; }
@media (max-width: 900px) { .grid2 { grid-template-columns: 1fr; } }
.tiles { display: grid; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr)); gap: 12px; }
.tile { border: 1px solid #e3e5e8; border-radius: 6px; padding: 10px 12px; }
.tile .name { font-weight: 600; font-size: 13px; }
.tile .verdict { font-size: 13px; font-weight: 600; }
.tile .val { color: #666; font-size: 12px; }
.kpis { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 12px; margin-bottom: 4px; }
.kpi { padding: 4px 0; } .kpi .label { color: #666; font-size: 12px; } .kpi .value { font-size: 22px; font-weight: 600; }
.kpi .vs { color: #666; font-size: 12px; }
table { border-collapse: collapse; width: 100%; font-size: 13px; font-variant-numeric: tabular-nums; }
th, td { padding: 6px 10px; border-bottom: 1px solid #eef0f2; text-align: right; white-space: nowrap; }
th { color: #666; font-weight: 600; background: #fafbfc; position: sticky; top: 0; }
th:first-child, td:first-child { text-align: left; }
.scroll { max-height: 520px; overflow: auto; border: 1px solid #eef0f2; border-radius: 6px; }
.notes li { color: #444; } code { font-size: 12px; background: #f3f4f6; padding: 1px 4px; border-radius: 3px; }
.swatch { display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin-right: 6px; vertical-align: middle; }
"""


@dataclass
class ReportData:
    """Everything the report shows (built by `walkforward.research.runner`)."""

    run_id: str
    kind: str
    name: str
    strategy: str
    description: str
    benchmark: str
    provenance: Mapping[str, str]
    params: Mapping[str, Any]
    metrics: Mapping[str, Any]
    benchmark_metrics: Mapping[str, Any]
    champion_metrics: Mapping[str, Any] | None
    checks: Sequence[Mapping[str, Any]]
    dsr: Mapping[str, Any]
    daily: pd.DataFrame  # session x [strategy, benchmark, champion?] equity
    trades: pd.DataFrame
    bootstrap: Mapping[str, Any] | None = None
    random_entry: Mapping[str, Any] | None = None
    monthly_pnl: pd.Series | None = None
    sweep: pd.DataFrame | None = None
    sweep_keys: Sequence[str] = ()
    plateau: Mapping[str, Any] | None = None
    windows: pd.DataFrame | None = None
    overnight: pd.DataFrame | None = None
    stress: Mapping[str, Any] | None = None
    delayed: Mapping[str, Any] | None = None
    cost_multiplier: float = 2.0
    delay_bars: int = 1
    notes: Sequence[str] = field(default_factory=list)


# ---------------------------------------------------------------- formatting
def _num(value: Any) -> float | None:
    if value is None:
        return None
    try:
        x = float(value)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def fmt(value: Any, kind: str = "num") -> str:
    """Format a number for display: pct, signed pct, money, int, ratio (2 dp) or num."""
    if isinstance(value, str):
        return html.escape(value)
    x = _num(value)
    if x is None:
        if isinstance(value, float) and math.isinf(value):
            return "∞" if value > 0 else "-∞"
        return DASH
    if kind == "money":
        return f"-${abs(x):,.0f}" if x < 0 else f"${x:,.0f}"
    return format(x, FORMATS.get(kind, ",.4g"))


METRIC_ROWS: list[tuple[str, str, str]] = [
    ("Total return", "total_return", "spct"),
    ("CAGR", "cagr", "spct"),
    ("Volatility (annual)", "volatility", "pct"),
    ("Sharpe", "sharpe", "ratio"),
    ("Sortino", "sortino", "ratio"),
    ("Max drawdown", "max_drawdown", "pct"),
    ("Max drawdown duration (sessions)", "max_drawdown_sessions", "int"),
    ("Calmar", "calmar", "ratio"),
    ("Net P&L", "net_pnl", "money"),
    ("Total costs paid", "total_costs", "money"),
    ("Dividends (net)", "dividends", "money"),
    ("Trades", "trades", "int"),
    ("Trades per day", "trades_per_day", "ratio"),
    ("Win rate", "win_rate", "pct"),
    ("Average win", "avg_win", "money"),
    ("Average loss", "avg_loss", "money"),
    ("Profit factor", "profit_factor", "ratio"),
    ("Average holding (hours)", "avg_holding_hours", "ratio"),
    ("Average holding (sessions)", "avg_holding_sessions", "ratio"),
    ("Turnover (x equity / year)", "turnover", "ratio"),
    ("Exposure (avg gross / equity)", "exposure", "pct"),
    ("Time in market", "time_in_market", "pct"),
    ("P&L intraday trades", "pnl_intraday", "money"),
    ("P&L overnight trades", "pnl_overnight", "money"),
    ("P&L swing trades", "pnl_swing", "money"),
    ("Engine-forced exits", "forced_exits", "int"),
    ("Skew (daily)", "skew", "ratio"),
    ("Kurtosis (daily, normal = 3)", "kurtosis", "ratio"),
    ("Sessions", "sessions", "int"),
]


def _table(frame: pd.DataFrame, formats: Mapping[str, str] | None = None) -> str:
    formats = formats or {}
    head = "".join(f"<th>{html.escape(str(c))}</th>" for c in frame.columns)
    body = []
    for row in frame.itertuples(index=False):
        cells = "".join(
            f"<td>{fmt(v, formats.get(str(c), 'num'))}</td>" for c, v in zip(frame.columns, row, strict=True)
        )
        body.append(f"<tr>{cells}</tr>")
    return f"<table><thead><tr>{head}</tr></thead><tbody>{''.join(body)}</tbody></table>"


def _fig_html(fig: go.Figure, height: int = 360) -> str:
    fig.update_layout(
        height=height,
        margin={"l": 56, "r": 24, "t": 16, "b": 40},
        paper_bgcolor=SURFACE,
        plot_bgcolor=SURFACE,
        font={
            "family": "-apple-system, Segoe UI, Roboto, Helvetica, Arial, sans-serif",
            "size": 12,
            "color": TEXT,
        },
        legend={"orientation": "h", "y": 1.08, "x": 0, "font": {"color": TEXT}},
        hovermode="x unified",
    )
    fig.update_xaxes(showgrid=False, linecolor=GRID, tickfont={"color": MUTED})
    fig.update_yaxes(gridcolor=GRID, zerolinecolor="#c8c8c8", tickfont={"color": MUTED})
    out: str = fig.to_html(
        full_html=False, include_plotlyjs=False, config={"displaylogo": False, "responsive": True}
    )
    return out


def _section(anchor: str, title: str, body: str, hint: str = "") -> str:
    hint_html = f'<p class="hint">{hint}</p>' if hint else ""
    return f'<section id="{anchor}"><h2>{html.escape(title)}</h2>{hint_html}{body}</section>'


def _series_lines(daily: pd.DataFrame, benchmark: str, transform: Any = None) -> go.Figure:
    fig = go.Figure()
    x = [str(d) for d in daily.index]
    names = {"strategy": "Strategy", "benchmark": f"Buy & hold {benchmark}", "champion": "Champion"}
    colors = {"strategy": STRATEGY, "benchmark": BENCHMARK, "champion": CHAMPION}
    for col in ("benchmark", "champion", "strategy"):  # strategy drawn last, on top
        if col not in daily:
            continue
        y = daily[col] if transform is None else transform(daily[col])
        fig.add_trace(
            go.Scatter(x=x, y=y, name=names[col], mode="lines", line={"color": colors[col], "width": 2})
        )
    return fig


# ---------------------------------------------------------------- sections
def _verdict(d: ReportData) -> str:
    tiles = []
    for c in d.checks:
        color, icon, word = STATUS[c.get("passed")]
        value, threshold = c.get("value"), c.get("threshold")
        nums = f"{fmt(value, 'ratio')} vs {fmt(threshold, 'ratio')}" if value is not None else "\u2013"
        tiles.append(
            f'<div class="tile" title="{html.escape(str(c.get("detail", "")))}">'
            f'<div class="name">{html.escape(str(c["name"]).replace("_", " ").capitalize())}</div>'
            f'<div class="verdict" style="color:{color}">{icon} {word}</div>'
            f'<div class="val">{nums}</div><div class="val">{html.escape(str(c.get("detail", "")))}</div></div>'
        )
    passed = sum(1 for c in d.checks if c.get("passed") is True)
    failed = sum(1 for c in d.checks if c.get("passed") is False)
    m, b = d.metrics, d.benchmark_metrics
    kpis = [
        (
            "Total return",
            fmt(m.get("total_return"), "spct"),
            f"{d.benchmark} {fmt(b.get('total_return'), 'spct')}",
        ),
        ("Sharpe", fmt(m.get("sharpe"), "ratio"), f"{d.benchmark} {fmt(b.get('sharpe'), 'ratio')}"),
        (
            "Max drawdown",
            fmt(m.get("max_drawdown"), "pct"),
            f"{d.benchmark} {fmt(b.get('max_drawdown'), 'pct')}",
        ),
        (
            "Deflated Sharpe",
            fmt(d.dsr.get("probability"), "prob"),
            f"information, not a check; {d.dsr.get('trials')} trials logged",
        ),
        ("Trades", fmt(m.get("trades"), "int"), f"{fmt(m.get('trades_per_day'), 'ratio')} per day"),
        ("Costs paid", fmt(m.get("total_costs"), "money"), f"net P&L {fmt(m.get('net_pnl'), 'money')}"),
    ]
    kpi_html = "".join(
        f'<div class="kpi"><div class="label">{k}</div><div class="value">{v}</div><div class="vs">{vs}</div></div>'
        for k, v, vs in kpis
    )
    hint = f"{passed} passed, {failed} failed, {len(d.checks) - passed - failed} not applicable. Hover a tile for details."
    return _section(
        "verdict",
        "Verdict",
        f'<div class="kpis">{kpi_html}</div><div class="tiles">{"".join(tiles)}</div>',
        hint,
    )


def _metrics(d: ReportData) -> str:
    cols = [("Strategy", d.metrics), (f"Buy & hold {d.benchmark}", d.benchmark_metrics)]
    if d.champion_metrics:
        cols.append(("Champion", d.champion_metrics))
    head = "<th>Metric</th>" + "".join(f"<th>{html.escape(n)}</th>" for n, _ in cols)
    rows = "".join(
        f"<tr><td>{label}</td>" + "".join(f"<td>{fmt(m.get(key), kind)}</td>" for _, m in cols) + "</tr>"
        for label, key, kind in METRIC_ROWS
    )
    hint = (
        f"Same sessions for every column ({d.metrics.get('start')} to {d.metrics.get('end')}), costs on. "
        "Returns are daily (session close); Sharpe and Sortino annualized with 252 sessions, risk-free 0; "
        "max drawdown uses every bar. Trade statistics are net of slippage and commissions."
    )
    return _section(
        "metrics", "Metrics", f"<table><thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table>", hint
    )


def _equity(d: ReportData) -> str:
    eq = _fig_html(_series_lines(d.daily, d.benchmark))
    dd_fig = _series_lines(d.daily, d.benchmark, lambda s: s / s.cummax() - 1)
    dd_fig.update_yaxes(tickformat=".0%")
    dd = _fig_html(dd_fig, 260)
    hint = (
        "Equity at each session's close, starting from the same cash. Below: distance from the running high."
    )
    return _section("equity", "Equity and drawdown", eq + dd, hint)


def _monthly(d: ReportData) -> str:
    start = float(d.metrics.get("starting_equity") or 0) or float(d.daily["strategy"].iloc[0])
    table = monthly_returns(d.daily["strategy"], start)
    if table.empty:
        return ""
    z = table.to_numpy(dtype=float)
    limit = float(np.nanmax(np.abs(z))) if np.isfinite(z).any() else 0.01
    text = [[("" if not math.isfinite(v) else f"{v:+.1%}") for v in row] for row in z]
    months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    fig = go.Figure(
        go.Heatmap(
            z=z,
            x=months,
            y=[str(y) for y in table.index],
            text=text,
            texttemplate="%{text}",
            colorscale=DIVERGING,
            zmin=-limit,
            zmax=limit,
            xgap=2,
            ygap=2,
            colorbar={"tickformat": ".0%", "thickness": 10},
            hovertemplate="%{y} %{x}: %{text}<extra></extra>",
        )
    )
    fig.update_yaxes(autorange="reversed", type="category")
    fig.update_layout(hovermode="closest")
    daily_pnl = d.daily["strategy"].diff()
    if len(daily_pnl):
        daily_pnl.iloc[0] = d.daily["strategy"].iloc[0] - start
    bars = go.Figure(
        go.Bar(
            x=[str(i) for i in daily_pnl.index],
            y=daily_pnl.to_numpy(),
            marker={"color": np.where(daily_pnl.to_numpy() >= 0, STRATEGY, "#ec4647")},
            name="Daily P&L",
            hovertemplate="%{x}: $%{y:,.0f}<extra></extra>",
        )
    )
    bars.update_layout(showlegend=False)
    hint = "Strategy return per calendar month (blue up, red down), then P&L per session in dollars."
    return _section(
        "monthly",
        "Monthly returns and daily P&L",
        _fig_html(fig, 60 + 26 * len(table)) + _fig_html(bars, 240),
        hint,
    )


def _breakdown(d: ReportData) -> str:
    if d.trades.empty:
        return _section("breakdown", "P&L breakdown", "<p>No closed trades.</p>")
    by_h = d.trades.groupby("horizon")["pnl"].sum().reindex(["intraday", "overnight", "swing"]).fillna(0.0)
    fig_h = go.Figure(
        go.Bar(
            x=list(by_h.index),
            y=by_h.to_numpy(),
            marker={"color": STRATEGY},
            hovertemplate="%{x}: $%{y:,.0f}<extra></extra>",
        )
    )
    by_hour = pnl_by_hour(d.trades)
    fig_t = go.Figure(
        go.Bar(
            x=[f"{h:02d}:00" for h in by_hour.index],
            y=by_hour.to_numpy(),
            marker={"color": STRATEGY},
            hovertemplate="%{x}: $%{y:,.0f}<extra></extra>",
        )
    )
    for f in (fig_h, fig_t):
        f.update_layout(showlegend=False, hovermode="closest")
    body = (
        f'<div class="grid2"><div><p class="hint">By holding horizon (net, $)</p>{_fig_html(fig_h, 260)}</div>'
        f'<div><p class="hint">By hour of entry, New York time (net, $)</p>{_fig_html(fig_t, 260)}</div></div>'
    )
    return _section("breakdown", "P&L breakdown", body)


def _robustness(d: ReportData) -> str:
    parts = []
    dsr = d.dsr
    parts.append(
        "<h3>Deflated Sharpe</h3><p>Daily Sharpe "
        f"{fmt(dsr.get('sharpe'), 'prob')} over {fmt(dsr.get('observations'), 'int')} sessions vs a luck threshold of "
        f"{fmt(dsr.get('threshold'), 'prob')} for {fmt(dsr.get('trials'), 'int')} trials (variance of trial Sharpes "
        f"{fmt(dsr.get('trial_variance'), 'num')}): probability the true Sharpe beats luck = "
        f"<b>{fmt(dsr.get('probability'), 'prob')}</b>. Information only: a study passes or fails by its one "
        "named main test (SPEC §7.2).</p>"
    )
    if d.bootstrap:
        b = d.bootstrap
        parts.append(
            f"<h3>Block bootstrap</h3><p>{fmt(b['samples'], 'int')} resamples of daily returns in {b['block']}-day blocks. "
            f"Sharpe {fmt(b['sharpe_low'], 'ratio')} to {fmt(b['sharpe_high'], 'ratio')} "
            f"(median {fmt(b['sharpe_median'], 'ratio')}), P(Sharpe &gt; 0) = {fmt(b['prob_sharpe_positive'], 'pct')}; "
            f"max drawdown {fmt(b['drawdown_low'], 'pct')} to {fmt(b['drawdown_high'], 'pct')}.</p>"
        )
    if d.random_entry:
        r = d.random_entry
        parts.append(
            f"<h3>Random entries</h3><p>{fmt(r['trades'], 'int')} trades replaced by random entries with the same symbol, "
            f"size and holding time, {fmt(r['samples'], 'int')} times. Strategy {fmt(r['actual'], 'money')} vs random "
            f"median {fmt(r['median'], 'money')} and threshold {fmt(r['threshold'], 'money')}; the strategy beat "
            f"{fmt(r['percentile_rank'], 'pct')} of random runs. Skipped trades: {fmt(r['skipped'], 'int')}.</p>"
        )
    if d.stress or d.delayed:
        rows = []
        for name, m in (
            (f"Costs x{d.cost_multiplier:g}", d.stress),
            (f"Delay {d.delay_bars} bar(s)", d.delayed),
        ):
            if m:
                rows.append(
                    {
                        "Rerun": name,
                        "total_return": m.get("total_return"),
                        "sharpe": m.get("sharpe"),
                        "max_drawdown": m.get("max_drawdown"),
                        "net_pnl": m.get("net_pnl"),
                    }
                )
        parts.append(
            "<h3>Reruns</h3>"
            + _table(
                pd.DataFrame(rows),
                {"total_return": "spct", "sharpe": "ratio", "max_drawdown": "pct", "net_pnl": "money"},
            )
        )
    return _section("robustness", "Robustness details", "".join(parts))


def _sweep(d: ReportData) -> str:
    if d.sweep is None or d.sweep.empty:
        return ""
    keys = list(d.sweep_keys)
    body = ""
    if len(keys) == 2:
        pivot = d.sweep.pivot_table(index=keys[0], columns=keys[1], values="sharpe")
        z = pivot.to_numpy(dtype=float)
        limit = float(np.nanmax(np.abs(z))) if np.isfinite(z).any() else 1.0
        fig = go.Figure(
            go.Heatmap(
                z=z,
                x=[str(c) for c in pivot.columns],
                y=[str(i) for i in pivot.index],
                text=[[f"{v:.2f}" if math.isfinite(v) else "" for v in row] for row in z],
                texttemplate="%{text}",
                colorscale=DIVERGING,
                zmin=-limit,
                zmax=limit,
                xgap=2,
                ygap=2,
                hovertemplate=f"{keys[0]}=%{{y}}, {keys[1]}=%{{x}}: Sharpe %{{text}}<extra></extra>",
            )
        )
        fig.update_xaxes(title=keys[1], type="category")
        fig.update_yaxes(title=keys[0], type="category")
        fig.update_layout(hovermode="closest")
        body += _fig_html(fig, 120 + 40 * len(pivot))
    elif len(keys) == 1:
        fig = go.Figure(
            go.Scatter(
                x=[str(v) for v in d.sweep[keys[0]]],
                y=d.sweep["sharpe"],
                mode="lines+markers",
                line={"color": STRATEGY, "width": 2},
                marker={"size": 8},
            )
        )
        fig.update_xaxes(title=keys[0], type="category")
        fig.update_yaxes(title="Sharpe")
        body += _fig_html(fig, 260)
    body += _table(
        d.sweep, {"sharpe": "ratio", "total_return": "spct", "max_drawdown": "pct", "trades": "int"}
    )
    hint = "Sharpe for every grid point over the full period. Look for a broad plateau, not a sharp peak."
    if d.plateau:
        hint += f" Best point's neighbours keep {fmt(d.plateau.get('ratio'), 'pct')} of its Sharpe."
    return _section("sweep", "Parameter sensitivity", body, hint)


def _windows(d: ReportData) -> str:
    if d.windows is None or d.windows.empty:
        return ""
    formats = {"train_sharpe": "ratio", "test_sharpe": "ratio", "test_return": "spct", "test_trades": "int"}
    hint = "Parameters chosen on each training window, then traded on the next (unseen) test window."
    return _section("windows", "Walk-forward windows", _table(d.windows, formats), hint)


def _overnight(d: ReportData) -> str:
    if d.overnight is None or d.overnight.empty:
        return ""
    fig = go.Figure()
    x = [str(t) for t in pd.DatetimeIndex(d.overnight.index).tz_convert("America/New_York").date]
    for col, color, name in (
        ("total", "#6a4ce2", "Close to close"),
        ("overnight", STRATEGY, "Overnight only (close to open)"),
        ("intraday", BENCHMARK, "Intraday only (open to close)"),
    ):
        fig.add_trace(
            go.Scatter(x=x, y=d.overnight[col], name=name, mode="lines", line={"color": color, "width": 2})
        )
    last = d.overnight.iloc[-1]
    hint = (
        f"Growth of $1 in {d.benchmark} (adjusted, no costs): overnight moves alone {last['overnight']:.2f}x, intraday "
        f"moves alone {last['intraday']:.2f}x, both {last['total']:.2f}x."
    )
    return _section("overnight", f"Where {d.benchmark}'s return comes from", _fig_html(fig), hint)


def _trades(d: ReportData) -> str:
    t = d.trades
    if t.empty:
        return _section("trades", "Trades", "<p>No closed trades.</p>")
    shown = t.tail(MAX_TRADES_SHOWN).iloc[::-1]
    cols = [
        "symbol",
        "side",
        "quantity",
        "entry_time",
        "exit_time",
        "entry_price",
        "exit_price",
        "pnl",
        "costs",
        "horizon",
        "exit_reason",
    ]
    view = shown[cols].copy()
    for c in ("entry_time", "exit_time"):
        view[c] = pd.DatetimeIndex(view[c]).tz_convert("America/New_York").strftime("%Y-%m-%d %H:%M")
    formats = {
        "quantity": "int",
        "entry_price": "ratio",
        "exit_price": "ratio",
        "pnl": "money",
        "costs": "money",
    }
    hint = f"{len(t):,} closed trades; newest {min(len(t), MAX_TRADES_SHOWN):,} shown. Full list in the run's artifacts (trades.parquet)."
    return _section("trades", "Trades", f'<div class="scroll">{_table(view, formats)}</div>', hint)


def _provenance(d: ReportData) -> str:
    rows = "".join(
        f"<tr><td>{html.escape(k)}</td><td><code>{html.escape(str(v))}</code></td></tr>"
        for k, v in d.provenance.items()
    )
    params = "".join(
        f"<tr><td>{html.escape(k)}</td><td><code>{html.escape(str(v))}</code></td></tr>"
        for k, v in d.params.items()
    )
    notes = "".join(f"<li>{html.escape(n)}</li>" for n in d.notes)
    body = (
        f'<div class="grid2"><div><table><tbody>{rows}</tbody></table></div>'
        f"<div><table><thead><tr><th>Parameter</th><th>Value</th></tr></thead><tbody>{params or '<tr><td>none</td><td></td></tr>'}</tbody></table>"
        f'<p class="hint">Feature importance: not applicable (rule-based strategy, no model).</p></div></div>'
    )
    if notes:
        body += f'<ul class="notes">{notes}</ul>'
    hint = f"Re-create this run exactly with <code>wf reproduce {html.escape(d.run_id)}</code>."
    return _section("provenance", "Provenance and parameters", body, hint)


def build_html(d: ReportData) -> str:
    """The full report as one HTML string."""
    sections = [
        _verdict(d),
        _metrics(d),
        _equity(d),
        _monthly(d),
        _breakdown(d),
        _robustness(d),
        _sweep(d),
        _windows(d),
        _overnight(d),
        _trades(d),
        _provenance(d),
    ]
    nav_items = [
        ("verdict", "Verdict"),
        ("metrics", "Metrics"),
        ("equity", "Equity"),
        ("monthly", "Monthly"),
        ("breakdown", "Breakdown"),
        ("robustness", "Robustness"),
        ("sweep", "Parameters"),
        ("windows", "Walk-forward"),
        ("overnight", "Overnight"),
        ("trades", "Trades"),
        ("provenance", "Provenance"),
    ]
    body = "".join(sections)
    nav = "".join(f'<a href="#{a}">{t}</a>' for a, t in nav_items if f'id="{a}"' in body)
    kind = "Walk-forward analysis" if d.kind == "walk_forward" else "Backtest"
    legend = (
        f'<span class="swatch" style="background:{STRATEGY}"></span>Strategy &nbsp; '
        f'<span class="swatch" style="background:{BENCHMARK}"></span>Buy &amp; hold {html.escape(d.benchmark)}'
        + (
            f' &nbsp; <span class="swatch" style="background:{CHAMPION}"></span>Champion'
            if d.champion_metrics
            else ""
        )
    )
    title = f"{d.name} · {kind}"
    return (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{html.escape(title)}</title><style>{CSS}</style>"
        f"<script>{get_plotlyjs()}</script></head><body>"
        f'<header><h1>{html.escape(title)}</h1><div class="sub">{html.escape(d.strategy)} · '
        f"{html.escape(str(d.metrics.get('start')))} to {html.escape(str(d.metrics.get('end')))} · run "
        f"<code>{html.escape(d.run_id)}</code></div>"
        + (f'<div class="sub">{html.escape(d.description)}</div>' if d.description else "")
        + f'<div class="sub">{legend}</div></header>'
        f"<nav>{nav}</nav><main>{body}</main></body></html>"
    )


def write_report(path: Path, data: ReportData) -> Path:
    """Write the report to `path` (folders created)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(build_html(data), encoding="utf-8")
    return path
