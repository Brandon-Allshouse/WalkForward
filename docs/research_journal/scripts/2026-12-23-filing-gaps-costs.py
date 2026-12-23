"""Trading costs of rule A in 2026-12-22-filing-gaps, and nothing else (its amendment of 2026-12-23).

Run with the main checkout as the working directory (it holds `data/` and the keys):

    python <this script> check     # made-up data with hand-computed answers; no files, no network
    python <this script> count     # events and what is still missing; no network, writes nothing
    python <this script> fetch     # half-spreads at 09:35, month by month; resumable, stops by the clock
    python <this script> report    # average costs and the verdict; no network

It never reads a closing price or a bar, and stores only half-spreads, not bids and asks. So no return,
price change or order by result can be computed from what it keeps. Quotes that the study's own `fetch` has
already stored are reused without a call. The manifest and registry databases are never opened.
"""

import importlib.util
import json
import sys
import tempfile
from collections.abc import Callable
from datetime import date
from pathlib import Path
from types import ModuleType

import numpy as np
import pandas as pd

from walkforward.data.bars import NY
from walkforward.data.reserve import OpenHalf

ENTRY = "2026-12-22-filing-gaps.py"
OWN = Path("data/filing_gaps_costs")
CALLS_PER_MINUTE = 90
EVENTS, MORNINGS = 2_832, 1_444  # rule A, as counted in the entry
LIMIT_BPS = 15.0  # stop above this average round trip of the events with a valid quote
MAX_MISSING = 0.10  # the entry's rule: with more, the study is unusable
KEY = ["session", "symbol"]
FROM_PLAN = [*KEY, "band", "use", "excess", "half_spread"]
STORED = [*KEY, "cost_in"]
FIELDS = {
    "events", "mornings", "missing", "missing_share", "missing_share_by_year", "missing_share_by_side",
    "round_trip_bps", "round_trip_2x_bps", "standard_error_bps", "buy_bps", "sell_bps", "median_bps",
    "round_trip_by_morning_bps", "round_trip_missing_at_worst_bps", "by_band_bps", "by_year_bps", "verdict",
}  # fmt: skip  # everything the report may say

Fetch = Callable[[date, list[str]], pd.DataFrame]


class OutOfTimeError(Exception):
    pass


def load_study() -> ModuleType:
    """The study's own script: its rule, folder, buy time and quote rule are used, not copied."""
    spec = importlib.util.spec_from_file_location("filing_gaps", Path(__file__).with_name(ENTRY))
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def rule_a(plan: pd.DataFrame, max_gap: float) -> pd.DataFrame:
    """Rule A's events. The size of the gap, known before the purchase, only selects; it isn't kept."""
    a = plan[(plan["use"] == "up") & (plan["excess"] <= max_gap)]
    return a[[*KEY, "band", "half_spread"]].sort_values(KEY).reset_index(drop=True)


def with_side(a: pd.DataFrame, is_reserved: Callable[[str], bool]) -> pd.DataFrame:
    """Side of the company reserve (SPEC 9.4). Only the bands mid and small are ever closed."""
    closed = a["symbol"].map(is_reserved).astype(bool) & (a["band"] != "large")
    return a.assign(side=np.where(closed, "reserved", "open"))


def events(study: ModuleType) -> pd.DataFrame:
    a = rule_a(pd.read_parquet(study.FOLDER / "plan.parquet", columns=FROM_PLAN), study.MAX_GAP)
    if (len(a), a["session"].nunique()) != (EVENTS, MORNINGS):
        raise SystemExit("the stored list doesn't hold the entry's 2,832 events on 1,444 mornings")
    half = OpenHalf.load()
    return with_side(a, lambda symbol: half.company(symbol)[1])


def half_spreads(quotes: pd.DataFrame) -> pd.DataFrame:
    """Cost of buying at the ask, as in the entry (ask over midpoint, less 1). Drops the prices themselves."""
    middle = (quotes["bid"] + quotes["ask"]) / 2
    return quotes.assign(cost_in=quotes["ask"] / middle - 1)[STORED].reset_index(drop=True)


# ---------------------------------------------------------------- download
def must_stop(now: pd.Timestamp) -> bool:
    """New York time: the backups (01:40 to 02:30), and weekdays from 08:40 to 16:30."""
    minute = now.hour * 60 + now.minute
    return 100 <= minute < 150 or (now.weekday() < 5 and 520 <= minute < 990)


def quote_source(study: ModuleType) -> Fetch:
    """The study's own search for the first valid quote from 09:35:00, at most 60 seconds later."""
    study.auction.CALLS_PER_MINUTE = CALLS_PER_MINUTE
    http = study.auction.client()
    found: list[Fetch] = []
    original = study.same.by_month
    study.same.by_month = lambda _name, one: found.append(one)
    try:
        study.same.fetch_quotes(http, study.SLOT)
    finally:
        study.same.by_month = original
    one = found[0]

    def ask(day: date, symbols: list[str]) -> pd.DataFrame:
        frame = one(day, symbols)
        print(day, http.calls, "calls", flush=True)
        return frame

    return ask


def collect(
    a: pd.DataFrame, folder: Path, theirs: Path, slot: str, source: Callable[[], Fetch],
    now: Callable[[], pd.Timestamp],
) -> None:  # fmt: skip
    """One file a month. A finished month is never asked again; an unfinished one leaves nothing behind."""
    folder.mkdir(parents=True, exist_ok=True)
    ask: Fetch | None = None
    for month, group in a.groupby(a["session"].str[:7]):
        path = folder / f"half-spreads-{month}.parquet"
        if path.exists():
            continue
        stored = theirs / f"quotes-{slot}-{month}.parquet"
        if stored.exists():
            frame = pd.read_parquet(stored, columns=[*KEY, "bid", "ask"]).merge(group[KEY], on=KEY)
        else:
            parts = []
            for t, day in group.groupby("session"):
                if must_stop(now()):
                    raise OutOfTimeError
                ask = ask or source()
                parts.append(ask(date.fromisoformat(str(t)), sorted(day["symbol"])))
            frame = pd.concat(parts, ignore_index=True)
        half_spreads(frame).to_parquet(path.with_suffix(".tmp"), index=False)
        path.with_suffix(".tmp").replace(path)


# ---------------------------------------------------------------- report
def summarise(a: pd.DataFrame, found: pd.DataFrame, worst: float) -> dict[str, object]:
    """Costs in bps, of the events with a valid quote: the rule doesn't buy the others.

    `worst` is what buying costs where no valid quote was found, for one figure of information.
    """
    x = a.merge(found[STORED], on=KEY, how="left", validate="one_to_one")
    missing = x["cost_in"].isna()
    x["buy"], x["sell"] = 1e4 * x["cost_in"], 1e4 * x["half_spread"]
    x["cost"] = x["buy"] + x["sell"]
    paid = x[~missing]
    mean = float(paid["cost"].mean())
    # events of one morning aren't independent: errors are added up by morning first
    error = float(np.sqrt(((paid["cost"] - mean).groupby(paid["session"]).sum() ** 2).sum()) / len(paid))
    if missing.mean() > MAX_MISSING:
        verdict = "unusable: too few quotes, so no main test"
    else:
        verdict = "still open, nothing proven" if mean <= LIMIT_BPS else "stop: too expensive"

    def by(values: pd.Series, names: pd.Series, digits: int) -> dict[str, float]:
        return {str(k): round(float(v), digits) for k, v in values.groupby(names).mean().items()}

    return {
        "events": len(x), "mornings": int(x["session"].nunique()),
        "missing": int(missing.sum()), "missing_share": float(missing.mean()),
        "missing_share_by_year": by(missing, x["session"].str[:4], 4),
        "missing_share_by_side": by(missing, x["side"], 4),
        "round_trip_bps": mean, "round_trip_2x_bps": 2 * mean, "standard_error_bps": error,
        "buy_bps": float(paid["buy"].mean()), "sell_bps": float(paid["sell"].mean()),
        "round_trip_by_morning_bps": float(paid.groupby("session")["cost"].mean().mean()),
        "median_bps": float(paid["cost"].median()),
        "round_trip_missing_at_worst_bps": float((x["buy"].fillna(1e4 * worst) + x["sell"]).mean()),
        "by_band_bps": by(paid["cost"], paid["band"], 1),
        "by_year_bps": by(paid["cost"], paid["session"].str[:4], 1),
        "verdict": verdict,
    }  # fmt: skip


def report(a: pd.DataFrame, folder: Path, worst: float) -> dict[str, object]:
    months = sorted(set(a["session"].str[:7]))
    files = [folder / f"half-spreads-{m}.parquet" for m in months]
    lacking = sum(not f.exists() for f in files)
    if lacking:
        raise SystemExit(f"{lacking} of {len(months)} months are missing: run fetch first")
    out = summarise(a, pd.concat([pd.read_parquet(f) for f in files], ignore_index=True), worst)
    assert set(out) == FIELDS
    (folder / "report.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    return out


# ---------------------------------------------------------------- check
def made_up() -> tuple[pd.DataFrame, pd.DataFrame]:
    plan = pd.DataFrame(
        [("2024-01-03", "X", "mid", "up", 0.03, 0.0006), ("2024-01-03", "Y", "small", "up", 0.15, 0.0008),
         ("2024-02-05", "X", "mid", "up", 0.05, 0.0006), ("2024-02-05", "BIG", "mid", "up", 0.151, 0.0006),
         ("2024-02-05", "LOW", "mid", "down", -0.05, 0.0006)], columns=FROM_PLAN)  # fmt: skip
    quotes = pd.DataFrame(
        [("2024-01-03", "X", 99.9, 100.1), ("2024-01-03", "Y", 49.9, 50.1),
         ("2024-02-05", "X", 99.95, 100.05)],
        columns=[*KEY, "bid", "ask"])  # fmt: skip
    return plan, quotes


def made_up_events(plan: pd.DataFrame) -> pd.DataFrame:
    return with_side(rule_a(plan, 0.15), lambda symbol: symbol == "Y")


def check_numbers() -> None:
    plan, quotes = made_up()
    a = made_up_events(plan)
    assert a["symbol"].tolist() == ["X", "Y", "X"]  # exactly 15% is in, 15.1% and gap-downs are not
    out = summarise(a, half_spreads(quotes), 0.025)
    # 0.1 on 100 is 10 bps, 0.1 on 50 is 20, 0.05 on 100 is 5; selling 6, 8, 6
    assert np.isclose(out["buy_bps"], 35 / 3)
    assert np.isclose(out["round_trip_bps"], (16 + 28 + 11) / 3)
    assert np.isclose(out["round_trip_2x_bps"], 2 * 55 / 3)
    assert np.isclose(out["round_trip_by_morning_bps"], (22 + 11) / 2)
    m = 55 / 3
    assert np.isclose(out["standard_error_bps"], np.hypot(16 + 28 - 2 * m, 11 - m) / 3)
    assert out["verdict"] == "stop: too expensive"
    assert out["by_band_bps"] == {"mid": 13.5, "small": 28.0}

    # the rule doesn't buy without a valid quote: such events count as missing, not in the average
    many = pd.DataFrame({"session": [f"2024-01-{d:02d}" for d in range(1, 21)], "symbol": "X", "band": "mid",
                         "half_spread": 0.0005, "side": ["open", "reserved"] * 10})  # fmt: skip
    found = many[KEY].assign(cost_in=0.0005)
    assert summarise(many, found, 0.025)["verdict"] == "still open, nothing proven"
    lost = summarise(many, found.iloc[2:].assign(cost_in=[0.0007] + [0.0005] * 17), 0.025)
    assert lost["missing"] == 2  # exactly 10% is still usable
    assert np.isclose(lost["round_trip_bps"], (17 * 10 + 12) / 18)
    assert np.isclose(lost["buy_bps"], (17 * 5 + 7) / 18)
    assert np.isclose(lost["round_trip_missing_at_worst_bps"], (17 * 10 + 12 + 2 * 255) / 20)  # above 15
    assert lost["verdict"] == "still open, nothing proven"  # and yet it doesn't decide
    assert lost["missing_share_by_year"] == {"2024": 0.1}
    assert lost["missing_share_by_side"] == {"open": 0.1, "reserved": 0.1}
    uneven = summarise(many, found.iloc[[0, *range(2, 20)]], 0.025)
    assert uneven["missing_share_by_side"] == {"open": 0.0, "reserved": 0.1}
    sides = pd.DataFrame({"symbol": ["R", "R", "O"], "band": ["mid", "large", "small"]})
    assert with_side(sides, lambda s: s == "R")["side"].tolist() == ["reserved", "open", "open"]
    assert str(summarise(many, found.iloc[3:], 0.025)["verdict"]).startswith("unusable")
    line = found.assign(cost_in=0.00099)
    assert summarise(many, line, 0.025)["verdict"] == "still open, nothing proven"
    assert summarise(many, found.assign(cost_in=0.00101), 0.025)["verdict"] == "stop: too expensive"


def check_no_result() -> None:
    """Neither the files nor the report hold a price, a price change or anything ordered by one."""
    plan, quotes = made_up()
    kept = half_spreads(quotes)
    assert list(kept.columns) == STORED
    assert list(rule_a(plan, 0.15).columns) == [*KEY, "band", "half_spread"]
    before = summarise(made_up_events(plan), kept, 0.025)
    assert set(before) == FIELDS
    words = ("return", "gain", "edge", "price", "gap", "excess", "gross", "net", "profit", "close", "symbol")
    assert not [f for f in [*FIELDS, "cost_in"] if any(w in f for w in words)]
    # prices moved by any factor, other gap sizes: the same report
    moved = quotes.assign(bid=quotes["bid"] * [1.5, 0.4, 3.0], ask=quotes["ask"] * [1.5, 0.4, 3.0])
    after = summarise(
        made_up_events(plan.assign(excess=[0.14, 0.02, 0.021, 0.3, -0.1])), half_spreads(moved), 0.025
    )
    for name, value in before.items():
        same = np.isclose(value, after[name]) if isinstance(value, float) else value == after[name]
        assert same, name


def check_download() -> None:
    plan, quotes = made_up()
    a = made_up_events(plan)
    night, late = pd.Timestamp("2026-12-24 05:00"), pd.Timestamp("2026-12-24 08:40")
    asked: list[tuple[str, list[str]]] = []

    def ask(day: date, symbols: list[str]) -> pd.DataFrame:
        asked.append((str(day), symbols))
        return quotes[(quotes["session"] == str(day)) & quotes["symbol"].isin(symbols)]

    with tempfile.TemporaryDirectory() as name:
        own, theirs = Path(name) / "own", Path(name) / "theirs"
        theirs.mkdir()
        clock = iter([night, late])
        try:
            collect(a, own, theirs, "0935", lambda: ask, lambda: next(clock))
            raise AssertionError("it should have stopped")
        except OutOfTimeError:
            pass
        assert [f.name for f in own.iterdir()] == ["half-spreads-2024-01.parquet"]  # January is kept
        try:
            report(a, own, 0.025)
            raise AssertionError("no report on part of the months")
        except SystemExit:
            pass
        collect(a, own, theirs, "0935", lambda: ask, lambda: night)
        assert asked == [("2024-01-03", ["X", "Y"]), ("2024-02-05", ["X"])]  # nothing asked twice
        first = report(a, own, 0.025)
        assert set(json.loads((own / "report.json").read_text(encoding="utf-8"))) == FIELDS
        assert all(list(pd.read_parquet(f).columns) == STORED for f in own.glob("*.parquet"))

        # quotes the study has stored: no call, not even a connection, and other stocks' rows are dropped
        other = pd.DataFrame([("2024-01-03", "Z", 1.0, 1.01)], columns=quotes.columns)
        everything = pd.concat([quotes, other])
        for month, group in everything.groupby(everything["session"].str[:7]):
            group.to_parquet(theirs / f"quotes-0935-{month}.parquet")

        def never() -> Fetch:
            raise AssertionError("no call is needed")

        again = Path(name) / "again"
        collect(a, again, theirs, "0935", never, lambda: late)
        assert report(a, again, 0.025) == first


def check_clock() -> None:
    assert not must_stop(pd.Timestamp("2026-12-24 08:39"))
    assert must_stop(pd.Timestamp("2026-12-24 08:40"))
    assert must_stop(pd.Timestamp("2026-12-24 16:29"))
    assert not must_stop(pd.Timestamp("2026-12-24 16:30"))
    assert must_stop(pd.Timestamp("2026-12-26 01:45"))  # backups, on a Saturday too
    assert not must_stop(pd.Timestamp("2026-12-26 11:00"))


def check_quote_rule() -> None:
    """The study's own search is used: buy time, one call for all, then one by one; at most 90 a minute."""
    study = load_study()
    assert study.SLOT == "0935"
    params: list[dict[str, object]] = []

    def quote(bid: float, ask: float) -> dict[str, object]:
        return {"t": "2024-01-03T14:35:01Z", "bp": bid, "ap": ask}

    class Http:
        calls = 0

        def pages(self, _url: str, p: dict[str, object]) -> list[dict[str, object]]:
            params.append(p)
            return [{"quotes": {"X": [quote(0, 10), quote(9.99, 10.01)], "Y": [quote(9, 10)]}}]

        def get(self, _url: str, p: dict[str, object]) -> dict[str, object]:
            params.append(p)
            return {"quotes": [quote(9, 10)]}  # 10% apart: not valid, so Y stays without a quote

    study.auction.client = Http
    original = study.same.by_month
    got = quote_source(study)(date(2024, 1, 3), ["X", "Y"])
    assert study.same.by_month is original
    assert study.auction.CALLS_PER_MINUTE == CALLS_PER_MINUTE == 90
    assert got[[*KEY, "bid", "ask"]].to_numpy().tolist() == [["2024-01-03", "X", 9.99, 10.01]]
    assert [p["start"] for p in params] == ["2024-01-03T14:35:00Z"] * 2
    assert [p["end"] for p in params] == ["2024-01-03T14:35:05Z", "2024-01-03T14:36:00Z"]


def count(a: pd.DataFrame, study: ModuleType) -> None:
    months = a.groupby(a["session"].str[:7])["session"].nunique()
    done = [m for m in months.index if (OWN / f"half-spreads-{m}.parquet").exists()]
    stored = [m for m in months.index if (study.FOLDER / f"quotes-{study.SLOT}-{m}.parquet").exists()]
    calls = int(months.drop([*{*done, *stored}]).sum())
    print(len(a), "events,", a["session"].nunique(), "mornings,", len(months), "months;", len(done), "done,",
          len(stored), "stored by the study; calls still needed at least:", calls)  # fmt: skip
    print("a year:", a.groupby(a["session"].str[:4]).size().to_dict())


def main() -> None:
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "check":
        check_numbers()
        check_no_result()
        check_download()
        check_clock()
        check_quote_rule()
        print("ok")
        return
    if command not in {"count", "fetch", "report"}:
        raise SystemExit(__doc__)
    study = load_study()
    a = events(study)
    if command == "count":
        count(a, study)
    elif command == "report":
        print(json.dumps(report(a, OWN, study.same.MAX_SPREAD / 2), indent=1))
    else:
        try:
            collect(
                a, OWN, study.FOLDER, study.SLOT, lambda: quote_source(study), lambda: pd.Timestamp.now(tz=NY)
            )
        except OutOfTimeError:
            raise SystemExit("stopped by the clock: run it again later, finished months are kept") from None
        print("complete")


if __name__ == "__main__":
    main()
