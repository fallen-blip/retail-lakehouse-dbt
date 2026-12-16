-- Current attributes of each product as seen in the latest batch that sold it:
-- the most common description and the most common unit price in that batch.
-- The snapshot on top of this model keeps the history (SCD type 2).
with lines as (
    select stock_code, description, unit_price, _batch_id, invoice_date
    from {{ ref('int_transactions_classified') }}
    where dq_reason is null
      and is_merchandise
      and not is_cancellation
      and description is not null
),

latest_batch as (
    select stock_code, max(_batch_id) as _batch_id
    from lines
    group by stock_code
),

in_latest as (
    select l.*
    from lines l
    join latest_batch b using (stock_code, _batch_id)
)

select
    stock_code,
    mode(description)                                       as description,
    mode(unit_price)                                        as list_price,
    max(_batch_id)                                          as last_batch_id,
    -- start of the batch month: a changed version is treated as valid from here
    cast(max(_batch_id) || '-01' as timestamp)              as observed_at
from in_latest
group by stock_code
