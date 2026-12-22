"""Half-spreads by time of day from the historical quote sample (journal 2026-12-22-intraday-costs).

Offline; run with the main checkout as the working directory (it holds `data/`):

    python <this script> [--large data/quote_sample_intraday] [--write <table.yaml>]

Prints the counts, medians, 75th percentiles and their intervals, and the effective spreads, and with
`--write` the cost table a run names as `costs.tiers_file`. Read-only on the sample; no strategy result.

The rule, fixed before any strategy was run at these costs: a cell (dollar volume x price x time) is the 75th
percentile of its windows' time-weighted mean quoted half-spread on regular days, rounded up to a whole bp. A
cell under 20 windows takes the dearer of the same tier's pooled $10-and-up value and the next more liquid
tier's value. Then no tier may be cheaper than a more liquid one, and no price under $10 cheaper than $10-50.

`--large` replaces the $100M+ windows at $10 and up by those of the denser sample
(`2026-12-22-intraday-quote-sample.py`), each time bucket priced at the window next to its start, when it is
dearest, instead of the first sample's one window inside it.
"""

import argparse
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from walkforward.config import TieredCosts

BPS = 1e-4
MAX_HALF_BPS = 2000.0
MIN_WINDOWS = 20
SEED = 20261222
SLOTS = ["09:31", "09:50", "12:30", "15:30", "15:57"]
STARTS = [
    {"after_open": 0},
    {"after_open": 15},
    {"after_open": 60},
    {"before_close": 30},
    {"before_close": 5},
]
# the denser sample's window that prices each bucket, under the first sample's name for it
AT_START = {"09:35": "09:31", "09:46": "09:50", "10:31": "12:30", "15:31": "15:30", "15:57": "15:57"}
TIERS = ["100M+", "50-100M", "25-50M", "10-25M", "5-10M", "2-5M", "1-2M", "0.5-1M", "<0.5M"]
EDGES = [0, 0.5e6, 1e6, 2e6, 5e6, 10e6, 25e6, 50e6, 100e6]
PRICES = [400, 200, 50, 10, 5, 0]  # floors; under $2 was not sampled and pays the $2-5 column
IMPACT = [
    10,
    16,
    16,
    16,
    25,
    25,
    45,
    45,
    45,
]  # bps for 1% of a day's volume (journal 2026-12-21-small-cap-costs)
REGULAR_TRADE = set(" @EFI")


def load(folder: Path, kind: str) -> pd.DataFrame:
    parts = sorted(folder.glob(f"{kind}-*.parquet"))
    return pd.concat([pd.read_parquet(p) for p in parts], ignore_index=True) if parts else pd.DataFrame()


def quoted(q: pd.DataFrame, seconds: pd.Series) -> pd.DataFrame:
    """Per window: time-weighted mean half-spread (bps) and the median midpoint. A quote stands until the
    next; one-sided, locked, crossed and absurdly wide ones get no weight."""
    q = q.sort_values(["window", "s"], kind="stable")
    start = q["s"].clip(lower=0)
    end = q["window"].map(seconds)
    following = start.groupby(q["window"]).shift(-1).fillna(end)
    stood = (np.minimum(following, end) - np.minimum(start, end)).to_numpy()
    good = ((q["bp"] > 0) & (q["ap"] > q["bp"])).to_numpy()
    half = np.where(good, (q["ap"] - q["bp"]) / (q["ap"] + q["bp"]) / BPS, np.nan)
    good = good & (np.nan_to_num(half, nan=np.inf) <= MAX_HALF_BPS)
    f = pd.DataFrame({"window": q["window"].to_numpy(), "w": stood, "x": half * stood})[good]
    total = f.groupby("window").sum()
    mid = ((q["ap"] + q["bp"]) / 2)[good].groupby(q["window"][good]).median()
    return pd.DataFrame({"half": (total["x"] / total["w"]).where(total["w"] > 0), "mid": mid})


def effective(q: pd.DataFrame, t: pd.DataFrame) -> pd.Series:
    """Per window: mean |trade - midpoint| (bps) of regular trades against the latest earlier quote."""
    if t.empty:
        return pd.Series(dtype=float)
    t = t[t["c"].map(lambda c: set(c) <= REGULAR_TRADE)].sort_values("s")
    m = pd.merge_asof(
        t, q[["window", "s", "bp", "ap"]].sort_values("s"), on="s", by="window", allow_exact_matches=False
    )
    m = m[(m["bp"] > 0) & (m["ap"] > m["bp"])]
    mid = (m["bp"] + m["ap"]) / 2
    return ((m["p"] - mid).abs() / mid / BPS).groupby(m["window"]).mean()


def off_price(root: Path, w: pd.DataFrame) -> pd.Series:
    """Quotes more than 5% outside the day's bar: a reused ticker or bad quotes."""
    out = pd.Series(False, index=w.index)
    for symbol, g in w[w["group"] != "delisted"].groupby("symbol"):
        path = root / "bars" / "sip" / "1Day" / f"symbol={symbol}" / "all.parquet"
        if not path.exists():
            continue
        b = pd.read_parquet(path, columns=["low", "high"])
        days = pd.DatetimeIndex(b.index.get_level_values("timestamp")).tz_convert("America/New_York").date
        b = b.set_axis(pd.Index([str(d) for d in days])).reindex(g["session"].astype(str))
        out[g.index] = (g["mid"].to_numpy() < b["low"].to_numpy() * 0.95) | (
            g["mid"].to_numpy() > b["high"].to_numpy() * 1.05
        )
    return out


def windows(root: Path, folder: Path) -> pd.DataFrame:
    """Every finished window on a regular day with its tier, price column and spreads (stocks only)."""
    w = pd.read_parquet(folder / "plan.parquet").merge(load(folder, "done"), on="window")
    q, t = load(folder, "quotes"), load(folder, "trades")
    w = w.join(quoted(q, w.set_index("window")["seconds"]), on="window")
    w["effective"] = w["window"].map(effective(q, t))
    w = w[~w["stress"] & (w["group"] != "etf")].reset_index(drop=True)
    w = w[~off_price(root, w)]
    names = {
        "top100": "100M+",
        ">=100M": "100M+",
        "50-100M": "50-100M",
        "25-50M": "25-50M",
        "10-25M": "10-25M",
        "5-10M": "5-10M",
        "2-5M": "2-5M",
        "1-2M": "1-2M",
        "0.5-1M": "0.5-1M",
        "<0.5M": "<0.5M",
    }
    w["tier"] = w["adv"].map(names)
    day_mid = w.groupby(["symbol", "session"])["mid"].transform("median")
    w = w[day_mid >= 2]  # under $2 is excluded from every universe
    w["floor"] = [next(p for p in PRICES if x >= p) for x in day_mid[day_mid >= 2]]
    w["folder"] = folder.name
    print(f"{folder}: {len(w)} regular stock windows, {int(w['half'].isna().sum())} without a usable quote")
    return w.dropna(subset=["half"])


def interval(g: pd.DataFrame, rng: np.random.Generator) -> str:
    """95% interval of the 75th percentile, resampling whole days: stocks of one day share its market."""
    days = [x.to_numpy() for _, x in g.groupby(["folder", "session"])["half"]]
    draws = [
        np.quantile(np.concatenate([days[i] for i in rng.integers(len(days), size=len(days))]), 0.75)
        for _ in range(500)
    ]
    return "[{:.1f}, {:.1f}]".format(*np.quantile(draws, [0.025, 0.975]))


def describe(w: pd.DataFrame, by: list[str], title: str) -> None:
    rng = np.random.default_rng(SEED)
    rows = []
    for key, g in w.groupby(by, sort=False):
        rows.append(
            {
                **dict(zip(by, key, strict=True)),
                "windows": len(g),
                "stocks": g["symbol"].nunique(),
                "days": g["session"].nunique(),
                "median": g["half"].median(),
                "p75": g["half"].quantile(0.75),
                "p75 95%": interval(g, rng),
                "p90": g["half"].quantile(0.9),
                "eff n": g["effective"].count(),
                "eff median": g["effective"].median(),
                "eff p75": g["effective"].quantile(0.75),
            }
        )
    print(f"\n{title} (half-spread per side, bps)\n{pd.DataFrame(rows).round(2).to_string(index=False)}")


def matrix(w: pd.DataFrame) -> tuple[list[list[float]], int]:
    """One time of day's (or the whole day's) half-spreads by the rule, and how many cells were filled in."""

    def p75(g: pd.DataFrame) -> float:
        return math.ceil(g["half"].quantile(0.75) - 1e-9) if len(g) >= MIN_WINDOWS else math.nan

    rows: list[list[float]] = []
    filled = 0
    for i, tier in enumerate(TIERS):
        g = w[w["tier"] == tier]
        pooled = p75(g[g["floor"] >= 10])
        above = rows[-1] if i else [0.0] * len(PRICES)
        row = []
        for j, floor in enumerate(PRICES):
            value = p75(g[g["floor"] == floor])
            if math.isnan(value):
                filled += 1
                value = max(above[j], 0 if math.isnan(pooled) else pooled)
                if value == 0:
                    raise SystemExit(f"nothing to price {tier}, ${floor} and up")
            row.append(max(value, above[j]))
        ten = PRICES.index(10)
        for j in range(ten + 1, len(PRICES)):
            row[j] = max(row[j], row[j - 1])
        rows.append(row)
    return rows, filled


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--large", type=Path)
    parser.add_argument("--write", type=Path)
    args = parser.parse_args()
    root = Path("data")
    w = windows(root, root / "quote_sample")
    if args.large:
        new = windows(root, args.large)
        describe(new[new["group"] == "large"], ["slot"], "denser sample, top 100")
        describe(new[new["group"] == "in_play"], ["slot"], "denser sample, earnings-morning gap-ups")
        new = new[(new["group"] == "large") & (new["tier"] == "100M+") & new["slot"].isin(AT_START)]
        new["slot"] = new["slot"].map(AT_START)
        w = pd.concat([w[(w["tier"] != "100M+") | (w["floor"] < 10)], new], ignore_index=True)
    w = w.sort_values(["slot", "floor"], ascending=[True, False])
    top = w[w["tier"] == "100M+"]
    describe(top[top["floor"] >= 10], ["slot"], "$100M+ a day, $10 and up")
    describe(top, ["slot", "floor"], "$100M+ a day, by price floor")
    recent = top[(top["floor"] >= 10) & (top["session"].astype(str) >= "2021-07")]
    describe(recent, ["slot"], "$100M+ a day, $10 and up, since 2021-07 (the intraday studies' period)")
    by_time = []
    for start, slot in zip(STARTS, SLOTS, strict=True):
        rows, filled = matrix(w[w["slot"] == slot])
        by_time.append({**start, "half_spread_bps": rows})
        print(f"\n{slot} -> {start}: {filled} of {len(TIERS) * len(PRICES)} cells filled in")
        print(pd.DataFrame(rows, index=TIERS, columns=[f"${p}+" for p in PRICES]).to_string())
    later = w[w["slot"].isin(SLOTS[1:])]
    day = later.groupby(["folder", "symbol", "session", "tier", "floor"], as_index=False)["half"].mean()
    whole, _ = matrix(day)
    tiers = [
        {"min_dollar_volume": float(edge), "half_spread_bps": row, "impact_bps": k}
        for edge, row, k in zip(EDGES[::-1], whole, IMPACT, strict=True)
    ]
    table = {
        "price_floors": PRICES,
        "tiers": tiers,
        "lookback_sessions": 60,
        "open_spread_multiplier": 1.0,  # the first time bucket is measured at the open
        "open_impact_multiplier": 2.0,
        "time_of_day": by_time,
    }
    TieredCosts.model_validate(table)
    if args.write:
        head = (
            "# US stocks: half-spread per side (bps) by dollar volume, price and time of day.\n"
            "# Written by docs/research_journal/scripts/2026-12-22-intraday-cost-table.py from sampled SIP\n"
            "# quotes: 75th percentile of each cell, rounded up. Rows: tiers; columns: price_floors.\n"
            f"# Sample: {len(w)} regular windows, {w['symbol'].nunique()} stocks, "
            f"{w['session'].nunique()} days{', large caps from ' + args.large.name if args.large else ''}.\n"
        )
        args.write.parent.mkdir(parents=True, exist_ok=True)
        text = yaml.safe_dump(table, sort_keys=False, default_flow_style=None, width=100)
        args.write.write_text(head + text, encoding="utf-8", newline="\n")
        print(f"\nwrote {args.write}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
