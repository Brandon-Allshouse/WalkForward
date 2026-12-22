"""Earnings drift in mid and small caps (journal 2026-12-21-small-cap-earnings-drift): data gate and rule 4.

Run from the main checkout (reads caches offline, no new trials). Rules 1 and 5: the `runs` command of
2026-12-21-small-cap-reversal.py.

    python <this script> gate <band>   # members with a company and a filing, delisted v live (no prices)
    python <this script> excess <band>    # rule 4, without the strategy's or the engine's code
"""

import argparse
import json
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from walkforward.config import load_system_config
from walkforward.data import service
from walkforward.data.bars import NY, Feed, Timeframe
from walkforward.data.earnings import EarningsStore, load_earnings_config
from walkforward.data.universe import tradable_on
from walkforward.research.splits import research_cutoff
from walkforward.strategies.earnings_drift import earnings_events

START, OOS, END = date(2016, 5, 2), date(2018, 5, 2), date(2026, 6, 18)
HOLD, MIN_PRICE, MIN_REACTION = 4, 10.0, 0.03
MARKET = "SPY"


def filings(config: str) -> pd.DataFrame:
    store = EarningsStore(load_earnings_config(Path(config)).store_dir)
    return store.read(pd.Timestamp(f"{END} 23:59", tz=NY).tz_convert("UTC"))


def gate(band: str, config: str) -> None:
    """By year: of the names that were members, how many have a mapped company and an Item 2.02 filing."""
    ctx = service.bind_universe(
        service.open_data(load_system_config(), None, offline=True), f"us_broad:{band}"
    )
    uni = pd.read_parquet(service.universe_path(ctx))
    uni = uni[(uni["effective_date"] >= START) & (uni["effective_date"] <= END)]
    lives = pd.read_parquet("data/universe/us_broad/lives.parquet")
    last = lives.groupby("symbol")["end"].max()
    store = EarningsStore(load_earnings_config(Path(config)).store_dir)
    companies = store.tickers()
    mapped = set(companies.loc[companies["cik"].notna(), "ticker"])
    f = filings(config)
    filed = set(zip(f["ticker"], pd.DatetimeIndex(f["acceptance_at"]).tz_convert(NY).year, strict=True))
    m = pd.DataFrame(
        {"symbol": uni["symbol"], "year": [d.year for d in uni["effective_date"]]}
    ).drop_duplicates()
    m["dead"] = [last.get(s, END) < END for s in m["symbol"]]
    m["mapped"] = m["symbol"].isin(mapped)
    m["filed"] = [k in filed for k in zip(m["symbol"], m["year"], strict=True)]
    names = m.drop_duplicates("symbol")
    dead = names[names["dead"]]
    print(
        json.dumps(
            {"band": band, "names": len(names), "delisted": len(dead), "mapped": dead["mapped"].mean()}
        )
    )
    table = m.groupby(["year", "dead"])["filed"].agg(["mean", "size"]).unstack("dead")
    table[("gap", "")] = table[("mean", True)] - table[("mean", False)]
    print(table.round(3).to_string())
    recent = m[m["year"].between(2018, 2025)].groupby("dead")["filed"].mean()
    ok = dead["mapped"].mean() >= 0.9 and abs(recent[True] - recent[False]) <= 0.10
    shares = f"delisted {recent[True]:.1%}, live {recent[False]:.1%}"
    print(f"2018-2025 with a filing: {shares}; gate {'met' if ok else 'MISSED'}")


def clustered_t(x: pd.Series, by: pd.Series) -> float:
    """t of a mean with errors clustered by session."""
    u = (x - x.mean()).groupby(by).sum()
    g = len(u)
    return float(x.sum() / np.sqrt((u**2).sum() * g / (g - 1)))


def excess(band: str, config: str) -> None:
    system = load_system_config()
    if research_cutoff(date.today(), system.evaluator.research_cutoff_months) < END:
        raise SystemExit("END is past the research cutoff")
    ctx = service.bind_universe(service.open_data(system, None, offline=True), f"us_broad:{band}")
    members_all = service.resolve_symbols(ctx, f"us_broad:{band}")
    symbols = sorted({*members_all, MARKET})
    days = ctx.calendar.sessions(START, END)

    def closes(adjusted: bool) -> pd.DataFrame:
        extra = {"adjusted": True, "actions": ctx.actions} if adjusted else {}
        b = ctx.cache.get_bars(symbols, START, END, Timeframe.DAY1, feed=Feed.SIP, offline=True, **extra)
        w = b[b["volume"] > 0]["close"].unstack("symbol")
        w.index = pd.DatetimeIndex(w.index).tz_convert(NY).date
        return w.reindex(days)

    c, raw = closes(True), closes(False)
    reaction = c / c.shift(1) - 1
    reaction = reaction.sub(reaction[MARKET], axis=0)
    settled = pd.DataFrame(np.nan, index=c.index, columns=c.columns)
    endings = service.load_endings(ctx)
    assert endings is not None
    for s, last, loss in zip(endings["symbol"], endings["last_session"], endings["loss"], strict=True):
        if s in c.columns and START <= last < END:
            i = days.index(last)
            settled.iloc[i + 1 : i + 2 + HOLD, settled.columns.get_loc(s)] = c.at[last, s] * (1 - loss)
    entry = c.shift(-1)  # T + 1's close
    forward = settled.combine_first(c).ffill(limit=HOLD).shift(-1 - HOLD) / entry - 1

    actions = ctx.actions.read(symbols)
    ex: dict[str, set[date]] = {}
    for s, d in zip(actions["symbol"], actions["ex_date"], strict=True):
        ex.setdefault(str(s), set()).add(d)
    uni = pd.read_parquet(service.universe_path(ctx))
    exclusion = system.universe.corporate_action_exclusion_days
    known = set(c.columns)
    events = earnings_events(filings(config))
    by_session = (
        events.groupby("tradable_session")["ticker"].apply(lambda t: list(dict.fromkeys(t))).to_dict()
    )
    rows = []
    for t in days[1 : -1 - HOLD]:
        names = by_session.get(t)
        if not names:
            continue
        eligible = [s for s in tradable_on(uni, t, ctx.calendar, ex, exclusion) if s in known]
        priced = raw.loc[t, eligible]
        eligible = list(priced.index[priced >= MIN_PRICE])
        average = forward.loc[t, eligible].mean()
        for s in set(names) & set(eligible):
            r, f = reaction.at[t, s], forward.at[t, s]
            if np.isfinite(r) and np.isfinite(f):
                rows.append((t, s, r, f * 1e4, (f - average) * 1e4))
    df = pd.DataFrame(rows, columns=["session", "symbol", "reaction", "gross", "excess"])
    print(json.dumps({"band": band, "events": len(df)}))
    for period, part in (("full", df), ("oos", df[df["session"] >= OOS])):
        picks, rest = part[part["reaction"] >= MIN_REACTION], part[part["reaction"] < MIN_REACTION]
        for name, x in (("picks", picks), ("other events", rest)):
            print(
                f"  {period:4} {name:12} n {len(x):6} gross {x['gross'].mean():7.1f} bps"
                f"  excess {x['excess'].mean():7.1f}"
                f"  median {x['excess'].median():7.1f}  t {clustered_t(x['excess'], x['session']):5.2f}"
            )
    picks = df[df["reaction"] >= MIN_REACTION]
    print(
        picks.groupby([d.year for d in picks["session"]])["excess"]
        .agg(["size", "mean"])
        .round(1)
        .T.to_string()
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("cmd", choices=["gate", "excess"])
    p.add_argument("band", choices=["large", "mid", "small"])
    p.add_argument(
        "--config", default=str(Path(__file__).parents[3] / "configs" / "earnings_broad_store.yaml")
    )
    a = p.parse_args()
    (gate if a.cmd == "gate" else excess)(a.band, a.config)
