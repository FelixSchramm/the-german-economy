---
next_role: DONE
current_issue: null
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
- Issue **#7** (ZEW): PR #37 merged (review fix `93c3c25` anchored `_HREF` against prefixed attributes like `data-href`), live run confirmed in review, issue closed; follow-up #38 opened for the dead link in `data-sources/02-fruehindikatoren-stimmung.md`.
- Issue **#24** (drop `docker compose up`): PR #39 merged (review fix `41e82c4` avoided `sys.modules["deploy.app"]` leak and varied `indicator_name` across releases in `tests/test_deploy_symlink.py`), issue closed.
- Issue **#23** (prune old warehouse releases): PR #40 merged (review fix `874f138` rejects explicit empty `data_dir` and `keep_count` args in `deploy/prune_releases.sh`), issue closed; follow-up #41 opened for restricting the rollback one-liner in `deploy/README.md` to 14-digit timestamped releases.

## In progress

- None. All queued issues in `issues` are processed.

## Next step

- Done. Remaining open items are owner decisions listed below and follow-ups (#34, #36, #38, #41).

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
