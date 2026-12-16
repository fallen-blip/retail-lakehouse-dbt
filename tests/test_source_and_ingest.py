import duckdb
import pandas as pd

from lakehouse.ingest import load_batch
from lakehouse.source import landing_batches, read_batch, synthetic_source, write_batches


def test_synthetic_source_has_the_mess_the_pipeline_must_handle():
    df = synthetic_source()
    assert df["Invoice"].str.startswith("C").any()  # cancellations
    assert df["Customer ID"].isna().any()  # guest checkouts
    assert (df["StockCode"] == "POST").any()  # postage
    assert (df["Price"] <= 0).any()
    assert (df["Quantity"] == 0).any()
    assert df.duplicated().any()
    key = ["Invoice", "StockCode", "InvoiceDate", "Quantity", "Price"]
    assert (df.duplicated(key, keep=False) & ~df.duplicated(keep=False)).any()  # same line, other description
    descs = df.loc[df["StockCode"] == "85123A", "Description"].unique()
    assert len(descs) == 2  # a product that changes, for the snapshot


def test_batches_are_monthly_and_ordered(settings, landed):
    batches = landing_batches(settings.landing_dir)
    assert [b for b, _ in batches] == ["2010-01", "2010-02", "2010-03"]
    total = sum(len(read_batch(p)) for _, p in batches)
    assert total == len(synthetic_source())


def test_write_batches_is_rerunnable(settings, landed):
    again = write_batches(synthetic_source(), settings.landing_dir)
    assert [p.name for p in again] == [p.name for p in landed]


def _audit(db):
    con = duckdb.connect(str(db), read_only=True)
    try:
        return con.execute("select batch_id, status, rows_loaded from ops.load_audit order by started_at").fetchall()
    finally:
        con.close()


def _bronze_count(db, batch=None):
    con = duckdb.connect(str(db), read_only=True)
    try:
        sql = "select count(*) from bronze.raw_transactions"
        return con.execute(sql + (" where _batch_id = ?" if batch else ""), [batch] if batch else []).fetchone()[0]
    finally:
        con.close()


def test_load_is_idempotent(settings, landed):
    batch_id, path = landing_batches(settings.landing_dir)[0]
    first = load_batch(settings.db_path, batch_id, path)
    second = load_batch(settings.db_path, batch_id, path)
    assert first.status == "loaded" and second.status == "skipped"
    assert _bronze_count(settings.db_path) == first.rows
    assert [r[1] for r in _audit(settings.db_path)] == ["loaded", "skipped"]


def test_changed_file_restates_the_month(settings, landed):
    batch_id, path = landing_batches(settings.landing_dir)[0]
    load_batch(settings.db_path, batch_id, path)
    df = read_batch(path).iloc[:-10]
    con = duckdb.connect()
    con.register("df", df)
    con.execute(f"COPY (select * from df) TO '{path.as_posix()}' (FORMAT parquet)")
    con.close()
    res = load_batch(settings.db_path, batch_id, path)
    assert res.status == "reloaded"
    assert _bronze_count(settings.db_path, batch_id) == len(df)


def test_contract_breach_rejects_batch_and_loads_nothing(settings, landed):
    batch_id, path = landing_batches(settings.landing_dir)[1]
    bad = read_batch(path).drop(columns=["Country"])
    res = load_batch(settings.db_path, batch_id, path, frame=bad)
    assert res.status == "rejected"
    assert _bronze_count(settings.db_path) == 0
    assert _audit(settings.db_path)[-1][1] == "rejected"


def test_source_rows_are_numbered_from_one(settings, landed):
    batch_id, path = landing_batches(settings.landing_dir)[0]
    load_batch(settings.db_path, batch_id, path)
    con = duckdb.connect(str(settings.db_path), read_only=True)
    rows = con.execute("select min(_source_row), max(_source_row), count(*) from bronze.raw_transactions").fetchone()
    con.close()
    assert rows[0] == 1 and rows[1] == rows[2]
    assert isinstance(pd.Timestamp.now(), pd.Timestamp)
