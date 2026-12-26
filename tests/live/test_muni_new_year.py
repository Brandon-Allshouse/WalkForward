"""The municipal New Year sleeve through the paper service: a past New Year (22 December 2025 to 12 January
2026) on mock data and simulated brokers, next to another daily sleeve; then one failure at a time."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterator
from datetime import date, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest

from tests.data.mock_api import MockApi, make_context
from tests.live.conftest import CAL, Clock, utc
from tests.live.test_scheduler import system_with, write_config
from walkforward.config import SleeveConfig, load_run_config, load_system_config
from walkforward.data.bars import daily_timestamp
from walkforward.engine.orders import Side
from walkforward.live.brokers.base import OrderState
from walkforward.live.brokers.sim import SimLiveBroker
from walkforward.live.oms import OrderIntent
from walkforward.live.runner import SleeveRunner
from walkforward.live.scheduler import PaperService
from walkforward.live.shadow import replay
from walkforward.monitoring.alerts import Alerter, FileSink
from walkforward.secrets import Secrets

NAME = "muni_new_year"
DAYS = CAL.sessions(date(2025, 12, 22), date(2026, 1, 12))
D24, D26, D29, D30, D31 = (date(2025, 12, d) for d in (24, 26, 29, 30, 31))
J8, J9, J12 = (date(2026, 1, d) for d in (8, 9, 12))
KEYS = Secrets.model_validate(
    {
        "alpaca_api_key": "main",
        "alpaca_secret_key": "s",
        "alpaca_week_api_key": "week",
        "alpaca_week_secret_key": "s",
    }
)
FUNDS = load_run_config(Path("configs/strategies/muni_new_year.yaml")).symbols.split(",")
PRICES = {s: 6.5 + 0.75 * i for i, s in enumerate(FUNDS)}  # $6.50 to $24.50
UP = 1.02  # every fund is 2% higher from January on


def price(symbol: str, day: date) -> float:
    if symbol == "SPY":
        return 600.0
    return PRICES[symbol] * (UP if day.year == 2026 else 1.0)


class NewYearApi(MockApi):
    """Flat daily bars with a step at New Year; `gone` has no bars on the given days."""

    def __init__(self) -> None:
        super().__init__()
        self.gone: dict[str, set[date]] = {}

    def _bars(self, req: httpx.Request) -> dict[str, list[dict[str, Any]]]:
        q = req.url.params
        start, end = (datetime.fromisoformat(q[k].replace("Z", "+00:00")) for k in ("start", "end"))
        out: dict[str, list[dict[str, Any]]] = {}
        for s in q["symbols"].split(","):
            out[s] = [
                {"t": ts.strftime("%Y-%m-%dT%H:%M:%SZ"), **dict.fromkeys(("o", "h", "l", "c", "vw"), p),
                 "v": 1e6, "n": 1}
                for d in CAL.sessions(date(2025, 11, 1), date(2026, 1, 31))
                if start <= (ts := daily_timestamp(d)) <= end and d not in self.gone.get(s, set())
                for p in [price(s, d)]
            ]  # fmt: skip
        return out


class World:
    """The service, its two accounts and the days: `run` plays them, `down` skips (day, job) pairs."""

    def __init__(self, tmp_path: Path) -> None:
        self.tmp = tmp_path
        self.clock = Clock(utc(DAYS[0], 8, 0))
        self.api = NewYearApi()
        self.main = SimLiveBroker(cash=100_000, now=self.clock.now)
        self.week = SimLiveBroker(cash=1_000, now=self.clock.now)
        real = next(s for s in load_system_config().paper.sleeves if s.name == NAME)
        self.cfg = real.model_copy(update={"start": DAYS[0]})
        other = SleeveConfig.model_validate(
            {
                "name": "bh",
                "strategy_config": write_config(tmp_path),
                "feed": "sip",
                "start": DAYS[0],
                "order_type": "marketable_limit",
                "limit_offset_bps": 300,
            }
        )
        self.system = system_with(tmp_path, sleeves=[other.model_dump(), self.cfg.model_dump()], shadows=[])
        self.ctx = make_context(tmp_path / "data", self.api, now=self.clock)
        self.alerter = Alerter(FileSink(tmp_path / "logs" / "alerts.log"), now=self.clock)
        self.down: set[tuple[date, str]] = set()
        self.before: dict[date, Callable[[], None]] = {}  # just before that day's open
        self.unfilled: dict[date, set[str]] = {}
        self.summaries: dict[date, str] = {}
        self.start()

    def start(self, secrets: Secrets = KEYS) -> None:
        self.service = PaperService(
            self.system, secrets, self.ctx, self.alerter, now=self.clock,
            broker_factory=lambda k, s: {"main": self.main, "week": self.week}[k], environ={}, root=self.tmp,
        )  # fmt: skip
        self.service._refresh_universe = lambda session: "ok"  # type: ignore[method-assign]
        self.service.startup()

    def restart(self) -> None:
        self.service.close()
        self.start()

    @property
    def sleeve(self) -> SleeveRunner:
        return next(s for s in self.service.sleeves if s.cfg.name == NAME)

    def at(self, day: date, hour: int, minute: int) -> None:
        self.clock.now = self.main.now = self.week.now = utc(day, hour, minute)

    def job(self, day: date, name: str, hour: int, minute: int, fn: Callable[[], object]) -> None:
        self.at(day, hour, minute)
        if (day, name) not in self.down:
            fn()

    def run(self, first: date = DAYS[0], last: date = DAYS[-1]) -> None:
        for day in CAL.sessions(first, last):
            if day in self.before:
                self.at(day, 9, 0)
                self.before[day]()
            s = self.service
            self.job(day, "submit", 9, 20, s.submit)
            now = {x: price(x, day) for x in ["SPY", *FUNDS] if x not in self.unfilled.get(day, set())}
            for broker in (self.main, self.week):
                broker.process(now)
            self.job(day, "fill_check", 9, 45, s.fill_check)
            self.job(day, "intraday", 10, 0, s.intraday)
            self.job(day, "decide", 16, 20, s.decide)
            for broker in (self.main, self.week):
                broker.last_equity = broker.account().equity
            if (day, "eod") not in self.down:
                self.at(day, 16, 30)
                self.summaries[day] = s.end_of_day()

    def trades(self, side: Side) -> dict[date, dict[str, float]]:
        out: dict[date, dict[str, float]] = {}
        for f in self.sleeve.oms.fills():
            if f.side is side:
                out.setdefault(f.at.date(), {})[f.symbol] = f.quantity
        return out

    def alerts(self) -> str:
        return (self.tmp / "logs" / "alerts.log").read_text(encoding="utf-8")


@pytest.fixture
def world(tmp_path: Path) -> Iterator[World]:
    w = World(tmp_path)
    yield w
    w.service.close()
    w.ctx.close()


def test_a_whole_new_year(world: World) -> None:
    world.run()
    buys, sells = world.trades(Side.BUY), world.trades(Side.SELL)
    assert list(buys) == [D26]
    assert list(sells) == [J9]
    assert buys[D26] == sells[J9]
    assert set(buys[D26]) == set(FUNDS)
    assert all(n == int(n) for n in buys[D26].values())
    spent = sum(n * PRICES[s] for s, n in buys[D26].items())
    assert 900 <= spent <= 950
    assert world.week.quantities == {}
    assert world.week.cash == pytest.approx(1000 + spent * (UP - 1))
    # Nothing on the days without a decision, no halt, no warning about this sleeve.
    assert world.sleeve.oms.orders(open_only=True) == []
    assert world.sleeve.halted() is None
    bad = [line for line in world.alerts().splitlines() if NAME in line and '"level": "info"' not in line]
    assert bad == []
    # The simulated twin holds the same nine sessions: every fill has its match.
    assert "unmatched" not in world.summaries[J12].split(NAME)[1]
    assert "parity: 175 live values match" in world.summaries[J8]
    # The other sleeve traded as if alone.
    assert world.main.quantities == {"SPY": 16}  # 10% of $100,000 at $600


@pytest.mark.parametrize("reserves", [True, False])
def test_the_basket_fits_the_buying_power_of_a_small_account(world: World, reserves: bool) -> None:
    """Under $2,000 Alpaca lends nothing. It says that open purchases are taken off its figure; both ways all
    25 go out, and an order for more than is left does not."""
    world.week.reserves_purchases = reserves
    world.run(last=D24)
    world.at(D26, 9, 20)
    world.service.submit()
    orders = world.sleeve.oms.orders()
    assert len(orders) == 25
    assert {o.state for o in orders} == {OrderState.ACCEPTED}
    seen = [e["buying_power"] for _, _, e in world.sleeve.oms.events("sending")]
    values = [o.quantity * (o.limit_price or 0.0) for o in orders]
    left = [1_000 - (sum(values[:i]) if reserves else 0.0) for i in range(25)]
    assert seen == pytest.approx(left)
    if reserves:
        rest = world.week.account().buying_power
        world.sleeve.risk.limits = world.sleeve.cfg.risk.model_copy(update={"max_gross_exposure": 9.0})
        o = orders[0]
        intent = OrderIntent(
            o.session, o.decision_time, "SPY", o.side, 1.0, o.kind, o.tif, rest, rest + 0.01
        )  # fmt: skip
        world.sleeve._prices["SPY"] = rest
        assert world.sleeve._send(world.sleeve.oms.create(intent)) is None
        [veto] = world.sleeve.oms.events("veto")
        assert veto[2]["rule"] == "buying_power"


def test_a_note_that_cannot_be_stored_stops_no_order(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    world.run(last=D24)
    log_event = world.sleeve.oms.log_event

    def locked(kind: str, **detail: Any) -> None:
        if kind == "sending":
            raise sqlite3.OperationalError("database is locked")
        log_event(kind, **detail)

    monkeypatch.setattr(world.sleeve.oms, "log_event", locked)
    world.at(D26, 9, 20)
    world.service.submit()
    assert [o.state for o in world.sleeve.oms.orders()] == [OrderState.ACCEPTED] * 25


def test_restart_in_mid_trade(world: World) -> None:
    world.before = {D26: world.restart, D30: world.restart, J9: world.restart}
    world.run()
    assert list(world.trades(Side.BUY)) == [D26]
    assert list(world.trades(Side.SELL)) == [J9]
    assert world.week.quantities == {}


def test_missed_purchase_is_made_up_within_two_sessions(world: World) -> None:
    world.down = {(D26, "submit"), (D26, "fill_check")}
    world.run()
    assert list(world.trades(Side.BUY)) == [D29]
    assert list(world.trades(Side.SELL)) == [J9]


@pytest.mark.parametrize("back", [D30, D31])
def test_an_order_left_from_an_outage_is_not_sent_late(world: World, back: date) -> None:
    # Off from the 26th before the open until the morning of `back`: the orders of the 24th are still stored.
    jobs = ("submit", "fill_check", "intraday", "decide", "eod")
    world.down = {(d, j) for d in CAL.sessions(D26, back) if d < back for j in jobs}
    world.run()
    assert world.trades(Side.BUY) == {}  # the first decision after either day is past the last purchase
    assert len(world.sleeve.oms.events("too_late")) == 25
    assert world.week.cash == 1000


def test_missing_decision_day_skips_the_year_after_the_limit(world: World) -> None:
    world.down = {(d, "decide") for d in (D24, D26, D29)}
    world.run()
    assert world.trades(Side.BUY) == {}


def test_unfilled_and_partial_purchases_are_completed(world: World) -> None:
    world.unfilled = {D26: {"NEA", "NVG"}}

    def part() -> None:  # on the 29th NVG fills one share, and the rest is still missing
        cid = next(o.client_order_id for o in orders() if o.symbol == "NVG")
        world.sleeve._send(world.sleeve.oms.get(cid))  # type: ignore[arg-type]
        world.week.fill(cid, 1, PRICES["NVG"])

    def orders() -> list[Any]:
        return [o for o in world.sleeve.oms.orders(open_only=True) if o.state is OrderState.NEW]

    world.before = {D29: part}
    world.unfilled[D29] = {"NVG"}
    world.run()
    buys = world.trades(Side.BUY)
    assert len(buys[D26]) == 23
    assert set(buys[D29]) == {"NEA", "NVG"}
    assert buys[D29]["NVG"] == 1
    assert set(buys[D30]) == {"NVG"}
    assert set(world.trades(Side.SELL)[J9]) == set(FUNDS)
    assert world.week.quantities == {}


def test_missed_sale_goes_out_at_the_next_open(world: World) -> None:
    world.down = {(J9, "submit"), (J9, "fill_check")}
    world.run()
    assert list(world.trades(Side.SELL)) == [J12]
    assert world.week.quantities == {}


def test_sale_decided_late_is_ordered_once(world: World) -> None:
    """The evening of the 8th is made up on the 9th, which decides the same sale again (the forced exit at the
    holding limit is due too): one order per fund goes out."""
    world.down = {(J8, "decide")}
    world.run()
    sells = world.trades(Side.SELL)
    assert list(sells) == [J12]
    assert sells[J12] == world.trades(Side.BUY)[D26]
    assert world.week.quantities == {}
    assert not world.sleeve.oms.events("veto")


def test_halted_fund_is_sold_when_it_trades_again(world: World) -> None:
    world.before = {J9: lambda: world.week.untradable.add("DSM"), J12: world.week.untradable.clear}
    world.run()
    sells = world.trades(Side.SELL)
    assert len(sells[J9]) == 24
    assert set(sells[J12]) == {"DSM"}
    assert "order vetoed (not_tradable)" in world.alerts()


def test_fund_without_bars_is_left_out(world: World) -> None:
    world.api.gone = {"MHF": set(CAL.sessions(date(2025, 11, 1), date(2026, 1, 31)))}
    world.run()
    buys = world.trades(Side.BUY)[D26]
    assert set(buys) == set(FUNDS) - {"MHF"}
    assert 900 <= sum(n * PRICES[s] for s, n in buys.items()) <= 950
    assert world.week.quantities == {}


def test_distribution_warns_but_does_not_stop_the_trade(world: World) -> None:
    def pay() -> None:
        world.week.cash += 4.0

    world.before = {D31: pay}
    world.run()
    assert world.week.quantities == {}
    assert "reconciliation warning" in world.alerts()
    assert world.sleeve.halted() is None


def test_daily_loss_limit_sells_and_halts(world: World) -> None:
    def fall() -> None:
        world.week.prices.update({s: p * 0.96 for s, p in PRICES.items()})

    world.run(last=D29)
    world.at(D30, 9, 20)
    fall()
    world.service.submit()
    assert "daily loss limit" in (world.sleeve.halted() or "")
    world.week.process({s: p * 0.96 for s, p in PRICES.items()})
    assert world.week.quantities == {}
    assert not any(s.halted() for s in world.service.sleeves if s.cfg.name != NAME)


def test_without_keys_it_is_a_shadow_with_the_same_exception(world: World) -> None:
    world.run(last=J12)
    world.service.close()
    world.start(Secrets.model_validate({"alpaca_api_key": "main", "alpaca_secret_key": "s"}))
    assert [c.name for c in world.service.shadow_only] == [NAME]
    run = load_run_config(world.cfg.strategy_config)
    args = (world.ctx, world.system, run, world.cfg.feed, DAYS[0], J12)
    assert {str(t.date()) for t in replay(*args, sleeve=world.cfg).fills.index} == {
        "2025-12-26",
        "2026-01-09",
    }
    assert "2026-01-05" in {str(t.date()) for t in replay(*args).fills.index}  # no sleeve, no exception
    line = world.service._shadow(NAME, run, world.cfg.feed, DAYS[0], J12, world.cfg)
    assert "50 fills" in line


def test_the_exception_is_refused_at_a_broker_that_is_not_paper(world: World) -> None:
    class Real(SimLiveBroker):
        name = "alpaca_live"

    s = world.sleeve
    with pytest.raises(ValueError, match="for paper only"):
        SleeveRunner(s.cfg, s.run, world.system, Real(), s.data, world.alerter, CAL, now=world.clock)
