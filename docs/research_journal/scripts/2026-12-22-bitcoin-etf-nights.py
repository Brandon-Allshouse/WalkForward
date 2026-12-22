"""A bitcoin ETF held only overnight (journal 2026-12-22-bitcoin-etf-nights). Offline."""

import importlib.util
import sys
from pathlib import Path

import pandas as pd

_spec = importlib.util.spec_from_file_location("ten", Path(__file__).with_name("2026-12-22-ten-odd-ideas.py"))
assert _spec is not None
assert _spec.loader is not None
ten = importlib.util.module_from_spec(_spec)
sys.modules["ten"] = ten
_spec.loader.exec_module(ten)

COST, MIN_T = 2e-4, 2.0


def nights(a: pd.DataFrame) -> pd.DataFrame:
    always = pd.Series(1.0, a.index)
    out: pd.DataFrame = ten.earn(a, always, 0 * always, COST)
    out["days_1x"] = a["day"] - 2 * COST
    out["held"] = a["total"]
    return out


def main() -> None:
    spot, future = ten.asset("IBIT"), ten.asset("BITO")
    parts = {"BITO": nights(future[future.index < spot.index[0]]), "IBIT": nights(spot)}
    both, ether = pd.concat(parts.values()), nights(ten.asset("ETHA"))
    spy = ten.asset("SPY")["total"]
    rows = {}
    for name, d in {"both": both, **parts, "ETHA": ether}.items():
        other = spy.reindex(d.index)
        assert not other.isna().any()
        one = ten.first.compare(d["1x"], other)
        rows[name] = {
            "sessions": len(d), "gross_bps": 1e4 * d["gross"].mean(), "net_bps": 1e4 * d["1x"].mean(),
            "net_t": ten.first.mean_t(d["1x"]), "net_2x_bps": 1e4 * d["2x"].mean(),
            "days_net_bps": 1e4 * d["days_1x"].mean(), "sharpe": one["sharpe"],
            "held_sharpe": ten.first.sharpe_ratio(d["held"], 252), "spy_sharpe": one["spy_sharpe"],
            "paired_t": one["paired_t"], "worst_night_pct": 100 * d["1x"].min(),
            "drawdown": ten.first.max_drawdown((1 + d["1x"]).cumprod()),
            "total_pct": 100 * ((1 + d["1x"]).prod() - 1),
            "held_total_pct": 100 * ((1 + d["held"]).prod() - 1),
        }  # fmt: skip
    p = rows["both"]
    checks = {
        "net_t": p["net_bps"] > 0 and p["net_t"] >= MIN_T,
        "net_2x": p["net_2x_bps"] > 0,
        "beats_spy": p["sharpe"] > p["spy_sharpe"] and p["paired_t"] >= MIN_T,
        "nights_beat_days": all(rows[k]["net_bps"] > rows[k]["days_net_bps"] for k in parts),
        "ether_positive": rows["ETHA"]["net_bps"] > 0,
    }
    config = {"journal": "2026-12-22-bitcoin-etf-nights", "cost": COST, "end": ten.END}
    tables = {k: d.rename(index=str).rename_axis("session") for k, d in (("both", both), ("ETHA", ether))}
    ten.first.register("bitcoin_etf_nights", "etf:overnight", config, {"rows": rows}, checks, both,
                       {"ether_etf_nights": ether["1x"]}, tables, tables["both"],
                       run_id=sys.argv[1] if len(sys.argv) > 1 else "")  # fmt: skip
    print(pd.DataFrame(rows).T.round(2).to_string())
    print(checks)


if __name__ == "__main__":
    main()
