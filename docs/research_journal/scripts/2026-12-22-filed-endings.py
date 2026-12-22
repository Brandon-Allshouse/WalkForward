"""Which "unexplained" endings of the broad universe were completed deals or bankruptcies, by SEC filings.

Writes configs/universe/us_broad_filed_endings.csv for `wf universe broad endings`. Reads only the caches
of `wf earnings broad map`; run from the main checkout:

    python <this script> <output csv>

The company's 8-Ks filed from 10 days before to 15 days after the last session decide:
- `deal`: a delisting notice (item 3.01) with a completed acquisition (2.01), a change of control (5.01)
  or a change of holders' rights (3.03), and no bankruptcy (1.03) from 400 days before to 60 after;
- `bankruptcy`: item 1.03 in that window, without a delisting notice next to an acquisition or a change of
  control (item 3.03 alone also comes with bankruptcies: Chesapeake).
Anything else, and every company that doesn't file 8-Ks, stays unexplained.
"""

import gzip
import json
import sys
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

CONVERSIONS = {"CVRR", "DVMT", "NYRT"}  # bought in, exchanged for the parent's shares, turned into a trust
SUBMISSIONS = Path("data/earnings_broad/evidence/submissions")


def eight_ks(cik: str) -> pd.DataFrame:
    pages = []
    for path in sorted(SUBMISSIONS.glob(f"CIK{int(cik):010d}*.json.gz")):
        page = json.loads(gzip.decompress(path.read_bytes()))
        page = page["filings"]["recent"] if "filings" in page else page
        pages.append(pd.DataFrame({k: page[k] for k in ("form", "items", "filingDate", "accessionNumber")}))
    if not pages:
        return pd.DataFrame(columns=["form", "items", "filingDate", "accessionNumber", "day"])
    out = pd.concat(pages).drop_duplicates("accessionNumber")
    out = out[out["form"].str.startswith("8-K")]
    out["items"] = out["items"].fillna("").str.split(",")
    out["day"] = [date.fromisoformat(d) for d in out["filingDate"]]
    return out.sort_values("day")


def company(mapping: pd.DataFrame, symbol: str, last: date) -> str | None:
    for r in mapping[(mapping["ticker"] == symbol) & mapping["cik"].notna()].itertuples():
        starts = pd.isna(r.valid_from) or r.valid_from <= last
        if starts and (pd.isna(r.valid_to) or r.valid_to >= last - timedelta(days=20)):
            return str(r.cik)
    return None


def main(out: Path) -> None:
    endings = pd.read_parquet("data/universe/us_broad/endings.parquet")
    mapping = pd.read_parquet("data/earnings_broad/mapping.parquet")
    rows = []
    open_ = endings[endings["cause"].isin(["unexplained", "deal_filed", "bankruptcy"])]
    for symbol, last in zip(open_["symbol"], open_["last_session"], strict=True):
        cik = company(mapping, symbol, last)
        if cik is None:
            continue
        filings = eight_ks(cik)

        def between(before: int, after: int, f: pd.DataFrame = filings, last: date = last) -> pd.DataFrame:
            return f[(f["day"] >= last - timedelta(days=before)) & (f["day"] <= last + timedelta(days=after))]

        near = between(10, 15)
        items = {i for row in near["items"] for i in row}
        sold = ("3.01" in items and bool(items & {"2.01", "5.01"})) or symbol in CONVERSIONS
        wide = between(400, 60)
        broke = wide[[("1.03" in i) for i in wide["items"]]]
        deal = sold and not len(broke)
        if not deal and (sold or not len(broke)):  # both, or neither
            continue
        proof = near[[("3.01" in i) for i in near["items"]]].iloc[-1] if deal else broke.iloc[0]
        outcome = "deal" if deal else "bankruptcy"
        rows.append((symbol, last, outcome, proof["day"], proof["accessionNumber"]))
    table = pd.DataFrame(rows, columns=["symbol", "last_session", "outcome", "filed", "accession"])
    table.to_csv(out, index=False, lineterminator="\n")
    print(table["outcome"].value_counts().to_dict(), "of", len(open_))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
