"""Overnight persistence (journal 2026-12-21-overnight-persistence): independent check and run statistics.

Run from the repo root (reads the bar cache offline and experiments/runs read-only; no new trials):

    python <this script> edge
    python <this script> runs <run id> [<run id> ...]
    python <this script> verify <run id> [<run id> ...]

`edge` recomputes the signal from adjusted daily bars without the strategy's code (wide open and close tables)
and reports gross returns per night: the 10 strongest names, all eligible names and their difference (rule 4,
primary), the same for the kept book over both legs (rule 4, secondary), and SPY held only overnight. `runs`
adds to the statistics of 2026-12-21-intraday-momentum.py the results by year, SPY overnight only, random
nights and earnings nights. `verify` checks every fill's time and price against the daily bars and the
engine's buys against this script's picks.
"""

import importlib.util
import json
import sys
from datetime import date
from pathlib import Path
from types import ModuleType

import numpy as np
import pandas as pd

from walkforward.config import load_system_config
from walkforward.data.bars import NY, Feed, Timeframe
from walkforward.data.earnings import EarningsStore, load_earnings_config
from walkforward.data.service import DataContext, open_data, resolve_symbols, universe_path
from walkforward.data.universe import tradable_on
from walkforward.research.phases import load_run, series_stats
from walkforward.research.splits import research_cutoff

RUNS = Path("experiments/runs")
START, OOS, END = date(2016, 4, 1), date(2018, 5, 2), date(2026, 6, 18)
LOOKBACK, N, KEEP, MIN_NAMES, MIN_PRICE, MAX_HOLD = 21, 10, 20, 20, 10.0, 5
COST = 8e-4  # a round trip at 1x


def nw_t(x: pd.Series, lags: int = 5) -> float:
    """Newey-West t of a mean."""
    u = (x - x.mean()).to_numpy()
    n = len(u)
    s = u @ u + 2 * sum((1 - k / (lags + 1)) * (u[k:] @ u[:-k]) for k in range(1, lags + 1))
    return float(x.mean() / (np.sqrt(s) / n))


def sharpe(x: pd.Series) -> float:
    return float(x.mean() / x.std() * np.sqrt(252))


def context() -> DataContext:
    system = load_system_config()
    if research_cutoff(date.today(), system.evaluator.research_cutoff_months) < END:
        raise SystemExit("END is past the research cutoff")
    return open_data(system, None, offline=True)


def wide(ctx: DataContext, symbols: list[str], field: str, adjusted: bool) -> pd.DataFrame:
    extra = {"adjusted": True, "actions": ctx.actions} if adjusted else {}
    b = ctx.cache.get_bars(symbols, START, END, Timeframe.DAY1, feed=Feed.SIP, offline=True, **extra)
    w = b[field].unstack("symbol")
    w.index = pd.DatetimeIndex(w.index).tz_convert(NY).date
    return w


def spy_nights(ctx: DataContext) -> pd.Series:
    """SPY's adjusted return from the previous close to each session's open."""
    o, c = (wide(ctx, ["SPY"], f, True)["SPY"] for f in ("open", "close"))
    return o / c.shift(1) - 1


def picks(ctx: DataContext) -> tuple[pd.DataFrame, dict[date, tuple[list[str], list[str]]]]:
    """Per session t: gross returns from t's close, and the names (primary, kept book) owned after it."""
    symbols = resolve_symbols(ctx, "universe")
    o, c = wide(ctx, symbols, "open", True), wide(ctx, symbols, "close", True)
    raw_open = wide(ctx, symbols, "open", False)
    night = o / c.shift(1) - 1
    signal = np.log1p(night).rolling(LOOKBACK).sum()
    next_night, next_day = night.shift(-1), (c.shift(-1) / c - 1)
    actions = ctx.actions.read(symbols)
    ex: dict[str, set[date]] = {}
    for s, d in zip(actions["symbol"], actions["ex_date"], strict=True):
        ex.setdefault(str(s), set()).add(d)
    uni = pd.read_parquet(universe_path(ctx))
    exclusion = load_system_config().universe.corporate_action_exclusion_days
    rows, chosen = [], {}
    held: dict[str, int] = {}
    half = None  # the kept book restarts with each 6-month window (2 May, 2 November), as the runs do
    for i, t in enumerate(signal.index[:-1]):
        window = (t.year, 1) if (5, 2) <= (t.month, t.day) < (11, 2) else (t.year - (t.month < 5), 2)
        if window != half:
            held, half = {}, window
        members = [s for s in tradable_on(uni, t, ctx.calendar, ex, exclusion) if s in signal.columns]
        x = signal.loc[t, members][raw_open.loc[t, members] >= MIN_PRICE].dropna()
        if len(x) < MIN_NAMES:
            continue
        order = sorted(x.index, key=lambda s: (-x[s], s))
        top = order[:N]
        held = {s: k for s, k in held.items() if i - k < MAX_HOLD}  # the engine sold the rest at this open
        kept = [s for s in order[:KEEP] if s in held]
        book = kept + [s for s in order if s not in kept][: N - len(kept)]
        bought = len([s for s in book if s not in held])
        held = {s: held.get(s, i) for s in book}
        chosen[t] = (top, book)
        nn, nd = next_night.loc[t], next_day.loc[t]
        rows.append(
            {
                "session": t,
                "n": len(x),
                "top10 night": nn[top].mean(),
                "all night": nn[order].mean(),
                "bottom10 night": nn[order[-N:]].mean(),
                "ic night": x.corr(nn[order], method="spearman"),
                "book night": nn[book].mean(),
                "book close-close": nd[book].mean(),
                "all close-close": nd[order].mean(),
                "book bought": bought / N,
            }
        )
    df = pd.DataFrame(rows).set_index("session")
    df["PRIMARY top10 - all, night"] = df["top10 night"] - df["all night"]
    df["SECONDARY book - all, close-close"] = df["book close-close"] - df["all close-close"]
    return df, chosen


def edge() -> None:
    ctx = context()
    df, _ = picks(ctx)
    df["SPY night"] = spy_nights(ctx).shift(-1).reindex(df.index)
    df["top10 - SPY, night"] = df["top10 night"] - df["SPY night"]
    for period, part in (("full", df[df.index >= date(2016, 5, 2)]), ("oos", df[df.index >= OOS])):
        print(json.dumps({"period": period, "sessions": len(part), "names": part["n"].mean()}))
        for col in df.columns.drop("n"):
            v = part[col].dropna()
            unit = 1.0 if col in ("ic night", "book bought") else 1e4
            print(f"{period:5} {col:36} mean {v.mean() * unit:8.4f}  NW t {nw_t(v):6.2f}  n {len(v)}")
    oos = df[df.index >= OOS]
    cols = ["top10 night", "all night", "SPY night", "book close-close", "all close-close"]
    cols += ["PRIMARY top10 - all, night", "SECONDARY book - all, close-close"]
    print((oos[cols] * 1e4).groupby([d.year for d in oos.index]).mean().round(2).to_string())


def load(name: str) -> ModuleType:
    path = Path(__file__).with_name(name)
    spec = importlib.util.spec_from_file_location("stats_script", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def random_nights(trades: pd.DataFrame, night: pd.DataFrame, cost: float) -> dict[str, float]:
    """The trades' net P&L against the same names and sizes on random nights (500 samples, seed 7)."""
    rng = np.random.default_rng(7)
    totals = np.zeros(500)
    notional = trades["quantity"] * trades["entry_price"]
    for symbol, size in notional.groupby(trades["symbol"]):
        pool = night[str(symbol)].dropna().to_numpy()
        draws = rng.choice(pool, size=(500, len(size)))
        totals += (draws - cost) @ size.to_numpy()
    pnl = float(trades["pnl"].sum())
    return {"pnl": pnl, "p95": float(np.percentile(totals, 95)), "rank": float((totals < pnl).mean())}


def runs(ids: list[str]) -> None:
    stats = load("2026-12-21-intraday-momentum.py")
    stats.runs(ids)
    ctx = context()
    symbols = resolve_symbols(ctx, "universe")
    o, c = wide(ctx, symbols, "open", True), wide(ctx, symbols, "close", True)
    night = (o / c.shift(1) - 1)[lambda x: x.index >= OOS]
    spy = spy_nights(ctx)
    store = EarningsStore(load_earnings_config(Path("configs/earnings.yaml")).store_dir)
    filings = store.read(pd.Timestamp(END, tz=NY) + pd.Timedelta(days=1))
    reports = set(zip(filings["ticker"], filings["tradable_session"], strict=True))
    for run in ids:
        config = json.loads((RUNS / run / "resolved_config.json").read_text(encoding="utf-8"))
        cost = COST * config["costs"]["multiplier"]
        r = load_run(run, RUNS)
        s, b = r["strategy"], r["benchmark"]
        days = [pd.Timestamp(d).date() for d in s.index]
        on = pd.Series(spy.reindex(days).to_numpy(), index=s.index)
        trades = pd.read_parquet(RUNS / run / "trades.parquet")
        exits = pd.DatetimeIndex(trades["exit_time"]).tz_convert(NY).date
        reported = np.array([k in reports for k in zip(trades["symbol"], exits, strict=True)])
        # weighted by notional: the engine splits a position into small lots when it trims a winner, so an
        # unweighted mean over the kept book's trades overstates its edge
        notional = trades["quantity"] * trades["entry_price"]
        before_costs = trades["pnl"] + trades["costs"]

        def bps(pnl: pd.Series, mask: np.ndarray, size: pd.Series = notional) -> float:
            return float(pnl[mask].sum() / size[mask].sum() * 1e4)

        every = np.ones(len(trades), dtype=bool)
        years = np.array([d.year for d in exits])
        out = {
            "run": run,
            "name": config["run"]["name"],
            "spy_overnight_gross": {"sharpe": sharpe(on), "bps": on.mean() * 1e4},
            "spy_overnight_net": {"sharpe": sharpe(on - cost), "bps": (on - cost).mean() * 1e4},
            "vs_spy_overnight_gross": stats.paired(s - on * s.std() / on.std()),
            "vs_spy_overnight_net": stats.paired(s - (on - cost) * s.std() / on.std()),
            "sessions_held": trades["sessions_held"].value_counts().to_dict(),
            "earnings_trades": int(reported.sum()),
            "net_bps": bps(trades["pnl"], every),
            "gross_bps": bps(before_costs, every),
            "earnings_gross_bps": bps(before_costs, reported),
            "other_gross_bps": bps(before_costs, ~reported),
        }
        if (trades["sessions_held"] <= 1).all():
            out["random_nights"] = random_nights(trades, night, cost)
        print(json.dumps(out, default=float))
        year = pd.Index([d.year for d in days])
        table = pd.DataFrame(
            {
                "return": (1 + s).groupby(year.to_numpy()).prod() - 1,
                "SPY": (1 + b).groupby(year.to_numpy()).prod() - 1,
                "SPY nights gross": (1 + on).groupby(year.to_numpy()).prod() - 1,
                "sharpe": s.groupby(year.to_numpy()).apply(sharpe),
                "SPY sharpe": b.groupby(year.to_numpy()).apply(sharpe),
                "net bps": {y: bps(trades["pnl"], years == y) for y in np.unique(years)},
            }
        )
        print(table.round(4).to_string())
        print("strategy Sharpe", series_stats(s, b).sharpe)


def verify(ids: list[str]) -> None:
    ctx = context()
    symbols = resolve_symbols(ctx, "universe")
    raw = {f: wide(ctx, symbols, f, False) for f in ("open", "close")}
    _, chosen = picks(ctx)
    for run in ids:
        config = json.loads((RUNS / run / "resolved_config.json").read_text(encoding="utf-8"))
        keep = config["run"]["params"]["keep_rank"] is not None
        fills = pd.read_parquet(RUNS / run / "fills.parquet").reset_index()
        ts = pd.DatetimeIndex(fills["timestamp"])
        fills["session"] = ts.tz_convert(NY).date
        at_open = np.array(
            [t == ctx.calendar.open_close(d)[0] for t, d in zip(ts, fills["session"], strict=True)]
        )
        at_close = np.array(
            [t == ctx.calendar.open_close(d)[1] for t, d in zip(ts, fills["session"], strict=True)]
        )
        official = np.array(
            [
                raw["open" if a else "close"].at[d, s]
                for a, d, s in zip(at_open, fills["session"], fills["symbol"], strict=True)
            ]
        )
        sign = np.where(fills["side"] == "buy", 1, -1)
        slip = sign * (fills["price"] / fills["reference_price"] - 1) * 1e4
        buys = fills[fills["side"] == "buy"].groupby("session")["symbol"].agg(set)
        first, same, differ = buys.index.min(), 0, []
        for t, (top, book) in chosen.items():
            if t < first or t not in buys.index:
                continue
            ok = buys[t] <= set(book) if keep else buys[t] == set(top)
            same += ok
            if not ok:
                differ.append((str(t), sorted(buys[t] ^ set(book if keep else top))))
        print(
            json.dumps(
                {
                    "run": run,
                    "fills": len(fills),
                    "by_point": pd.crosstab(np.where(at_open, "open", np.where(at_close, "close", "?")),
                                            fills["side"]).to_dict(),
                    "max_reference_error": float(np.abs(fills["reference_price"] / official - 1).max()),
                    "slippage_bps": [float(slip.min()), float(slip.max())],
                    "forced": int((fills["reason"] != "strategy").sum()),
                    "sessions_same": same,
                    "sessions_differ": len(differ),
                    "examples": differ[:12],
                },
                default=str,
            )
        )  # fmt: skip


if __name__ == "__main__":
    command = sys.argv[1]
    if command == "edge":
        edge()
    elif command == "runs":
        runs(sys.argv[2:])
    else:
        verify(sys.argv[2:])
