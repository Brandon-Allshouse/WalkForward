"""Broad universe: security types, lives, renames, share classes, membership (hand-computed), no lookahead."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date

import pandas as pd
import pytest

from tests.data.conftest import CAL, daily_bars, set_cell
from walkforward.data.broad_universe import (
    Band,
    BroadConfig,
    BroadResult,
    Listings,
    SecurityType,
    band_members,
    build_members,
    company_key,
    lives,
    load_broad_config,
    same_family,
    screen_sweep,
    security_type,
    twin_keys,
    unexplained_jumps,
    unit_issuer,
    unlisted_events,
)
from walkforward.data.sources.base import empty_actions

START, END = date(2016, 1, 1), date(2016, 6, 1)
SESSIONS = CAL.sessions(START, date(2016, 6, 30))
SPELL_COLUMNS = ["symbol", "name", "etf", "test_issue", "first_seen", "last_seen"]
Spell = tuple[str, str, date, date]


def config(**membership: object) -> BroadConfig:
    return BroadConfig.model_validate(
        {
            "name": "t",
            "sweep": {"end": END},
            "membership": {
                "dollar_volume_days": 3,
                "min_history_sessions": 5,
                "max_gap_sessions": 4,
                **membership,
            },
            "bands": {"top": {"first": 1, "last": 2}, "rest": {"first": 3, "last": 4}},
            "quality": {"returns_end": date(2016, 5, 31)},
        }
    )


def listings(*spells: Spell, etf: tuple[str, ...] = (), undated: Mapping[str, str] | None = None) -> Listings:
    rows = [(s, n, s in etf, False, a, b) for s, n, a, b in spells]
    return Listings(pd.DataFrame(rows, columns=SPELL_COLUMNS), START, undated)


def always(*symbols: str) -> list[Spell]:
    return [(s, f"{s} Corp Common Stock", START, date(2016, 12, 31)) for s in symbols]


def flat(
    symbol: str, price: float, volume: float, start: date = START, end: date = date(2016, 6, 30)
) -> pd.DataFrame:
    return daily_bars(symbol, {d: price for d in SESSIONS if start <= d <= end}, volume)


def run(
    bars: Mapping[str, pd.DataFrame], evidence: Listings, cfg: BroadConfig | None = None, end: date = END
) -> BroadResult:
    return build_members(
        bars.items(), calendar=CAL, listings=evidence, history_start=START, end=end, config=cfg or config()
    )


def on(result: BroadResult, effective: date) -> list[str]:
    m = result.members
    return list(m[m["effective_date"] == effective].sort_values("rank")["symbol"])


# ---------------------------------------------------------------- types
@pytest.mark.parametrize(
    ("name", "etf", "expected"),
    [
        ("Hasbro, Inc. - Common Stock", False, "common"),
        ("Enterprise Products Partners L.P. Common Units", False, "common"),
        ("Azul S.A. American Depositary Shares (each representing three preferred shares)", False, "common"),
        ("Preferred Bank - Common Stock", False, "common"),
        ("Unit Corporation Common Stock", False, "common"),
        ("Barclays PLC 8.125% American Depositary Shares", False, "other"),
        ("Corts 7.625 Pfd Common Stock", False, "other"),
        ("Huntington Bancshares - Depositary Shares", False, "other"),
        ("Sandisk Corporation - Common Stock When-Issued", False, "common"),
        ("GraniteShares Gold Trust Shares of Beneficial Interest", False, "fund"),
        ("Hersha Hospitality Trust Class A Common Shares of Beneficial Interest", False, "common"),
        ("Foo Inc. - Warrants", False, "other"),
        ("Foo Corp. Units, each consisting of one share and one warrant", False, "other"),
        ("iShares Core Something ETF", False, "fund"),
        ("Plain Name", True, "fund"),
        ("VelocityShares 3X Long Natural Gas ETN", False, "fund"),
        ("BlackRock Taxable Municipal Bond Trust Common Shares of Beneficial Interest", False, "fund"),
        ("Software Acquisition Group Inc. - Class A Common Stock", False, "spac"),
        ("Churchill Capital Corp XIII - Class A Ordinary Shares", False, "spac"),
        ("Main Street Capital Corporation Common Stock", False, "common"),
        ("  ", False, "unresolved"),
    ],
)
def test_security_type(name: str, etf: bool, expected: str) -> None:
    assert security_type(name, etf).value == expected


def test_test_issues_are_not_stocks() -> None:
    assert security_type("NASDAQ TEST STOCK", test_issue=True) is SecurityType.OTHER


def test_company_key_ignores_the_share_class_but_not_a_tracking_stock() -> None:
    assert company_key("Alphabet Inc. - Class C Capital Stock") == company_key(
        "Alphabet Inc. - Class A Common Stock"
    )
    assert company_key("Berkshire Hathaway Inc. New Common Stock") == company_key(
        "Berkshire Hathaway Inc. Common Stock"
    )
    assert company_key("Liberty Media Corp - Series A Liberty Formula One Common Stock") != company_key(
        "Liberty Media Corp - Series A Liberty SiriusXM Common Stock"
    )


def test_unit_issuer() -> None:
    assert unit_issuer("RTPU", "Reinvent Partners - Units, each of one share") == ("RTP", "reinvent partners")
    assert unit_issuer("RTP.U", "Reinvent Partners Units, each of one share") == ("RTP", "reinvent partners")
    assert unit_issuer("EDU", "New Oriental Education") is None
    assert unit_issuer("RTP", "Reinvent Partners - Units") is None


# ---------------------------------------------------------------- lives
def test_lives_split_only_on_long_gaps() -> None:
    days = SESSIONS[:3] + SESSIONS[7:9] + SESSIONS[14:16]  # gaps of 4 and 5 missing sessions
    assert lives(days, CAL, 4) == [(days[0], days[4]), (days[5], days[6])]
    assert lives([], CAL, 4) == []


# ---------------------------------------------------------------- membership
def test_hand_computed_ranks_bands_and_filters() -> None:
    bars = {
        "BIG": flat("BIG", 100.0, 3e6),  # 300M a day
        "MID": flat("MID", 50.0, 4e6),  # 200M
        "SML": flat("SML", 10.0, 1e7),  # 100M
        "TINY": flat("TINY", 10.0, 1e6),  # 10M
        "LAST": flat("LAST", 10.0, 1e5),  # rank 5: below max_rank 4
        "PENNY": flat("PENNY", 4.99, 1e9),
        "FUND": flat("FUND", 100.0, 1e9),
    }
    r = run(bars, listings(*always(*bars), etf=("FUND",)))
    assert on(r, date(2016, 3, 1)) == ["BIG", "MID", "SML", "TINY"]
    march = r.members[r.members["effective_date"] == date(2016, 3, 1)]
    assert list(march["rank"]) == [1, 2, 3, 4]
    assert list(march["band"]) == ["top", "top", "rest", "rest"]
    assert list(march["decision_date"].unique()) == [date(2016, 2, 29)]
    assert march["dollar_volume"].iloc[0] == pytest.approx(3e8)
    assert r.excluded == {"fund": 5}  # February..June
    assert list(band_members(march, Band(first=3, last=4))["symbol"]) == ["SML", "TINY"]


def test_dollar_volume_is_the_trailing_mean_at_the_decision_date() -> None:
    # decided 2016-02-29 on 25, 26 and 29 February: (10 + 20 + 30) x 1M / 3 = 20M; 1 March (x100) unseen
    closes = {d: 10.0 for d in SESSIONS if d <= date(2016, 2, 25)}
    closes |= {date(2016, 2, 26): 20.0, date(2016, 2, 29): 30.0, date(2016, 3, 1): 3000.0}
    r = run({"A": daily_bars("A", closes)}, listings(*always("A")), end=date(2016, 3, 1))
    row = r.members[r.members["effective_date"] == date(2016, 3, 1)].iloc[0]
    assert (row["dollar_volume"], row["close"]) == (pytest.approx(2e7), 30.0)


def test_no_lookahead_truncation() -> None:
    """Membership through March is the same whether or not later bars exist."""
    bars = {
        s: flat(s, p, v)
        for s, p, v in [("A", 20.0, 1e6), ("B", 30.0, 1e6), ("C", 40.0, 1e6), ("D", 5.0, 9e6)]
    }
    bars["B"] = pd.concat(
        [flat("B", 30.0, 1e6, end=date(2016, 3, 31)), flat("B", 900.0, 1e9, start=date(2016, 4, 1))]
    )
    evidence = listings(*always(*bars))
    full = run(bars, evidence).members
    cut = date(2016, 3, 31)
    ts = pd.Timestamp("2016-04-01", tz="UTC")
    short = {s: b[b.index.get_level_values("timestamp") < ts] for s, b in bars.items()}
    early = run(short, evidence, end=cut).members
    pd.testing.assert_frame_equal(full[full["decision_date"] < cut].reset_index(drop=True), early)


def test_a_delisted_name_is_a_member_until_its_last_month_and_absent_after() -> None:
    bars = {"DEAD": flat("DEAD", 50.0, 1e6, end=date(2016, 4, 12)), "LIVE": flat("LIVE", 10.0, 1e6)}
    r = run(bars, listings(("DEAD", "Dead Co Common Stock", START, date(2016, 4, 1)), *always("LIVE")))
    assert [("DEAD" in on(r, d)) for d in (date(2016, 4, 1), date(2016, 5, 2), date(2016, 6, 1))] == [
        True,
        False,
        False,
    ]
    life = r.lives[r.lives["symbol"] == "DEAD"].iloc[0]
    assert life["end"] == date(2016, 4, 12)


def test_a_reused_ticker_starts_over_and_is_typed_by_its_own_listing() -> None:
    old = flat("SHLD", 50.0, 1e6, end=date(2016, 2, 12))
    new = flat("SHLD", 30.0, 1e6, start=date(2016, 3, 21))
    evidence = listings(
        ("SHLD", "Sears Holdings Corporation - Common Stock", START, date(2016, 2, 12)),
        ("SHLD", "Global X Defense Tech ETF", date(2016, 3, 22), date(2016, 6, 30)),
    )
    r = run({"SHLD": pd.concat([old, new])}, evidence)
    assert list(r.members["effective_date"]) == [date(2016, 2, 1)]  # Sears; the ETF never
    assert list(r.lives["type"]) == ["common", "fund"]
    # a second *company* is a member again, but only once it has its own history
    both = listings(
        ("SHLD", "Sears Holdings Corporation - Common Stock", START, date(2016, 2, 12)),
        ("SHLD", "Shield Corp Common Stock", date(2016, 3, 22), date(2016, 6, 30)),
    )
    late = run({"SHLD": pd.concat([old, new])}, both, config(min_history_sessions=12))
    assert list(late.members["effective_date"]) == [date(2016, 2, 1), date(2016, 5, 2), date(2016, 6, 1)]
    assert list(late.members["life_start"].unique()) == [SESSIONS[0], date(2016, 3, 21)]


def test_filler_bars_between_two_uses_of_a_ticker_are_not_trading() -> None:
    """Alpaca repeats a dead ticker's last price with zero volume until the ticker is used again."""
    old = flat("DOW", 66.65, 1e6, end=date(2016, 2, 12))
    filler = flat("DOW", 66.65, 0.0, start=date(2016, 2, 16), end=date(2016, 4, 15))
    new = flat("DOW", 55.0, 1e6, start=date(2016, 4, 18))
    names = listings(
        ("DOW", "Dow Chemical Company Common Stock", START, date(2016, 2, 12)),
        ("DOW", "Dow Inc. Common Stock", date(2016, 4, 18), date(2016, 6, 30)),
    )
    bars = pd.concat([old, filler, new])
    r = run({"DOW": bars}, names, config(min_history_sessions=12))
    assert list(r.lives["end"]) == [date(2016, 2, 12), date(2016, 6, 30)]
    assert list(r.members["effective_date"]) == [date(2016, 2, 1), date(2016, 6, 1)]  # 1 May: too new
    assert unexplained_jumps("DOW", bars, empty_actions(), config().quality, 4) == []


def test_a_renamed_company_is_one_member_under_its_surviving_ticker() -> None:
    """HFC became DINO: Alpaca serves the same bars under both, and HFC's stop at the rename."""
    dino = flat("DINO", 68.43, 7.64e6)
    hfc = flat("HFC", 68.43, 7.64e6, end=date(2016, 5, 6))
    r = run({"DINO": dino, "HFC": hfc}, listings(*always("DINO", "HFC")))
    assert set(r.members["symbol"]) == {"DINO"}
    assert r.renames.to_dict("records") == [
        {"dropped": "HFC", "kept": "DINO", "start": CAL.sessions(START, END)[0], "end": date(2016, 5, 6)}
    ]
    assert (r.members["rank"] == 1).all()


def test_twins_match_despite_rounding_in_the_rolling_mean() -> None:
    rows = pd.DataFrame(
        {
            "decision_date": [END, END, END],
            "dollar_volume": [0.1 + 0.2, 0.3, 0.3001],
            "close": [5.0, 5.0, 5.0],
        }
    )
    assert list(twin_keys(rows).duplicated(keep=False)) == [True, True, False]


def test_an_unresolved_survivor_takes_its_old_tickers_type() -> None:
    bars = {"NEW": flat("NEW", 20.0, 1e6), "OLD": flat("OLD", 20.0, 1e6, end=date(2016, 5, 6))}
    r = run(bars, listings(("OLD", "Old Co Common Stock", START, END)))
    assert set(r.members.loc[r.members["effective_date"] < date(2016, 5, 6), "security_type"]) == {"common"}


def test_only_the_most_traded_share_class_is_kept() -> None:
    bars = {"BRK.A": flat("BRK.A", 9000.0, 1e3), "BRK.B": flat("BRK.B", 60.0, 1e6)}
    evidence = listings(
        ("BRK.A", "Berkshire Hathaway Inc. Common Stock", START, END),
        ("BRK.B", "Berkshire Hathaway Inc. New Common Stock", START, END),
    )
    r = run(bars, evidence)
    assert set(r.members["symbol"]) == {"BRK.B"}
    assert set(r.classes["dropped"]) == {"BRK.A"}
    assert set(r.classes["kept"]) == {"BRK.B"}
    assert set(run(bars, evidence, config(one_class_per_company=False)).members["symbol"]) == {
        "BRK.A",
        "BRK.B",
    }


def test_share_classes_need_related_tickers() -> None:
    for a, b in (("GOOG", "GOOGL"), ("BRK.A", "BRK.B"), ("LBTYA", "LBTYK"), ("LEN", "LEN.B"), ("Z", "ZG")):
        assert same_family(a, b)
    for a, b in (("IBCP", "INDB"), ("EXPR", "AXP"), ("FUN", "SIX"), ("TVC", "TVE")):
        assert not same_family(a, b)
    bars = {"IBCP": flat("IBCP", 20.0, 1e6), "INDB": flat("INDB", 60.0, 1e6)}
    names = [(s, "Independent Bank Corporation - Common Stock", START, END) for s in bars]
    assert set(run(bars, listings(*names)).members["symbol"]) == set(bars)


def test_a_shell_is_a_member_only_after_its_merger() -> None:
    merged = date(2016, 4, 5)
    evidence = listings(
        ("DEAL", "Deal Acquisition Corp. - Class A Common Stock", START, date(2016, 4, 1)),
        ("DEAL", "Operating Co - Common Stock", merged, date(2016, 6, 30)),
    )
    r = run({"DEAL": flat("DEAL", 10.0, 1e7)}, evidence)
    assert list(r.members["effective_date"]) == [date(2016, 5, 2), date(2016, 6, 1)]
    assert r.excluded["spac"] >= 1


def test_a_shell_is_recognised_by_its_units_or_its_old_ticker() -> None:
    by_units = listings(
        ("RTP", "Reinvent Partners - Class A Ordinary Shares", START, END),
        ("RTPU", "Reinvent Partners - Units, each of one share and one warrant", START, END),
    )
    assert run({"RTP": flat("RTP", 10.0, 1e7)}, by_units).members.empty
    # Alpaca files the shell's bars under the merged company's ticker too: the old ticker's type decides
    bars = {"JOBY": flat("JOBY", 10.0, 1e7), "SHEL": flat("SHEL", 10.0, 1e7, end=date(2016, 4, 15))}
    by_twin = listings(
        ("SHEL", "Shell Acquisition Corp", START, date(2016, 4, 15)),
        ("JOBY", "Joby Inc Common Stock", date(2016, 4, 18), END),
    )
    assert list(run(bars, by_twin).members["effective_date"]) == [date(2016, 5, 2), date(2016, 6, 1)]


def test_unresolved_tickers_are_kept_and_flagged_or_left_out() -> None:
    bars = {"WHO": flat("WHO", 20.0, 1e6)}
    kept = run(bars, listings())
    assert set(kept.members["security_type"]) == {"unresolved"}
    left_out = run(bars, listings(), config(include_unresolved=False))
    assert left_out.members.empty
    assert left_out.excluded == {"unresolved": 5}
    named = run(bars, listings(undated={"WHO": "Who Inc. Common Stock"}))
    assert set(named.members["security_type"]) == {"common"}


def test_empty_inputs() -> None:
    assert run({}, listings()).members.empty
    assert run({"A": flat("A", 1.0, 1.0).iloc[:0]}, listings()).members.empty
    assert run({}, listings(), end=date(2016, 1, 5)).lives.empty


# ---------------------------------------------------------------- jumps, screen, config
def test_unexplained_jumps_flags_a_missing_split_and_respects_actions_and_the_holdout() -> None:
    d = SESSIONS[:6]
    bars = daily_bars("A", {d[0]: 1.0, d[1]: 10.0, d[2]: 10.0, d[3]: 4.0, d[4]: 4.0, d[5]: 40.0})
    limits = config().quality
    jumps = unexplained_jumps("A", bars, empty_actions(), limits, 4)
    assert [(j.day, j.split_like) for j in jumps] == [(d[1], True), (d[3], False), (d[5], True)]
    split = pd.DataFrame({"kind": ["split"], "ex_date": [d[1]]})
    assert [j.day for j in unexplained_jumps("A", bars, split, limits, 4)] == [d[3], d[5]]
    early = limits.model_copy(update={"returns_end": d[4]})
    assert [j.day for j in unexplained_jumps("A", bars, split, early, 4)] == [d[3]]
    assert unexplained_jumps("A", bars.iloc[:0], split, limits, 4) == []


def broken(day: int, ratio: float, *, volume: float = 1e6, back: bool = False) -> pd.DataFrame:
    """100 until session `day`, then 100 x ratio; `back`: the price returns the next session."""
    after = {d: 100.0 if back and i > day else 100.0 * ratio for i, d in enumerate(SESSIONS) if i >= day}
    bars = daily_bars("A", dict.fromkeys(SESSIONS[:day], 100.0) | after)
    set_cell(bars, day, "volume", volume)
    return bars


def test_unlisted_events_are_calm_lasting_breaks_without_an_action() -> None:
    limits = config().quality
    got = unlisted_events("A", broken(30, 0.5), empty_actions(), limits)
    assert [(e.day, e.opened, e.held, e.shares) for e in got] == [(SESSIONS[30], 0.5, 0.5, 1.0)]
    assert unlisted_events("A", broken(30, 0.81), empty_actions(), limits) == []  # too small
    assert unlisted_events("A", broken(30, 0.5, volume=5e6), empty_actions(), limits) == []  # news
    assert unlisted_events("A", broken(30, 0.5, back=True), empty_actions(), limits) == []  # a wrong print
    assert unlisted_events("A", broken(30, 0.5).iloc[:1], empty_actions(), limits) == []


@pytest.mark.parametrize(
    ("at", "kind", "cash", "detail", "explained"),
    [
        (30, "spinoff", 0.0, "", True),
        (33, "other", 0.0, "reverse_splits", True),
        (30, "other", 0.0, "name_changes OLD -> A", False),
        (30, "other", 0.0, "stock_mergers", False),
        (34, "split", 0.0, "", False),
        (30, "dividend", 10.0, "", True),
        (30, "dividend", 9.0, "", False),
    ],
)
def test_an_action_nearby_explains_a_break(
    at: int, kind: str, cash: float, detail: str, explained: bool
) -> None:
    listed = pd.DataFrame({"ex_date": [SESSIONS[at]], "kind": [kind], "amount": [cash], "detail": [detail]})
    assert (unlisted_events("A", broken(30, 0.5), listed, config().quality) == []) is explained


def test_jumps_across_lives_are_not_moves() -> None:
    bars = pd.concat(
        [flat("A", 1.0, 1.0, end=date(2016, 1, 8)), flat("A", 50.0, 1.0, start=date(2016, 3, 1))]
    )
    assert unexplained_jumps("A", bars, empty_actions(), config().quality, 4) == []


def test_screen_keeps_collapsed_names_and_drops_funds() -> None:
    cut = {2016: 1e7}  # bar: 0.5 x 3 days x 10M = 15M a year
    bars = {
        "CRASH": [("2016-01-01", 0.05, 2e6)],  # 0.1M at its last price, 20M at the $10 floor
        "PRIOR": [("2016-01-01", 80.0, 1e5), ("2017-01-01", 0.5, 2.5e5)],  # 2017 at 2016's close: 20M
        "SMALL": [("2016-01-01", 12.0, 1e6)],
        "FUND": [("2016-01-01", 100.0, 1e9)],
    }
    evidence = listings(*always("FUND"), etf=("FUND",))
    assert screen_sweep(bars, evidence, cut, config()) == ["CRASH", "PRIOR"]


def test_config_file_and_validation() -> None:
    cfg = load_broad_config()
    assert cfg.max_rank == 1500
    assert cfg.rate_limit_per_minute <= 100
    assert cfg.quality.returns_end <= date(2026, 6, 18)
    assert cfg.own_history_from == {"AQB": date(2017, 1, 19)}
    with pytest.raises(ValueError, match="last is before first"):
        Band(first=5, last=2)
