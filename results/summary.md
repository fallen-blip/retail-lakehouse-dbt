# Pipeline results

Written by `rlh report` on 2026-12-16.

## Totals

| Metric | Value |
|---|---|
| bronze rows | 1,044,848 |
| fact rows | 1,027,016 |
| quarantined rows | 17,832 |
| batches | 25 |
| products | 4,707 |
| product versions | 5,147 |
| products with history | 408 |
| customers | 5,878 |
| net revenue | 18,926,266.18 |
| dbt tests per build | 40 |
| dbt test failures | 0 |

Every bronze row ends up either in `fct_sales` or in quarantine; a dbt test checks this per batch.

## Quarantined lines by rule

| dq_reason | rows | value |
|---|---|---|
| exact_duplicate | 11,812 | 54,228.42 |
| negative_qty_not_cancellation | 3,393 | 0.00 |
| non_positive_price | 2,626 | -158,676.14 |
| positive_qty_on_cancellation | 1 | 373.57 |

## Net sales by year and market (merchandise only)

| year | market | gross_revenue | returns | net_revenue | orders | return_rate |
|---|---|---|---|---|---|---|
| 2009 | International | 71,039.00 | 2,220.00 | 68,819.00 | 83 | 0.03 |
| 2009 | United Kingdom | 726,699.00 | 17,338.00 | 709,361.00 | 1,583 | 0.02 |
| 2010 | International | 1,319,433.00 | 52,526.00 | 1,266,907.00 | 1,487 | 0.04 |
| 2010 | United Kingdom | 8,054,273.00 | 185,989.00 | 7,868,284.00 | 18,140 | 0.02 |
| 2011 | International | 1,452,370.00 | 29,603.00 | 1,422,767.00 | 1,762 | 0.02 |
| 2011 | United Kingdom | 8,018,879.00 | 428,750.00 | 7,590,128.00 | 16,461 | 0.05 |

![Monthly net revenue](monthly_net_revenue.png)

## Customer segments (RFM)

| segment | customers | net_revenue | revenue_share_pct |
|---|---|---|---|
| Champions | 1,477 | 11,503,878.00 | 70.30 |
| Loyal | 1,248 | 2,421,513.00 | 14.80 |
| At risk | 785 | 1,423,115.00 | 8.70 |
| Hibernating | 1,557 | 621,668.00 | 3.80 |
| New or promising | 456 | 228,783.00 | 1.40 |
| Needs attention | 329 | 161,062.00 | 1.00 |

## Product history example (SCD type 2)

The product with the most versions in the snapshot:

| stock_code | description | valid_from | valid_to |
|---|---|---|---|
| 20685 | RED SPOTTY COIR DOORMAT | 1900-01-01 | 2010-02-01 |
| 20685 | DOOR MAT RED SPOT | 2010-02-01 | 2010-07-01 |
| 20685 | DOORMAT RED SPOT | 2010-07-01 | 2010-10-01 |
| 20685 | DOORMAT RED RETROSPOT | 2010-10-01 | 9999-12-31 |

## Batch runs

One `dbt build` per monthly batch, in order. Each build runs every model, snapshot and test.

| batch_id | load_status | rows_loaded | models_ok | tests_passed | tests_failed | load_s | dbt_s |
|---|---|---|---|---|---|---|---|
| 2009-12 | loaded | 45,228 | 13 | 40 | 0 | 0.30 | 4.90 |
| 2010-01 | loaded | 31,555 | 13 | 40 | 0 | 0.20 | 5.00 |
| 2010-02 | loaded | 29,388 | 13 | 40 | 0 | 0.30 | 5.50 |
| 2010-03 | loaded | 41,511 | 13 | 40 | 0 | 0.20 | 5.30 |
| 2010-04 | loaded | 34,057 | 13 | 40 | 0 | 0.20 | 5.10 |
| 2010-05 | loaded | 35,323 | 13 | 40 | 0 | 0.30 | 5.50 |
| 2010-06 | loaded | 39,983 | 13 | 40 | 0 | 0.20 | 5.40 |
| 2010-07 | loaded | 33,383 | 13 | 40 | 0 | 0.20 | 5.50 |
| 2010-08 | loaded | 33,306 | 13 | 40 | 0 | 0.30 | 5.80 |
| 2010-09 | loaded | 42,091 | 13 | 40 | 0 | 0.20 | 5.70 |
| 2010-10 | loaded | 59,098 | 13 | 40 | 0 | 0.60 | 7.10 |
| 2010-11 | loaded | 78,015 | 13 | 40 | 0 | 0.40 | 6.30 |
| 2010-12 | loaded | 42,481 | 13 | 40 | 0 | 0.30 | 5.90 |
| 2011-01 | loaded | 35,147 | 13 | 40 | 0 | 0.30 | 6.30 |
| 2011-02 | loaded | 27,707 | 13 | 40 | 0 | 0.40 | 6.70 |
| 2011-03 | loaded | 36,748 | 13 | 40 | 0 | 0.20 | 6.00 |
| 2011-04 | loaded | 29,916 | 13 | 40 | 0 | 0.20 | 6.20 |
| 2011-05 | loaded | 37,030 | 13 | 40 | 0 | 0.30 | 6.40 |
| 2011-06 | loaded | 36,874 | 13 | 40 | 0 | 0.20 | 6.20 |
| 2011-07 | loaded | 39,518 | 13 | 40 | 0 | 0.30 | 6.50 |
| 2011-08 | loaded | 35,284 | 13 | 40 | 0 | 0.20 | 6.30 |
| 2011-09 | loaded | 50,226 | 13 | 40 | 0 | 0.50 | 7.60 |
| 2011-10 | loaded | 60,742 | 13 | 40 | 0 | 0.40 | 7.00 |
| 2011-11 | loaded | 84,711 | 13 | 40 | 0 | 0.40 | 7.10 |
| 2011-12 | loaded | 25,526 | 13 | 40 | 0 | 0.20 | 6.80 |
