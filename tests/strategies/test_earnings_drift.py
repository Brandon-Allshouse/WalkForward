"""Post-earnings drift: events (dedupe, timing), the reaction net of SPY, entries, exits, point in time."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from tests.engine.conftest import CAL, daily, sessions
from tests.strategies.conftest import assert_causal
from walkforward.config import PortfolioConfig
from walkforward.data.bars import NY as ET
from walkforward.data.earnings import TICKER_COLUMNS, EarningsStore, SessionMapper
from walkforward.engine.backtest import Backtest
from walkforward.strategies.base import Context, StrategyEnv
from walkforward.strategies.earnings_drift import EarningsDrift, EarningsDriftParams, earnings_events

D = sessions(date(2024, 1, 2), 15)
FAR = pd.Timestamp("2100-01-01", tz="UTC")
MAPPER = SessionMapper(CAL)
TICKERS = ["A", "B", "C", "E", "F", "H", "K"]


def cik(t: str) -> str:
    return f"{TICKERS.index(t) + 1:010d}"


def filing(ticker: str, acc: str, et: str, form: str = "8-K") -> dict[str, object]:
    at = pd.Timestamp(et, tz=ET).tz_convert("UTC")
    return {
        "cik": cik(ticker),
        "accession": acc,
        "form": form,
        "filing_date": at.tz_convert(ET).date(),
        "report_date": None,
        "acceptance_at": at,
        "acceptance_time_known": True,
        "available_at": at,
        "items": "2.02,9.01",
        "item_basis": "items",
        "tradable_session": MAPPER.tradable_session(at),
        "timing": MAPPER.timing(at),
        "first_seen_at": at,
    }


def filings() -> list[dict[str, object]]:
    return [
        filing("A", "a-1", "2024-01-02 16:30"),  # post close: T = D[1]
        filing("A", "a-2", "2024-01-03 17:00", form="8-K/A"),  # amendment: ignored
        filing("B", "b-1", "2024-01-03 07:00"),  # pre open: T = D[1]
        filing("C", "c-1", "2024-01-02 11:00"),  # intraday: excluded
        filing("E", "e-1", "2024-01-02 16:30"),  # under $10
        filing("F", "f-1", "2024-01-02 16:30"),  # not a member
        filing("H", "h-1", "2024-01-02 16:30"),  # flat reaction
        filing("H", "h-2", "2024-01-08 16:30"),  # second 8-K of the quarter: dropped (T = D[5], +10%)
        filing("K", "k-1", "2024-01-02 16:30"),  # +5% vs SPY +1%: R = 4%
    ]


def make_store(root: Path, rows: list[dict[str, object]] | None = None) -> Path:
    store = EarningsStore(root / "earnings")
    store.write_filings(pd.DataFrame(rows if rows is not None else filings()))
    tmap = pd.DataFrame(
        [
            {
                "ticker": t,
                "cik": cik(t),
                "name": t,
                "valid_from": None,
                "valid_to": None,
                "source": "test",
                "resolved_at": "2024-01-01T00:00:00Z",
            }
            for t in TICKERS
        ],
        columns=list(TICKER_COLUMNS),
    )
    store.write_tickers(tmap)
    config = root / "earnings.yaml"
    config.write_text(f"store_dir: {(root / 'earnings').as_posix()}\n")
    return config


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


def bars() -> pd.DataFrame:
    """Closes; D[1] is the reaction session for A, B, C, E, F, H, K. SPY +1% on D[1]."""
    n = len(D)
    paths = {
        "A": [50.0, 55.0] + [55.0] * (n - 2),  # +10%: R = 9%
        "B": [50.0, 51.75] + [51.75] * (n - 2),  # +3.5%: R = 2.5%
        "C": [50.0, 55.0] + [55.0] * (n - 2),
        "E": [5.0, 5.5] + [5.5] * (n - 2),
        "F": [50.0, 55.0] + [55.0] * (n - 2),
        "H": [50.0, 50.5] + [50.5] * 3 + [55.55] * (n - 5),  # flat vs SPY on D[1]; +10% on D[5]
        "K": [50.0, 52.5] + [52.5] * (n - 2),  # +5%: R = 4%
        "SPY": [400.0, 404.0] + [404.0] * (n - 2),
    }
    return pd.concat([daily(s, D, p) for s, p in paths.items()])


def env(**kw: object) -> StrategyEnv:
    fields: dict[str, object] = {"calendar": CAL, "universe": universe(["A", "B", "C", "E", "H", "K"]), **kw}
    return StrategyEnv(**fields)  # type: ignore[arg-type]


def strategy(config: Path, **kw: object) -> EarningsDrift:
    return EarningsDrift(EarningsDriftParams(earnings_config=str(config), **kw), env())


STAMPS = bars().index.get_level_values("timestamp").unique().sort_values()


def test_events_dedupe_amendments_and_intraday(tmp_path: Path) -> None:
    store = EarningsStore(make_store(tmp_path).parent / "earnings")
    ev = earnings_events(store.read(FAR))
    assert sorted(ev["accession"]) == ["a-1", "b-1", "e-1", "f-1", "h-1", "k-1"]
    assert set(ev["tradable_session"]) == {D[1]}
    with_intraday = earnings_events(store.read(FAR), exclude_timing=())
    assert "c-1" in set(with_intraday["accession"])
    # An excluded first filing is not replaced by the next one of its quarter.
    rows = [filing("C", "c-1", "2024-01-02 11:00"), filing("C", "c-2", "2024-01-09 16:30")]
    other = EarningsStore(make_store(tmp_path / "x", rows).parent / "earnings")
    assert earnings_events(other.read(FAR)).empty
    # A new quarter starts a new event.
    rows = [filing("C", "c-1", "2024-03-29 16:30"), filing("C", "c-2", "2024-04-01 16:30")]
    third = EarningsStore(make_store(tmp_path / "y", rows).parent / "earnings")
    assert sorted(earnings_events(third.read(FAR))["accession"]) == ["c-1", "c-2"]


def test_events_point_in_time_equal_reading_as_of(tmp_path: Path) -> None:
    """Truncation: events from filings known at t equal the full set's events available by t."""
    store = EarningsStore(make_store(tmp_path).parent / "earnings")
    full = earnings_events(store.read(FAR))
    for et in ["2024-01-02 10:00", "2024-01-02 16:31", "2024-01-03 08:00", "2024-01-08 16:29",
               "2024-01-08 16:31", "2024-02-01 00:00"]:  # fmt: skip
        t = pd.Timestamp(et, tz=ET).tz_convert("UTC")
        at_t = earnings_events(store.read(t)).reset_index(drop=True)
        expected = full[full["available_at"] <= t].reset_index(drop=True)
        pd.testing.assert_frame_equal(at_t, expected)


def test_reaction_is_net_of_market_and_causal(tmp_path: Path) -> None:
    config = make_store(tmp_path)
    s = strategy(config)
    f = s.prepare(bars())
    a = f.xs("A", level="symbol")["ed_excess"]
    assert a.iloc[1] == pytest.approx(0.10 - 0.01)
    assert f.xs("B", level="symbol")["ed_excess"].iloc[1] == pytest.approx(0.035 - 0.01)
    assert pd.isna(a.iloc[0])
    assert f.xs("SPY", level="symbol")["ed_excess"].iloc[1] == pytest.approx(0.0)
    assert_causal(lambda: strategy(config), bars(), [0, 1, 2, 6, len(D) - 1])


def test_prepare_reads_only_filings_known_by_the_last_bar(tmp_path: Path) -> None:
    s = strategy(make_store(tmp_path))
    b = bars()
    s.prepare(b[b.index.get_level_values("timestamp") <= STAMPS[0]])  # data to D[0]'s close
    # Known by D[0]'s 16:00 close: only the intraday filing (excluded) and none of the 16:30 ones.
    assert s.by_session == {}
    s.prepare(b)
    assert sorted(s.by_session) == [D[1]]


def test_buys_qualifying_reactions_and_exits_after_hold(tmp_path: Path) -> None:
    s = strategy(make_store(tmp_path), hold_sessions=3)
    r = Backtest(s, bars(), portfolio=PortfolioConfig()).run()
    fills = [(f.symbol, f.side.value, f.reason.value, f.timestamp) for f in r.portfolio.fills]
    # A (R 9%) and K (R 4%) qualify; B (R 2.5%), C (intraday), E ($5.5), F (not a member), H (flat; its
    # +10% second filing of the quarter is dropped) do not. Bought at D[2]'s open, sold 3 sessions later.
    assert fills == [
        ("A", "buy", "strategy", STAMPS[2]),
        ("K", "buy", "strategy", STAMPS[2]),
        ("A", "sell", "strategy", STAMPS[5]),
        ("K", "sell", "strategy", STAMPS[5]),
    ]
    assert r.portfolio.fills[0].quantity == 181  # floor(10% x 100,000 / 55)
    assert s.entered == {}


def test_hold_five_exits_once_at_the_engine_limit(tmp_path: Path) -> None:
    s = strategy(make_store(tmp_path))
    r = Backtest(s, bars(), portfolio=PortfolioConfig()).run()
    sells = [f for f in r.portfolio.fills if f.side.value == "sell"]
    assert {f.symbol for f in sells} == {"A", "K"}
    assert len(sells) == 2
    assert all(f.timestamp == STAMPS[7] for f in sells)  # held D[2]..D[7] open to open: 5 sessions
    assert r.portfolio.positions == {}


def test_slots_go_to_the_largest_reaction(tmp_path: Path) -> None:
    s = strategy(make_store(tmp_path), max_positions=1)
    r = Backtest(s, bars(), portfolio=PortfolioConfig()).run()
    assert [f.symbol for f in r.portfolio.fills if f.side.value == "buy"] == ["A"]


def test_weight_is_capped_and_tiny_orders_skipped(tmp_path: Path) -> None:
    config = make_store(tmp_path)
    s = EarningsDrift(
        EarningsDriftParams(earnings_config=str(config), weight=0.5),
        env(max_position_fraction=0.05),
    )
    r = Backtest(s, bars(), portfolio=PortfolioConfig()).run()
    assert r.portfolio.fills[0].quantity == 90  # floor(5% x 100,000 / 55)
    tiny = strategy(config, weight=0.0001)  # 10 dollars: under one share
    assert Backtest(tiny, bars(), portfolio=PortfolioConfig()).run().portfolio.fills == []
    assert tiny.entered == {}


def test_warm_up_sessions_change_nothing(tmp_path: Path) -> None:
    config = make_store(tmp_path)
    s = EarningsDrift(EarningsDriftParams(earnings_config=str(config)), env(first_session=D[3]))
    r = Backtest(s, bars(), portfolio=PortfolioConfig()).run()
    assert r.portfolio.fills == []  # the D[1] events fell in the warm-up
    assert s.entered == {}


def test_decision_ignores_filings_not_known_by_the_close(tmp_path: Path) -> None:
    s = strategy(make_store(tmp_path))
    s.prepare(bars())
    late = s.by_session[D[1]].assign(available_at=pd.Timestamp("2024-01-03 16:30", tz=ET).tz_convert("UTC"))
    s.by_session[D[1]] = late
    assert s.todays_events(D[1]) == []
    assert s.todays_events(D[2]) == []


def test_exits_drop_entries_that_never_filled() -> None:
    s = EarningsDrift(EarningsDriftParams(), env())
    s.entered = {"A": D[1], "B": D[3]}
    ctx = Context(calendar=CAL, session=D[3], positions={})
    assert s.exits(ctx) == []
    assert s.entered == {"B": D[3]}  # decided today: its fill comes at the next open


def test_needs_universe_and_market(tmp_path: Path) -> None:
    config = make_store(tmp_path)
    s = EarningsDrift(EarningsDriftParams(earnings_config=str(config)), StrategyEnv(calendar=CAL))
    with pytest.raises(ValueError, match="universe"):
        Backtest(s, bars()).run()
    assert s.required_symbols() == ["SPY"]
    assert EarningsDrift.needs_universe
    assert EarningsDrift(EarningsDriftParams()).calendar is not None
    empty = EarningsStore(tmp_path / "none")
    assert earnings_events(empty.read(FAR)).empty
