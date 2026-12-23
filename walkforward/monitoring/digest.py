"""The weekly digest (SPEC §9.2): the one document the research agent reads first.

Built by Python on Saturday mornings (a runner job, or `wf review weekly`), it summarizes in a few
thousand words what the week's data says: the research leaderboard, recent model versions, each
sleeve's and challenger's forward record and promotion status, the cost picture from real fills, and
every anomaly the daily reviews raised. It contains summaries only: no raw forward data, nothing from
the holdout. The agent reads the research journal and the ideas backlog from its own clone of the repo.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from walkforward.config import SystemConfig
from walkforward.costs.fills import load_fills
from walkforward.data.calendar import MarketCalendar
from walkforward.live.champion import ChampionDesk
from walkforward.monitoring.review import DailyReview, equity_series, session_of
from walkforward.research.cli import leaderboard_text
from walkforward.research.registry import Registry
from walkforward.research.splits import research_cutoff

MAX_WORDS = 5000
VERSION_SUFFIX = r"-\d{8}-\d{6}-[0-9a-f]{8}$"  # <config name>-<date>-<time>-<hash>
ABLATION = r"-no[a-n]$"  # ablation runs: <config>-no<family letter>


def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{x:+.2%}"


class WeeklyDigest:
    def __init__(
        self,
        system: SystemConfig,
        registry: Registry,
        calendar: MarketCalendar,
        *,
        models_dir: Path = Path("experiments/models"),
    ) -> None:
        self.system, self.registry, self.calendar, self.models_dir = system, registry, calendar, models_dir
        self.paper = system.paper

    def sessions(self, end: date, days: int = 7) -> list[date]:
        return self.calendar.sessions(end - timedelta(days=days - 1), end)

    # ---------------------------------------------------------------- sections
    def header(self, end: date, sessions: list[date]) -> list[str]:
        cutoff = research_cutoff(end, self.system.evaluator.research_cutoff_months)
        queries = self.registry.holdout_queries()
        month = (
            pd.to_datetime(queries["created_at"], utc=True, format="ISO8601").dt.strftime("%Y-%m")
            == end.strftime("%Y-%m")
        ).sum()
        first = sessions[0] if sessions else end
        return [
            f"# Weekly digest {first} to {end}",
            "",
            f"- Research data ends at the cutoff **{cutoff}**; everything after is holdout or forward data.",
            f"- Counted trials so far: **{self.registry.trial_count()}** (every one deflates every Sharpe).",
            f"- Holdout looks this month: {month} of {self.system.evaluator.max_evaluations_per_month}.",
            "- Also read: the last entries of `docs/journal.md`, `docs/ideas_backlog.md` (in your clone).",
        ]

    def leaderboard(self) -> list[str]:
        return ["", "## Research leaderboard (research data, costs on)", "", "```",
                leaderboard_text(self.registry.leaderboard(), 12), "```"]  # fmt: skip

    def models(self, limit: int = 10) -> list[str]:
        """The latest version of each model config (ablation variants left out)."""
        versions = self.registry.model_versions()
        out = ["", "## Model versions: the latest per config (walk-forward, out of sample)", ""]
        if versions.empty:
            return [*out, "None yet."]
        versions = versions.assign(config=versions["version"].str.replace(VERSION_SUFFIX, "", regex=True))
        versions = versions[~versions["config"].str.contains(ABLATION)]
        for row in versions.drop_duplicates("config", keep="last").tail(limit).itertuples():
            m = json.loads(str(row.metrics_json))
            sharpe = float((m.get("sharpe") or {}).get("1.0") or 0)
            ic, t = float(m.get("ic_mean") or 0), float(m.get("ic_tstat") or 0)
            trades = int(m.get("trades") or 0)
            out.append(
                f"- {row.version}: IC {ic:+.4f} (t {t:+.1f}), Sharpe {sharpe:.2f} at 1x, {trades} trades"
            )
        return out

    def forward(self, end: date, sessions: list[date]) -> list[str]:
        out = ["", "## Paper trading this week", ""]
        for cfg in self.paper.sleeves:
            eq = equity_series(self.paper.state_dir / cfg.name / "equity.jsonl")
            week = eq[[d in sessions for d in eq.index]] if len(eq) else eq
            before = eq[eq.index < sessions[0]] if len(eq) and sessions else eq.iloc[:0]
            base = float(before.iloc[-1]) if len(before) else (float(week.iloc[0]) if len(week) else None)
            ret = float(week.iloc[-1]) / base - 1 if len(week) and base else None
            total = float(eq.iloc[-1]) / float(eq.iloc[0]) - 1 if len(eq) > 1 else None
            last = f"{float(eq.iloc[-1]):,.0f}" if len(eq) else "n/a"
            out.append(f"- {cfg.name}: equity {last}, week {_pct(ret)}, since start {_pct(total)}")
        for m in self.paper.model_shadows:
            folder = self.paper.state_dir / "models" / m.name
            info = (
                json.loads((folder / "summary.json").read_text(encoding="utf-8"))
                if (folder / "summary.json").exists()
                else {}
            )
            out.append(
                f"- {m.name} (model shadow): {int(info.get('sessions', 0))} forward sessions, "
                f"IC {float(info.get('ic', 0.0)):+.4f}, {int(info.get('trades', 0))} trades"
            )
        return out

    def promotion(self) -> list[str]:
        out = ["", "## Promotion gates (SPEC §8.3)", ""]
        name = self.paper.promotion.champion_sleeve
        sleeve = next((s for s in self.paper.sleeves if s.name == name), None)
        if sleeve is None:
            return [*out, "No champion sleeve configured."]
        desk = ChampionDesk(self.system, self.registry, models_dir=self.models_dir)
        eq = equity_series(self.paper.state_dir / name / "equity.jsonl")
        fills = load_fills(self.paper.state_dir)
        sold = fills[(fills["sleeve"] == name) & (fills["side"] == "sell")]["at"]
        config = desk.champion_config(sleeve.strategy_config)
        champion = desk.champion_track(
            name, config, pd.Series(eq.to_numpy(), index=[str(d) for d in eq.index]), session_of(sold)
        )
        return out + [f"- {line.strip()}" for line in desk.review(champion).lines()]

    def costs(self, sessions: list[date]) -> list[str]:
        cc = self.system.cost_calibration
        fills = load_fills(self.paper.state_dir)
        out = ["", "## Costs from our own fills", ""]
        calibrated = len(self.system.costs.half_spread_by_symbol)
        model = f"own costs for {calibrated} symbols" if calibrated else "defaults"
        default = self.system.costs.half_spread_bps
        out.append(
            f"- Cost model: {model} ({default:g} bps per side elsewhere); "
            f"the comparison with paper fills needs {cc.min_fills}."
        )
        if fills.empty:
            return [*out, "- No fills yet."]
        days = session_of(fills["at"].astype(str))
        week = fills[[d in sessions for d in days]]
        out.append(f"- Marketable fills overall: {int(fills['marketable'].astype(bool).sum())}")
        for sleeve, g in week.groupby("sleeve"):
            m = g[g["marketable"].astype(bool)]
            mean = f"{m['slippage_bps'].mean():+.2f}" if len(m) else "n/a"
            out.append(f"- {sleeve} this week: {len(g)} fills, mean marketable slippage {mean} bps per side")
        return out

    def anomalies(self, sessions: list[date]) -> list[str]:
        out = ["", "## Anomalies the daily reviews raised", ""]
        review = DailyReview(self.system, models_dir=self.models_dir, registry=self.registry)
        found = []
        for d in sessions:
            found += [f"- {d}: {a.line()}" for a in review.run(d).anomalies]
        return out + (found or ["None."])

    # ---------------------------------------------------------------- whole digest
    def build(self, end: date) -> str:
        sessions = self.sessions(end)
        parts = [
            self.header(end, sessions), self.leaderboard(), self.models(), self.forward(end, sessions),
            self.promotion(), self.costs(sessions), self.anomalies(sessions),
        ]  # fmt: skip
        text = "\n".join(line for part in parts for line in part) + "\n"
        words = text.split()
        if len(words) > MAX_WORDS:  # keep it short enough to read every week
            text = " ".join(words[:MAX_WORDS]) + "\n\n(digest truncated)\n"
        return text

    def write(self, end: date, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.build(end), encoding="utf-8")
        return path
