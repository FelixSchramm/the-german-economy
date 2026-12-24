# Plan: issue #12, parse ISO quarters before ISO months

1. Add failing offline tests in `tests/test_destatis_pipeline.py`: the period macros per
   supported format and an end-to-end `stg_destatis` build with `2026-Q1`.
2. Move the ISO quarter branch of `destatis_period_to_date` above the `____-__` branch,
   which also matches `2026-Q1` and passes it to `strptime`.
3. Verify with `uv run --locked pytest -q`, black, ruff and sqlfluff.

Out of scope: Destatis live verification, table IDs and multi-category filtering (#4).
