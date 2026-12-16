-- Current attributes of each product as seen in the latest batch that sold it:
-- the most common description and the most common unit price in that batch.
-- Ties are broken the same way on every run (latest sale, then text order), because
-- the snapshot on top of this model would read a flip between tied values as a change.
-- The snapshot keeps the history (SCD type 2).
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
),

descriptions as (
    select stock_code, description,
           row_number() over (
               partition by stock_code
               order by count(*) desc, max(invoice_date) desc, description
           ) as rn
    from in_latest
    group by stock_code, description
),

prices as (
    select stock_code, unit_price,
           row_number() over (
               partition by stock_code
               order by count(*) desc, max(invoice_date) desc, unit_price
           ) as rn
    from in_latest
    group by stock_code, unit_price
)

select
    b.stock_code,
    d.description,
    p.unit_price                                            as list_price,
    b._batch_id                                             as last_batch_id,
    -- start of the batch month: a changed version is treated as valid from here
    cast(b._batch_id || '-01' as timestamp)                 as observed_at
from latest_batch b
join descriptions d on d.stock_code = b.stock_code and d.rn = 1
join prices p       on p.stock_code = b.stock_code and p.rn = 1
