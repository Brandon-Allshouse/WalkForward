"""One market moves first, a related one follows (journal 2026-12-22-lead-lag). Four rules, one version each.

Run with the main checkout as the working directory (it holds `data/`, `experiments/` and the keys):

    python <this script> check            # made-up data, answers by hand; no files, no network
    python <this script> fetch            # resumable, 60 calls a minute: bitcoin, four stocks, real spreads
    python <this script> count            # offline: signals, coverage, costs; prints no return
    python <this script> study [run id]   # offline, registered once; an id completes an interrupted run

`fetch` only reads market data up to END: no orders.
"""

import importlib.util
import sys
from collections.abc import Callable, Iterable
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from walkforward.data.bars import NY, Feed, Timeframe
from walkforward.data.calendar import MarketCalendar
from walkforward.data.ratelimit import IntervalLimiter
from walkforward.data.sources.alpaca import DATA_URL, AlpacaHttp
from walkforward.research.spread_estimates import quoted_half_spread
from walkforward.secrets import load_secrets

_spec = importlib.util.spec_from_file_location(
    "six", Path(__file__).with_name("2026-12-22-six-intraday-ideas.py")
)
assert _spec is not None
assert _spec.loader is not None
six = importlib.util.module_from_spec(_spec)
sys.modules["six"] = six
_spec.loader.exec_module(six)

first = six.rule.first
FOLDER = Path("data/lead_lag")
END = date(2026, 6, 18)
DRIVERS = [("GLD", "GDX"), ("SMH", "QQQ"), ("SMH", "XLK"), ("TLT", "XLU"), ("TLT", "KRE")]
INDUSTRY = [("SPY", "IWM"), ("XLE", "XOP"), ("XLF", "KRE"), ("XLV", "XBI"), ("XLY", "XRT")]
STOCKS = ["COIN", "MARA", "MSTR", "RIOT"]
FUND_START, FUND_HALF = date(2016, 7, 1), "2021-07-01"
COIN_START, COIN_HALF, COIN_WARM = date(2021, 7, 1), "2024-01-01", date(2021, 4, 1)
# minutes after the open. Funds: signal from the trades before 10:30, minute 10:30 skipped, bought at 10:31.
SIGNAL, ENTRY, LATE = 60, 61, 5  # LATE: a price may come from up to five minutes after ENTRY
# bitcoin rules: signal at 09:45, the bar from 09:45 to 09:50 skipped, bought at 09:50
COIN_SIGNAL, COIN_ENTRY, BAR = 15, 20, 5
MOVE = 0.01
WINDOW, ENOUGH = 60, 40
MIN_T, CONTROL_T, FLOOR, FEE = 2.5, 2.0, 0.5e-4, 0.1e-4
TRADES_AHEAD, BLOCK, DRAWS, SEED = 50, 5, 10_000, 20261222
CALLS_PER_MINUTE, MOST_CALLS, LIMIT, WIDEST = 60, 1_900, 10_000, 2_000.0
SPREAD_FUNDS = ["GDX", "IWM", "KRE", "PSQ", "QQQ", "XBI", "XLK", "XLU", "XOP", "XRT"]
MINUTE = pd.Timedelta(minutes=1)
Grid = dict[str, np.ndarray]


# ---------------------------------------------------------------- the rule
def rolled(x: np.ndarray, how: Callable[[Any], Any]) -> np.ndarray:
    """A statistic of the WINDOW sessions before each one, never of the session itself."""
    return np.asarray(how(pd.Series(x).rolling(WINDOW, min_periods=ENOUGH)).shift(1), dtype=float)


def push_and_gap(leader: np.ndarray, follower: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """What the leader's move is worth for the follower (beta times it), and what of it is still missing.
    Both in units of their own usual size over the sessions before."""
    ok = np.isfinite(leader) & np.isfinite(follower)
    x, y = np.where(ok, leader, np.nan), np.where(ok, follower, np.nan)
    mx, my = rolled(x, lambda r: r.mean()), rolled(y, lambda r: r.mean())
    beta = (rolled(x * y, lambda r: r.mean()) - mx * my) / (rolled(x * x, lambda r: r.mean()) - mx**2)
    push = beta * x
    gap = push - y
    return push / rolled(push, lambda r: r.std()), gap / rolled(gap, lambda r: r.std())


def pick(push: np.ndarray, gap: np.ndarray) -> np.ndarray:
    """Pairs by sessions. The pair whose smaller number is largest, both above zero; -1: none."""
    score = np.minimum(push, gap)
    score = np.where(np.isfinite(score) & (score > 0), score, -np.inf)
    return np.where(np.isfinite(score.max(axis=0)), score.argmax(axis=0), -1)


def first_price(prices: np.ndarray, start: int, late: int) -> np.ndarray:
    """First price from column `start` on, at most `late` columns later; NaN if none."""
    window = prices[:, start : start + late + 1]
    known = np.isfinite(window)
    found = window[np.arange(len(window)), known.argmax(axis=1)]
    return np.where(known.any(axis=1), found, np.nan)


def last_price(g: Grid, length: np.ndarray) -> np.ndarray:
    """Open of the session's last bar, or the last trade before it."""
    n = np.arange(len(length))
    before = pd.DataFrame(g["close"]).ffill(axis=1).to_numpy()[n, length - 2]
    out = g["open"][n, length - 1]
    return np.where(np.isfinite(out), out, before)


def session_close(g: Grid, length: np.ndarray) -> np.ndarray:
    return np.asarray(pd.DataFrame(g["close"]).ffill(axis=1).to_numpy()[np.arange(len(length)), length - 1])


def grid(bars: pd.DataFrame, days: list[date], opens: dict[date, pd.Timestamp], length: np.ndarray,
         size: int = 1) -> Grid:  # fmt: skip
    """Session by bar (of `size` minutes from the open) arrays of open and close; NaN where nothing traded."""
    at = pd.DatetimeIndex(bars["timestamp"])
    row = pd.Series(range(len(days)), days).reindex(at.tz_convert(NY).date).to_numpy(dtype=float)
    started = pd.DatetimeIndex([opens[d] for d in days])
    known = np.isfinite(row)
    r = row[known].astype(int)
    minute = np.asarray((at[known] - started[r]) // MINUTE)
    column = minute // size
    inside = (minute >= 0) & (column < length[r])
    out = {}
    for k in ("open", "close"):
        out[k] = np.full((len(days), 390 // size), np.nan)
        out[k][r[inside], column[inside]] = bars[k].to_numpy(dtype=float)[known][inside]
    return out


def base(close: np.ndarray, days: list[date], actions: pd.DataFrame) -> np.ndarray:
    """The last session's close in today's shares and without today's dividend: both are known before."""
    out = np.concatenate([[np.nan], close[:-1]])
    where = {d: i for i, d in enumerate(days)}
    for a in actions.itertuples():
        i = where.get(a.ex_date)
        if i is not None:
            out[i] = out[i] / a.ratio if a.kind == "split" else out[i] - a.amount
    return out


def bitcoin_moves(close: pd.Series, opens: list[pd.Timestamp], closes: list[pd.Timestamp]) -> np.ndarray:
    """Bitcoin from the last session's close to COIN_SIGNAL minutes after the open. `close` is indexed by the
    start of its five-minute bars, so the bar that starts five minutes earlier ends at the moment asked."""
    step = pd.Timedelta(minutes=BAR)
    now = close.reindex([t + COIN_SIGNAL * MINUTE - step for t in opens]).to_numpy(dtype=float)
    then = close.reindex([t - step for t in closes[:-1]]).to_numpy(dtype=float)
    return np.asarray(now / np.concatenate([[np.nan], then]) - 1)


# ---------------------------------------------------------------- data
def months() -> list[str]:
    return [str(m) for m in pd.period_range(COIN_WARM, END, freq="M")]


def missing_files() -> list[Path]:
    wanted = [FOLDER / f"{k}-{m}.parquet" for m in months() for k in ("bitcoin", "stocks")]
    wanted += [FOLDER / f"spreads-{d}.parquet" for d in spread_days(MarketCalendar())]
    return [f for f in wanted if not f.exists()]


def spread_days(calendar: MarketCalendar) -> dict[date, list[str]]:
    """The 10th of the month or the next session: funds in January and July, stocks every quarter."""
    out = {}
    for year in range(2016, 2027):
        for month in (1, 4, 7, 10):
            start = date(year, month, 10)
            if not FUND_START <= start <= END:
                continue
            names = (SPREAD_FUNDS if month in (1, 7) else []) + (STOCKS if start >= COIN_START else [])
            if names:
                out[calendar.sessions(start, date(year, month, 20))[0]] = names
    return out


def write(frame: pd.DataFrame, path: Path) -> None:
    partial = path.with_suffix(".partial")
    frame.to_parquet(partial, index=False)
    partial.replace(path)  # a stopped run leaves no half file


def bars_of(http: AlpacaHttp, url: str, params: dict[str, Any]) -> pd.DataFrame:
    rows = [
        {"timestamp": b["t"], "symbol": s, "open": float(b["o"]), "close": float(b["c"])}
        for page in http.pages(url, params)
        for s, bars in (page.get("bars") or {}).items()
        for b in bars
    ]
    if not rows:
        raise SystemExit(f"no bars at all from {params['start']}")
    d = pd.DataFrame(rows)
    return d.assign(timestamp=pd.to_datetime(d["timestamp"], utc=True))


def half_spread(http: AlpacaHttp, symbol: str, start: pd.Timestamp) -> float:
    """Time-weighted half-spread of the consolidated quotes in the 30 seconds from `start`, in bps."""
    end = start + pd.Timedelta(seconds=30)
    query = {"start": start.isoformat(), "end": end.isoformat(), "feed": "sip", "limit": LIMIT}
    raw = http.get(f"{DATA_URL}/v2/stocks/{symbol}/quotes", query).get("quotes") or []
    q = pd.DataFrame(raw, columns=["t", "bp", "ap"])
    at = (pd.to_datetime(q["t"], utc=True, format="ISO8601") - start).dt.total_seconds()
    until = float(at.iloc[-1]) if len(q) == LIMIT else 30.0  # cut by the limit
    return float(quoted_half_spread(at, q["bp"], q["ap"], until, WIDEST).mean_bps)


def fetch() -> None:
    keys, calendar = load_secrets(), MarketCalendar()
    limiter = IntervalLimiter(CALLS_PER_MINUTE / 60)
    http = AlpacaHttp(keys.require("alpaca_api_key"), keys.require("alpaca_secret_key"),
                      limiter=limiter, retries=6, timeout=60)  # type: ignore[arg-type]  # fmt: skip
    FOLDER.mkdir(parents=True, exist_ok=True)
    before = sum(int(p.read_text(encoding="utf-8")) for p in FOLDER.glob("calls-*.txt"))
    log = FOLDER / f"calls-{pd.Timestamp.now(tz='UTC'):%Y%m%d%H%M%S}.txt"

    def spent() -> None:
        log.write_text(str(http.calls), encoding="utf-8")
        if before + http.calls > MOST_CALLS:
            raise SystemExit(f"{before + http.calls} calls: more than planned, stopped")

    for m in months():
        last = min(pd.Period(m).end_time.date(), END)
        common = {"timeframe": "5Min", "limit": LIMIT, "sort": "asc", "start": f"{m}-01T00:00:00Z",
                  "end": f"{last}T23:59:59Z"}  # fmt: skip
        jobs = (
            ("bitcoin", "/v1beta3/crypto/us/bars", {"symbols": "BTC/USD"}),
            ("stocks", "/v2/stocks/bars",
             {"symbols": ",".join(STOCKS), "feed": "sip", "adjustment": "split"}),
        )  # fmt: skip
        for kind, url, extra in jobs:
            path = FOLDER / f"{kind}-{m}.parquet"
            if not path.exists():
                write(bars_of(http, DATA_URL + url, {**common, **extra}), path)
                spent()
        print(m, http.calls, "calls", flush=True)
    for d, names in spread_days(calendar).items():
        path = FOLDER / f"spreads-{d}.parquet"
        if path.exists():
            continue
        opened, closed = (pd.Timestamp(x) for x in calendar.open_close(d))
        rows = []
        for s in names:
            minute = COIN_ENTRY if s in (*STOCKS, "PSQ") else ENTRY
            left = BAR if s in STOCKS else 1
            rows.append({"day": str(d), "symbol": s, "buy": half_spread(http, s, opened + minute * MINUTE),
                         "sell": half_spread(http, s, closed - left * MINUTE)})  # fmt: skip
        write(pd.DataFrame(rows), path)
        spent()
    print(before + http.calls, "calls in all;", len(missing_files()), "files left")


def costs() -> pd.DataFrame:
    """Mean measured half-spread by symbol, at the times the rules trade, as fractions."""
    d = pd.concat([pd.read_parquet(f) for f in sorted(FOLDER.glob("spreads-*.parquet"))])
    half = (d.groupby("symbol")[["buy", "sell"]].mean() / 1e4).clip(lower=FLOOR)
    return half.assign(sell=half["sell"] + FEE)


class Data:
    """Moves until the signal and returns of the minutes held, for every symbol and session."""

    def __init__(self, coins: bool) -> None:
        self.market = six.more.Market()
        self.days: list[date] = list(self.market.days)
        self.index = pd.DatetimeIndex(self.days)
        self.length = self.market.length
        names = sorted({s for p in (*DRIVERS, *INDUSTRY) for s in p} | {"SPY"})
        actions = self.market.ctx.actions.read(names)
        actions = actions[actions["ex_date"] <= END]
        self.move: dict[str, np.ndarray] = {}
        self.held: dict[str, np.ndarray] = {}
        self.skipped: dict[str, np.ndarray] = {}
        for s in names:
            g = self.grid_of(s)
            before = base(session_close(g, self.length), self.days, actions[actions["symbol"] == s])
            at_signal = first_price(g["close"][:, ::-1], 390 - SIGNAL, 2)  # the last trade before 10:30
            self.move[s] = at_signal / before - 1
            bought, sold = first_price(g["open"], ENTRY, LATE), last_price(g, self.length)
            self.held[s] = sold / bought - 1
            self.skipped[s] = bought / at_signal - 1
            if s == "QQQ":  # rule 3 buys earlier
                self.held["QQQ early"] = sold / first_price(g["open"], COIN_ENTRY, LATE) - 1
        self.coin_days = self.index >= pd.Timestamp(COIN_WARM)
        if coins:
            self.read_coins()

    def grid_of(self, symbol: str) -> Grid:
        bars = self.market.ctx.cache.get_bars(
            [symbol], self.days[0], END, Timeframe.MIN1, feed=Feed.SIP, offline=True
        )
        return grid(bars.reset_index(), self.days, self.market.opens, self.length)

    def spread(self, short: np.ndarray) -> np.ndarray:
        """From the sessions of the bitcoin data to all sessions."""
        out = np.full(len(self.days), np.nan)
        out[self.coin_days] = short
        return out

    def read_coins(self) -> None:
        days = [d for d, on in zip(self.days, self.coin_days, strict=True) if on]
        calendar = self.market.ctx.calendar
        hours = [calendar.open_close(d) for d in days]
        opens, closes = ([pd.Timestamp(h[i]) for h in hours] for i in (0, 1))
        b = pd.concat([pd.read_parquet(FOLDER / f"bitcoin-{m}.parquet") for m in months()])
        close = b.drop_duplicates("timestamp").set_index("timestamp")["close"].sort_index()
        self.move["BTC"] = self.spread(bitcoin_moves(close, opens, closes))
        step = pd.Timedelta(minutes=BAR)
        start = close.reindex([t + COIN_ENTRY * MINUTE - step for t in opens]).to_numpy(dtype=float)
        end = close.reindex([t - 2 * step for t in closes]).to_numpy(dtype=float)
        self.held["BTC"] = self.spread(end / start - 1)
        every = pd.concat([pd.read_parquet(FOLDER / f"stocks-{m}.parquet") for m in months()])
        length = self.length[self.coin_days] // BAR
        started = dict(zip(days, opens, strict=True))
        for s in STOCKS:
            g = grid(every[every["symbol"] == s], days, started, length, BAR)
            at_signal = g["close"][:, COIN_SIGNAL // BAR - 1]
            before = np.concatenate([[np.nan], session_close(g, length)[:-1]])  # split-adjusted by the vendor
            bought = g["open"][:, COIN_ENTRY // BAR]
            self.move[s] = self.spread(at_signal / before - 1)
            self.held[s] = self.spread(last_price(g, length) / bought - 1)
            self.skipped[s] = self.spread(bought / at_signal - 1)


def chosen(data: Data, pairs: list[tuple[str, str]], needed: float = -np.inf) -> np.ndarray:
    """Which pair to buy on each session (-1: none), from the moves until the signal only."""
    both = [push_and_gap(data.move[a], data.move[b]) for a, b in pairs]
    which = pick(np.array([p for p, _ in both]), np.array([g for _, g in both]))
    leaders = np.array([data.move[a] for a, _ in pairs])
    moved = leaders[np.maximum(which, 0), np.arange(leaders.shape[1])]
    return np.where((which >= 0) & (moved >= needed), which, -1)


def rules(data: Data, coins: bool) -> dict[str, tuple[np.ndarray, list[str]]]:
    """For each rule the pick by session and the names it picks from."""
    out = {
        "1 driver": (chosen(data, DRIVERS), [b for _, b in DRIVERS]),
        "2 industry": (chosen(data, INDUSTRY), [b for _, b in INDUSTRY]),
    }
    if coins:
        fell = np.nan_to_num(data.move["BTC"]) <= -MOVE
        out["3 bitcoin falls"] = (np.where(fell, 0, -1), ["PSQ"])
        pairs = [("BTC", s) for s in STOCKS]
        out["4 crypto stock AGGRESSIVE"] = (chosen(data, pairs, MOVE), STOCKS)
    return out


def period(name: str) -> tuple[date, str]:
    return (FUND_START, FUND_HALF) if name[0] in "12" else (COIN_START, COIN_HALF)


# ---------------------------------------------------------------- counting, without any return
def count() -> None:
    coins = not missing_files()
    data = Data(coins)
    for name, (which, names) in rules(data, coins).items():
        start, half = period(name)
        use = data.index >= pd.Timestamp(start)
        on, days = which[use], data.index[use]
        known = np.array([np.isfinite(data.held["QQQ early" if s == "PSQ" else s][use]) for s in names])
        filled = (on >= 0) & known[np.maximum(on, 0), np.arange(len(on))]
        years = pd.Series(filled).groupby(days.year).sum().to_dict()
        print(f"{name}: {len(on)} sessions, {(on >= 0).sum()} signals, {filled.sum()} with prices, "
              f"{252 * filled.mean():.0f} a year; halves {filled[days < half].sum()}, "
              f"{filled[days >= half].sum()}")  # fmt: skip
        print("   by year", years)
        print("   by name", {f"{i} {s}": int((on == i).sum()) for i, s in enumerate(names)})
    use = data.index >= pd.Timestamp(FUND_START)
    either = (chosen(data, DRIVERS) >= 0) | (chosen(data, INDUSTRY) >= 0)
    print(f"rule 1 or 2 has a signal on {either[use].mean():.0%} of sessions")
    lost = {s: int(np.isnan(m[use]).sum()) for s, m in data.move.items() if s not in ("BTC", *STOCKS)}
    print("fund sessions without a price at the signal", lost)
    print("without a price at the purchase", {s: int(np.isnan(x[use]).sum()) for s, x in data.skipped.items()
                                              if s not in STOCKS})  # fmt: skip
    if coins:
        use = data.index >= pd.Timestamp(COIN_START)
        print("bitcoin rules, no signal price",
              {s: int(np.isnan(data.move[s][use]).sum()) for s in ("BTC", *STOCKS)})  # fmt: skip
        print("half-spreads, bps\n", (1e4 * costs()).round(2).T.to_string())
    else:
        print(len(missing_files()), "files not fetched yet: rules 3 and 4 and the spreads are not counted")


# ---------------------------------------------------------------- the verdict
def loses_half(r: np.ndarray) -> float:
    """Chance that the account is ever at half or less within TRADES_AHEAD trades, blocks of BLOCK."""
    rng = np.random.default_rng(SEED)
    starts = rng.integers(0, len(r), size=(DRAWS, TRADES_AHEAD // BLOCK))
    at = ((starts[:, :, None] + np.arange(BLOCK)) % len(r)).reshape(DRAWS, -1)
    return float((np.cumprod(1 + r[at], axis=1).min(axis=1) <= 0.5).mean())


def intercept(y: pd.Series, x: pd.Series) -> tuple[float, float]:
    """What is left beyond the market's own move in the same minutes: mean and t."""
    m = np.column_stack([np.ones(len(y)), x.to_numpy(dtype=float)])
    left = np.linalg.lstsq(m, y.to_numpy(dtype=float), rcond=None)[0][0]
    return float(left), float(first.newey_west(y.to_numpy(dtype=float), m)[0])


def judge(
    d: pd.DataFrame, half: str, spy: pd.Series, hedge: bool
) -> tuple[dict[str, float], dict[str, bool]]:
    """`d`: a row a session with gross, 1x, 2x, on, usual, market and skipped."""
    on, early = d[d["on"]], d.index < half
    beyond = on["gross"] - on["usual"]
    one, two = first.compare(d["1x"], spy), first.compare(d["2x"], spy)
    cost = (on["gross"] - on["1x"]).mean()
    row = {
        "trades": len(on), "a_year": 252 * d["on"].mean(), "skipped_bps": 1e4 * on["skipped"].mean(),
        "gross_bps": 1e4 * on["gross"].mean(), "cost_bps": 1e4 * cost,
        "net_bps": 1e4 * on["1x"].mean(), "net_t": first.mean_t(on["1x"]), "net2_bps": 1e4 * on["2x"].mean(),
        "early_bps": 1e4 * on.loc[on.index < half, "1x"].mean(),
        "late_bps": 1e4 * on.loc[on.index >= half, "1x"].mean(),
        "beyond_bps": 1e4 * beyond.mean(), "beyond_t": first.mean_t(beyond),
        "won": (on["1x"] > 0).mean(), "year_pct": 252e2 * d["1x"].mean(),
        "sharpe": one["sharpe"], "sharpe_2x": two["sharpe"], "spy_sharpe": one["spy_sharpe"],
        "paired_t": one["paired_t"], "worst_day_pct": 100 * d["1x"].min(),
        "drawdown_pct": 100 * first.max_drawdown((1 + d["1x"]).cumprod()),
        "loses_half": loses_half(on["1x"].to_numpy()),
        "loses_half_no_edge": loses_half((on["1x"] - on["1x"].mean()).to_numpy()),
    }  # fmt: skip
    checks = {
        "net_t": row["net_t"] >= MIN_T,
        "net_2x": row["net2_bps"] > 0,
        "both_halves": min(d["1x"][early].mean(), d["1x"][~early].mean()) > 0,
        "beyond_same_fund": row["beyond_t"] >= CONTROL_T,
    }
    if hedge:
        left, t = intercept(on["gross"], on["market"])
        row |= {"beyond_market_bps": 1e4 * left, "beyond_market_t": t}
        checks["beyond_market"] = t >= CONTROL_T
    checks["beats_spy"] = row["sharpe"] > row["spy_sharpe"] and row["paired_t"] >= CONTROL_T
    return row, checks


def study(run: str) -> None:
    left = missing_files()
    if left:
        raise SystemExit(f"{len(left)} files are not fetched yet, first {left[0]}")
    data, half_spreads = Data(True), costs()
    data.held["PSQ"], data.skipped["PSQ"] = -data.held["QQQ early"], np.full(len(data.days), np.nan)
    total = data.market.total("SPY")
    rows, checks, series, tables = {}, {}, {}, {}
    for name, (which, names) in rules(data, True).items():
        start, half = period(name)
        use = data.index >= pd.Timestamp(start)
        at, n = np.maximum(which, 0), np.arange(len(which))
        returns = np.array([data.held[s] for s in names])
        usual = np.array([np.nanmean(data.held[s][use]) for s in names])
        paid = half_spreads.loc[names].mean(axis=1).to_numpy()
        d = six.frame(returns[at, n], which >= 0, paid[at], usual[at])
        market = data.held["BTC" if name[0] == "4" else "SPY"]
        d["market"], d["skipped"] = market, np.array([data.skipped[s] for s in names])[at, n]
        d["name"] = np.where(d["on"], np.array(names)[at], "")
        d = d[use].set_axis(data.index[use])
        d["market"] = d["market"].fillna(0.0)
        rows[name], own = judge(d, half, total.reindex(d.index), name[0] != "3")
        checks |= {f"{name}: {k}": bool(v) for k, v in own.items()}
        key = "lead_lag_" + name.replace(" ", "_").lower()
        series[key], tables[key] = d["1x"], d.rename(index=str).rename_axis("session")
    main = "lead_lag_1_driver"
    config = {
        "journal": "2026-12-22-lead-lag", "drivers": DRIVERS, "industry": INDUSTRY, "stocks": STOCKS,
        "signal": SIGNAL, "entry": ENTRY, "coin_signal": COIN_SIGNAL, "coin_entry": COIN_ENTRY,
        "move": MOVE, "window": WINDOW, "min_t": MIN_T, "floor": FLOOR, "fee": FEE, "end": str(END),
    }  # fmt: skip
    daily = tables[main].set_index(pd.DatetimeIndex(tables[main].index))
    others = {k: v for k, v in series.items() if k != main}
    first.register(main, "intraday:lead_lag", config, {"rows": rows}, checks, daily, others, tables,
                   tables[main], run_id=run)  # fmt: skip
    print(pd.DataFrame(rows).round(2).to_string())
    for name in rows:
        own = {k.split(": ")[1]: v for k, v in checks.items() if k.startswith(name)}
        alone = own.pop("beats_spy")
        print(name, "passes" if all(own.values()) else "fails", own, "beats SPY alone:", alone)


# ---------------------------------------------------------------- made-up data
def check_signal() -> None:
    n, rng = 120, np.random.default_rng(1)
    x = rng.normal(0, 0.01, n)
    y = 2 * x + rng.normal(0, 0.002, n)
    x[-1], y[-1] = 0.02, 0.01  # worth about 0.04, only 0.01 of it came
    push, gap = push_and_gap(x, y)
    past = slice(n - 1 - WINDOW, n - 1)
    beta = np.cov(x[past], y[past], bias=True)[0, 1] / x[past].var()
    gaps = []
    for i in range(WINDOW, n):
        a, b = x[i - WINDOW : i], y[i - WINDOW : i]
        gaps.append(np.cov(a, b, bias=True)[0, 1] / a.var() * x[i] - y[i])
    # the scale also uses the sessions with 40 to 59 before them; from session 119 back it needs 59 to 118
    early = np.cov(x[:59], y[:59], bias=True)[0, 1] / x[:59].var() * x[59] - y[59]
    assert np.isclose(gap[-1], (beta * 0.02 - 0.01) / np.std([early, *gaps[:-1]], ddof=1))
    assert push[-1] > 0
    assert np.isnan(push[:ENOUGH]).all()
    for cut in (90, 100, 119):  # what comes later changes nothing before
        later_x, later_y = x.copy(), y.copy()
        later_x[cut + 1 :], later_y[cut + 1 :] = 9.0, -9.0
        again = push_and_gap(later_x, later_y)
        assert np.array_equal(again[0][: cut + 1], push[: cut + 1], equal_nan=True)
        assert np.array_equal(again[1][: cut + 1], gap[: cut + 1], equal_nan=True)
    p = np.array([[1.0, 2.0, -1.0, np.nan], [3.0, 0.5, 2.0, 1.0]])
    q = np.array([[2.0, 1.5, 3.0, 1.0], [0.5, 4.0, -0.1, 0.2]])
    assert pick(p, q).tolist() == [0, 0, -1, 1]


def check_prices() -> None:
    calendar = MarketCalendar()
    # Friday, then Monday after the clocks changed; the half-day after Thanksgiving, then Monday
    days = [date(2024, 3, 8), date(2024, 3, 11), date(2023, 11, 24), date(2023, 11, 27)]
    hours = [calendar.open_close(d) for d in days]
    opens, closes = ([pd.Timestamp(h[i]) for h in hours] for i in (0, 1))
    length = np.array([(b - a) // MINUTE for a, b in zip(opens, closes, strict=True)])
    assert length.tolist() == [390, 390, 210, 390]

    def utc(texts: Iterable[str]) -> pd.DatetimeIndex:
        return pd.DatetimeIndex([pd.Timestamp(t, tz="UTC") for t in texts])

    bitcoin = pd.Series(
        [100.0, 7.0, 103.0, 7.0, 200.0, 7.0, 190.0, 7.0],
        utc(["2024-03-08 20:55", "2024-03-08 21:00", "2024-03-11 13:40", "2024-03-11 13:45",
             "2023-11-24 17:55", "2023-11-24 18:00", "2023-11-27 14:40", "2023-11-27 14:45"]),
    )  # fmt: skip
    # 16:00 in winter is 21:00 UTC, 09:45 in summer 13:45; a half-day ends at 18:00 UTC
    assert np.isclose(bitcoin_moves(bitcoin, opens[:2], closes[:2])[1], 0.03)
    assert np.isclose(bitcoin_moves(bitcoin, opens[2:], closes[2:])[1], -0.05)

    bars = pd.DataFrame({
        "timestamp": utc(["2024-03-11 13:29", "2024-03-11 13:30", "2024-03-11 14:29", "2024-03-11 14:30",
                          "2024-03-11 14:32", "2024-03-11 19:59", "2024-03-11 20:00",
                          "2023-11-24 17:58", "2023-11-24 18:00"]),
        "open": [1.0, 10.0, 11.0, 50.0, 12.0, 15.0, 99.0, 20.0, 99.0],
        "close": [1.0, 10.5, 11.5, 60.0, 12.5, 16.0, 99.0, 21.0, 99.0],
    })  # fmt: skip
    g = grid(bars, days, dict(zip(days, opens, strict=True)), length)
    assert g["open"][1, 0] == 10
    assert g["close"][1, 59] == 11.5  # 10:29, the last minute before the signal
    assert first_price(g["close"][:, ::-1], 390 - SIGNAL, 2)[1] == 11.5
    assert first_price(g["open"], ENTRY, LATE)[1] == 12  # nothing at 10:31, bought at 10:32, never at 10:30
    assert last_price(g, length)[1] == 15  # open of 15:59
    assert last_price(g, length)[2] == 21  # half-day: nothing at 12:59, so the trade of 12:58
    assert session_close(g, length)[1:3].tolist() == [16, 21]
    assert np.isnan(first_price(g["open"], ENTRY, LATE)[0])
    fives = grid(bars[:2], days, dict(zip(days, opens, strict=True)), length // BAR, BAR)
    assert fives["open"].shape == (4, 78)
    assert fives["open"][1, 0] == 10
    known = pd.DataFrame({"ex_date": [days[1], days[3]], "kind": ["split", "dividend"], "ratio": [2.0, 1.0],
                          "amount": [0.0, 0.5]})  # fmt: skip
    assert np.allclose(base(np.array([40.0, 1.0, 21.0, 1.0]), days, known)[[1, 3]], [20, 20.5])
    assert spread_days(calendar)[date(2021, 7, 12)] == [*SPREAD_FUNDS, *STOCKS]


def check_result() -> None:
    d = six.frame(np.array([0.02, 0.01, np.nan]), np.array([True, False, True]), np.array([2e-4, 1e-4, 1e-4]),
                  np.zeros(3))  # fmt: skip
    assert np.allclose(d["1x"], [0.0196, 0, 0])  # not traded without a signal or without a price
    assert np.allclose(d["2x"], [0.0192, 0, 0])
    assert loses_half(np.full(20, 0.01)) == 0
    assert loses_half(np.full(20, -0.014)) == 1  # 0.986 to the 50th is 0.494
    assert loses_half(np.full(20, -0.013)) == 0  # 0.987 to the 50th is 0.520
    x = pd.Series(np.random.default_rng(2).normal(0, 0.01, 300))
    left, _ = intercept(0.001 + 2 * x, x)
    assert np.isclose(left, 0.001)
    rng, days = np.random.default_rng(3), pd.bdate_range("2020-01-01", periods=400)
    gross = rng.normal(0.003, 0.005, 400)
    d = six.frame(gross, np.arange(400) % 2 == 0, 1e-4, np.zeros(400)).set_axis(days)
    d["market"], d["skipped"] = rng.normal(0, 0.01, 400), 0.0
    row, checks = judge(d, "2020-10-01", pd.Series(rng.normal(0, 0.01, 400), days), True)
    assert row["trades"] == 200
    assert np.isclose(row["cost_bps"], 2)
    assert np.isclose(row["net_bps"], 1e4 * gross[::2].mean() - 2)
    assert all(v for k, v in checks.items() if k != "beats_spy")


def check_fetch() -> None:
    """The two readers against a stand-in for the API."""

    class Fake:
        def pages(self, _url: str, _params: dict[str, Any]) -> list[dict[str, Any]]:
            bar = {"t": "2024-03-11T13:30:00Z", "o": 1, "c": 2}
            return [{"bars": {"A": [bar]}}, {"bars": {"B": [bar, bar]}}]

        def get(self, _url: str, _query: dict[str, Any]) -> dict[str, Any]:
            return {"quotes": [{"t": "2024-03-11T13:30:00Z", "bp": 99.0, "ap": 101.0},
                               {"t": "2024-03-11T13:30:15Z", "bp": 98.0, "ap": 102.0}]}  # fmt: skip

    fake: Any = Fake()
    bars = bars_of(fake, "", {"start": ""})
    assert bars["symbol"].tolist() == ["A", "B", "B"]
    assert bars["timestamp"].iloc[0] == pd.Timestamp("2024-03-11 13:30", tz="UTC")
    assert np.isclose(half_spread(fake, "A", pd.Timestamp("2024-03-11 13:30", tz="UTC")), 150)


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "check":
        check_signal()
        check_prices()
        check_result()
        check_fetch()
        print("ok")
    elif command == "study":
        study(sys.argv[2] if len(sys.argv) > 2 else "")
    elif command in ("fetch", "count"):
        {"fetch": fetch, "count": count}[command]()
    else:
        raise SystemExit(__doc__)
