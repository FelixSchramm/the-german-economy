# Decisions

- #10: a same-vintage conflict is equal `(indicator_id, time_period, asof)` with a different `value` (NULL counts) or `freq`; identical duplicates collapse.
- #11: coverage is checked on `stg_<source>` of the requested source, not `stg_all`; an empty `series` list fails.
- #12: `destatis_period_to_date` tests day, quarter, month in that order; a period that matches one of these ISO shapes but cannot be parsed (`2026-01-Q1`) stops the build.
- #13: `gdp_vol_de` keeps `CLV_PCH_PRE` (values unchanged) and is labeled as percentage change on the previous quarter; the `indicator_id` stays.
- #14: the release symlink target is the bare file name (it must resolve inside the `/data` mount); rollback takes the versioned file before the active one by name.
- #16: any `indicator_id` listed twice in `dim_indicator` fails `check_staging`, also twice within one config file.
- #19: `build()` runs all database changes in one transaction and commits after the checks, before the Parquet export; already damaged warehouses are not repaired; swapping ids between two sources needs a rebuild from raw files (see `sql/README.md`).
- #2: ECB M3 is stored as the annual growth rate (`ecb_m3_yoy`, `adjustment: sca`), not the stock level; `ecb_mrr` has no rows from 2000-06-28 to 2008-10-14 because the source delivers none.
- #3: Bundesbank is read with `format=sdmx_csv` (`csv` has decimal commas and no `TIME_PERIOD`/`OBS_VALUE`); series are `umlaufsrendite_bbk` (`BBSIS`, daily) and `leistungsbilanz_bbk` (`BBFBOPV`, monthly, Mio. EUR; not `BBDB2`, which holds consolidated financial statements); loans are not included.
- #1: Eurostat HICP is read from `prc_hicp_minr` (`coicop18=TOTAL`) because `prc_hicp_manr` is discontinued at 2025-12; `indicator_id` `hicp_manr_de` stays. Industrial production uses `indic_bt=PRD`.
- #6: ifo falls back to an earlier month only on HTTP 404 and rejects a body that is not a ZIP archive; ifo.de refused automated access on 2026-12-27, so the layout in `ifo.yml` is unverified.
- #7: ZEW scrapes `https://www.zew.de/WS99-1` for exactly one `href` whose path basename matches `workbook_file` (`konjunktur.xlsx`) resolved against post-redirect `page.url`, rejects non-ZIP bodies, reads sheet `data` with `header` guards, and documents the manual IWH fallback (no automated IWH fallback).
- #24: dropped `docker compose up -d --no-deps api` from `.github/workflows/etl.yml` because `deploy/docker-compose.yml` mounts the data directory and `deploy/app.py` opens `WAREHOUSE_DB` read-only per request; `tests/test_deploy_symlink.py` fails if `docker` is called and checks `health()`, `indicators()`, and `series()` across switch and rollback.
- #23: after `ln -sfn` succeeds in `.github/workflows/etl.yml`, `deploy/prune_releases.sh` runs via `sh -s -- . 5` over SSH, keeping the five newest regular `warehouse.<14-digit>.duckdb` files plus the active symlink target and its predecessor; it ignores foreign files/symlinks/dirs and refuses invalid symlinks or empty/invalid arguments.
