# Plan: issue #16, reject an indicator_id registered more than once

1. Add a failing offline test in `tests/test_build_quality.py`: a second source
   registers an existing `indicator_id` with a later vintage.
2. Let `check_staging` in `pipeline/build.py` reject duplicate `indicator_id` rows in
   `dim_indicator` (a 1:1 copy of `seed_indicator`), so the mart is neither rebuilt
   nor exported.
3. Verify with `uv run --locked pytest -q`, black and ruff.

Out of scope: changing the `dim_indicator` schema.
