-- A sale dated after the load time means a clock or parsing problem upstream.
select line_key, invoice_date, _loaded_at
from {{ ref('fct_sales') }}
where invoice_date > _loaded_at
