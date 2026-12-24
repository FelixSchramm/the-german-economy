# AGENTS.md

Compact project context for coding agents (`claude`, `codex`, `agy`, ...).
Keep this short and current.

Coding standards and behavioral guidelines live in
[`CODING_RULES.md`](CODING_RULES.md); they apply to every session and every role.

## What this is

A curated collection of data sources on the German economy (German-language
docs): which indicator comes from where, how current it is, and how to access
it, ideally by API. The repo is a source and knowledge collection, not a data
store.

- `data-sources/`: topic overviews (`00-uebersicht.md` to `11-apis-und-tools.md`).
- `sources/<source>/`: integration docs per source, following the shared pattern
  in `ARCHITECTURE.md`.
- `ARCHITECTURE.md`: target design of a file-based DuckDB warehouse
  (raw -> `stg_*` -> `mart_*`), built by GitHub Actions.
- `docs/adr/`: architecture decisions (ADR-0004: VPS deployment and GitHub
  Actions ETL).

The data process follows the CRISP-DM methodology. The repository is public:
keep internal references, credentials and private data out of it.

## Integration work on agents/warehouse-review

For every assignment in this run read [the integration spec](docs/specs/warehouse-review.md) before coding. Keep changes and PRs on the assigned integration and feature branches. No default branch merges, deployments or external notifications. Keep credentials and user data out of all changes and reports.
