import pandas as pd
import pytest

from lakehouse.contract import ContractError, enforce, validate_and_cast
from lakehouse.source import synthetic_source


def _batch(month: str = "2010-01") -> pd.DataFrame:
    df = synthetic_source()
    return df[df["InvoiceDate"].dt.strftime("%Y-%m") == month].reset_index(drop=True)


def test_good_batch_passes_and_gets_bronze_names_and_types():
    out = enforce(_batch(), "2010-01")
    assert list(out.columns) == [
        "invoice", "stock_code", "description", "quantity", "invoice_date", "price", "customer_id", "country"
    ]
    assert str(out["quantity"].dtype) == "Int64"
    assert str(out["invoice_date"].dtype).startswith("datetime64")


def test_excel_float_codes_become_text():
    df = _batch()
    df["Customer ID"] = df["Customer ID"].astype(object)  # Excel hands these over as floats
    df.loc[0, "Customer ID"] = 13085.0
    df.loc[1, "StockCode"] = "85123.0"
    out = enforce(df, "2010-01")
    assert out.loc[0, "customer_id"] == "13085"
    assert out.loc[1, "stock_code"] == "85123"


def test_missing_column_is_rejected():
    with pytest.raises(ContractError, match="missing columns"):
        enforce(_batch().drop(columns=["Price"]), "2010-01")


def test_unexpected_column_is_rejected():
    df = _batch()
    df["Discount"] = 0
    with pytest.raises(ContractError, match="unexpected columns"):
        enforce(df, "2010-01")


def test_uncastable_values_are_rejected():
    df = _batch()
    df["Quantity"] = df["Quantity"].astype(object)
    df.loc[0, "Quantity"] = "twelve"
    with pytest.raises(ContractError, match="Quantity"):
        enforce(df, "2010-01")


def test_fractional_quantity_is_rejected():
    df = _batch()
    df["Quantity"] = df["Quantity"].astype(float)
    df.loc[0, "Quantity"] = 1.5
    with pytest.raises(ContractError, match="non-integer"):
        enforce(df, "2010-01")


def test_rows_from_another_month_are_rejected():
    _, report = validate_and_cast(_batch(), "2010-02")
    assert not report.ok
    assert any("outside batch month" in p for p in report.problems)


def test_null_in_required_column_is_rejected():
    df = _batch()
    df.loc[0, "Price"] = None
    _, report = validate_and_cast(df, "2010-01")
    assert any("price" in p for p in report.problems)


def test_null_customer_is_allowed():
    df = _batch()
    df.loc[0, "Customer ID"] = None
    out = enforce(df, "2010-01")
    assert pd.isna(out.loc[0, "customer_id"])


def test_empty_batch_is_rejected():
    with pytest.raises(ContractError, match="empty"):
        enforce(_batch().iloc[0:0], "2010-01")
