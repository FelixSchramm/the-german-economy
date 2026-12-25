---
next_role: WORKER
current_issue: 19
current_pr: null
integration_branch: agents/warehouse-followups
issues: [17, 16, 19]
---

# HANDOVER

Living handover document for the autonomous multi-CLI relay (configurable CLI cascade per role).
Updated after every completed Worker and Reviewer session. Keep it short: settled decisions go to `docs/decisions.md`.

## Done

- #17: PR #26 merged; `uv run --locked ruff check .` works and is clean.
- #16: PR #27 merged; `check_staging` rejects an `indicator_id` listed more than once.

## In progress

- Nothing.

## Next step

- Implement issue **#19** as `WORKER`: roll back staging tables when a build check fails.

## Open questions / decisions taken

- <Record any environment constraints or conservative assumptions taken during autonomous sessions.>

## Known pitfalls

- Never force-push `agents/warehouse-followups`.
- Issue PRs target `agents/warehouse-followups`, not the default branch; the reviewer closes issues manually after merging.
- `gh issue view` / `gh pr view` without `--json` fail here (Projects classic deprecation).

## Scope of this run

- Offline tests with synthetic data only: no provider requests, credentials, uploads, deployment or workflow runs.
- #23 and #24 (VPS deployment) are out of scope.
