"""Tests for the data service: wiring, fetch, quality, reference data and the universe pipeline."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest

from tests.data.conftest import store_actions
from tests.data.mock_api import NOW, MockApi, config_for, make_context
from walkforward.data import service
from walkforward.data.bars import Feed, Timeframe
from walkforward.data.corporate_actions import FIX_COLUMNS, CacheMissError, InheritedActionStore
from walkforward.data.sources.alpaca import AlpacaBarSource
from walkforward.data.sources.base import ACTION_COLUMNS, empty_actions
from walkforward.secrets import MissingSecretError, Secrets

JAN_START, JAN_END = date(2016, 1, 1), date(2016, 1, 31)


def test_open_data_online_and_offline(tmp_path: Path) -> None:
    api = MockApi()
    ctx = make_context(tmp_path, api)
    assert isinstance(ctx.cache.sources[Feed.SIP], AlpacaBarSource)
    assert set(ctx.cache.sources) == {Feed.SIP, Feed.IEX}  # Alpaca only: no fallback
    assert ctx.cache.history_start[Feed.IEX] == date(2018, 11, 1)
    ctx.close()
    off = make_context(tmp_path, api, offline=True)
    assert off.cache.sources == {}
    assert off.actions.source is None
    off.close()


def test_open_data_requires_keys(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="secrets"):
        service.open_data(config_for(tmp_path), None)
    with pytest.raises(MissingSecretError, match="ALPACA_API_KEY"):
        service.open_data(config_for(tmp_path), Secrets())


def test_resolve_symbols(tmp_path: Path) -> None:
    ctx = make_context(tmp_path, MockApi(), offline=True)
    assert service.resolve_symbols(ctx, "core")[:2] == ["SPY", "QQQ"]
    assert service.resolve_symbols(ctx, " aapl, msft ,") == ["AAPL", "MSFT"]
    with pytest.raises(ValueError, match="no symbols"):
        service.resolve_symbols(ctx, " , ")
    with pytest.raises(FileNotFoundError, match="universe build"):
        service.resolve_symbols(ctx, "universe")
    with pytest.raises(FileNotFoundError, match="universe build"):
        service.resolve_symbols(ctx, "members+core")
    path = service.universe_path(ctx)
    path.parent.mkdir(parents=True)
    pd.DataFrame(
        {"effective_date": [date(2024, 1, 2), date(2024, 1, 2), date(2024, 2, 1)], "symbol": ["B", "A", "B"]}
    ).to_parquet(path)
    assert service.resolve_symbols(ctx, "universe") == ["A", "B"]
    latest = service.resolve_symbols(ctx, "members+core")  # February's members only, plus core
    assert latest == sorted({"B", *ctx.config.universe.core})
    both = service.resolve_symbols(ctx, "Universe+Core")
    assert both == sorted({"A", "B", *ctx.config.universe.core})


def test_fetch_then_rerun_hits_only_cache(tmp_path: Path) -> None:
    api = MockApi()
    ctx = make_context(tmp_path, api)
    first = service.fetch(ctx, ["SPY", "QQQ"], JAN_START, JAN_END, Timeframe.DAY1, Feed.SIP)
    assert first.bars.calls == 1
    assert first.bars.rows == 2 * 19
    assert first.action_calls == 1
    second = service.fetch(ctx, ["SPY", "QQQ"], JAN_START, JAN_END, Timeframe.DAY1, Feed.SIP)
    assert (second.bars.calls, second.action_calls) == (0, 0)
    assert api.count("/v2/stocks/bars") == 1


def test_quality_over_cache_and_report_files(tmp_path: Path) -> None:
    api = MockApi()
    service.fetch(make_context(tmp_path, api), ["SPY"], JAN_START, JAN_END, Timeframe.DAY1, Feed.SIP)
    offline = make_context(tmp_path, api, offline=True)
    report = service.quality(offline, ["SPY"], JAN_START, JAN_END, Timeframe.DAY1, Feed.SIP)
    assert report.clean
    assert report.bars == 19
    md, js = service.write_quality_report(report, tmp_path / "reports")
    assert md.name == "quality_sip_1Day_2016-01-01_2016-01-31.md"
    assert json.loads(js.read_text())["clean"] is True
    with pytest.raises(CacheMissError):
        service.quality(offline, ["QQQ"], JAN_START, JAN_END, Timeframe.DAY1, Feed.SIP)


def test_reference_cache_age_and_refresh(tmp_path: Path) -> None:
    clock = {"now": NOW}
    ctx = make_context(tmp_path, MockApi(), now=lambda: clock["now"])
    calls = {"n": 0}

    def fetcher() -> pd.DataFrame:
        calls["n"] += 1
        return pd.DataFrame({"x": [calls["n"]]})

    assert service.load_reference(ctx, "t", fetcher, refresh=False, source="s")["x"].tolist() == [1]
    assert service.load_reference(ctx, "t", fetcher, refresh=False, source="s")["x"].tolist() == [1]
    assert service.load_reference(ctx, "t", fetcher, refresh=True, source="s")["x"].tolist() == [2]
    clock["now"] = NOW + timedelta(days=31)
    assert service.load_reference(ctx, "t", fetcher, refresh=False, source="s")["x"].tolist() == [3]
    meta = json.loads((tmp_path / "reference" / "t.meta.json").read_text())
    assert meta["source"] == "s"


def test_candidates_need_network_first_time(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="network"):
        service.candidate_symbols(make_context(tmp_path, MockApi(), offline=True), refresh=False)


def test_universe_pipeline_online_then_offline(tmp_path: Path) -> None:
    api = MockApi()
    ctx = make_context(tmp_path, api)
    result = service.build_universe_pipeline(ctx, end=date(2016, 6, 30))
    # Candidates: AAPL, MSFT, PENNY (Alpaca) + TWTR (S&P 500 removal); not SPY/QQQ (ETFs), OLD (OTC),
    # ANCIENT (removed before 2016).
    assert result.candidates == 4
    uni = result.universe
    assert set(uni["symbol"]) == {"AAPL", "MSFT", "TWTR"}  # PENNY fails the $10 filter
    assert uni["effective_date"].min() == date(2016, 4, 1)  # first month with 60 sessions of history
    assert (tmp_path / "universe" / "universe.md").read_text().startswith("# Point-in-time stock universe")
    assert result.fetch is not None
    assert result.fetch.bars.calls == 1
    calls = len(api.requests)
    offline = make_context(tmp_path, api, offline=True)
    again = service.build_universe_pipeline(offline, end=date(2016, 6, 30), offline=True)
    pd.testing.assert_frame_equal(again.universe, uni)
    assert len(api.requests) == calls
    assert again.fetch is None


def test_universe_summary_empty() -> None:
    assert "Empty" in service.universe_summary(pd.DataFrame(), 0)


def test_the_top_100_leaves_out_a_tickers_earlier_owner(tmp_path: Path) -> None:
    """Dividends of the company that had the ticker before, beside the prices of today's."""
    ctx = make_context(tmp_path, MockApi(), offline=True)
    days = [date(2016, 3, 1), date(2016, 6, 1), date(2016, 9, 1), date(2017, 3, 1)]
    rows = [
        ("1", "BIG", days[0], "dividend", 1.0, 0.5, "cash_dividends"),
        ("2", "BIG", days[1], "dividend", 1.0, 0.5, "cash_dividends"),
        ("3", "BIG", days[2], "split", 0.2, 0.0, "reverse_splits"),
        ("4", "BIG", days[3], "dividend", 1.0, 0.1, "cash_dividends"),
        ("1", "ELSE", days[0], "dividend", 1.0, 0.5, "cash_dividends"),
    ]
    stored = pd.DataFrame(rows, columns=list(ACTION_COLUMNS))
    store_actions(ctx.actions, stored)
    before = ctx.actions.path.read_bytes()
    specs = ("universe", "universe+core", "members+core", "BIG,ELSE")
    for spec in specs:  # without the table all rows are read, as before
        assert service.bind_universe(ctx, spec).actions is ctx.actions
    fixes = [("1", "BIG", days[0], "dividend", "drop"), ("2", "BIG", days[1], "dividend", "drop")]
    fixes += [("3", "BIG", days[2], "split", "flag")]
    table = pd.DataFrame(fixes, columns=list(FIX_COLUMNS))
    path = tmp_path / "universe" / "us_broad" / "action_fixes.parquet"
    path.parent.mkdir(parents=True)
    table.to_parquet(path)
    for spec in specs:
        bound = service.bind_universe(ctx, spec)
        assert bound.universe is None
        got = bound.actions.read(["BIG", "ELSE"])
        assert list(zip(got["id"], got["symbol"], got["kind"], strict=True)) == [
            ("3", "BIG", "other"),
            ("4", "BIG", "dividend"),
            ("1", "ELSE", "dividend"),
        ]
    assert (
        len(ctx.actions.read(["BIG", "ELSE"])) == 5
    )  # who doesn't bind (live and paper sleeves) reads as before
    assert service.without_fixes(bound).actions is ctx.actions
    assert service.without_fixes(ctx) is ctx
    assert ctx.actions.path.read_bytes() == before
    for t in days:  # what is read up to a day doesn't depend on later rows, in either table
        stored[stored["ex_date"] <= t].to_parquet(ctx.actions.path)
        table[table["ex_date"] <= t].to_parquet(path)
        cut = service.bind_universe(ctx, "universe").actions.read(["BIG", "ELSE"])
        pd.testing.assert_frame_equal(cut, got[got["ex_date"] <= t].reset_index(drop=True))


def test_joined_on_is_the_first_month_on_the_list(tmp_path: Path) -> None:
    ctx = make_context(tmp_path, MockApi(), offline=True)
    feb, mar, apr = date(2016, 2, 1), date(2016, 3, 1), date(2016, 4, 1)
    rows = [(feb, "OLD"), (mar, "OLD"), (mar, "NEW"), (feb, "BACK"), (apr, "BACK"), (feb, "SPY")]
    table = pd.DataFrame(rows, columns=["effective_date", "symbol"])
    band = service.bind_universe(ctx, "us_broad:mid")
    for path in (service.universe_path(ctx), service.universe_path(band)):
        path.parent.mkdir(parents=True, exist_ok=True)
        table.to_parquet(path)
    want = {"OLD": feb, "NEW": mar, "BACK": feb}  # not the core fund
    for where, spec in (
        (ctx, "universe"),
        (ctx, " Universe+core"),
        (band, "us_broad:mid"),
        (band, "us_broad:mid+core"),
    ):
        assert service.joined_on(where, spec) == want
    for spec in ("core", "members+core", "OLD,NEW"):
        assert service.joined_on(ctx, spec) == {}


def test_broad_bands_need_a_bound_context(tmp_path: Path) -> None:
    """Symbols and membership always come from the same universe, or nothing resolves."""
    ctx = make_context(tmp_path, MockApi(), offline=True)
    default = service.universe_path(ctx)
    assert default == tmp_path / "universe" / "universe.parquet"
    band = service.bind_universe(ctx, "us_broad:mid")
    assert service.universe_path(band) == tmp_path / "universe" / "us_broad" / "mid.parquet"
    assert service.universe_path(ctx) == default  # binding is a copy
    with pytest.raises(FileNotFoundError, match="wf universe broad build"):
        service.resolve_symbols(band, "us_broad:mid")
    for path, symbol in ((default, "BIG"), (service.universe_path(band), "MID")):
        path.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame({"symbol": [symbol], "effective_date": [date(2016, 2, 1)]}).to_parquet(path)
    moved = pd.DataFrame(
        [("1", "MID", date(2016, 3, 1), "split", 2.0, 0.0, "")], columns=list(ACTION_COLUMNS)
    )
    moved.to_parquet(service.universe_path(band).with_name("inherited_actions.parquet"))
    fixes = [("9", "MID", date(2016, 3, 2), "dividend", "drop")]
    pd.DataFrame(fixes, columns=list(FIX_COLUMNS)).to_parquet(
        service.universe_path(band).with_name("action_fixes.parquet")
    )
    band = service.bind_universe(ctx, "us_broad:mid")
    assert list(band.actions.read(["MID"])["ratio"]) == [2.0]
    old = replace(band, actions=band.actions.replace_added(empty_actions(), ctx.calendar))
    bound = service.bind_universe(old, "us_broad:mid").actions  # binding again keeps the replaced table
    assert band.actions.added is ctx.actions.added
    assert len(ctx.actions.added) > 0
    assert bound.added.empty
    top = service.bind_universe(band, "universe").actions
    assert isinstance(top, InheritedActionStore)
    assert top.base is ctx.actions
    assert top.inherited.empty  # those belong to bands
    assert len(top.fixes) == 1
    assert service.resolve_symbols(band, "us_broad:mid") == ["MID"]
    core = service.resolve_symbols(service.bind_universe(ctx, "US_Broad:mid+core"), "US_Broad:mid+core")
    assert "MID" in core
    assert "SPY" in core
    for wrong_ctx, spec in (
        (ctx, "us_broad:mid"),
        (band, "us_broad:small"),
        (band, "universe"),
        (band, "SPY"),
    ):
        with pytest.raises(ValueError, match="bind_universe"):
            service.resolve_symbols(wrong_ctx, spec)
    for spec in ("core", "universe", "SPY,QQQ", "members+core"):
        assert service.bind_universe(ctx, spec).universe is None
    assert service.resolve_symbols(ctx, "universe") == ["BIG"]
    assert service.load_endings(ctx) is None  # no table, no error: the top-100 list worked before it
    with pytest.raises(FileNotFoundError, match="wf universe broad endings"):
        service.load_endings(band)
    ended = pd.DataFrame(
        {"symbol": ["MID"], "last_session": [date(2016, 3, 1)], "cause": "calm", "loss": 0.0}
    )
    ended.to_parquet(service.universe_path(band).with_name("endings.parquet"))
    loaded = service.load_endings(band)
    assert loaded is not None
    pd.testing.assert_frame_equal(loaded, ended)
    top100 = service.load_endings(ctx)  # the same table: a ticker ends once, whatever list names it
    assert top100 is not None
    pd.testing.assert_frame_equal(top100, ended)


def test_progress_covers_the_whole_universe_refresh(tmp_path: Path) -> None:
    """The longest evening job of a month: bars, corporate actions and the reading afterwards all report."""
    api = MockApi()
    ctx = make_context(tmp_path, api)
    seen: list[int] = []
    ctx.on_progress(lambda: seen.append(len(api.requests)))
    service.build_universe_pipeline(ctx, end=JAN_END)
    bars, actions = api.count("/v2/stocks/bars"), api.count("/v1/corporate-actions")
    assert bars
    assert actions
    first = next(i for i, r in enumerate(api.requests, 1) if r.url.path == "/v2/stocks/bars")
    assert set(range(first, len(api.requests) + 1)) <= set(seen)  # after every request ...
    assert seen.count(len(api.requests)) > 1  # ... and while the stored files are read
    ctx.close()
