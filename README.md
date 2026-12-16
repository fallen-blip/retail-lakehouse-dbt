# Retail lakehouse with dbt and DuckDB

A small but complete batch data platform built on a real, messy public dataset: two years of
transactions from a UK online retailer (UCI Online Retail II, about one million lines). The raw
workbook is split into monthly files the way a source system would drop them, and each month is
loaded and modelled in order, so the incremental logic, the history tracking and the data
quality checks all run the way they would in production rather than in one big batch.

It runs on a laptop with no services: DuckDB is the warehouse, dbt builds the models, and plain
Python does ingestion and orchestration. A GitHub Actions workflow runs the whole pipeline on the
real data and commits the report in `results/`.

## What it shows

- **Medallion layers**: bronze (raw, append only, with load metadata), silver (typed, cleaned,
  classified), gold (star schema and marts for BI).
- **Data contract at the door**: each landing file is checked for columns, types and dates before
  it reaches bronze. A file that breaks the contract is rejected whole and logged; nothing half
  loads.
- **Idempotent, restatable loads**: every batch file is hashed. Loading the same file again is a
  no-op; loading a changed file for a month that was already loaded replaces that month in one
  transaction (bronze, then the incremental dbt models by `_batch_id`).
- **Quarantine instead of silent drops**: bad lines (duplicates, zero quantity, negative quantity
  that is not a cancellation, non-positive prices, missing codes) go to
  `silver.quarantine_transactions` with the rule that caught them. A dbt test checks after every
  batch that `bronze rows = fact rows + quarantined rows`.
- **Slowly changing dimension (type 2)**: a dbt snapshot tracks product description changes
  month by month. Sales join to the product version that was valid on the invoice date, so old
  sales keep their old description. Prices are kept in a separate monthly price mart (see the
  design choices for why).
- **Tests at every layer**: dbt generic and singular tests (uniqueness, relationships, accepted
  values, revenue reconciliation, no overlapping product versions, no sales in the future), a dbt
  unit test for the quarantine rules, and pytest for the Python side and the full pipeline.
- **Run audit**: `ops.load_audit` and `ops.pipeline_runs` record every load and build with row
  counts, test counts and timings.

## Architecture

```mermaid
flowchart LR
    A[UCI workbook<br/>2 sheets, ~1M lines] -->|rlh land| B[landing/<br/>one parquet file per month]
    B -->|contract check,<br/>hash, load| C[(bronze.raw_transactions<br/>ops.load_audit)]
    C -->|dbt build| D[silver<br/>stg_transactions<br/>int_transactions_classified<br/>quarantine_transactions]
    D --> E[snapshots.snap_products<br/>SCD type 2]
    D --> F[gold<br/>fct_sales, dim_product,<br/>dim_customer, dim_date]
    E --> F
    F --> G[marts<br/>monthly KPIs, weekly demand,<br/>customer RFM, monthly prices]
    G -->|rlh export / report| H[parquet exports,<br/>results/summary.md]
```

### Layers

| Layer | Objects | Notes |
|---|---|---|
| bronze | `raw_transactions` | Source columns as text and numbers, plus `_batch_id`, `_source_file`, `_source_row`, `_file_hash`, `_loaded_at`. Never edited, only replaced per batch on restatement. |
| silver | `stg_transactions` (view) | Trimmed, renamed, typed. Flags cancellations (invoice starts with `C`) and merchandise (5-digit stock codes, plus a seed of known non-product codes such as postage and bank charges). |
| silver | `int_transactions_classified` | Incremental by `_batch_id`. Stable `line_key` (hash of the line plus its occurrence number, so true duplicates stay visible) and `dq_reason` for lines that fail a rule. |
| silver | `quarantine_transactions` | The lines with a `dq_reason`, kept for review. |
| snapshots | `snap_products` | dbt snapshot, `check` strategy on description, observed at the batch month. |
| gold | `fct_sales` | Grain: one good source line. Returns stay in with negative quantity, so sums give net sales. Incremental by `_batch_id`. |
| gold | `dim_product`, `dim_customer`, `dim_date` | `dim_product` has one row per product version with `valid_from` / `valid_to`; guests map to a `GUEST` customer. |
| gold | `mart_monthly_kpis`, `mart_weekly_product_demand`, `mart_customer_rfm`, `mart_product_monthly_price` | Revenue, returns and orders by month and market; weekly units per product for forecasting; recency, frequency and value scores with named segments; min, median and max price paid per product and month. |

### Design choices

- **Monthly replay instead of one load.** Most bugs in incremental models only show up on the
  second or third run. Replaying 25 months makes every run after the first an incremental run.
- **`delete+insert` on `_batch_id`** for the incremental models. It is simpler to reason about
  than a merge on line keys, and it makes restating a month exact: the month's rows go and come
  back from the new file.
- **Quarantine as a model, not a filter.** Dropping bad rows quietly is how revenue numbers stop
  matching the source. Keeping them with a reason makes the reconciliation test possible.
- **Snapshot timestamps come from the data, not the clock.** The snapshot uses the batch month as
  `updated_at`, so replaying history gives the same validity dates every time.
- **Price is not a slowly changing attribute here.** The first full run tracked price in the
  snapshot too and produced about four versions per product. The cause was tiered pricing: the
  same item sells at a retail and a wholesale price, so the most common price in a month flips
  between tiers without anything having changed. The snapshot now tracks the description only,
  and the spread of prices paid lives in `mart_product_monthly_price`.
- **dbt runs in a subprocess.** The Python side and dbt both open the DuckDB file; running dbt as
  its own process avoids two writers in one process holding the file with different settings.

## How to run

Python 3.11 or newer.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

# Offline: a small synthetic source with the same quirks as the real data
rlh run --sample                  # land, replay 3 months, export, report -> results_sample/

# Real data (downloads about 45 MB from the UCI repository)
rlh land                          # split the workbook into monthly landing files
rlh replay                        # load and build every month in order
rlh export                        # gold tables to data/exports/*.parquet
rlh report                        # results/summary.md, metrics.json, chart

pytest -q                         # unit tests and full pipeline runs on the sample
```

Explore the warehouse afterwards:

```bash
duckdb data/warehouse.duckdb "select * from gold.mart_monthly_kpis order by year_month, market limit 12"
```

Paths can be changed with `LAKEHOUSE_DATA_DIR`, `LAKEHOUSE_DB` and `LAKEHOUSE_RESULTS`.

## Results

The `pipeline` workflow runs everything on the real data and commits the output to
[`results/summary.md`](results/summary.md): row counts per layer, quarantined lines by rule,
net sales by year and market, customer segments, an example product history and the timing and
test counts for each monthly batch.

From the latest run on the full data set (December 2009 to December 2011):

- **Reconciliation**: 1,044,848 source lines = 1,027,016 lines in `fct_sales` + 17,832 in
  quarantine, checked after each of the 25 monthly batches. 40 dbt tests per build, no failures.
- **Quarantine by rule**: 11,812 exact duplicates, 3,393 negative quantities that are not
  cancellations (stock adjustments), 2,626 zero or negative prices, 1 positive quantity on a
  cancellation invoice.
- **Sales**: net merchandise revenue of 18.9 million across 5,878 customers. The UK is about 85%
  of it.
- **Customers**: the 1,477 Champions (25% of customers) bring 70% of net revenue.
- **Product history**: 4,707 products, 408 of them renamed at least once, 5,147 versions in all.
  Each build takes 5 to 8 seconds on a GitHub runner.

## Tests

- `tests/test_contract.py`: the landing contract (missing or extra columns, bad types,
  fractional quantities, rows outside the batch month, nulls).
- `tests/test_source_and_ingest.py`: batching, idempotent loads, restating a month, rejected
  batches leaving bronze untouched.
- `tests/test_pipeline_end_to_end.py`: seeds, three monthly dbt builds with all dbt tests, the
  reconciliation, each quarantine rule, the SCD2 history and point-in-time joins, restating a
  month after gold is built, and the exports and report.

CI runs ruff, pytest and `rlh run --sample` on every push.

## Limitations

- The dataset is a single retailer's sales lines. There is no separate product master or
  customer master, so product attributes are derived from the transactions (the most
  frequent description and the most frequent price in the month).
- DuckDB is a single-file warehouse. The same models would run on Databricks or Snowflake with a
  different dbt adapter; the `generate_schema_name` macro and the incremental strategy are the
  parts that would need checking.
- Orchestration is a Python loop and a GitHub Actions workflow, not a scheduler with retries and
  backfill controls.

## Layout

```
src/lakehouse/      config, data contract, source download and batching, ingestion,
                    dbt runner, pipeline, report, CLI
dbt/                dbt project: staging, intermediate, marts, snapshot, seeds,
                    macros, singular tests
tests/              pytest
.github/workflows/  ci (tests + sample run) and pipeline (real data)
```

Data: Chen, D. (2012). Online Retail II [Dataset]. UCI Machine Learning Repository.
https://doi.org/10.24432/C5CG6D (CC BY 4.0).
