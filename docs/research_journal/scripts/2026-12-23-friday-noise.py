"""How noisy is a Friday trade in three speculative funds? A check before any study (docs/ideas_backlog.md).

    python <this script> check             # made-up numbers with a known answer; no files
    python <this script> run <data folder> # reads stored minute bars only; prints, writes nothing

RULE, fixed on 2026-12-23 before the first output:
- Trade: IWM, XBI and XRT, a third each, from the open of the 09:45 bar to the open of the 15:58 bar (New
  York). Less beta times SPY's return in the same minutes; beta is the slope over the 250 sessions before.
- Days: full sessions from 2016-01-04 to the research cutoff. A day on which one of the eight bars is missing
  is left out and counted.
- LIMIT: 33 bps. The published gain, thinned out to these funds, is guessed at 6 bps before and 3.6 after
  costs. With 529 Fridays that reaches t 2.5, the bar of a lead, only if a trade's standard deviation is
  33 bps or less (3.6 / 2.5 * sqrt(529)). Above it on Fridays the idea is CLOSED; at or below it a study may
  be registered.
- KOLD around the gas storage report from 2021: LIMIT 156 bps, the same way (26 / 2.5 * sqrt(225)). Only if
  its minute bars are stored already; nothing is downloaded.
- The mean is never shown: `noise` takes it out and returns the standard deviation and the number of days.
"""

import math
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from walkforward.config import load_system_config
from walkforward.data.calendar import MarketCalendar
from walkforward.research.splits import research_cutoff

FUNDS, MARKET, GAS = ("IWM", "XBI", "XRT"), "SPY", "KOLD"
LIMIT_BPS, GAS_LIMIT_BPS = 33.0, 156.0
START, IN, OUT, LOOK_BACK, FRIDAY = date(2016, 1, 4), "09:45", "15:58", 250, 4


def noise(returns: pd.Series) -> tuple[float, int]:
    """Standard deviation in bps and number of days. The mean doesn't leave this function."""
    x = returns.dropna().to_numpy()
    return float(np.sqrt(((x - x.mean()) ** 2).sum() / (len(x) - 1)) * 1e4), len(x)


def beta_before(y: pd.Series, x: pd.Series) -> pd.Series:
    """Slope of y on x over the LOOK_BACK sessions before each one, without the day itself."""
    return (y.rolling(LOOK_BACK).cov(x) / x.rolling(LOOK_BACK).var()).shift(1)


def day_returns(folder: Path, symbol: str, first: date, last: date) -> pd.Series:
    """Return between the two minutes, by session. One month in memory at a time."""
    parts = []
    for path in sorted((folder / f"symbol={symbol}").glob("*.parquet")):
        if not f"{first:%Y-%m}" <= path.stem <= f"{last:%Y-%m}":
            continue
        bars = pd.read_parquet(path, columns=["open"]).reset_index()
        t = pd.DatetimeIndex(bars["timestamp"]).tz_convert("America/New_York")
        bars = bars.assign(day=t.date, clock=t.strftime("%H:%M"))
        wide = bars[bars["clock"].isin((IN, OUT))].pivot(index="day", columns="clock", values="open")
        parts.append(wide.reindex(columns=[IN, OUT]))
    prices = pd.concat(parts)
    prices = prices[(prices.index >= first) & (prices.index <= last)]
    return prices[OUT] / prices[IN] - 1


def full_sessions(first: date, last: date) -> list[date]:
    calendar = MarketCalendar()
    return [d for d in calendar.sessions(first, last) if not calendar.is_half_day(d)]


def run(data: Path) -> None:
    last = research_cutoff(date.today(), load_system_config().evaluator.research_cutoff_months)
    folder, days = data / "bars/sip/1Min", full_sessions(START, last)
    trade: pd.Series | None = None
    for symbol in FUNDS:
        one = day_returns(folder, symbol, START, last).reindex(days) / len(FUNDS)
        trade = one if trade is None else trade + one
    assert trade is not None
    both = pd.DataFrame({"trade": trade, "market": day_returns(folder, MARKET, START, last).reindex(days)})
    complete = both.dropna()
    net = (
        complete["trade"] - beta_before(complete["trade"], complete["market"]) * complete["market"]
    ).dropna()
    friday = pd.Series([d.weekday() == FRIDAY for d in net.index], index=net.index)
    missing = len(days) - len(complete)
    print(f"full sessions {days[0]} to {days[-1]}: {len(days)}, left out for a missing bar: {missing}")
    sd, n = noise(net[friday])
    verdict = "CLOSED" if sd > LIMIT_BPS else "open"
    print(f"Fridays: {n}, noise net of SPY {sd:.1f} bps, limit {LIMIT_BPS:.0f}: {verdict}")
    sd, n = noise(net)
    print(f"all weekdays, for information: {n}, noise net of SPY {sd:.1f} bps")
    stored = (folder / f"symbol={GAS}").exists()
    print(f"{GAS}: {'minute bars are stored' if stored else 'no minute bars stored, NOT CHECKED'}")


def check() -> None:
    sd, n = noise(pd.Series([0.01, 0.03, np.nan]))
    assert n == 2
    assert math.isclose(sd, math.sqrt(2) * 100)  # deviations of 1% each: sqrt(2 * 0.01**2 / 1)
    rng = np.random.default_rng(1)
    x = pd.Series(rng.normal(0, 0.01, 3000))
    y = 1.5 * x + 0.02  # a constant gain must not show up as noise
    beta = beta_before(y, x)
    assert beta[:LOOK_BACK].isna().all()
    assert np.allclose(beta[LOOK_BACK:], 1.5)
    assert noise(y - beta * x)[0] < 1e-6
    later = x.copy()
    later[1000:] = 0.5 * later[1000:] + 0.01
    assert np.allclose(beta_before(y, later)[LOOK_BACK:1001], beta[LOOK_BACK:1001])  # knows nothing later
    print("check passed")


if __name__ == "__main__":
    if sys.argv[1:] == ["check"]:
        check()
    elif len(sys.argv) == 3 and sys.argv[1] == "run":
        run(Path(sys.argv[2]))
    else:
        raise SystemExit(__doc__)
