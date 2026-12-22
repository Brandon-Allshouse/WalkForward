"""Yesterday's weakest funds at real opening auction prices (journal 2026-12-22-losers-in-the-auction).

python <this script> check            # made-up prices
python <this script> fetch            # auctions of 35 funds, about 40 calls
python <this script> study [run id]   # from the main checkout: registered
"""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import numpy as np
import pandas as pd


def load(name: str, file: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(file))
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


frequent = load("frequent", "2026-12-22-frequent-etf-rules.py")
collect = load("collect", "2026-12-22-opening-auction-collect.py")
ten = frequent.ten
FUNDS = [*frequent.SECTORS, *frequent.INDUSTRIES]
FILE, SPREADS = "funds-auctions.parquet", Path("data/odd_ideas/etf/spreads")
START, HALF, MIN_T = "2018-05-02", "2022-06-01", 2.0
IMPACT, HALF_CENT, SPLIT_GAP = 10e-4, 0.005, 0.2
ACCOUNTS = (1000.0, 10000.0)


def fetch() -> None:
    http = collect.client()
    params = {"symbols": ",".join([*FUNDS, *frequent.COUNTRIES]), "start": "2018-05-01",
              "end": collect.END.isoformat(), "feed": "sip", "limit": 10_000}  # fmt: skip
    frame = collect.fetch_auctions(http, params)
    frame.to_parquet(collect.FOLDER / FILE, index=False)
    print(http.calls, "calls", len(frame), "prints", frame["symbol"].nunique(), "funds")


def on_scale(auction: pd.Series, opened: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Auction prices on the split-adjusted scale of `opened`, and the whole-number split factor used."""
    ratio = (auction / opened).dropna()
    usual = ratio.rolling(21, center=True, min_periods=1).median()
    whole = usual.round().where(usual > 1, 1 / (1 / usual).round())
    factor = whole.where((usual - 1).abs() > SPLIT_GAP, 1.0)
    assert ((usual / factor - 1).abs() < SPLIT_GAP / 4).all()
    return auction / factor.reindex(auction.index), factor.reindex(auction.index)


def at_auction(a: pd.DataFrame, auction: pd.Series) -> pd.DataFrame:
    """Night and day returns split at the auction's price; the day's open where there was none."""
    price, _ = on_scale(auction.reindex(a.index), a["open"])
    price = price.fillna(a["open"])
    day = a["close"] / price - 1
    return a.assign(day=day, night=(1 + a["total"]) / (1 + day) - 1)


def charges(
    price: pd.DataFrame, dollars: pd.DataFrame, order: float, spread: dict[str, float]
) -> pd.DataFrame:
    """Cost a side of an order of `order` dollars by session and fund."""
    paid = IMPACT * np.sqrt(100 * order / dollars) + HALF_CENT / price
    return paid.where(dollars > 0).fillna(pd.Series(spread)).fillna(frequent.COST["EWJ"])


def run(p: "frequent.Panel", target: pd.DataFrame, cost: pd.DataFrame) -> pd.DataFrame:
    r = frequent.run(p, target)
    w = target.shift(1).fillna(0.0)
    paid = ((w - w.shift(1).fillna(0.0)).abs() * cost.reindex(w.index)[w.columns]).sum(axis=1)
    return r.assign(**{"1x": r["gross"] - paid, "2x": r["gross"] - 2 * paid})


def study(ident: str) -> None:
    spy = ten.asset("SPY")
    official = collect.official("o", FILE)
    official.index = pd.MultiIndex.from_arrays(
        [official.index.get_level_values(0), pd.to_datetime(official.index.get_level_values(1))]
    )
    found = pd.concat([pd.read_parquet(f) for f in sorted(SPREADS.glob("*.parquet"))])
    spread = (found.groupby("symbol")["half_bps"].mean() / 1e4).to_dict()
    rows, runs = {}, {}
    for name, names, count in (("16 funds", FUNDS, 3), ("countries", frequent.COUNTRIES, 4)):
        funds, price, dollars, gaps, none = {}, {}, {}, [], []
        for s in names:
            a = ten.asset(f"etf/{s}")
            a["open"] = a["close"] / (1 + a["day"])
            o = official.loc[s]
            funds[s] = at_auction(a, o["price"])
            price[s], dollars[s] = o["price"], o["price"] * o["size"]
            scaled, _ = on_scale(o["price"].reindex(a.index), a["open"])
            gaps.append((1e4 * (scaled / a["open"] - 1))[START:])
            none.append(gaps[-1].isna().mean())
        p = frequent.Panel(funds, pd.DatetimeIndex(spy.index))
        target = frequent.pick(p.total[names], count, best=False)
        hold = pd.DataFrame({"funds": p.total[names].mean(axis=1), "spy": spy["total"]})[START:]
        gap = pd.concat(gaps)
        size = pd.DataFrame(dollars)
        for account in ACCOUNTS:
            cost = charges(pd.DataFrame(price), size, account / count, spread).reindex(spy.index)
            r = run(p, target, cost.fillna(pd.Series(spread)).fillna(frequent.COST["EWJ"]))[START:]
            assert not r.isna().any().any()
            first = r.index < HALF
            for part, mask in (("all", first | ~first), ("first half", first), ("second half", ~first)):
                x = np.column_stack([np.ones(mask.sum()), hold[mask].to_numpy()])
                row = ten.judge(r[mask], hold[mask])
                row["gross_t"] = float(ten.first.newey_west(r["gross"][mask].to_numpy(), x)[0])
                row["spy_sharpe"] = float(ten.first.sharpe_ratio(hold["spy"][mask], 252))
                row["cost_bps"] = 1e4 * (r["gross"] - r["1x"])[mask].sum() / r["trades"][mask].sum()
                row["drawdown"] = float(ten.first.max_drawdown((1 + r["1x"][mask]).cumprod()))
                rows[f"{name} ${account:.0f} {part}"] = row
            runs[f"{name} {account:.0f}"] = r
        rows[f"{name} $1000 all"] |= {
            "gap_mean_bps": gap.mean(), "gap_abs_bps": gap.abs().mean(), "no_auction": float(np.mean(none)),
            "auction_musd": float(size[START:].stack().median() / 1e6),
        }  # fmt: skip
    whole, one, two = (rows[f"16 funds $1000 {k}"] for k in ("all", "first half", "second half"))
    checks = {
        "t": whole["t"] >= MIN_T,
        "2x": whole["extra_2x_pct"] > 0,
        "both_halves": min(one["extra_pct"], two["extra_pct"]) > 0,
    }
    main = runs["16 funds 1000"]
    tables = {k.replace(" ", "_"): v.rename(index=str).rename_axis("session") for k, v in runs.items()}
    config = {"journal": "2026-12-22-losers-in-the-auction", "start": START, "accounts": ACCOUNTS}
    others = {"losers_auction_countries": runs["countries 1000"]["1x"]}
    kind = "etf:yesterdays_losers"
    ten.first.register(
        "losers_auction", kind, config, {"rows": rows}, checks, main, others, tables, main, run_id=ident
    )
    print(pd.DataFrame(rows).T.round(2).to_string())
    print(checks)


def check() -> None:
    days = pd.bdate_range("2020-01-01", periods=60)
    opened = pd.Series(50.0, days)
    auction = pd.Series(50.1, days)
    auction.iloc[:30] = 100.2  # before a later 2 for 1 split
    scaled, factor = on_scale(auction, opened)
    assert np.allclose(scaled, 50.1)
    assert set(factor) == {1.0, 2.0}
    a = pd.DataFrame({"open": 50.0, "close": 51.0, "total": 0.02}, index=days)
    r = at_auction(a, pd.Series(50.5, days[:-1]))
    assert np.allclose((1 + r["day"]) * (1 + r["night"]) - 1, 0.02)
    assert np.isclose(r["day"].iloc[0], 51 / 50.5 - 1)
    assert np.isclose(r["day"].iloc[-1], 0.02)
    price, dollars = pd.DataFrame({"X": [50.0, 50.0]}), pd.DataFrame({"X": [1e6, np.nan]})
    c = charges(price, dollars, 100.0, {"X": 7e-4})["X"]
    assert np.allclose(c, [10e-4 * 0.1 + 1e-4, 7e-4])
    print("ok")


if __name__ == "__main__":
    if sys.argv[1] == "check":
        check()
    elif sys.argv[1] == "fetch":
        fetch()
    else:
        study(sys.argv[2] if len(sys.argv) > 2 else "")
