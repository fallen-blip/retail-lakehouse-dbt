{{
    config(
        materialized='incremental',
        incremental_strategy='delete+insert',
        unique_key='_batch_id',
    )
}}

-- Lines that failed a data quality rule. Kept, not deleted, so they can be reviewed
-- and so bronze always reconciles to silver plus quarantine.
select
    line_key,
    dq_reason,
    invoice,
    stock_code,
    description,
    quantity,
    unit_price,
    invoice_date,
    customer_id,
    country,
    _batch_id,
    _source_row,
    _loaded_at
from {{ ref('int_transactions_classified') }}
where dq_reason is not null
{% if is_incremental() %}
  and _loaded_at > (select coalesce(max(_loaded_at), timestamp '1900-01-01') from {{ this }})
{% endif %}
