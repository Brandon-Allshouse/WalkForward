"""Eight frequent rules on liquid funds, two periods (journal 2026-12-22-frequent-etf-rules). Offline.

python <this script> check    # timing on made-up prices
python <this script> [run id] # from the main checkout: registered; an id completes an interrupted run
"""

import importlib.util
import sys
from pathlib import Path

import numpy as np
import pandas as pd

_spec = importlib.util.spec_from_file_location("ten", Path(__file__).with_name("2026-12-22-ten-odd-ideas.py"))
assert _spec is not None
assert _spec.loader is not None
ten = importlib.util.module_from_spec(_spec)
sys.modules["ten"] = ten
_spec.loader.exec_module(ten)

ASIA = ["EWJ", "EWH", "EWA", "EWS", "EWT", "EWY", "FXI", "EWM"]
COUNTRIES = [*ASIA, "EWG", "EWU", "EWQ", "EWI", "EWP", "EWL", "EWN", "EWD", "EWC", "EWW", "EWZ"]
SECTORS = ["XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY"]
INDUSTRIES = ["SMH", "XBI", "KRE", "XOP", "XHB", "XRT", "GDX"]
REST = [
    "EEM",
    "EFA",
    "VGK",
    "DIA",
    "QQQ",
    "IWM",
    "MDY",
    "SLV",
    "USO",
    "UNG",
    "LQD",
    "HYG",
    "IEF",
    "SHY",
    "TIP",
]
REST += ["EMB", "VNQ", "IYR"]
WILD = ["SMH", "XBI", "KRE", "XOP", "GDX", "USO", "UNG"]
EVERY = [*COUNTRIES, *SECTORS, *INDUSTRIES, *REST]
COST = {**dict.fromkeys(EVERY, 2e-4), **dict.fromkeys(INDUSTRIES, 3e-4), **dict.fromkeys(COUNTRIES, 5e-4)}
START, FALL, MIN_T = "2006-07-03", -0.01, 2.0


class Panel:
    """Night, day and total returns by session and fund, on SPY's sessions; missing before a fund's start."""

    def __init__(self, funds: dict[str, pd.DataFrame], days: pd.DatetimeIndex) -> None:
        def wide(k: str) -> pd.DataFrame:
            return pd.DataFrame({s: a[k].reindex(days) for s, a in funds.items()})

        self.night, self.day, self.total = wide("night"), wide("day"), wide("total")


def over(total: pd.DataFrame, sessions: int) -> pd.DataFrame:
    out: pd.DataFrame = np.exp(np.log1p(total).rolling(sessions).sum()) - 1
    return out


def pick(score: pd.DataFrame, count: int, best: bool) -> pd.DataFrame:
    """Equal weights on the `count` best or worst funds with a score."""
    rank = score.rank(axis=1, ascending=not best, method="first")
    return (rank <= count).astype(float) / count


def run(p: Panel, target: pd.DataFrame, hold: int = 1) -> pd.DataFrame:
    """`target`: weights chosen at each close, owned from the next open for `hold` sessions in equal parts."""
    names = list(target.columns)
    w = target.shift(1).fillna(0.0).rolling(hold, min_periods=1).sum() / hold
    before = w.shift(1).fillna(0.0)
    night, day = p.night[names].fillna(0.0), p.day[names].fillna(0.0)
    gross = (1 + (before * night).sum(axis=1)) * (1 + (w * day).sum(axis=1)) - 1
    moved = (w - before).abs()
    return frame(gross, moved, w.sum(axis=1))


def frame(gross: pd.Series, moved: pd.DataFrame, invested: pd.Series) -> pd.DataFrame:
    paid = (moved * pd.Series(COST)[list(moved.columns)]).sum(axis=1)
    return pd.DataFrame({"gross": gross, "1x": gross - paid, "2x": gross - 2 * paid, "in": invested,
                         "trades": moved.sum(axis=1)})  # fmt: skip


def one_night(p: Panel, signal: pd.Series, names: list[str]) -> pd.DataFrame:
    """Bought at the signal's own close, sold at the next open."""
    on = signal.shift(1, fill_value=False).astype(float)
    moved = pd.DataFrame({s: 2 * on / len(names) for s in names})
    return frame(on * p.night[names].mean(axis=1), moved, on / 2)


def rules(p: Panel, spy: pd.DataFrame) -> dict[str, tuple[pd.DataFrame, list[str]]]:
    t = p.total
    both = [*SECTORS, *INDUSTRIES]
    steady = over(t[EVERY], 20) / t[EVERY].rolling(20).std()
    rose = (spy["total"] > 0).astype(float).to_frame("HYG")
    fell = spy["day"] <= FALL
    return {
        "1 country losers": (run(p, pick(over(t[COUNTRIES], 5), 4, best=False), 5), COUNTRIES),
        "2 country winners": (run(p, pick(over(t[COUNTRIES], 60), 4, best=True), 5), COUNTRIES),
        "3 yesterday's losers": (run(p, pick(t[both], 3, best=False)), both),
        "4 industry losers": (run(p, pick(over(t[both], 5), 3, best=False), 5), both),
        "5 cross-asset trend": (run(p, pick(steady, 5, best=True), 5), EVERY),
        "6 credit follows": (run(p, rose), ["HYG"]),
        "7 one wild fund": (run(p, pick(over(t[WILD], 5), 1, best=True)), WILD),
        "8 Asia overshoots": (one_night(p, fell, ASIA), ASIA),
    }


def study() -> None:
    spy = ten.asset("SPY")
    p = Panel({s: ten.asset(f"etf/{s}") for s in EVERY}, pd.DatetimeIndex(spy.index))
    rows, checks, nets, tables = {}, {}, {}, {}
    for name, (whole, names) in rules(p, spy).items():
        hold = pd.DataFrame({"funds": p.total[names].mean(axis=1), "spy": spy["total"]})
        since = max(pd.Timestamp(START), hold["funds"].first_valid_index())
        r, hold = whole[since:], hold[since:]
        assert not r[["gross", "1x"]].isna().any().any(), name
        assert not hold.isna().any().any(), name
        early = r.index < ten.SPLIT
        for part, mask in (("early", early), ("late", ~early)):
            row = ten.judge(r[mask], hold[mask])
            row["spy_sharpe"] = float(ten.first.sharpe_ratio(hold["spy"][mask], 252))
            row["worst_day_pct"] = 100 * r["1x"][mask].min()
            row["drawdown"] = ten.first.max_drawdown((1 + r["1x"][mask]).cumprod())
            rows[f"{name} {part}"] = row
            nets[f"frequent_{name}_{part}"] = r["1x"][mask]
            tables[f"{name}_{part}".replace(" ", "_").replace("'", "")] = r[mask]
        pair = [rows[f"{name} {k}"] for k in ("early", "late")]
        met = all(x["t"] >= MIN_T and x["extra_2x_pct"] > 0 for x in pair)
        checks[name if name[0] != "8" else "8 is a lead"] = met
    label = next(iter(nets))
    nets.pop(label)
    main = next(iter(tables.values()))
    tables = {k: v.rename(index=str).rename_axis("session") for k, v in tables.items()}
    config = {"journal": "2026-12-22-frequent-etf-rules", "cost": COST, "start": START, "fall": FALL}
    ident, kind = sys.argv[1] if len(sys.argv) > 1 else "", "screen:frequent_etf_rules"
    ten.first.register(label, kind, config, {"rows": rows}, checks, main, nets, tables, main, run_id=ident)
    print(pd.DataFrame(rows).T.round(2).to_string())
    print(checks)


def check() -> None:
    days = pd.bdate_range("2020-01-01", periods=12)
    flat = pd.DataFrame({"night": 0.0, "day": 0.0, "total": 0.0}, index=days)
    a, b = flat.copy(), flat.copy()
    a.loc[days[3], ["day", "total"]] = 0.05  # best at the close of 3: owned from the open of 4
    a.loc[days[4], ["night", "day"]] = [0.10, 0.02]  # the night before is missed, the day is earned
    a.loc[days[5], ["night", "day"]] = [0.03, 0.07]  # the night is earned, sold at the open
    p = Panel({"XLB": a, "XLE": b}, days)
    chosen = pick(p.total, 1, best=True)
    chosen.iloc[[0, 1, 2, *range(4, 12)]] = [0.0, 1.0]
    r = run(p, chosen)
    assert np.allclose(r["gross"].iloc[3:7], [0, 0.02, 0.03, 0])
    assert np.allclose((r["gross"] - r["1x"]).iloc[3:7], [0, 4e-4, 4e-4, 0])  # two funds change hands
    r = run(p, chosen, hold=5)
    assert np.allclose(r["gross"].iloc[4], 0.02 / 5)
    signal = pd.Series(False, days)
    signal.iloc[3] = True
    r = one_night(Panel({"EWJ": a}, days), signal, ["EWJ"])
    assert np.allclose(r["gross"].iloc[3:6], [0, 0.10, 0])
    assert np.isclose((r["gross"] - r["1x"]).sum(), 10e-4)
    score = pd.DataFrame({"x": [1.0], "y": [np.nan], "z": [3.0]})
    assert pick(score, 1, best=False).iloc[0].tolist() == [1.0, 0.0, 0.0]
    assert len(set(EVERY)) == len(EVERY) == 53
    print("ok")


if __name__ == "__main__":
    check() if sys.argv[-1] == "check" else study()
