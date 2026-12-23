"""Three option rules on the difference between expiries, journal 2026-12-22-options-term-structure.

Run with the main checkout as the working directory:

    python <this script> check                # made-up quotes with known answers; no real data
    python <this script> count                # trades, coverage, costs, power; no profit, writes nothing
    python <this script> study                # registered: all rules, three funds. NOT RUN, see the journal
    python <this script> study D1 [run id]    # one rule; the run id completes an interrupted run

Reuses the functions of the third batch (loader, positions, hedge, costs, registration). `study` first writes
data/options/term_<symbol>_<year>.parquet. The rules are the constants below, part of the pre-registration.
"""

import importlib.util
import io
import math
import sys
from collections.abc import Iterator
from contextlib import redirect_stdout
from datetime import date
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

D1, D2, D3 = "D1_reverse_calendar", "D2_fortnight_calendar", "D3_fear_diagonal"
RULES = [D1, D2, D3]
HOLD = 5  # sessions from the fill to the exit
FORTNIGHT, MONTH = (14, 13, 24), (30, 25, 45)  # D2: target, lowest and highest days to expiry
NEAR, MIDDLE, FAR = old.NEAR, (60, 46, 75), old.FAR  # D1 and D3
SOLD_DELTA, BOUGHT_DELTA = 0.25, 0.10  # D3
FROM = {D1: "2008-01-01", D2: "2013-01-01", D3: "2008-01-01"}  # first decision; D2 needs weekly expiries
HALVES = [("2013", "2019"), ("2020", "2025")]
PERIODS = {D1: old.PERIODS, D2: HALVES, D3: old.PERIODS}
OPTION_RULES = 26 + len(RULES)  # 2 + 7 + 5 + 4 + 5 + 2 + 1 earlier ones and these
MIN_T_ADD, LEAD_T = round(float(norm.ppf(1 - 0.05 / OPTION_RULES / 2)), 2), 2.0
KEY = old.KEY

# power: only numbers published in the earlier journals, no return is read
P5 = {
    "trades": 2978,
    "gross": 0.94,
    "cost": 37.28,
    "t": (-0.15, -12.95),
}  # straddle calendar: t before and after costs
P2 = {"trades": 3537, "cost": 6.78, "t": (2.44, -0.72)}  # put spread, curve up
O1 = {"trades": 785, "cost": 13.23, "t": (-0.36, -1.81)}  # the same put spread, curve down
P1_PREMIUM = 4.0  # dollars a trade before costs, all years; the best a put spread did
MISPRICED = 1.0  # volatility points by which the front is assumed wrong over its whole life
POWER = 0.80

# the third batch's functions read these
third.HEDGED = {D1, D2}
third.LEGS = dict.fromkeys(RULES, 2)
third.HOLD = dict.fromkeys(RULES, HOLD)
third.MAX_DAYS = FAR[2]
third.MIN_T_ADD = MIN_T_ADD


# ---------------------------------------------------------------- choosing the contracts
def common_strike(d: pd.DataFrame, front: pd.Series, back: pd.Series, spot: pd.Series) -> pd.Series:
    """By date, the strike nearest the share price whose put has a bid in both expiries."""
    puts = d[(d["type"] == "p") & (d["bid"] > 0)]
    x, y = (puts[puts["expiration"].to_numpy() == e.reindex(puts["date"]).to_numpy()] for e in (front, back))
    both = x[["date", "strike"]].merge(y[["date", "strike"]], on=["date", "strike"])
    both["gap"] = (both["strike"] - spot.reindex(both["date"]).to_numpy()).abs()
    return both.sort_values(["date", "gap", "strike"]).groupby("date")["strike"].first()


def select(
    d: pd.DataFrame, spot: pd.Series, _market: pd.DatetimeIndex, _weekends: pd.DatetimeIndex
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """One row a leg for every rule and decision date, from that date's quotes alone; side +1 is bought.
    Also each date's at-the-money volatilities."""
    windows = {"two": FORTNIGHT, "month": MONTH, "near": NEAR, "middle": MIDDLE, "far": FAR}
    atm = {n: old.at_the_money(d, old.nearest_expiry(d, w), spot) for n, w in windows.items()}
    vol = pd.concat({n: a["vol"] for n, a in atm.items()}, axis=1, sort=True)
    ends = {n: a["expiration"] for n, a in atm.items()}
    down, up = vol["near"] > vol["far"], vol["two"] < vol["month"]  # a missing expiry: neither
    same = common_strike(d, ends["near"], ends["far"], spot)
    short = common_strike(d, ends["two"], ends["month"], spot)
    x, y = (second.out_of_the_money(d, atm[n]) for n in ("middle", "near"))
    sold, bought = second.closest(x, "p", SOLD_DELTA), second.closest(y, "p", BOUGHT_DELTA)
    plan: dict[str, tuple[pd.Series, list[tuple[int, str, pd.Series]]]] = {
        D1: (down, [(1, "near", same), (-1, "far", same)]),
        D2: (up, [(-1, "two", short), (1, "month", short)]),
        D3: (down, [(-1, "middle", sold["strike"]), (1, "near", bought["strike"])]),
    }
    out = []
    for rule, (when, legs) in plan.items():
        strikes = pd.concat([k for *_, k in legs], axis=1, sort=True).dropna()
        dates = strikes.index[
            when.reindex(strikes.index, fill_value=False).to_numpy(dtype=bool) & (strikes.index >= FROM[rule])
        ]
        for n, (side, name, _) in enumerate(legs):
            out.append(pd.DataFrame({
                "decision": dates, "rule": rule, "leg": n, "type": "p", "side": side,
                "strike": strikes.loc[dates].iloc[:, n].to_numpy(),
                "expiration": ends[name].reindex(dates).to_numpy(), "life": HOLD,
            }))  # fmt: skip
    return pd.concat(out, ignore_index=True), vol


third.select = select  # `third.follow` calls it


# ---------------------------------------------------------------- real files
def cutoff() -> pd.Timestamp:
    months = first.load_system_config().evaluator.research_cutoff_months
    return pd.Timestamp(first.research_cutoff(date.today(), months))


def sessions(symbol: str) -> tuple[list[Path], list[pd.DatetimeIndex], pd.DatetimeIndex]:
    """The year files, the dates in each, and all sessions with quotes and a price up to the cutoff."""
    market, last = pd.DatetimeIndex(expiry.prices(symbol).index), cutoff()
    sources = [p for p in second.files(symbol) if int(p.stem[-4:]) <= last.year]
    dates = []
    for p in sources:
        x = expiry.dates_in(p)
        dates.append(x[x.isin(market) & (x <= last)])
    return sources, dates, dates[0].append(dates[1:])


def years(symbol: str, done: set[str]) -> Iterator[tuple[str, pd.DataFrame, pd.DataFrame, pd.DataFrame]]:
    """A year of decisions at a time: positions, volatilities, and by position whether it was opened."""
    sources, dates, quoted = sessions(symbol)
    price = expiry.prices(symbol)
    for i, source in enumerate(sources):
        if source.stem[-4:] in done or not len(dates[i]):
            continue
        parts = [third.quotes(source, str(dates[i][-1].date()))]
        if i + 1 < len(sources) and len(dates[i + 1]):
            parts.append(third.quotes(sources[i + 1], str(dates[i + 1][: third.TAIL][-1].date())))
        d = pd.concat(parts, ignore_index=True)
        d = d[d["date"].isin(quoted)]
        path, vol, wanted = third.follow(
            d, price["close"], pd.DatetimeIndex(price.index), quoted, dates[i]
        )  # fmt: skip
        del parts, d
        yield source.stem[-4:], path, vol, wanted


# ---------------------------------------------------------------- costs and power, without any profit
def costs(path: pd.DataFrame) -> pd.DataFrame:
    """By trade, dollars a contract at 1x: option spreads and fees in and out, and an estimate of the share
    trades at the decision's share price. The front leg's vega is a dollar amount for one volatility point."""
    ends = path[path["step"].isin([0, HOLD])]
    options = ((ends["ask"] - ends["bid"]) / 2 + old.FEE).groupby(ends["trade"]).sum() * 100
    hedged = path[path["rule"].isin(third.HEDGED) & (path["step"] < HOLD)]
    net = (hedged["side"] * hedged["delta"]).groupby([hedged["trade"], hedged["step"]]).sum().unstack()
    held = net.reindex(columns=range(-1, HOLD)).to_numpy()[:, :-1]  # traded a session after it was seen
    edge = np.zeros((len(net), 1))
    shares = pd.Series(np.abs(np.diff(np.hstack([edge, held, edge]), axis=1)).sum(axis=1), net.index)
    t = path.drop_duplicates("trade").set_index("trade")[["rule", "decision", "spot"]]
    front = path[path["step"] == 0].groupby("trade")["expiration"].min()
    left = (front - t["decision"]).dt.days / 365
    hedge = shares.reindex(t.index).fillna(0.0) * t["spot"] * 100 * third.SHARE_COST
    return t.assign(
        options=options, hedge=hedge, cost=options + hedge, vega=t["spot"] * np.sqrt(left) * norm.pdf(0),
        held=HOLD / (left * 252), missing=ends[ends["step"] == HOLD].groupby("trade")["missing"].max(),
    )  # fmt: skip


def noise(study: dict[str, Any], hold: int = HOLD) -> float:
    """Standard deviation of one trade in dollars, from a published average cost and the t values before and
    after it: costs hardly vary, so their difference is the cost in standard errors. Overlapping trades count
    as one independent trade a holding time."""
    before, after = study["t"]
    error = study["cost"] / (before - after)
    return float(error * math.sqrt(study["trades"] / hold))


def smallest_edge(sd: float, trades: float, bar: float) -> float:
    """Average gain a trade after costs that reaches `bar` with a chance of POWER."""
    return float((bar + norm.ppf(POWER)) * sd / math.sqrt(trades / HOLD))


def gamma_gap(front: float, back: float) -> float:
    """Daily gamma profit of a calendar per front vega and volatility point, by lives in sessions."""
    return 1 / (2 * front) - math.sqrt(back / front) / (2 * back)


def points_of_p5(vega: float) -> tuple[float, float]:
    """By how many points the front was dearer than the back in P5, and that plus two standard errors: half
    the straddle calendar's profit over what a point earns in five of 21 sessions."""
    before, after = P5["t"]
    error, point = P5["cost"] / (before - after), 2 * vega * HOLD / 21
    return P5["gross"] / point, (P5["gross"] + 2 * error) / point


def deviations(vega_p5: float, vega_d2: float) -> dict[str, float]:
    """Assumed standard deviation of a trade. D1: half a straddle calendar, times the extra noise of the same
    put spread on days with the curve down. D2: half a straddle calendar at its own vega and shorter front.
    D3: the put spread with the curve down."""
    one_type = noise(P5) / 2
    shorter = gamma_gap(10, 21) / gamma_gap(21, 63)
    return {D1: one_type * noise(O1) / noise(P2), D2: one_type * shorter * vega_d2 / vega_p5, D3: noise(O1)}


def count() -> None:
    """Trades, coverage, costs and power. No profit is computed and nothing is written."""
    calm: list[pd.Series] = []
    for symbol in old.SYMBOLS:
        parts, asked, judged = [], [], dict.fromkeys(RULES, 0)
        for _, path, vol, wanted in years(symbol, set()):
            parts.append(costs(path))
            asked.append(wanted)
            for rule, pair in {D1: ["near", "far"], D2: ["two", "month"], D3: ["near", "far"]}.items():
                judged[rule] += int(vol.loc[vol.index >= FROM[rule], pair].notna().all(axis=1).sum())
            if symbol == "SPY":
                up = vol.index[vol["near"] < vol["far"]]
                calm.append(expiry.prices(symbol)["close"].reindex(up) * norm.pdf(0) * math.sqrt(30 / 365))
        quoted = sessions(symbol)[2]
        open_days = {rule: int((quoted >= FROM[rule]).sum()) for rule in RULES}
        t, w = pd.concat(parts), pd.concat(asked)
        year = t["decision"].dt.year
        print(f"\n{symbol}: opened trades by decision year")
        print(t.groupby(["rule", year]).size().unstack(fill_value=0).to_string())
        g = t.groupby("rule")
        table = pd.DataFrame({
            "wanted": w.groupby("rule").size(), "opened": g.size(), "missing exits": g["missing"].mean(),
            "options": g["options"].median(), "hedge": g["hedge"].median(),
            "cost, median": g["cost"].median(),
            "cost, mean": g["cost"].mean(),
            "p90": g["cost"].quantile(0.9),
            "vega": g["vega"].mean(),
        })  # fmt: skip
        since = t[year >= 2020].groupby("rule")["cost"]
        table["cost since 2020, median"], table["mean"] = since.median(), since.mean()
        table["sessions judged"] = pd.Series(judged) / pd.Series(open_days)
        print(table.round(3).T.to_string())
        print(t.groupby(["rule", year])["cost"].median().unstack().round(1).to_string())
        if symbol == "SPY":
            spy = t
    power(spy, float(pd.concat(calm).mean()))


def power(t: pd.DataFrame, vega_p5: float) -> None:
    g = t.groupby("rule")
    sd = deviations(vega_p5, float(g["vega"].mean()[D2]))
    gain = g.apply(lambda x: float((x["vega"] * x["held"]).mean()) * MISPRICED)  # what one point is worth
    rows = {}
    for rule in RULES:
        n, cost = int(g.size()[rule]), float(g["cost"].mean()[rule])
        plausible = P1_PREMIUM if rule == D3 else float(gain[rule])
        net, lead = (smallest_edge(sd[rule], n, bar) for bar in (MIN_T_ADD, LEAD_T))
        chance = norm.cdf((plausible - cost) / (sd[rule] / math.sqrt(n / HOLD)) - MIN_T_ADD)
        free = norm.cdf(plausible / (sd[rule] / math.sqrt(n / HOLD)) - MIN_T_ADD)
        rows[rule] = {
            "trades": n, "assumed deviation": sd[rule], "cost, mean": cost, "smallest edge after costs": net,
            "the same before costs": net + cost, "the same for a lead": lead,
            "plausible before costs": plausible,
            "plausible after 1x": plausible - cost, "after 2x": plausible - 2 * cost,
            "points to pay 1x": cost / gain[rule], "chance to reach the bar": chance, "without costs": free,
        }  # fmt: skip
    middle, most = points_of_p5(vega_p5)
    print(f"\nP5: the front was dearer by {middle:.2f} points, at most {most:.2f}; so D2 earns "
          f"${middle * gain[D2]:.2f}, at most ${most * gain[D2]:.2f} a trade before costs")  # fmt: skip
    print(f"Power on SPY, dollars a trade; bar {MIN_T_ADD}, chance {POWER:.0%}")
    print(pd.DataFrame(rows).round(3).to_string())


# ---------------------------------------------------------------- the registered study
def build(symbol: str) -> None:
    done = {p.stem[-4:] for p in old.ROOT.glob(f"term_{symbol}_*.parquet")}
    for year, path, _, _ in years(symbol, done):
        expiry.save(path, old.ROOT / f"term_{symbol}_{year}.parquet")


def load(symbol: str, rule: str, lag: int = 1) -> tuple[pd.DataFrame, pd.DataFrame, pd.Series]:
    """Daily excess returns on HOLD x the shares' value (0x, 1x, 2x costs), trades, and the shares' excess
    return on the same sessions. Sessions without a position count as zero."""
    where = [("rule", "==", rule)]
    files = sorted(old.ROOT.glob(f"term_{symbol}_*.parquet"))
    path = pd.concat([pd.read_parquet(p, filters=where) for p in files], ignore_index=True)
    quoted = sessions(symbol)[2]
    start = quoted[quoted > quoted[quoted >= FROM[rule]][0]][0]  # the first possible fill
    bill = first.history()["TBILL"].dropna()
    sides = pd.Series(1, path["trade"].unique())
    daily, trades = third.account(path, sides, expiry.prices(symbol), bill, start, quoted[-1], lag)
    shares = old.share_excess(symbol, pd.DatetimeIndex(daily.index))
    assert shares.notna().all()
    return daily, trades, shares


def study_rule(rule: str, run_id: str = "") -> dict[str, Any]:
    daily, trades, spy = load("SPY", rule)
    twins = {s: load(s, rule) for s in old.SYMBOLS[1:]}
    gross, one, two = (first.compare(daily[c], spy) for c in ("0x", "1x", "2x"))
    periods = {f"{a}-{b}": first.compare(daily["1x"][a:b], spy[a:b]) for a, b in PERIODS[rule]}
    others = {s: first.compare(d["1x"], own) for s, (d, _, own) in twins.items()}
    net = trades["pnl"] - trades["cost"]
    now = float(old.closes("SPY")["close"].loc[: daily.index[-1]].iloc[-1])
    scaled = (net / trades["spot"] * now).sort_values()
    stats = {"trades": len(trades), "gross": trades["pnl"].mean(), "cost": trades["cost"].mean(),
             "net": net.mean(), "net_median": net.median(), "won": (net > 0).mean(), "worst": net.min(),
             "worst_now": scaled.iloc[0], "worst_twentieth_now": scaled.head(max(1, len(net) // 20)).mean(),
             "premium": trades["premium"].mean()}  # fmt: skip
    checks = third.judge(one, two, list(periods.values()), list(others.values()))
    lead = one["alpha_t"] >= LEAD_T and all(checks[k] for k in ("adds_2x", "adds_every_period", "adds_twins"))
    near_by = pd.concat([spy, spy.shift(1), spy.shift(-1)], axis=1).dropna()
    m = np.column_stack([np.ones(len(near_by)), near_by.to_numpy()])
    three = float(first.newey_west(daily["0x"].reindex(near_by.index).to_numpy(), m)[0])
    metrics: dict[str, Any] = {
        "gross": gross, "1x": one, "2x": two, "periods": periods, "twins": others, "trade": stats,
        "lead_after_costs": lead, "gross_alpha_t_three_days": three, "worst_day": daily["1x"].min(),
        "max_drawdown": old.max_drawdown(1 + daily["1x"].cumsum()), "skew": old.moments(daily["1x"])[0],
        "by_year": daily["1x"].groupby(daily.index.year).sum().to_dict(),
    }  # fmt: skip
    row = {"sharpe gross": gross["sharpe"], "1x": one["sharpe"], "2x": two["sharpe"],
           "SPY": one["spy_sharpe"], "paired t": one["paired_t"], "beta": one["beta"],
           "alpha t gross": gross["alpha_t"],
           "alpha t": one["alpha_t"], "alpha t 2x": two["alpha_t"],
           **{k: v["alpha_t"] for k, v in (periods | others).items()}, "alpha t gross, 3 days": three,
           "lead after costs": lead, **stats}  # fmt: skip
    if rule in third.HEDGED:  # a diagnostic, not a way to pass
        same = first.compare(load("SPY", rule, lag=0)[0]["0x"], spy)
        metrics["gross_hedged_at_the_same_close"] = same
        row["alpha t gross, same-close hedge"] = same["alpha_t"]
    config = {
        "journal": "2026-12-22-options-term-structure", "rule": rule, "hold": HOLD, "from": FROM[rule],
        "windows": {"two": FORTNIGHT, "month": MONTH, "near": NEAR, "middle": MIDDLE, "far": FAR},
        "deltas": [SOLD_DELTA, BOUGHT_DELTA], "fee_a_contract": old.FEE * 100, "share_cost": third.SHARE_COST,
        "min_t": [third.MIN_T, MIN_T_ADD, LEAD_T],
    }  # fmt: skip
    frame, label = daily.assign(spy=spy), rule.lower()
    first.register(
        f"options_spy_{label}", "options:eod_quotes", config, metrics, checks, frame,
        {f"options_{s.lower()}_{label}": d["1x"] for s, (d, _, _) in twins.items()}, {"trades": trades},
        frame, run_id=run_id,
    )  # fmt: skip
    return row


def study(which: str = "", run_id: str = "") -> None:
    rules = [r for r in RULES if r.startswith(which)]
    if not rules or (run_id and len(rules) != 1):
        raise SystemExit("name one rule, D1 to D3")
    for symbol in old.SYMBOLS:
        build(symbol)
    rows = {rule: study_rule(rule, run_id) for rule in rules}
    for rule, row in rows.items():
        print(f"\n{rule}")
        print(pd.Series({k: round(v, 3) if isinstance(v, float) else v for k, v in row.items()}).to_string())


# ---------------------------------------------------------------- made-up data with known answers
MadeUp = tuple[pd.DataFrame, pd.DataFrame, pd.DatetimeIndex, pd.DatetimeIndex, pd.Series]


def made_up() -> MadeUp:
    """Black-76 chains over New Year, a spread of 2 cents, Friday expiries, strikes a dollar apart, but five
    apart beyond 60 days. The curve's slope (last item) changes sign every few weeks. Christmas and a
    Monday are holidays and one Friday has no quotes."""
    days = pd.bdate_range("2019-09-02", "2020-03-20")
    market = days[~days.isin(pd.to_datetime(["2019-12-25", "2020-01-20"]))]
    close = pd.Series(100 + 4 * np.sin(np.arange(len(market)) * 0.7), market)
    price = expiry.with_dividends(pd.DataFrame({"close": close, "total": close, "open": close}))
    quoted = market[(market >= "2019-10-15") & (market != "2019-11-22")]
    slope = pd.Series(0.05 * np.sin(np.arange(len(quoted)) / 5 + 0.3), quoted)
    fridays = pd.date_range(quoted[0], quoted[-1] + pd.Timedelta(days=130), freq="W-FRI")
    rows = pd.MultiIndex.from_product([quoted, fridays, np.arange(80.0, 121.0), ["c", "p"]], names=KEY)
    d = rows.to_frame(index=False)
    d["dte"] = (d["expiration"] - d["date"]).dt.days
    d = d[d["dte"].between(1, 130) & ((d["dte"] <= 60) | (d["strike"] % 5 == 0))].reset_index(drop=True)
    f, k, t = close.reindex(d["date"]).to_numpy(), d["strike"].to_numpy(), d["dte"].to_numpy() / 365
    vol = 0.25 + slope.reindex(d["date"]).to_numpy() * np.log(d["dte"] / 40).to_numpy()
    sign = np.where(d["type"] == "c", 1.0, -1.0)
    d1 = np.log(f / k) / (vol * np.sqrt(t)) + vol * np.sqrt(t) / 2
    middle = sign * (f * norm.cdf(sign * d1) - k * norm.cdf(sign * (d1 - vol * np.sqrt(t))))
    d["bid"], d["ask"], d["true"] = np.maximum(middle - 0.01, 0.0), middle + 0.01, norm.cdf(sign * d1)
    return d, price, market, quoted, slope


def nearest(ends: pd.Series, window: tuple[int, int, int]) -> pd.Timestamp:
    """The slow way: `ends` is days to expiry by expiry."""
    target, low, high = window
    fits = [(abs(n - target), n, e) for e, n in ends.items() if low <= n <= high]
    return min(fits)[2]


def check_choice() -> None:  # noqa: PLR0915
    d, price, market, quoted, slope = made_up()
    spot = price["close"]
    with patch.dict(FROM, {D2: "2019-11-11"}):
        path, _, wanted = third.follow(d, spot, market, quoted, quoted)
    assert wanted["opened"].all()
    assert (path[path["rule"] == D2]["decision"].min() - pd.Timestamp("2019-11-11")).days == 0 or (
        slope["2019-11-11"] <= 0
    )
    firm = slope[slope.abs() > 0.01]  # the straddle's approximation can't flip these
    enough = quoted[:-6]  # a fill and five sessions
    expected = {D1: firm.index[firm < 0], D2: firm.index[firm > 0], D3: firm.index[firm < 0]}
    windows = {D1: (NEAR, FAR), D2: (FORTNIGHT, MONTH), D3: (MIDDLE, NEAR)}
    sides = {D1: (1, -1), D2: (-1, 1), D3: (-1, 1)}
    for rule in RULES:
        x = path[path["rule"] == rule]
        want = expected[rule][expected[rule].isin(enough)]
        if rule == D2:
            want = want[want >= "2019-11-11"]
        assert set(want) <= set(x["decision"]), rule
        assert not set(x["decision"]) & set(firm.index) - set(want), rule
        legs = x[x["step"] == 0]
        for day in want[::4]:
            today = d[(d["date"] == day) & (d["type"] == "p") & (d["bid"] > 0)]
            ends = today.drop_duplicates("expiration").set_index("expiration")["dte"]
            pair = [nearest(ends, w) for w in windows[rule]]
            ks = [today[today["expiration"] == e].set_index("strike")["true"].abs() for e in pair]
            if rule == D3:
                ks = [k[k.index < spot[day]] for k in ks]
                strikes = [(ks[0] - 0.25).abs().idxmin(), (ks[1] - 0.10).abs().idxmin()]
            else:
                shared = sorted(set(ks[0].index) & set(ks[1].index))
                strikes = [min(shared, key=lambda k, day=day: (abs(k - spot[day]), k))] * 2
            got = legs[legs["decision"] == day].sort_values("leg")
            assert got["expiration"].tolist() == pair, (rule, day)
            assert got["strike"].tolist() == strikes, (rule, day)
            assert tuple(got["side"]) == sides[rule]
            assert (got["date"] == quoted[quoted.get_loc(day) + 1]).all()  # filled a session later
    last = path.groupby("trade")[["date", "decision", "expiration"]].agg(
        {"date": "max", "decision": "first", "expiration": "min"}
    )
    places = quoted.get_indexer(last["date"]) - quoted.get_indexer(last["decision"])
    assert (places == 1 + HOLD).all()
    assert (last["date"] < last["expiration"]).all()
    # the hedge's deltas are the ones the chains were priced with
    x = path[path["rule"].isin([D1, D2])].merge(d[[*KEY, "true"]], on=KEY)
    assert np.allclose(x["delta"], -x["true"], atol=0.02)

    # the strike needs a bid on the put in both expiries: without one the next is taken
    r = path[(path["rule"] == D1) & (path["leg"] == 1) & (path["step"] == -1)].iloc[0]
    at = np.logical_and.reduce([d[c] == r[c] for c in KEY])
    p, _, _ = third.follow(d.assign(bid=d["bid"].where(~at, 0.0)), spot, market, quoted, quoted)
    p = p[(p["trade"] == r["trade"]) & (p["step"] == 0)]
    assert p["strike"].nunique() == 1
    assert abs(p["strike"].iloc[0] - r["strike"]) == 5

    # a leg without a bid at the fill: no trade; without a quote later: the last one is kept
    r = path[(path["rule"] == D1) & (path["leg"] == 1) & (path["step"] == 0)].iloc[2]
    at = np.logical_and.reduce([d[c] == r[c] for c in KEY])
    _, _, w = third.follow(d.assign(bid=d["bid"].where(~at, 0.0)), spot, market, quoted, quoted)
    assert r["trade"] in set(w.loc[~w["opened"], "trade"])
    r = path[(path["trade"] == r["trade"]) & (path["leg"] == 1) & (path["step"] == 3)].iloc[0]
    at = np.logical_and.reduce([d[c] == r[c] for c in KEY])
    p, _, _ = third.follow(d[~at], spot, market, quoted, quoted)
    p = p[(p["trade"] == r["trade"]) & (p["leg"] == 1)].set_index("step")
    assert p.loc[3, "missing"]
    assert p.loc[3, "ask"] == p.loc[2, "ask"]


def check_no_lookahead() -> None:
    """All quotes and prices after a day replaced: no position, mark or profit up to that day changes."""
    d, price, market, quoted, _ = made_up()
    rng = np.random.default_rng(1)
    seen = set()
    for cut in pd.to_datetime(["2019-11-20", "2019-12-19", "2020-01-14", "2020-02-12"]):
        after, noisy, other = d["date"] > cut, d.copy(), price.copy()
        noisy.loc[after, "bid"] = rng.uniform(0.1, 5, after.sum())
        noisy.loc[after, "ask"] = noisy.loc[after, "bid"] + 0.5
        later = other.index > cut
        wild = 1 + 0.2 * rng.uniform(-1, 1, later.sum())
        for c in ("close", "total", "open"):
            other.loc[later, c] *= wild
        paths, days = [], []
        for x, p in ((d, price), (noisy, other)):
            path, _, _ = third.follow(x, p["close"], market, quoted, quoted)
            early = path[path["date"] <= cut].drop(columns="life").reset_index(drop=True)
            paths.append(early)
            free = pd.Series(3.6, p.index)
            for rule in RULES:
                y = path[path["rule"] == rule]
                daily, _ = third.account(
                    y, pd.Series(1, y["trade"].unique()), p, free, quoted[1], quoted[-1]
                )  # fmt: skip
                days.append(daily[daily.index <= cut])
        pd.testing.assert_frame_equal(paths[0], paths[1])
        for a, b in zip(days[:3], days[3:], strict=True):
            pd.testing.assert_frame_equal(a, b)
            assert (a["0x"] != 0).any() or len(a) < 40
        seen |= set(paths[0].loc[paths[0]["decision"] == cut, "rule"])  # decided on the very last day
    assert seen == set(RULES)


def by_hand(
    rule: str, front: list[tuple[float, float]], back: list[tuple[float, float]], net_delta: list[float]
) -> tuple[pd.DataFrame, pd.DatetimeIndex]:
    """One trade decided on a Monday; quotes and net delta from the decision on, bid and ask."""
    days, sides = pd.bdate_range("2020-01-06", periods=7), {D1: (1, -1), D2: (-1, 1), D3: (1, -1)}[rule]
    rows = [
        {"rule": rule, "trade": "x", "decision": days[0], "leg": i, "step": n - 1, "date": days[n],
         "expiration": days[0] + pd.Timedelta(days=30 + 60 * i), "type": "p", "side": side, "strike": 100.0,
         "life": HOLD, "bid": bid, "ask": ask, "spot": 100.0, "missing": False,
         "delta": side * net_delta[n] if i == 0 else 0.0}
        for i, (side, q) in enumerate(zip(sides, (front, back), strict=True))
        for n, (bid, ask) in enumerate(q)
    ]  # fmt: skip
    return pd.DataFrame(rows), days


def check_profit() -> None:
    front = [
        (9.0, 9.9),
        (3.0, 3.1),
        *[(3.0, 3.1)] * 4,
        (2.5, 2.6),
    ]  # the decision's quote is not a price paid
    back = [(9.0, 9.9), (5.0, 5.2), *[(5.0, 5.2)] * 4, (4.0, 4.2)]
    one = pd.Series({"x": 1})
    fees = 4 * 0.0007

    def result(rule: str, close: list[float], delta: list[float], rate: float = 0.0, lag: int = 1) -> Any:
        path, days = by_hand(rule, front, back, delta)
        price = pd.DataFrame({"close": close, "total": close}, days)
        daily, t = third.account(path, one, price, pd.Series(rate, days), days[1], days[-1], lag)
        return daily, t.iloc[0], costs(path).iloc[0]

    flat, none = [100.0] * 7, [0.0] * 7
    # D1 buys the front at 3.10 and sells the back at 5.00; out at 2.50 and 4.20
    daily, t, c = result(D1, flat, none)
    assert np.isclose(t["pnl"] - t["cost"], 100 * (2.50 - 3.10 + 5.00 - 4.20 - fees))
    assert np.isclose(t["pnl"], 100 * (2.55 - 3.05 + 5.10 - 4.10))
    assert np.isclose(t["cost"], 100 * (0.05 + 0.10 + 0.05 + 0.10 + fees))
    assert np.isclose(c["cost"], t["cost"])
    assert np.isclose(daily["2x"].sum() * 500, 0.50 - 2 * (0.30 + fees))
    assert np.isclose(daily["1x"].iloc[0] * 500, -0.15 - 2 * 0.0007)
    # D2 is the opposite trade: sells the front at 3.00, buys the back at 5.20; out at 2.60 and 4.00
    _, t, _ = result(D2, flat, none)
    assert np.isclose(t["pnl"] - t["cost"], 100 * (3.00 - 2.60 + 4.00 - 5.20 - fees))
    # interest: D1 took in 2.05 net; 1e-4 a day, Tuesday to the next Tuesday is seven days
    _, t, _ = result(D1, flat, none, rate=3.6)
    assert np.isclose(t["pnl"], 100 * (0.50 + 7e-4 * 2.05), atol=1e-6)
    # hedge: net delta 0.3 at the decision, so short 0.3 share at the fill; then 0.1 and 0.2, a session late
    close, delta = [99.0, 100.0, 102.0, 103.0, 103.0, 103.0, 103.0], [0.3, 0.1, 0.2, 0.0, 0.0, 0.0, 0.0]
    _, t, c = result(D1, close, delta)
    assert np.isclose(t["pnl"], 100 * (0.50 - 0.3 * 2 - 0.1 * 1))
    assert np.isclose(t["cost"], 100 * (0.30 + fees + 1e-4 * (0.3 * 100 + 0.2 * 102 + 0.1 * 103 + 0.2 * 103)))
    assert np.isclose(c["hedge"], 100 * 1e-4 * (0.3 + 0.2 + 0.1 + 0.2) * 100)  # at the decision's price
    assert np.isclose(c["cost"], c["hedge"] + 100 * (0.30 + fees))
    # D3 isn't hedged, whatever its delta
    _, t, c = result(D3, close, delta)
    assert np.isclose(t["pnl"], 50)
    assert np.isclose(c["hedge"], 0)


def check_power() -> None:
    assert (OPTION_RULES, MIN_T_ADD) == (29, 3.13)
    assert (NEAR, MIDDLE, FAR) == ((30, 21, 45), (60, 46, 75), (90, 60, 130))
    assert (FORTNIGHT, MONTH) == ((14, 13, 24), (30, 25, 45))
    # a cost of 10 moves t by 5: a standard error of 2; 500 trades are 100 independent ones
    assert np.isclose(noise({"trades": 500, "cost": 10.0, "t": (1.0, -4.0)}), 20)
    assert np.isclose(smallest_edge(20, 500, 3.0), (3.0 + 0.8416) * 2, atol=1e-3)
    # P5 earned 0.47 a type; at a vega of 21 a point is worth 5 in five sessions of 21
    assert np.allclose(points_of_p5(21.0), [0.094, (0.94 + 2 * 37.28 / 12.8) / 10])
    assert np.isclose(gamma_gap(21, 63), 1 / 42 - math.sqrt(3) / 126)
    assert np.isclose(deviations(30.0, 30.0)[D2] / (noise(P5) / 2), gamma_gap(10, 21) / gamma_gap(21, 63))


def check_commands() -> None:
    """`count` and `study` on made-up files in a temporary folder; the registry is replaced by a list."""
    d, price, market, quoted, _ = made_up()
    history, logged, said = pd.DataFrame({"TBILL": 3.6}, market), [], io.StringIO()
    half = [("2019-10-01", "2019-12-31"), ("2020-01-01", "2020-12-31")]

    def never(*_: Any) -> None:
        raise AssertionError("a count must not compute a profit")

    end = pd.Timestamp("2020-03-13")
    with (
        TemporaryDirectory() as folder, redirect_stdout(said),
        patch.object(old, "ROOT", Path(folder)), patch.object(old, "closes", lambda _: price),
        patch.object(expiry, "prices", lambda _: price), patch.object(first, "history", lambda: history),
        patch.object(first, "register", lambda *a, run_id: logged.append((*a, run_id))),
        patch.dict(globals(), {"PERIODS": dict.fromkeys(RULES, half), "cutoff": lambda: end}),
        patch.dict(FROM, {D2: "2019-10-01"}),
    ):  # fmt: skip
        raw = d.drop(columns=["dte", "true"]).assign(type=d["type"].map({"c": "call", "p": "put"}))
        for c in ("date", "expiration"):
            raw[c] = raw[c].dt.strftime("%Y-%m-%d")
        for symbol in old.SYMBOLS:
            where = Path(folder) / "eod_public" / "repo" / symbol.lower()
            where.mkdir(parents=True)
            for year, x in raw.groupby(raw["date"].str[:4]):
                x.to_parquet(where / f"options_{year}.parquet")
        files = set(Path(folder).rglob("*"))
        with patch.object(third, "account", never):
            count()
        assert set(Path(folder).rglob("*")) == files  # nothing written
        assert not logged
        study()
        study("D2", "earlier-run")
        kept = [pd.read_parquet(p) for p in sorted(Path(folder).glob("term_SPY_*.parquet"))]
        assert len(kept) == 2
        used = quoted[quoted <= end]  # nothing after the cutoff
        path, _, _ = third.follow(d[d["date"] <= end], price["close"], market, used, used)
        a, b = (
            x.sort_values(["trade", "leg", "step"]).reset_index(drop=True) for x in (pd.concat(kept), path)
        )
        pd.testing.assert_frame_equal(a, b, check_dtype=False)  # a year at a time equals all at once
        daily, trades, _ = load("SPY", D1)
        assert daily.index[-1] == end
        assert daily.index[0] == quoted[1]  # the first possible fill
        assert (trades["premium"] < 0).all()  # the back is sold for more than the front costs
        each = (trades["pnl"] - trades["cost"]) / 100 / trades["spot"] / HOLD
        assert np.isclose(daily["1x"].sum(), each.sum())
    assert "Power on SPY" in said.getvalue()
    assert [x[0][12:14] for x in logged] == ["d1", "d2", "d3", "d2"]
    assert [x[-1] for x in logged] == ["", "", "", "earlier-run"]
    assert all(len(x[6]) == 2 and not x[5].isna().any().any() for x in logged)


def check() -> None:
    check_profit()
    check_power()
    check_choice()
    check_no_lookahead()
    check_commands()
    print("ok")


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "check":
        check()
    elif command == "count":
        count()
    elif command == "study":
        study(*sys.argv[2:4])
    else:
        raise SystemExit(__doc__)
