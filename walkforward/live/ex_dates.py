"""What a paper account leaves out on an ex-date: dividends, and the new shares of a split.

Alpaca's paper accounts book neither. A dividend is only reported. A split is worse: the old number of shares
at the new price is a false loss, or after a reverse split a false gain, which the gates (`promotion.py`)
would take for the champion's. So the evening job writes its size, fixed at the ex-date's open, into
`<sleeve>/splits.jsonl` beside `equity.jsonl`, and a person confirms it (`wf paper correct equity`). The
champion's returns then leave it out; until then `judge_champion` decides only what is true either way.

`equity.jsonl` stays the broker's figure. Only the ex-date's return is corrected: afterwards the account
really is that much smaller, and holds fewer (or more) shares than it should; that isn't undone.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime, time
from pathlib import Path

import pandas as pd

from walkforward.data.bars import NY
from walkforward.data.sources.base import ActionKind
from walkforward.live.brokers.base import BrokerPosition
from walkforward.live.oms import OrderManager, corrected, in_force, positions_of
from walkforward.live.promotion import returns_from_equity
from walkforward.live.reconcile import QTY_TOLERANCE

SPLITS_FILE = "splits.jsonl"
MOST = 1.5  # a person's amount against the computed one


@dataclass(frozen=True)
class ExDate:
    """`shares` held over the night into an ex-date, as counted before it."""

    symbol: str
    day: date
    kind: str
    shares: float
    value: float  # a dividend's dollars per share, or new shares for one old


def held_into(oms: OrderManager, actions: pd.DataFrame, until: date) -> list[ExDate]:
    """Every dividend and split up to `until` that this order book held a stock into, oldest first."""
    entries = in_force(oms.corrections())
    traded = [f.as_traded() for f in oms.fills() if not f.by_hand]
    out = []
    for a in actions.to_dict("records"):
        day, kind = pd.Timestamp(a["ex_date"]).date(), str(a["kind"])
        if day > until or kind not in (ActionKind.DIVIDEND.value, ActionKind.SPLIT.value):
            continue
        morning = datetime.combine(day, time(0), NY)
        fills = corrected(traded, [c for c in entries if c.effective < morning])
        shares = positions_of([f for f in fills if f.at < morning]).get(str(a["symbol"]), 0.0)
        if abs(shares) > QTY_TOLERANCE:
            value = float(a["amount"] if kind == ActionKind.DIVIDEND.value else a["ratio"])
            out.append(ExDate(str(a["symbol"]), day, kind, shares, value))
    return sorted(out, key=lambda e: (e.day, e.symbol))


def shown(oms: OrderManager, there: Mapping[str, float], split: ExDate) -> bool | None:
    """Has Alpaca booked the split? Yes if a person has entered it, or if Alpaca has just its new shares more
    than our trades give (less a fraction paid in cash). No if both show the same number, also once all are
    sold. None if they differ by something else."""
    morning, name = datetime.combine(split.day, time(0), NY), split.symbol
    for c in in_force(oms.corrections()):
        if c.effective < morning:
            continue
        if (
            c.ratio != 1
            and c.effective.astimezone(NY).date() == split.day
            and name in (c.symbol, c.symbol_now)
        ):
            return True
        name = c.symbol_now if c.symbol == name else name  # a later new symbol
    more = there.get(name, 0.0) - oms.expected_positions().get(name, 0.0)
    if abs(more) <= QTY_TOLERANCE:
        return False
    due = split.shares * (split.value - 1)
    return True if abs(more - due) < min(1.0, abs(due) / 2) else None


@dataclass(frozen=True)
class MissedSplit:
    symbol: str
    ex_date: str
    ratio: float
    shares: float
    amount: float  # dollars missing in the account (below 0: too many)
    computed: float  # the evening job's own figure, the measure for a person's
    estimated: bool = False  # not from the ex-date's official open
    booked: bool = False  # Alpaca booked the split later: then nothing is missing any more
    confirmed: bool = False
    reason: str = ""

    def text(self) -> str:
        what = "gain" if self.amount < 0 else "loss"
        return (
            f"{self.shares:g} {self.symbol}, {self.ratio:g} new shares for one old on {self.ex_date}: "
            f"a false {what} of ${abs(self.amount):,.2f}{' (estimated)' if self.estimated else ''}"
            + (", but Alpaca has booked the split after all" if self.booked else "")
        )

    def alert(self, sleeve: str, *, paper: bool, champion: bool) -> str:
        why = (
            "The amount would count twice: confirm --amount 0"
            if self.booked
            else "Alpaca's paper accounts don't book splits, so this stays"
            if paper
            else "Alpaca should have booked it: compare the shares on its website first"
        )
        gates = (
            " Until you confirm the amount, no challenger is judged, and the champion is demoted only if it "
            "fails with the amount and without."
        )
        return (
            f"{self.text()}. {why}.{gates if champion else ''} Runbook, 'split not booked': `docker compose "
            f"run --rm cli paper correct equity {sleeve} {self.symbol} --ex-date {self.ex_date} "
            f"{'--amount 0 ' if self.booked else ''}"
            '--reason "..."`'
        )


def missed(split: ExDate, price: float, estimated: bool = False) -> MissedSplit:
    """`price`: the ex-date's official open. The shares that are missing (or too many) were worth this."""
    amount = split.shares * (split.value - 1) * price
    day = split.day.isoformat()
    return MissedSplit(split.symbol, day, split.value, split.shares, amount, amount, estimated)


def read_splits(folder: Path) -> dict[tuple[str, str], MissedSplit]:
    """By symbol and ex-date; the last entry counts."""
    path = folder / SPLITS_FILE
    if not path.exists():
        return {}
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    entries = [MissedSplit(**{k: v for k, v in r.items() if k != "at"}) for r in rows]
    return {(s.symbol, s.ex_date): s for s in entries}


def write_split(folder: Path, split: MissedSplit, at: datetime) -> None:
    """Through a second file, so that no half-written line can stop the gates."""
    path, new = folder / SPLITS_FILE, folder / f"{SPLITS_FILE}.new"
    before = path.read_text(encoding="utf-8") if path.exists() else ""
    new.write_text(before + json.dumps({**asdict(split), "at": at.isoformat()}) + "\n", encoding="utf-8")
    new.replace(path)


def confirm(split: MissedSplit, amount: float | None, reason: str) -> MissedSplit:
    """A person's word on the amount: the computed one, or another up to `MOST` times it; 0 if Alpaca booked
    the split after all. A larger one could protect a losing champion for good."""
    if split.booked:
        if amount != 0:
            raise ValueError("Alpaca has booked this split after all: only --amount 0 is right")
    elif amount is None:
        amount = split.computed
    share = amount / split.computed if split.computed else 0.0
    if not 0 <= share <= MOST:
        raise ValueError(
            f"the amount must lie between 0 and {MOST:g} times the computed {split.computed:,.2f}"
        )
    if not reason.strip():
        raise ValueError("give a reason")
    return replace(split, amount=float(amount), confirmed=True, reason=reason)


def dividend_lines(events: Iterable[ExDate], session: date, paper: bool) -> list[str]:
    paid = [e for e in events if e.kind == ActionKind.DIVIDEND.value]
    today = [e for e in paid if e.day == session]
    if not today:
        return []
    what = ", ".join(f"{e.shares:g} {e.symbol} x {e.value:g} = ${e.shares * e.value:,.2f}" for e in today)
    total = sum(e.shares * e.value for e in paid)
    how = f"not booked by paper, ${total:,.2f} since the start" if paper else "due on the pay date"
    return [f"ex-dividend: {what} ({how})"]


def note_splits(
    oms: OrderManager,
    there: Mapping[str, BrokerPosition],
    events: Iterable[ExDate],
    folder: Path,
    opens: Callable[[list[str], date], Mapping[str, float]],
    now: datetime,
) -> None:
    """Write down each split that Alpaca hasn't booked, a better amount for an estimated one, and that one was
    booked later (or its entry undone): then it waits for a person again."""
    known, shares = read_splits(folder), {s: p.quantity for s, p in there.items()}
    for e in events:
        if e.kind != ActionKind.SPLIT.value:
            continue
        old, booked = known.get((e.symbol, e.day.isoformat())), shown(oms, shares, e)
        if old is None or (old.estimated and not old.confirmed and booked is False):
            new = _amount(oms, there, e, opens, now) if booked is False else None
            if old is not None and new is not None and new.estimated:
                new = None  # only the official open replaces an estimate: a later one is worse
        elif booked is None or booked == old.booked or (booked and old.amount == 0):
            new = None
        else:
            new = replace(old, amount=old.computed, booked=booked, confirmed=False, reason="")
        if new is not None and new != old:
            write_split(folder, new, now)


def _amount(
    oms: OrderManager,
    there: Mapping[str, BrokerPosition],
    e: ExDate,
    opens: Callable[[list[str], date], Mapping[str, float]],
    now: datetime,
) -> MissedSplit:
    """At the official open; else, as an estimate, at the broker's price of the same evening, or at the last
    price we traded at before, in new shares."""
    if price := opens([e.symbol], e.day).get(e.symbol):
        return missed(e, price)
    held = there.get(e.symbol)
    if held is not None and held.market_value and now.astimezone(NY).date() == e.day:
        return missed(e, held.market_value / held.quantity, estimated=True)
    morning = datetime.combine(e.day, time(0), NY)
    names = [(f, f.as_traded()) for f in oms.fills() if f.at < morning]
    last = [then.price for f, then in names if e.symbol in (f.symbol, then.symbol)][-1]
    return missed(e, last / e.value, estimated=True)


def inside(equity: pd.Series, splits: Iterable[MissedSplit]) -> list[MissedSplit]:
    """Those whose ex-date lies in the returns of `equity` (by session, ISO dates)."""
    days = sorted(str(d) for d in equity.index)
    return [s for s in splits if days and days[0] < s.ex_date <= days[-1]]


def returns_without(equity: pd.Series, splits: Iterable[MissedSplit]) -> pd.Series:
    """Daily returns as if the splits had been booked: each amount added to its ex-date's result (or, if that
    evening is missing, the next one's)."""
    out = returns_from_equity(equity)
    before = equity.astype(float).sort_index().shift(1)
    for s in inside(equity, splits):
        day = next(d for d in out.index if str(d) >= s.ex_date)
        out[day] += s.amount / before[day]
    return out
