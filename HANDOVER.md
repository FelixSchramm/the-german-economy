---
next_role: REVIEWER
current_issue: 12
current_pr: 20
integration_branch: agents/warehouse-review
issues: [10, 11, 12, 13, 14]
---

# HANDOVER

Living handover document for the autonomous multi-CLI relay (configurable CLI cascade per role).
Updated after every completed Worker and Reviewer session. Keep it short: settled decisions go to `docs/decisions.md`.

## Done

- Issue **#10**: merged via PR #15 (`check_staging` runs before the mart is built).
- Issue **#11**: merged via PR #18 (`check_coverage` per requested source and series).

## In progress

- Issue **#12**: PR #20 (ISO quarter branch now precedes the ISO month branch) awaits review.

## Next step

- Review PR #20 for issue **#12** as `REVIEWER`.

## Open questions / decisions taken

- Open for operational acceptance: unchecked against live data whether every table yields one value per period (see `pipeline/config/destatis.yml`); if not, the build now stops.
- Open for operational acceptance: any configured series without observations now stops the ETL (not checked against live data).
- Follow-ups outside this relay run: #16 (`indicator_id` registered by two sources), #17 (add ruff, fix 3 existing findings), #19 (roll back staging tables when a check fails).

## Known pitfalls

- Never force-push `agents/warehouse-review`.
- Issue PRs target `agents/warehouse-review`, not the default branch; the reviewer closes issues manually after merging.
- `uv run ruff` fails until #17 is done; use `uvx ruff check .` (3 known findings in `pipeline/run.py` and `tests/test_sdmx_pipeline.py`).
