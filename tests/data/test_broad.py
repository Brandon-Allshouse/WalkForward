"""The broad-universe pipeline end to end on a mocked market: sweep, plan, fetch, build, report."""

from __future__ import annotations

import dataclasses
import json
from datetime import date
from pathlib import Path

import pandas as pd
import pytest
import yaml

from tests.data.broad_api import CONFIG, BroadApi, broad_context, directories, reference
from tests.data.conftest import CAL, daily_bars, store_actions
from walkforward.data import broad, service
from walkforward.data.bars import Feed, Timeframe
from walkforward.data.broad_universe import RENAME_COLUMNS, BroadConfig
from walkforward.data.sources.base import ACTION_COLUMNS, empty_actions

BARS = "/v2/stocks/bars"


@pytest.fixture
def cfg() -> BroadConfig:
    return BroadConfig.model_validate(yaml.safe_load(CONFIG))


@pytest.fixture
def api() -> BroadApi:
    return BroadApi()


@pytest.fixture
def ctx(tmp_path: Path, api: BroadApi, monkeypatch: pytest.MonkeyPatch) -> service.DataContext:
    """Online context; the sweep asks for the mock market's tickers in two requests."""
    reference(tmp_path)
    monkeypatch.setattr(
        broad, "sweep_chunks", lambda _c: [["AAPL", "GONE", "MSFT"], ["SPY", "TINY", "XETF", "DUST"]]
    )
    out = broad_context(tmp_path, api)
    # the top-100 build already cached its candidates
    service.fetch(out, ["AAPL", "MSFT", "TINY"], date(2016, 1, 1), date(2016, 6, 1), Timeframe.DAY1, Feed.SIP)
    return out


def swept(ctx: service.DataContext, cfg: BroadConfig) -> broad.BroadPaths:
    where = broad.paths(ctx, cfg)
    directories(where.directories)
    assert ctx.alpaca_http is not None
    broad.sweep(ctx.alpaca_http, where, cfg)
    return where


def test_every_ticker_is_asked_for(cfg: BroadConfig) -> None:
    assert len(broad.sweep_chunks(cfg)) == 397
    two = cfg.model_copy(
        update={"sweep": cfg.sweep.model_copy(update={"max_letters": 2, "symbols_per_request": 500})}
    )
    assert [len(c) for c in broad.sweep_chunks(two)] == [500, 202]
    tickers = [t for c in broad.sweep_chunks(two) for t in c]
    assert len(tickers) == len(set(tickers)) == 26 + 26 * 26
    assert tickers[0] == "A"
    assert tickers[-1] == "ZZ"


def test_sweep_resumes_after_a_crash(ctx: service.DataContext, cfg: BroadConfig, api: BroadApi) -> None:
    where = swept(ctx, cfg)
    first, second = where.sweep.read_text(encoding="utf-8").splitlines()
    where.sweep.write_text(first + "\n" + second[: len(second) // 2], encoding="utf-8")  # died mid-line
    with pytest.raises(ValueError, match=r"lacks 1 chunk"):
        broad.complete_sweep(where, cfg)
    before = api.count(BARS)
    assert ctx.alpaca_http is not None
    assert broad.sweep(ctx.alpaca_http, where, cfg) == 1
    assert api.count(BARS) == before + 1
    assert set(broad.complete_sweep(where, cfg)) == {"AAPL", "GONE", "MSFT", "SPY", "TINY", "XETF", "DUST"}
    assert broad.sweep(ctx.alpaca_http, where, cfg) == 0


def test_sweep_refuses_mixed_settings(ctx: service.DataContext, cfg: BroadConfig) -> None:
    where = swept(ctx, cfg)
    assert ctx.alpaca_http is not None
    where.sweep_meta.write_text(json.dumps({"start": "x"}), encoding="utf-8")
    with pytest.raises(ValueError, match="other sweep settings"):
        broad.sweep(ctx.alpaca_http, where, cfg)
    where.sweep_meta.unlink()
    with pytest.raises(ValueError, match="settings are unknown"):
        broad.sweep(ctx.alpaca_http, where, cfg)


def test_plan_fetch_build_and_report(ctx: service.DataContext, cfg: BroadConfig, api: BroadApi) -> None:
    where = swept(ctx, cfg)
    untouched = {p: p.read_bytes() for p in (ctx.root / "reference").iterdir()}
    top100 = service.universe_path(ctx)
    top_list = {"effective_date": [date(2016, 4, 1)] * 2, "symbol": ["AAPL", "OLD"], "rank": [1, 2]}
    pd.DataFrame(top_list).to_parquet(top100)
    live = top100.read_bytes()
    aapl = ctx.cache.partition_path(Feed.SIP, Timeframe.DAY1, "AAPL", "all").read_bytes()

    plan = broad.fetch_plan(ctx, where, cfg)
    # DUST never traded enough, XETF is a fund; TWO.B is only in the directory; SPY has no listing here
    assert plan.candidates == ["AAPL", "GONE", "MSFT", "SPY", "TINY", "TWO.B"]
    assert plan.to_fetch == ["GONE", "SPY", "TWO.B"]
    assert "3 to fetch" in plan.line()
    with pytest.raises(ValueError, match="not cached"):
        broad.build(ctx, where, cfg, plan)
    with pytest.raises(ValueError, match="over the"):
        broad.fetch(ctx, plan, cfg.model_copy(update={"max_fetch_gb": 1e-9}))
    assert broad.fetch(ctx, plan, cfg) > 0
    again = broad.fetch_plan(ctx, where, cfg)
    assert again.to_fetch == []
    assert broad.fetch(ctx, again, cfg) == 0

    calls = len(api.requests)
    result = broad.build(ctx, where, cfg, again)
    ended = broad.endings(ctx, where, cfg)
    assert list(ended["symbol"]) == ["GONE"]
    assert ended["last_session"][0] == date(2016, 4, 15)
    pd.testing.assert_frame_equal(pd.read_parquet(where.table("endings")), ended)
    assert len(api.requests) == calls  # offline
    by_month = result.members.groupby("effective_date")["symbol"].apply(list).to_dict()
    assert by_month[date(2016, 4, 1)] == ["SPY", "AAPL", "MSFT", "GONE", "TWO.B", "TINY"]
    assert by_month[date(2016, 5, 2)] == [
        "SPY",
        "AAPL",
        "MSFT",
        "TWO.B",
        "TINY",
    ]  # GONE stopped trading 15 April
    top = pd.read_parquet(where.table("top"))
    assert set(top["symbol"]) == {"SPY", "AAPL"}
    assert set(top["band"]) == {"top"}

    jumps = broad.jumps_table(ctx, sorted(set(result.members["symbol"])), cfg, empty_actions())
    assert jumps.empty
    text = broad.quality_text(
        cfg, result.members, result.lives, result.renames, result.classes, result.excluded, jumps
    )
    assert "| 2016 | 1 | 1 | 1 |" in text  # GONE is the one series that ended
    assert "Unresolved: " in text
    # what the live services read is as it was
    assert {p: p.read_bytes() for p in (ctx.root / "reference").iterdir()} == untouched
    assert top100.read_bytes() == live
    assert ctx.cache.partition_path(Feed.SIP, Timeframe.DAY1, "AAPL", "all").read_bytes() == aapl


def test_a_top_100_ticker_dropped_as_a_rename_gets_its_ending(
    ctx: service.DataContext, cfg: BroadConfig
) -> None:
    """The bands keep a renamed company's later ticker only; the top-100 list still names the earlier one."""
    where = swept(ctx, cfg)
    plan = broad.fetch_plan(ctx, where, cfg)
    broad.fetch(ctx, plan, cfg)
    broad.build(ctx, where, cfg, broad.fetch_plan(ctx, where, cfg))
    renamed = [("OLD", date(2016, 4, 20)), ("GONE", date(2016, 4, 15)), ("LATE", date(2016, 4, 20))]
    renamed.append(("HALT", cfg.sweep.end))  # may only be halted
    lives = [(s, "NEW", date(2016, 1, 4), end) for s, end in renamed]
    lives.append(("TWIN", "GONE", date(2016, 1, 4), date(2016, 4, 15)))  # its later ticker died the same day
    pd.DataFrame(lives, columns=["dropped", "kept", "start", "end"]).to_parquet(where.table("renames"))
    before = broad.endings(ctx, where, cfg)  # no top-100 list here: members only
    assert before["symbol"].tolist() == ["GONE"]
    top = service.universe_path(ctx)
    pd.DataFrame({"symbol": ["OLD", "GONE", "HALT", "OLD", "TWIN"]}).to_parquet(top)
    table = broad.endings(ctx, where, cfg)
    pd.testing.assert_frame_equal(table[table["symbol"] == "GONE"], before)  # its own row wins
    assert table.to_dict("records")[1:] == [
        {"symbol": "OLD", "last_session": date(2016, 4, 20), "cause": "rename", "loss": 0.0},
        {**before.iloc[0], "symbol": "TWIN"},  # what its holders lost, not a free exit
    ]  # LATE was never in the list
    assert not list(where.folder.glob("endings*.tmp"))


def test_listing_evidence(ctx: service.DataContext, cfg: BroadConfig) -> None:
    where = swept(ctx, cfg)
    dated, undated = broad.load_spells(ctx, where)
    assert undated == {"OLDX": "Old X"}
    assert {"GONE", "AAPL", "MSFT", "LOST"} <= set(dated["symbol"])
    found = broad.load_listings(ctx, where, cfg).life_listing("LOST", date(2016, 1, 4), date(2016, 4, 15))
    assert found is not None
    assert found.type == "common"


def test_jumps_are_listed(
    ctx: service.DataContext, cfg: BroadConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    bars = daily_bars("A", {date(2016, 3, 1): 1.0, date(2016, 3, 2): 10.0})
    monkeypatch.setattr(broad, "_daily", lambda *_a: bars)
    table = broad.jumps_table(ctx, ["A"], cfg, empty_actions())
    assert table.to_dict("records") == [
        {"symbol": "A", "day": date(2016, 3, 2), "ratio": 10.0, "split_like": True}
    ]


def test_cutoffs_need_cached_bars(ctx: service.DataContext, cfg: BroadConfig) -> None:
    with pytest.raises(ValueError, match="no cached daily bars"):
        broad.yearly_cutoffs(ctx, ["NOPE"], cfg)


def test_actions_filed_under_the_old_ticker_follow_the_bars(
    ctx: service.DataContext, cfg: BroadConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """BLL split 2:1 and later became BALL: the bars are BALL's, the split is filed under BLL."""
    split, later = date(2016, 3, 2), date(2016, 5, 10)
    bars = daily_bars("BALL", {date(2016, 3, 1): 80.0, split: 40.0, date(2016, 3, 3): 40.0, later: 40.0})
    monkeypatch.setattr(broad, "_daily", lambda *_a: bars)
    filed = [
        ("1", "BLL", split, "split", 2.0, 0.0, ""),
        ("2", "BLL", date(2016, 3, 3), "split", 3.0, 0.0, ""),  # the bars don't show it
        ("3", "BLL", date(2016, 1, 4), "split", 3.0, 0.0, ""),  # before the first bar
        ("4", "BLL", date(2016, 3, 3), "dividend", 1.0, 0.2, ""),
        ("5", "BLL", date(2016, 3, 1), "dividend", 1.0, 0.3, ""),  # filed under both
        ("6", "BALL", date(2016, 3, 1), "dividend", 1.0, 0.3, ""),
        ("7", "BLL", later, "dividend", 1.0, 0.9, ""),  # a new company with the old ticker
    ]
    store_actions(ctx.actions, pd.DataFrame(filed, columns=list(ACTION_COLUMNS)))
    renames = pd.DataFrame(
        [("BLL", "BALL", date(2016, 1, 4), date(2016, 4, 29))], columns=list(RENAME_COLUMNS)
    )
    moved = broad.inherited_actions(ctx, renames, cfg)
    assert set(moved["symbol"]) == {"BALL"}
    assert sorted(moved["id"]) == ["1", "4"]
    assert len(broad.jumps_table(ctx, ["BALL"], cfg, empty_actions())) == 1
    assert broad.jumps_table(ctx, ["BALL"], cfg, moved).empty
    assert broad.inherited_actions(ctx, renames.iloc[:0], cfg).empty


def test_rows_of_the_company_that_had_the_ticker_before_are_dropped(
    ctx: service.DataContext, cfg: BroadConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """COR carries ABC's bars, but its old dividends are CoreSite's."""
    days = CAL.sessions(date(2016, 1, 4), date(2016, 5, 31))
    bars = daily_bars("ABC", dict.fromkeys(days, 80.0))
    monkeypatch.setattr(broad, "_daily", lambda _c, s, *_a: bars.rename(index={"ABC": s}))
    filed = [
        ("1", "COR", date(2016, 2, 1), "dividend", 1.0, 0.9, ""),  # CoreSite's
        ("2", "COR", date(2016, 3, 1), "dividend", 1.0, 0.3, ""),  # both have it: the company's own
        ("3", "ABC", date(2016, 3, 2), "dividend", 1.0, 0.3, ""),
        ("4", "COR", date(2016, 4, 28), "dividend", 1.0, 0.3, ""),  # next to the rename
        ("5", "COR", date(2016, 5, 16), "dividend", 1.0, 0.3, ""),  # after it
        ("6", "FRC", date(2016, 2, 1), "dividend", 1.0, 0.2, ""),  # filed under the new ticker only
    ]
    store_actions(ctx.actions, pd.DataFrame(filed, columns=list(ACTION_COLUMNS)))
    life = (date(2016, 1, 4), date(2016, 4, 29))
    renames = pd.DataFrame([("ABC", "COR", *life), ("FRCB", "FRC", *life)], columns=list(RENAME_COLUMNS))
    listings = broad.load_listings(ctx, swept(ctx, cfg), cfg)
    fixes = broad.foreign_actions(ctx, renames, listings, cfg)
    assert fixes[["id", "fix"]].to_dict("records") == [{"id": "1", "fix": "drop"}]
    moved = broad.inherited_actions(ctx, renames, cfg, fixes)
    assert moved.empty  # 3 is 2, filed a day later


def test_splits_the_bars_contradict_are_flagged(
    ctx: service.DataContext, cfg: BroadConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """NVS 2019-04-09: Alcon's spin-off filed as a 1:5 reverse split, with the price down 11%."""
    day = date(2016, 3, 2)
    bars = daily_bars("NVS", {date(2016, 3, 1): 94.93, day: 83.41, date(2016, 3, 3): 83.0})
    monkeypatch.setattr(broad, "_daily", lambda *_a: bars)
    filed = [
        ("1", "NVS", day, "split", 0.2, 0.0, ""),
        ("2", "NVS", date(2016, 3, 3), "split", 1.05, 0.0, ""),  # too small to judge by one day's move
        ("3", "NVS", date(2016, 1, 4), "split", 0.2, 0.0, ""),  # before the bars
    ]
    store_actions(ctx.actions, pd.DataFrame(filed, columns=list(ACTION_COLUMNS)))
    fixes = broad.misfiled_splits(ctx, {"NVS"}, cfg)
    assert fixes[["id", "fix"]].to_dict("records") == [{"id": "1", "fix": "flag"}]


def test_a_tickers_own_history_starts_where_the_config_says(
    ctx: service.DataContext, cfg: BroadConfig
) -> None:
    """AQB's bars were XON's until 2017: without them it is no twin, and XON keeps its own months."""
    where = swept(ctx, cfg)
    plan = broad.fetch_plan(ctx, where, cfg)
    broad.fetch(ctx, plan, cfg)
    plan = dataclasses.replace(plan, to_fetch=[])
    assert len(broad._same_bars(ctx, "AAPL", "AAPL", cfg)) == 104
    own = cfg.model_copy(update={"own_history_from": {"AAPL": date(2016, 5, 2)}})
    assert min(broad._same_bars(ctx, "AAPL", "AAPL", own)) == date(2016, 5, 2)
    built = broad.build(ctx, where, own, plan)
    months = set(built.members.loc[built.members["symbol"] == "AAPL", "effective_date"])
    assert months == set()  # 21 sessions by June are fewer than the 25 it needs
    lives = built.lives[built.lives["symbol"] == "AAPL"]
    assert lives.iloc[0].tolist()[1] == date(2016, 5, 2)


def test_missing_actions_are_looked_for_while_a_member(
    ctx: service.DataContext, cfg: BroadConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    days = CAL.sessions(date(2016, 1, 4), date(2016, 5, 31))
    day = date(2016, 3, 2)
    bars = daily_bars("SLGN", {d: 100.0 if d < day else 50.0 for d in days})
    monkeypatch.setattr(broad, "_daily", lambda *_a: bars)

    def found(member: date, extra: pd.DataFrame) -> list[date]:
        members = pd.DataFrame({"symbol": ["SLGN"], "effective_date": [member]})
        return list(broad.missing_actions(ctx, members, cfg, extra)["day"])

    assert found(date(2016, 2, 1), empty_actions()) == [day]
    assert found(date(2016, 5, 2), empty_actions()) == []
    split = pd.DataFrame([("1", "SLGN", day, "split", 2.0, 0.0, "")], columns=list(ACTION_COLUMNS))
    assert found(date(2016, 2, 1), split) == []
    ctx.actions.added, ctx.actions.calendar = split, CAL  # a row in the added table explains it too
    assert found(date(2016, 2, 1), empty_actions()) == []
