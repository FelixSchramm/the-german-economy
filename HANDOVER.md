---
next_role: REVIEWER
current_issue: 3
current_pr: 32
integration_branch: agents/open-sources
issues: [2, 3, 1, 6, 7, 24, 23]
---

# HANDOVER

Living handover document for the autonomous multi-CLI relay (configurable CLI cascade per role).
Updated after every completed Worker and Reviewer session. Keep it short: settled decisions go to `docs/decisions.md`.

## Done

- Issue **#2** (ECB, M3 series): PR #30 merged, live run confirmed, issue closed.

## In progress

- Issue **#3** (Bundesbank SDMX): PR #32 open, awaiting review.

## Next step

- Review PR #32 as `REVIEWER`.

## Open questions / decisions taken

- #3 names `BBDB2` for the balance of payments, but the API metadata describes it as consolidated financial statements. Assumption in PR #32: use `BBFBOPV` (verified live). Owner may still want a `BBDB2` series.

## Known pitfalls

- Never force-push `agents/open-sources`.
- Issue PRs target `agents/open-sources`, not the default branch; the reviewer closes issues manually after merging.
- `gh issue view <n>` fails on the Projects (classic) deprecation; use `--json title,body,labels,state`.
