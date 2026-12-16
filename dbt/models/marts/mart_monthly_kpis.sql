-- Monthly KPIs, merchandise only (postage and fees excluded).
with s as (
    select
        strftime(invoice_date, '%Y-%m')         as year_month,
        country = 'United Kingdom'              as is_uk,
        *
    from {{ ref('fct_sales') }}
    where is_merchandise
)

select
    year_month,
    case when is_uk then 'United Kingdom' else 'International' end      as market,
    round(sum(revenue) filter (where not is_return), 2)                 as gross_revenue,
    round(-sum(revenue) filter (where is_return), 2)                    as returns_value,
    round(sum(revenue), 2)                                              as net_revenue,
    count(distinct invoice) filter (where not is_return)                as orders,
    count(distinct customer_id) filter (where not is_return and customer_id <> 'GUEST') as known_customers,
    round(
        sum(revenue) filter (where not is_return)
        / nullif(count(distinct invoice) filter (where not is_return), 0), 2
    )                                                                   as avg_order_value,
    round(
        coalesce(-sum(revenue) filter (where is_return), 0)
        / nullif(sum(revenue) filter (where not is_return), 0), 4
    )                                                                   as return_rate
from s
group by 1, 2
order by 1, 2
