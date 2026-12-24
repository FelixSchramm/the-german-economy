# Plan: issue #11, coverage check per requested source and series

1. Add failing offline tests for an empty source, a missing series and an XLSX series
   without periods in `tests/test_build_quality.py`.
2. Add `check_coverage` to `pipeline/build.py` and run it on `stg_<source>` before the
   mart is rebuilt, so a gap keeps the previous mart and exports nothing.
3. Verify with `uv run --locked pytest -q`, black and ruff.

Out of scope: freshness SLAs and `max(time_period)` alerting, unrequested sources.
