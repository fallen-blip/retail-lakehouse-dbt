{#
  Incremental filter used by the silver and gold models: only batches loaded after the
  newest batch already in this model. Paired with delete+insert on _batch_id, a reloaded
  (restated) month replaces its old rows instead of adding to them.
#}
{% macro new_batches_filter(loaded_at_column='_loaded_at') -%}
    {% if is_incremental() %}
    where {{ loaded_at_column }} > (select coalesce(max(_loaded_at), timestamp '1900-01-01') from {{ this }})
    {% endif %}
{%- endmacro %}
