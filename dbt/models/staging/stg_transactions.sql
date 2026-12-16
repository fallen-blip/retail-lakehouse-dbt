-- One row per source line, with cleaned codes and the flags the silver layer needs.
with src as (
    select * from {{ source('bronze', 'raw_transactions') }}
),

overrides as (
    select * from {{ ref('stock_code_overrides') }}
)

select
    md5(concat_ws('|', src._batch_id, src._source_row))            as source_line_key,
    src.invoice,
    upper(trim(src.stock_code))                                     as stock_code,
    nullif(trim(src.description), '')                               as description,
    src.quantity,
    src.invoice_date,
    cast(src.invoice_date as date)                                  as invoice_day,
    src.price                                                       as unit_price,
    src.customer_id,
    src.country,
    starts_with(src.invoice, 'C')                                   as is_cancellation,
    coalesce(
        o.is_merchandise,
        regexp_matches(upper(trim(src.stock_code)), '^[0-9]{5}')
    )                                                               as is_merchandise,
    src._batch_id,
    src._source_row,
    src._loaded_at
from src
left join overrides o
    on upper(trim(src.stock_code)) = o.stock_code
