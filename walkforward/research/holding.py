"""What a run would have earned by always holding the same things (SPEC §7.2).

A fund that pays a steady premium (credit, short bonds, preferreds) looks like skill in a main test. So a main
test must also beat its own positions held all the time at their average size. Both are computed here from the
run's fills and stored bars; the author declares nothing. It is a comparison made after the run: it uses the
whole sample, and nothing of it reaches a decision."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import numpy as np
import pandas as pd

from walkforward.data.bars import session_dates, session_ordinals
from walkforward.engine.backtest import Ending
from walkforward.engine.orders import ExitReason
from walkforward.strategies.base import ADJ_FACTOR

TOLERANCE = 1e-6  # the rebuilt positions must match the run's own books to this share of the account


def average_shares(weights: np.ndarray, returns: np.ndarray, gap: int) -> np.ndarray:
    """The copy's share of each symbol on each of its sessions with a return: the strategy's average share
    over those sessions, without the `gap` sessions after that return, topped up to the strategy's total.

    Without the gap the average is unfair: a stock that is bought because it rose would count as held during
    that very rise, which a rule can't have earned (and one bought because it fell would gain from the fall).
    What is left is at least the session itself and all before it.

    That alone would let a premium through: on a listing not much longer than the gap, a fund bought late has
    been held for hardly any of the sessions left. So what the copy holds too little over the whole listing is
    added in equal parts to every session, and what it holds too much is taken off in proportion. It then
    holds exactly as much in total as the strategy did.

    Long and short positions in one symbol are averaged apart and then added, so neither changes its sign, and
    neither is ever larger than twice the strategy's largest one."""
    held = np.vstack([np.zeros(weights.shape[1]), weights[:-1]])  # held the evening before
    out = np.zeros(weights.shape)
    for i in range(weights.shape[1]):
        rows = np.flatnonzero(np.isfinite(returns[:, i]))
        for sign in (1.0, -1.0):
            size = np.maximum(sign * held[rows, i], 0.0)
            if size.any():
                out[rows, i] += sign * _average(size, gap)
    return out


def _average(size: np.ndarray, gap: int) -> np.ndarray:
    """`average_shares` of one symbol's positions, none negative."""
    n = len(size)
    total, upto = np.concatenate([[0.0], np.cumsum(size)]), np.arange(1, n + 1)
    after = np.minimum(upto + gap, n)
    out: np.ndarray = (total[n] - total[after] + total[upto]) / (n - after + upto)
    copy = out.sum()
    out = out + (total[n] - copy) / n if copy < total[n] else out * (total[n] / copy)
    return out


def always_holding(
    weights: np.ndarray, returns: np.ndarray, cash: np.ndarray | None = None, *, gap: int
) -> np.ndarray:
    """The daily return of each symbol held at the strategy's own average share of the account, without costs.
    A constant position gains nothing against it, whatever premium it earns; weights chosen without skill gain
    nothing on average.

    `weights` (sessions x symbols): the shares at each session's close, negative if short. `returns`: each
    symbol's return since its last price, NaN on sessions without one. `gap`: `holding_gap_sessions` of the
    study's rules (see `average_shares`). `cash`: what idle cash earned (T-bills); idle is what isn't
    invested, net of shorts, at most 1. Where many listings overlap the copy can hold more than the account
    for a while, though not over the whole sample; it then pays `cash` on what it borrows."""
    if len(weights) == 0 or weights.shape != returns.shape:
        raise ValueError("weights and returns must cover the same sessions and symbols")
    if not np.isfinite(weights).all():
        raise ValueError("a position without a price")
    average = average_shares(weights, returns, gap)
    out: np.ndarray = (average * np.nan_to_num(returns, nan=0.0)).sum(axis=1)
    return out if cash is None else out + (1 - np.maximum(average.sum(axis=1), 0)) * cash


def _closes(bars: pd.DataFrame, symbols: Sequence[str], days: pd.Index) -> pd.DataFrame:
    """Raw close and adjustment factor at each symbol's last bar of each session, by symbol and session. Picks
    the rows before building anything: a run on minute bars has tens of millions."""
    index = bars.index
    assert isinstance(index, pd.MultiIndex)
    level = index.names.index("symbol")
    codes = np.asarray(index.codes[level])
    at = np.flatnonzero(np.isin(codes, np.flatnonzero(index.levels[level].isin(symbols))))
    ordinal = session_ordinals(pd.DatetimeIndex(index.get_level_values("timestamp")[at]))
    key = codes[at].astype(np.int64) * 10_000_000 + ordinal  # above any ordinal
    last = len(at) - 1 - np.unique(key[::-1], return_index=True)[1]  # of each symbol and session
    at = at[last]
    picked = index[at]
    sessions = session_dates(pd.DatetimeIndex(picked.get_level_values("timestamp")))
    keys = [picked.get_level_values("symbol").astype(str), sessions]
    out = pd.DataFrame({k: bars[k].to_numpy()[at] for k in ("close", ADJ_FACTOR)}, index=keys)
    return out[np.asarray(sessions >= days[0]) & np.asarray(sessions <= days[-1])]


def positions(
    fills: pd.DataFrame, bars: pd.DataFrame, actions: pd.DataFrame, equity: pd.Series, cash: pd.Series,
    endings: Mapping[str, Sequence[Ending]] | None = None, days: pd.Index | None = None, *, gap: int,
) -> tuple[np.ndarray, np.ndarray]:  # fmt: skip
    """(weights, returns) for `always_holding`: a column for every symbol the run traded, and one more for
    each later company under the same ticker; a row for each of `days` (by default the sessions of `equity`).

    `bars`: raw prices with `ADJ_FACTOR`; `equity` and `cash`: the account at the close of each session the
    engine ran, which are the ones with a bar of any symbol. Shares are rebuilt from the fills and splits as
    the engine keeps them, and refused if they don't add up to the account's invested value. A session
    without a bar keeps the last price. The return on the session after a ticker's last one is its settlement
    loss, or zero if the average share is short: the engine doesn't pay a short for it."""
    ran, days = equity.index, equity.index if days is None else days
    equity, cash = equity.reindex(days).ffill(), cash.reindex(days).ffill()
    symbols = sorted(set(fills["symbol"].astype(str))) if len(fills) else []
    if not symbols:
        return np.zeros((len(days), 0)), np.zeros((len(days), 0))
    closes = _closes(bars, symbols, days)
    # the engine settles an ended ticker before it applies the day's splits: those are the old shares
    settled = np.asarray(fills["reason"] == ExitReason.DELISTED.value)
    traded = fills["quantity"] * np.where(fills["side"] == "buy", 1.0, -1.0)
    sessions = session_dates(pd.DatetimeIndex(fills.index))
    bought = traded.groupby([settled, fills["symbol"].astype(str), sessions]).sum()
    splits = actions[(actions["kind"] == "split") & (actions["ratio"] > 0)]
    known = set(closes.index.get_level_values(0))
    weights: list[np.ndarray] = []
    returns: list[np.ndarray] = []
    for symbol in symbols:
        if symbol not in known:
            raise ValueError(f"{symbol} was traded but has no bars")
        close = closes.loc[symbol].reindex(days)
        grown = np.ones(len(days))  # shares today for one share on the first day
        for ex, ratio in splits.loc[splits["symbol"] == symbol, ["ex_date", "ratio"]].itertuples(index=False):
            if ex in ran:  # the engine applies a split only on a session it runs
                grown[days.get_loc(ex) :] *= float(ratio)
        shares = np.zeros(len(days))
        for old, factor in ((False, grown), (True, np.concatenate([[1.0], grown[:-1]]))):
            if (old, symbol) in bought.index:
                shares += bought.loc[(old, symbol)].reindex(days).fillna(0.0).to_numpy() / factor
        shares = np.cumsum(shares)
        shares[np.abs(shares) < 1e-9 * np.abs(shares).max()] = 0.0
        share = shares * (close["close"] * grown).ffill().fillna(0.0).to_numpy() / equity.to_numpy()
        total = (close["close"] * close[ADJ_FACTOR]).to_numpy()  # with distributions
        start = 0
        for end in sorted((endings or {}).get(symbol, []), key=lambda e: e.last_session):
            at = int(np.searchsorted(ran, end.last_session, side="right"))
            if end.last_session < days[0] or at == len(ran):  # over before the run, or never settled in it
                continue
            at = int(np.searchsorted(days, ran[at]))
            w, r = _life(share, total, start, at)
            r[at] = -end.loss
            if average_shares(w[:, None], r[:, None], gap)[at, 0] < 0:
                r[at] = 0.0
            weights.append(w)
            returns.append(r)
            start = at
        w, r = _life(share, total, start, len(days))
        weights.append(w)
        returns.append(r)
    out = np.column_stack(weights)
    wrong = np.abs(out.sum(axis=1) - (1 - cash / equity).to_numpy()) > TOLERANCE
    if wrong.any():
        raise ValueError(
            f"positions rebuilt from the fills don't match the account on {days[wrong.argmax()]}"
        )
    return out, np.column_stack(returns)


def _life(share: np.ndarray, total: np.ndarray, start: int, stop: int) -> tuple[np.ndarray, np.ndarray]:
    """One company's weights at the closes `start` to `stop` - 1, zero elsewhere, and its returns from
    price to price in there, unknown elsewhere."""
    w, r = np.zeros(len(share)), np.full(len(share), np.nan)
    w[start:stop] = share[start:stop]
    rows = start + np.flatnonzero(np.isfinite(total[start:stop]))
    r[rows[1:]] = total[rows[1:]] / total[rows[:-1]] - 1
    return w, r
