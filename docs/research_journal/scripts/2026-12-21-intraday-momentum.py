"""Intraday momentum on SPY/QQQ (journal 2026-12-21-intraday-momentum): IC sanity check and run statistics.

Run from the repo root (reads the bar cache offline and experiments/runs read-only; no new trials):

    python <this script> ic
    python <this script> runs <run id> [<run id> ...]

`ic`: per session and symbol (SIP minute bars, regular hours, adjusted closes as the runs use them), from
2016-01-04 to 2026-06-18 (the runs' pinned end; checked against the research cutoff):
- first half hour `r1` = close of the last bar ending by 10:00 / previous session's last close - 1
  (`IntradayMomentum`'s own signal function);
- last half hour, as in the literature: `r_lh` = last bar's close / close of the last bar ending by
  15:30 - 1; and as traded: `r_tr` = open of the 15:59 bar / open of the 15:30 bar - 1 (half-days: 12:59,
  12:30).
Reported per symbol and pooled, for the full window and for the walk-forward test period (2018-05-02 on):
Pearson correlation of r1 with r_lh and r_tr, its t (r sqrt(n-2) / sqrt(1-r^2)), Spearman rank IC, OLS slope
with a Newey-West (5 lags) t, sign hit rate, and the mean signed return `sign(r1) r` in bps (the long/short
rule's gross edge per trade) and the mean `r` on up-signal days (the long-only rule's).

`runs`: trades, average net and gross bps per trade, hit rate, Sharpe, CAGR, max drawdown, exposure, beta /
correlation, SPY's Sharpe, the random-entry check, the paired test vs SPY (as the calendar script), and the
per-symbol trade split.
"""

import json
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from walkforward.config import load_system_config
from walkforward.data.bars import Feed, Timeframe
from walkforward.data.service import open_data
from walkforward.research.phases import load_run, series_stats
from walkforward.research.runner import adjustment_factor
from walkforward.research.splits import research_cutoff
from walkforward.strategies.base import ADJ_FACTOR, adjusted_close, session_of
from walkforward.strategies.intraday_momentum import first_period_return

RUNS = Path("experiments/runs")
SYMBOLS = ["SPY", "QQQ"]
START = date(2016, 1, 4)
OOS = date(2018, 5, 2)
END = date(2026, 6, 18)  # the runs' pinned end: the last session before the 2026-12-21 research cutoff


def newey_west_t(x: np.ndarray, y: np.ndarray, lags: int = 5) -> tuple[float, float]:
    design = np.column_stack([np.ones_like(x), x])
    beta = np.linalg.lstsq(design, y, rcond=None)[0]
    u = y - design @ beta
    xu = design * u[:, None]
    s = xu.T @ xu
    for lag in range(1, lags + 1):
        w = 1 - lag / (lags + 1)
        g = xu[lag:].T @ xu[:-lag]
        s += w * (g + g.T)
    inv = np.linalg.inv(design.T @ design)
    cov = inv @ s @ inv
    return float(beta[1]), float(beta[1] / np.sqrt(cov[1, 1]))


def per_session(bars: pd.DataFrame, calendar) -> pd.DataFrame:  # type: ignore[no-untyped-def]
    r1 = first_period_return(bars, calendar, 30)
    ts = pd.DatetimeIndex(bars.index.get_level_values("timestamp")).as_unit("ns")
    sessions = session_of(bars).to_numpy()
    closes = {d: calendar.open_close(d)[1] for d in pd.unique(sessions)}
    close_t = pd.DatetimeIndex([closes[d] for d in sessions]).as_unit("ns")
    left = (close_t - ts).total_seconds().to_numpy() / 60  # minutes from the bar's start to the close
    adj = adjusted_close(bars).to_numpy()
    adj_open = (bars["open"] * bars[ADJ_FACTOR]).to_numpy()
    df = pd.DataFrame(
        {
            "symbol": bars.index.get_level_values("symbol"),
            "session": sessions,
            "left": left,
            "r1": r1.to_numpy(),
            "close": adj,
            "open": adj_open,
        }
    )
    g = df.groupby(["symbol", "session"])
    out = pd.DataFrame(
        {
            "r1": g["r1"].last(),
            "c1530": df[df["left"] >= 31].groupby(["symbol", "session"])["close"].last(),
            "last": g["close"].last(),
            "o1530": df[df["left"] == 30].groupby(["symbol", "session"])["open"].last(),
            "o1559": df[df["left"] == 1].groupby(["symbol", "session"])["open"].last(),
        }
    )
    out["r_lh"] = out["last"] / out["c1530"] - 1
    out["r_tr"] = out["o1559"] / out["o1530"] - 1
    return out.dropna(subset=["r1"])


def summarize(df: pd.DataFrame, target: str) -> dict[str, float]:
    d = df.dropna(subset=["r1", target])
    x, y = d["r1"].to_numpy(), d[target].to_numpy()
    n = len(d)
    r = float(np.corrcoef(x, y)[0, 1])
    slope, nw_t = newey_west_t(x, y)
    signed = np.sign(x) * y
    return {
        "n": n,
        "pearson": r,
        "t": r * np.sqrt(n - 2) / np.sqrt(1 - r * r),
        "spearman": float(pd.Series(x).rank().corr(pd.Series(y).rank())),
        "slope": slope,
        "nw_t": nw_t,
        "sign_hit": float((np.sign(x) == np.sign(y)).mean()),
        "signed_bps": float(signed.mean() * 1e4),
        "signed_t": float(signed.mean() / signed.std(ddof=1) * np.sqrt(n)),
        "long_bps": float(y[x > 0].mean() * 1e4),
        "long_n": int((x > 0).sum()),
        "sd_bps": float(y.std() * 1e4),
    }


def ic() -> None:
    system = load_system_config()
    ctx = open_data(system, None, offline=True)
    end = END
    if end > research_cutoff(date.today(), system.evaluator.research_cutoff_months):
        raise SystemExit("END is past the research cutoff")
    bars = ctx.cache.get_bars(SYMBOLS, START, end, Timeframe.MIN1, feed=Feed.SIP, offline=True).copy()
    actions = ctx.actions.read(SYMBOLS)
    bars[ADJ_FACTOR] = adjustment_factor(ctx, bars, actions, Timeframe.MIN1, Feed.SIP, START, end)
    sess = per_session(bars, ctx.calendar).reset_index()
    print(json.dumps({"end": str(end), "sessions": int(sess["session"].nunique())}))
    for period, part in (("full", sess), ("oos", sess[sess["session"] >= OOS])):
        for symbol in [*SYMBOLS, "pooled"]:
            df = part if symbol == "pooled" else part[part["symbol"] == symbol]
            for target in ("r_lh", "r_tr"):
                row = {"period": period, "symbol": symbol, "target": target} | summarize(df, target)
                print(json.dumps(row, default=float))


def paired(d: pd.Series, block: int = 10, samples: int = 4000, seed: int = 0) -> dict[str, float]:
    x = d.to_numpy()
    n = len(x)
    t = x.mean() / x.std(ddof=1) * np.sqrt(n)
    rng = np.random.default_rng(seed)
    nb = int(np.ceil(n / block))
    means = np.empty(samples)
    for i in range(samples):
        starts = rng.integers(0, n, nb)
        idx = (starts[:, None] + np.arange(block)[None, :]).ravel()[:n] % n
        means[i] = x[idx].mean()
    return {"bps": x.mean() * 1e4, "t": t, "p": float((means <= 0).mean())}


def runs(ids: list[str]) -> None:
    for run in ids:
        r = load_run(run, RUNS)
        s, b = r["strategy"], r["benchmark"]
        st, spy = series_stats(s, b), series_stats(b, b)
        trades = pd.read_parquet(RUNS / run / "trades.parquet")
        summary = json.loads((RUNS / run / "summary.json").read_text(encoding="utf-8"))
        checks = {c["name"]: c for c in summary["checks"]}
        notional = trades["quantity"] * trades["entry_price"]
        net = trades["pnl"] / notional
        gross = (trades["pnl"] + trades["costs"]) / notional
        k = s.std() / b.std()
        out: dict[str, object] = {
            "run": run,
            "trades": len(trades),
            "avg_net_bps": float(net.mean() * 1e4),
            "avg_gross_bps": float(gross.mean() * 1e4),
            "hit_rate": float((trades["pnl"] > 0).mean()),
            "sharpe": st.sharpe,
            "cagr": st.cagr,
            "max_dd": st.max_drawdown,
            "beta": st.beta,
            "corr": st.corr,
            "exposure": summary["metrics"]["exposure"],
            "spy_sharpe": spy.sharpe,
            "random_entry": {c: checks["random_entry"][c] for c in ("passed", "value", "threshold")},
            "exit_reasons": trades["exit_reason"].value_counts().to_dict(),
            "by_symbol_side": {
                f"{sym}/{side}": {"n": len(g), "net_bps": float(net[g.index].mean() * 1e4)}
                for (sym, side), g in trades.groupby(["symbol", "side"])
            },
        }
        out |= {f"vm_{a}": v for a, v in paired(s - k * b).items()}
        print(json.dumps(out, default=float))


if __name__ == "__main__":
    if sys.argv[1] == "ic":
        ic()
    else:
        runs(sys.argv[2:])
