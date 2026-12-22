"""SIP quotes and trades around the lean 30-minute model's trades (journal 2026-12-22-passive-orders).

Run with the main checkout as the working directory (it holds `data/`, `experiments/` and the keys):

    python <this script> plan      # offline: writes the signals and the random order of their sessions
    python <this script> collect   # network, resumable; stops at a session boundary at --until

Reads the trades' time, symbol and session, never their returns. Market data only: no orders, no registry.
"""

import argparse
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from walkforward.config import load_system_config
from walkforward.data.ratelimit import IntervalLimiter
from walkforward.data.sources.alpaca import DATA_URL, AlpacaHttp
from walkforward.research.splits import research_cutoff
from walkforward.secrets import load_secrets

RUN = "20261222-075334-efe487a6"
MODEL = "ridge_30m_lean-20261218-023009-fd0478b1"
FOLDER = "passive_orders"
SEED = 20261222
NY = ZoneInfo("America/New_York")

# the pre-registered clock, in seconds after the end of the decision bar (or after the planned exit)
QUOTE_AT = 5
LIVE_FROM = 6
CANCEL_AT = 5 * 60 + 6
CROSS_AT = CANCEL_AT + 1
MAX_QUOTE_AGE = 5 * 60

QUOTES_A_CALL = 10  # the newest ones; the first usable of them is the standing quote
FIRST_PAGE, LATER_PAGES = 3000, 10_000
CALLS_PER_MINUTE = 58
REGULAR = {"", " ", "@", "E", "F"}  # regular sale, automatic execution, intermarket sweep
OFF_EXCHANGE = "D"
SIGNALS_A_PART = 50


def seconds(n: float) -> pd.Timedelta:
    return pd.Timedelta(seconds=n)


def iso(stamp: pd.Timestamp) -> str:
    return stamp.tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%SZ")


def draw_plan(runs: Path) -> pd.DataFrame:
    trades = pd.read_parquet(runs / RUN / "trades.parquet", columns=["timestamp", "symbol", "session"])
    predictions = pd.read_parquet(
        Path("experiments/models") / MODEL / "predictions.parquet", columns=["label_end"]
    )
    at = pd.MultiIndex.from_arrays([trades["timestamp"], trades["symbol"]])
    plan = trades.assign(
        signal=np.arange(len(trades)),
        decided=pd.DatetimeIndex(trades["timestamp"]) + pd.Timedelta(minutes=1),
        exit=pd.DatetimeIndex(predictions["label_end"].reindex(at)),
    )
    if plan["exit"].isna().any() or not (plan["exit"] - plan["decided"] == pd.Timedelta(minutes=30)).all():
        raise SystemExit("a trade does not end 30 minutes after its entry")
    days = np.array(sorted(set(plan["session"])))
    rank = dict(zip(np.random.default_rng(SEED).permutation(days), range(len(days)), strict=True))
    plan["day_rank"] = plan["session"].map(rank)
    return plan.sort_values(["day_rank", "signal"]).reset_index(drop=True)


def standing_quote(http: AlpacaHttp, symbol: str, at: pd.Timestamp, name: str) -> dict[str, Any]:
    """The last usable quote at `at` (rule 1), as columns prefixed with `name`; NaN when there is none."""
    params = {
        "start": iso(at - seconds(MAX_QUOTE_AGE)),
        "end": iso(at),
        "feed": "sip",
        "sort": "desc",
        "limit": QUOTES_A_CALL,
    }
    for q in http.get(f"{DATA_URL}/v2/stocks/{symbol}/quotes", params).get("quotes") or []:
        if q["bp"] > 0 and q["ap"] >= q["bp"]:
            return {f"{name}_bid": q["bp"], f"{name}_ask": q["ap"], f"{name}_t": q["t"]}
    return {f"{name}_bid": np.nan, f"{name}_ask": np.nan, f"{name}_t": None}


def is_regular(conditions: list[str] | None, venue: str) -> bool:
    return venue != OFF_EXCHANGE and set(conditions or []) <= REGULAR


def wait_for_fill(
    http: AlpacaHttp, symbol: str, limit: float, live: pd.Timestamp, cancel: pd.Timestamp
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """The first regular print strictly below `limit` (rule 3), and every print at or below it until then."""
    params: dict[str, Any] = {"start": iso(live), "end": iso(cancel), "feed": "sip", "sort": "asc"}
    seen: list[dict[str, Any]] = []
    prints, token = 0, None
    while True:
        page = http.get(
            f"{DATA_URL}/v2/stocks/{symbol}/trades",
            {**params, "limit": LATER_PAGES if token else FIRST_PAGE}
            | ({"page_token": token} if token else {}),
        )
        for p in page.get("trades") or []:
            prints += 1
            if p["p"] > limit:
                continue
            regular = is_regular(p.get("c"), p["x"])
            seen.append({"t": p["t"], "p": p["p"], "s": p["s"], "x": p["x"], "c": "".join(p.get("c") or []),
                         "regular": regular})  # fmt: skip
            if regular and p["p"] < limit:
                return {"fill_t": p["t"], "fill_print": p["p"], "prints": prints}, seen
        token = page.get("next_page_token")
        if not token:
            return {"fill_t": None, "fill_print": np.nan, "prints": prints}, seen


def fetch_signal(
    http: AlpacaHttp, symbol: str, decided: pd.Timestamp, exit_: pd.Timestamp
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    row = standing_quote(http, symbol, decided + seconds(QUOTE_AT), "entry")
    row |= standing_quote(http, symbol, exit_ + seconds(QUOTE_AT), "exit")
    seen: list[dict[str, Any]] = []
    if row["entry_bid"] > 0:
        found, seen = wait_for_fill(
            http, symbol, row["entry_bid"], decided + seconds(LIVE_FROM), decided + seconds(CANCEL_AT)
        )
        row |= found
        if found["fill_t"] is None:
            row |= standing_quote(http, symbol, decided + seconds(CROSS_AT), "cross")
    return row, seen


def collect(folder: Path, until: str) -> None:
    plan = pd.read_parquet(folder / "plan.parquet")
    parts = sorted(folder.glob("signals-*.parquet"))
    done = (
        set(pd.concat([pd.read_parquet(p, columns=["signal"]) for p in parts])["signal"]) if parts else set()
    )
    todo = plan[~plan["signal"].isin(done)]
    keys = load_secrets()
    http = AlpacaHttp(
        keys.require("alpaca_api_key"),
        keys.require("alpaca_secret_key"),
        limiter=IntervalLimiter(CALLS_PER_MINUTE / 60),  # type: ignore[arg-type]  # same interface
        retries=6,
    )
    print(f"{len(done)} signals done, {len(todo)} to do", flush=True)
    rows: list[dict[str, Any]] = []
    prints: list[dict[str, Any]] = []
    part, previous = len(parts), None

    def save() -> None:
        nonlocal part
        if rows:
            pd.DataFrame(prints).to_parquet(folder / f"prints-{part:04d}.parquet", index=False)
            pd.DataFrame(rows).to_parquet(
                folder / f"signals-{part:04d}.parquet", index=False
            )  # last: marks done
            print(
                f"{datetime.now(NY):%H:%M} {len(done) + len(rows)}/{len(plan)}, {http.calls} calls",
                flush=True,
            )
            done.update(r["signal"] for r in rows)
            rows.clear()
            prints.clear()
            part += 1

    for signal in todo.to_dict("records"):
        now = datetime.now(NY)
        if signal["session"] != previous and f"{now:%H:%M}" >= until:
            save()
            print("stopped at the time limit")
            return
        previous = signal["session"]
        row, seen = fetch_signal(http, signal["symbol"], signal["decided"], signal["exit"])
        rows.append({"signal": signal["signal"], **row})
        prints += [{"signal": signal["signal"], **p} for p in seen]
        if len(rows) >= SIGNALS_A_PART:
            save()
    save()


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("command", choices=["plan", "collect"])
    parser.add_argument("--until", default="06:20", help="HH:MM New York: start no new session after this")
    args = parser.parse_args()
    system = load_system_config()
    folder = Path(system.data.root) / FOLDER
    if args.command == "collect":
        collect(folder, args.until)
        return 0
    if (folder / "plan.parquet").exists():
        raise SystemExit("a plan exists already; the order is drawn once")
    plan = draw_plan(system.research.runs_dir)
    if max(plan["session"]) > research_cutoff(date.today(), system.evaluator.research_cutoff_months):
        raise SystemExit("a trade is past the research cutoff")
    folder.mkdir(parents=True)
    plan.to_parquet(folder / "plan.parquet", index=False)
    print(f"{len(plan)} signals on {plan['session'].nunique()} sessions")
    return 0


if __name__ == "__main__":
    sys.exit(main())
