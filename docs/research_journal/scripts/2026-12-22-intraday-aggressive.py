"""Verdict numbers of journal 2026-12-22-intraday-aggressive from its two stored runs (read-only).

python <this script> <1x run id> <2x run id>
"""

import dataclasses
import json
import sys
from pathlib import Path

import pandas as pd

from walkforward.research.intraday_costs import paired_test, risk
from walkforward.research.metrics import sharpe_ratio
from walkforward.research.phases import load_run

RUNS = Path("experiments/runs")
MAX_PROB_HALF_LOST = 0.10
MIN_TRADES = 100


def show(title: str, values: object) -> None:
    print(f"\n{title}\n{json.dumps(values, indent=2, default=str)}")


def main(one: str, two: str) -> int:
    checks: dict[str, bool] = {}
    for label, run_id in (("1x", one), ("2x", two)):
        daily = load_run(run_id, RUNS)
        daily.index = pd.Index([pd.Timestamp(str(d)).date() for d in daily.index], name="session")
        trades = pd.read_parquet(RUNS / run_id / "trades.parquet")
        stored = {
            c["name"]: c for c in json.loads((RUNS / run_id / "summary.json").read_text("utf-8"))["checks"]
        }
        notional = trades["quantity"] * trades["entry_price"]
        r = risk(daily["strategy"])
        show(f"{label}: {run_id}", {
            "trades": len(trades),
            "days with trades": int((daily["strategy"] != 0).sum()),
            "net bps": float((trades["pnl"] / notional).mean() * 1e4),
            "gross bps": float(((trades["pnl"] + trades["costs"]) / notional).mean() * 1e4),
            "round trip paid bps": float((trades["costs"] / notional).mean() * 1e4),
            "worst trade": float((trades["pnl"] / notional).min()),
            "sharpe": sharpe_ratio(daily["strategy"], 252),
            "spy sharpe": sharpe_ratio(daily["benchmark"], 252),
            "risk": dataclasses.asdict(r),
            "paired vs SPY (information)": dataclasses.asdict(
                paired_test(daily["strategy"], daily["benchmark"])
            ),
            "random entry": stored["random_entry"],
            "deflated sharpe": stored["deflated_sharpe"]["value"],
        })  # fmt: skip
        if label == "1x":
            checks["growth positive at 1x"] = r.log_growth > 0
            checks["beats random entry"] = bool(stored["random_entry"]["passed"])
            checks["enough trades"] = len(trades) >= MIN_TRADES
            checks["chance of losing half in a year below 10%"] = r.prob_half_lost < MAX_PROB_HALF_LOST
        else:
            checks["growth positive at 2x"] = r.log_growth > 0
    show("checks", checks)
    print("\nVERDICT:", "passes" if all(checks.values()) else "falsified")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    sys.exit(main(*sys.argv[1:]))
