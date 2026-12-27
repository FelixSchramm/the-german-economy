"""Offline test of the release switch and rollback in the VPS data directory.

Runs the real deploy step of ``.github/workflows/etl.yml`` and the rollback command of
``deploy/README.md`` in a temporary directory. ``ssh``, ``rsync`` and ``date`` are
local stand-ins and ``docker`` fails if called, so nothing leaves the machine.
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import types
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
    "docker": 'echo "unexpected docker call" >&2; exit 1',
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


def _load_deploy_app(db_path: Path, monkeypatch) -> types.ModuleType:
    """Import ``deploy.app`` pointing at ``db_path`` without requiring FastAPI.

    :param db_path: Path to the ``warehouse.duckdb`` symlink.
    :param monkeypatch: Pytest monkeypatch fixture.
    :return: Loaded ``deploy.app`` module instance.
    """
    fake_fastapi = types.ModuleType("fastapi")

    class _FakeApp:
        """Minimal stand-in exposing ``@app.get``."""

        def __init__(self, **_kwargs):
            pass

        def get(self, _path: str):
            """Return a pass-through route decorator."""
            return lambda fn: fn

    class _FakeHTTPException(Exception):
        """Minimal stand-in preserving status code and detail."""

        def __init__(self, status_code: int, detail: str):
            super().__init__(detail)
            self.status_code = status_code
            self.detail = detail

    fake_fastapi.FastAPI = _FakeApp
    fake_fastapi.HTTPException = _FakeHTTPException
    monkeypatch.setitem(sys.modules, "fastapi", fake_fastapi)
    monkeypatch.setenv("WAREHOUSE_DB", str(db_path))
    spec = importlib.util.spec_from_file_location("deploy.app", ROOT / "deploy" / "app.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write_api_warehouse(path: Path, asof: str, value: float) -> None:
    """Create a minimal warehouse matching the tables queried by ``deploy.app``.

    :param path: Output DuckDB file path.
    :param asof: ISO date string for ``mart_indicators.asof``.
    :param value: Observation value for the single test indicator.
    """
    con = duckdb.connect(str(path))
    con.execute(
        "CREATE TABLE dim_indicator ("
        "indicator_id VARCHAR, source VARCHAR, indicator_name VARCHAR, "
        "geo VARCHAR, unit VARCHAR, adjustment VARCHAR, update_rhythm VARCHAR)"
    )
    con.execute(
        "INSERT INTO dim_indicator VALUES "
        "('test_ind', 'eurostat', ?, 'DE', '%', 'nsa', 'monthly')",
        [f"Test {asof}"],
    )
    con.execute(
        "CREATE TABLE mart_indicators ("
        "indicator_id VARCHAR, source VARCHAR, time_period DATE, "
        "value DOUBLE, \"asof\" DATE)"
    )
    con.execute(
        "INSERT INTO mart_indicators VALUES "
        "('test_ind', 'eurostat', DATE '2026-01-01', ?, CAST(? AS DATE))",
        [value, asof],
    )
    con.close()


def _deploy_script() -> str:
    """Return the shell script of the workflow's symlink deploy step.

    :return: Raw ``run`` string from ``.github/workflows/etl.yml``.
    """
    workflow = yaml.safe_load((ROOT / ".github" / "workflows" / "etl.yml").read_text())
    steps = workflow["jobs"]["build-and-deploy"]["steps"]
    return next(step["run"] for step in steps if "ln -sfn" in step.get("run", ""))


def test_release_switch_and_rollback(tmp_path):
    """The deploy step links releases relatively and the documented command rolls back."""
    data_dir, bin_dir, checkout = tmp_path / "data", tmp_path / "bin", tmp_path / "checkout"
    for directory in (data_dir, bin_dir, checkout):
        directory.mkdir()
    for name, body in STUBS.items():
        (bin_dir / name).write_text(f"#!/bin/sh\n{body}\n")
        (bin_dir / name).chmod(0o755)

    deploy = _deploy_script()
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


def test_api_reads_new_release_without_restart(tmp_path, monkeypatch):
    """``deploy.app`` sees symlink switches and rollbacks without reloading."""
    data_dir, bin_dir, checkout = tmp_path / "data", tmp_path / "bin", tmp_path / "checkout"
    for directory in (data_dir, bin_dir, checkout):
        directory.mkdir()
    for name, body in STUBS.items():
        (bin_dir / name).write_text(f"#!/bin/sh\n{body}\n")
        (bin_dir / name).chmod(0o755)

    deploy = _deploy_script()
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

    app_module = _load_deploy_app(data_dir / "warehouse.duckdb", monkeypatch)
    releases = [(STAMPS[0], "2026-01-15", 1.0), (STAMPS[1], "2026-02-15", 2.0)]

    for index, (stamp, asof, value) in enumerate(releases):
        source = checkout / "warehouse.duckdb"
        source.unlink(missing_ok=True)
        _write_api_warehouse(source, asof, value)

        # Keep an open connection on the previous release while switching to the second one.
        old_con = (
            duckdb.connect(str(data_dir / "warehouse.duckdb"), read_only=True) if index else None
        )
        try:
            subprocess.run(
                ["bash", "-e", "-c", deploy],
                cwd=checkout,
                env=env | {"FAKE_STAMP": stamp},
                check=True,
            )
            assert app_module.health()["data_version"] == asof
            assert app_module.indicators()[0]["indicator_name"] == f"Test {asof}"
            assert app_module.series("test_ind")["observations"][0]["value"] == value
        finally:
            if old_con is not None:
                old_con.close()

    subprocess.run(["bash", "-c", rollback], env=env, check=True)
    assert app_module.health()["data_version"] == "2026-01-15"
    assert app_module.indicators()[0]["indicator_name"] == "Test 2026-01-15"
    assert app_module.series("test_ind")["observations"][0]["value"] == 1.0
