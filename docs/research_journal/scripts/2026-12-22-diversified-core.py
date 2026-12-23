"""A weekly mix of stocks, Treasuries, property and gold against SPY (journal 2026-12-22-diversified-core).

python <this script> check           # weights, returns, costs and verdicts on made-up data
python <this script> count           # from the main checkout, offline: coverage and power, prints no returns
python <this script> study [run id]  # from the main checkout, offline: registered; an id completes a run
"""

import importlib.util
import sys
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from walkforward.config import load_system_config
from walkforward.data import service
from walkforward.data.bars import Feed, Timeframe, session_dates
from walkforward.research.splits import research_cutoff

_spec = importlib.util.spec_from_file_location(
    "rebalancing", Path(__file__).with_name("2026-12-22-month-end-rebalancing.py")
)
assert _spec is not None
assert _spec.loader is not None
rebalancing = importlib.util.module_from_spec(_spec)
sys.modules["rebalancing"] = rebalancing
_spec.loader.exec_module(rebalancing)

ten = rebalancing.ten
first = ten.first
FUNDS = {"SPY": "SPY", "EFA": "EFA", "VNQ": "etf/VNQ", "IEF": "etf/IEF", "GLD": "GLD"}
TRIPLE = {
    "SPY": ("UPRO", "SPY"),
    "IEF": ("TMF", "TLT"),
}  # slice of rule 3: fund bought, fund giving the signal
RULES = ["1 equal", "2 inverse volatility", "3 trend", "4 trend, 3x funds"]
HALF_LIFE, AVERAGE = 20, 200
COST, COST_TRIPLE = 4e-4, 8e-4  # a side; 2x doubles both
MIN_T = 2.5  # two-sided 5% shared by four rules
OLDER_FROM, OLDER_TO = "1962-02-01", "2004-11-18"  # ends the day GLD starts
POWER = 0.84  # normal quantile of 80%
Weights = dict[str, pd.DataFrame]


# ---------------------------------------------------------------- data
def inputs() -> dict[str, Any]:
    if pd.Timestamp(research_cutoff(date.today(), 6)) < pd.Timestamp(ten.END):
        raise SystemExit("the data would run past the research cutoff")
    factors = ten.table(ten.FRENCH, 4)
    y = pd.read_csv(rebalancing.YIELDS, index_col=0, parse_dates=True).iloc[:, 0].dropna()
    y = y[y.index <= ten.END]
    paths = {**FUNDS, **{s: s for pair in TRIPLE.values() for s in pair}}
    total = pd.DataFrame({s: ten.asset(p)["total"] for s, p in paths.items()})
    old = pd.DataFrame({
        "stocks": factors[1] + factors[4], "bonds": rebalancing.bond(rebalancing.on_days(y, factors.index)),
    }).loc[OLDER_FROM:OLDER_TO]  # fmt: skip
    return {"total": total, "bill": factors[4], "yield": y, "older": old}


# ---------------------------------------------------------------- rules
def weights(r: pd.DataFrame) -> Weights:
    """Wanted weights known at each close for the funds in `r`; NaN until every fund has `AVERAGE` returns."""
    n = r.shape[1]
    ready = (r.notna().cumsum() >= AVERAGE).all(axis=1)
    calm = 1 / np.sqrt((r**2).ewm(halflife=HALF_LIFE, min_periods=AVERAGE).mean())
    index = (1 + r).cumprod()
    out = {
        "1 equal": pd.DataFrame(1 / n, index=r.index, columns=r.columns),
        "2 inverse volatility": calm.div(calm.sum(axis=1), axis=0),
        "3 trend": (index > index.rolling(AVERAGE).mean()).astype(float) / n,
    }
    return {k: w.where(ready, np.nan) for k, w in out.items()}


def tripled(total: pd.DataFrame, trend: pd.DataFrame) -> pd.DataFrame:
    """Rule 3 with two slices in 3x funds, from the first close at which both funds have a return."""
    out = trend.copy()
    for fund, (bought, signal) in TRIPLE.items():
        above = weights(total[[signal]])["3 trend"][signal]
        out = out.drop(columns=fund).assign(**{bought: above / len(FUNDS)})
    ready = total[[b for b, _ in TRIPLE.values()]].notna().cumsum().ge(1).all(axis=1)
    return out.where(ready & out.notna().all(axis=1), np.nan)


def run(r: pd.DataFrame, bill: pd.Series, wanted: pd.DataFrame) -> pd.DataFrame:
    """Daily returns in excess of T-bills. Decided at a week's last close, traded at the next session's close,
    drifting until the next trade; the rest is in T-bills. Starts the session after the first purchase, whose
    cost is left out, as it is for SPY."""
    names = list(wanted.columns)
    week = pd.Series(r.index.to_period("W-FRI"), r.index)
    last = week != week.shift(-1)
    last.iloc[-1] = False  # the sample may end in mid-week
    orders = wanted.where(last, np.nan).shift(1).to_numpy(dtype=float)
    cost = np.array([COST_TRIPLE if s in {b for b, _ in TRIPLE.values()} else COST for s in names])
    returns, bills = r[names].to_numpy(dtype=float), bill.reindex(r.index).to_numpy(dtype=float)
    held, rows, started = np.zeros(len(names)), [], None
    for t in range(len(r)):
        if started is None and np.isnan(orders[t]).any():
            continue
        today = np.where(held > 0, returns[t], 0.0)  # a fund not owned may not exist yet
        gain = held * (today - bills[t])
        gross = bills[t] + gain.sum()
        now, paid, traded = held * (1 + today) / (1 + gross), 0.0, 0.0
        if not np.isnan(orders[t]).any():
            moved = np.abs(orders[t] - now)
            paid, traded, now = float(moved @ cost), float(moved.sum()), orders[t]
        rows.append([gross - bills[t], *((1 + gross) * (1 - k * paid) - 1 - bills[t] for k in (1, 2)),
                     held.sum(), traded, *gain])  # fmt: skip
        started, held = t if started is None else started, now
    if started is None:
        raise ValueError("no session with a complete decision")
    columns = ["gross", "1x", "2x", "in", "trades", *(f"from {s}" for s in names)]
    return pd.DataFrame(rows, index=r.index[started:], columns=columns).iloc[1:]


# ---------------------------------------------------------------- judging
def fall(excess: pd.Series, bill: pd.Series) -> float:
    return float(first.max_drawdown((1 + excess + bill.reindex(excess.index)).cumprod()))


def growth(excess: pd.Series, bill: pd.Series) -> float:
    total = 1 + excess + bill.reindex(excess.index)
    return float(100 * (np.prod(total.to_numpy()) ** (252 / len(total)) - 1))


def row(x: pd.DataFrame, stocks: pd.Series, bill: pd.Series) -> dict[str, float]:
    """`stocks`: SPY (or the older market) in excess of bills. A constant mix of it and bills has the same
    Sharpe at any weight, so the Sharpe difference is also the difference to the mix of equal risk."""
    b = stocks.reindex(x.index)
    one = first.compare(x["1x"], b)
    share = float(x["1x"].std() / b.std())
    out = {
        "sharpe": one["sharpe"], "sharpe_2x": float(first.sharpe_ratio(x["2x"], 252)),
        "spy_sharpe": one["spy_sharpe"], "paired_t": one["paired_t"], "correlation": one["correlation"],
        "beta": one["beta"], "alpha_year_pct": 252e-2 * one["alpha_bps"], "alpha_t": one["alpha_t"],
        "vol_pct": 100 * one["vol_year"], "spy_vol_pct": float(100 * b.std() * np.sqrt(252)),
        "cagr_pct": growth(x["1x"], bill), "spy_cagr_pct": growth(b, bill),
        "mix_cagr_pct": growth(share * b, bill), "at_spy_risk_cagr_pct": growth(x["1x"] / share, bill),
        "drawdown": fall(x["1x"], bill), "mix_drawdown": fall(share * b, bill), "spy_drawdown": fall(b, bill),
        "worst_day_pct": float(100 * x["1x"].min()), "spy_worst_day_pct": float(100 * b.min()),
        "in": float(x["in"].mean()), "trades_year": float(252 * x["trades"].mean()),
        "years": len(x) / 252,
    }  # fmt: skip
    for c in x.columns[
        x.columns.str.startswith("from ")
    ]:  # the same path, had this fund earned the bill rate
        out[f"sharpe_without_gain_{c[5:]}"] = float(
            (x["1x"].mean() - x[c].mean()) / x["1x"].std() * np.sqrt(252)
        )
    return out


def rising(y: pd.Series) -> set[int]:
    """Calendar years in which the 10-year yield ended higher than the year before."""
    end = y.groupby(y.index.year).last()
    return set(end.index[end.diff() > 0])


def evaluate(
    d: dict[str, Any],
) -> tuple[dict[str, dict[str, float]], dict[str, bool], dict[str, pd.DataFrame]]:
    total, bill, up = d["total"], d["bill"], rising(d["yield"])
    main = weights(total[list(FUNDS)])
    main["4 trend, 3x funds"] = tripled(total, main["3 trend"])
    series = {k: run(total, bill, w) for k, w in main.items()}
    older = {f"{k} (older)": run(d["older"], bill, w) for k, w in weights(d["older"]).items()}
    rows: dict[str, dict[str, float]] = {}
    for group, stocks in ((series, total["SPY"]), (older, d["older"]["stocks"])):
        spy = stocks - bill.reindex(stocks.index)
        for name, x in group.items():
            year = x.index.year.isin(up)
            parts = {"": year | ~year, " rates up": year, " rates down": ~year}
            if group is series:
                parts |= {" early": x.index < ten.SPLIT, " late": x.index >= ten.SPLIT}
            for part, mask in parts.items():
                rows[name + part] = row(x[mask], spy, bill)
    same = series["3 trend"].reindex(series[RULES[3]].index)
    spy = total["SPY"] - bill.reindex(total.index)
    rows["3 trend, sessions of 4"] = row(same, spy, bill)
    checks = {}
    for name in RULES:
        a, parts = rows[name], [rows[f"{name} {k}"] for k in ("early", "late")]
        lead = (
            min(a["sharpe"], a["sharpe_2x"]) > a["spy_sharpe"]
            and all(p["sharpe"] > p["spy_sharpe"] for p in parts)
            and a["drawdown"] > a["mix_drawdown"]
        )
        if name == RULES[3]:
            lead = lead and a["sharpe"] >= rows["3 trend, sessions of 4"]["sharpe"]
        else:
            o = rows[f"{name} (older)"]
            lead = lead and o["sharpe"] > o["spy_sharpe"]
        bonds, gold = ("TMF" if name == RULES[3] else "IEF"), "GLD"
        checks[f"{name}: beats SPY"] = bool(lead and a["paired_t"] >= MIN_T)
        checks[f"{name}: lead"] = bool(lead)
        checks[f"{name}: without one asset's gain"] = bool(
            min(a[f"sharpe_without_gain_{s}"] for s in (bonds, gold)) >= a["spy_sharpe"]
        )
    return rows, checks, series | older


def study() -> None:
    d = inputs()
    rows, checks, series = evaluate(d)
    config = {
        "journal": "2026-12-22-diversified-core", "funds": FUNDS, "triple": TRIPLE, "half_life": HALF_LIFE,
        "average": AVERAGE, "cost": COST, "cost_triple": COST_TRIPLE, "min_t": MIN_T,
        "older": [OLDER_FROM, OLDER_TO], "end": ten.END,
    }  # fmt: skip
    main = series[RULES[0]]
    nets = {f"core_{k}": x["1x"] for k, x in series.items() if k != RULES[0]}
    tables = {
        "".join(c if c.isalnum() else "_" for c in k): x.rename(index=str).rename_axis("session")
        for k, x in series.items()
    }
    run_id = sys.argv[2] if len(sys.argv) > 2 else ""
    first.register(f"core_{RULES[0]}", "etf:diversified_core", config, {"rows": rows}, checks, main, nets,
                   tables, d["total"].rename(index=str), run_id=run_id)  # fmt: skip
    print(pd.DataFrame(rows).T.round(2).T.to_string())
    print(checks)


# ---------------------------------------------------------------- counting
def detectable(correlation: float, years: float) -> tuple[float, float]:
    """Sharpe difference that reaches `MIN_T`, and the true one that does so four times in five."""
    error = float(np.sqrt(2 * (1 - correlation) / years))
    return MIN_T * error, (MIN_T + POWER) * error


def against_sip(symbol: str) -> str:
    """Sessions whose ratio of the vendor's close to the consolidated one is over 0.5% from its median."""
    ctx = service.open_data(load_system_config(), None, offline=True)
    end = pd.Timestamp(ten.END).date()
    b = ctx.cache.get_bars([symbol], date(2016, 1, 4), end, Timeframe.DAY1, feed=Feed.SIP, offline=True)
    sip = pd.Series(
        b["close"].to_numpy(dtype=float),
        pd.to_datetime(session_dates(pd.DatetimeIndex(b.index.get_level_values("timestamp")))),
    )
    ratio = (ten.asset(symbol)["close"] / sip).dropna()
    return (
        f"{symbol}: {len(ratio)} sessions, {int(((ratio / ratio.median() - 1).abs() > 0.005).sum())} differ"
    )


def count() -> None:
    """Coverage only: no return, weight or result is printed."""
    d = inputs()
    total, days = d["total"], d["total"]["SPY"].dropna().index
    for s in total:
        have = total[s].dropna().index
        gaps = days[(days >= have[0]) & ~days.isin(have)]
        print(f"{s:5} {have[0].date()} to {have[-1].date()}  {len(have)} sessions, {len(gaps)} missing, "
              f"{len(have.difference(days))} extra, {int(have.duplicated().sum())} double")  # fmt: skip
    print("sessions without a T-bill rate:", len(days.difference(d["bill"].dropna().index)))
    print(
        "sessions in the older sample:",
        len(d["older"]),
        "missing:",
        int(d["older"].iloc[1:].isna().sum().sum()),
    )
    for s in ("SPY", "TLT", "GLD"):
        print("against consolidated closes since 2016,", against_sip(s))
    main = weights(total[list(FUNDS)])
    wanted = {**main, RULES[3]: tripled(total, main["3 trend"])}
    samples = {k: run(total, d["bill"], w).index for k, w in wanted.items()}
    samples |= {f"{k} (older)": run(d["older"], d["bill"], w).index for k, w in weights(d["older"]).items()}
    for k, i in samples.items():
        print(f"{k:32} {i[0].date()} to {i[-1].date()}  {len(i)} sessions, {len(i) / 252:.1f} years, "
              f"{i.to_period('W-FRI').nunique()} weeks")  # fmt: skip
    print("Smallest Sharpe difference that reaches the bar / that is found four times in five:")
    lengths = (10.5, len(samples[RULES[0]]) / 252, len(samples[f"{RULES[0]} (older)"]) / 252, 1000.0)
    table = {f"{y:.0f} years": {c: "{:.2f} / {:.2f}".format(*detectable(c, y)) for c in (0.5, 0.7, 0.8, 0.9)}
             for y in lengths}  # fmt: skip
    print(pd.DataFrame(table).rename_axis("correlation with SPY").to_string())


# ---------------------------------------------------------------- made-up data
def made_up(seed: int = 0) -> dict[str, Any]:
    rng, days = np.random.default_rng(seed), pd.bdate_range("2009-01-01", "2020-12-31")
    names = [*FUNDS, "TLT", "UPRO", "TMF"]
    total = pd.DataFrame(rng.normal(0.0002, 0.01, (len(days), len(names))), days, names)
    total.loc[:"2009-06-25", ["UPRO", "TMF"]] = np.nan
    old_days = pd.bdate_range("1998-01-01", "2004-11-18")
    old = pd.DataFrame(rng.normal(0.0002, 0.01, (len(old_days), 2)), old_days, ["stocks", "bonds"])
    every = old_days.union(days)
    y = pd.Series(4 + rng.normal(0, 0.05, len(every)).cumsum() / 5, every)
    return {"total": total, "bill": pd.Series(1e-4, every), "yield": y, "older": old}


def check_run() -> None:
    # two funds, first decision on Friday 10, bought on Monday 13, earning from Tuesday 14
    days = pd.bdate_range("2020-01-06", periods=15)
    r = pd.DataFrame({"A": 0.10, "B": 0.0}, index=days)
    bill = pd.Series(0.01, days)
    wanted = pd.DataFrame({"A": 0.5, "B": 0.25}, index=days)
    wanted.loc[:"2020-01-09"] = np.nan
    wanted.loc["2020-01-13":"2020-01-16", "A"] = 0.9  # not a week's last close: ignored
    wanted.loc["2020-01-17":] = [0.0, 1.0]
    x = run(r, bill, wanted)
    assert x.index[0] == pd.Timestamp("2020-01-14")
    one = 0.5 * 0.10 + 0.25 * 0.0 + 0.25 * 0.01  # both funds and the quarter in bills
    assert np.isclose(x["gross"].iloc[0], one - 0.01)
    assert np.isclose(x["from A"].iloc[0], 0.5 * 0.09)
    assert np.isclose(x["from B"].iloc[0], 0.25 * -0.01)
    a, b, cash = 0.5 * 1.1, 0.25, 0.25 * 1.01  # drifted, not reset
    two = (a * 0.10 + cash * 0.01) / (a + b + cash)
    assert np.isclose(x["gross"].iloc[1], two - 0.01)
    # five sessions of drift, then everything into B at Monday 20's close
    a, b, cash = 0.5 * 1.1**5, 0.25, 0.25 * 1.01**5
    whole, before = a + b + cash, 0.5 * 1.1**4 + 0.25 + 0.25 * 1.01**4
    traded = a / whole + 1 - b / whole
    monday = x.loc["2020-01-20"]
    assert np.isclose(monday["trades"], traded)
    assert np.isclose(monday["1x"], whole / before * (1 - COST * traded) - 1.01)
    assert np.isclose(monday["2x"], whole / before * (1 - 2 * COST * traded) - 1.01)
    assert np.isclose(x["gross"].loc["2020-01-21"], -0.01)  # B earns nothing, bills 1%
    assert x["trades"].drop(pd.Timestamp("2020-01-20")).eq(0).all()


def check_weights() -> None:
    # B moves three times as much as A; A is above its average, B below
    n = 300
    long = pd.bdate_range("2019-01-01", periods=n)
    sign = np.where(np.arange(n) % 2 == 0, 1.0, -1.0)
    w = weights(pd.DataFrame({"A": 0.01 * sign, "B": 0.03 * sign}, index=long))
    assert np.allclose(w["1 equal"].iloc[-1], 0.5)
    assert np.allclose(w["2 inverse volatility"].iloc[-1], [0.75, 0.25])
    assert w["1 equal"].iloc[: AVERAGE - 1].isna().all().all()
    assert all(v.iloc[AVERAGE - 1].notna().all() for v in w.values())
    w = weights(pd.DataFrame({"A": 0.001, "B": -0.001}, index=long))
    assert w["3 trend"].iloc[-1].tolist() == [0.5, 0.0]
    late = pd.DataFrame({"A": 0.001, "B": 0.001}, index=long)
    late.loc[late.index[:50], "B"] = np.nan  # a fund that starts later delays everything
    w = weights(late)
    assert w["3 trend"].iloc[: AVERAGE + 49].isna().all().all()
    assert w["3 trend"].iloc[AVERAGE + 49].tolist() == [0.5, 0.5]


def check_no_lookahead() -> None:
    # changing or cutting later data changes nothing earlier
    d = made_up()
    cut = pd.Timestamp("2016-06-15")
    changed = {**d, "total": d["total"].copy()}
    changed["total"].loc[changed["total"].index > cut] = 0.05
    shorter = {**d, "total": d["total"].loc[:cut]}
    results = []
    for v in (d, changed, shorter):
        w = weights(v["total"][list(FUNDS)])
        w[RULES[3]] = tripled(v["total"], w["3 trend"])
        results.append({k: run(v["total"], v["bill"], a).loc[:cut] for k, a in w.items()})
    for k in RULES:
        pd.testing.assert_frame_equal(results[0][k], results[1][k])
        pd.testing.assert_frame_equal(results[0][k], results[2][k])
    w = weights(d["total"][list(FUNDS)])
    x3 = tripled(d["total"], w["3 trend"])
    assert set(x3.columns) == {"UPRO", "TMF", "EFA", "VNQ", "GLD"}
    done = x3.dropna()
    assert (done["UPRO"] == w["3 trend"].loc[done.index, "SPY"]).all()


def check_verdicts() -> None:
    # a mix of SPY and bills has SPY's Sharpe and no paired difference; the verdicts run to the end
    d = made_up()
    spy = d["total"]["SPY"] - d["bill"].reindex(d["total"].index)
    half = pd.DataFrame(dict.fromkeys(("gross", "1x", "2x", "from SPY"), spy / 2)).assign(
        **{"in": 0.5}, trades=0.0
    )
    q = row(half, spy, d["bill"])
    assert np.isclose(q["sharpe"], q["spy_sharpe"])
    assert np.isclose(q["drawdown"], q["mix_drawdown"])
    assert np.isclose(q["at_spy_risk_cagr_pct"], q["spy_cagr_pct"])
    assert np.isclose(q["sharpe_without_gain_SPY"], 0, atol=1e-9)
    rows, checks, series = evaluate(d)
    assert len(series) == 7
    assert len(checks) == 12
    assert not any(v for k, v in checks.items() if k.endswith("beats SPY"))
    assert all(np.isfinite(list(v.values())).all() for v in rows.values())
    strong = {**d, "total": d["total"].copy(), "older": d["older"].copy()}
    strong["total"][["EFA", "VNQ", "IEF", "GLD", "TMF", "TLT"]] += 0.004
    strong["older"]["bonds"] += 0.004
    assert evaluate(strong)[1]["1 equal: beats SPY"]
    assert rising(pd.Series([4.0, 5.0, 3.0], pd.to_datetime(["2000-12-29", "2001-12-31", "2002-12-31"]))) == {
        2001
    }
    assert np.allclose(detectable(0.5, 25), [0.5, 0.668])


def check() -> None:
    for part in (check_run, check_weights, check_no_lookahead, check_verdicts):
        part()
    print("ok")


if __name__ == "__main__":
    commands = {"check": check, "count": count, "study": study}
    if len(sys.argv) < 2 or sys.argv[1] not in commands:
        raise SystemExit(__doc__)
    commands[sys.argv[1]]()
