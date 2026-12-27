---
next_role: WORKER
current_issue: 7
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
- Issue **#6** (ifo): PR #35 merged (fallback only on 404, non-XLSX responses rejected). The live check was not possible, so #6 is **open on purpose**, as its relay scope asks.

## In progress

- Nothing. Issue **#7** (ZEW) is next.

## Next step

- Implement #7 (ZEW) as `WORKER`. `pipeline/extract/zew.py` still stores the response body unchecked; `pipeline/extract/ifo.py` shows the ZIP check, `_serve_ifo` in `tests/test_xlsx_pipeline.py` how to test HTTP answers offline.

## Open questions / decisions taken

- #3 named `BBDB2` for the balance of payments; `BBFBOPV` is used instead (see `docs/decisions.md`). Open for the owner: is a `BBDB2` series wanted as well?
- #6: ifo.de refuses automated access (2026-12-27), so the XLSX layout is unverified. Open for the owner: which access route is permitted (ask ifo, or supply a workbook by hand)?
- #36 (follow-up of #6): in `etl.yml` one failing open source stops the loop before the remaining sources, upload and deploy. Open for the owner: should one failing source block the others?
- #34 (follow-up of #1): no quality check notices a series that stops updating. Open for the owner: is a staleness check wanted?

## Known pitfalls

- ifo.de answers automated requests with 403, 406 or a bot check; send no more requests and do not try to get past it.
- Never force-push `agents/open-sources`.
- Issue PRs target `agents/open-sources`, not the default branch; the reviewer closes issues manually after merging.
- `gh issue view <n>` fails on the Projects (classic) deprecation; use `--json title,body,labels,state`.
