# Decisions

- #10: a same-vintage conflict is equal `(indicator_id, time_period, asof)` with a different `value` (NULL counts) or `freq`; identical duplicates collapse.
- #11: coverage is checked on `stg_<source>` of the requested source, not `stg_all`; an empty `series` list fails.
