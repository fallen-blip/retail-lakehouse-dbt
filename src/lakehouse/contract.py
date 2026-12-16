"""Data contract for a landing batch.

A batch must have exactly the expected columns, values that cast to the expected
types, and dates inside the batch's month. A batch that breaks the contract is
rejected as a whole and recorded in the audit table; nothing partial reaches bronze.
Row-level problems (zero quantity, bad prices, duplicates) are not contract
breaches. They are handled later in silver, where bad rows go to quarantine.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

# landing column -> (bronze column, pandas dtype after casting)
COLUMNS: dict[str, tuple[str, str]] = {
    "Invoice": ("invoice", "string"),
    "StockCode": ("stock_code", "string"),
    "Description": ("description", "string"),
    "Quantity": ("quantity", "Int64"),
    "InvoiceDate": ("invoice_date", "datetime64[ns]"),
    "Price": ("price", "float64"),
    "Customer ID": ("customer_id", "string"),
    "Country": ("country", "string"),
}
REQUIRED_NON_NULL = ["invoice", "quantity", "invoice_date", "price"]


class ContractError(ValueError):
    """The batch does not meet the contract and must not be loaded."""


@dataclass
class ContractReport:
    batch_id: str
    rows: int
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems


def _clean_code(value: object) -> object:
    """Excel turns numeric codes into floats ('85123.0'); turn them back into text."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return pd.NA
    text = str(value).strip()
    if text.endswith(".0") and text[:-2].isdigit():
        text = text[:-2]
    return text or pd.NA


def validate_and_cast(df: pd.DataFrame, batch_id: str) -> tuple[pd.DataFrame, ContractReport]:
    """Check a landing batch against the contract and return it with bronze names and types."""
    report = ContractReport(batch_id=batch_id, rows=len(df))
    expected, actual = list(COLUMNS), list(df.columns)
    missing = [c for c in expected if c not in actual]
    extra = [c for c in actual if c not in expected]
    if missing:
        report.problems.append(f"missing columns: {missing}")
    if extra:
        report.problems.append(f"unexpected columns: {extra}")
    if report.problems:
        return df, report
    if df.empty:
        report.problems.append("batch is empty")
        return df, report

    out = pd.DataFrame(index=df.index)
    for src, (dst, dtype) in COLUMNS.items():
        col = df[src]
        try:
            if dst in ("invoice", "stock_code", "customer_id"):
                out[dst] = col.map(_clean_code).astype("string")
            elif dtype == "string":
                out[dst] = col.astype("string").str.strip()
            elif dtype == "Int64":
                num = pd.to_numeric(col, errors="raise")
                if (num.dropna() % 1 != 0).any():
                    raise ValueError("non-integer quantities")
                out[dst] = num.astype("Int64")
            elif dtype.startswith("datetime"):
                out[dst] = pd.to_datetime(col, errors="raise")
            else:
                out[dst] = pd.to_numeric(col, errors="raise").astype(dtype)
        except (ValueError, TypeError) as err:
            report.problems.append(f"column {src!r} does not cast to {dtype}: {err}")
    if report.problems:
        return df, report

    for col in REQUIRED_NON_NULL:
        n = int(out[col].isna().sum())
        if n:
            report.problems.append(f"{n} null values in required column {col}")

    period = pd.Period(batch_id, freq="M")
    outside = ~out["invoice_date"].dt.to_period("M").eq(period)
    if outside.any():
        report.problems.append(f"{int(outside.sum())} rows dated outside batch month {batch_id}")
    return out, report


def enforce(df: pd.DataFrame, batch_id: str) -> pd.DataFrame:
    out, report = validate_and_cast(df, batch_id)
    if not report.ok:
        raise ContractError(f"batch {batch_id} rejected: " + "; ".join(report.problems))
    return out
