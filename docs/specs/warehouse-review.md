# Corrections to the warehouse in PR #9

The base of `agents/warehouse-review` is the reviewed PR head 4ea1fca. Preserve all seven existing adapters. Only merge feature PRs into this integration branch. Keep #1 through #8 and PR #9 open for the final acceptance. Do not update main, rewrite the PR source branch, deploy or run live ETL.

1. Validate staging keys and conflicts before the join or ranking loses evidence. Distinct vintages are legitimate revisions.
2. Check requested source and series coverage before publishing. Exercise empty and partial inputs without requiring unrequested sources.
3. Parse ISO quarters correctly and preserve the other supported formats.
4. Preserve the existing GDP series and filters. Label its quarter-on-quarter percentage change correctly without changing values or claiming an index. Document this conservative choice.
5. Use a relative deployment link with an offline switch and rollback test. Do not access production.

Use fixtures and temporary directories only. Run uv run --locked pytest -q. Do not include real responses, tokens, private host details or build artifacts. Real provider checks and operational acceptance are separate.

## Learnings

- `build()` in `pipeline/build.py` runs `check_staging` on `stg_all` and `check_coverage` on `stg_<source>` before the mart, and `run_quality_checks` on the mart before the export; all raise `QualityCheckError`, which stops the ETL job before upload and deploy.
- `build()` commits only after all checks pass, so a failed build leaves `warehouse.duckdb` and the Parquet files as before (#19); keep new database changes before that `commit`.
- `check_staging` also rejects an `indicator_id` listed twice in `dim_indicator`; a warehouse that already holds one (built before #19) fails every build until the corrected source is rebuilt.
- In `tests/test_build_quality.py`, `_built` builds a valid warehouse from the Eurostat fixture and `_staged` replaces `stg_all` with given rows; an extra `stg_*` table is picked up by `build()`.
- Every `stg_*` model drops rows without a value; Destatis, BA, ifo and ZEW also drop unknown period formats, so a series with only such rows fails `check_coverage`.
- The period macros in `sql/staging/_destatis_macros.sql` are shared by Destatis, BA, ifo and ZEW; `LIKE '_'` matches any character, so branch order matters and must stay the same in both macros for the ISO day and quarter patterns.
- `test_period_macros` in `tests/test_destatis_pipeline.py` runs the macros alone on an in-memory DuckDB; add new period formats there.
- Labels and units in `pipeline/config/<source>.yml` are free text that nothing checks against the requested filters; `_refresh_seed` in `pipeline/build.py` rewrites them per source on every build, so a label fix needs no migration.
- `test_gdp_vol_de_metadata_matches_unit` in `tests/test_eurostat_pipeline.py` shows how to test the real config offline.
- `tests/test_deploy_symlink.py` runs the real deploy step of `etl.yml` and the rollback command from `deploy/README.md` with stand-ins for `ssh`, `rsync`, `date` and `docker`; it finds them by `ln -sfn` and `readlink warehouse.duckdb`, so the rollback command must stay on one line.
- `deploy/app.py` opens the DuckDB file per request, so a symlink switch or rollback takes effect without an API restart.
- Every build reads only the latest raw file per series, so `warehouse.duckdb` can be deleted and rebuilt with `--no-extract`; this is the way out when a config change needs two sources rebuilt at once, such as swapped ids.
