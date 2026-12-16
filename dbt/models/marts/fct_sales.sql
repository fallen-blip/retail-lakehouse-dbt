{{
    config(
        materialized='incremental',
        incremental_strategy='delete+insert',
        unique_key='_batch_id',
    )
}}

-- Grain: one good source line. Returns (cancellation lines) stay in with negative
-- quantity and revenue, so sums give net sales. Each line points at the product
-- version that was valid on the invoice date.
with lines as (
    select *
    from {{ ref('int_transactions_classified') }}
    where dq_reason is null
    {% if is_incremental() %}
      and _loaded_at > (select coalesce(max(_loaded_at), timestamp '1900-01-01') from {{ this }})
    {% endif %}
)

select
    l.line_key,
    l.invoice,
    l.invoice_date,
    cast(strftime(l.invoice_day, '%Y%m%d') as integer)     as date_key,
    l.stock_code,
    p.product_version_key,
    coalesce(l.customer_id, 'GUEST')                        as customer_id,
    l.country,
    l.quantity,
    l.unit_price,
    round(l.quantity * l.unit_price, 2)                     as revenue,
    l.is_cancellation                                       as is_return,
    l.is_merchandise,
    l._batch_id,
    l._loaded_at
from lines l
left join {{ ref('dim_product') }} p
    on  p.stock_code = l.stock_code
    and l.invoice_date >= p.valid_from
    and l.invoice_date <  p.valid_to
