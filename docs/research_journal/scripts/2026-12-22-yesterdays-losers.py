"""Yesterday's weakest funds on unseen years and funds (journal 2026-12-22-yesterdays-losers). Offline.

    python <this script> [run id]    # from the main checkout: registered; an id completes an interrupted run

Timing is that of 2026-12-22-frequent-etf-rules.py; its `check` covers it.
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
SAMPLES = {
    "A sectors 1999-2006": (frequent.SECTORS, 3, "1999-01-04", "2006-06-30"),
    "B countries": (frequent.COUNTRIES, 4, "2006-07-03", "2026-06-18"),
    "C broad US": (["DIA", "QQQ", "IWM", "MDY", "SPY"], 1, "2006-07-03", "2026-06-18"),
}
MIN_T = 2.0


def study() -> None:
    spy = ten.asset("SPY")
    names = sorted({s for v in SAMPLES.values() for s in v[0]} - {"SPY"})
    funds = {s: ten.asset(f"etf/{s}") for s in names} | {"SPY": spy}
    frequent.COST["SPY"] = 1e-4
    p = frequent.Panel(funds, pd.DatetimeIndex(spy.index))
    rows, runs = {}, {}
    for name, (chosen, count, since, until) in SAMPLES.items():
        r = frequent.run(p, frequent.pick(p.total[chosen], count, best=False))[since:until]
        hold = pd.DataFrame({"funds": p.total[chosen].mean(axis=1), "spy": spy["total"]})[since:until]
        assert not r["gross"].isna().any(), name
        assert not hold.isna().any().any(), name
        x = np.column_stack([np.ones(len(r)), hold.to_numpy()])
        row = ten.judge(r, hold)
        row["gross_t"] = float(ten.first.newey_west(r["gross"].to_numpy(), x)[0])
        row["breakeven_bps"] = 1e4 * row["gross_extra_pct"] / 100 / (252 * r["trades"].mean())
        rows[name], runs[name] = row, r
    gross = [(r["gross_extra_pct"], r["gross_t"]) for r in rows.values()]
    checks = {
        "two_of_three": sum(e > 0 and t >= MIN_T for e, t in gross) >= 2,
        "all_positive": all(e > 0 for e, _ in gross),
    }
    label, *rest = runs
    tables = {k.replace(" ", "_"): v.rename(index=str).rename_axis("session") for k, v in runs.items()}
    config = {"journal": "2026-12-22-yesterdays-losers", "samples": SAMPLES}
    others = {f"losers_{k}": runs[k]["1x"] for k in rest}
    ident, kind = sys.argv[1] if len(sys.argv) > 1 else "", "etf:yesterdays_losers"
    ten.first.register(
        f"losers_{label}",
        kind,
        config,
        {"rows": rows},
        checks,
        runs[label],
        others,
        tables,
        runs[label],
        run_id=ident,
    )
    print(pd.DataFrame(rows).T.round(2).to_string())
    print(checks)


if __name__ == "__main__":
    study()
