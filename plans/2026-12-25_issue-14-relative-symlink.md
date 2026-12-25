# Plan: issue #14, relative DuckDB release symlink with switch and rollback

1. Add `tests/test_deploy_symlink.py`: run the real deploy step of `etl.yml` twice with
   local stand-ins for `ssh`, `rsync` and `docker`, then the rollback command from
   `deploy/README.md`; read DuckDB through the link after each switch.
2. Link the bare file name from inside `${DEPLOY_PATH}` in `.github/workflows/etl.yml`,
   so the link also resolves in the container mount.
3. Document switch and one-command rollback in `deploy/README.md`.
4. Verify with `uv run --locked pytest -q`, black and ruff.

Out of scope: SSH or rsync against a VPS, the Compose mount path, running `pytest` in CI.
