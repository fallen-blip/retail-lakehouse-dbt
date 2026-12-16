-- Product versions from the snapshot. The first version of each product is stretched
-- back to the start of time so sales before the first snapshot still find a version.
select
    dbt_scd_id                                                  as product_version_key,
    stock_code,
    description,
    list_price,
    case
        when row_number() over (partition by stock_code order by dbt_valid_from) = 1
            then timestamp '1900-01-01'
        else dbt_valid_from
    end                                                         as valid_from,
    dbt_valid_to                                                as valid_to,
    dbt_valid_to = timestamp '9999-12-31'                       as is_current
from {{ ref('snap_products') }}
