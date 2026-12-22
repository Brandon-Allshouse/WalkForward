"""One-week holds in mid caps (journals 2026-12-22-short-term-momentum, 2026-12-22-range-breakout).

Run from the main checkout (reads the bar cache offline and experiments/runs read-only; no new trials):

    python <this script> excess <study> [--out FILE]       # rules 3 and 4, own code
    python <this script> runs <study> <run id> [...]       # rules 1 and 5 from stored runs

`excess`: the study's picks at every close t (up to 5, never a name still in the book), bought at t+1's close
and sold at t+7's, against all eligible names (rule 4) and against random picks from them (rule 3). Gross. A
name that stops trading in between is worth its last close less the ending's loss.
"""

import argparse
import importlib.util
import json
from collections import deque
from datetime import date
from pathlib import Path
from types import ModuleType

import numpy as np
import pandas as pd

from walkforward.config import load_system_config
from walkforward.data import service
from walkforward.data.bars import NY, Feed, Timeframe
from walkforward.data.universe import tradable_on
from walkforward.research.splits import research_cutoff

START, OOS, END = date(2016, 1, 4), date(2018, 5, 3), date(2026, 6, 18)
HOLD, N, MIN_PRICE, MAX_GAP, EXCLUSION = 6, 5, 10.0, 20, 2
BOOKS, NW_LAGS = 1000, 10
STUDIES = ("short_term_momentum", "range_breakout")
# calendar days before an entry in which a split-like jump can have made the pick (rule 5a)
LOOKBACK_DAYS = {"short_term_momentum": 35, "range_breakout": 370}


def reversal_script() -> ModuleType:
    path = Path(__file__).with_name("2026-12-21-small-cap-reversal.py")
    spec = importlib.util.spec_from_file_location("reversal", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def signal(study: str, close: pd.Series, volume: pd.Series) -> pd.DataFrame:
    """`score` (higher is better, NaN: not eligible) and `gate` of one uninterrupted history."""
    if study == "short_term_momentum":
        turnover = volume.rolling(21).mean() / volume.rolling(252).mean()
        return pd.DataFrame({"gate": close / close.shift(21) - 1, "score": turnover}).where(turnover.notna())
    top = close.shift(21).rolling(231).max()  # 252 sessions in all: 231, then 20 quiet ones, then today
    first = (close > top) & (close.shift(1).rolling(20).max() <= top)
    unusual = volume / volume.shift(1).rolling(49).mean()
    return pd.DataFrame({"gate": first.astype(float), "score": unusual}).where(top.notna())


def signals(study: str, close: pd.DataFrame, volume: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Wide `gate` and `score`; each ticker's history restarts after a break of over `MAX_GAP` sessions."""
    parts: dict[str, dict[str, pd.Series]] = {"gate": {}, "score": {}}
    for s in close.columns:
        c = close[s].dropna()
        row = close.index.get_indexer(c.index)
        life = np.cumsum(np.diff(row, prepend=row[:1]) - 1 > MAX_GAP)
        out = [signal(study, c[life == k], volume[s].reindex(c.index)[life == k]) for k in np.unique(life)]
        if out:
            joined = pd.concat(out)
            for name, columns in parts.items():
                columns[s] = joined[name]
    gate, score = (pd.DataFrame(p).reindex(index=close.index, columns=close.columns) for p in parts.values())
    return gate, score


def choose(study: str, gate: pd.Series, score: pd.Series, held: set[str]) -> list[str]:
    """This close's picks among the eligible names (both series indexed by them)."""
    if study == "short_term_momentum":
        pool = gate.sort_index().sort_values(ascending=False, kind="stable").index[: int(len(gate) * 0.2)]
    else:
        pool = gate.index[gate == 1]
    free = score[[s for s in pool if s not in held]]
    return list(free.sort_index().sort_values(ascending=False, kind="stable").index[:N])


def nw_t(x: pd.Series) -> float:
    return float(reversal_script().nw_t(x, NW_LAGS))


def tables(ctx: service.DataContext, symbols: list[str], days: list[date]) -> tuple[pd.DataFrame, ...]:
    """Session x symbol: adjusted close and volume, raw close, gross return from t+1's close to t+7's."""

    def wide(adjusted: bool, *fields: str) -> list[pd.DataFrame]:
        extra = {"adjusted": True, "actions": ctx.actions} if adjusted else {}
        b = ctx.cache.get_bars(symbols, START, END, Timeframe.DAY1, feed=Feed.SIP, offline=True, **extra)
        b = b[b["volume"] > 0]
        out = []
        for field in fields:
            w = b[field].unstack("symbol")
            w.index = pd.DatetimeIndex(w.index).tz_convert(NY).date
            out.append(w.reindex(days))
        return out

    close, volume = wide(True, "close", "volume")
    (raw,) = wide(False, "close")
    # value of a holding after a ticker's end: its last close less the loss, until the ticker trades again
    settled = pd.DataFrame(np.nan, index=close.index, columns=close.columns)
    endings = service.load_endings(ctx)
    assert endings is not None
    for s, last, loss in zip(endings["symbol"], endings["last_session"], endings["loss"], strict=True):
        if s in close.columns and START <= last < END:
            i = days.index(last)
            settled.iloc[i + 1 : i + 2 + HOLD, settled.columns.get_loc(s)] = close.at[last, s] * (1 - loss)
    exit_ = settled.combine_first(close).ffill(limit=HOLD).shift(-1 - HOLD)
    return close, volume, raw, exit_ / close.shift(-1) - 1


def excess(study: str, out: Path | None) -> None:
    system = load_system_config()
    if research_cutoff(date.today(), system.evaluator.research_cutoff_months) < END:
        raise SystemExit("END is past the research cutoff")
    ctx = service.bind_universe(service.open_data(system, None, offline=True), "us_broad:mid")
    symbols = service.resolve_symbols(ctx, "us_broad:mid")
    days = ctx.calendar.sessions(START, END)
    close, volume, raw, forward = tables(ctx, symbols, days)
    gate, score = signals(study, close, volume)
    actions = ctx.actions.read(symbols)
    ex: dict[str, set[date]] = {}
    for s, d in zip(actions["symbol"], actions["ex_date"], strict=True):
        ex.setdefault(str(s), set()).add(d)
    uni = pd.read_parquet(service.universe_path(ctx))
    rng = np.random.default_rng(7)
    book: deque[list[str]] = deque(maxlen=HOLD)
    rows = []
    total = np.zeros(BOOKS)
    for t in days[252 : -1 - HOLD]:
        members = [s for s in tradable_on(uni, t, ctx.calendar, ex, EXCLUSION) if s in close.columns]
        ok = [s for s in members if raw.at[t, s] >= MIN_PRICE and np.isfinite(score.at[t, s])]
        picks = choose(study, gate.loc[t, ok], score.loc[t, ok], {s for tranche in book for s in tranche})
        book.append(picks)
        everyone, mine = forward.loc[t, ok].dropna().to_numpy(), forward.loc[t, picks].dropna().to_numpy()
        n = len(mine)
        if not n:
            continue
        rows.append((t, len(everyone), n, mine.mean() * 1e4, everyone.mean() * 1e4))
        if t >= OOS:
            drawn = np.argpartition(rng.random((BOOKS, len(everyone))), n - 1, axis=1)[:, :n]
            total += everyone[drawn].sum(axis=1)
    df = pd.DataFrame(rows, columns=["session", "eligible", "picks", "picks_bps", "all_bps"]).set_index(
        "session"
    )
    df["excess_bps"] = df["picks_bps"] - df["all_bps"]
    if out is not None:
        df.to_parquet(out)
    show(study, df, total)


def show(study: str, df: pd.DataFrame, total: np.ndarray) -> None:
    """Prints the result. `total`: each random book's summed return over the out-of-sample picks."""
    oos = df[df.index >= OOS]
    for period, part in (("full", df), ("oos", oos)):
        print(
            json.dumps(
                {"study": study, "period": period, "sessions": len(part), "picks": int(part["picks"].sum())}
            )
        )
        for col in ("eligible", "picks_bps", "all_bps", "excess_bps"):
            v = part[col]
            print(f"  {col:10} mean {v.mean():8.2f}  median {v.median():8.2f}  NW t {nw_t(v):6.2f}")
    actual = float((oos["picks_bps"] * oos["picks"]).sum() / oos["picks"].sum())
    books = total / oos["picks"].sum() * 1e4
    print(f"  random books: median {np.median(books):.2f} bps a pick, 95th {np.percentile(books, 95):.2f}")
    print(f"  the study's {actual:.2f} bps beats {np.mean(books < actual):.1%} of them")
    print(df["excess_bps"].groupby([d.year for d in df.index]).agg(["mean", "size"]).round(1).to_string())


def runs(study: str, ids: list[str]) -> None:
    module = reversal_script()
    module.LOOKBACK = (LOOKBACK_DAYS[study] - 1) / 2  # its window is 2 x LOOKBACK + 1 calendar days
    module.runs(ids)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("excess")
    e.add_argument("study", choices=STUDIES)
    e.add_argument("--out", type=Path)
    r = sub.add_parser("runs")
    r.add_argument("study", choices=STUDIES)
    r.add_argument("ids", nargs="+")
    a = p.parse_args()
    if a.cmd == "excess":
        excess(a.study, a.out)
    else:
        runs(a.study, a.ids)
