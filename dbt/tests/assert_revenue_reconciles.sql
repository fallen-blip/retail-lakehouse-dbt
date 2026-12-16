-- Revenue in gold matches revenue recomputed from bronze for the lines that passed,
-- per batch, to the cent.
with bronze_good as (
    select b._batch_id, sum(round(b.quantity * b.price, 2)) as revenue
    from {{ source('bronze', 'raw_transactions') }} b
    join {{ ref('stg_transactions') }} s
        on s._batch_id = b._batch_id and s._source_row = b._source_row
    join {{ ref('int_transactions_classified') }} c
        on c._batch_id = s._batch_id and c._source_row = s._source_row
    where c.dq_reason is null
    group by 1
),
gold as (
    select _batch_id, sum(revenue) as revenue from {{ ref('fct_sales') }} group by 1
)
select b._batch_id, b.revenue as bronze_revenue, g.revenue as gold_revenue
from bronze_good b
full join gold g using (_batch_id)
where abs(coalesce(b.revenue, 0) - coalesce(g.revenue, 0)) > 0.01
