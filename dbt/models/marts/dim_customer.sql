-- One row per customer, plus a GUEST row for sales without a customer id.
with sales as (
    select customer_id, country, invoice_date
    from {{ ref('fct_sales') }}
    where not is_return
)

select
    customer_id,
    customer_id = 'GUEST'                   as is_guest,
    mode(country)                           as main_country,
    min(invoice_date)                       as first_purchase_at,
    max(invoice_date)                       as last_purchase_at
from sales
group by customer_id
