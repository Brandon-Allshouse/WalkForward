"""Always holding the same positions: by hand, and made-up rules with and without skill."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from tests.engine.conftest import CAL, Scripted, daily, sessions
from walkforward.config import PortfolioConfig
from walkforward.data.bars import daily_timestamp
from walkforward.engine.backtest import Backtest, Ending
from walkforward.engine.orders import ExitReason
from walkforward.research.deflated_sharpe import gain_test, without_rounding
from walkforward.research.holding import always_holding, average_shares, positions
from walkforward.research.metrics import session_equity
from walkforward.strategies.base import ADJ_FACTOR

NONE = pd.DataFrame(columns=["symbol", "ex_date", "kind", "ratio", "amount"])


# ---------------------------------------------------------------- always_holding
def test_always_holding_by_hand() -> None:
    """A is held on two of four evenings that count, so half of it always; B only trades on two sessions and
    is held on one of them. Idle cash earns 1% on what is left."""
    nan = np.nan
    weights = np.array([[1.0, 0.0], [1.0, 0.0], [0.0, 0.4], [0.0, 0.0], [0.7, 0.7]])  # the last never counts
    returns = np.array([[nan, nan], [0.02, nan], [0.04, nan], [-0.02, 0.10], [0.06, -0.10]])
    got = always_holding(weights, returns, gap=0)
    assert got == pytest.approx([0.0, 0.01, 0.02, -0.01 + 0.02, 0.03 - 0.02])
    cash = always_holding(weights, returns, np.full(5, 0.01), gap=0)
    assert cash - got == pytest.approx([0.01, 0.005, 0.005, 0.003, 0.003])


def test_the_average_leaves_out_the_sessions_after_each_return() -> None:
    """Held on the evenings before the 3rd and 4th of five returns; each average leaves out the two sessions
    after its own return and divides by what is left. Sessions without a price don't count at all. What is
    missing to the two share-days held is added in five equal parts."""
    nan = np.nan
    weights = np.array([[0.0], [0.0], [1.0], [0.5], [1.0], [0.0], [9.0]])
    returns = np.array([[nan], [0.1], [0.1], [0.1], [nan], [0.1], [0.1]])
    # held before each known return: 0, 0, 1, 1, 0
    average = np.array([(0 + 1 + 0) / 3, (0 + 0 + 0) / 3, (0 + 0 + 1) / 3, (0 + 0 + 1 + 1) / 4, 2 / 5])
    got = average_shares(weights, returns, 2)[:, 0]
    assert got[[1, 2, 3, 5, 6]] == pytest.approx(average + (2 - average.sum()) / 5)
    assert got.sum() == pytest.approx(2.0)
    assert got[[0, 4]].tolist() == [0.0, 0.0]
    assert average_shares(weights, returns, 0)[[1, 2, 3, 5, 6], 0] == pytest.approx([2 / 5] * 5)
    past = np.array([0, 0, 1 / 3, 2 / 4, 2 / 5])  # shorter than the gap: the past only, then topped up
    got = average_shares(weights, returns, 99)[[1, 2, 3, 5, 6], 0]
    assert got == pytest.approx(past + (2 - past.sum()) / 5)


def test_an_average_that_holds_too_much_is_scaled_down() -> None:
    """Held on the first two of four sessions only: 1, 1, 2/3 and 1/2 are 19/6 share-days instead of 2."""
    weights, returns = np.array([[1.0], [1.0], [0.0], [0.0], [0.0]]), np.full((5, 1), 0.1)
    returns[0] = np.nan
    got = average_shares(weights, returns, 99)[1:, 0]
    assert got == pytest.approx(np.array([1, 1, 2 / 3, 1 / 2]) * 12 / 19)


def test_long_and_short_positions_keep_their_sign_total_and_bound() -> None:
    """At random: long only, short only, and long and short in turn, on listings of any length."""
    rng = np.random.default_rng(5)
    for n in (2, 30, 252, 300, 800):
        for sign in ((0, 1), (-1, 0), (-1, 1)):
            w = rng.uniform(*sign, (n, 1)) * np.repeat(rng.integers(2, size=(n // 10 + 1, 1)), 10, axis=0)[:n]
            r = np.full((n, 1), 0.1)
            r[0] = np.nan
            got = average_shares(w, r, 252)
            assert got.sum() == pytest.approx(w[:-1].sum())
            assert sign[0] * 2 <= got.min()
            assert got.max() <= sign[1] * 2
    short = always_holding(-np.ones((300, 1)), np.vstack([[np.nan], np.full((299, 1), 0.01)]), gap=252)
    assert short[1:] == pytest.approx(-0.01 * np.ones(299), rel=0.02)


def test_overlapping_listings_can_borrow_and_pay_for_it() -> None:
    """Ten funds, all listed from the start; the k-th ends after k months and is held in its last one. Early on
    the copy holds part of all ten: more than the account, but as much in total. A bill fund is no gain then."""
    n, month = 211, 21
    w, r, bills = np.zeros((n, 10)), np.full((n, 10), np.nan), np.full(n, 0.0002)
    for k in range(10):
        r[1 : (k + 1) * month + 1, k] = 0.0002
        w[k * month : (k + 1) * month, k] = 1.0
    shares = average_shares(w, r, 252).sum(axis=1)
    assert 2 < shares.max() < 3.5
    assert shares.sum() == pytest.approx(210)
    assert always_holding(w, r, bills, gap=252) == pytest.approx(bills)


def test_a_short_position_does_not_earn_interest_twice() -> None:
    got = always_holding(np.full((3, 1), -0.5), np.array([[np.nan], [0.02], [0.02]]), np.full(3, 0.01), gap=0)
    assert got == pytest.approx([0.01, 0.0, 0.0])


def test_a_later_price_never_reaches_an_earlier_position() -> None:
    """The weight at a close earns the next session's return: changing the last weight changes nothing."""
    rng = np.random.default_rng(0)
    w, r = rng.random((50, 3)), rng.normal(size=(50, 3))
    other = w.copy()
    other[-1] = 9.0
    assert always_holding(other, r, gap=0).tolist() == always_holding(w, r, gap=0).tolist()


def test_unusable_input_is_refused() -> None:
    with pytest.raises(ValueError, match="same sessions"):
        always_holding(np.ones((3, 1)), np.ones((2, 1)), gap=0)
    with pytest.raises(ValueError, match="same sessions"):
        always_holding(np.ones((0, 1)), np.ones((0, 1)), gap=0)
    with pytest.raises(ValueError, match="without a price"):
        always_holding(np.array([[1.0], [np.nan]]), np.ones((2, 1)), gap=0)


# ---------------------------------------------------------------- positions
D = sessions(date(2024, 1, 2), 6)


def fills(*rows: tuple[int, str, float]) -> pd.DataFrame:
    """(session, symbol, signed shares)."""
    return pd.DataFrame(
        [
            {"symbol": s, "side": "buy" if q > 0 else "sell", "quantity": abs(q), "reason": "strategy"}
            for _, s, q in rows
        ],
        index=pd.DatetimeIndex([daily_timestamp(D[i]) for i, _, _ in rows], name="timestamp"),
    )


def book(values: list[float], total: float = 1000.0) -> tuple[pd.Series, pd.Series]:
    """An account of 1,000 a day with this much invested."""
    index = pd.Index(D, name="session")
    return pd.Series(total, index), pd.Series(total - np.array(values), index)


def bars_of(
    symbol: str, closes: list[float], factor: list[float] | None = None, days: list[date] = D
) -> pd.DataFrame:
    out = daily(symbol, days, closes)
    out[ADJ_FACTOR] = factor or 1.0
    return out


def test_positions_by_hand() -> None:
    """Ten shares bought on the second day, split 2 for 1 on the fourth, half sold on the fifth; a dividend of
    1 on the third (factor 0.99 before it)."""
    raw = [100.0, 100.0, 99.0, 50.0, 55.0, 55.0]
    bars = bars_of("A", raw, [0.495, 0.495, 0.5, 1.0, 1.0, 1.0])
    split = pd.DataFrame([{"symbol": "A", "ex_date": D[3], "kind": "split", "ratio": 2.0, "amount": 0.0}])
    equity, cash = book([0, 1000, 990, 1000, 550, 550])
    w, r = positions(fills((1, "A", 10), (4, "A", -10)), bars, split, equity, cash, gap=0)
    assert w[:, 0] == pytest.approx([0, 1.0, 0.99, 1.0, 0.55, 0.55])
    assert np.isnan(r[0, 0])
    assert r[1:, 0] == pytest.approx([0.0, 0.0, 50 / 49.5 - 1, 0.1, 0.0])
    with pytest.raises(ValueError, match=f"don't match the account on {D[3]}"):
        positions(fills((1, "A", 10), (4, "A", -10)), bars, NONE, equity, cash, gap=0)  # the split is missing


def test_a_missing_bar_keeps_the_last_price_and_a_symbol_without_bars_is_refused() -> None:
    bars = bars_of("A", [10.0, 10.0, 12.0, 12.0, 12.0], days=[d for i, d in enumerate(D) if i != 2])
    equity, cash = book([0, 100, 100, 120, 120, 120])
    w, r = positions(fills((1, "A", 10)), bars, NONE, equity, cash, gap=0)
    assert w[:, 0] == pytest.approx([0, 0.1, 0.1, 0.12, 0.12, 0.12])
    assert np.isnan(r[2, 0])  # unknown that day, all of it the next
    assert r[3, 0] == pytest.approx(0.2)
    with pytest.raises(ValueError, match="B was traded but has no bars"):
        positions(fills((1, "B", 10)), bars, NONE, equity, cash, gap=0)
    none = positions(fills(), bars, NONE, *book([0] * 6), gap=0)
    assert none[0].shape == (6, 0)
    assert not always_holding(*none, gap=0).any()


def test_a_ticker_that_ends_takes_its_loss_and_a_new_company_starts_afresh() -> None:
    bars = bars_of("A", [10.0, 10.0, 80.0, 88.0], days=[D[0], D[1], D[4], D[5]])
    equity, cash = book([100, 100, 0, 0, 0, 0])
    sold = fills((0, "A", 10), (2, "A", -10))
    w, r = positions(sold, bars, NONE, equity, cash, {"A": [Ending(D[1], 0.3)]}, gap=0)
    assert r[1:3, 0] == pytest.approx([0.0, -0.3])
    assert np.isnan(r[[0, 3, 4, 5], 0]).all()
    assert np.isnan(r[:5, 1]).all()  # the new company has its own column, and no return from 10 to 80
    assert r[5, 1] == pytest.approx(0.1)
    assert not w[:, 1].any()


# ---------------------------------------------------------------- against the engine's own books
def engine_run(
    target: float, days: list[date], raw: list[float], *, splits: dict[date, float] | None = None,
    loss: float | None = None, last: date | None = None, short: bool = False,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.Series, pd.Series, dict[str, list[Ending]]]:  # fmt: skip
    """The engine holds A at `target` until its last session; Z trades every day of `days`' calendar span."""
    bars = pd.concat([bars_of("A", raw, days=days), bars_of("Z", [10.0] * len(D), days=D)]).sort_index()
    if last is None:
        bars = bars[bars.index.get_level_values("symbol") == "A"]
    rows = [
        {"symbol": "A", "ex_date": d, "kind": "split", "ratio": r, "amount": 0.0}
        for d, r in (splits or {}).items()
    ]
    actions = pd.DataFrame(rows, columns=NONE.columns) if rows else NONE
    endings = {"A": [Ending(last, loss or 0.0)]} if last else {}
    config = PortfolioConfig(shorting_enabled=short, max_position_fraction=1.0)
    book = Backtest(
        Scripted(lambda ctx, data: {"A": target} if last is None or ctx.session < last else None), bars,
        calendar=CAL, portfolio=config, actions=actions, endings=endings,
    ).run()  # fmt: skip
    return (
        bars,
        actions,
        book.fills,
        session_equity(book.equity),
        session_equity(book.equity["cash"]),
        endings,
    )


def test_a_split_on_the_day_an_ended_ticker_is_settled() -> None:
    """The engine settles the old shares first and applies the day's splits afterwards."""
    bars, actions, sold, equity, cash, endings = engine_run(
        0.5, D[:4], [10.0] * 4, splits={D[4]: 4.0}, loss=0.3, last=D[3]
    )
    assert sold["reason"].iloc[-1] == ExitReason.DELISTED
    w, r = positions(sold, bars, actions, equity, cash, endings, gap=0)
    a = sorted(set(sold["symbol"])).index("A")
    assert w[3, a] > 0.4
    assert w[4:, a].tolist() == [0.0, 0.0]
    assert r[4, a] == pytest.approx(-0.3)


def test_a_short_gains_nothing_from_a_settlement_loss() -> None:
    bars, actions, sold, equity, cash, endings = engine_run(
        -0.2, D[:4], [10.0] * 4, loss=1.0, last=D[3], short=True
    )
    w, r = positions(sold, bars, actions, equity, cash, endings, gap=0)
    assert w[3].sum() == pytest.approx(-0.2, abs=0.01)
    assert (equity / equity.shift(1) - 1).iloc[4] == pytest.approx(0.0, abs=1e-4)
    assert always_holding(w, r, gap=0)[4] == 0.0


def test_a_split_on_a_session_without_any_bar_follows_the_engine() -> None:
    """Nothing in the run traded on the third day, so the engine never ran it nor applied its split."""
    days = [d for d in D if d != D[2]]
    bars, actions, bought, equity, cash, _ = engine_run(0.5, days, [10.0] * 5, splits={D[2]: 2.0})
    assert D[2] not in equity.index
    w, r = positions(bought, bars, actions, equity, cash, days=pd.Index(D, name="session"), gap=0)
    assert w.shape == (6, 1)
    assert w[2, 0] == w[1, 0] > 0.4
    assert np.isnan(r[2, 0])


def test_only_each_sessions_last_bar_counts() -> None:
    """Minute bars: the close is the last one of the day, whatever the order of the symbols."""
    minutes = [daily_timestamp(d) + pd.Timedelta(hours=9, minutes=30 + m) for d in D for m in range(3)]
    index = pd.MultiIndex.from_product([minutes, ["B", "A"]], names=["timestamp", "symbol"])
    price = np.array([100.0 + 10 * (i // 6) + (i % 6 // 2 - 2) + (i % 2) for i in range(len(index))])
    bars = pd.DataFrame({"close": price, ADJ_FACTOR: 1.0}, index=index)
    closes = np.array([101.0 + 10 * i for i in range(6)])  # A's
    values = np.where(np.arange(6) >= 1, closes, 0.0)
    w, r = positions(fills((1, "A", 1)), bars, NONE, *book(list(values)), gap=0)
    assert w[:, 0] == pytest.approx(values / 1000)
    assert r[1:, 0] == pytest.approx(closes[1:] / closes[:-1] - 1)


# ---------------------------------------------------------------- made-up rules, ten years
def passes(weights: np.ndarray, returns: np.ndarray, alpha: float = 0.005) -> tuple[bool, bool]:
    """Does it pass at 10 points by its gain alone, and also over always holding the same?"""
    own = (np.vstack([np.zeros(weights.shape[1]), weights[:-1]]) * np.nan_to_num(returns)).sum(axis=1)
    rest = without_rounding(own - always_holding(weights, returns, gap=252), own, 0.05)
    p = [gain_test(x, len(x), lags=5, full_events=100, error_factor=1.1).p_value for x in (own, rest)]
    return p[0] <= alpha, max(p) <= alpha


def test_holding_funds_with_a_premium_never_passes() -> None:
    """Four funds that pay 1% a year above bills with a volatility of 0.9%: one held, all held, one held but
    for a single day, a new one each week, or half the time at random."""
    rng = np.random.default_rng(21)
    passed: dict[str, list[tuple[bool, bool]]] = {
        k: [] for k in ("one", "all", "but a day", "weekly", "half")
    }
    for _ in range(200):
        r = rng.normal(0.01 / 252, 0.009 / np.sqrt(252), (2520, 4))
        gap = np.ones((2520, 1))
        gap[1000] = 0
        weekly = np.eye(4)[np.repeat(rng.integers(4, size=504), 5)]
        half = np.repeat(rng.integers(2, size=(504, 1)), 5, axis=0).astype(float)
        passed["one"].append(passes(np.ones((2520, 1)), r[:, :1]))
        passed["all"].append(passes(np.full((2520, 4), 0.25), r))
        passed["but a day"].append(passes(gap, r[:, :1]))
        passed["weekly"].append(passes(weekly, r))
        passed["half"].append(passes(half, r[:, :1]))
    share = {k: np.mean(v, axis=0) for k, v in passed.items()}
    assert min(share["one"][0], share["all"][0], share["but a day"][0], share["weekly"][0]) > 0.5
    assert share["half"][0] > 0.2
    assert share["one"][1] == share["all"][1] == share["but a day"][1] == 0
    assert max(share["weekly"][1], share["half"][1]) <= 0.02


def test_skilled_picks_keep_their_chance() -> None:
    """Weekly picks, ten of a hundred, with a Sharpe ratio of 1.5: hardly any power is lost."""
    rng = np.random.default_rng(22)
    passed = []
    for _ in range(60):
        r = rng.normal(0, 0.02, (2520, 100))
        order = np.argsort(rng.random((504, 100)), axis=1)
        w = np.zeros((504, 100))
        np.put_along_axis(w, order[:, :10], 0.1, axis=1)
        w = np.repeat(w, 5, axis=0)
        held = np.vstack([np.zeros(100), w[:-1]]) > 0
        passed.append(passes(w, r + held * 1.5 * 0.02 / np.sqrt(10) / np.sqrt(252)))
    before, after = np.mean(passed, axis=0)
    assert before > 0.85
    assert after >= before - 0.12


@pytest.mark.parametrize(("listed", "held"), [(252, 126), (504, 252), (2520, 252), (2520, 2519)])
def test_a_fund_held_to_its_end_never_passes(listed: int, held: int) -> None:
    """Funds that mature: each is bought `held` sessions before its last one, the next one follows. They pay 1% a
    year above bills at a volatility of only 0.3%. With the gap but no top-up, those listed for one year and
    held for the second half would pass nearly always."""
    rng = np.random.default_rng(25)
    passed, count = [], 2520 // held
    for _ in range(100):
        r = np.full((2521, count), np.nan)
        w = np.zeros(r.shape)
        for k in range(count):
            end = (k + 1) * held + 1
            first = max(end - listed, 1)
            r[first:end, k] = rng.normal(0.01 / 252, 0.003 / np.sqrt(252), end - first)
            w[end - held - 1 : end - 1, k] = 1.0
        passed.append(passes(w, r))
    before, after = np.mean(passed, axis=0)
    assert before > 0.95
    assert after <= 0.02


def test_the_top_up_changes_nothing_much_on_long_listings() -> None:
    """Weekly picks over ten years: the share-days that the gap alone loses are under 1% of all."""
    w, _ = weekly_picks(np.random.default_rng(26), 21, 1)
    held = np.vstack([np.zeros(150), w[:-1]])
    lost = []
    for i in range(150):
        total = np.concatenate([[0.0], held[:, i].cumsum()])
        upto = np.arange(1, 2521)
        after = np.minimum(upto + 252, 2520)
        lost.append(total[-1] - ((total[-1] - total[after] + total[upto]) / (2520 - after + upto)).sum())
    assert abs(sum(lost)) < 0.01 * held.sum()


def test_each_company_under_a_ticker_has_its_own_average() -> None:
    """A is held until it ends, its successor under the ticker never: that one isn't in the copy."""
    bars = bars_of("A", [10.0, 10.0, 80.0, 88.0], days=[D[0], D[1], D[4], D[5]])
    equity, cash = book([100, 100, 0, 0, 0, 0])
    sold = fills((0, "A", 10), (2, "A", -10))
    w, r = positions(sold, bars, NONE, equity, cash, {"A": [Ending(D[1], 0.3)]}, gap=252)
    assert average_shares(w, r, 252)[:, 0] == pytest.approx([0, 0.1, 0.1, 0, 0, 0])
    assert always_holding(w, r, gap=252) == pytest.approx([0, 0, -0.03, 0, 0, 0])


def weekly_picks(
    rng: np.random.Generator, look: int, sign: int, listed: int = 0
) -> tuple[np.ndarray, np.ndarray]:
    """Ten of 150 stocks without any drift each week, by the returns of the last `look` sessions: the winners
    (sign 1) or the losers (-1)."""
    n = 2520
    r = rng.normal(0, 0.03, (n, 150))
    if listed:
        start, day = rng.integers(0, n - listed, 150), np.arange(n)[:, None]
        r[(day < start) | (day >= start + listed)] = np.nan
    total = np.vstack([np.zeros(150), np.nan_to_num(r).cumsum(axis=0)])
    w = np.zeros(r.shape)
    for d in range(look, n - 6, 5):
        score = np.where(
            np.isfinite(r[d - look + 1 : d + 6]).all(axis=0), sign * (total[d + 1] - total[d + 1 - look]), -9
        )
        picks = np.argsort(-score)[:10]
        w[d : d + 5, picks[score[picks] > -9]] = 0.1
    return w, r


@pytest.mark.parametrize("sign", [1, -1])
def test_picks_by_past_returns_without_skill_are_judged_fairly(sign: int) -> None:
    """Stocks listed for a year and a half, the month's winners or losers. A plain average counts the rise that
    got a stock picked as always held: a mean t of about -2 and +2. Without the year after it: 0."""
    rng = np.random.default_rng(23)
    t: list[list[float]] = []
    for _ in range(60):
        w, r = weekly_picks(rng, 21, sign, listed=378)
        own = (np.vstack([np.zeros(150), w[:-1]]) * np.nan_to_num(r)).sum(axis=1)
        t.append(
            [
                gain_test(
                    own - always_holding(w, r, gap=gap), 2520, lags=5, full_events=100, error_factor=1.1
                ).t
                for gap in (0, 252)
            ]
        )
    plain, fair = np.mean(t, axis=0)
    assert plain * sign < -1
    assert abs(fair) < 0.4


def test_a_skilled_momentum_rule_keeps_most_of_its_chance() -> None:
    """The year's winners with a Sharpe ratio of 1.5."""
    rng = np.random.default_rng(24)
    passed = []
    for _ in range(50):
        w, r = weekly_picks(rng, 252, 1)
        held = np.vstack([np.zeros(150), w[:-1]]) > 0
        passed.append(passes(w, r + held * 1.5 * 0.03 / np.sqrt(10) / np.sqrt(252)))
    before, after = np.mean(passed, axis=0)
    assert before > 0.8
    assert after > 0.75 * before
