"""The reversal with a chosen entry time: auction entry = the champion, 09:45 entries, the model skip."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from tests.engine.conftest import CAL, daily, minutes, sessions
from tests.strategies.conftest import assert_causal
from walkforward.config import CostConfig, PortfolioConfig
from walkforward.engine.backtest import Backtest
from walkforward.engine.costs import DefaultCostModel
from walkforward.research.intraday_entry import entry_window, session_points
from walkforward.strategies.base import CLOSE, SESSION_POINT, StrategyEnv
from walkforward.strategies.xs_reversal import XsReversal, XsReversalParams
from walkforward.strategies.xs_reversal_entry import (
    SKIP,
    XsReversalEntry,
    XsReversalEntryParams,
    bottom_flags,
)

D = sessions(date(2024, 1, 2), 12)
NY = "America/New_York"
COSTS = DefaultCostModel(CostConfig(half_spread_bps=4.0))
PCFG = PortfolioConfig(max_position_fraction=0.5)


def universe(symbols: list[str]) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "effective_date": [D[0]] * len(symbols),
            "decision_date": [D[0]] * len(symbols),
            "rank": range(1, len(symbols) + 1),
            "symbol": symbols,
            "dollar_volume": 1e9,
            "close": 50.0,
        }
    )


def env(**kw: object) -> StrategyEnv:
    fields: dict[str, object] = {"calendar": CAL, "universe": universe(["A", "B", "C"]), **kw}
    return StrategyEnv(**fields)  # type: ignore[arg-type]


def daily_bars() -> pd.DataFrame:
    """1-session returns: on D[1] A -10%, B -5%, C +5% (picks A, B); on D[4] A +10%, B -1%, C -10%
    (picks C, B: A exits). Opens differ from the previous close so auction fills are recognizable."""
    closes = {
        "A": [50.0, 45.0, 45.0, 45.0, 49.5] + [49.5] * 7,
        "B": [50.0, 47.5, 47.5, 47.5, 47.025] + [47.025] * 7,
        "C": [50.0, 52.5, 52.5, 52.5, 47.25] + [47.25] * 7,
    }
    frames = []
    for s, c in closes.items():
        opens = [c[0]] + [x + 0.5 for x in c[:-1]]  # each open is 0.50 above the previous close
        frames.append(daily(s, D, opens, c))
    return pd.concat(frames)


def minute_part(symbol: str, session: date, base: float) -> pd.DataFrame:
    """The entry window's minute bars (09:31-09:59): bar i (from 09:30) opens and closes at base + i/100."""
    b = minutes(symbol, session, lambda i: base + i / 100)
    return b[entry_window(b, CAL, 30)]


def frame(extra: list[pd.DataFrame] | None = None) -> pd.DataFrame:
    points = session_points(daily_bars(), CAL)
    parts = [points, *(extra or [])]
    out = pd.concat(parts).sort_index(level=["timestamp", "symbol"])
    return out


def entry_frame() -> pd.DataFrame:
    return frame(
        [
            minute_part("A", D[2], 46.0),
            minute_part("B", D[2], 48.0),
            minute_part("B", D[5], 47.0),
            minute_part("C", D[5], 48.0),
        ]
    )


def run(params: XsReversalEntryParams, bars: pd.DataFrame, **kw: object) -> Backtest:
    bt = Backtest(XsReversalEntry(params, env(**kw)), bars, portfolio=PCFG, cost_model=COSTS)
    return bt


def fills(bt: Backtest) -> list[tuple[str, str, str, float]]:
    r = bt.run()
    return [
        (
            f.symbol,
            f.side.value,
            f.timestamp.tz_convert(NY).strftime("%m-%d %H:%M"),
            round(f.reference_price, 4),
        )
        for f in r.portfolio.fills
    ]


def test_auction_entry_reproduces_the_daily_strategy() -> None:
    p = {"lookback_sessions": 1, "n_long": 2, "hold_sessions": 3}
    daily_run = Backtest(
        XsReversal(XsReversalParams(**p), env()), daily_bars(), portfolio=PCFG, cost_model=COSTS
    ).run()
    harness = run(XsReversalEntryParams(**p), entry_frame()).run()
    got = [(f.symbol, f.side, f.quantity, f.price) for f in harness.portfolio.fills]
    want = [(f.symbol, f.side, f.quantity, f.price) for f in daily_run.portfolio.fills]
    assert got == want
    assert harness.final_equity == pytest.approx(daily_run.final_equity, rel=1e-12)
    first = harness.portfolio.fills[0]
    assert first.timestamp == CAL.open_close(D[2])[0]  # the auction bar at D[2]'s open
    assert first.reference_price == 45.5  # A's open on D[2]: 0.50 above D[1]'s close


def test_delayed_entry_fills_at_the_minute_and_exits_at_the_auction() -> None:
    got = fills(
        run(
            XsReversalEntryParams(lookback_sessions=1, n_long=2, hold_sessions=3, entry_minutes=15),
            entry_frame(),
        )
    )
    # D[1] close picks A, B: bought on D[2]'s 09:45 bar (decision on the 09:44 bar): bar 15's open = base + 0.15.
    # D[4] close picks C, B: A sold at D[5]'s auction (its open, 49.5 + 0.5); C bought, B resized at 09:45.
    d2, d5 = D[2].strftime("%m-%d"), D[5].strftime("%m-%d")
    assert got[:2] == [("A", "buy", f"{d2} 09:45", 46.15), ("B", "buy", f"{d2} 09:45", 48.15)]
    assert ("A", "sell", f"{d5} 09:30", 50.0) in got
    assert ("C", "buy", f"{d5} 09:45", 48.15) in got
    later = [g for g in got if g[2].startswith(d5) and g[0] == "B"]
    assert all(g[2] == f"{d5} 09:45" for g in later)  # B is only resized at the entry, not at the open


def test_partial_fills_continue_and_missing_minutes_fall_to_the_close() -> None:
    p = XsReversalEntryParams(lookback_sessions=1, n_long=2, hold_sessions=3, entry_minutes=15)
    only_a = frame([minute_part("A", D[2], 46.0)])  # B has no minute bars on D[2]; A's tick drives the clock
    got = fills(run(p, only_a))
    d2 = D[2].strftime("%m-%d")
    assert ("A", "buy", f"{d2} 09:45", 46.15) in got
    assert ("B", "buy", f"{d2} 16:00", 47.5) in got  # B's next bar is the close bar: filled at the close


def test_entry_without_a_bar_is_dropped() -> None:
    p = XsReversalEntryParams(lookback_sessions=1, n_long=2, hold_sessions=3, entry_minutes=15)
    bt = run(p, frame())  # no minute bars at all: the 09:44 tick never comes before the close
    r = bt.run()
    assert not [f for f in r.portfolio.fills if f.timestamp.tz_convert(NY).date() == D[2]]
    assert any("dropped" in m for m in r.messages)


def test_warm_up_decisions_are_dropped() -> None:
    p = XsReversalEntryParams(lookback_sessions=1, n_long=2, hold_sessions=3, entry_minutes=15)
    r = run(p, entry_frame(), first_session=D[2]).run()
    # D[1]'s decision is before the first session (warm-up): no D[2] entry, as the champion skips its D[2] fill
    assert not [f for f in r.portfolio.fills if f.timestamp.tz_convert(NY).date() == D[2]]


def write_predictions(path: Path, session: date, preds: dict[str, float]) -> Path:
    ts = CAL.open_close(session)[0] + pd.Timedelta(minutes=14)  # the 09:44 bar
    idx = pd.MultiIndex.from_tuples([(ts, s) for s in preds], names=["timestamp", "symbol"])
    pd.DataFrame({"pred": list(preds.values()), "label": 0.0}, index=idx).to_parquet(path)
    return path


def test_bottom_flags_hand_computed(tmp_path: Path) -> None:
    path = write_predictions(tmp_path / "p.parquet", D[2], {"A": -0.002, "X": 0.0, "Y": 0.001})
    flags = bottom_flags(path, 1 / 3)
    assert flags.droplevel("timestamp").to_dict() == {"A": 1.0, "X": 0.0, "Y": 0.0}


def test_model_skip_drops_bottom_tercile_picks(tmp_path: Path) -> None:
    # On D[2] at 09:44 the model scores A, B, X: A is the bottom third (skipped), B is kept.
    path = write_predictions(tmp_path / "p.parquet", D[2], {"A": -0.002, "B": 0.0, "X": 0.001})
    p = XsReversalEntryParams(
        lookback_sessions=1, n_long=2, hold_sessions=3, entry_minutes=15, skip_predictions=path
    )
    r = run(p, entry_frame()).run()
    d2 = [f for f in r.portfolio.fills if f.timestamp.tz_convert(NY).date() == D[2]]
    assert [f.symbol for f in d2] == ["B"]
    assert r.portfolio.fills[0].quantity == pytest.approx(int(0.5 * 100_000 / 48.14))  # weight stays 1/2
    assert any("skipped (model bottom): A" in m for m in r.messages)
    # No prediction for a pick (C on D[5]): kept.
    assert any(f.symbol == "C" and f.side.value == "buy" for f in r.portfolio.fills)


def test_prepare_signal_on_close_bars_only(tmp_path: Path) -> None:
    path = write_predictions(tmp_path / "p.parquet", D[2], {"A": -0.002, "B": 0.0, "X": 0.001})
    p = XsReversalEntryParams(lookback_sessions=1, entry_minutes=15, skip_predictions=path)
    bars = entry_frame()
    out = XsReversalEntry(p, env()).prepare(bars)
    close_rows = (bars[SESSION_POINT] == CLOSE).to_numpy()
    assert out["xs_ret"][~close_rows].isna().all()
    a = out["xs_ret"].xs("A", level="symbol").dropna()
    assert a.iloc[0] == pytest.approx(-0.1)  # A's D[1] close vs D[0]'s
    assert out[SKIP].notna().sum() == 2  # A and B have a 09:44 bar on D[2]
    plain = XsReversalEntry(XsReversalEntryParams(lookback_sessions=1), env()).prepare(daily_bars())
    assert SKIP not in plain.columns
    assert plain["xs_ret"].notna().sum() == 3 * 11


def test_features_are_causal(tmp_path: Path) -> None:
    path = write_predictions(tmp_path / "p.parquet", D[2], {"A": -0.002, "B": 0.0, "X": 0.001})
    p = XsReversalEntryParams(lookback_sessions=2, entry_minutes=15, skip_predictions=path)
    bars = entry_frame()
    n = len(bars.index.get_level_values("timestamp").unique())
    assert_causal(lambda: XsReversalEntry(p, env()), bars, [0, 3, 10, 20, 40, n - 1])


def test_entry_candidates_hand_computed() -> None:
    s = XsReversalEntry(XsReversalEntryParams(lookback_sessions=1, n_long=2), env())
    got = s.entry_candidates(daily_bars())
    assert {("A", D[2]), ("B", D[2]), ("C", D[5]), ("B", D[5])} <= got
    # flat sessions tie at 0: alphabetical (A, B); nothing for the last session (its entry is after the data)
    assert ("A", D[3]) in got
    assert all(session <= D[-1] for _, session in got)
    assert len(got) == 2 * 10  # sessions D[1]..D[10] decide (D[0] has no return, D[11] is last)


def test_params() -> None:
    with pytest.raises(ValueError, match="at least 2"):
        XsReversalEntryParams(entry_minutes=1)
    with pytest.raises(ValueError, match="long only"):
        XsReversalEntryParams(hedge_symbols=["SPY"])
    assert XsReversalEntryParams(entry_minutes=15).skip_fraction == pytest.approx(1 / 3)
