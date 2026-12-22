"""What the opening auction costs, from the collected auctions (journal 2026-12-22-opening-auction-cost).

Reads `data/opening_auction` (2026-12-22-opening-auction-collect.py), cached daily bars and stored runs; no
network, adds no trials. Run with the main checkout as the working directory:

    python <this script> gaps      # measures 1 and 2 and the charge
    python <this script> limits    # measure 3: the orders beyond the live limit
    python <this script> quotes    # measure 4: what the first quotes after the auction cost
    python <this script> restate   # the stored runs at the measured charge
    python <this script> bar-check # added later: daily bars against official prices, and what that changes
"""

import argparse
import importlib.util
import json
import sys
from datetime import date
from pathlib import Path
from types import ModuleType

import numpy as np
import pandas as pd

from walkforward.engine.orders import Side
from walkforward.live.driver import round_price
from walkforward.research.splits import walk_forward_windows

SEED, DRAWS = 20261222, 2000
OPEN_1X, OPEN_2X = "20261222-061947-eebcf655", "20261222-062034-d256c674"
RUNS = Path("experiments/runs")
ORDER, LIMIT = 10_000.0, 0.03  # dollars; the live sleeve's limit_offset_bps (configs/system.yaml)
IMPACT = 10.0  # the top tier's impact_bps (configs/costs/us_stocks.yaml)
KEY = ["symbol", "session"]


def collector() -> ModuleType:
    path = Path(__file__).with_name("2026-12-22-opening-auction-collect.py")
    spec = importlib.util.spec_from_file_location("collect", path)
    assert spec
    assert spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


C = collector()


def daily(symbols: set[str]) -> pd.DataFrame:
    """Raw open and close, the previous bar's close and the next bar's open, by symbol and session."""
    frames = []
    for s in sorted(symbols):
        b = pd.read_parquet(f"data/bars/sip/1Day/symbol={s}/all.parquet").reset_index()
        b = b[b["timestamp"] < pd.Timestamp("2026-06-19", tz="UTC")]
        b["session"] = b["timestamp"].dt.tz_convert(C.NY).dt.strftime("%Y-%m-%d")
        b["before"], b["next_open"] = b["close"].shift(1), b["open"].shift(-1)
        frames.append(b[[*KEY, "open", "close", "before", "next_open"]])
    return pd.concat(frames).set_index(KEY)


def interval(x: pd.Series, session: pd.Series, weight: pd.Series | None = None) -> tuple[float, float]:
    """95% interval of the (weighted) mean, resampling whole sessions."""
    w = pd.Series(1.0, index=x.index) if weight is None else weight
    g = pd.DataFrame({"x": x * w, "w": w}).groupby(session.to_numpy()).sum().to_numpy(float)
    rng = np.random.default_rng(SEED)
    pick = rng.integers(len(g), size=(DRAWS, len(g)))
    means = g[pick, 0].sum(axis=1) / g[pick, 1].sum(axis=1)
    low, high = np.quantile(means, [0.025, 0.975])
    return float(low), float(high)


def line(name: str, d: pd.DataFrame, col: str = "gap") -> None:
    x = d[col].dropna()
    if x.empty:
        return
    low, high = interval(x, d.loc[x.index, "session"])
    q = x.quantile([0.05, 0.5, 0.95]).to_numpy()
    print(
        f"{name:33s} n {len(x):6d}  mean {x.mean():+7.2f} [{low:+.2f}, {high:+.2f}]  median {q[1]:+.2f}  "
        f"5/95% {q[0]:+.1f}/{q[2]:+.1f}  exact {(x.abs() < 1e-6).mean():.1%}  "
        f"within 1 bp {(x.abs() <= 1).mean():.1%}"
    )


def fills_at(kind: str) -> pd.DataFrame:
    """The champion's stored fills at the open (or the close) with the official auction and the gap."""
    fills: pd.DataFrame = C.run_fills(C.OPEN_RUN if kind == "o" else C.CLOSE_RUN)
    if kind == "c":
        fills = fills[fills["clock"] != "09:30"]
    fills = fills[fills["reason"] != "delisted"].rename(columns={"price": "paid"})
    fills = fills.join(C.official(kind), on=KEY).reset_index(drop=True)
    fills["sign"] = np.where(fills["side"] == "buy", 1.0, -1.0)
    fills["gap"] = 1e4 * fills["sign"] * (fills["price"] / fills["reference_price"] - 1)
    fills["dollars"] = fills["price"] * fills["size"]
    return fills


def control(kind: str, fills: pd.DataFrame) -> pd.DataFrame:
    """As many random members a session as the champion had fills, not traded by it that day."""
    u = pd.read_parquet("data/universe/us_broad/large.parquet")
    u["month"] = u["effective_date"].astype(str).str[:7]
    members = {str(m): sorted(set(g["symbol"])) for m, g in u.groupby("month")}
    rng = np.random.default_rng(SEED)
    rows = []
    for session, g in fills.groupby("session"):
        left = sorted(set(members[str(session)[:7]]) - set(g["symbol"]))
        rows += [(s, session) for s in rng.choice(left, min(len(left), g["symbol"].nunique()), replace=False)]
    d = pd.DataFrame(rows, columns=KEY).join(C.official(kind), on=KEY)
    d = d.join(daily(set(d["symbol"])), on=KEY)
    d["gap"] = 1e4 * (d["price"] / d["open" if kind == "o" else "close"] - 1)  # as a buy
    d["dollars"] = d["price"] * d["size"]
    return d


def beyond_limit(f: pd.DataFrame) -> pd.DataFrame:
    """Fills with the live limit from the last raw close, and whether the auction was beyond it."""
    f = f.join(daily(set(f["symbol"]))[["before", "close", "next_open"]], on=KEY)
    actions = pd.read_parquet("data/actions/actions.parquet")
    split = actions[actions["kind"] == "split"]
    split_days = set(zip(split["symbol"], split["ex_date"].astype(str), strict=True))
    f = f[[k not in split_days for k in zip(f["symbol"], f["session"], strict=True)]]
    f = f.dropna(subset=["before", "price"]).copy()
    f["limit"] = [
        round_price(b * (1 + s * LIMIT), Side.BUY if s > 0 else Side.SELL)
        for b, s in zip(f["before"], f["sign"], strict=True)
    ]
    f["missed"] = f["sign"] * (f["price"] - f["limit"]) > 1e-9
    return f


def gaps() -> None:
    for kind, name in (("o", "OPEN"), ("c", "CLOSE")):
        f = fills_at(kind)
        c = control(kind, f)
        print(f"\n{name}: {len(f)} fills, no auction print {f['price'].isna().sum()}", end="; ")
        print(f"control {len(c)}, none {c['price'].isna().sum()}")
        line("champion, all", f)
        line("champion, buys", f[f["side"] == "buy"])
        line("champion, sells", f[f["side"] == "sell"])
        line("control, as buys", c)
        c["size_of_gap"], f["size_of_gap"] = c["gap"].abs(), f["gap"].abs()
        usual = f.groupby("symbol")["exchange"].transform(lambda x: x.mode().iloc[0])
        line("  usual exchange, not 2023-01-24", f[(f["exchange"] == usual) & (f["session"] != "2023-01-24")])
        line("champion, absolute", f, "size_of_gap")
        line("control, absolute", c, "size_of_gap")
        for (exchange, side), g in f.groupby(["exchange", "side"]):
            line(f"  {exchange} {side}", g)
        for (year, side), g in f.groupby([f["session"].str[:4], "side"]):
            line(f"  {year} {side}", g)
        q = [0.01, 0.05, 0.25, 0.5, 0.75]
        print("auction $M at", q, (f["dollars"].quantile(q) / 1e6).round(2).tolist())
        for order in (ORDER, 100.0):
            share = 100 * order / f["dollars"]
            impact = IMPACT * np.sqrt(share)
            print(
                f"${order:,.0f}: % of auction median {share.median():.4f}, 95th {share.quantile(0.95):.4f}, "
                f"over 1%: {(share > 1).mean():.2%}; impact bps median {impact.median():.2f}, "
                f"75th {impact.quantile(0.75):.2f}, mean {impact.mean():.2f}"
            )
        x = f["gap"].dropna()
        a = max(0.0, interval(x, f.loc[x.index, "session"])[1])
        b = float((IMPACT * np.sqrt(100 * ORDER / f["dollars"])).quantile(0.75))
        half_tick = float((1e4 * 0.005 / f["price"]).quantile(0.75))
        charge = np.ceil(2 * (a + b + half_tick)) / 2
        print(f"charge = A {a:.2f} + B {b:.2f} + C {half_tick:.2f} -> {charge:.1f} bps")


def limits() -> None:
    f = beyond_limit(fills_at("o"))
    minutes = pd.DatetimeIndex(f["time"]).tz_convert(C.NY)
    late = minutes.hour * 60 + minutes.minute - 570
    print(f"auction at 09:31 or later: {(late >= 1).mean():.1%}, 09:35 or later {(late >= 5).mean():.2%}")
    print(f"09:45 or later {(late >= 15).mean():.2%}")
    for side, g in f.groupby("side"):
        print(f"{side}: {len(g)} orders, beyond the limit {g['missed'].sum()} = {g['missed'].mean():.2%}")
    f[f["missed"]][[*KEY, "side", "limit", "price", "quantity"]].to_parquet(C.FOLDER / "missed.parquet")
    trades = pd.read_parquet(RUNS / C.OPEN_RUN / "trades.parquet")
    trades["session"] = trades["entry_session"].astype(str)
    buys = f.loc[f["side"] == "buy", [*KEY, "missed", "reference_price"]].drop_duplicates(KEY)
    t = trades.merge(buys, on=KEY)
    t["gross"] = 1e4 * (t["pnl"] + t["costs"]) / (t["quantity"] * t["reference_price"])
    value = t["quantity"] * t["reference_price"]
    for missed, g in t.groupby("missed"):
        w = value[g.index]
        low, high = interval(g["gross"], g["session"], w)
        mean = np.average(g["gross"], weights=w)
        print(
            f"entry missed={missed}: dollar-weighted gross {mean:+.1f} [{low:+.1f}, {high:+.1f}] bps",
            end="; ",
        )
        line("per lot", g, "gross")
    s = f[(f["side"] == "sell") & f["missed"]].copy()
    s["wait"] = 1e4 * (s["next_open"] / s["price"] - 1)
    line("missed sells: next open", s, "wait")
    bars = C.FOLDER / "missed-bars.parquet"
    if bars.exists():
        b = pd.read_parquet(bars).groupby(KEY).agg(low=("l", "min"), high=("h", "max"))
        m = f[f["missed"]].join(b, on=KEY)
        back = np.where(m["sign"] > 0, m["low"] < m["limit"], m["high"] > m["limit"])
        for side in ("buy", "sell"):
            print(f"missed {side}s back inside the limit by 09:45: {back[m['side'] == side].mean():.1%}")


def quotes() -> None:
    plan = pd.read_parquet(C.FOLDER / "quote-plan.parquet")
    q = pd.concat([pd.read_parquet(p) for p in sorted(C.FOLDER.glob("quotes-[0-9]*.parquet"))])
    q = q[(q["bid"] > 0) & (q["ask"] > q["bid"])]
    first = q.drop_duplicates("plan").set_index("plan")
    d = plan.join(first, how="left")
    sign = np.where(d["side"] == "buy", 1.0, -1.0)
    d["cost"] = 1e4 * sign * (np.where(d["side"] == "buy", d["ask"], d["bid"]) / d["auction"] - 1)
    mid = (d["ask"] + d["bid"]) / 2
    d["half_spread"] = 1e4 * (d["ask"] - d["bid"]) / 2 / mid
    d["drift"] = 1e4 * sign * (mid / d["auction"] - 1)
    print("windows without a usable quote:", d["bid"].isna().groupby(d["slot"]).sum().to_dict())
    for slot in ("1s", "09:31"):
        for col in ("cost", "half_spread", "drift"):
            for side in ("buy", "sell", None):
                g = d[(d["slot"] == slot) & ((d["side"] == side) if side else True)]
                line(f"{slot} {col} {side or 'all'}", g, col)


def window_equity(run: str) -> pd.Series:
    """Equity before each session as the stored fills saw it: every window starts at the starting cash."""
    config = json.loads((RUNS / run / "resolved_config.json").read_text(encoding="utf-8"))
    cash, wf = config["portfolio"]["starting_cash"], config["run"]["walk_forward"]
    equity = pd.read_parquet(RUNS / run / "daily_equity.parquet")["strategy"]
    before = equity.shift(1).fillna(cash)
    start, end = date.fromisoformat(config["run"]["start"]), date.fromisoformat(config["end"])
    for w in walk_forward_windows(start, end, wf["train_months"], wf["test_months"]):
        inside = (before.index >= str(w.test_start)) & (before.index <= str(w.test_end))
        before[inside] *= cash / before[inside].iloc[0]
    before.index = pd.Index([str(d)[:10] for d in before.index])
    return before


def sharpe(r: pd.Series) -> float:
    return float(r.mean() / r.std() * np.sqrt(252))


def total(r: pd.Series) -> float:
    return float(np.prod(1 + r.to_numpy())) - 1


def restate(charge: float) -> None:
    f = fills_at("o")
    before = window_equity(OPEN_1X)
    frames = {r: pd.read_parquet(RUNS / r / "daily_equity.parquet") for r in (OPEN_1X, OPEN_2X)}
    returns = {
        r: e["strategy"].pct_change().fillna(e["strategy"].iloc[0] / 1e5 - 1) for r, e in frames.items()
    }
    base = pd.Series(returns[OPEN_1X].to_numpy(), index=before.index)
    spy = pd.Series(frames[OPEN_1X]["benchmark"].pct_change().fillna(0).to_numpy(), index=before.index)
    notional = f["quantity"] * f["reference_price"]

    def adjusted(dollars_back: pd.Series) -> pd.Series:
        return base + (dollars_back.groupby(f["session"]).sum() / before).reindex(before.index).fillna(0)

    def show(name: str, r: pd.Series) -> None:
        e = r - spy * r.std() / spy.std()
        t = e.mean() / e.std() * np.sqrt(len(e))
        path = (1 + r).cumprod()
        down = (path / path.cummax().clip(lower=1) - 1).min()
        print(
            f"{name:52s} Sharpe {sharpe(r):+.2f}  total {total(r):+.1%}  max dd {down:.1%}  t to SPY {t:+.2f}"
        )

    cost = f["slippage_cost"]
    print(f"SPY {sharpe(spy):.2f}; stored 1x {sharpe(base):.2f}, 2x {sharpe(returns[OPEN_2X]):.2f}")
    show("check: stored 1x fills charged twice", adjusted(-cost))
    show("check: opening multiplier 1", adjusted(notional * 6e-4 * 3.5))
    gap = (f["gap"].fillna(0) * 1e-4 * notional).rename("gap")
    show("no cost, bar open", adjusted(cost))
    show("no cost, official auction", adjusted(cost - gap))
    for c in (charge, 6.0):
        for times in (1, 2):
            show(f"auction price, {c:g} bps x{times}", adjusted(cost - gap - times * c * 1e-4 * notional))
            show(f"bar open, {c:g} bps x{times}", adjusted(cost - times * c * 1e-4 * notional))
    m = beyond_limit(f)
    missed = m[m["missed"] & (m["side"] == "buy")][KEY].drop_duplicates()
    trades = pd.read_parquet(RUNS / C.OPEN_RUN / "trades.parquet")
    trades["session"] = trades["entry_session"].astype(str)
    lost = trades.merge(missed, on=KEY)
    gross = (lost["pnl"] + lost["costs"]).groupby(lost["session"]).sum() / before
    for c in (charge, 6.0):
        r = adjusted(cost - gap - c * 1e-4 * notional) - gross.reindex(before.index).fillna(0)
        show(f"auction, {c:g} bps, buys beyond the limit left out", r)


def official_prices() -> pd.DataFrame:
    """Every collected symbol and session: bar and official open and close, in bps of difference."""
    parts = []
    for files, group in (("auctions-*.parquet", "stock"), ("etf-auctions.parquet", "etf")):
        o, c = C.official("o", files), C.official("c", files)
        c = c[["price", "exchange", "time"]].rename(columns={"price": "price_c", "exchange": "exchange_c"})
        both = o[["price", "exchange", "condition"]].join(c, how="outer")
        parts.append(both.assign(group=group, exchange=both["exchange_c"].fillna(both["exchange"])))
    d: pd.DataFrame = pd.concat(parts)
    d = d.join(daily(set(d.index.get_level_values("symbol")))[["open", "close"]], how="inner")
    d["open_gap"], d["close_gap"] = 1e4 * (d["price"] / d["open"] - 1), 1e4 * (d["price_c"] / d["close"] - 1)
    d["year"] = d.index.get_level_values("session").str[:4]
    return d


def repriced(run: str, prices: pd.DataFrame, opens: bool) -> pd.Series:
    """A stored run's daily returns with official closes (and opens) in its fills and daily marks.

    Same orders and costs; the picks, which also use the closes, are not redone.
    """
    f = C.run_fills(run)
    f = f.join(prices[["open", "close", "price_o", "price_c"]], on=KEY)
    f["signed"] = np.where(f["side"] == "buy", 1.0, -1.0) * f["quantity"]
    close_run = run == C.CLOSE_RUN
    at_close = (f["clock"] != "09:30") & close_run & (f["reason"] != "delisted")
    delta_fill = np.where(at_close, f["price_c"] - f["close"], (f["price_o"] - f["open"]) if opens else 0.0)
    f["change"] = -f["signed"] * np.nan_to_num(delta_fill)
    config = json.loads((RUNS / run / "resolved_config.json").read_text(encoding="utf-8"))
    wf = config["run"]["walk_forward"]
    start, end = date.fromisoformat(config["run"]["start"]), date.fromisoformat(config["end"])
    before = window_equity(run)
    actions = pd.read_parquet("data/actions/actions.parquet")
    split = actions[actions["kind"] == "split"]
    ratios = {
        (s, str(d)): r for s, d, r in zip(split["symbol"], split["ex_date"], split["ratio"], strict=True)
    }
    mark = (prices["price_c"] - prices["close"]).fillna(0.0)
    mark = mark[mark.abs() > 1e-9]
    wrong = mark.to_dict()
    change = pd.Series(0.0, index=before.index)
    by_day = dict(list(f.groupby("session")))
    for w in walk_forward_windows(start, end, wf["train_months"], wf["test_months"]):
        held: dict[str, float] = {}
        carried = 0.0
        for day in before.index[(before.index >= str(w.test_start)) & (before.index <= str(w.test_end))]:
            held = {s: q * ratios.get((s, day), 1.0) for s, q in held.items()}
            fills = by_day.get(day)
            if fills is not None:
                for s, q in zip(fills["symbol"], fills["signed"], strict=True):
                    held[s] = held.get(s, 0.0) + q
                change[day] += float(fills["change"].sum())
            marks = sum(q * wrong.get((s, day), 0.0) for s, q in held.items())
            change[day] += marks - carried
            carried = marks
    equity = pd.read_parquet(RUNS / run / "daily_equity.parquet")["strategy"]
    return pd.Series(equity.pct_change().fillna(0).to_numpy(), index=before.index) + change / before


def bar_check() -> None:
    p = official_prices()
    t = pd.DatetimeIndex(p["time"]).tz_convert(C.NY)
    p["early"] = t.hour < 15
    half_days = set(p.index.get_level_values("session")[p["early"]])
    print(f"{len(p)} symbol-days; sessions with a closing print before 15:00: {len(half_days)}")
    usual = p.groupby(level="symbol")["exchange"].transform(lambda x: x.mode().iloc[0])
    p["unusual"] = p["exchange"] != usual
    for col in ("close_gap", "open_gap"):
        x = p[p[col].notna()]
        size = x[col].abs()
        flags = pd.DataFrame({f">{b}": size > b for b in (30, 100, 300)})
        for by in (["group"], ["group", "year"], ["group", "exchange"]):
            table = flags.groupby([x[k] for k in by]).sum()
            table["days"] = flags.groupby([x[k] for k in by]).size()
            print(f"\n{col} by {by}\n{table.to_string()}")
        big = x[size > 30]
        print("over 30: unusual exchange", int(big["unusual"].sum()), end=", ")
        print("on half-days", int(big.index.get_level_values("session").isin(half_days).sum()))
        names = big.groupby(level="session").size().sort_values(ascending=False)
        print(
            "sessions with one over 30:",
            len(names),
            "; share in the worst 10:",
            names.head(10).sum() / len(big),
        )
        print(names.head(15).to_dict())
        show = ["group", "exchange", "open", "price", "close", "price_c", "time", col]
        print(x.loc[size.sort_values(ascending=False).index[:20], show].to_string())
    etf = p[(p["group"] == "etf") & (p["close_gap"].abs() > 30)]
    print("\nETF closes over 30 bps\n" + etf[["close", "price_c", "close_gap", "time"]].to_string())

    stocks = p.rename(columns={"price": "price_o"})
    stocks = stocks[~stocks.index.duplicated()]
    frame = pd.read_parquet(RUNS / C.CLOSE_RUN / "daily_equity.parquet")["benchmark"]
    days = pd.Index([str(d)[:10] for d in frame.index])
    spy = pd.Series(frame.to_numpy(), index=days)
    at_spy = stocks[stocks.index.get_level_values("symbol") == "SPY"].droplevel("symbol")
    ratio = (at_spy["price_c"] / at_spy["close"]).reindex(days).fillna(1.0)
    print(f"\nSPY Sharpe {sharpe(spy.pct_change().dropna()):.3f}", end=", ")
    print(f"official closes {sharpe((spy * ratio).pct_change().dropna()):.3f}")
    for name, run in (("open run", OPEN_1X), ("close run", C.CLOSE_RUN)):
        stored = pd.read_parquet(RUNS / run / "daily_equity.parquet")["strategy"].pct_change().fillna(0)
        print(f"{name}: stored Sharpe {sharpe(stored):.3f} total {total(stored):+.1%}", end="; ")
        for label, opens in (("official closes", False), ("closes and opens", True)):
            r = repriced(run, stocks, opens)
            most = 1e4 * (r.to_numpy() - stored.to_numpy())
            print(f"{label} {sharpe(r):.3f} total {total(r):+.1%}", end=", ")
            print(f"largest day {np.abs(most).max():.0f} bps", end="; ")
        print()


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("command", choices=["gaps", "limits", "quotes", "restate", "bar-check"])
    parser.add_argument("--charge", type=float, default=6.0, help="restate: bps a side, from `gaps`")
    args = parser.parse_args()
    if args.command == "restate":
        restate(args.charge)
    else:
        {"gaps": gaps, "limits": limits, "quotes": quotes, "bar-check": bar_check}[args.command]()
    return 0


if __name__ == "__main__":
    sys.exit(main())
