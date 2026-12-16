"""Get the source data and cut it into monthly landing batches.

The UCI file is one Excel workbook with two yearly sheets. A real source system
would drop a file per period, so the workbook is split into one parquet file per
month under data/landing/. The pipeline then loads them one at a time, oldest
first, which is what makes the incremental models and the snapshot meaningful.

The two sheets overlap in early December 2010. Rows from the first sheet dated on
or after the first timestamp of the second sheet are dropped, so each sale lands
exactly once.
"""

from __future__ import annotations

import io
import logging
import zipfile
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import requests

from .config import SOURCE_URL, Settings

log = logging.getLogger(__name__)

SHEETS = ("Year 2009-2010", "Year 2010-2011")
SOURCE_COLUMNS = ["Invoice", "StockCode", "Description", "Quantity", "InvoiceDate", "Price", "Customer ID", "Country"]


def download(settings: Settings, url: str = SOURCE_URL) -> Path:
    """Download the workbook once and keep it in data/raw."""
    settings.raw_dir.mkdir(parents=True, exist_ok=True)
    target = settings.raw_dir / "online_retail_II.xlsx"
    if target.exists():
        log.info("Using cached %s", target)
        return target
    log.info("Downloading %s", url)
    resp = requests.get(url, timeout=300)
    resp.raise_for_status()
    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        name = next(n for n in zf.namelist() if n.lower().endswith(".xlsx"))
        target.write_bytes(zf.read(name))
    return target


def read_workbook(path: Path) -> pd.DataFrame:
    """Read both sheets as text (so codes keep their exact form) and remove the overlap."""
    frames = []
    for sheet in SHEETS:
        log.info("Reading sheet %s (slow, about a minute)", sheet)
        df = pd.read_excel(path, sheet_name=sheet, dtype={"Invoice": str, "StockCode": str, "Customer ID": str})
        df["_sheet"] = sheet
        frames.append(df)
    first, second = frames
    cutoff = pd.to_datetime(second["InvoiceDate"]).min()
    overlap = pd.to_datetime(first["InvoiceDate"]) >= cutoff
    log.info("Dropping %d rows of sheet 1 that sheet 2 also covers (from %s)", int(overlap.sum()), cutoff)
    combined = pd.concat([first[~overlap], second], ignore_index=True)
    return combined[SOURCE_COLUMNS]


def write_batches(df: pd.DataFrame, landing_dir: Path) -> list[Path]:
    """Write one parquet file per calendar month. Rewrites files, so it is safe to rerun."""
    landing_dir.mkdir(parents=True, exist_ok=True)
    df = df.copy()
    df["InvoiceDate"] = pd.to_datetime(df["InvoiceDate"])
    months = df["InvoiceDate"].dt.to_period("M")
    paths = []
    con = duckdb.connect()
    for month, part in df.groupby(months, sort=True):
        path = landing_dir / f"online_retail_{month}.parquet"
        part = part.reset_index(drop=True)
        con.register("part", part)
        con.execute(f"COPY (SELECT * FROM part) TO '{path.as_posix()}' (FORMAT parquet)")
        con.unregister("part")
        paths.append(path)
    con.close()
    log.info("Wrote %d monthly batches to %s", len(paths), landing_dir)
    return paths


def landing_batches(landing_dir: Path) -> list[tuple[str, Path]]:
    """(batch_id, path) for every landing file, oldest first. batch_id is YYYY-MM."""
    out = []
    for path in sorted(landing_dir.glob("online_retail_*.parquet")):
        out.append((path.stem.removeprefix("online_retail_"), path))
    return out


def read_batch(path: Path) -> pd.DataFrame:
    con = duckdb.connect()
    try:
        return con.execute(f"SELECT * FROM read_parquet('{path.as_posix()}')").df()
    finally:
        con.close()


def synthetic_source(seed: int = 7, months: tuple[str, ...] = ("2010-01", "2010-02", "2010-03")) -> pd.DataFrame:
    """A small stand-in for the real workbook with the same columns and the same kinds of mess.

    It has cancellations, guest customers, postage and fee codes, zero and negative prices,
    stock adjustments, exact duplicates, and one product whose description and price change
    between months (for the snapshot and the price mart).
    """
    rng = np.random.default_rng(seed)
    products = {f"{20000 + i}": (f"PRODUCT {i} GIFT", round(float(rng.uniform(0.5, 9.0)), 2)) for i in range(25)}
    products["85123A"] = ("WHITE HANGING HEART T-LIGHT HOLDER", 2.55)
    customers = [str(12000 + i) for i in range(30)]
    countries = ["United Kingdom"] * 6 + ["France", "Germany", "EIRE", "Netherlands"]
    rows = []
    inv = 500000
    for m_i, month in enumerate(months):
        start = pd.Timestamp(f"{month}-01")
        days = start.days_in_month
        for _ in range(40):
            inv += 1
            ts = start + pd.Timedelta(days=int(rng.integers(0, days)), hours=int(rng.integers(8, 18)))
            cust = None if rng.random() < 0.15 else str(rng.choice(customers))
            country = str(rng.choice(countries))
            codes = rng.choice(list(products), size=int(rng.integers(1, 6)), replace=False)
            for code in codes:
                desc, price = products[code]
                if code == "85123A" and m_i >= 1:
                    desc, price = "CREAM HANGING HEART T-LIGHT HOLDER", 2.95
                rows.append([str(inv), code, desc, int(rng.integers(1, 25)), ts, price, cust, country])
            if rng.random() < 0.3:
                rows.append([str(inv), "POST", "POSTAGE", 1, ts, 18.0, cust, country])
        # cancellations of a few earlier lines
        for row in [r for r in rows if r[4] >= start][:5]:
            ts = row[4] + pd.Timedelta(hours=2)
            if ts.to_period("M") == start.to_period("M"):
                rows.append(["C" + row[0], row[1], row[2], -row[3], ts, row[5], row[6], row[7]])
        ts = start + pd.Timedelta(days=3, hours=10)
        rows.append([str(inv + 900), "22000", "check", -12, ts, 0.0, None, "United Kingdom"])  # stock adjustment
        rows.append([str(inv + 901), "21000", "PRODUCT X", 0, ts, 1.0, None, "United Kingdom"])  # zero quantity
        rows.append(["A" + str(inv + 902), "B", "Adjust bad debt", 1, ts, -1500.0, None, "United Kingdom"])
        rows.append([str(inv + 903), "20001", "PRODUCT 1 GIFT", 3, ts, 0.0, "12001", "France"])  # free line
        rows.append(rows[-5])  # exact duplicate of a real line
        # same line twice with two spellings of the description: both are real lines
        twin = next(r for r in rows if r[4] >= start and r[1] not in ("85123A", "POST") and r[3] > 0)
        rows.append([*twin[:2], twin[2] + " SET", *twin[3:]])
    df = pd.DataFrame(rows, columns=SOURCE_COLUMNS)
    return df.sort_values("InvoiceDate", kind="stable").reset_index(drop=True)
