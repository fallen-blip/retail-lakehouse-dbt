"""Full runs on the synthetic source: dbt seed, three monthly builds with all tests, a restatement."""

import json

import duckdb
import pytest

from lakehouse.dbt_runner import parse_run_results
from lakehouse.pipeline import export_gold, process_batch, replay
from lakehouse.report import build_report
from lakehouse.source import landing_batches, read_batch


def _one(db, sql):
    con = duckdb.connect(str(db), read_only=True)
    try:
        return con.execute(sql).fetchone()
    finally:
        con.close()


@pytest.fixture()
def built(settings, landed):
    summaries = replay(settings)
    return settings, summaries


def test_replay_builds_every_batch_with_all_tests_passing(built):
    settings, summaries = built
    assert [s["batch_id"] for s in summaries] == ["2010-01", "2010-02", "2010-03"]
    assert all(s["dbt_success"] and s["tests_failed"] == 0 for s in summaries)
    assert all(s["tests_passed"] >= 30 for s in summaries)


def test_bronze_reconciles_to_fact_plus_quarantine(built):
    settings, _ = built
    bronze, fact, quarantine = _one(settings.db_path, """
        select (select count(*) from bronze.raw_transactions),
               (select count(*) from gold.fct_sales),
               (select count(*) from silver.quarantine_transactions)""")
    assert bronze == fact + quarantine
    assert quarantine > 0


def test_each_quarantine_rule_catches_the_planted_rows(built):
    settings, _ = built
    con = duckdb.connect(str(settings.db_path), read_only=True)
    reasons = dict(con.execute("select dq_reason, count(*) from silver.quarantine_transactions group by 1").fetchall())
    con.close()
    assert reasons["exact_duplicate"] == 3
    assert reasons["zero_quantity"] == 3
    assert reasons["negative_qty_not_cancellation"] == 3
    assert reasons["non_positive_price"] == 6  # bad debt adjustments and free lines


def test_snapshot_keeps_product_history_by_batch_month(built):
    settings, _ = built
    con = duckdb.connect(str(settings.db_path), read_only=True)
    versions = con.execute("""
        select description, cast(valid_from as date), cast(valid_to as date), is_current
        from gold.dim_product where stock_code = '85123A' order by valid_from""").fetchall()
    con.close()
    assert [v[0] for v in versions] == ["WHITE HANGING HEART T-LIGHT HOLDER", "CREAM HANGING HEART T-LIGHT HOLDER"]
    assert str(versions[1][1]) == "2010-02-01" and versions[1][3]


def test_price_change_is_in_the_price_mart_not_a_new_version(built):
    settings, _ = built
    rows = duckdb.connect(str(settings.db_path), read_only=True)
    try:
        prices = rows.execute("""
            select strftime(month, '%Y-%m'), min_price, max_price
            from gold.mart_product_monthly_price where stock_code = '85123A' order by month""").fetchall()
        versions = rows.execute(
            "select count(*) from gold.dim_product where stock_code = '85123A'").fetchone()[0]
    finally:
        rows.close()
    assert prices[0] == ("2010-01", 2.55, 2.55)
    assert prices[1][1:] == (2.95, 2.95)
    assert versions == 2  # one per description, not one per price


def test_sales_point_at_the_version_valid_on_their_date(built):
    settings, _ = built
    old, new = _one(settings.db_path, """
        select count(*) filter (where p.description like 'WHITE%' and f.invoice_date < date '2010-02-01'),
               count(*) filter (where p.description like 'CREAM%' and f.invoice_date >= date '2010-02-01')
        from gold.fct_sales f join gold.dim_product p using (product_version_key)
        where f.stock_code = '85123A'""")
    total = _one(settings.db_path, "select count(*) from gold.fct_sales where stock_code = '85123A'")[0]
    assert old + new == total and old > 0 and new > 0


def test_restated_month_replaces_rows_instead_of_adding(built):
    settings, _ = built
    before = _one(settings.db_path, "select count(*) from gold.fct_sales where _batch_id = '2010-02'")[0]
    batch_id, path = landing_batches(settings.landing_dir)[1]
    df = read_batch(path)
    df = df[~df["Invoice"].str.startswith(("C", "A"))].iloc[:-20]  # drop some good lines
    con = duckdb.connect()
    con.register("df", df)
    con.execute(f"COPY (select * from df) TO '{path.as_posix()}' (FORMAT parquet)")
    con.close()
    summary = process_batch(settings, batch_id, path)
    assert summary["load_status"] == "reloaded" and summary["tests_failed"] == 0
    after = _one(settings.db_path, "select count(*) from gold.fct_sales where _batch_id = '2010-02'")[0]
    assert after < before
    bronze, fact, quarantine = _one(settings.db_path, """
        select (select count(*) from bronze.raw_transactions),
               (select count(*) from gold.fct_sales),
               (select count(*) from silver.quarantine_transactions)""")
    assert bronze == fact + quarantine


def test_rerunning_the_same_batch_changes_nothing(built):
    settings, _ = built
    before = _one(settings.db_path, "select count(*), sum(revenue) from gold.fct_sales")
    batch_id, path = landing_batches(settings.landing_dir)[2]
    summary = process_batch(settings, batch_id, path)
    assert summary["load_status"] == "skipped"
    assert _one(settings.db_path, "select count(*), sum(revenue) from gold.fct_sales") == before


def test_export_and_report(built):
    settings, _ = built
    paths = export_gold(settings)
    assert {p.stem for p in paths} >= {"fct_sales", "dim_product", "mart_customer_rfm", "mart_monthly_kpis"}
    metrics = build_report(settings.db_path, settings.results_dir)
    assert metrics["bronze_rows"] == metrics["fact_rows"] + metrics["quarantined_rows"]
    assert (settings.results_dir / "summary.md").exists()
    assert (settings.results_dir / "monthly_net_revenue.png").stat().st_size > 0


def test_parse_run_results(tmp_path):
    p = tmp_path / "run_results.json"
    p.write_text(json.dumps({"results": [
        {"unique_id": "model.retail_lakehouse.fct_sales", "status": "success", "execution_time": 0.5},
        {"unique_id": "test.retail_lakehouse.unique_fct_sales_line_key.abc", "status": "fail", "failures": 2,
         "message": "Got 2 results"},
        {"unique_id": "unit_test.retail_lakehouse.int_transactions_classified.dq_rules", "status": "pass"},
    ]}))
    rows = parse_run_results(p)
    assert [r["resource_type"] for r in rows] == ["model", "test", "unit_test"]
    assert rows[1]["failures"] == 2
