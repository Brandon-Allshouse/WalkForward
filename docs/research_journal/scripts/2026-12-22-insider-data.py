"""Downloads the insider filings of journal 2026-12-22-insider-purchases and keeps the open-market purchases.

python <this script>     # working directory: the main checkout; about 200 MB, resumable
"""

import json
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pandas as pd
import pyarrow.parquet as pq

SITE, NAME = "https://huggingface.co", "ZipLime/insider-trading"
REVISION = "6c2a6128eda7f12a4cc906cf4ae3071686c0e960"
FIRST_YEAR, LAST_YEAR = 2015, 2026
CUTOFF = pd.Timestamp("2026-06-23", tz="UTC")  # nothing after the research cutoff is kept
ROOT = Path("data/insiders")


def listing(year: int) -> list[dict[str, Any]]:
    url = f"{SITE}/api/datasets/{NAME}/tree/{REVISION}/data/pit/knowledge_year={year}?recursive=true"
    with urllib.request.urlopen(url, timeout=30) as answer:
        files = json.load(answer)
    return [f for f in files if f["type"] == "file" and f["path"].endswith(".parquet")]


def download(file: dict[str, Any]) -> Path:
    path = ROOT / "raw" / file["path"].split("knowledge_year=")[1].replace("/", "_")
    if not path.exists() or path.stat().st_size != file["size"]:
        url = f"{SITE}/datasets/{NAME}/resolve/{REVISION}/{file['path']}"
        with urllib.request.urlopen(url, timeout=90) as answer:
            path.write_bytes(answer.read())
    return path


def main() -> None:
    (ROOT / "raw").mkdir(parents=True, exist_ok=True)
    files = [f for year in range(FIRST_YEAR, LAST_YEAR + 1) for f in listing(year)]
    with ThreadPoolExecutor(4) as pool:
        paths = sorted(pool.map(download, files))
    bought = pd.concat(
        [pq.read_table(p, filters=[("transaction_code", "=", "P")]).to_pandas() for p in paths],
        ignore_index=True,
    )
    bought = bought[bought["knowledge_date"] < CUTOFF]
    bought.to_parquet(ROOT / "purchases.parquet")
    print(f"{len(paths)} files, {len(bought)} purchase rows")


if __name__ == "__main__":
    main()
