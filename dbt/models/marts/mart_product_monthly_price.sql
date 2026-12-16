-- Prices paid per product and month. The same item is sold at several price tiers
-- (retail and wholesale), so a single "price" is misleading; this keeps the spread.
select
    stock_code,
    cast(date_trunc('month', invoice_date) as date)         as month,
    count(*)                                                as lines,
    sum(quantity)                                           as units,
    min(unit_price)                                         as min_price,
    round(quantile_cont(unit_price, 0.5), 2)                as median_price,
    max(unit_price)                                         as max_price,
    round(sum(revenue) / nullif(sum(quantity), 0), 2)       as avg_price_per_unit
from {{ ref('fct_sales') }}
where is_merchandise
  and not is_return
group by 1, 2
