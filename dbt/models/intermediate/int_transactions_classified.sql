{{
    config(
        materialized='incremental',
        incremental_strategy='delete+insert',
        unique_key='_batch_id',
    )
}}

-- Every staged line gets a stable business key and a data quality verdict.
-- dq_reason is null for good lines; otherwise the first rule the line breaks.

with staged as (
    select * from {{ ref('stg_transactions') }}
    {{ new_batches_filter() }}
),

keyed as (
    select
        *,
        row_number() over (
            partition by invoice, stock_code, invoice_date, quantity, unit_price, customer_id, description
            order by _source_row
        ) as occurrence
    from staged
)

select
    -- every column that defines a duplicate is in the key, so two lines that differ only
    -- in description (it happens in the source) still get different keys
    md5(concat_ws('|', invoice, coalesce(stock_code, ''), invoice_date, quantity, unit_price,
                  coalesce(customer_id, ''), coalesce(description, ''), occurrence)) as line_key,
    *,
    case
        when stock_code is null                         then 'missing_stock_code'
        when occurrence > 1                             then 'exact_duplicate'
        when quantity = 0                               then 'zero_quantity'
        when quantity < 0 and not is_cancellation       then 'negative_qty_not_cancellation'
        when quantity > 0 and is_cancellation           then 'positive_qty_on_cancellation'
        when unit_price <= 0                            then 'non_positive_price'
    end                                                 as dq_reason
from keyed
