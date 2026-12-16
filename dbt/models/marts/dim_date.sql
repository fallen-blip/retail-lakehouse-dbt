-- Calendar covering every day with a sale, plus week and month helpers.
with bounds as (
    select min(invoice_day) as d0, max(invoice_day) as d1
    from {{ ref('int_transactions_classified') }}
)

select
    cast(d as date)                                     as date_day,
    cast(strftime(d, '%Y%m%d') as integer)              as date_key,
    year(d)                                             as year,
    quarter(d)                                          as quarter,
    month(d)                                            as month,
    strftime(d, '%Y-%m')                                as year_month,
    cast(date_trunc('week', d) as date)                 as week_start,
    isodow(d)                                           as iso_day_of_week,
    isodow(d) in (6, 7)                                 as is_weekend
from bounds, range(bounds.d0, bounds.d1 + interval 1 day, interval 1 day) as t(d)
