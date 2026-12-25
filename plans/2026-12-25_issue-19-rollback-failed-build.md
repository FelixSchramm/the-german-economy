# Plan: issue #19, roll back staging tables when a build check fails

1. Add failing offline tests in `tests/test_build_quality.py`: the three-step case
   from the issue, and unchanged tables after a failed staging or mart check.
2. Run the database changes of `build()` in `pipeline/build.py` in one DuckDB
   transaction; commit after `run_quality_checks`, before the Parquet export.
3. Verify with `uv run --locked pytest -q`, black and ruff.

Out of scope: coverage for sources that were not requested; repairing a warehouse
that an earlier failed build already damaged.
