"""The dashboard's visual system (SPEC §11.1): one palette, fixed colors per series, Plotly figures.

Colors are the validated default categorical palette (dataviz reference: adjacent pairs pass the
colour-vision-deficiency and normal-vision separation checks in both modes), each with a light-surface
and a dark-surface step. A series keeps its color whatever is filtered: sleeves take slots in the order
`system.yaml` lists them, and the benchmark (SPY) is neutral gray and dashed, so it never looks like one
of ours. Gain and loss always come with a sign or an arrow (see `dashboard_data.signed_money`), never
color alone.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd
import plotly.graph_objects as go

# slot: (light, dark)
CATEGORICAL = [
    ("#257de0", "#338ced"),  # blue
    ("#f47230", "#e76624"),  # orange
    ("#00b894", "#00a888"),  # aqua
    ("#f2a600", "#d28e05"),  # yellow
    ("#ee7fac", "#e24d8b"),  # magenta
    ("#008a17", "#0aac23"),  # green
    ("#6a4ce2", "#9887ef"),  # violet
    ("#ec4647", "#eb6263"),  # red
]
OTHER = ("#8a8a8a", "#8a8a8a")
BENCHMARK = ("#666666", "#9c9c9c")  # SPY: secondary ink, dashed


@dataclass(frozen=True)
class Theme:
    dark: bool = False

    @property
    def surface(self) -> str:
        return "#191919" if self.dark else "#ffffff"

    @property
    def ink(self) -> str:
        return "#efefef" if self.dark else "#191919"

    @property
    def ink2(self) -> str:
        return "#9c9c9c" if self.dark else "#666666"

    @property
    def grid(self) -> str:
        return "#303030" if self.dark else "#e7e7e7"

    @property
    def axis(self) -> str:
        return "#474747" if self.dark else "#c2c2c2"

    @property
    def gain(self) -> str:
        return "#53c556" if self.dark else "#006c10"

    @property
    def loss(self) -> str:
        return "#eb6263" if self.dark else "#dc3c3d"

    def pick(self, pair: tuple[str, str]) -> str:
        return pair[1] if self.dark else pair[0]


def series_colors(names: list[str], theme: Theme) -> dict[str, str]:
    """A fixed color per entity, by its position in the configured list (never by rank)."""
    out = {
        n: theme.pick(CATEGORICAL[i]) if i < len(CATEGORICAL) else theme.pick(OTHER)
        for i, n in enumerate(names)
    }
    out["SPY"] = theme.pick(BENCHMARK)
    return out


def _layout(fig: go.Figure, title: str, y_title: str, theme: Theme, x_title: str = "") -> go.Figure:
    fig.update_layout(
        title={"text": title, "x": 0, "xanchor": "left", "font": {"size": 15, "color": theme.ink}},
        font={"family": 'system-ui, -apple-system, "Segoe UI", sans-serif', "color": theme.ink2, "size": 12},
        paper_bgcolor=theme.surface,
        plot_bgcolor=theme.surface,
        margin={"l": 56, "r": 24, "t": 48, "b": 40},
        hovermode="x unified",
        hoverlabel={"bgcolor": theme.surface, "font": {"color": theme.ink}},
        # below the plot: above it, a long title and the legend overlap on a phone
        legend={"orientation": "h", "yanchor": "top", "y": -0.33, "xanchor": "left", "x": 0},
        height=380,
    )
    axis = {"gridcolor": theme.grid, "linecolor": theme.axis, "zerolinecolor": theme.axis, "showline": True}
    fig.update_xaxes(title_text=x_title, **axis)
    fig.update_yaxes(title_text=y_title, **axis)
    return fig


def equity_chart(curves: pd.DataFrame, spy: pd.Series, order: list[str], theme: Theme) -> go.Figure:
    """Each sleeve's equity and SPY, indexed to 100 at each sleeve's first session (one axis, one unit)."""
    colors = series_colors(order, theme)
    fig = go.Figure()
    for name in order:
        mine = curves[curves["sleeve"] == name]
        if mine.empty:
            continue
        idx = mine["equity"] / float(mine["equity"].iloc[0]) * 100
        fig.add_trace(
            go.Scatter(
                x=pd.to_datetime(mine["session"]), y=idx, name=name, mode="lines+markers",
                line={"color": colors[name], "width": 2}, marker={"size": 8},
                customdata=mine["equity"],
                hovertemplate="%{y:.2f} (equity $%{customdata:,.0f})<extra>" + name + "</extra>",
            )
        )  # fmt: skip
    if len(spy) > 0:
        fig.add_trace(
            go.Scatter(
                x=pd.to_datetime(pd.Index(spy.index)), y=spy / float(spy.iloc[0]) * 100, name="SPY",
                mode="lines+markers", line={"color": colors["SPY"], "width": 2, "dash": "dash"},
                marker={"size": 8}, hovertemplate="%{y:.2f}<extra>SPY</extra>",
            )
        )  # fmt: skip
    fig = _layout(fig, "Paper equity vs SPY (indexed: first session = 100)", "Index", theme, "Session")
    fig.update_xaxes(tickformat="%b %d", dtick=86_400_000)  # one tick per day: sessions, not hours
    return fig


def gap_chart(track: pd.DataFrame, name: str, theme: Theme) -> go.Figure:
    """Paper minus simulated equity per session, in dollars."""
    fig = go.Figure()
    if len(track):
        gaps = track["gap"].astype(float)
        fig.add_trace(
            go.Bar(
                x=pd.to_datetime(track["session"]), y=gaps,
                marker={"color": [theme.gain if g >= 0 else theme.loss for g in gaps], "cornerradius": 4},
                hovertemplate="%{y:$,.0f}<extra>paper - simulated</extra>",
            )
        )  # fmt: skip
    fig = _layout(fig, f"{name}: paper minus simulated equity", "Gap (USD)", theme, "Session")
    fig.update_xaxes(tickformat="%b %d", dtick=86_400_000)
    return fig


def _eastern(at: pd.Series) -> pd.Series:
    """UTC timestamps as naive US/Eastern wall-clock times (plotly drops the zone and would show UTC)."""
    return pd.to_datetime(at, utc=True).dt.tz_convert("America/New_York").dt.tz_localize(None)


def slippage_chart(
    fills: pd.DataFrame, order: list[str], theme: Theme, *, overnight: bool = False
) -> go.Figure:
    """Fill against reference price (bps), by sleeve, over time (US/Eastern wall clock, as the tables).

    `overnight` picks the labels for fills decided the day before: their difference holds the market's
    overnight move, so it isn't called slippage or a cost. Pass each kind on its own."""
    colors = series_colors(order, theme)
    fig = go.Figure()
    for name in order:
        mine = fills[fills["sleeve"] == name]
        if mine.empty:
            continue
        fig.add_trace(
            go.Scatter(
                x=_eastern(mine["at"]), y=mine["slippage_bps"], name=name, mode="markers",
                marker={"color": colors[name], "size": 8, "line": {"color": theme.surface, "width": 2}},
                customdata=mine[["symbol", "side"]],
                hovertemplate="%{customdata[1]} %{customdata[0]}: %{y:+.1f} bps<extra>" + name + "</extra>",
            )
        )  # fmt: skip
    if overnight:
        title, y_title = "Difference from the last close, includes the overnight move", "Difference (bps)"
    else:
        title, y_title = "Fill slippage vs reference price (+ = cost)", "Slippage (bps)"
    fig = _layout(fig, title, y_title, theme, "Fill time (ET)")
    fig.update_layout(hovermode="closest")
    return fig


def spend_chart(runs: pd.DataFrame, theme: Theme) -> go.Figure:
    """Research agent spend per month (USD)."""
    fig = go.Figure()
    if len(runs) and "cost_usd" in runs:
        month = pd.to_datetime(runs["started_at"], utc=True, format="ISO8601").dt.strftime("%Y-%m")
        spend = runs.groupby(month)["cost_usd"].sum()
        fig.add_trace(
            go.Bar(
                x=spend.index, y=spend.to_numpy(),
                marker={"color": theme.pick(CATEGORICAL[0]), "cornerradius": 4},
                hovertemplate="%{x}: %{y:$,.2f}<extra></extra>",
            )
        )  # fmt: skip
    fig = _layout(fig, "Research agent spend per month", "Spend (USD)", theme, "Month")
    fig.update_layout(hovermode="closest", bargap=0.6)
    fig.update_xaxes(type="category")  # "2026-12" is a month label, not a timestamp
    return fig


def forward_chart(forward: pd.DataFrame, order: list[str], theme: Theme) -> go.Figure:
    """Champion and challengers' forward records, compounded: the growth of 100 since each one started."""
    colors = series_colors(order, theme)
    fig = go.Figure()
    for name in order:
        mine = forward[forward["name"] == name].sort_values("session")
        if mine.empty:
            continue
        idx = (1 + mine["ret"]).cumprod() * 100
        fig.add_trace(
            go.Scatter(
                x=pd.to_datetime(mine["session"]), y=idx, name=name, mode="lines+markers",
                line={"color": colors[name], "width": 2}, marker={"size": 8},
                customdata=mine["ret"] * 100,
                hovertemplate="%{y:.2f} (day %{customdata:+.2f}%)<extra>" + name + "</extra>",
            )
        )  # fmt: skip
    fig = _layout(fig, "Forward record (growth of 100 since the start)", "Index", theme, "Session")
    fig.update_xaxes(tickformat="%b %d", dtick=86_400_000)
    return fig


def bucket_chart(df: pd.DataFrame, order: list[str], theme: Theme, title: str, x_title: str) -> go.Figure:
    """Mean slippage per bucket (bps per side, + = cost), one bar group per sleeve; hover shows fills."""
    colors = series_colors(order, theme)
    fig = go.Figure()
    buckets = list(dict.fromkeys(df.sort_values("order")["bucket"])) if len(df) else []
    for name in order:
        mine = df[df["sleeve"] == name]
        if mine.empty:
            continue
        fig.add_trace(
            go.Bar(
                x=mine["bucket"], y=mine["mean_bps"], name=name, customdata=mine["fills"],
                marker={
                    "color": colors[name], "cornerradius": 4, "line": {"color": theme.surface, "width": 2},
                },
                hovertemplate="%{x}: %{y:+.1f} bps over %{customdata} fills<extra>" + name + "</extra>",
            )
        )  # fmt: skip
    fig = _layout(fig, title, "Mean slippage (bps per side)", theme, x_title)
    fig.update_layout(hovermode="closest", barmode="group", bargap=0.3)
    fig.update_xaxes(type="category", categoryorder="array", categoryarray=buckets)
    return fig


def gap_pct_chart(gaps: pd.DataFrame, order: list[str], theme: Theme) -> go.Figure:
    """Paper minus simulated equity, % of simulated, per sleeve over time."""
    colors = series_colors(order, theme)
    fig = go.Figure()
    for name in order:
        mine = gaps[gaps["sleeve"] == name]
        if mine.empty:
            continue
        fig.add_trace(
            go.Scatter(
                x=pd.to_datetime(mine["session"]), y=mine["gap_pct"] * 100, name=name, mode="lines+markers",
                line={"color": colors[name], "width": 2}, marker={"size": 8},
                hovertemplate="%{y:+.2f}%<extra>" + name + "</extra>",
            )
        )  # fmt: skip
    fig = _layout(
        fig, "Paper vs simulated equity (paper above simulated = positive)", "Gap (%)", theme, "Session"
    )
    fig.update_xaxes(tickformat="%b %d", dtick=86_400_000)
    return fig
