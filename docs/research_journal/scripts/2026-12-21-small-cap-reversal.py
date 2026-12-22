"""Reversal in mid and small caps (journal 2026-12-21-small-cap-reversal): rules 4 and 5, and run statistics.

Run from the main checkout (reads the bar cache offline and experiments/runs read-only; no new trials):

    python <this script> excess <band> [--out FILE]      # rule 4, without the strategy's or the engine's code
    python <this script> runs <run id> [<run id> ...]    # rules 1 and 5 from stored runs

`excess`: at every close t, the 10 eligible names with the worst 3-session return, against all eligible names.
Gross forward return over 3 sessions, `open` (t+1's open to t+4's open) and `close` (t+1's close to t+4's).
A name that stops trading in between is worth its last close less the ending's loss.
"""

import argparse
import importlib.util
import json
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from walkforward.config import load_system_config
from walkforward.data import service
from walkforward.data.bars import NY, Feed, Timeframe
from walkforward.data.universe import tradable_on
from walkforward.research.phases import load_run
from walkforward.research.splits import research_cutoff

START, OOS, END = date(2016, 4, 1), date(2018, 5, 2), date(2026, 6, 18)
LOOKBACK, HOLD, N, MIN_PRICE = 3, 3, 10, 10.0
EXCLUSION = 3  # sessions after a corporate action, as in the configs (journal, amended 23:40)
HARSH_LOSS = 0.60  # rule 5b: unexplained endings, instead of the table's loss
RUNS = Path("experiments/runs")


def nw_t(x: pd.Series, lags: int = 5) -> float:
    """Newey-West t of a mean."""
    u = (x - x.mean()).to_numpy()
    n = len(u)
    s = u @ u + 2 * sum((1 - k / (lags + 1)) * (u[k:] @ u[:-k]) for k in range(1, lags + 1))
    return float(x.mean() / (np.sqrt(s) / n))


def paired_t(s: pd.Series, b: pd.Series) -> float:
    """t of the daily difference to the benchmark scaled to the strategy's volatility."""
    d = s - b * s.std() / b.std()
    return float(d.mean() / d.std() * np.sqrt(len(d)))


def sharpe(s: pd.Series) -> float:
    return float(s.mean() / s.std() * np.sqrt(252))


def excess(band: str, out: Path | None) -> None:
    system = load_system_config()
    if research_cutoff(date.today(), system.evaluator.research_cutoff_months) < END:
        raise SystemExit("END is past the research cutoff")
    spec = f"us_broad:{band}"
    ctx = service.bind_universe(service.open_data(system, None, offline=True), spec)
    symbols = service.resolve_symbols(ctx, spec)
    days = ctx.calendar.sessions(START, END)

    def wide(adjusted: bool, *fields: str) -> list[pd.DataFrame]:
        extra = {"adjusted": True, "actions": ctx.actions} if adjusted else {}
        b = ctx.cache.get_bars(symbols, START, END, Timeframe.DAY1, feed=Feed.SIP, offline=True, **extra)
        b = b[b["volume"] > 0]
        tables = []
        for field in fields:
            w = b[field].unstack("symbol")
            w.index = pd.DatetimeIndex(w.index).tz_convert(NY).date
            tables.append(w.reindex(days))
        return tables

    o, c = wide(True, "open", "close")
    (raw,) = wide(False, "close")
    signal = c / c.shift(LOOKBACK) - 1
    # value of a holding after a ticker's end: its last close less the loss, until the ticker trades again
    settled = pd.DataFrame(np.nan, index=c.index, columns=c.columns)
    endings = service.load_endings(ctx)
    assert endings is not None
    for s, last, loss in zip(endings["symbol"], endings["last_session"], endings["loss"], strict=True):
        if s in c.columns and START <= last < END:
            i = days.index(last)
            settled.iloc[i + 1 : i + 2 + HOLD, settled.columns.get_loc(s)] = c.at[last, s] * (1 - loss)
    forward = {}
    for name, price in (("open", o), ("close", c)):
        entry, exit_ = price.shift(-1), settled.combine_first(price).ffill(limit=HOLD).shift(-1 - HOLD)
        forward[name] = (exit_ / entry - 1).where(price.shift(-1).notna())
    actions = ctx.actions.read(symbols)
    ex: dict[str, set[date]] = {}
    for s, d in zip(actions["symbol"], actions["ex_date"], strict=True):
        ex.setdefault(str(s), set()).add(d)
    uni = pd.read_parquet(service.universe_path(ctx))
    known = set(signal.columns)
    rows = []
    for t in days[LOOKBACK : -1 - HOLD]:
        members = [s for s in tradable_on(uni, t, ctx.calendar, ex, EXCLUSION) if s in known]
        x = signal.loc[t, members][raw.loc[t, members] >= MIN_PRICE].dropna()
        if len(x) < 2 * N:
            continue
        picks = x.sort_values(kind="stable").index[:N]
        row: dict[str, object] = {"session": t, "n": len(x)}
        for name, f in forward.items():
            row[f"{name}_picks"] = f.loc[t, picks].mean() * 1e4
            row[f"{name}_all"] = f.loc[t, x.index].mean() * 1e4
        rows.append(row)
    df = pd.DataFrame(rows).set_index("session")
    for name in forward:
        df[f"{name}_excess"] = df[f"{name}_picks"] - df[f"{name}_all"]
    if out is not None:
        df.to_parquet(out)
    for period, part in (("full", df), ("oos", df[df.index >= OOS])):
        print(json.dumps({"band": band, "period": period, "sessions": len(part), "names": part["n"].mean()}))
        for col in df.columns.drop("n"):
            v = part[col].dropna()
            print(f"  {col:14} mean {v.mean():8.2f} bps  median {v.median():8.2f}  NW t {nw_t(v):6.2f}")
    print(df.filter(like="excess").groupby([d.year for d in df.index]).mean().round(1).to_string())


def adjusted_returns(run: str, jumps: pd.DataFrame, endings: pd.DataFrame) -> dict[str, pd.Series]:
    """The run's daily returns: as stored, without trades touching a split-like jump (rule 5a), and with
    the harsher loss on unexplained endings (5b). Each trade's change is booked on its exit session."""
    s: pd.Series = load_run(run, RUNS)["strategy"]
    equity = pd.read_parquet(RUNS / run / "daily_equity.parquet")["strategy"]
    index = [pd.Timestamp(d).date() for d in s.index]
    level = pd.Series(equity.to_numpy()[-len(s) :], index=index)
    trades = pd.read_parquet(RUNS / run / "trades.parquet")
    entry = [pd.Timestamp(t).tz_convert(NY).date() for t in trades["entry_time"]]
    exit_ = [pd.Timestamp(t).tz_convert(NY).date() for t in trades["exit_time"]]
    splits = jumps[jumps["split_like"]].groupby("symbol")["day"].apply(list).to_dict()
    ends = endings[endings["cause"] == "unexplained"].groupby("symbol")["last_session"].apply(list).to_dict()
    table_loss = float(endings.loc[endings["cause"] == "unexplained", "loss"].max())
    without, harsher = pd.Series(0.0, index=index), pd.Series(0.0, index=index)
    touched = hit = 0
    for i, (sym, a, b) in enumerate(zip(trades["symbol"], entry, exit_, strict=True)):
        if b not in without.index:
            continue
        if any((a - d).days <= 2 * LOOKBACK + 1 and d <= b for d in splits.get(sym, [])):
            without[b] -= trades["pnl"].iloc[i]
            touched += 1
        mine = any(0 < (b - d).days <= 7 for d in ends.get(sym, []))  # settled on the session after the last
        if trades["exit_reason"].iloc[i] == "delisted" and mine:
            last = trades["exit_price"].iloc[i] / (1 - table_loss)
            harsher[b] -= trades["quantity"].iloc[i] * last * (HARSH_LOSS - table_loss)
            hit += 1
    print(json.dumps({"run": run, "split_like_trades": touched, "unexplained_endings": hit}))
    base = pd.Series(s.to_numpy(), index=index)
    return {"stored": base, "5a": base + without / level, "5b": base + harsher / level}


def runs(ids: list[str]) -> None:
    folder = Path("data/universe/us_broad")
    jumps, endings = (pd.read_parquet(folder / f"{n}.parquet") for n in ("jumps", "endings"))
    for run in ids:
        b = load_run(run, RUNS)["benchmark"]
        spy = pd.Series(b.to_numpy(), index=[pd.Timestamp(d).date() for d in b.index])
        for name, s in adjusted_returns(run, jumps, endings).items():
            print(f"  {name:7} Sharpe {sharpe(s):6.2f}, SPY {sharpe(spy):5.2f}, t {paired_t(s, spy):6.2f}")
        t = pd.read_parquet(RUNS / run / "trades.parquet")
        by = t.groupby("exit_reason")["pnl"].agg(["size", "sum"]).round(0)
        notional = (t["quantity"] * t["entry_price"]).sum()
        top = t["pnl"].nlargest(10).sum()
        cost, gross = (1e4 * x / notional for x in (t["costs"].sum(), (t["pnl"] + t["costs"]).sum()))
        print(f"  cost {cost:.1f} bps, gross {gross:.1f} bps a trade")
        print(f"  best 10 trades {top:,.0f} of {t['pnl'].sum():,.0f}")
        print(by.to_string())
    path = Path(__file__).with_name("2026-12-21-intraday-momentum.py")
    spec = importlib.util.spec_from_file_location("run_stats", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    for run in ids:
        r = load_run(run, RUNS)
        print(run, module.series_stats(r["strategy"], r["benchmark"]))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("excess")
    e.add_argument("band", choices=["large", "mid", "small"])
    e.add_argument("--out", type=Path)
    r = sub.add_parser("runs")
    r.add_argument("ids", nargs="+")
    a = p.parse_args()
    if a.cmd == "excess":
        excess(a.band, a.out)
    else:
        runs(a.ids)
