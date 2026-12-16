-- Every bronze row ends up exactly once: in fct_sales if it is good, in quarantine if not.
-- Returns one row per batch where the counts do not add up.
with bronze as (
    select _batch_id, count(*) as n from {{ source('bronze', 'raw_transactions') }} group by 1
),
good as (
    select _batch_id, count(*) as n from {{ ref('fct_sales') }} group by 1
),
bad as (
    select _batch_id, count(*) as n from {{ ref('quarantine_transactions') }} group by 1
)
select b._batch_id, b.n as bronze_rows, coalesce(g.n, 0) as good_rows, coalesce(q.n, 0) as quarantined_rows
from bronze b
left join good g using (_batch_id)
left join bad q using (_batch_id)
where b.n <> coalesce(g.n, 0) + coalesce(q.n, 0)
