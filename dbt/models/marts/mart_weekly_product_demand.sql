-- Weekly demand per product: the table a forecasting model would read.
-- Weeks with no sales are not filled here; the forecasting side owns that choice.
select
    cast(date_trunc('week', invoice_date) as date)                  as week_start,
    stock_code,
    sum(quantity) filter (where not is_return)                      as units_sold,
    coalesce(-sum(quantity) filter (where is_return), 0)            as units_returned,
    sum(quantity)                                                   as net_units,
    round(sum(revenue), 2)                                          as net_revenue,
    count(distinct invoice) filter (where not is_return)            as orders
from {{ ref('fct_sales') }}
where is_merchandise
group by 1, 2
