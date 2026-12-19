"""Intraday-entry inputs: session points, the entry window, candidates, sparse minute bars, market volume."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from tests.data.mock_api import MockApi, config_for, make_context
from tests.engine.conftest import CAL, daily, minutes, sessions
from walkforward.config import RunConfig, load_system_config
from walkforward.data import service
from walkforward.data.bars import Feed, Timeframe
from walkforward.data.corporate_actions import CacheMissError
from walkforward.engine.dataview import MARKET_VOLUME
from walkforward.research import intraday_entry as ie
from walkforward.research import runner
from walkforward.strategies.base import ADJ_FACTOR, AUCTION, CLOSE, SESSION_POINT, StrategyEnv

REPO_ROOT = Path(__file__).resolve().parents[2]
D = sessions(date(2024, 1, 2), 8)
NY = "America/New_York"


def run_config(**kw: object) -> RunConfig:
    fields: dict[str, object] = {
        "name": "xe",
        "strategy": "xs_reversal_entry",
        "params": {"lookback_sessions": 1, "n_long": 1, "entry_minutes": 15},
        "symbols": "universe",
        "start": D[2],
        "end": D[-1],
        "intraday_entry": {"minutes": 30, "scale_lookback": 1},
        **kw,
    }
    return RunConfig.model_validate(fields)


def universe(symbols: list[str], day: date = D[0]) -> pd.DataFrame:
    return pd.DataFrame(
        {"effective_date": [day] * len(symbols), "decision_date": [day] * len(symbols),
         "rank": range(1, len(symbols) + 1), "symbol": symbols, "dollar_volume": 1e9, "close": 50.0}
    )  # fmt: skip


def daily_bars() -> pd.DataFrame:
    # A falls on D[1] and D[4] (picked for D[2] and D[5]); B falls on the other sessions.
    a = [50.0, 45.0, 46.0, 47.0, 40.0, 41.0, 42.0, 43.0]
    b = [50.0, 50.0, 45.0, 40.0, 41.0, 37.0, 33.0, 30.0]
    out = pd.concat([daily("A", D, [x + 1 for x in a], a, volume=3e6), daily("B", D, b, b, volume=2e6)])
    out[ADJ_FACTOR] = 0.5
    return out


def test_session_points_hand_computed() -> None:
    bars = daily("A", D[:2], [10.0, 12.0], [11.0, 13.0], volume=5e5)
    bars[ADJ_FACTOR] = 0.9
    points = ie.session_points(bars, CAL)
    assert list(points.index.get_level_values("timestamp")) == [
        CAL.open_close(D[0])[0], CAL.open_close(D[0])[1], CAL.open_close(D[1])[0], CAL.open_close(D[1])[1]
    ]  # fmt: skip
    assert list(points[SESSION_POINT]) == [AUCTION, CLOSE, AUCTION, CLOSE]
    for column in ("open", "high", "low", "close", "vwap"):
        assert list(points[column]) == [10.0, 11.0, 12.0, 13.0]
    assert (points["volume"] == 5e5).all()
    assert (points[ADJ_FACTOR] == 0.9).all()
    empty = ie.session_points(bars.iloc[:0], CAL)
    assert empty.empty
    assert SESSION_POINT in empty.columns


def test_session_points_on_a_half_day() -> None:
    half = date(2024, 11, 29)  # the day after Thanksgiving closes at 13:00
    points = ie.session_points(daily("A", [half], [10.0], [11.0]), CAL)
    stamps = pd.DatetimeIndex(points.index.get_level_values("timestamp")).tz_convert(NY)
    assert [t.strftime("%H:%M") for t in stamps] == ["09:30", "13:00"]


def test_entry_window_hand_computed() -> None:
    b = minutes("A", D[0])
    mask = ie.entry_window(b, CAL, 15)
    kept = pd.DatetimeIndex(b[mask].index.get_level_values("timestamp")).tz_convert(NY)
    assert [t.strftime("%H:%M") for t in kept[[0, -1]]] == ["09:31", "09:44"]
    assert mask.sum() == 14
    assert len(ie.entry_window(b.iloc[:0], CAL, 15)) == 0


def test_check_entry_bounds() -> None:
    ie.check_entry_bounds(run_config())
    ie.check_entry_bounds(run_config(intraday_entry=None))  # not an intraday-entry run: nothing to check
    with pytest.raises(ValueError, match="outside the loaded window"):
        ie.check_entry_bounds(run_config(intraday_entry={"minutes": 15}))
    swept = run_config(sweep={"entry_minutes": [5, 40]})
    with pytest.raises(ValueError, match="outside the loaded window"):
        ie.check_entry_bounds(swept)
    with pytest.raises(ValueError, match="no entry_candidates"):
        ie.check_entry_bounds(run_config(strategy="xs_reversal", params={}))


def test_run_config_rules() -> None:
    with pytest.raises(ValueError, match="daily bars"):
        run_config(timeframe="1Min")
    plain = run_config(intraday_entry=None)
    assert "intraday_entry" not in plain.model_dump()  # unset: left out (hashes of older configs unchanged)
    assert run_config().model_dump()["intraday_entry"]["minutes"] == 30


def env() -> StrategyEnv:
    return StrategyEnv(calendar=CAL, universe=universe(["A", "B"]))


def test_candidates_union_over_the_sweep() -> None:
    one = ie.candidates(run_config(), daily_bars(), env())
    assert one == {"A": {D[2], D[5]}, "B": {D[3], D[4], D[6], D[7]}}
    both = ie.candidates(run_config(sweep={"n_long": [1, 2]}), daily_bars(), env())
    assert both["A"] == set(D[2:])
    assert both["B"] == set(D[2:])


class FakeCache:
    """Minute bars for every symbol (bar i opens at 100 + i/100, IEX volume 1,000); daily IEX volume is a
    fixed 1/40 of SIP's for A; B has no IEX daily bars; C has no minute bars."""

    def __init__(self, sip: pd.DataFrame) -> None:
        self.sip = sip
        self.calls: list[tuple[str, str, str]] = []

    def get_bars(
        self, symbols: list[str], start: date, end: date, tf: Timeframe, *, feed: Feed, offline: bool
    ) -> pd.DataFrame:
        (symbol,) = symbols
        self.calls.append((symbol, str(tf), str(feed)))
        days = CAL.sessions(start, end)
        if tf is Timeframe.MIN1:
            if symbol == "C":
                raise CacheMissError("no minutes")
            return pd.concat([minutes(symbol, d, lambda i: 100 + i / 100, volume=1000.0) for d in days])
        sip = self.sip[self.sip.index.get_level_values("symbol") == symbol]
        sip = sip[
            np.isin(pd.DatetimeIndex(sip.index.get_level_values("timestamp")).tz_convert(NY).date, days)
        ]
        if feed is Feed.SIP:
            return sip
        if symbol != "A":
            raise CacheMissError("no iex daily")
        venue = sip.copy()
        venue["volume"] = venue["volume"] / 40
        return venue


def test_entry_bars_sparse_minutes_clock_and_market_volume() -> None:
    sip = daily_bars()
    cache = FakeCache(sip)
    ctx = SimpleNamespace(cache=cache, calendar=CAL)
    bars, added, loaded = ie.entry_bars(ctx, run_config(), sip, env(), D[0], D[-1])  # type: ignore[arg-type]
    assert added == ["SPY"]
    minute_rows = bars[bars[SESSION_POINT].isna()]
    days = pd.DatetimeIndex(minute_rows.index.get_level_values("timestamp")).tz_convert(NY).date
    sym = minute_rows.index.get_level_values("symbol")
    assert sorted(set(days[sym == "A"])) == [D[2], D[5]]  # only A's candidate sessions
    assert sorted(set(days[sym == "SPY"])) == D  # the clock every session
    a = minute_rows.xs("A", level="symbol")
    assert (a[MARKET_VOLUME] == 1000.0 * 40).all()  # the market's volume: IEX x (SIP / IEX daily)
    assert minute_rows.xs("B", level="symbol")[MARKET_VOLUME].isna().all()  # no IEX daily: own volume
    assert minute_rows.xs("SPY", level="symbol")[MARKET_VOLUME].isna().all()
    assert (a[ADJ_FACTOR] == 0.5).all()  # the session's daily factor
    assert (minute_rows.xs("SPY", level="symbol")[ADJ_FACTOR] == 1.0).all()
    assert len(bars[bars[SESSION_POINT] == AUCTION]) == len(sip)
    assert bars.index.is_monotonic_increasing
    assert not bars.index.duplicated().any()
    assert loaded.loc[("A", D[2]), "minute_bars"] == 29
    # Factors and volumes reach back before the first candidate for the scale's lookback.
    assert ("A", "1Day", "iex") in cache.calls
    with pytest.raises(ValueError, match="not an intraday-entry run"):
        ie.entry_bars(ctx, run_config(intraday_entry=None), sip, env(), D[0], D[-1])  # type: ignore[arg-type]


def test_entry_bars_without_minutes_or_clock() -> None:
    sip = daily_bars().rename(index={"B": "C"}, level="symbol")
    ctx = SimpleNamespace(cache=FakeCache(sip), calendar=CAL)
    e = StrategyEnv(calendar=CAL, universe=universe(["A", "C"]))
    _, _, loaded = ie.entry_bars(ctx, run_config(), sip, e, D[0], D[-1])  # type: ignore[arg-type]
    assert (loaded.xs("C", level="symbol")["minute_bars"] == 0).all()  # C: no minute bars cached
    no_clock = run_config(intraday_entry={"minutes": 30, "clock_symbol": "C"})
    with pytest.raises(ValueError, match="clock symbol"):
        ie.entry_bars(ctx, no_clock, sip.iloc[:0], e, D[0], D[-1])  # type: ignore[arg-type]
    no_factor = sip.drop(columns=[ADJ_FACTOR])
    bars, _, _ = ie.entry_bars(ctx, run_config(), no_factor, e, D[0], D[-1])  # type: ignore[arg-type]
    assert (bars.xs("A", level="symbol")[ADJ_FACTOR].dropna() == 1.0).all()


def test_market_scales_without_history_falls_back() -> None:
    sip = daily_bars()
    cache = FakeCache(sip)
    real = cache.get_bars

    def from_d0(symbols: list[str], start: date, end: date, tf: Timeframe, **kw: object) -> pd.DataFrame:
        if start < D[0]:  # nothing cached before D[0]
            raise CacheMissError("before history")
        return real(symbols, start, end, tf, **kw)  # type: ignore[arg-type]

    ctx = SimpleNamespace(cache=SimpleNamespace(get_bars=from_d0), calendar=CAL)
    f = run_config().intraday_entry
    assert f is not None
    got = ie.market_scales(ctx, f, "A", D[1], D[-1])  # type: ignore[arg-type]
    assert np.isnan(got.loc[D[1]])  # history from D[1] only: no previous session yet
    assert (got.loc[D[2] :] == 40.0).all()
    with_history = ie.market_scales(SimpleNamespace(cache=cache, calendar=CAL), f, "A", D[2], D[-1])  # type: ignore[arg-type]
    assert with_history.loc[D[2]] == 40.0  # the lookback's history loaded before the first session
    first = CAL.sessions(date(2000, 1, 3), date(2000, 1, 7))[0]  # the calendar's first session: no offset
    assert ie.market_scales(ctx, f, "A", first, D[-1]).empty  # type: ignore[arg-type]
    assert ie.market_scales(SimpleNamespace(cache=cache, calendar=CAL), f, "B", D[1], D[-1]).empty  # type: ignore[arg-type]


def test_load_inputs_for_an_intraday_entry_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """End to end through the runner: cached daily bars, faked minute bars, the universe, a backtest."""
    api = MockApi()
    online = make_context(tmp_path, api)
    service.fetch(
        online, ["SPY", "AAPL", "MSFT"], date(2016, 1, 4), date(2016, 6, 30), Timeframe.DAY1, Feed.SIP
    )
    online.close()
    ctx = make_context(tmp_path, api, offline=True)
    path = service.universe_path(ctx)
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        {"effective_date": [date(2016, 2, 1)] * 2, "decision_date": [date(2016, 1, 29)] * 2, "rank": [1, 2],
         "symbol": ["AAPL", "MSFT"], "dollar_volume": [1e9, 1e9], "close": [100.0, 50.0]}
    ).to_parquet(path)  # fmt: skip
    real = ctx.cache.get_bars

    def get_bars(symbols: list[str], start: date, end: date, tf: Timeframe, **kw: object) -> pd.DataFrame:
        if tf is Timeframe.MIN1:
            return pd.concat([minutes(symbols[0], d, 100.0) for d in CAL.sessions(start, end)])
        if kw.get("feed") is Feed.IEX:
            raise CacheMissError("no iex daily")
        return real(symbols, start, end, tf, **kw)  # type: ignore[arg-type]

    monkeypatch.setattr(ctx.cache, "get_bars", get_bars)
    base = load_system_config(REPO_ROOT / "configs" / "system.yaml")
    research = base.research.model_copy(update={"registry": tmp_path / "r.db", "runs_dir": tmp_path / "runs"})
    sys_cfg = config_for(tmp_path).model_copy(update={"research": research})
    cfg = run_config(start=date(2016, 2, 1), end=date(2016, 3, 31), warmup_sessions=2)
    resolved = runner.resolve(cfg, sys_cfg, date(2030, 1, 1))
    inp = runner.load_inputs(ctx, resolved)
    assert inp.symbols == ("AAPL", "MSFT", "SPY")
    assert set(inp.bars[SESSION_POINT].dropna()) == {AUCTION, CLOSE}
    result = runner.run_backtest(resolved, inp)
    fills = result.portfolio.fills
    assert fills
    assert {f.timestamp.tz_convert(NY).strftime("%H:%M") for f in fills if f.side.value == "buy"} == {"09:45"}
    assert pd.DatetimeIndex(result.equity.index).tz_convert(NY)[0].date() >= date(2016, 2, 1)


def test_minute_bars_load_month_by_month() -> None:
    """A month the feed hasn't cached loses only that month's entries."""
    jan, feb = date(2024, 1, 3), date(2024, 2, 6)

    def get_bars(symbols: list[str], start: date, end: date, tf: Timeframe, **kw: object) -> pd.DataFrame:
        if start.month == 2:
            raise CacheMissError("february not cached")
        return pd.concat([minutes(symbols[0], d, 100.0) for d in CAL.sessions(start, end)])

    ctx = SimpleNamespace(cache=SimpleNamespace(get_bars=get_bars), calendar=CAL)
    f = run_config().intraday_entry
    assert f is not None
    part = ie._minute_part(ctx, f, "A", {jan, feb}, jan, feb, scale=False)  # type: ignore[arg-type]
    assert part is not None
    days = set(pd.DatetimeIndex(part.index.get_level_values("timestamp")).tz_convert(NY).date)
    assert days == {jan}
    assert ie._minute_part(ctx, f, "A", {feb}, feb, feb, scale=False) is None  # type: ignore[arg-type]
