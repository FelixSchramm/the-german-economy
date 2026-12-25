---
next_role: DONE
current_issue: null
current_pr: null
integration_branch: agents/warehouse-review
issues: [10, 11, 12, 13, 14]
---

# HANDOVER

Living handover document for the autonomous multi-CLI relay (configurable CLI cascade per role).
Updated after every completed Worker and Reviewer session. Keep it short: settled decisions go to `docs/decisions.md`.

## Done

- Issue **#10**: merged via PR #15 (`check_staging` runs before the mart is built).
- Issue **#11**: merged via PR #18 (`check_coverage` per requested source and series).
- Issue **#12**: merged via PR #20 (ISO quarters are parsed before ISO months).
- Issue **#13**: merged via PR #21 (`gdp_vol_de` is labeled as quarter-on-quarter change in `%`).
- Issue **#14**: merged via PR #22 (relative release symlink, offline switch and rollback test).

## In progress

- Nothing; all issues of this run (#10 to #14) are merged into `agents/warehouse-review`.

## Next step

- Final acceptance of `agents/warehouse-review` by the maintainer; #1 to #8 and PR #9 stay open until then.

## Open questions / decisions taken

- Open for operational acceptance: unchecked against live data whether every table yields one value per period (see `pipeline/config/destatis.yml`); if not, the build now stops.
- Open for operational acceptance: any configured series without observations now stops the ETL (not checked against live data).
- Open for operational acceptance: deploy and rollback not tried on a VPS; `DEPLOY_PATH` must be an absolute path (a `~/...` value stops the deploy before the switch).
- Follow-ups outside this relay run: #16 (`indicator_id` registered by two sources), #17 (add ruff, fix 3 existing findings), #19 (roll back staging tables when a check fails), #23 (prune old releases on the VPS), #24 (Compose file path in the deploy step).

## Known pitfalls

- Never force-push `agents/warehouse-review`.
- Issue PRs target `agents/warehouse-review`, not the default branch; the reviewer closes issues manually after merging.
- `uv run ruff` fails until #17 is done; use `uvx ruff check .` (3 known findings in `pipeline/run.py` and `tests/test_sdmx_pipeline.py`).
