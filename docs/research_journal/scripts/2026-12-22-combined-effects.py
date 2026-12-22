"""One account switching between published calendar effects (journal 2026-12-22-combined-effects). Offline.

python <this script> check    # made-up data: hand-computed answers, no lookahead
python <this script> count    # from the main checkout: coverage, active days, trades; no return of any rule
python <this script> study [run id]  # registered, once; an id completes an interrupted run
"""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import numpy as np
import pandas as pd
import pandas_market_calendars as pmc
import yaml


def load(name: str, file: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(file))
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


follow = load("follow", "2026-12-22-flow-follow-ups.py")
abroad, ten = follow.abroad, follow.ten

FOMC = Path("configs/calendar/fomc_statements.yaml")
MARKETS = {"DE": ("GDAXI", "XETR"), "UK": ("FTSE", "LSE"), "JP": ("N225", "JPX"),
           "CA": ("GSPTSE", "TSX"), "AU": ("AXJO", "ASX")}  # fmt: skip
PUBLISHED = {"turn_of_month": 1988, "pre_holiday": 1988, "new_moon": 2006, "option_week": 2013, "fomc": 2015}
PAST, START = "1984-01-01", "1989-01-01"
DAYS_BEFORE, DAYS_AFTER, MOON_DAYS, MIN_YEARS = 1, 3, 3, 5
EXPIRY_FRIDAY = {"JPX": 2}  # Japan's options expire on the second Friday, the others' on the third
COST = {"abroad": 2e-4, "SPY": 1e-4, "SHY": 1e-4, "UPRO": 2e-4}
MIN_T, MIN_T_LATER, MIN_MARKETS, ACCOUNT, LIMIT = 2.39, 1.65, 4, 1000.0, 5


def expected(exchange: str, first: str, last: str) -> pd.DatetimeIndex:
    """Sessions by the regular holiday rules. Unplanned closures (2001-09-11) are not known in advance."""
    holidays = pmc.get_calendar(exchange).regular_holidays.holidays(first, last)
    return pd.bdate_range(first, last).difference(pd.DatetimeIndex(holidays))


def windows(days: pd.DatetimeIndex, exchange: str, statements: pd.DatetimeIndex) -> pd.DataFrame:
    """1 where an effect wants the return from the last close to this session's close. Dates only."""
    month = pd.Series(days.to_period("M"), days)
    left = month.groupby(month).cumcount(ascending=False)
    gone = month.groupby(month).cumcount()
    following = days + pd.offsets.BDay(1)
    friday = days.to_period("W-SUN").start_time + pd.Timedelta(days=ten.FRIDAY)
    nth = (friday.day - 1) // 7 + 1
    noon = days + pd.Timedelta(hours=12)
    age = ((noon - ten.NEW_MOON) / pd.Timedelta(days=1)) % ten.MONTH
    from_moon = np.minimum(age, ten.MONTH - age)
    out = {
        "turn_of_month": (left < DAYS_BEFORE) | (gone < DAYS_AFTER),
        "pre_holiday": ~following.isin(days),
        "new_moon": from_moon <= MOON_DAYS,
        "option_week": nth == EXPIRY_FRIDAY.get(exchange, 3),
        "fomc": days.isin(statements),
    }
    return pd.DataFrame({k: np.asarray(v, dtype=bool) for k, v in out.items()}, index=days)


def on_sessions(flags: pd.DataFrame, sessions: pd.DatetimeIndex) -> pd.DataFrame:
    """Moved to the sessions that took place: what can't be sold on a closed day is held through the next."""
    at = sessions.searchsorted(flags.index)
    inside = at < len(sessions)
    moved = flags[inside].groupby(sessions[at[inside]]).max()
    return moved.reindex(sessions, fill_value=False).astype(bool)


def allowed(flags: pd.DataFrame, r: pd.Series, cost: float) -> pd.DataFrame:
    """The walk-forward weight, 0 or 1 for a calendar year: published in an earlier year, and not refuted by
    its own past here (net return a session above the other sessions'), once it spans MIN_YEARS."""
    years = pd.Series(r.index.year, r.index)
    out = pd.DataFrame(False, index=flags.index, columns=flags.columns)
    for name, f in flags.items():
        seen = f.index[f]
        entries = f & ~f.shift(1, fill_value=False)
        for year in years.unique():
            fine = PUBLISHED[str(name)] < year
            start = pd.Timestamp(year, 1, 1)
            if fine and len(seen) and year - seen[0].year >= MIN_YEARS:
                past = (r.index < start) & (r.index >= seen[0])
                inside, other = past & f.to_numpy(), past & ~f.to_numpy()
                paid = 2 * cost * entries[past].sum() / inside.sum()
                fine = bool(r[inside].mean() - paid > r[other].mean())
            out.loc[(years == year).to_numpy(), name] = fine
    return out


def position(
    r: pd.Series, exchange: str, cost: float, statements: pd.DatetimeIndex, gated: bool = True
) -> pd.Series:
    """1 in the sessions the account owns the index: at least one allowed effect wants it."""
    first, last = r.index[0], r.index[-1]
    days = expected(exchange, str(first.date()), str((last + pd.DateOffset(months=2)).date()))
    flags = on_sessions(windows(days, exchange, statements), r.index)
    flags.iloc[0] = False  # nothing is owned before the first close
    if gated:
        flags &= allowed(flags, r, cost)
    else:
        for name in flags:
            flags[name] &= r.index.year > PUBLISHED[str(name)]
    return flags.any(axis=1).astype(float)


def pooled(frames: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Equal slices of the markets whose data has begun; a market closed that day earns nothing."""
    days = pd.DatetimeIndex(sorted(set().union(*[f.index for f in frames.values()])))
    total, count = 0.0, 0.0
    for f in frames.values():
        begun = pd.Series((days >= f.index[0]).astype(float), days)
        total = total + f.reindex(days).fillna(0.0)
        count = count + begun
    out: pd.DataFrame = total.div(count, axis=0)
    return out


def switch(own: pd.DataFrame, r: pd.DataFrame, cost: dict[str, float]) -> pd.DataFrame:
    """Close to close, turnover netted between effects; each fund at its own cost a side."""
    parts = [follow.close_to_close(own[[k]], r[[k]], cost[k]) for k in own]
    out: pd.DataFrame = parts[0]
    for p in parts[1:]:
        out = out + p
    return out


def excess(x: pd.DataFrame, bill: pd.Series) -> pd.DataFrame:
    return x.assign(**{k: x[k] - bill for k in ("gross", "1x", "2x")})


def statement_days() -> pd.DatetimeIndex:
    rows = yaml.safe_load(FOMC.read_text(encoding="utf-8"))["statements"]
    return pd.DatetimeIndex([x["date"] for x in rows])


NONE = pd.DatetimeIndex([])


def index_returns(name: str) -> pd.Series:
    r = abroad.stocks(name).dropna()
    return r[(r.index >= PAST) & (r.index <= ten.END)]


def halves(days: pd.Index) -> dict[str, np.ndarray]:
    first = np.arange(len(days)) < len(days) // 2
    return {"first": first, "second": ~first}


def against(x: pd.DataFrame, hold: pd.Series, beside: pd.Series | None = None) -> dict[str, float]:
    """Against `hold`; `beside` is a second asset the intercept must not take credit for."""
    both = hold.to_frame("hold") if beside is None else pd.DataFrame({"hold": hold, "beside": beside})
    row = ten.judge(x, both)
    one, two = ten.first.compare(x["1x"], hold), ten.first.compare(x["2x"], hold)
    row |= {"paired_t": one["paired_t"], "sharpe_2x": two["sharpe"], "beta": one["beta"]}
    row["drawdown"] = float(ten.first.max_drawdown((1 + x["1x"]).cumprod()))
    row["hold_drawdown"] = float(ten.first.max_drawdown((1 + hold).cumprod()))
    row["worst_day_pct"] = float(100 * x["1x"].min())
    return row


def study() -> None:
    rows: dict[str, dict[str, float]] = {}
    runs: dict[str, pd.DataFrame] = {}

    def add(name: str, x: pd.DataFrame, hold: pd.Series, beside: pd.Series | None = None) -> None:
        assert not x.isna().any().any(), name
        assert not hold.isna().any(), name
        runs[name], rows[name] = x, against(x, hold, beside)
        for part, mask in halves(x.index).items():
            rows[f"{name}, {part} half"] = against(
                x[mask], hold[mask], None if beside is None else beside[mask]
            )

    each, own_hold = {}, {}
    for k, (name, exchange) in MARKETS.items():
        r = index_returns(name)
        own = position(r, exchange, COST["abroad"], NONE)
        own, r = own[own.index >= START], r[r.index >= START]
        each[k] = switch(own.to_frame("index"), r.to_frame("index"), {"index": COST["abroad"]})
        own_hold[k] = r.to_frame("hold")
    add("abroad", pooled(each), pooled(own_hold)["hold"])
    for k, x in each.items():
        runs[f"abroad_{k}"], rows[f"abroad_{k}"] = x, against(x, own_hold[k]["hold"])

    spy = ten.asset("SPY")["total"]
    own = position(spy, "NYSE", COST["SPY"], statement_days())
    bill = ten.table(ten.FRENCH, 4)[4].reindex(spy.index).ffill()
    main = switch(own.to_frame("SPY"), spy.to_frame("SPY"), COST)
    add("main", excess(main, bill), spy - bill)

    funds = pd.DataFrame({"SPY": spy, "SHY": ten.asset("etf/SHY")["total"]}).dropna()
    o = own[funds.index]
    parked = switch(pd.DataFrame({"SPY": o, "SHY": 1 - o}), funds, COST)
    add(
        "parked",
        excess(parked, bill[funds.index]),
        (spy - bill)[funds.index],
        funds["SHY"] - bill[funds.index],
    )

    three = ten.asset("UPRO")["total"]
    three = three[three.index.isin(spy.index)]
    wild = switch(own[three.index].to_frame("UPRO"), three.to_frame("UPRO"), COST)
    add("aggressive", excess(wild, bill[three.index]), (spy - bill)[three.index])

    e = rows["abroad"]
    evidence = (
        e["t"] >= MIN_T and e["extra_2x_pct"] > 0
        and all(rows[f"abroad, {p} half"]["extra_pct"] > 0 for p in ("first", "second"))
        and rows["abroad, second half"]["t"] >= MIN_T_LATER
        and sum(rows[f"abroad_{k}"]["extra_pct"] > 0 for k in MARKETS) >= MIN_MARKETS
    )  # fmt: skip
    checks = {"evidence_abroad": evidence}
    for name in ("main", "parked", "aggressive"):
        w = rows[name]
        parts = [rows[f"{name}, {p} half"] for p in ("first", "second")]
        checks[name] = (
            evidence and w["paired_t"] >= MIN_T and w["t"] >= MIN_T and w["extra_2x_pct"] > 0
            and min(w["sharpe"], w["sharpe_2x"]) > w["hold_sharpe"]
            and all(p["sharpe"] > p["hold_sharpe"] for p in parts)
        )  # fmt: skip
    money = {
        "aggressive": ACCOUNT * float(np.prod(1 + wild["1x"])),
        "spy_same_days": ACCOUNT * float(np.prod(1 + spy[three.index])),
        "upro_held": ACCOUNT * float(np.prod(1 + three)),
        "deepest_fall": float(ten.first.max_drawdown((1 + wild["1x"]).cumprod())),
    }
    config = {"journal": "2026-12-22-combined-effects", "markets": MARKETS, "published": PUBLISHED,
              "windows": [DAYS_BEFORE, DAYS_AFTER, MOON_DAYS], "min_years": MIN_YEARS, "start": START,
              "past": PAST, "cost": COST, "min_t": [MIN_T, MIN_T_LATER], "end": ten.END}  # fmt: skip
    tables = {k: x.rename(index=str).rename_axis("session") for k, x in runs.items()}
    others = {f"combined_{k}": x["1x"] for k, x in runs.items() if k != "abroad"}
    ten.first.register(
        "combined_abroad", "etf:combined_effects", config, {"rows": rows, "account_1000": money}, checks,
        runs["abroad"], others, tables, tables["abroad"], run_id=sys.argv[2] if len(sys.argv) > 2 else "",
    )  # fmt: skip
    print(pd.DataFrame(rows).T.round(2).to_string())
    print(checks, {k: round(v, 2) for k, v in money.items()})


def count() -> None:
    """Coverage and activity before any effect is switched off, so an upper limit. No rule's return."""
    rows, holds = {}, {}
    data = {k: (index_returns(n), x, NONE) for k, (n, x) in MARKETS.items()}
    data["US"] = (ten.asset("SPY")["total"], "NYSE", statement_days())
    for k, (r, exchange, statements) in data.items():
        own = position(r, exchange, 0.0, statements, gated=False)
        planned = expected(exchange, str(r.index[0].date()), ten.END)
        for since in ("1989", "2007", "2014"):
            o = own[own.index >= f"{since}-01-01"]
            years = len(o) / 252
            stretch = o.groupby((o != o.shift(1)).cumsum()).sum()
            stretch = stretch[stretch > 0]
            rows[f"{k} since {since}"] = {
                "from": o.index[0].date(), "active_share": o.mean(), "active_days_252": 252 * o.mean(),
                "round_trips_252": len(stretch) / years, "longest": stretch.max(),
                "over_the_limit": (stretch > LIMIT).mean(),
                "absent": len(planned.difference(r.index)), "unplanned": len(r.index.difference(planned)),
            }  # fmt: skip
        if k in MARKETS:
            holds[k] = pd.DataFrame({"hold": r, "own": own}).loc[START:]
    print(pd.DataFrame(rows).T.to_string())
    pool = pooled(holds)
    for name, x in (("whole", pool), ("second half", pool[halves(pool.index)["second"]])):
        p, years = x["own"].mean(), len(x) / 252
        noise = np.sqrt(252 * p * (1 - p)) * x["hold"].std() / np.sqrt(years)
        print(f"abroad, {name} from {x.index[0].date()}: standard error about {100 * noise:.2f}% a year")


def check() -> None:
    days = expected("NYSE", "2023-12-01", "2024-03-28")
    f = windows(days, "NYSE", pd.DatetimeIndex(["2024-01-31"]))

    def dates(name: str, frame: pd.DataFrame = f) -> list[str]:
        d = frame.loc["2024-01-01":"2024-02-10", name]
        return list(d.index[d].strftime("%m-%d"))

    assert dates("turn_of_month") == ["01-02", "01-03", "01-04", "01-31", "02-01", "02-02", "02-05"]
    assert dates("pre_holiday") == ["01-12"]  # before Martin Luther King's day
    assert dates("option_week") == ["01-16", "01-17", "01-18", "01-19"]
    assert dates("new_moon") == ["01-08", "01-09", "01-10", "01-11", "01-12", "02-07", "02-08", "02-09"]
    assert dates("fomc") == ["01-31"]
    japan = windows(expected("JPX", "2023-12-01", "2024-03-28"), "JPX", NONE)
    assert dates("option_week", japan) == ["01-09", "01-10", "01-11", "01-12", "02-05", "02-06", "02-07",
                                           "02-08", "02-09"]  # fmt: skip
    # an unplanned closure: owned for the closed day, so also through the next session
    closed = expected("NYSE", "2001-08-01", "2001-10-31").difference(pd.date_range("2001-09-11", periods=4))
    moved = on_sessions(pd.DataFrame({"x": [True]}, index=pd.DatetimeIndex(["2001-09-11"])), closed)
    assert moved.index[moved["x"]].strftime("%m-%d").tolist() == ["09-17"]

    # netted turnover, two funds: in for sessions 1 and 2, parked otherwise
    five = pd.bdate_range("2024-01-01", periods=5)
    own = pd.DataFrame({"SPY": [0.0, 1, 1, 0, 0]}, index=five).assign(SHY=lambda x: 1 - x["SPY"])
    r = pd.DataFrame({"SPY": 0.01, "SHY": 0.001}, index=five)
    x = switch(own, r, COST)
    assert np.allclose(x["gross"], [0.001, 0.01, 0.01, 0.001, 0.001])
    assert np.allclose(x["trades"], [1, 2, 0, 2, 0])
    assert np.allclose(x["gross"] - x["2x"], [2e-4, 4e-4, 0, 4e-4, 0])
    pool = pooled({"a": r[["SPY"]], "b": 3 * r[["SPY"]].iloc[[2, 4]]})
    assert np.allclose(pool["SPY"], [0.01, 0.01, 0.02, 0.005, 0.02])

    # the yearly weight: a good effect stays, a bad one goes after five years, an unpublished one waits
    long = expected("NYSE", "1984-01-01", "2016-12-30")
    flags = windows(long, "NYSE", NONE)
    good = pd.Series(np.where(flags["turn_of_month"], 0.002, 0.0), long)
    bad = pd.Series(np.where(flags["turn_of_month"], -0.002, 0.0), long)
    assert allowed(flags, good, 0.0)["turn_of_month"].groupby(long.year).first().loc[1989:].all()
    assert not allowed(flags, good, 0.0)["turn_of_month"].loc[:"1988"].any()
    assert not allowed(flags, bad, 0.0)["turn_of_month"].any()
    young = allowed(flags["1986":], bad["1986":], 0.0)["turn_of_month"]
    assert young.groupby(young.index.year).first().loc[1989:1992].tolist() == [True, True, False, False]
    assert not allowed(flags, good, 0.01)["turn_of_month"].any()  # costs count
    assert not allowed(flags, good, 0.0)["option_week"].loc[:"2013"].any()

    # no lookahead: what follows a date, cut off or changed, never changes a position up to it
    noise = pd.Series(np.random.default_rng(0).normal(0, 0.01, len(long)), long)
    whole = position(noise, "NYSE", 1e-4, NONE)
    assert 0.1 < whole.loc["1989":].mean() < 0.7
    for cut in ("1995-06-14", "2004-01-02", "2013-12-31", "2015-01-30"):
        assert position(noise[:cut], "NYSE", 1e-4, NONE).equals(whole[:cut])
        other = noise.where(noise.index <= cut, -5 * noise)
        assert position(other, "NYSE", 1e-4, NONE)[:cut].equals(whole[:cut])
    print("ok")


if __name__ == "__main__":
    commands = {"check": check, "count": count, "study": study}
    if len(sys.argv) < 2 or sys.argv[1] not in commands:
        raise SystemExit(__doc__)
    commands[sys.argv[1]]()
