---
next_role: REVIEWER
current_issue: 11
current_pr: 18
integration_branch: agents/warehouse-review
issues: [10, 11, 12, 13, 14]
---

# HANDOVER

Living handover document for the autonomous multi-CLI relay (configurable CLI cascade per role).
Updated after every completed Worker and Reviewer session. Keep it short: settled decisions go to `docs/decisions.md`.

## Done

- Issue **#10**: merged via PR #15 (`check_staging` runs before the mart is built).

## In progress

- Issue **#11**: PR #18 open (`check_coverage` per requested source), waiting for review.

## Next step

- Review PR #18 for issue **#11** as `REVIEWER`.

## Open questions / decisions taken

- Open for operational acceptance: unchecked against live data whether every table yields one value per period (see `pipeline/config/destatis.yml`); if not, the build now stops.
- #11: a failed staging or coverage check leaves `stg_<source>` updated, so a later local build of another source could publish without the missing series (from code reading, untested).
- Follow-ups outside this relay run: #16 (`indicator_id` registered by two sources), #17 (add ruff, fix 3 existing findings).

## Known pitfalls

- Never force-push `agents/warehouse-review`.
- Issue PRs target `agents/warehouse-review`, not the default branch; the reviewer closes issues manually after merging.
- `uv run ruff` fails until #17 is done; use `uvx ruff check .` (3 known findings in `pipeline/run.py` and `tests/test_sdmx_pipeline.py`).
