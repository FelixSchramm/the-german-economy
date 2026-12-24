# Corrections to the warehouse in PR #9

The base of `agents/warehouse-review` is the reviewed PR head 4ea1fca. Preserve all seven existing adapters. Only merge feature PRs into this integration branch. Keep #1 through #8 and PR #9 open for the final acceptance. Do not update main, rewrite the PR source branch, deploy or run live ETL.

1. Validate staging keys and conflicts before the join or ranking loses evidence. Distinct vintages are legitimate revisions.
2. Check requested source and series coverage before publishing. Exercise empty and partial inputs without requiring unrequested sources.
3. Parse ISO quarters correctly and preserve the other supported formats.
4. Preserve the existing GDP series and filters. Label its quarter-on-quarter percentage change correctly without changing values or claiming an index. Document this conservative choice.
5. Use a relative deployment link with an offline switch and rollback test. Do not access production.

Use fixtures and temporary directories only. Run uv run --locked pytest -q. Do not include real responses, tokens, private host details or build artifacts. Real provider checks and operational acceptance are separate.
