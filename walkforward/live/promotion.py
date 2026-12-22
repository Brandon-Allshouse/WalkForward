"""Promotion and demotion on forward data (SPEC §8.3). Paper only; protected path.

A **challenger** (a strategy shadow or a model shadow) replaces the champion only if, on forward data:
- it has run at least `min_weeks_intraday` (intraday) or `min_weeks_swing` (swing) weeks, with at least
  `min_trades` trades;
- it beats the champion on net P&L **and** Sharpe with block-bootstrap confidence >= `confidence`
  (paired resampling of the sessions both have);
- its forward Sharpe lies inside the `[range_low, range_high]` band of its backtest's Sharpe over the
  same number of sessions (block-bootstrapped): outside it, the backtest was probably overfit, even if
  the forward results look good.

The **champion** is demoted if, after `min_sessions_demotion` sessions, its forward return falls below
the `demote_percentile` of its backtest's bootstrapped returns over the same number of sessions, or its
forward drawdown exceeds `max_drawdown`. It falls back to the previous champion, or to cash.

Every decision is logged in the registry's promotions table, journaled and alerted by the caller. All
statistics are seeded, so the same inputs always give the same verdict.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from walkforward.config import PromotionConfig
from walkforward.research.robustness import block_bootstrap_indices

PERIODS = 252
INTRADAY, SWING = "intraday", "swing"


@dataclass(frozen=True)
class Track:
    """A strategy's (or model's) forward record and its backtest reference."""

    name: str
    horizon: str  # INTRADAY or SWING
    forward: pd.Series  # daily returns, indexed by session
    trades: int
    backtest: pd.Series  # daily returns of its research backtest
    strategy_config: Path | None = None  # what the champion sleeve would trade
    model_version: str | None = None
    run_id: str = ""  # its research run in the registry (what promotions record)

    @property
    def sessions(self) -> int:
        return len(self.forward)


@dataclass
class Verdict:
    name: str
    ok: bool  # challenger: passes every gate; champion: keeps its place
    reasons: list[str] = field(default_factory=list)
    metrics: dict[str, float] = field(default_factory=dict)
    champion: bool = False

    def line(self) -> str:
        labels = ("ok", "DEMOTE") if self.champion else ("PASS", "not yet")
        status = labels[0] if self.ok else labels[1]
        detail = "; ".join(self.reasons)
        return f"{self.name}: {status}" + (f" ({detail})" if detail else "")


def returns_from_equity(equity: pd.Series) -> pd.Series:
    """Daily returns from end-of-session equity (first session has none)."""
    e = equity.astype(float).sort_index()
    out: pd.Series = e.pct_change().dropna()
    return out


def sharpe(r: np.ndarray) -> np.ndarray:
    """Annualized Sharpe per row (0 where there's no variation)."""
    sd = r.std(axis=-1, ddof=1)
    return np.divide(r.mean(axis=-1), sd, out=np.zeros(sd.shape), where=sd > 1e-12) * math.sqrt(PERIODS)


def max_drawdown(r: pd.Series) -> float:
    wealth = (1 + r.astype(float)).cumprod()
    peak = np.maximum.accumulate(np.concatenate([[1.0], wealth.to_numpy()]))[1:]
    return float(np.min(wealth.to_numpy() / peak - 1)) if len(r) else 0.0


def _rng(cfg: PromotionConfig) -> np.random.Generator:
    return np.random.default_rng(cfg.seed)


def beat_confidence(
    challenger: pd.Series, champion: pd.Series, cfg: PromotionConfig
) -> tuple[float, float, int]:
    """P(challenger's P&L > champion's) and P(Sharpe > champion's) over paired block-bootstrap samples."""
    both = pd.concat([challenger.rename("c"), champion.rename("h")], axis=1, join="inner").dropna()
    n = len(both)
    if n < 2:
        return 0.0, 0.0, n
    idx = block_bootstrap_indices(n, cfg.bootstrap_samples, min(cfg.block_days, n), _rng(cfg))
    c, h = both["c"].to_numpy()[idx], both["h"].to_numpy()[idx]
    pnl = float(((c.sum(axis=1) - h.sum(axis=1)) > 0).mean())
    sharp = float((sharpe(c) > sharpe(h)).mean())
    return pnl, sharp, n


def backtest_band(backtest: pd.Series, n: int, cfg: PromotionConfig) -> tuple[np.ndarray, np.ndarray]:
    """Sharpe and total return of `n`-session block-bootstrap samples of the backtest's daily returns."""
    r = backtest.dropna().to_numpy(dtype=float)
    if len(r) < 2 or n < 2:
        return np.array([]), np.array([])
    idx = block_bootstrap_indices(len(r), cfg.bootstrap_samples, min(cfg.block_days, len(r)), _rng(cfg))[
        :, :n
    ]
    if idx.shape[1] < n:  # a forward period longer than the backtest: tile it
        reps = math.ceil(n / idx.shape[1])
        idx = np.tile(idx, (1, reps))[:, :n]
    sims = r[idx]
    return sharpe(sims), np.prod(1 + sims, axis=1) - 1


def judge_challenger(ch: Track, champ: Track, cfg: PromotionConfig) -> Verdict:
    """Every §8.3 gate; `ok` only if all pass. Reasons list what's missing."""
    reasons: list[str] = []
    weeks_needed = cfg.min_weeks_intraday if ch.horizon == INTRADAY else cfg.min_weeks_swing
    weeks = ch.sessions / 5
    if weeks < weeks_needed:
        reasons.append(f"{weeks:.1f} of {weeks_needed} weeks")
    if ch.trades < cfg.min_trades:
        reasons.append(f"{ch.trades} of {cfg.min_trades} trades")
    p_pnl, p_sharpe, overlap = beat_confidence(ch.forward, champ.forward, cfg)
    if p_pnl < cfg.confidence or p_sharpe < cfg.confidence:
        reasons.append(
            f"beats champion with {min(p_pnl, p_sharpe):.0%} confidence (needs {cfg.confidence:.0%})"
        )
    fwd = float(sharpe(ch.forward.to_numpy(dtype=float))) if ch.sessions > 1 else 0.0
    sharpes, _ = backtest_band(ch.backtest, ch.sessions, cfg)
    lo = hi = math.nan
    if len(sharpes):
        lo, hi = float(np.quantile(sharpes, cfg.range_low)), float(np.quantile(sharpes, cfg.range_high))
        if not lo <= fwd <= hi:
            reasons.append(f"forward Sharpe {fwd:.2f} outside its backtest range [{lo:.2f}, {hi:.2f}]")
    elif ch.sessions < 2:
        reasons.append("no forward sessions yet")
    else:
        reasons.append("no backtest reference")
    metrics = {
        "sessions": float(ch.sessions), "trades": float(ch.trades), "forward_sharpe": fwd, "p_pnl": p_pnl,
        "p_sharpe": p_sharpe, "overlap": float(overlap), "band_low": lo, "band_high": hi,
        "weeks_needed": float(weeks_needed),
    }  # fmt: skip
    return Verdict(ch.name, not reasons, reasons, metrics)


def judge_champion(champ: Track, cfg: PromotionConfig) -> Verdict:
    """`ok` False means demote: forward return below its backtest's low percentile, or a deep drawdown."""
    if champ.sessions < cfg.min_sessions_demotion:
        return Verdict(champ.name, True, [], {"sessions": float(champ.sessions)}, champion=True)
    reasons: list[str] = []
    total = float(np.prod(1 + champ.forward.to_numpy(dtype=float)) - 1)
    _, totals = backtest_band(champ.backtest, champ.sessions, cfg)
    floor = math.nan
    if len(totals):
        floor = float(np.quantile(totals, cfg.demote_percentile))
        if total < floor:
            reasons.append(
                f"forward return {total:+.1%} below its backtest's "
                f"{cfg.demote_percentile:.0%} percentile {floor:+.1%}"
            )
    dd = max_drawdown(champ.forward)
    if dd < -cfg.max_drawdown:
        reasons.append(f"drawdown {dd:.1%} beyond {-cfg.max_drawdown:.0%}")
    metrics = {"sessions": float(champ.sessions), "forward_return": total, "floor": floor, "drawdown": dd}
    return Verdict(champ.name, not reasons, reasons, metrics, champion=True)


def best(verdicts: list[Verdict]) -> Verdict | None:
    """The passing challenger with the highest forward Sharpe (ties: name), if any."""
    passing = [v for v in verdicts if v.ok]
    return max(passing, key=lambda v: (v.metrics["forward_sharpe"], v.name)) if passing else None


# ---------------------------------------------------------------- champion state
@dataclass
class ChampionState:
    """What the champion sleeve trades (cash after a demotion with no fallback is the cash config)."""

    name: str
    strategy_config: Path
    since: date
    previous: list[dict[str, str]] = field(default_factory=list)  # earlier champions, newest last

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "name": self.name,
            "strategy_config": self.strategy_config.as_posix(),
            "since": self.since.isoformat(),
            "previous": self.previous,
        }
        path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> ChampionState | None:
        if not path.exists():
            return None
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        return cls(
            name=str(data["name"]),
            strategy_config=Path(str(data["strategy_config"])),
            since=date.fromisoformat(str(data["since"])),
            previous=list(data.get("previous") or []),
        )

    def promoted(self, name: str, config: Path, on: date) -> ChampionState:
        entry = {"name": self.name, "strategy_config": self.strategy_config.as_posix()}
        return ChampionState(name, config, on, [*self.previous, entry])

    def demoted(self, on: date, cash_config: Path) -> ChampionState:
        """Back to the previous champion, or to cash if there was none."""
        if self.previous:
            prev = self.previous[-1]
            config = Path(prev["strategy_config"]) if prev["strategy_config"] else cash_config
            return ChampionState(prev["name"], config, on, self.previous[:-1])
        return ChampionState("cash", cash_config, on, [])
