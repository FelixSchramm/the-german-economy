---
next_role: WORKER
current_issue: 6
current_pr: null
integration_branch: agents/open-sources
issues: [2, 3, 1, 6, 7, 24, 23]
---

# HANDOVER

Living handover document for the autonomous multi-CLI relay (configurable CLI cascade per role).
Updated after every completed Worker and Reviewer session. Keep it short: settled decisions go to `docs/decisions.md`.

## Done

- Issue **#2** (ECB, M3 series): PR #30 merged, live run confirmed, issue closed.
- Issue **#3** (Bundesbank SDMX): PR #32 merged without review changes, live run confirmed, issue closed.
- Issue **#1** (Eurostat): PR #33 merged, two live runs repeated in review, values match the Eurostat releases, issue closed.

## In progress

- Nothing.

## Next step

- Start issue **#6** (ifo) as `WORKER`.

## Open questions / decisions taken

- #3 named `BBDB2` for the balance of payments; `BBFBOPV` is used instead (see `docs/decisions.md`). Open for the owner: is a `BBDB2` series wanted as well?
- #34 (follow-up of #1): no quality check notices a series that stops updating. Open for the owner: is a staleness check wanted?

## Known pitfalls

- Never force-push `agents/open-sources`.
- Issue PRs target `agents/open-sources`, not the default branch; the reviewer closes issues manually after merging.
- `gh issue view <n>` fails on the Projects (classic) deprecation; use `--json title,body,labels,state`.
