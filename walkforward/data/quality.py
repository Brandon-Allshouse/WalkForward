"""Data-quality report: missing data, bad prices, duplicates, unexplained jumps (SPEC §3.4).

Errors (the report is not clean):
- `duplicate`: the same `(timestamp, symbol)` twice
- `bad_price`: NaN or non-positive prices, high below open/close/low, low above open/close, negative volume
- `missing_session`: no bars at all on a trading day between a symbol's first and last expected session
- `jump`: a move beyond the configured threshold on a day with no corporate action
  (close-to-close or overnight for daily bars; bar-to-bar within a session, or the
  session's open vs the prior close, for intraday bars)

Warnings (reported, don't fail): `missing_bars` (intraday bars absent inside a
session; normal for thinly traded symbols in quiet minutes) and `no_early_data`
(a symbol's data starts after the requested start, e.g. a later listing).

A verified finding can be allowlisted in `configs/data_quality_allowlist.yaml`;
it then shows as "allowed" with its reason instead of as an error.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Literal

import numpy as np
import pandas as pd
import yaml

from walkforward.config import QualityThresholds
from walkforward.data.bars import Timeframe, session_dates
from walkforward.data.calendar import MarketCalendar

Severity = Literal["error", "warning"]
PRICE_TOLERANCE = 1e-9
MAX_EXAMPLES = 5


@dataclass
class Issue:
    """One finding."""

    severity: Severity
    check: str
    symbol: str
    session: date | None
    detail: str
    count: int = 1
    allowed_reason: str | None = None


@dataclass(frozen=True)
class AllowEntry:
    """A verified finding. `symbol` may be `*` (market-wide); `dataset` None means every dataset."""

    symbol: str
    date: date
    check: str
    reason: str
    dataset: str | None = None

    def matches(self, dataset: str, issue: Issue) -> bool:
        return (
            (self.dataset is None or self.dataset == dataset)
            and self.symbol in ("*", issue.symbol)
            and self.date == issue.session
            and self.check == issue.check
        )


def load_allowlist(path: Path) -> list[AllowEntry]:
    """Read allowlist entries; a missing file means no entries."""
    if not path.exists():
        return []
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    entries = data.get("entries") or []
    out = []
    for e in entries:
        if not e.get("reason"):
            raise ValueError(f"{path}: allowlist entry without a reason: {e}")
        dataset = e.get("dataset")
        out.append(
            AllowEntry(
                str(e["symbol"]),
                date.fromisoformat(str(e["date"])),
                str(e["check"]),
                str(e["reason"]),
                str(dataset) if dataset else None,
            )
        )
    return out


@dataclass
class QualityReport:
    """All findings for one dataset and range."""

    dataset: str
    start: date
    end: date
    symbols: list[str]
    bars: int
    issues: list[Issue] = field(default_factory=list)

    @property
    def errors(self) -> list[Issue]:
        return [i for i in self.issues if i.severity == "error" and i.allowed_reason is None]

    @property
    def warnings(self) -> list[Issue]:
        return [i for i in self.issues if i.severity == "warning"]

    @property
    def allowed(self) -> list[Issue]:
        return [i for i in self.issues if i.allowed_reason is not None]

    @property
    def clean(self) -> bool:
        return not self.errors

    def to_dict(self) -> dict[str, Any]:
        def enc(i: Issue) -> dict[str, Any]:
            d = asdict(i)
            d["session"] = i.session.isoformat() if i.session else None
            return d

        return {
            "dataset": self.dataset,
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "symbols": self.symbols,
            "bars": self.bars,
            "clean": self.clean,
            "counts": {
                "errors": len(self.errors),
                "warnings": len(self.warnings),
                "allowed": len(self.allowed),
            },
            "issues": [enc(i) for i in self.issues],
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2)

    def to_markdown(self, max_rows: int = 200) -> str:
        status = "CLEAN" if self.clean else "NOT CLEAN"
        lines = [
            f"# Data quality: {self.dataset}",
            "",
            f"Range {self.start} .. {self.end}, {len(self.symbols)} symbols, {self.bars:,} bars. "
            f"**{status}**: "
            f"{len(self.errors)} errors, {len(self.warnings)} warnings, {len(self.allowed)} allowed.",
        ]
        for title, items in (("Errors", self.errors), ("Allowed", self.allowed), ("Warnings", self.warnings)):
            lines += ["", f"## {title}", ""]
            if not items:
                lines.append("None.")
                continue
            lines += ["| symbol | check | session | count | detail |", "|---|---|---|---|---|"]
            for i in items[:max_rows]:
                detail = i.detail + (f" (allowed: {i.allowed_reason})" if i.allowed_reason else "")
                lines.append(f"| {i.symbol} | {i.check} | {i.session or ''} | {i.count} | {detail} |")
            if len(items) > max_rows:
                lines.append(f"\n... and {len(items) - max_rows} more (see the JSON report).")
        return "\n".join(lines) + "\n"


def _bad_price_mask(df: pd.DataFrame) -> np.ndarray:
    o, h, lo, c, v = (df[k].to_numpy() for k in ("open", "high", "low", "close", "volume"))
    prices = np.column_stack([o, h, lo, c])
    bad = np.isnan(prices).any(axis=1) | (prices <= 0).any(axis=1)
    with np.errstate(invalid="ignore"):
        bad |= h + PRICE_TOLERANCE < np.maximum(np.maximum(o, c), lo)
        bad |= lo - PRICE_TOLERANCE > np.minimum(np.minimum(o, c), h)
        bad |= v < 0
    return np.asarray(bad)


def check_bars(
    bars: pd.DataFrame,
    *,
    dataset: str,
    calendar: MarketCalendar,
    timeframe: Timeframe,
    start: date,
    end: date,
    expected_sessions: Sequence[date],
    symbols: Sequence[str],
    action_dates: Mapping[str, set[date]],
    thresholds: QualityThresholds,
    allowlist: Sequence[AllowEntry] = (),
) -> QualityReport:
    """Check regular-hours raw `bars` for `symbols` against the expected sessions."""
    report = QualityReport(dataset, start, end, list(symbols), len(bars))
    issues = report.issues
    dupes = bars.index.duplicated(keep=False)
    for ts, symbol in bars.index[dupes].unique():
        issues.append(
            Issue("error", "duplicate", str(symbol), session_dates(pd.DatetimeIndex([ts]))[0], f"{ts}")
        )
    bars = bars[~bars.index.duplicated(keep="first")]
    by_symbol: dict[str, pd.DataFrame] = {str(k): v for k, v in bars.groupby(level="symbol")}
    expected = list(expected_sessions)
    for symbol in symbols:
        df = by_symbol.get(symbol)
        if df is None or df.empty:
            if expected:
                issues.append(
                    Issue("error", "missing_session", symbol, None, "no data at all", len(expected))
                )
            continue
        df = df.droplevel("symbol")
        ts = pd.DatetimeIndex(df.index)
        days = session_dates(ts)
        _check_prices(issues, symbol, df, days)
        present = set(days)
        _check_sessions(issues, symbol, present, expected)
        if timeframe.is_intraday:
            _check_intraday_bars(issues, symbol, calendar, timeframe, days, present)
        _check_jumps(issues, symbol, df, days, timeframe, action_dates.get(symbol, set()), thresholds)
    _apply_allowlist(issues, allowlist, dataset)
    return report


def _check_prices(issues: list[Issue], symbol: str, df: pd.DataFrame, days: pd.Index) -> None:
    bad = _bad_price_mask(df)
    for i in np.flatnonzero(bad):
        row = df.iloc[i]
        issues.append(
            Issue(
                "error",
                "bad_price",
                symbol,
                days[int(i)],
                f"{df.index[int(i)]} o={row.open} h={row.high} l={row.low} c={row.close} v={row.volume}",
            )
        )


def _check_sessions(issues: list[Issue], symbol: str, present: set[date], expected: list[date]) -> None:
    if not expected:
        return
    first_present = min(present)
    leading = [d for d in expected if d < first_present]
    if leading:
        issues.append(
            Issue("warning", "no_early_data", symbol, None, f"data starts {first_present}", len(leading))
        )
    for d in expected:
        if d >= first_present and d not in present:
            issues.append(Issue("error", "missing_session", symbol, d, "no bars this session"))


def _check_intraday_bars(
    issues: list[Issue],
    symbol: str,
    calendar: MarketCalendar,
    timeframe: Timeframe,
    days: pd.Index,
    present: set[date],
) -> None:
    counts = pd.Series(1, index=days).groupby(level=0).sum()
    missing_by_day = {}
    for d in present:
        open_, close = calendar.open_close(d)
        expected = int((close - open_).total_seconds() // 60 // timeframe.minutes)
        gap = expected - int(counts.get(d, 0))
        if gap > 0:
            missing_by_day[d] = gap
    if missing_by_day:
        total = sum(missing_by_day.values())
        worst = sorted(missing_by_day.items(), key=lambda kv: -kv[1])[:MAX_EXAMPLES]
        detail = f"{len(missing_by_day)} sessions affected; worst: " + ", ".join(
            f"{d} ({n})" for d, n in worst
        )
        issues.append(Issue("warning", "missing_bars", symbol, None, detail, total))


def _check_jumps(
    issues: list[Issue],
    symbol: str,
    df: pd.DataFrame,
    days: pd.Index,
    timeframe: Timeframe,
    actions: set[date],
    thresholds: QualityThresholds,
) -> None:
    close = df["close"].to_numpy()
    open_ = df["open"].to_numpy()
    if len(df) < 2:
        return
    day_arr = np.asarray(days)
    new_session = np.r_[False, day_arr[1:] != day_arr[:-1]]
    with np.errstate(divide="ignore", invalid="ignore"):
        prev_close = np.r_[np.nan, close[:-1]]
        overnight = open_ / prev_close - 1
        bar_ret = close / prev_close - 1
    checks: list[tuple[np.ndarray, np.ndarray, float, str]] = []
    if timeframe.is_intraday:
        checks.append((new_session, overnight, thresholds.max_abs_daily_return, "open vs prior close"))
        checks.append(
            (~new_session & (np.arange(len(df)) > 0), bar_ret, thresholds.max_abs_bar_return, "bar to bar")
        )
    else:
        valid = np.arange(len(df)) > 0
        checks.append((valid, bar_ret, thresholds.max_abs_daily_return, "close to close"))
        checks.append((valid, overnight, thresholds.max_abs_daily_return, "open vs prior close"))
    flagged: set[tuple[date, str]] = set()
    for where, ret, limit, label in checks:
        hits = np.flatnonzero(where & (np.abs(ret) > limit))
        for i in hits:
            d = day_arr[i]
            if d in actions or (d, label) in flagged:
                continue
            flagged.add((d, label))
            issues.append(
                Issue(
                    "error",
                    "jump",
                    symbol,
                    d,
                    f"{label} {ret[i]:+.1%} at {df.index[int(i)]} (limit {limit:.0%})",
                )
            )


def _apply_allowlist(issues: list[Issue], allowlist: Sequence[AllowEntry], dataset: str) -> None:
    for issue in issues:
        if issue.severity != "error" or issue.session is None:
            continue
        entry = next((e for e in allowlist if e.matches(dataset, issue)), None)
        if entry is not None:
            issue.allowed_reason = entry.reason
