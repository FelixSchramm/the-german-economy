"""Offline test of the release switch and rollback in the VPS data directory.

Runs the real deploy step of ``.github/workflows/etl.yml`` and the rollback command of
``deploy/README.md`` in a temporary directory. ``ssh``, ``rsync`` and ``docker`` are
local stand-ins, so nothing leaves the machine.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import duckdb
import yaml

ROOT = Path(__file__).resolve().parents[1]
STAMPS = ("20260101000000", "20260201000000")

#: Shell stand-ins for the external commands of the deploy step.
STUBS = {
    # The remote command is the last argument; run it locally.
    "ssh": 'for command; do :; done; sh -c "$command"',
    "ssh-keyscan": ":",
    # Called as: rsync -e <shell> <source> <host>:<target>
    "rsync": 'cp "$3" "${4#*:}"',
    "date": 'echo "$FAKE_STAMP"',
    "docker": ":",
}


def _active_release(data_dir: Path) -> tuple[str, str]:
    """Read the active release through the symlink, as the API does.

    :param data_dir: Directory holding ``warehouse.duckdb``.
    :return: Symlink target and the stamp stored in the database behind it.
    """
    link = data_dir / "warehouse.duckdb"
    con = duckdb.connect(str(link), read_only=True)
    try:
        return os.readlink(link), con.execute("SELECT stamp FROM release").fetchone()[0]
    finally:
        con.close()


def test_release_switch_and_rollback(tmp_path):
    """The deploy step links releases relatively and the documented command rolls back."""
    data_dir, bin_dir, checkout = tmp_path / "data", tmp_path / "bin", tmp_path / "checkout"
    for directory in (data_dir, bin_dir, checkout):
        directory.mkdir()
    for name, body in STUBS.items():
        (bin_dir / name).write_text(f"#!/bin/sh\n{body}\n")
        (bin_dir / name).chmod(0o755)

    workflow = yaml.safe_load((ROOT / ".github" / "workflows" / "etl.yml").read_text())
    steps = workflow["jobs"]["build-and-deploy"]["steps"]
    deploy = next(step["run"] for step in steps if "ln -sfn" in step.get("run", ""))
    readme = (ROOT / "deploy" / "README.md").read_text()
    rollback = next(line for line in readme.splitlines() if "readlink warehouse.duckdb" in line)
    env = {
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "HOME": str(tmp_path),
        "SSH_DEPLOY_KEY": "dummy",
        "DEPLOY_HOST": "deploy@example.invalid",
        "DEPLOY_PATH": str(data_dir),
        "WAREHOUSE_DIR": str(data_dir),
    }

    for stamp in STAMPS:
        source = checkout / "warehouse.duckdb"
        source.unlink(missing_ok=True)
        con = duckdb.connect(str(source))
        con.execute("CREATE TABLE release AS SELECT ? AS stamp", [stamp])
        con.close()
        subprocess.run(
            ["bash", "-e", "-c", deploy],
            cwd=checkout,
            env=env | {"FAKE_STAMP": stamp},
            check=True,
        )
        assert _active_release(data_dir) == (f"warehouse.{stamp}.duckdb", stamp)

    # The second run finds nothing older and must keep the oldest release active.
    for _ in range(2):
        subprocess.run(["bash", "-c", rollback], env=env, check=True)
        assert _active_release(data_dir) == (f"warehouse.{STAMPS[0]}.duckdb", STAMPS[0])
