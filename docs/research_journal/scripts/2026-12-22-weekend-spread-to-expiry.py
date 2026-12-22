"""Puts sold for the weekend and held to expiry, journal 2026-12-22-weekend-spread-to-expiry.

Run with the main checkout as the working directory:

    python <this script> check                # made-up quotes with known answers; no real data
    python <this script> build SPY            # chains -> legs and their quotes; counts only, no profit
    python <this script> study                # registered: both rules (after the builds of SPY, QQQ and IWM)
    python <this script> study T1 [run id]    # one rule; the run id completes an interrupted run

Reuses the functions of the third batch and the settlement of the to-expiry study. Writes
data/options/weekend_<symbol>.parquet. The rules are the constants below, part of the pre-registration.
"""

import importlib.util
import io
import sys
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from unittest.mock import patch

import numpy as np
import pandas as pd
from scipy.stats import norm

_spec = importlib.util.spec_from_file_location(
    "third", Path(__file__).with_name("2026-12-22-options-third-batch.py")
)
assert _spec is not None
assert _spec.loader is not None
third = importlib.util.module_from_spec(_spec)
sys.modules["third"] = third
_spec.loader.exec_module(third)
expiry, second, old, first = third.expiry, third.second, third.old, third.first

T1, T2 = "T1_weekend_put_spread_to_expiry", "T2_weekend_put_to_expiry"
LEGS = {T1: [(-1, 0.25), (1, 0.10)], T2: [(-1, 0.25)]}  # side and delta of the puts
expiry.LIFE.update({T1: (1, 1), T2: (1, 1)})  # filled at one close, settled at the next
FROM = {"SPY": "2018-02-22", "QQQ": "2021-04-29", "IWM": "2021-10-14"}  # first decision, see the journal
PERIODS = [("2018", "2021"), ("2022", "2025")]
OPTION_RULES = 25
MIN_T_ADD = round(float(norm.ppf(1 - 0.05 / OPTION_RULES / 2)), 2)
third.MIN_T_ADD = MIN_T_ADD  # its `judge` reads this
LEAD_T = 2.0
MAX_DAYS = 6  # from the decision to an expiry after a long weekend
KEY = old.KEY


def weekends(market: pd.DatetimeIndex, quoted: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """W3's decision dates; the settlement day needs no quotes, the decision and the fill do."""
    days = third.before_weekends(market, market)
    fill = market[market.get_indexer(days) + 1]
    return days[days.isin(quoted) & fill.isin(quoted)]


def follow(
    d: pd.DataFrame, spot: pd.Series, market: pd.DatetimeIndex, days: pd.DatetimeIndex
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Positions decided on `days` from that day's quotes alone: step -1 is the decision, 0 the fill, 1 the
    settlement, which needs no quote. Also, by position, if every leg had a bid and an ask at the fill."""
    today = d[d["date"].isin(days)]
    e = expiry.lives(today, market)
    e = e[e["life"] == 1].sort_values(["date", "expiration"]).groupby("date").first()
    x = second.out_of_the_money(today, old.at_the_money(today, e["expiration"], spot))
    parts = []
    for rule, legs in LEGS.items():
        k = pd.concat([second.closest(x, "p", delta)["strike"] for _, delta in legs], axis=1).dropna()
        k = k[k.nunique(axis=1) == len(legs)]
        for n, (side, _) in enumerate(legs):
            for step in (-1, 0, 1):
                parts.append(pd.DataFrame({
                    "decision": k.index, "rule": rule, "leg": n, "type": "p", "side": side,
                    "strike": k.iloc[:, n].to_numpy(), "life": 1, "step": step,
                    "expiration": e["expiration"].reindex(k.index).to_numpy(),
                    "date": market[market.get_indexer(k.index) + 1 + step],
                }))  # fmt: skip
    path = pd.concat(parts, ignore_index=True)
    path = path.merge(d[[*KEY, "bid", "ask"]], on=KEY, how="left", validate="many_to_one")
    path["trade"] = path["rule"].str[:2] + path["decision"].dt.strftime("%Y%m%d")
    path["delta"] = np.nan
    seen = (path["step"] <= 0).to_numpy()
    path.loc[seen, "delta"] = second.position_deltas(path[seen], d, spot)
    unfilled = path.loc[(path["step"] == 0) & ~((path["bid"] > 0) & path["ask"].notna()), "trade"]
    wanted = path.drop_duplicates("trade")[["trade", "rule", "decision"]]
    wanted = wanted.assign(opened=~wanted["trade"].isin(unfilled)).reset_index(drop=True)
    path = path[~path["trade"].isin(unfilled)].sort_values(["trade", "leg", "step"]).reset_index(drop=True)
    path["spot"] = spot.reindex(path["decision"]).to_numpy()
    return path, wanted


def build(symbol: str) -> None:
    price, sources = expiry.prices(symbol), second.files(symbol)
    market = pd.DatetimeIndex(price.index)
    dates = [expiry.dates_in(p) for p in sources]
    quoted = dates[0].append(dates[1:])
    quoted = quoted[quoted.isin(market)]
    days = weekends(market, quoted)
    days = days[days >= FROM[symbol]]
    needed = days.union(market[market.get_indexer(days) + 1])
    parts = []
    for source, held in zip(sources, dates, strict=True):
        if held.isin(needed).any():
            d = third.quotes(source)
            parts.append(d[d["date"].isin(needed) & (d["dte"] <= MAX_DAYS)])
    path, wanted = follow(pd.concat(parts, ignore_index=True), price["close"], market, days)
    expiry.save(path, old.ROOT / f"weekend_{symbol}.parquet")
    expiry.save(pd.DataFrame({"session": quoted}), old.ROOT / f"weekend_{symbol}_sessions.parquet")
    counts(symbol, days, path, wanted)


def counts(symbol: str, days: pd.DatetimeIndex, path: pd.DataFrame, wanted: pd.DataFrame) -> None:
    """Trades by year, spreads and premiums at the fill. No profit."""
    fill = path[path["step"] == 0]
    fill = fill.assign(
        spread=fill["ask"] - fill["bid"], credit=-fill["side"] * (fill["ask"] + fill["bid"]) / 2
    )
    t = fill.groupby(["rule", "trade"]).agg(
        decision=("decision", "first"), spread=("spread", "sum"), credit=("credit", "sum")
    ).reset_index()  # fmt: skip
    year = t["decision"].dt.year.rename("year")
    print(f"{symbol} from {FROM[symbol]}: {len(days)} weekends")
    print(wanted.groupby("rule")["opened"].agg(["size", "sum"]).to_string())
    print(t.groupby(["rule", year])[["spread", "credit"]].agg(["size", "median"]).round(3).to_string())


def account(
    path: pd.DataFrame, rule: str, price: pd.DataFrame, bill: pd.Series, start: Any, end: Any, lag: int = 1
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """The to-expiry study's settlement plus the hedge: minus the puts' delta in shares, seen `lag` sessions
    before the fill and traded at its close. At the settlement they are netted with 100 assigned shares, and
    only the rest is traded. Column `gap`: that rest is sold at the next open instead."""
    daily, t = expiry.account(path, rule, price, bill, start, end)
    seen = path[(path["rule"] == rule) & (path["step"] == -lag)]
    assert seen["delta"].notna().all()
    shares = -(seen["side"] * seen["delta"]).groupby(seen["trade"]).sum().reindex(t.index)
    assigned = t["shares_left"].astype(float)  # only the sold put can be left over
    before, after = (pd.Series(price["close"].reindex(t[c]).to_numpy(), t.index) for c in ("entry", "exit"))
    total = [price["total"].reindex(t[c]).to_numpy() for c in ("entry", "exit")]
    known = bill.reindex(price.index, method="ffill").shift(1).bfill() / 100  # the yield of the day before
    interest = known.reindex(t["exit"]).to_numpy() * (t["exit"] - t["entry"]).dt.days / 360
    pnl = shares * before * (total[1] / total[0] - 1 - interest)
    open_cost = shares.abs() * before * expiry.SHARE_COST
    close_cost = ((assigned + shares).abs() - assigned) * after * expiry.SHARE_COST
    for x in (pnl, open_cost, close_cost):
        assert x.notna().all()
    for day, gain, cost in ((t["entry"], 0 * pnl, open_cost), (t["exit"], pnl, close_cost)):
        add = pd.DataFrame({"gain": gain, "cost": cost}).div(t["spot"], axis=0).groupby(day).sum()
        add = add.reindex(daily.index, fill_value=0.0)
        for n in range(3):
            daily[f"{n}x"] += add["gain"] - n * add["cost"]
    move = (price["open"].shift(-1) + price["dividend"].shift(-1) - price["close"]).fillna(0.0)
    gap = (assigned * (assigned + shares)) * move.reindex(t["exit"]).to_numpy()
    daily["gap"] = (gap / t["spot"]).groupby(t["exit"]).sum().reindex(daily.index, fill_value=0.0).shift(1)
    return daily.fillna({"gap": 0.0}), t.assign(
        pnl=t["pnl"] + 100 * pnl, cost=t["cost"] + 100 * (open_cost + close_cost), gap=100 * gap,
        hedge=100 * shares, entry_cost=t["entry_cost"] + 100 * open_cost,
    )  # fmt: skip


def load(symbol: str, rule: str, lag: int = 1) -> tuple[pd.DataFrame, pd.DataFrame, pd.Series]:
    path = pd.read_parquet(old.ROOT / f"weekend_{symbol}.parquet", filters=[("rule", "==", rule)])
    quoted = pd.read_parquet(old.ROOT / f"weekend_{symbol}_sessions.parquet")["session"]
    start, bill = quoted[quoted > FROM[symbol]].iloc[0], first.history()["TBILL"].dropna()
    price = expiry.prices(symbol)
    ended = path.loc[(path["step"] == 1) & (path["date"] <= quoted.iloc[-1]), "trade"]
    path = path[path["trade"].isin(ended)]
    daily, trades = account(path, rule, price, bill, start, quoted.iloc[-1], lag)
    shares = old.share_excess(symbol, pd.DatetimeIndex(daily.index))
    assert shares.notna().all()
    return daily, trades, shares


def study_rule(rule: str, run_id: str = "") -> dict[str, Any]:
    daily, trades, spy = load("SPY", rule)
    twins = {s: load(s, rule) for s in old.SYMBOLS[1:]}
    gross, one, two = (first.compare(daily[c], spy) for c in ("0x", "1x", "2x"))
    periods = {f"{a}-{b}": first.compare(daily["1x"][a:b], spy[a:b]) for a, b in PERIODS}
    others = {s: first.compare(d["1x"], own) for s, (d, _, own) in twins.items()}
    same = first.compare(load("SPY", rule, lag=0)[0]["0x"], spy)
    next_open = first.compare(daily["1x"] + daily["gap"], spy)
    net = trades["pnl"] - trades["cost"]
    now = float(old.closes("SPY")["close"].loc[: daily.index[-1]].iloc[-1])
    stats = {"trades": len(trades), "gross": trades["pnl"].mean(), "cost": trades["cost"].mean(),
             "net": net.mean(), "net_median": net.median(), "won": (net > 0).mean(), "worst": net.min(),
             "worst_now": (net / trades["spot"]).min() * now, "premium": trades["premium"].mean(),
             "assigned": trades["shares_left"].mean()}  # fmt: skip
    checks = third.judge(one, two, list(periods.values()), list(others.values()))
    rest = [checks[k] for k in ("adds_2x", "adds_every_period", "adds_twins")]
    lead = one["alpha_t"] >= LEAD_T and all(rest)
    metrics: dict[str, Any] = {
        "gross": gross, "1x": one, "2x": two, "periods": periods, "twins": others, "trade": stats,
        "lead_after_costs": lead, "gross_hedged_at_the_same_close": same,
        "shares_settled_at_the_next_open": next_open, "worst_day": daily["1x"].min(),
        "max_drawdown": old.max_drawdown(1 + daily["1x"].cumsum()), "skew": old.moments(daily["1x"])[0],
        "by_year": daily["1x"].groupby(daily.index.year).sum().to_dict(),
    }  # fmt: skip
    config = {
        "journal": "2026-12-22-weekend-spread-to-expiry", "rule": rule, "legs": LEGS[rule], "from": FROM,
        "fee_a_contract": old.FEE * 100, "share_cost": expiry.SHARE_COST,
        "min_t": [third.MIN_T, MIN_T_ADD, LEAD_T],
    }  # fmt: skip
    frame, label = daily.assign(spy=spy), rule.lower()
    first.register(
        f"options_spy_{label}", "options:eod_quotes", config, metrics, checks, frame,
        {f"options_{s.lower()}_{label}": d["1x"] for s, (d, _, _) in twins.items()}, {"trades": trades},
        frame, run_id=run_id,
    )  # fmt: skip
    return {"sharpe gross": gross["sharpe"], "1x": one["sharpe"], "2x": two["sharpe"],
            "SPY": one["spy_sharpe"], "paired t": one["paired_t"], "beta": one["beta"],
            "alpha t gross": gross["alpha_t"], "alpha t": one["alpha_t"], "alpha t 2x": two["alpha_t"],
            **{k: v["alpha_t"] for k, v in (periods | others).items()},
            "alpha t gross, same-close hedge": same["alpha_t"], "alpha t, next open": next_open["alpha_t"],
            "lead after costs": lead, **stats}  # fmt: skip


def study(which: str = "", run_id: str = "") -> None:
    rules = [r for r in LEGS if r.startswith(which)]
    if not rules or (run_id and len(rules) != 1):
        raise SystemExit("name one rule, T1 or T2")
    missing = [s for s in old.SYMBOLS if not (old.ROOT / f"weekend_{s}_sessions.parquet").exists()]
    if missing:
        raise SystemExit(f"build first: {missing}")
    rows = {rule: study_rule(rule, run_id) for rule in rules}
    for rule, row in rows.items():
        print(f"\n{rule}")
        print(pd.Series({k: round(v, 3) if isinstance(v, float) else v for k, v in row.items()}).to_string())


# ---------------------------------------------------------------- made-up data with known answers
def made_up() -> tuple[pd.DataFrame, pd.DataFrame, pd.DatetimeIndex, pd.DatetimeIndex]:
    """Black-76 chains with a spread of 2 cents and expiries on every Monday and Friday, but one Monday
    without; after the holiday Monday it is the Tuesday. One Thursday and one Friday have no quotes."""
    market = pd.bdate_range("2019-12-02", "2020-03-20")
    market = market[~market.isin(pd.to_datetime(["2019-12-25", "2020-01-01", "2020-01-20"]))]
    quoted = market[~market.isin(pd.to_datetime(["2020-02-06", "2020-02-14"]))]
    close = pd.Series(100 + 3 * np.sin(np.arange(len(market)) * 1.3), market)
    price = expiry.with_dividends(pd.DataFrame({"close": close, "total": close, "open": close.shift(1)}))
    ends = pd.date_range(market[0], market[-1])
    ends = ends[ends.day_of_week.isin([0, 4]) & ~ends.isin(pd.to_datetime(["2020-01-20", "2020-03-02"]))]
    ends = ends.append(pd.DatetimeIndex(["2020-01-21"])).sort_values()
    rows = pd.MultiIndex.from_product([quoted, ends, np.arange(80, 120.5, 0.5), ["c", "p"]], names=KEY)
    d = rows.to_frame(index=False)
    d["dte"] = (d["expiration"] - d["date"]).dt.days
    d = d[d["dte"].between(1, 8)].reset_index(drop=True)
    f, k, t = close.reindex(d["date"]).to_numpy(), d["strike"].to_numpy(), d["dte"].to_numpy() / 365
    sign, vol = np.where(d["type"] == "c", 1.0, -1.0), 0.3
    d1 = np.log(f / k) / (vol * np.sqrt(t)) + vol * np.sqrt(t) / 2
    middle = sign * (f * norm.cdf(sign * d1) - k * norm.cdf(sign * (d1 - vol * np.sqrt(t))))
    d["bid"], d["ask"], d["true"] = np.maximum(middle - 0.01, 0.0), middle + 0.01, norm.cdf(sign * d1)
    return d, price, market, quoted


def check_choice() -> None:
    d, price, market, quoted = made_up()
    spot, days = price["close"], weekends(market, quoted)
    # Thursdays; not the one without quotes, nor the one before the Friday without quotes
    missing = pd.to_datetime(["2020-02-06", "2020-02-13"])
    thursdays = market[(market.day_of_week == 3) & (market < "2020-03-19")]
    assert set(days) == set(thursdays) - set(missing)
    path, wanted = follow(d, spot, market, days)
    assert wanted["opened"].all()
    none = pd.Timestamp("2020-02-27")  # no expiry on the Monday after: no trade, not a later one
    assert none in days
    truth = d.set_index(KEY)["true"]
    for rule, legs in {T1: [(-1, 0.25), (1, 0.10)], T2: [(-1, 0.25)]}.items():
        x = path[path["rule"] == rule]
        assert set(x["decision"]) == set(days) - {none}
        for r in x[x["step"] == 0].itertuples():
            i = market.get_loc(r.decision)
            assert (r.date, r.expiration) == (market[i + 1], market[i + 2])
            c = truth.loc[(r.decision, r.expiration)].xs("p", level="type")
            c = c[c.index < spot[r.decision]]
            side, delta = legs[r.leg]
            assert (r.strike, r.side) == ((c - delta).abs().idxmin(), side)
        q = x[x["step"] <= 0].merge(d[[*KEY, "bid", "ask", "true"]], on=KEY, suffixes=("", "_raw"))
        assert len(q) == (x["step"] <= 0).sum()
        assert (q["bid"] == q["bid_raw"]).all()
        assert (q["ask"] == q["ask_raw"]).all()
        assert np.allclose(q["delta"], -q["true"], atol=0.01)
    held = path[path["decision"] == "2020-01-16"].groupby("step")["date"].first()
    assert held[1] == pd.Timestamp("2020-01-21")  # over the long weekend to the Tuesday

    # nothing chosen or filled up to a date depends on what comes after it
    cut, rng = pd.Timestamp("2020-02-20"), np.random.default_rng(1)
    after, noise, other = d["date"] > cut, d.copy(), spot.copy()
    noise.loc[after, "bid"] = rng.uniform(0.1, 5, after.sum())
    noise.loc[after, "ask"] = noise.loc[after, "bid"] + 0.5
    other[other.index > cut] *= rng.uniform(0.5, 1.5, (other.index > cut).sum())
    again, _ = follow(noise, other, market, days)
    chosen = ["trade", "leg", "strike", "expiration", "delta", "bid", "ask"]
    early = [x[(x["decision"] <= cut) & (x["step"] == -1)] for x in (path, again)]
    a, b = (x[chosen].reset_index(drop=True) for x in early)
    pd.testing.assert_frame_equal(a, b)
    assert "2020-02-20" in set(path["decision"].dt.strftime("%Y-%m-%d"))

    # the bought put without a bid at the fill: no spread, but the single put is sold
    r = path[(path["rule"] == T1) & (path["leg"] == 1) & (path["step"] == 0)].iloc[3]
    at = np.logical_and.reduce([d[c] == r[c] for c in KEY])
    _, w = follow(d.assign(bid=d["bid"].where(~at, 0.0)), spot, market, days)
    assert w.loc[~w["opened"], "trade"].tolist() == [r["trade"]]


def by_hand(
    rule: str, end: float, next_open: float, dividend: float = 0.0, rate: float = 0.0, lag: int = 1
) -> tuple[pd.DataFrame, pd.Series]:
    """Decided on a Thursday, filled on Friday at 100, settled on Monday at `end`. Net delta seen 0.20 on
    Thursday and 0.30 on Friday. Sold: put 98 at 1.00 (1.10 asked); bought: put 95 at 0.30 (0.20 bid)."""
    days = pd.bdate_range("2020-01-09", periods=4)
    price = pd.DataFrame({
        "close": [101.0, 100.0, end, end], "total": [101.0, 100.0, end + dividend, end + dividend],
        "open": [101.0, 101.0, 100.0, next_open], "dividend": 0.0}, days)  # fmt: skip
    legs = [(-1, 98.0, 1.0, 1.1, (-0.25, -0.35)), (1, 95.0, 0.2, 0.3, (-0.05, -0.05))]
    path = pd.DataFrame([
        {"rule": rule, "trade": "x", "decision": days[0], "leg": i, "step": s, "date": days[s + 1],
         "type": "p", "side": side, "strike": k, "life": 1, "spot": 100.0, "bid": bid, "ask": ask,
         "delta": delta[min(s + 1, 1)]}
        for i, (side, k, bid, ask, delta) in enumerate(legs[: len(LEGS[rule])]) for s in (-1, 0, 1)
    ])  # fmt: skip
    daily, t = account(path, rule, price, pd.Series(rate, days), days[1], days[-1], lag)
    return daily, t.iloc[0]


def check_profit() -> None:
    # T1 is short 0.20 shares from 100 on; the credit at the middle is 0.80
    entry = 0.05 + 0.05 + 2 * 0.0007 + 0.20 * 100e-4
    cases = {  # end: value of the puts at the settlement, shares then traded, legs in the money
        99.0: (0.0, 0.20, 0), 98.0: (0.0, 0.20, 0),
        96.0: (-2.0, 0.80, 1),  # 100 shares assigned, 20 owed: 80 are sold
        90.0: (-3.0, 0.20, 2),  # both in the money: the width is lost, only the hedge is closed
    }  # fmt: skip
    for end, (puts, traded, inside) in cases.items():
        daily, t = by_hand(T1, end, next_open=end - 1)
        pnl, cost = 0.80 + puts + 0.20 * (100 - end), entry + inside * 0.0007 + traded * end * 1e-4
        assert np.isclose(t["pnl"], 100 * pnl), end
        assert np.isclose(t["cost"], 100 * cost), end
        assert np.isclose(t["entry_cost"], 100 * entry)
        assert np.isclose(t["hedge"], -20)
        assert np.allclose(daily["0x"] * 100, [0, pnl, 0])
        assert np.allclose(daily["1x"] * 100, [-entry, pnl - (cost - entry), 0])
        assert np.isclose(daily["2x"].sum() * 100, pnl - 2 * cost)
        # what is left of the assigned shares is sold a dollar lower at the next open
        assert np.isclose(t["gap"], -80 if inside == 1 else 0)
        assert np.allclose(daily["gap"] * 100, [0, 0, -0.80 if inside == 1 else 0])
    # T2: short 0.25 shares, one crossing; below the bought strike it keeps losing
    _, t = by_hand(T2, 90.0, 90.0)
    assert np.isclose(t["pnl"], 100 * (1.05 - 8 + 0.25 * 10))
    assert np.isclose(t["cost"], 100 * (0.05 + 2 * 0.0007 + 0.25 * 100e-4 + 0.75 * 90e-4))
    # a dividend on Monday is owed on the short shares; three days of 3.6% on the credit and on the sale
    _, t = by_hand(T1, 99.0, 99.0, dividend=0.5)
    assert np.isclose(t["pnl"], 100 * (0.80 + 0.20 * 0.5))
    _, t = by_hand(T1, 99.0, 99.0, rate=3.6)
    assert np.isclose(t["pnl"], 100 * (0.80 + 0.20 + 3e-4 * (0.80 + 20)))
    # the diagnostic uses Friday's delta
    assert np.isclose(by_hand(T1, 99.0, 99.0, lag=0)[1]["hedge"], -30)


def check_commands() -> None:
    """`build` and `study` on made-up files in a temporary folder; the registry is replaced by a list."""
    d, price, market, quoted = made_up()
    history, logged = pd.DataFrame({"TBILL": 3.6}, market), []
    half = [("2019-12-01", "2020-01-20"), ("2020-01-21", "2020-12-31")]
    with (
        TemporaryDirectory() as folder, redirect_stdout(io.StringIO()), np.errstate(all="ignore"),
        patch.object(old, "ROOT", Path(folder)), patch.object(old, "closes", lambda _: price),
        patch.object(expiry, "prices", lambda _: price), patch.object(first, "history", lambda: history),
        patch.object(first, "register", lambda *a, run_id: logged.append((*a, run_id))),
        patch.dict(globals(), {"PERIODS": half, "FROM": dict.fromkeys(old.SYMBOLS, "2019-12-12")}),
    ):  # fmt: skip
        raw = d.drop(columns=["dte", "true"]).assign(type=d["type"].map({"c": "call", "p": "put"}))
        for c in ("date", "expiration"):
            raw[c] = raw[c].dt.strftime("%Y-%m-%d")
        for symbol in old.SYMBOLS:
            where = Path(folder) / "eod_public" / "repo" / symbol.lower()
            where.mkdir(parents=True)
            for year, x in raw.groupby(raw["date"].str[:4]):
                x.to_parquet(where / f"options_{year}.parquet")
            build(symbol)
        days = weekends(market, quoted)
        path, _ = follow(d, price["close"], market, days[days >= "2019-12-12"])
        pd.testing.assert_frame_equal(pd.read_parquet(Path(folder) / "weekend_SPY.parquet"), path)
        study()
        study("T2", "earlier-run")
        daily, trades, _ = load("SPY", T1)
        assert daily.index[0] == pd.Timestamp("2019-12-13")
        assert len(trades) == path.loc[path["rule"] == T1, "trade"].nunique() > 8
        each = (trades["pnl"] - trades["cost"]) / 100 / trades["spot"]
        assert np.isclose(daily["1x"].sum(), each.sum())
    assert [x[0][12:14] for x in logged] == ["t1", "t2", "t2"]
    assert [x[-1] for x in logged] == ["", "", "earlier-run"]
    assert all(len(x[6]) == 2 and not x[5].isna().any().any() for x in logged)
    good = {"sharpe": 1.0, "spy_sharpe": 0.5, "paired_t": 2.1, "alpha_t": 3.08, "alpha_bps": 1.0}
    assert MIN_T_ADD == 3.09
    assert not third.judge(good, good, [good], [good])["adds_t"]


def check() -> None:
    check_profit()
    check_choice()
    check_commands()
    print("ok")


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "check":
        check()
    elif command == "build" and len(sys.argv) == 3 and sys.argv[2] in old.SYMBOLS:
        build(sys.argv[2])
    elif command == "study":
        study(*sys.argv[2:4])
    else:
        raise SystemExit(__doc__)
