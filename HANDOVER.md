---
next_role: REVIEWER
current_issue: 2
current_pr: 30
integration_branch: agents/open-sources
issues: [2, 3, 1, 6, 7, 24, 23]
---

# HANDOVER

Living handover document for the autonomous multi-CLI relay (configurable CLI cascade per role).
Updated after every completed Worker and Reviewer session. Keep it short: settled decisions go to `docs/decisions.md`.

## Done

- (nothing yet — relay initialized)

## In progress

- Issue **#2**: PR #30 (branch `issue-2-ezb-m3`) awaits review.

## Next step

- Review PR #30 as `REVIEWER`.

## Open questions / decisions taken

- (none open; decisions are in `docs/decisions.md`)

## Known pitfalls

- Never force-push `agents/open-sources`.
- Issue PRs target `agents/open-sources`, not the default branch; the reviewer closes issues manually after merging.
- `gh issue view <n>` fails on the Projects (classic) deprecation; use `--json title,body,labels,state`.
