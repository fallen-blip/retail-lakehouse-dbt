-- No product can have two versions valid at the same time.
select a.stock_code, a.product_version_key, b.product_version_key as overlapping_key
from {{ ref('dim_product') }} a
join {{ ref('dim_product') }} b
    on  a.stock_code = b.stock_code
    and a.product_version_key < b.product_version_key
    and a.valid_from < b.valid_to
    and b.valid_from < a.valid_to
