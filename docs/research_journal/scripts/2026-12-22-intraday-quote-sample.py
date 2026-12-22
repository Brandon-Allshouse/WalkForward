"""A denser sample of SIP quotes for intraday costs of large caps (journal 2026-12-22-intraday-costs).

Run with the main checkout as the working directory (it holds `data/` and the keys):

    python <this script> plan      # offline: draws the sample once, prints the number of calls
    python <this script> collect   # network, resumable, 100 calls a minute, one call a window

Then `2026-12-22-intraday-cost-table.py --large data/quote_sample_intraday`. Same file layout, window length
and measure as the first sample (`data/quote_sample/`). Market data only: no orders, strategies or registry.

Two groups, both drawn with a fixed seed from what was known on the day:
- `large`: 10 random members of the point-in-time top 100 on one random full session of every month,
  2021-07 to 2026-06 (60 sessions, the period of the intraday models), at 11 times of day;
- `in_play`: 120 random earnings mornings that the aggressive study may trade (gap of 3% or more on twice
  the usual opening volume), at 6 times of day.
"""

import argparse
import sys
import time
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from walkforward.config import load_system_config
from walkforward.data.calendar import MarketCalendar
from walkforward.data.earnings import EarningsStore, load_earnings_config
from walkforward.data.ratelimit import IntervalLimiter
from walkforward.data.sources.alpaca import DATA_URL, AlpacaHttp
from walkforward.research.splits import research_cutoff
from walkforward.secrets import load_secrets
from walkforward.strategies.earnings_drift import earnings_events

SEED = 20261222
START, END = date(2021, 7, 1), date(2026, 6, 18)
NAMES_A_DAY = 10
IN_PLAY = 120
MIN_GAP, MIN_RVOL = 0.03, 2.0
SLOTS = ["09:35", "09:46", "10:00", "10:31", "11:31", "13:01", "14:31", "15:16", "15:31", "15:46", "15:57"]
IN_PLAY_SLOTS = ["09:46", "10:00", "10:31", "13:01", "15:31", "15:46"]
SECONDS = 20
QUOTE_LIMIT = 3000
CALLS_PER_MINUTE = 100
SLOW_CALLS_PER_MINUTE = 60  # after a retried call (429 or 5xx)
PART = 100
FOLDER = "quote_sample_intraday"
NY = ZoneInfo("America/New_York")


def draw_plan(root: Path) -> pd.DataFrame:
    rng = np.random.default_rng(SEED)
    calendar = MarketCalendar()
    full = [d for d in calendar.sessions(START, END) if not calendar.is_half_day(d)]
    by_month: dict[tuple[int, int], list[date]] = {}
    for d in full:
        by_month.setdefault((d.year, d.month), []).append(d)
    universe = pd.read_parquet(root / "universe" / "universe.parquet")
    rows = []
    for options in by_month.values():
        d = options[rng.integers(len(options))]
        latest = universe.loc[universe["effective_date"] <= d, "effective_date"].max()
        members = universe.loc[universe["effective_date"] == latest, "symbol"].to_numpy(str)
        for symbol in rng.choice(members, NAMES_A_DAY, replace=False):
            rows += [("large", str(symbol), d, slot) for slot in SLOTS]

    scan = pd.read_parquet(root / "features" / "events" / "opening_15m.parquet")
    store = EarningsStore(load_earnings_config().store_dir)
    events = earnings_events(store.read(pd.Timestamp(END, tz=NY) + pd.Timedelta(days=1)))
    mornings = pd.MultiIndex.from_arrays([events["ticker"].astype(str), events["tradable_session"]])
    scan = scan[scan["member"] & ~scan["flagged"] & scan.index.isin(mornings)]
    scan = scan[(scan["gap_k"] >= MIN_GAP) & (scan["rvol"] >= MIN_RVOL)]
    wanted = set(full)
    pool = sorted((str(s), d) for s, d in scan.index if d in wanted)
    for i in rng.choice(len(pool), min(IN_PLAY, len(pool)), replace=False):
        rows += [("in_play", *pool[i], slot) for slot in IN_PLAY_SLOTS]

    plan = pd.DataFrame(rows, columns=["group", "symbol", "session", "slot"])
    plan["adv"], plan["stress"] = "top100", False
    # random order: a run that stops early still leaves a balanced sample
    plan = plan.iloc[rng.permutation(len(plan))].reset_index(drop=True)
    plan.insert(0, "window", np.arange(len(plan)))
    return plan


def wait_if_blocked() -> None:
    """No collection 01:40-02:31 ET (nightly jobs) or 08:45-17:35 ET on a weekday (live services)."""
    now = datetime.now(NY)
    if (1, 40) <= (now.hour, now.minute) < (2, 31):
        time.sleep((now.replace(hour=2, minute=31, second=0) - now).total_seconds())
    elif (8, 45) <= (now.hour, now.minute) < (17, 35) and now.weekday() < 5:
        raise SystemExit("inside the 08:45-17:35 ET quiet period; run `collect` again later")


def collect(folder: Path) -> None:
    plan = pd.read_parquet(folder / "plan.parquet")
    parts = sorted(folder.glob("done-*.parquet"))
    done = set(pd.concat([pd.read_parquet(p) for p in parts])["window"]) if parts else set()
    todo = plan[~plan["window"].isin(done)]
    keys = load_secrets()
    limiter = IntervalLimiter(CALLS_PER_MINUTE / 60)
    http = AlpacaHttp(
        keys.require("alpaca_api_key"),
        keys.require("alpaca_secret_key"),
        limiter=limiter,  # type: ignore[arg-type]  # same interface as RateLimiter
        retries=6,
        timeout=60,
    )
    print(f"{len(done)} windows done, {len(todo)} to do", flush=True)
    for part, first in enumerate(range(0, len(todo), PART), start=len(parts)):
        quotes, finished = [], []
        for row in todo.iloc[first : first + PART].to_dict("records"):
            wait_if_blocked()
            before = http.calls
            start = pd.Timestamp(f"{row['session']} {row['slot']}", tz=NY).tz_convert("UTC")
            end = start + pd.Timedelta(seconds=SECONDS)
            params = {
                "start": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "end": end.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "feed": "sip",
                "sort": "asc",
                "limit": QUOTE_LIMIT,
            }
            page = http.get(f"{DATA_URL}/v2/stocks/{row['symbol']}/quotes", params)
            raw = page.get("quotes") or []
            stop = end
            if raw:
                q = pd.DataFrame(raw)
                q["t"] = pd.to_datetime(q["t"], utc=True, format="ISO8601")
                if page.get("next_page_token"):  # full page: the window ends at its last quote
                    stop = min(end, q["t"].iloc[-1])
                q["s"] = (q["t"] - start).dt.total_seconds()
                changed = (q[["bp", "ap"]] != q[["bp", "ap"]].shift()).any(axis=1)
                quotes.append(q.loc[changed, ["s", "bp", "ap", "bs", "as"]].assign(window=row["window"]))
            finished.append(
                {"window": row["window"], "raw": len(raw), "seconds": (stop - start).total_seconds()}
            )
            if http.calls - before > 1:
                limiter.interval = 60 / SLOW_CALLS_PER_MINUTE
                time.sleep(30)
        if quotes:
            pd.concat(quotes).to_parquet(folder / f"quotes-{part:04d}.parquet", index=False)
        pd.DataFrame(finished).to_parquet(folder / f"done-{part:04d}.parquet", index=False)
        print(f"{datetime.now(NY):%H:%M} {len(done) + first + len(finished)}/{len(plan)}", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("command", choices=["plan", "collect"])
    parser.add_argument("--dry-run", action="store_true", help="plan: print the counts, write nothing")
    args = parser.parse_args()
    system = load_system_config()
    if research_cutoff(date.today(), system.evaluator.research_cutoff_months) < END:
        raise SystemExit("END is past the research cutoff")
    folder = Path(system.data.root) / FOLDER
    if args.command == "collect":
        collect(folder)
        return 0
    if (folder / "plan.parquet").exists():
        raise SystemExit("a plan exists already; the sample is drawn once")
    plan = draw_plan(Path(system.data.root))
    days = plan.drop_duplicates(["group", "symbol", "session"])
    print(f"{len(plan)} windows = {len(plan)} calls, {len(plan) / CALLS_PER_MINUTE:.0f} minutes")
    print(days.groupby("group").agg({"symbol": ["size", "nunique"], "session": "nunique"}))
    if not args.dry_run:
        folder.mkdir(parents=True)
        plan.to_parquet(folder / "plan.parquet", index=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
