# Plan: issue #10, staging key and vintage checks

1. Add failing offline tests for unknown keys, same-vintage conflicts and revisions
   in `tests/test_build_quality.py`.
2. Add `check_staging` to `pipeline/build.py` and run it on `stg_all` before the mart
   is rebuilt, so the join and the ranking cannot hide rows.
3. Verify with `uv run --locked pytest -q`, black and sqlfluff.

Out of scope: `dim_indicator` schema, source adapters, Parquet layout.
