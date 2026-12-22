"""Weekly market timing by volatility and trend (journal 2026-12-22-weekly-market-timing). Offline.

python <this script> check    # weights and timing on made-up data
python <this script>          # from the main checkout: registered, one verdict a rule
"""

import importlib.util
import sys
import zipfile
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from walkforward.research.splits import research_cutoff

_spec = importlib.util.spec_from_file_location(
    "first", Path(__file__).with_name("2026-12-22-options-study.py")
)
assert _spec is not None
assert _spec.loader is not None
first = importlib.util.module_from_spec(_spec)
sys.modules["first"] = first
_spec.loader.exec_module(first)

FRENCH = Path("data/french/F-F_Research_Data_Factors_daily_CSV.zip")
SPY = Path("data/options/eod_public/repo/spy/underlying_prices.parquet")
TARGET, HALF_LIFE, AVERAGE, LEVERAGE, FEE = 0.10, 20, 200, 2.0, 0.01
COST, MIN_T, LESS_DRAWDOWN = 4e-4, 2.0, 0.10
PUBLISHED = {"volatility": "2017-01-01", "trend": "2007-01-01", "trend_2x": "2015-11-01"}


def french() -> pd.DataFrame:
    with zipfile.ZipFile(FRENCH) as z:
        lines = z.read(z.namelist()[0]).decode("latin-1").splitlines()
    rows = [x.split(",") for x in lines if x[:8].isdigit() and x.count(",") == 4]
    d = pd.DataFrame(rows, columns=["day", "excess", "smb", "hml", "bill"])
    d = d.set_index(pd.to_datetime(d["day"].str.strip()))[["excess", "bill"]].astype(float) / 100
    d = d[d.index <= pd.Timestamp(research_cutoff(date.today(), 6))]
    assert (d > -0.9).all().all()  # the library marks missing values with -99.99
    return pd.DataFrame({"market": d["excess"] + d["bill"], "bill": d["bill"]})


def spy(bill: pd.Series) -> pd.DataFrame:
    p = pd.read_parquet(SPY).assign(day=lambda x: pd.to_datetime(x["date"])).set_index("day").sort_index()
    d = pd.DataFrame({"market": p["adjusted_close"].pct_change(), "bill": bill})
    return d.dropna()


def weights(market: pd.Series) -> dict[str, pd.Series]:
    """Wanted weight known at each close; NaN until there is enough history."""
    vol = np.sqrt(252 * (market**2).ewm(halflife=HALF_LIFE, min_periods=AVERAGE).mean())
    index = (1 + market).cumprod()
    average = index.rolling(AVERAGE).mean()
    trend = (index > average).astype(float).where(average.notna())
    return {"volatility": (TARGET / vol).clip(upper=1.0), "trend": trend, "trend_2x": trend}


def run(d: pd.DataFrame, wanted: pd.Series, leverage: float = 1.0) -> pd.DataFrame:
    """Daily excess returns over T-bills. Decided at a week's last close, traded one session later."""
    week = pd.Series(d.index.to_period("W-FRI"), d.index)
    last = week != week.shift(-1)
    last.iloc[-1] = False  # the sample may end in mid-week
    owned = wanted.where(last).ffill().shift(1)  # after this session's close
    earning = owned.shift(1)
    asset = leverage * d["market"] - (leverage - 1) * d["bill"] - (FEE / 252 if leverage > 1 else 0.0)
    trade = (owned - earning).abs()
    out = pd.DataFrame({"weight": earning, "trade": trade, "gross": earning * (asset - d["bill"])})
    out = out.dropna()
    out["1x"], out["2x"] = out["gross"] - COST * out["trade"], out["gross"] - 2 * COST * out["trade"]
    return out


def drawdown(excess: pd.Series, bill: pd.Series) -> float:
    return float(first.max_drawdown((1 + excess + bill.reindex(excess.index)).cumprod()))


def row(x: pd.DataFrame, d: pd.DataFrame) -> dict[str, float]:
    bill = d["bill"].reindex(x.index)
    market = d["market"].reindex(x.index) - bill
    one, two = first.compare(x["1x"], market), first.compare(x["2x"], market)
    total, held = 1 + x["1x"] + bill, 1 + market + bill
    years = len(x) / 252
    return {
        "sharpe": one["sharpe"], "sharpe_2x": two["sharpe"], "market_sharpe": one["spy_sharpe"],
        "paired_t": one["paired_t"], "cagr_pct": 100 * (float(np.prod(total)) ** (1 / years) - 1),
        "market_cagr_pct": 100 * (float(np.prod(held)) ** (1 / years) - 1),
        "drawdown": drawdown(x["1x"], bill), "mix_drawdown": drawdown(x["weight"].mean() * market, bill),
        "market_drawdown": drawdown(market, bill), "weight": float(x["weight"].mean()),
        "turnover_year": float(252 * x["trade"].mean()), "worst_day_pct": float(100 * x["1x"].min()),
        "years": years,
    }  # fmt: skip


def study() -> None:
    long = french()
    data = {"long": long, "spy": spy(long["bill"])}
    rows, series = {}, {}
    for name, d in data.items():
        for rule, w in weights(d["market"]).items():
            x = run(d, w, LEVERAGE if rule == "trend_2x" else 1.0)
            series[name, rule], rows[f"{name} {rule}"] = x, row(x, d)
            if name == "long":
                rows[f"published {rule}"] = row(x[x.index >= PUBLISHED[rule]], d)
    checks = {}
    for rule in PUBLISHED:
        a, b, c = (rows[f"{k} {rule}"] for k in ("long", "spy", "published"))
        checks[f"{rule}_beats"] = (
            min(a["sharpe"], a["sharpe_2x"]) > a["market_sharpe"] and a["paired_t"] >= MIN_T
            and all(k["sharpe"] > k["market_sharpe"] for k in (b, c))
            and (rule != "trend_2x" or a["sharpe"] >= rows["long trend"]["sharpe"])
        )  # fmt: skip
        if rule != "trend_2x":
            checks[f"{rule}_lowers_risk"] = all(
                k["drawdown"] - k["mix_drawdown"] >= LESS_DRAWDOWN and k["sharpe"] >= k["market_sharpe"]
                for k in (a, b)
            )
    config = {"journal": "2026-12-22-weekly-market-timing", "target": TARGET, "half_life": HALF_LIFE,
              "average": AVERAGE, "leverage": LEVERAGE, "fee": FEE, "cost": COST}  # fmt: skip
    main = series["long", "volatility"]
    others = {f"weekly_{b}_{a}": x["1x"] for (a, b), x in series.items() if (a, b) != ("long", "volatility")}
    frames = {f"{a}_{b}": x.rename(index=str) for (a, b), x in series.items()}
    first.register("weekly_volatility_long", "etf:weekly_timing", config, {"rows": rows}, checks, main,
                   others, frames, main)  # fmt: skip
    print(pd.DataFrame(rows).T.round(3).to_string())
    print(checks)


def check() -> None:
    days = pd.bdate_range("2020-01-06", periods=15)  # three full weeks
    d = pd.DataFrame({"market": 0.01, "bill": 0.0}, index=days)
    wanted = pd.Series([0.0] * 4 + [1.0] + [0.5] * 4 + [0.0] + [1.0] * 5, days)
    x = run(d, wanted)
    # Friday 10 wants 1: bought on Monday 13, earns from Tuesday 14; Friday 17 wants 0: out after Monday 20
    assert x["weight"].loc["2020-01-14":"2020-01-20"].eq(1).all()
    assert x["weight"].loc["2020-01-21":].eq(0).all()
    assert x["trade"].loc["2020-01-20"] == 1
    assert np.isclose(x["1x"].loc["2020-01-20"], 0.01 - COST)
    assert np.isclose(run(d, wanted, 2.0)["gross"].loc["2020-01-15"], 0.02 - FEE / 252)
    flat = weights(pd.Series([0.01, -0.01] * 200))
    assert np.isclose(flat["volatility"].iloc[-1], TARGET / (0.01 * np.sqrt(252)))
    assert flat["trend"].iloc[:199].isna().all()
    print("ok")


if __name__ == "__main__":
    check() if sys.argv[-1] == "check" else study()
