-- Current description of each product as seen in the latest batch that sold it: the most
-- common description in that batch. Ties are broken the same way on every run (latest
-- sale, then text order), because the snapshot on top of this model would read a flip
-- between tied values as a change. The snapshot keeps the history (SCD type 2).
--
-- Price is deliberately not tracked here. The retailer sells the same item at different
-- prices to retail and wholesale buyers, so "the usual price" flips between tiers from one
-- month to the next and would create a new version almost every month without anything
-- having changed. Prices paid are in mart_product_monthly_price instead.
with lines as (
    select stock_code, description, _batch_id, invoice_date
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

descriptions as (
    select l.stock_code, l.description,
           row_number() over (
               partition by l.stock_code
               order by count(*) desc, max(l.invoice_date) desc, l.description
           ) as rn
    from lines l
    join latest_batch b using (stock_code, _batch_id)
    group by l.stock_code, l.description
)

select
    b.stock_code,
    d.description,
    b._batch_id                                             as last_batch_id,
    -- start of the batch month: a changed version is treated as valid from here
    cast(b._batch_id || '-01' as timestamp)                 as observed_at
from latest_batch b
join descriptions d on d.stock_code = b.stock_code and d.rn = 1
