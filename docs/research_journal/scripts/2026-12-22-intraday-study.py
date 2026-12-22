"""Study 1 of journal 2026-12-22-intraday-costs: the lean 30-minute model at measured costs, $1,000 account.

Run with the main checkout as the working directory:

    python <this script> count     # how often it would trade; reads no label, writes nothing
    python <this script> run       # the pre-registered run: registered, artifacts in experiments/runs/<id>/
    python <this script> quotes <run id>   # NBBO at each trade's entry and exit (network; two calls a trade)
    python <this script> fills <run id>    # the same trades filled at those quotes

The rules are the constants below; they are part of the pre-registration, not options.
"""

import argparse
import dataclasses
import hashlib
import json
import math
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from walkforward.config import CostConfig, SystemConfig, TieredCosts, load_config, load_system_config
from walkforward.data import service
from walkforward.data.bars import NY, Feed, Timeframe, session_dates
from walkforward.data.ratelimit import IntervalLimiter
from walkforward.data.service import DataContext
from walkforward.data.sources.alpaca import DATA_URL, AlpacaHttp
from walkforward.engine.costs import BPS, DollarVolume, TieredCostModel
from walkforward.research.deflated_sharpe import deflated_sharpe
from walkforward.research.intraday_costs import (
    DayTradeRules,
    day_trades,
    paired_test,
    random_controls,
    risk,
    simulate_day_trades,
)
from walkforward.research.metrics import max_drawdown, moments, sharpe_ratio
from walkforward.research.registry import Registry, RunRecord, TrialRecord, new_run_id
from walkforward.research.runner import frame_hash, git_commit, load_dollar_volume
from walkforward.research.splits import research_cutoff
from walkforward.secrets import load_secrets

MODEL = "ridge_30m_lean-20261218-023009-fd0478b1"
TABLE = Path(__file__).resolve().parents[3] / "configs" / "costs" / "us_stocks_intraday.yaml"
RULES = DayTradeRules(
    equity=1000.0,
    weight=0.10,
    edge_cost_multiple=1.0,  # trade when the predicted gross edge exceeds the round trip
    first_entry_minutes=60,
    exit_before_close_minutes=5,
    sale_fee_dollars=0.01,
)
STRICT = dataclasses.replace(RULES, edge_cost_multiple=2.0)  # the model's rule in earlier studies
VARIANTS = {"intraday_30m_measured_costs": RULES, "intraday_30m_measured_costs_strict": STRICT}
MIN_TRADES = 200
MIN_PAIRED_T = 2.5
SEED = 7
LATENCY = timedelta(seconds=1)
CALLS_PER_MINUTE = 100


@dataclasses.dataclass
class Inputs:
    system: SystemConfig
    predictions: pd.DataFrame
    label_cost: float
    windows: list[dict[str, str]]
    qualifying: dict[str, pd.DataFrame]  # by variant
    sessions: list[date]
    ctx: DataContext


def previous_closes(ctx: DataContext, symbols: list[str], start: date, end: date) -> DollarVolume:
    """Raw official closes in `DollarVolume`'s form (known from the next session on)."""
    bars = ctx.cache.get_bars(symbols, start, end, Timeframe.DAY1, feed=Feed.SIP, offline=True)
    days, closes = {}, {}
    for symbol, b in bars.groupby(level="symbol"):
        stamps = pd.DatetimeIndex(b.index.get_level_values("timestamp"))
        days[str(symbol)] = np.array([d.toordinal() for d in session_dates(stamps)], dtype=np.int64)
        closes[str(symbol)] = b["close"].to_numpy(dtype=float)
    return DollarVolume(days, closes)


def load() -> Inputs:
    system = load_system_config()
    folder = Path("experiments/models") / MODEL
    summary = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
    predictions = pd.read_parquet(folder / "predictions.parquet")
    ctx = service.open_data(system, None, offline=True)
    days = session_dates(pd.DatetimeIndex(predictions.index.get_level_values("timestamp")))
    if max(days) > research_cutoff(date.today(), system.evaluator.research_cutoff_months):
        raise SystemExit("predictions go past the research cutoff")
    sessions = ctx.calendar.sessions(min(days), max(days))
    table = load_config(TABLE, TieredCosts)
    symbols = sorted(set(predictions.index.get_level_values("symbol").astype(str)))
    volume = load_dollar_volume(ctx, symbols, sessions[0], sessions[-1], table.lookback_sessions)
    closes = previous_closes(ctx, symbols, ctx.calendar.offset_sessions(sessions[0], -5), sessions[-1])
    model = TieredCostModel(CostConfig(tiered=table), volume, ctx.calendar)
    qualifying = {
        name: day_trades(predictions, summary["label_cost"], rules, model, closes, ctx.calendar)
        for name, rules in VARIANTS.items()
    }
    return Inputs(system, predictions, summary["label_cost"], summary["windows"], qualifying, sessions, ctx)


def count(x: Inputs, name: str) -> None:
    """Trades and costs only; the returns in the simulation are not looked at."""
    blind = x.qualifying[name].assign(label=0.0)
    trades = simulate_day_trades(blind, 0.0, VARIANTS[name], x.sessions).trades
    local = pd.DatetimeIndex(trades["timestamp"]).tz_convert(NY) + pd.Timedelta(minutes=1)
    print(f"\n{name}: {len(blind):,} qualifying rows; {len(trades):,} trades on {len(set(local.date))} of "
          f"{len(x.sessions)} sessions, {trades['symbol'].nunique()} stocks")  # fmt: skip
    print("trades by year:", trades.groupby(local.year).size().to_dict())
    print("trades by entry time:", trades.groupby(local.strftime("%H:%M")).size().to_dict())
    print("round trip charged, bps:", (trades["cost"] / BPS).describe().round(2).to_dict())


def spy_returns(x: Inputs) -> pd.Series:
    bars = x.ctx.cache.get_bars(
        ["SPY"], x.ctx.calendar.offset_sessions(x.sessions[0], -5), x.sessions[-1], Timeframe.DAY1,
        feed=Feed.SIP, offline=True, adjusted=True, actions=x.ctx.actions,
    )  # fmt: skip
    closes = bars["close"].droplevel("symbol")
    closes.index = pd.Index(session_dates(pd.DatetimeIndex(closes.index)), name="session")
    return closes.pct_change().reindex(pd.Index(x.sessions, name="session"))


def summarize(daily: pd.Series, trades: pd.DataFrame, spy: pd.Series) -> dict[str, Any]:
    r = risk(daily)
    return {
        "sharpe": sharpe_ratio(daily, 252),
        "spy_sharpe": sharpe_ratio(spy, 252),
        "total_return": float(np.prod(1 + daily.to_numpy()) - 1),
        "max_drawdown": max_drawdown((1 + daily).cumprod()),
        "trades": len(trades),
        "net_bps": float(trades["ret"].mean() / BPS) if len(trades) else math.nan,
        "hit_rate": float((trades["ret"] > 0).mean()) if len(trades) else math.nan,
        "paired": dataclasses.asdict(paired_test(daily, spy)),
        "risk": dataclasses.asdict(r),
    }


def entry_bar_traded(x: Inputs, trades: pd.DataFrame) -> pd.Series:
    """Did IEX trade in the minute the entry fills? If not, the label's entry price is an old one."""
    out = pd.Series(False, index=trades.index)
    for symbol, g in trades.groupby("symbol"):
        stamps = pd.DatetimeIndex(g["timestamp"]) + pd.Timedelta(minutes=1)
        days = session_dates(stamps)
        bars = x.ctx.cache.get_bars(
            [str(symbol)], min(days), max(days), Timeframe.MIN1, feed=Feed.IEX, offline=True
        )
        out[g.index] = stamps.isin(bars.index.get_level_values("timestamp"))
    return out


def clean(value: Any) -> Any:
    """JSON-safe: NaN and infinity become null."""
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items()}
    return None if isinstance(value, float) and not math.isfinite(value) else value


def run(x: Inputs, name: str) -> None:
    rules = VARIANTS[name]
    registry = Registry(x.system.research.registry)
    config = {"model": MODEL, "rules": dataclasses.asdict(rules), "table": load_config(
        TABLE, TieredCosts).model_dump(mode="json"), "seed": SEED}  # fmt: skip
    digest = hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()
    run_id = new_run_id(digest)
    sims = {
        k: simulate_day_trades(x.qualifying[name], x.label_cost, rules, x.sessions, cost_multiple=k)
        for k in (1.0, 2.0)
    }
    spy = spy_returns(x)
    daily, trades = sims[1.0].daily, sims[1.0].trades
    ends = sorted(date.fromisoformat(w["test_end"]) for w in x.windows)
    window = np.searchsorted(np.array(ends), np.array(x.sessions))
    for i in sorted(set(window)):  # one counted trial per test window, as in training
        part = daily[window == i]
        s, s1 = sharpe_ratio(part, 252), sharpe_ratio(part, 1)
        registry.record_trial(
            TrialRecord(
                run_id=run_id, kind="walk_forward_test", name=name, strategy="model:ridge:30m",
                author="human", params=dataclasses.asdict(rules), start=str(part.index[0]),
                end=str(part.index[-1]), sharpe=clean(s), daily_sharpe=clean(s1),
                total_return=float(np.prod(1 + part.to_numpy()) - 1), sessions=len(part),
            )
        )  # fmt: skip
    skew, kurt = moments(daily)
    dsr = deflated_sharpe(sharpe_ratio(daily, 1), len(daily), skew, kurt, registry.trial_count(),
                          registry.trial_sharpe_variance())  # fmt: skip
    controls = random_controls(trades, x.predictions, x.label_cost, seed=SEED)
    one, two = (summarize(sims[k].daily, sims[k].trades, spy) for k in (1.0, 2.0))
    traded = entry_bar_traded(x, trades)
    checks = {
        "sharpe_above_spy": one["sharpe"] > one["spy_sharpe"],
        "paired_t": one["paired"]["tstat"] >= MIN_PAIRED_T,
        "positive_at_2x": two["sharpe"] > 0,
        "enough_trades": len(trades) >= MIN_TRADES,
        "beats_random_stock": bool(controls) and controls["stock"].passed,
        "beats_random_time": bool(controls) and controls["time"].passed,
    }
    metrics = {
        "1x": one, "2x": two, "deflated_sharpe": dsr.probability, "trials": dsr.trials,
        "controls": {k: dataclasses.asdict(c) for k, c in controls.items()},
        "entry_minute_traded_on_iex": float(traded.mean()),
        "net_bps_entry_minute_traded": float(trades["ret"][traded].mean() / BPS),
        "net_bps_entry_minute_not_traded": float(trades["ret"][~traded].mean() / BPS),
        "round_trip_bps_mean": float(trades["cost"].mean() / BPS),
    }  # fmt: skip
    metrics = clean(metrics)
    folder = x.system.research.runs_dir / run_id
    folder.mkdir(parents=True)
    trades.to_parquet(folder / "trades.parquet")
    pd.DataFrame({"1x": daily, "2x": sims[2.0].daily, "spy": spy}).rename(index=str).to_parquet(
        folder / "daily_returns.parquet"
    )
    summary = {"metrics": metrics, "checks": checks, "config": config}
    (folder / "summary.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    registry.record_run(
        RunRecord(
            run_id=run_id, kind="walk_forward", name=name, strategy="model:ridge:30m", author="human",
            config=config, config_hash=digest, git_commit=git_commit(),
            data_hash=frame_hash(x.predictions), feature_hash="none", seed=SEED,
            start=str(x.sessions[0]), end=str(x.sessions[-1]),
            metrics={**metrics, "sharpe": {"1.0": clean(one["sharpe"]), "2.0": clean(two["sharpe"])}},
            checks=[{"name": k, "passed": v} for k, v in checks.items()], artifacts_path=str(folder),
        )
    )  # fmt: skip
    print(f"\n{name}: run {run_id}\n{json.dumps(metrics, indent=2)}\n{json.dumps(checks, indent=2)}")
    print("VERDICT:", "passes stage A, go on to `quotes`" if all(checks.values()) else "falsified")


def fetch_quotes(system: SystemConfig, run_id: str) -> None:
    """The NBBO standing one second after each trade's entry and exit time. Two calls a trade; resumable."""
    folder = system.research.runs_dir / run_id
    trades = pd.read_parquet(folder / "trades.parquet")
    ends = pd.read_parquet(Path("experiments/models") / MODEL / "predictions.parquet")["label_end"]
    exits = ends.reindex(pd.MultiIndex.from_arrays([trades["timestamp"], trades["symbol"]]))
    path = folder / "nbbo.parquet"
    done = pd.read_parquet(path) if path.exists() else pd.DataFrame(columns=["trade", "side"])
    have = set(zip(done["trade"], done["side"], strict=True))
    keys = load_secrets()
    http = AlpacaHttp(
        keys.require("alpaca_api_key"), keys.require("alpaca_secret_key"),
        limiter=IntervalLimiter(CALLS_PER_MINUTE / 60), retries=6, timeout=60,
    )  # type: ignore[arg-type]  # fmt: skip
    rows: list[dict[str, Any]] = done.to_dict("records")
    for i, (stamp, symbol, end) in enumerate(zip(trades["timestamp"], trades["symbol"], exits, strict=True)):
        for side, at in (("entry", stamp + pd.Timedelta(minutes=1)), ("exit", end)):
            if (i, side) in have:
                continue
            wait_if_busy()
            now = pd.Timestamp(at) + LATENCY
            params = {"start": iso(now - pd.Timedelta(minutes=5)), "end": iso(now), "feed": "sip",
                      "sort": "desc", "limit": 1}  # fmt: skip
            found = http.get(f"{DATA_URL}/v2/stocks/{symbol}/quotes", params).get("quotes") or [{}]
            q = found[0]
            rows.append({"trade": i, "side": side, "bid": q.get("bp"), "ask": q.get("ap"), "t": q.get("t")})
        if i % 100 == 99 or i == len(trades) - 1:
            pd.DataFrame(rows).to_parquet(path, index=False)
            print(f"{i + 1}/{len(trades)} trades", flush=True)


def iso(stamp: pd.Timestamp) -> str:
    return stamp.tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%SZ")


def wait_if_busy() -> None:
    now = datetime.now(ZoneInfo(NY))
    if (1, 40) <= (now.hour, now.minute) < (2, 31):
        time.sleep((now.replace(hour=2, minute=31, second=0) - now).total_seconds())
    elif (8, 45) <= (now.hour, now.minute) < (17, 35) and now.weekday() < 5:
        raise SystemExit("08:45-17:35 ET belongs to the live services; run it again later")


def fills(x: Inputs, run_id: str) -> None:
    """Stage B: buy at the ask, sell at the bid, from the quotes standing when the orders would arrive."""
    folder = x.system.research.runs_dir / run_id
    trades = pd.read_parquet(folder / "trades.parquet")
    q = pd.read_parquet(folder / "nbbo.parquet").pivot(index="trade", columns="side", values=["bid", "ask"])
    q = q.astype(float).reindex(range(len(trades)))
    bid, ask = q["bid"], q["ask"]
    ok = (bid > 0).all(axis=1) & (ask > bid).all(axis=1)
    fee = RULES.sale_fee_dollars / (RULES.equity * RULES.weight)
    mid = (bid + ask) / 2
    gross = mid["exit"] / mid["entry"] - 1
    out = trades.reset_index(drop=True)
    out["label_gross"] = out["ret"] + out["cost"]
    out["quote_gross"] = gross
    out["cost"] = (gross - (bid["exit"] / ask["entry"] - 1) + fee).to_numpy()
    print(f"{int(ok.sum())} of {len(out)} trades with two usable quotes; the rest earn 0")
    both = out[ok]
    print(f"gross bps a trade: IEX label {both['label_gross'].mean() / BPS:.2f}, quote midpoints "
          f"{both['quote_gross'].mean() / BPS:.2f}; cost {both['cost'].mean() / BPS:.2f}")  # fmt: skip
    spy = spy_returns(x)
    result = {}
    for k in (1.0, 2.0):
        out["ret"] = (out["quote_gross"] - k * out["cost"]).where(ok, 0.0)
        daily = (out["ret"] * out["weight"]).groupby(out["session"]).sum()
        result[f"{k:g}x"] = summarize(daily.reindex(spy.index, fill_value=0.0), out, spy)
    (folder / "nbbo_summary.json").write_text(json.dumps(clean(result), indent=2), encoding="utf-8")
    print(json.dumps(clean(result), indent=2))


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("count", "run"):
        sub.add_parser(name)
    for name in ("quotes", "fills"):
        sub.add_parser(name).add_argument("run_id")
    args = parser.parse_args()
    if args.command == "quotes":
        fetch_quotes(load_system_config(), args.run_id)
        return 0
    x = load()
    if args.command == "count":
        for name in VARIANTS:
            count(x, name)
    elif args.command == "run":
        for name in VARIANTS:
            run(x, name)
    else:
        fills(x, args.run_id)
    return 0


if __name__ == "__main__":
    sys.exit(main())
