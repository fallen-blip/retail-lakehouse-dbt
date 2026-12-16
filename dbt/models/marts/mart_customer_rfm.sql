-- Recency, frequency and monetary scores (1 to 5) per known customer, as of the
-- last day in the data, with plain-English segments.
with as_of as (
    select max(invoice_date) as as_of from {{ ref('fct_sales') }}
),

per_customer as (
    select
        customer_id,
        max(invoice_date) filter (where not is_return)          as last_purchase_at,
        count(distinct invoice) filter (where not is_return)    as orders,
        sum(revenue)                                            as net_revenue
    from {{ ref('fct_sales') }}
    where customer_id <> 'GUEST' and is_merchandise
    group by customer_id
    having count(distinct invoice) filter (where not is_return) > 0
),

scored as (
    select
        c.*,
        date_diff('day', c.last_purchase_at, a.as_of)          as recency_days,
        ntile(5) over (order by date_diff('day', c.last_purchase_at, a.as_of) desc) as r_score,
        ntile(5) over (order by c.orders)                       as f_score,
        ntile(5) over (order by c.net_revenue)                  as m_score
    from per_customer c, as_of a
)

select
    customer_id,
    last_purchase_at,
    recency_days,
    orders,
    round(net_revenue, 2)                                       as net_revenue,
    r_score,
    f_score,
    m_score,
    case
        when r_score >= 4 and f_score >= 4                      then 'Champions'
        when r_score >= 3 and f_score >= 3                      then 'Loyal'
        when r_score >= 4 and f_score <= 2                      then 'New or promising'
        when r_score <= 2 and f_score >= 3                      then 'At risk'
        when r_score <= 2 and f_score <= 2                      then 'Hibernating'
        else 'Needs attention'
    end                                                         as segment
from scored
