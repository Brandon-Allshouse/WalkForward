"""Cost jobs: the end-of-day line, closed-session summaries, calibration on demand."""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path

import pandas as pd

from tests.costs.test_cli import system_for
from tests.costs.test_fills import intent, manager
from tests.costs.test_quotes import DAY, write_quotes
from walkforward.costs import service
from walkforward.costs.quotes import SUMMARY_COLUMNS
from walkforward.data.calendar import MarketCalendar
from walkforward.engine.orders import Side
from walkforward.live.brokers.base import LiveOrderKind
from walkforward.live.brokers.sim import SimLiveBroker

CAL = MarketCalendar()
TODAY = datetime(2027, 1, 5, 15, 0, tzinfo=UTC)  # when the orders are decided and filled
AFTER_CLOSE = datetime(2027, 1, 5, 21, 30, tzinfo=UTC)


def test_end_of_day_line_and_files(tmp_path: Path) -> None:
    system = system_for(tmp_path, min_fills=5)
    write_quotes(tmp_path / "data" / "collected" / "quotes", "SPY", [("2027-01-05 14:30:00", 99.99, 100.01)])
    assert service.end_of_day(system, CAL, DAY, AFTER_CLOSE) == (
        "costs: 0/5 marketable fills for the comparison; default costs in use"
    )
    assert (tmp_path / "spreads" / "2027-01-05.parquet").exists()  # the session just closed
    assert (tmp_path / "reports" / "2027-01-05.md").exists()

    broker = SimLiveBroker()
    m = manager(tmp_path / "live", "probe", broker, at=TODAY)
    o = m.submit(intent("SPY", Side.BUY, LiveOrderKind.LIMIT, 100.0, limit_price=101.0, decided=TODAY))
    broker.fill(o.client_order_id, 10, 100.03)
    m.sync()
    costs = system.costs.model_copy(update={"half_spread_by_symbol": {"SPY": 1.0}})
    calibrated = system.model_copy(update={"costs": costs})
    line = service.end_of_day(calibrated, CAL, DAY, AFTER_CLOSE)
    assert line == (
        "costs: 1/5 marketable fills for the comparison; today 1 fills, slippage +3.00 bps/side mean; "
        "1 symbols with their own cost"
    )
    assert service.compare_now(system, date(2027, 1, 5)) is None  # 1 < 5 fills


def test_the_report_reads_the_sip_samples_only(tmp_path: Path) -> None:
    system = system_for(tmp_path, min_fills=5)
    cc = system.cost_calibration
    for folder, half in ((cc.spreads_dir, 9.0), (cc.sip_spreads_dir, 0.25)):
        folder.mkdir()
        row = (DAY, "SPY", 0, half, half, 1.0)
        pd.DataFrame([row], columns=SUMMARY_COLUMNS).to_parquet(folder / f"{DAY}.parquet")
    text = service.write_report(system, DAY).read_text(encoding="utf-8")
    assert "SPY 0.25" in text
    assert "9.00" not in text


def test_open_session_is_not_summarized(tmp_path: Path) -> None:
    system = system_for(tmp_path, min_fills=5)
    write_quotes(tmp_path / "data" / "collected" / "quotes", "SPY", [("2027-01-05 14:30:00", 99.99, 100.01)])
    during = datetime(2027, 1, 5, 18, 0, tzinfo=UTC)
    assert service.summarize_recent(system, CAL, during, 3) == []
