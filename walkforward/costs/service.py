"""Cost jobs shared by `wf costs` and the paper service's end of day (SPEC §3.3)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pandas as pd

from walkforward.config import SystemConfig
from walkforward.costs import calibration, quotes
from walkforward.costs.fills import load_fills
from walkforward.data.calendar import MarketCalendar

NY = "America/New_York"


def summarize_recent(system: SystemConfig, calendar: MarketCalendar, now: datetime, days: int) -> list[Path]:
    """Summarize the recorded IEX quotes of closed sessions in the last `days` days (each once, complete)."""
    cc = system.cost_calibration
    today = now.date()
    closed = [
        s for s in calendar.sessions(today - timedelta(days=days), today) if calendar.open_close(s)[1] <= now
    ]
    root = system.data.root / "collected" / "quotes"
    return quotes.summarize(root, cc.spreads_dir, closed, calendar, cc.bucket_minutes, cc.max_half_spread_bps)


def _inputs(system: SystemConfig, today: date) -> tuple[pd.DataFrame, pd.Series]:
    """The fills, and the full-market quoted spreads (`nbbo.py`; never the IEX summaries)."""
    cc = system.cost_calibration
    fills = load_fills(system.paper.state_dir)
    spreads = quotes.symbol_spreads(
        quotes.load_spreads(cc.sip_spreads_dir, today - timedelta(days=cc.lookback_days))
    )
    return fills, spreads


def write_report(system: SystemConfig, today: date, result: calibration.CostFit | None = None) -> Path:
    fills, spreads = _inputs(system, today)
    lines = calibration.report(fills, spreads, system.costs, system.cost_calibration, today, result)
    path = system.cost_calibration.reports_dir / f"{today.isoformat()}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def calibrate_now(system: SystemConfig, today: date) -> calibration.CostFit | None:
    """Fit and save the calibrated table if there are enough fills; None otherwise (defaults stay)."""
    fills, spreads = _inputs(system, today)
    now = datetime.combine(today, datetime.max.time(), tzinfo=UTC)
    result = calibration.fit(fills, spreads, system.cost_calibration, now)
    if result is not None and system.costs.calibration_file is not None:
        calibration.save(result, system.costs.calibration_file)
    return result


def end_of_day(system: SystemConfig, calendar: MarketCalendar, session: date, now: datetime) -> str:
    """Summarize the closed sessions' quotes, write the cost report, return the daily summary line."""
    summarize_recent(system, calendar, now, 7)
    write_report(system, session)
    fills = load_fills(system.paper.state_dir)
    cc = system.cost_calibration
    recent = calibration.usable(fills, now, cc.lookback_days)
    if fills.empty:
        today = fills
    else:
        days = pd.Series(pd.DatetimeIndex(fills["at"]).tz_convert(NY).date, index=fills.index, dtype=object)
        today = fills[(days == session) & fills["marketable"].astype(bool)]
    parts = [f"costs: {len(recent)}/{cc.min_fills} marketable fills for calibration"]
    if len(today):
        parts.append(f"today {len(today)} fills, slippage {today['slippage_bps'].mean():+.2f} bps/side mean")
    calibrated = len(system.costs.half_spread_by_symbol)
    parts.append(f"{calibrated} symbols calibrated" if calibrated else "default costs in use")
    return "; ".join(parts)
