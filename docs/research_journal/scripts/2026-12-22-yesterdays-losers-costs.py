"""Yesterday's losers among 16 funds at measured spreads (journal 2026-12-22-yesterdays-losers).

python <this script> [run id]    # from the main checkout, after the spreads script: registered
"""

import importlib.util
import sys
from pathlib import Path

import numpy as np
import pandas as pd

_spec = importlib.util.spec_from_file_location(
    "frequent", Path(__file__).with_name("2026-12-22-frequent-etf-rules.py")
)
assert _spec is not None
assert _spec.loader is not None
frequent = importlib.util.module_from_spec(_spec)
sys.modules["frequent"] = frequent
_spec.loader.exec_module(frequent)

ten = frequent.ten
FUNDS = [*frequent.SECTORS, *frequent.INDUSTRIES]


def main() -> None:
    spreads = pd.concat(
        [pd.read_parquet(f) for f in sorted(Path("data/odd_ideas/etf/spreads").glob("*.parquet"))]
    )
    cost = (spreads.groupby("symbol")["half_bps"].mean() / 1e4)[FUNDS].to_dict()
    frequent.COST.update(cost)
    spy = ten.asset("SPY")
    p = frequent.Panel({s: ten.asset(f"etf/{s}") for s in FUNDS}, pd.DatetimeIndex(spy.index))
    r = frequent.run(p, frequent.pick(p.total[FUNDS], 3, best=False))[frequent.START :]
    hold = pd.DataFrame({"funds": p.total[FUNDS].mean(axis=1), "spy": spy["total"]})[frequent.START :]
    early = r.index < ten.SPLIT
    rows, parts = {}, {}
    for name, mask in (("early", early), ("late", ~early), ("both", early | ~early)):
        row = ten.judge(r[mask], hold[mask])
        x = np.column_stack([np.ones(mask.sum()), hold[mask].to_numpy()])
        row["gross_t"] = float(ten.first.newey_west(r["gross"][mask].to_numpy(), x)[0])
        row["spy_sharpe"] = float(ten.first.sharpe_ratio(hold["spy"][mask], 252))
        row["paired_t"] = ten.first.compare(r["1x"][mask], hold["spy"][mask])["paired_t"]
        rows[name], parts[name] = row, r[mask]
    checks = {k: rows[k]["t"] >= frequent.MIN_T and rows[k]["extra_2x_pct"] > 0 for k in ("early", "late")}
    config = {"journal": "2026-12-22-yesterdays-losers", "cost": cost, "stage": "measured costs"}
    tables = {k: v.rename(index=str).rename_axis("session") for k, v in parts.items() if k != "both"}
    ten.first.register(
        "losers_measured_early",
        "etf:yesterdays_losers",
        config,
        {"rows": rows},
        checks,
        parts["early"],
        {"losers_measured_late": parts["late"]["1x"]},
        tables,
        parts["early"],
        run_id=sys.argv[1] if len(sys.argv) > 1 else "",
    )
    print(pd.DataFrame(rows).T.round(2).to_string())
    print(checks)


if __name__ == "__main__":
    main()
